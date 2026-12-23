#!/usr/bin/env python3
"""Send a short test clip over the authenticated pipeline WebSocket."""

import argparse
import datetime as dt
import json
import math
import ssl
import struct
import sys
import wave
from pathlib import Path

try:
    import websocket
except ImportError:
    print("Missing dependency: install Python package websocket-client.", file=sys.stderr)
    raise SystemExit(2)


DEFAULT_URL = (
    "wss://amd.aovadial.com:8443/ws/pipeline"
    "?sample_rate=8000&channels=1&encoding=pcm_s16le"
    "&include_realtime=false&idle_finalize_ms=800"
)
DEFAULT_KEY_FILE = "/etc/amdy-pipeline.key"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--key-file", default=DEFAULT_KEY_FILE)
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--audio", help="optional mono 8 kHz 16-bit PCM WAV, at most 5 seconds")
    parser.add_argument("--vid", help="test VID (defaults to a timestamped TEST-... VID)")
    args = parser.parse_args()

    try:
        api_key = Path(args.key_file).read_text(encoding="utf-8").strip()
    except OSError as exc:
        print("Cannot read API key file {}: {}".format(args.key_file, exc), file=sys.stderr)
        return 2
    if not api_key:
        print("API key file is empty.", file=sys.stderr)
        return 2

    if args.audio:
        try:
            with wave.open(args.audio, "rb") as wav:
                if (wav.getnchannels(), wav.getframerate(), wav.getsampwidth(), wav.getcomptype()) != (1, 8000, 2, "NONE"):
                    raise ValueError("WAV must be mono, 8 kHz, 16-bit PCM")
                audio = wav.readframes(wav.getnframes())
        except (OSError, wave.Error, ValueError) as exc:
            print("Cannot read test WAV: {}".format(exc), file=sys.stderr)
            return 2
    else:
        # A local 700 ms tone exercises the audio path without using a call recording.
        frames = [int(5000 * math.sin(2 * math.pi * 440 * n / 8000)) for n in range(5600)]
        audio = struct.pack("<" + "h" * len(frames), *frames)
    if not audio or len(audio) > 5 * 8000 * 2:
        print("Test audio must be non-empty and no longer than 5 seconds.", file=sys.stderr)
        return 2

    vid = args.vid or "TEST-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    ws = None
    try:
        ws = websocket.create_connection(
            args.url,
            timeout=args.timeout,
            header=["X-API-Key: " + api_key],
            sslopt={"cert_reqs": ssl.CERT_REQUIRED},
        )
        ws.send(json.dumps({
            "type": "start",
            "vid": vid,
            "caller_id": "PIPELINE-TEST",
            "sampleRate": 8000,
            "channels": 1,
            "encoding": "pcm_s16le",
            "includeRealtime": False,
        }))
        ws.send_binary(audio)
        ws.send(json.dumps({"type": "stop"}))
        print("Sent {:.3f}s test audio (VID {}). Waiting for final...".format(len(audio) / 16000, vid))
        ws.settimeout(max(args.timeout, 20.0))
        while True:
            message = ws.recv()
            if not isinstance(message, str):
                continue
            try:
                payload = json.loads(message)
            except json.JSONDecodeError:
                print(message)
                continue
            if payload.get("type") == "final":
                print("Pipeline test: OK")
                print(json.dumps(payload, indent=2, ensure_ascii=False))
                return 0
            if payload.get("type") == "error":
                print("Pipeline returned an error:", payload.get("message", "unknown error"), file=sys.stderr)
                return 1
    except Exception as exc:
        print("Pipeline connection failed: {}: {}".format(type(exc).__name__, exc), file=sys.stderr)
        return 1
    finally:
        if ws is not None:
            ws.close()


if __name__ == "__main__":
    raise SystemExit(main())
