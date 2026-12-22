#!/bin/sh
set -eu

AMD_SCRIPT=${AMD_SCRIPT:-/var/lib/asterisk/agi-bin/amd.py}
KEY_FILE=${KEY_FILE:-/etc/amdy-pipeline.key}
HELPER_PATH="$(dirname -- "$AMD_SCRIPT")/pipeline_mirror.py"
BACKUP=${1:-}

if [ "$(id -u)" -ne 0 ]; then
    echo "Run as root on the dialer." >&2
    exit 1
fi
if [ -z "$BACKUP" ]; then
    for candidate in "$AMD_SCRIPT".pre-aova-mirror-*; do
        [ -f "$candidate" ] || continue
        if [ -z "$BACKUP" ] || [ "$candidate" -nt "$BACKUP" ]; then
            BACKUP=$candidate
        fi
    done
fi
if [ -z "$BACKUP" ] || [ ! -f "$BACKUP" ]; then
    echo "Usage: $0 /path/to/amd.py.pre-aova-mirror-TIMESTAMP" >&2
    exit 2
fi
if [ ! -f "$AMD_SCRIPT" ]; then
    echo "AMD script not found: $AMD_SCRIPT" >&2
    exit 1
fi

restore_tmp="${AMD_SCRIPT}.restore.$$"
cp -p "$BACKUP" "$restore_tmp"
mv -f "$restore_tmp" "$AMD_SCRIPT"
rm -f "$HELPER_PATH" "$KEY_FILE"
echo "Restored AMD script from $BACKUP"
echo "Removed mirror helper and local key. No dialplan reload is needed."
echo "Revoke this dialer's API key in the pipeline admin panel to disable it server-side."
