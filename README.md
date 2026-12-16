# BANYUX Official APT Repository (`banyux-apt-repo`)

Automated Debian/Ubuntu (`amd64`) APT repository aggregator and GitHub Pages publisher for **BANYUX OS** native desktop applications.

## Included Official Packages

| APT Package | Latest Version | GitHub Source Repository | Desktop ID | Description |
| :--- | :--- | :--- | :--- | :--- |
| `banyux-app-hub` | `0.1.4` | `muktiaji13/banyux-app-hub` | `org.banyux.AppHub` | Native Linux App Store & Package Updater |
| `banyux-browser` | `0.1.2` | `muktiaji13/banyux-browser` | `org.banyux.Browser` | Chromium/CEF Desktop Web Browser |
| `banyux-rust-browser` | `0.1.2` | `muktiaji13/banyux-rust-browser` | `org.banyux.RustBrowser` | Lightweight Pure-Rust Desktop Web Browser (Beta) |
| `banyux-files` | `0.1.2` | `muktiaji13/banyux-file-manager` | `org.banyux.FileManager` | Dual-Pane Native GTK4 File Manager (`Provides: banyux-file-manager`) |
| `banyux-terminal` | `0.1.3` | `muktiaji13/banyux-terminal` | `org.banyux.Terminal` | Fast Native PTY GTK4 Terminal Emulator |
| `banyux-flow` | `0.1.3` | `muktiaji13/banyux-flow` | `org.banyux.Flow` | Visual Workflow Automation Platform (MukutistSh Runtime) |
| `banyux-control-center` | `0.2.3` | `muktiaji13/banyux-control-center` | `org.banyux.ControlCenter` | System Control Center & Performance Tuner |
| `banyux-quick-action` | `0.1.3` | `muktiaji13/banyux-quick-action` | `org.banyux.QuickAction` | Instant Desktop Command & Action Launcher |
| `banyux-desktop-remote` | `0.1.3` | `muktiaji13/banyux-desktop-remote` | `org.banyux.DesktopRemote` | Low-Latency Encrypted Desktop & Android Remote |

---

## End-User Setup (Ubuntu 24.04+ / Debian 12+ / BANYUX OS)

```bash
curl -fsSL https://muktiaji13.github.io/banyux-apt-repo/install-repo.sh | sudo bash
sudo apt install -y banyux-app-hub banyux-browser banyux-rust-browser banyux-files \
  banyux-terminal banyux-flow banyux-control-center banyux-quick-action banyux-desktop-remote
```

Once added, new `.deb` packages published to `muktiaji13/banyux-*` GitHub Releases sync into this APT repository and appear in **BANYUX App Hub -> Updates** (`sudo apt update && sudo apt upgrade`).

---

## Repository Maintainer Setup

1. Create a public GitHub repository named `muktiaji13/banyux-apt-repo`.
2. In GitHub **Settings -> Pages**, set **Build and deployment -> Source** to **GitHub Actions**.
3. *(Recommended for persistent GPG key across rebuilds)* Generate an RSA-4096 signing key once and store the armored private key in repository secret `BANYUX_GPG_PRIVATE_KEY`:
   ```bash
   gpg --armor --export-secret-keys <KEY_ID>
   ```
4. Push `main`:
   ```bash
   git remote add origin git@github.com:muktiaji13/banyux-apt-repo.git
   git push -u origin main
   ```

## Local Build & Verification

Works on both Ubuntu and Arch Linux (zero `dpkg-scanpackages` dependency):

```bash
python3 scripts/sync-releases.py --local-workspace /home/mukti/Projects/SO
python3 scripts/build-apt-repo.py --repo-dir repo
```
