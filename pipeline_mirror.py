#!/usr/bin/python3
"""Best-effort one-way audio mirror worker for an AMD AGI process."""

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import socket
import time

import websocket

ENDPOINT = (
    "wss://amd.aovadial.com:8443/ws/pipeline"
    "?sample_rate=8000&channels=1&encoding=pcm_s16le"
    "&include_realtime=false&idle_finalize_ms=800"
)
MAX_BYTES = 5 * 8000 * 2
STOP = b"__AOVA_MIRROR_STOP__"
KEY_FILE = "/etc/amdy-pipeline.key"
LOG_FILE = "/var/log/asterisk/pipeline_mirror.log"


def get_logger():
    """Set up bounded client-side logging in the detached worker only."""
    logger = logging.getLogger("aova.pipeline_mirror")
    if logger.handlers:
        return logger
    # The helper is launched under the Asterisk account. New files and rotated
    # backups must not become world-readable because entries contain call VIDs.
    old_umask = os.umask(0o077)
    try:
        handler = RotatingFileHandler(
            LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=4, encoding="utf-8"
        )
    finally:
        os.umask(old_umask)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


def safe_vid(vid):
    return str(vid or "Unknown").replace("\r", " ").replace("\n", " ")[:128]


def worker(fd, vid, caller_id):
    ipc = socket.socket(fileno=fd)
    ipc.settimeout(0.5)
    ws = None
    total = 0
    started_at = time.time()
    log = None
    vid = safe_vid(vid)
    try:
        try:
            log = get_logger()
            log.info("event=worker_start vid=%s", vid)
        except Exception:
            # Logging must never block or break AMDY's original call path.
            log = None
        with open(KEY_FILE, "r") as key_stream:
            api_key = key_stream.read().strip()
        if not api_key:
            if log:
                log.error("event=mirror_failed vid=%s reason=empty_api_key", vid)
            return
        ws = websocket.create_connection(
            ENDPOINT,
            timeout=4,
            header=["X-API-Key: " + api_key],
        )
        ws.settimeout(0.25)
        if log:
            log.info("event=websocket_connected vid=%s", vid)
        start = {
            "type": "start",
            "vid": vid or "Unknown",
            "caller_id": caller_id or "Unknown",
            "sampleRate": 8000,
            "channels": 1,
            "encoding": "pcm_s16le",
            "includeRealtime": False,
        }
        ws.send(json.dumps(start))
        while time.time() - started_at < 30:
            try:
                packet = ipc.recv(256 * 1024)
            except socket.timeout:
                continue
            if packet == STOP:
                break
            if not packet:
                break
            remaining = MAX_BYTES - total
            if remaining <= 0:
                continue
            packet = packet[:remaining - (remaining % 2)]
            if packet:
                ws.send_binary(packet)
                total += len(packet)
        try:
            ws.send(json.dumps({"type": "stop"}))
            time.sleep(0.35)
            if log:
                log.info("event=mirror_complete vid=%s sent_bytes=%d duration_ms=%d",
                         vid, total, int((time.time() - started_at) * 1000))
        except Exception as exc:
            if log:
                log.error("event=stop_send_failed vid=%s error_type=%s",
                          vid, type(exc).__name__)
    except Exception as exc:
        # Mirroring is best effort. Never report failures through the AMD channel.
        if log:
            log.error("event=mirror_failed vid=%s sent_bytes=%d error_type=%s",
                      vid, total, type(exc).__name__)
    finally:
        if ws is not None:
            try:
                ws.sock.close()
            except Exception:
                pass
        try:
            ipc.close()
        except Exception:
            pass


class MirrorSender(object):
    """Bounded nonblocking datagram handoff; network work stays in a child."""

    def __init__(self, vid, caller_id):
        parent_sock, child_sock = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        parent_sock.setblocking(False)
        devnull = open(os.devnull, "wb")
        try:
            child = __import__("subprocess").Popen(
                ["/usr/bin/python3", __file__, "--worker",
                 str(child_sock.fileno()), str(vid or "Unknown"),
                 str(caller_id or "Unknown")],
                stdin=devnull,
                stdout=devnull,
                stderr=devnull,
                close_fds=True,
                pass_fds=(child_sock.fileno(),),
            )
        except Exception:
            parent_sock.close()
            child_sock.close()
            devnull.close()
            raise
        child_sock.close()
        devnull.close()
        self.sock = parent_sock
        self.process = child
        self.offered = 0
        self.limit = MAX_BYTES

    def offer(self, audio):
        remaining = self.limit - self.offered
        if remaining <= 0:
            return
        packet = audio[:remaining - (remaining % 2)]
        if not packet:
            return
        self.offered += len(packet)
        try:
            self.sock.send(packet)
        except (OSError, socket.error):
            pass

    def close(self):
        try:
            self.sock.send(STOP)
        except (OSError, socket.error):
            pass
        try:
            self.sock.close()
        except Exception:
            pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("fd", nargs="?", type=int)
    parser.add_argument("vid", nargs="?", default="Unknown")
    parser.add_argument("caller_id", nargs="?", default="Unknown")
    args = parser.parse_args()
    if args.worker and args.fd is not None:
        worker(args.fd, args.vid, args.caller_id)


if __name__ == "__main__":
    main()
