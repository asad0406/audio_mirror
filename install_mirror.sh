#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
AMD_SCRIPT=${AMD_SCRIPT:-/var/lib/asterisk/agi-bin/amd.py}
KEY_FILE=${KEY_FILE:-/etc/amdy-pipeline.key}
HELPER_PATH="$(dirname -- "$AMD_SCRIPT")/pipeline_mirror.py"
LOG_FILE=/var/log/asterisk/pipeline_mirror.log

if [ "$(id -u)" -ne 0 ]; then
    echo "Run as root on the dialer." >&2
    exit 1
fi
if [ ! -f "$AMD_SCRIPT" ]; then
    echo "AMD script not found: $AMD_SCRIPT" >&2
    exit 1
fi
if grep -q 'from pipeline_mirror import MirrorSender' "$AMD_SCRIPT"; then
    echo "Mirror hook already exists in $AMD_SCRIPT" >&2
    exit 1
fi
if ! /usr/bin/python3 -c 'import websocket' >/dev/null 2>&1; then
    echo "python3 websocket-client is required; install it in the dialer Python environment." >&2
    exit 1
fi

if [ -n "${AOVA_MIRROR_API_KEY:-}" ]; then
    api_key=$AOVA_MIRROR_API_KEY
else
    printf 'Pipeline API key: ' >&2
    stty -echo
    IFS= read -r api_key
    stty echo
    printf '\n' >&2
fi
if [ -z "$api_key" ]; then
    echo "API key is required." >&2
    exit 1
fi

key_tmp="${KEY_FILE}.tmp.$$"
trap 'rm -f "$key_tmp"' EXIT HUP INT TERM
umask 077
printf '%s\n' "$api_key" > "$key_tmp"
unset api_key AOVA_MIRROR_API_KEY
chown root:root "$key_tmp"
chmod 600 "$key_tmp"
install -o root -g root -m 755 "$SCRIPT_DIR/pipeline_mirror.py" "$HELPER_PATH"
mv -f "$key_tmp" "$KEY_FILE"

# The detached helper runs as the Asterisk/AGI account, so prepare a private
# log file it can append to. Keep existing log contents during reinstalls.
LOG_DIR=$(dirname -- "$LOG_FILE")
mkdir -p "$LOG_DIR"
if id asterisk >/dev/null 2>&1; then
    LOG_OWNER=asterisk
    LOG_GROUP=$(id -gn asterisk)
else
    LOG_OWNER=$(stat -c '%U' "$AMD_SCRIPT")
    LOG_GROUP=$(stat -c '%G' "$AMD_SCRIPT")
fi
if [ ! -e "$LOG_FILE" ]; then
    install -o "$LOG_OWNER" -g "$LOG_GROUP" -m 0640 /dev/null "$LOG_FILE"
else
    chown "$LOG_OWNER:$LOG_GROUP" "$LOG_FILE"
    chmod 0640 "$LOG_FILE"
fi

if ! /usr/bin/python3 "$SCRIPT_DIR/patch_amd.py" "$AMD_SCRIPT"; then
    rm -f "$HELPER_PATH" "$KEY_FILE"
    exit 1
fi
/usr/bin/python3 -c "p='$AMD_SCRIPT'; compile(open(p,'rb').read(),p,'exec')"
echo "Mirror installed. No dialplan reload is needed."
echo "AMD script: $AMD_SCRIPT"
echo "Helper: $HELPER_PATH"
echo "Key file: $KEY_FILE"
echo "Client log: $LOG_FILE (rotates at 5 MiB; keeps 4 backups)"
