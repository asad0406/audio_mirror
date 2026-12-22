#!/bin/sh
set -eu

BASE_URL='https://raw.githubusercontent.com/asad0406/audio_mirror/main'
API_KEY=${1:-}

if [ "$(id -u)" -ne 0 ]; then
    echo 'Run this installer as root (for example, with sudo).' >&2
    exit 1
fi
if [ -z "$API_KEY" ]; then
    echo "Usage: curl -fsSL $BASE_URL/install.sh | sudo sh -s -- 'CLIENT_API_KEY'" >&2
    exit 2
fi
if ! command -v curl >/dev/null 2>&1; then
    echo 'curl is required.' >&2
    exit 1
fi

WORK_DIR=$(mktemp -d)
trap 'rm -rf "$WORK_DIR"' EXIT HUP INT TERM
for file in install_mirror.sh patch_amd.py pipeline_mirror.py; do
    curl -fsSL "$BASE_URL/$file" -o "$WORK_DIR/$file"
done
chmod 700 "$WORK_DIR/install_mirror.sh"
AOVA_MIRROR_API_KEY=$API_KEY /bin/sh "$WORK_DIR/install_mirror.sh"
unset API_KEY AOVA_MIRROR_API_KEY
