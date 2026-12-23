# Asterisk AMD audio mirror installer

This installs an optional, one-way audio mirror alongside an existing AMDY
`amd.py` script. The original AMDY WebSocket continues to handle call verdicts.
Mirror sending runs in a separate child process and does not wait for the mirror
server's response. Audio transmission is capped at 5 seconds per call.

## One-line install

Run this on the dialer as a user with sudo access. Replace the placeholder with
a dedicated API key for this dialer:

```sh
curl -fsSL https://raw.githubusercontent.com/asad0406/audio_mirror/main/install.sh | sudo sh -s -- 'YOUR_CLIENT_API_KEY'
```

The installer requires `curl`, `/usr/bin/python3`, and Python's
`websocket-client` package. It uses `/var/lib/asterisk/agi-bin/amd.py` by
default. To choose another AMD script path, run the downloaded `install.sh`
with `AMD_SCRIPT` set in the root environment.

The installer writes the API key to `/etc/amdy-pipeline.key` with owner `root`
and mode `0600`, installs `pipeline_mirror.py` beside `amd.py`, makes a
timestamped backup, and adds the optional mirror hook atomically. It does not
change Asterisk's dialplan or reload Asterisk. The mirror endpoint is set in
`pipeline_mirror.py` to `wss://amd.aovadial.com:8443/ws/pipeline`.

The detached client helper writes connection, byte-count, completion, and
failure events to `/var/log/asterisk/pipeline_mirror.log`. The log rotates at
5 MiB and retains four backups. It records VIDs and sent-byte counts, but not
caller IDs or API keys. Follow it with:

```sh
tail -F /var/log/asterisk/pipeline_mirror.log
```

Uninstalling the mirror leaves the log files in place.

## Test from the dialer

Run the client-side end-to-end check after installation. It reads the key from
`/etc/amdy-pipeline.key`, validates TLS, sends a generated 0.7 second tone, and
prints the pipeline's final response. It uses a `TEST-...` VID and does not
touch a live call. The test can create a test call row (and an audio file if
the client is configured to save audio).

```sh
curl -fsSL https://raw.githubusercontent.com/asad0406/audio_mirror/main/test_connection.py | sudo python3 -
```

To send a WAV sample instead, download the script and run it with
`--audio /path/to/sample.wav`. WAV input must be mono, 8 kHz, 16-bit PCM, and
no longer than five seconds.

## Remove

The uninstaller automatically selects the newest timestamped backup for the
default AMD script path:

```sh
curl -fsSL https://raw.githubusercontent.com/asad0406/audio_mirror/main/uninstall_mirror.sh | sudo sh
```

You can still pass a specific backup path as the first argument. The
uninstaller restores the AMD script and removes the helper and local key.
Revoke the per-dialer API key in the pipeline admin interface separately.

## API key handling

The one-line command passes the key as a shell argument, as requested. Shell
history or process listings may briefly expose command arguments. Use a
per-dialer key and rotate it if needed after installation.
