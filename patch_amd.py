#!/usr/bin/env python3
"""Atomically add/remove the optional mirror hook in an AMDY EAGI script."""

import argparse
import os
import shutil
import stat
import sys
import tempfile
import time


def patch(source):
    replacements = [
        (
            b"from websocket import create_connection\n",
            b"from websocket import create_connection\n"
            b"try:\n"
            b"    from pipeline_mirror import MirrorSender\n"
            b"except Exception:\n"
            b"    MirrorSender = None\n",
            "optional mirror import",
        ),
        (
            b"def process_audio_chunk(agi, ws, audio_buffer, vid=None):",
            b"def process_audio_chunk(agi, ws, audio_buffer, vid=None, mirror=None):",
            "audio chunk signature",
        ),
        (
            b"        # Send binary audio data to AMD service\n"
            b"        ws.send_binary(audio_buffer)",
            b"        # Best-effort nonblocking local handoff; network work runs in a child.\n"
            b"        if mirror is not None:\n"
            b"            try:\n"
            b"                mirror.offer(audio_buffer)\n"
            b"            except Exception:\n"
            b"                pass\n"
            b"        # Send binary audio data to AMD service\n"
            b"        ws.send_binary(audio_buffer)",
            "mirror offer point",
        ),
        (
            b"def process_audio_stream(agi, ws, channel, vid=None):",
            b"def process_audio_stream(agi, ws, channel, vid=None, mirror=None):",
            "audio stream signature",
        ),
        (
            b"    ws = None\n\n    try:\n",
            b"    ws = None\n    mirror = None\n\n    try:\n",
            "mirror lifecycle variable",
        ),
        (
            b"        # Setup audio processing\n        setup_audio_stream()\n",
            b"        # Start an isolated one-way mirror. Any failure is ignored.\n"
            b"        if MirrorSender is not None:\n"
            b"            try:\n"
            b"                mirror = MirrorSender(caller_name, caller_id)\n"
            b"            except Exception:\n"
            b"                mirror = None\n\n"
            b"        # Setup audio processing\n        setup_audio_stream()\n",
            "mirror process start",
        ),
        (
            b"        process_audio_stream(agi, ws, channel, vid)\n",
            b"        process_audio_stream(agi, ws, channel, vid, mirror)\n",
            "mirror stream argument",
        ),
        (
            b"    finally:\n"
            b"        # Always ensure WebSocket is properly closed\n"
            b"        cleanup_websocket(ws)\n",
            b"    finally:\n"
            b"        # Stop the isolated mirror without waiting on its network work.\n"
            b"        if mirror is not None:\n"
            b"            try:\n"
            b"                mirror.close()\n"
            b"            except Exception:\n"
            b"                pass\n"
            b"        # Always ensure WebSocket is properly closed\n"
            b"        cleanup_websocket(ws)\n",
            "mirror cleanup",
        ),
    ]
    if b"from pipeline_mirror import MirrorSender" in source:
        raise ValueError("mirror hook is already present")
    for old, new, label in replacements:
        count = source.count(old)
        if count != (2 if label == "audio chunk call sites" else 1):
            raise ValueError("expected one match for %s; got %d" % (label, count))
        source = source.replace(old, new, 1)
    old_call = b"process_audio_chunk(agi, ws, audio_buffer, vid)"
    if source.count(old_call) != 2:
        raise ValueError("expected two audio chunk call sites")
    source = source.replace(
        old_call,
        b"process_audio_chunk(agi, ws, audio_buffer, vid, mirror)",
    )
    return source


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("amd_script", help="path to the AMDY EAGI Python script")
    parser.add_argument("--backup", help="backup destination; defaults to a timestamped sibling")
    args = parser.parse_args()

    script = os.path.abspath(args.amd_script)
    with open(script, "rb") as stream:
        original = stream.read()
    updated = patch(original)

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    backup = args.backup or (script + ".pre-aova-mirror-" + stamp)
    if os.path.exists(backup):
        raise SystemExit("backup already exists: " + backup)
    shutil.copy2(script, backup)

    directory = os.path.dirname(script)
    fd, temp_path = tempfile.mkstemp(prefix=".amd-mirror-", dir=directory)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(updated)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temp_path, stat.S_IMODE(os.stat(script).st_mode))
        os.replace(temp_path, script)
        compile(updated, script, "exec")
    except Exception:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        shutil.copy2(backup, script)
        raise

    print("Updated: " + script)
    print("Backup: " + backup)


if __name__ == "__main__":
    main()
