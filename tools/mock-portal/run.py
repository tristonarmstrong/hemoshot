#!/usr/bin/env python3
"""Runs a program against a fake desktop portal on a private bus.

  tools/mock-portal/run.py                      build bus-probe and run all checks
  tools/mock-portal/run.py MODE COMMAND...      run COMMAND with the mock in MODE

Modes: ok, early (Response before the reply), old-path (other request path), cancel, deny,
error (D-Bus error), timeout (no Response), end-cast (the desktop stops the cast), none (no portal),
live (a real cast of the headless mutter; use tools/headless/live.sh).
"""
import contextlib
import os
import subprocess
import sys
import tempfile
import time
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PROBE = os.path.join(ROOT, "build", "bus-probe")

# There is no service directory on purpose. This bus can never start the real portal.
CONFIG = """<busconfig>
<type>session</type>
<listen>unix:path={dir}/bus</listen>
<auth>EXTERNAL</auth>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy>
</busconfig>"""


@contextlib.contextmanager
def private_bus(mode):
    """Gives the environment for a client, and the path of the mock's log."""
    children = []
    with tempfile.TemporaryDirectory(prefix="bs mock ") as tmp:
        os.mkdir(os.path.join(tmp, "out"))
        config, log = os.path.join(tmp, "bus.conf"), os.path.join(tmp, "log")
        with open(config, "w") as f:
            f.write(CONFIG.format(dir=quote(tmp)))
        try:
            daemon = subprocess.Popen(
                ["dbus-daemon", f"--config-file={config}", "--nofork", "--print-address"], stdout=subprocess.PIPE, text=True)
            children.append(daemon)
            address = daemon.stdout.readline().strip()
            if not address:
                sys.exit("dbus-daemon did not start")
            env = dict(os.environ, DBUS_SESSION_BUS_ADDRESS=address, BLOODSHOT_MOCK="1")
            with open(log, "w") as err:
                if mode != "none":
                    mock = subprocess.Popen(
                        [sys.executable, os.path.join(HERE, "portal.py"), "--mode", mode, "--out", os.path.join(tmp, "out")],
                        env=env, stdout=subprocess.PIPE, stderr=err, text=True)
                    children.append(mock)
                    if mock.stdout.readline().strip() != "ready":
                        sys.exit("the mock portal did not start: " + open(log).read())
                yield env, log
        finally:
            for child in reversed(children):
                child.terminate()
                child.wait()


# mode, arguments, exit status, text in the output, text in the mock's log
CAST = "node 42 size 1920x1080 at -1920,0 token token-2"
CHECKS = [
    ("ok", ["version"], 0, "Screenshot 5 ScreenCast 5", ""),
    ("ok", ["open"], 0, "file /tmp/none.png", "call OpenFile"),
    ("ok", ["save"], 0, "file /tmp/none.png", "call SaveFile"),
    ("early", ["open"], 0, "file /tmp/none.png", ""),
    ("old-path", ["open"], 0, "file /tmp/none.png", ""),
    ("cancel", ["open"], 1, "", ""),
    ("timeout", ["open"], 0, "file none", "closed Request"),
    ("ok", ["screenshot"], 0, "Screenshot é 1.png", "'interactive': False"),
    ("ok", ["screenshot", "interactive"], 0, "Screenshot é 1.png", "'interactive': True"),
    ("early", ["screenshot"], 0, "Screenshot é 1.png", ""),
    ("old-path", ["screenshot"], 0, "Screenshot é 1.png", ""),
    ("cancel", ["screenshot"], 1, "error: cancelled", ""),
    ("deny", ["screenshot"], 1, "error: the portal refused the request", ""),
    ("error", ["screenshot"], 1, "refused the request: the mock does not allow this", ""),
    ("timeout", ["screenshot"], 1, "error: the time limit passed", "closed Request"),
    ("none", ["screenshot"], 1, "ServiceUnknown", ""),
    ("ok", ["cast"], 0, CAST + "\nended false", "'types': 3, 'multiple': False, 'cursor_mode': 2, 'persist_mode': 2, 'handle_token'"),
    ("ok", ["cast", "token-1"], 0, CAST, "'restore_token': 'token-1'"),
    ("ok", ["cast"], 0, CAST, "closed Session"),
    ("early", ["cast"], 0, CAST, ""),
    ("cancel", ["cast"], 1, "error: cancelled", ""),
    ("timeout", ["cast"], 1, "error: the time limit passed", "closed Request"),
    ("end-cast", ["cast-wait"], 0, CAST + "\nended true", ""),
    ("ok", ["notify"], 0, "notification 17", "'a &lt; b &amp; c'"),
]


def run_checks():
    subprocess.run([os.path.join(ROOT, "tools", "probe"), "bus.probe.main", PROBE], cwd=ROOT, check=True)
    bad = 0
    for mode, args, status, text, logged in CHECKS:
        with private_bus(mode) as (env, log):
            env["PROBE_TIMEOUT_MS"] = "600" if mode == "timeout" else "5000"
            start = time.monotonic()
            got = subprocess.run([PROBE, *args], env=env, capture_output=True, text=True, timeout=20)
            took = time.monotonic() - start
            out = got.stdout
            why = []
            if got.returncode != status:
                why.append(f"exit status {got.returncode}, not {status}")
            if text not in out:
                why.append(f"no {text!r} in the output")
            if logged not in open(log).read():
                why.append(f"no {logged!r} in the mock log")
            if out.startswith("path ") and not os.path.isfile(out[5:].rstrip("\n")):
                why.append("the image file does not exist")
            if mode == "timeout" and not 0.5 < took < 2:
                why.append(f"it took {took:.1f} s")
            print("FAIL" if why else "ok  ", mode, *args)
            if why:
                bad += 1
                print("    " + "; ".join(why), out, got.stderr, open(log).read(), sep="\n    ")
    print(f"{len(CHECKS) - bad} of {len(CHECKS)} checks passed")
    return 1 if bad else 0


def main():
    if len(sys.argv) == 1:
        return run_checks()
    if len(sys.argv) < 3 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    with private_bus(sys.argv[1]) as (env, log):
        status = subprocess.run(sys.argv[2:], env=env).returncode
        sys.stderr.write(open(log).read())
        return status


if __name__ == "__main__":
    sys.exit(main())
