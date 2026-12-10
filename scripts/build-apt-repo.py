#!/usr/bin/env python3
"""Zero-dependency portable Debian/Ubuntu APT repository builder & optional GPG signer.

Parses standard `!<arch>` .deb archives directly in Python (no `dpkg-scanpackages` required,
working identically on Ubuntu 24.04 and Arch Linux), generates `Packages`, `Packages.gz`,
and `Release` indices with MD5/SHA1/SHA256 digests, and optionally GPG-signs `InRelease`,
`Release.gpg`, and exports `banyux-archive-keyring.gpg`.
"""

import argparse
import datetime
import gzip
import hashlib
import io
import json
import os
import pathlib
import shutil
import subprocess
import tarfile

CANONICAL_FIELD_ORDER = [
    "Package",
    "Version",
    "Architecture",
    "Maintainer",
    "Installed-Size",
    "Depends",
    "Recommends",
    "Suggests",
    "Conflicts",
    "Replaces",
    "Provides",
    "Section",
    "Priority",
    "Homepage",
]


def decompress_zstd_bytes(payload: bytes) -> bytes:
    try:
        from compression import zstd as py_zstd  # type: ignore[import-not-found]

        return py_zstd.decompress(payload)
    except Exception:
        pass
    try:
        import zstandard  # type: ignore[import-not-found]

        return zstandard.ZstdDecompressor().decompress(payload)
    except Exception:
        pass
    if shutil.which("zstd"):
        proc = subprocess.run(
            ["zstd", "-dc"],
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        return proc.stdout
    raise RuntimeError("control.tar.zst requires 'zstd' CLI or Python zstd module")


def extract_deb_control_text(deb_path: pathlib.Path) -> str:
    with open(deb_path, "rb") as f:
        magic = f.read(8)
        if magic != b"!<arch>\n":
            raise ValueError(f"{deb_path} is not a valid Debian ar archive")

        while True:
            hdr = f.read(60)
            if not hdr or len(hdr) < 60:
                break
            name = hdr[0:16].decode("ascii", "replace").strip()
            if name.endswith("/"):
                name = name[:-1]
            size = int(hdr[48:58].decode("ascii").strip())
            payload = f.read(size)
            if size % 2 == 1:
                f.read(1)

            if name.startswith("control.tar"):
                try:
                    tar_payload = payload
                    mode = "r:*"
                    if name.endswith(".zst") or payload[:4] == b"\x28\xb5\x2f\xfd":
                        tar_payload = decompress_zstd_bytes(payload)
                        mode = "r:"
                    elif name.endswith(".gz"):
                        mode = "r:gz"
                    elif name.endswith(".xz"):
                        mode = "r:xz"
                    elif name.endswith(".bz2"):
                        mode = "r:bz2"
                    with tarfile.open(fileobj=io.BytesIO(tar_payload), mode=mode) as tf:
                        for member in tf.getmembers():
                            clean = member.name.lstrip("./")
                            if clean == "control":
                                extracted = tf.extractfile(member)
                                if extracted is not None:
                                    return extracted.read().decode("utf-8", "replace")
                except (tarfile.TarError, RuntimeError):
                    if not shutil.which("dpkg-deb"):
                        raise
                    break

    if shutil.which("dpkg-deb"):
        proc = subprocess.run(
            ["dpkg-deb", "-f", str(deb_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        return proc.stdout.decode("utf-8", "replace")

    raise ValueError(f"No DEBIAN/control member found inside {deb_path}")


def parse_control_fields(raw_control: str) -> tuple[dict[str, str], list[str]]:
    fields: dict[str, str] = {}
    order: list[str] = []
    cur_key: str | None = None
    for line in raw_control.splitlines():
        if not line.strip():
            continue
        if line[0] in (" ", "\t") and cur_key is not None:
            fields[cur_key] += "\n" + line
        elif ":" in line:
            k, v = line.split(":", 1)
            k = k.strip()
            fields[k] = v.lstrip()
            if k not in order:
                order.append(k)
            cur_key = k
    return fields, order


def compute_digests(data: bytes) -> tuple[str, str, str]:
    return (
        hashlib.md5(data).hexdigest(),
        hashlib.sha1(data).hexdigest(),
        hashlib.sha256(data).hexdigest(),
    )


def format_packages_stanza(
    deb_path: pathlib.Path, repo_root: pathlib.Path
) -> tuple[str, str, str]:
    raw_ctrl = extract_deb_control_text(deb_path)
    fields, orig_order = parse_control_fields(raw_ctrl)
    pkg_name = fields.get("Package", deb_path.stem)
    arch = fields.get("Architecture", "amd64")

    raw_bytes = deb_path.read_bytes()
    md5_h, sha1_h, sha256_h = compute_digests(raw_bytes)
    rel_filename = deb_path.relative_to(repo_root).as_posix()

    lines: list[str] = []
    emitted: set[str] = set()

    for key in CANONICAL_FIELD_ORDER:
        if key in fields:
            lines.append(f"{key}: {fields[key]}")
            emitted.add(key)

    for key in orig_order:
        if key not in emitted and key != "Description":
            lines.append(f"{key}: {fields[key]}")
            emitted.add(key)

    lines.append(f"Filename: {rel_filename}")
    lines.append(f"Size: {len(raw_bytes)}")
    lines.append(f"MD5sum: {md5_h}")
    lines.append(f"SHA1: {sha1_h}")
    lines.append(f"SHA256: {sha256_h}")

    if "Description" in fields:
        lines.append(f"Description: {fields['Description']}")

    return pkg_name, arch, "\n".join(lines) + "\n"


def sign_release(
    dist_dir: pathlib.Path, repo_root: pathlib.Path, gpg_key: str
) -> bool:
    release_file = dist_dir / "Release"
    inrelease_file = dist_dir / "InRelease"
    release_gpg_file = dist_dir / "Release.gpg"
    keyring_file = repo_root / "banyux-archive-keyring.gpg"

    inrelease_file.unlink(missing_ok=True)
    release_gpg_file.unlink(missing_ok=True)

    subprocess.run(
        [
            "gpg",
            "--batch",
            "--yes",
            "--default-key",
            gpg_key,
            "-- digest-algo".replace(" ", ""),
            "SHA256",
            "--clearsign",
            "-o",
            str(inrelease_file),
            str(release_file),
        ],
        check=True,
    )
    subprocess.run(
        [
            "gpg",
            "--batch",
            "--yes",
            "--default-key",
            gpg_key,
            "--digest-algo",
            "SHA256",
            "-abs",
            "-o",
            str(release_gpg_file),
            str(release_file),
        ],
        check=True,
    )
    with open(keyring_file, "wb") as kf:
        subprocess.run(
            ["gpg", "--batch", "--export", gpg_key],
            stdout=kf,
            check=True,
        )
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Debian APT repository indices")
    parser.add_argument("--manifest", default="packages.json")
    parser.add_argument("--repo-dir", default="repo")
    parser.add_argument(
        "--gpg-key",
        default=os.environ.get("BANYUX_GPG_KEY_ID", ""),
        help="Optional GPG key ID/fingerprint to sign InRelease and Release.gpg",
    )
    args = parser.parse_args()

    manifest = json.loads(pathlib.Path(args.manifest).read_text(encoding="utf-8"))
    repo_root = pathlib.Path(args.repo_dir)
    pool_root = repo_root / "pool"
    suite = manifest.get("suite", "stable")
    codename = manifest.get("codename", "stable")
    archs: list[str] = manifest.get("architectures", ["amd64"])

    debs = sorted(pool_root.rglob("*.deb")) if pool_root.is_dir() else []
    if not debs:
        raise SystemExit(f"No .deb files found in {pool_root}")

    stanzas_by_arch: dict[str, list[tuple[str, str]]] = {a: [] for a in archs}
    for deb in debs:
        pkg_name, pkg_arch, stanza = format_packages_stanza(deb, repo_root)
        target_archs = archs if pkg_arch == "all" else [pkg_arch]
        for ta in target_archs:
            stanzas_by_arch.setdefault(ta, []).append((pkg_name, stanza))

    dist_dir = repo_root / "dists" / suite
    indexed_files: list[pathlib.Path] = []

    for arch in archs:
        bin_dir = dist_dir / "main" / f"binary-{arch}"
        bin_dir.mkdir(parents=True, exist_ok=True)
        entries = sorted(stanzas_by_arch.get(arch, []), key=lambda x: x[0])
        packages_text = "\n".join(stanza for _, stanza in entries)
        pkg_bytes = packages_text.encode("utf-8")

        pkg_path = bin_dir / "Packages"
        pkg_path.write_bytes(pkg_bytes)
        indexed_files.append(pkg_path)

        pkg_gz_path = bin_dir / "Packages.gz"
        buf = io.BytesIO()
        with gzip.GzipFile(filename="Packages", mode="wb", fileobj=buf, mtime=0) as gz:
            gz.write(pkg_bytes)
        pkg_gz_path.write_bytes(buf.getvalue())
        indexed_files.append(pkg_gz_path)

        bin_rel_path = bin_dir / "Release"
        bin_rel_path.write_text(
            f"Archive: {suite}\nComponent: main\nOrigin: {manifest['origin']}\nLabel: {manifest['label']}\nArchitecture: {arch}\n",
            encoding="utf-8",
        )
        indexed_files.append(bin_rel_path)
        print(f"[APT] Indexed {len(entries)} package(s) for binary-{arch}")

    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%a, %d %b %Y %H:%M:%S UTC"
    )
    md5_lines: list[str] = []
    sha1_lines: list[str] = []
    sha256_lines: list[str] = []

    for fpath in sorted(indexed_files):
        rel = fpath.relative_to(dist_dir).as_posix()
        data = fpath.read_bytes()
        m5, s1, s256 = compute_digests(data)
        sz = len(data)
        md5_lines.append(f" {m5} {sz:16d} {rel}")
        sha1_lines.append(f" {s1} {sz:16d} {rel}")
        sha256_lines.append(f" {s256} {sz:16d} {rel}")

    release_body = (
        f"Origin: {manifest['origin']}\n"
        f"Label: {manifest['label']}\n"
        f"Suite: {suite}\n"
        f"Codename: {codename}\n"
        f"Date: {now_utc}\n"
        f"Architectures: {' '.join(archs)}\n"
        f"Components: main\n"
        f"Description: Official APT repository for BANYUX OS native desktop applications\n"
        f"MD5Sum:\n"
        + "\n".join(md5_lines)
        + "\nSHA1:\n"
        + "\n".join(sha1_lines)
        + "\nSHA256:\n"
        + "\n".join(sha256_lines)
        + "\n"
    )
    release_file = dist_dir / "Release"
    release_file.write_text(release_body, encoding="utf-8")

    signed = False
    if args.gpg_key.strip():
        signed = sign_release(dist_dir, repo_root, args.gpg_key.strip())
        print(f"[APT] Signed InRelease, Release.gpg, and banyux-archive-keyring.gpg with key {args.gpg_key}")
    else:
        print("[APT] Built Release unsigned (set BANYUX_GPG_KEY_ID or --gpg-key to GPG-sign)")

    # Write machine-readable catalog summary for landing page & BANYUX App Hub diagnostics
    summary = {
        "generated_at": now_utc,
        "signed": signed,
        "package_count": len(debs),
        "packages": [p.name for p in debs],
    }
    (repo_root / "repo-status.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
