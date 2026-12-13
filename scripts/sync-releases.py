#!/usr/bin/env python3
"""Synchronizes .deb release packages from public BANYUX GitHub Releases (with optional local dist/ fallback)."""

import argparse
import hashlib
import json
import os
import pathlib
import shutil
import sys
import urllib.error
import urllib.request


def github_headers() -> dict[str, str]:
    headers = {
        "User-Agent": "banyux-apt-repo-sync/1.0",
        "Accept": "application/vnd.github+json",
    }
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def fetch_json(url: str) -> object:
    req = urllib.request.Request(url, headers=github_headers())
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def download_file(url: str, dst: pathlib.Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_suffix(dst.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "banyux-apt-repo-sync/1.0"})
    with urllib.request.urlopen(req, timeout=300) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out, length=256 * 1024)
    tmp.replace(dst)


def sha256_of(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(256 * 1024):
            h.update(chunk)
    return h.hexdigest()


def verify_deb_magic(path: pathlib.Path) -> None:
    with open(path, "rb") as f:
        magic = f.read(8)
    if magic != b"!<arch>\n":
        raise RuntimeError(f"{path.name} is not a valid Debian ar archive")


def parse_sha256sums(text: str) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) >= 2 and len(parts[0]) == 64:
            fname = os.path.basename(parts[1].lstrip("*"))
            mapping[fname] = parts[0].lower()
    return mapping


def find_local_deb(local_root: pathlib.Path, local_dir: str) -> list[pathlib.Path]:
    app_root = local_root / local_dir
    found: list[pathlib.Path] = []
    for sub in ("dist", "target"):
        d = app_root / sub
        if d.is_dir():
            found.extend(sorted(d.glob("*.deb")))
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync BANYUX .deb packages into pool/main")
    parser.add_argument("--manifest", default="packages.json", help="Path to packages.json")
    parser.add_argument("--repo-out", default="repo", help="Output APT repository directory")
    parser.add_argument(
        "--local-workspace",
        default="",
        help="Optional local workspace (/home/mukti/Projects/SO) used when a local .deb is newer or offline",
    )
    parser.add_argument(
        "--prefer-local",
        action="store_true",
        help="Prefer locally built dist/*.deb when available before downloading from GitHub",
    )
    args = parser.parse_args()

    manifest = json.loads(pathlib.Path(args.manifest).read_text(encoding="utf-8"))
    repo_out = pathlib.Path(args.repo_out)
    local_ws = pathlib.Path(args.local_workspace) if args.local_workspace else None

    synced_count = 0
    for entry in manifest["packages"]:
        pkg_name = entry["package"]
        gh_repo = entry["github_repo"]
        local_dir = entry.get("local_dir", pkg_name)
        pool_dir = repo_out / "pool" / "main" / pkg_name[0] / pkg_name

        if args.prefer_local and local_ws and local_ws.is_dir():
            local_debs = find_local_deb(local_ws, local_dir)
            if local_debs:
                pool_dir.mkdir(parents=True, exist_ok=True)
                for deb in local_debs:
                    verify_deb_magic(deb)
                    dst = pool_dir / deb.name
                    shutil.copy2(deb, dst)
                    print(f"[LOCAL] {pkg_name}: {dst.name} ({dst.stat().st_size} bytes)")
                    synced_count += 1
                continue

        rel_url = f"https://api.github.com/repos/{gh_repo}/releases/latest"
        got_remote = False
        try:
            rel = fetch_json(rel_url)
            if isinstance(rel, dict):
                assets = rel.get("assets", [])
                deb_assets = [a for a in assets if str(a.get("name", "")).endswith(".deb")]
                if deb_assets:
                    sum_asset = next(
                        (
                            a
                            for a in assets
                            if str(a.get("name", "")) in ("SHA256SUMS", "SHA256SUMS.txt")
                        ),
                        None,
                    )
                    if not sum_asset:
                        raise RuntimeError(f"{gh_repo}: release is missing SHA256SUMS manifest")
                    req = urllib.request.Request(
                        sum_asset["browser_download_url"],
                        headers={"User-Agent": "banyux-apt-repo-sync/1.0"},
                    )
                    with urllib.request.urlopen(req, timeout=30) as sresp:
                        expected_hashes = parse_sha256sums(sresp.read().decode("utf-8", "replace"))

                    for asset in deb_assets:
                        aname = os.path.basename(str(asset["name"]))
                        exp = expected_hashes.get(aname)
                        if not exp:
                            raise RuntimeError(
                                f"{gh_repo}: SHA256SUMS missing entry for {aname}"
                            )
                        dst = pool_dir / aname
                        download_file(asset["browser_download_url"], dst)
                        actual_sha = sha256_of(dst)
                        if exp != actual_sha:
                            dst.unlink(missing_ok=True)
                            raise RuntimeError(
                                f"SHA-256 mismatch for {aname}: expected {exp}, got {actual_sha}"
                            )
                        verify_deb_magic(dst)
                        print(
                            f"[GITHUB] {gh_repo} ({rel.get('tag_name')}): {aname} ({dst.stat().st_size} bytes, sha256={actual_sha[:12]}..)"
                        )
                        got_remote = True
                        synced_count += 1
        except urllib.error.HTTPError as exc:
            print(f"[WARN] {gh_repo}: GitHub release lookup returned HTTP {exc.code}", file=sys.stderr)
        except Exception as exc:
            print(f"[WARN] {gh_repo}: {exc}", file=sys.stderr)

        if not got_remote and local_ws and local_ws.is_dir():
            local_debs = find_local_deb(local_ws, local_dir)
            if local_debs:
                pool_dir.mkdir(parents=True, exist_ok=True)
                for deb in local_debs:
                    verify_deb_magic(deb)
                    dst = pool_dir / deb.name
                    shutil.copy2(deb, dst)
                    print(f"[LOCAL-FALLBACK] {pkg_name}: {dst.name} ({dst.stat().st_size} bytes)")
                    synced_count += 1

    print(f"Synced {synced_count} .deb package(s) into {repo_out / 'pool'}")
    return 0 if synced_count > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
