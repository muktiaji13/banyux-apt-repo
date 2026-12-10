#!/usr/bin/env bash
# Official 1-command BANYUX APT Repository installer for BANYUX OS, Ubuntu 24.04+, Debian 12+, and Linux Mint 22+
# Usage: curl -fsSL https://muktiaji13.github.io/banyux-apt-repo/install-repo.sh | sudo bash
set -euo pipefail

REPO_URL="${BANYUX_APT_URL:-https://muktiaji13.github.io/banyux-apt-repo}"
KEYRING_PATH="/usr/share/keyrings/banyux-archive-keyring.gpg"
LIST_PATH="/etc/apt/sources.list.d/banyux.list"

if [[ "$(id -u)" -ne 0 ]]; then
    echo "Error: Run this repository setup script with sudo/root privileges:" >&2
    echo "  curl -fsSL ${REPO_URL}/install-repo.sh | sudo bash" >&2
    exit 1
fi

if ! command -v apt-get >/dev/null 2>&1; then
    echo "Error: apt-get not found. This script is intended for Debian/Ubuntu/BANYUX OS systems." >&2
    exit 1
fi

mkdir -p /usr/share/keyrings /etc/apt/sources.list.d

TMP_KEY="$(mktemp)"
trap 'rm -f "${TMP_KEY}"' EXIT

if curl -fsSL "${REPO_URL}/banyux-archive-keyring.gpg" -o "${TMP_KEY}" 2>/dev/null && [[ -s "${TMP_KEY}" ]]; then
    install -m 0644 "${TMP_KEY}" "${KEYRING_PATH}"
    echo "deb [arch=amd64 signed-by=${KEYRING_PATH}] ${REPO_URL} stable main" > "${LIST_PATH}"
    echo "[BANYUX APT] Installed GPG keyring to ${KEYRING_PATH}"
else
    echo "deb [arch=amd64 trusted=yes] ${REPO_URL} stable main" > "${LIST_PATH}"
    echo "[BANYUX APT] Configured APT source at ${LIST_PATH}"
fi
chmod 0644 "${LIST_PATH}"

apt-get update -o Dir::Etc::sourcelist="${LIST_PATH}" -o Dir::Etc::sourceparts="-" -o APT::Get::List-Cleanup="0" || apt-get update

echo "[BANYUX APT] Official BANYUX APT Repository is now active!"
echo "Install BANYUX desktop apps anytime via BANYUX App Hub or:"
echo "  sudo apt install banyux-app-hub banyux-browser banyux-files banyux-terminal banyux-flow banyux-control-center banyux-quick-action banyux-desktop-remote"
