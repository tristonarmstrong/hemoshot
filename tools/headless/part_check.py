#!/usr/bin/env python3
"""Checks of the core with and without the recorder part: tools/headless/part_check.py [NAME...]

The core alone must work. With a fake recorder, the checks read the request that the core sends.
"""
import os, shutil, subprocess, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import loss_check as base

BUILD, CHECKS = os.path.join(base.ROOT, "build"), []
WANT = "the recorder is not installed"


def check(f): CHECKS.append(f); return f


def core(name, recorder=None, **settings):
    """A copy of the core in its own folder, with a fake recorder or with none."""
    h = base.Home("part-" + name, **settings)
    folder = os.path.join(h.dir, "app"); os.mkdir(folder)
    shutil.copy2(os.path.join(BUILD, "bloodshot"), folder)
    os.symlink(os.path.join(BUILD, "lib"), os.path.join(folder, "lib"))
    if recorder is not None:
        path = os.path.join(folder, "bloodshot-recorder")
        with open(path, "w") as f: f.write('#!/bin/sh\nfor a; do printf "%s|" "$a"; done >> "$HOME/asked"\n' + recorder)
        os.chmod(path, 0o755)
    base.APP = os.path.join(folder, "bloodshot")
    return h


def plain(h, *args):
    return subprocess.run([sys.executable, os.path.join(base.ROOT, "tools/mock-portal/run.py"), "ok", base.APP, *args],
                          env=h.env, capture_output=True, text=True, timeout=20)


@check
def core_alone_tells_that_the_recorder_is_missing():
    h = core("alone")
    for args in (["record"], ["record", "stop"], ["video", "x.mp4"]):
        got = plain(h, *args)
        assert got.returncode == 1 and WANT in got.stdout + got.stderr, (args, got.returncode, got.stderr)


@check
def core_alone_captures():
    h = core("alone-area", after_copy=False, after_save=True)
    # R does nothing without the recorder. S still saves.
    h.run("wait 2.5, move 200 100, down, move 600 400, up, wait 0.4, key r, wait 0.4, key s, wait 1", "area")
    assert len(h.files()) == 1 and not h.open and WANT not in h.text, h.files()


@check
def core_sends_each_request():
    h = core("ask", "")
    for args, want in ((["record"], "2|record|"), (["record", "pause"], "2|control|pause|"), (["video"], "2|video||"), (["video", "/a b.mp4"], "2|video|/a b.mp4|")):
        got = plain(h, *args)
        assert got.returncode == 0 and h.read("asked") == want, (h.read("asked"), got.stderr)
        os.remove(os.path.join(h.dir, "asked"))
    h.run("wait 2.5, move 200 100, down, move 600 400, up, wait 0.4, key r, wait 1", "area")
    words = (h.read("asked") or "").split("|")
    assert words[:2] == ["2", "record"] and len(words) == 12, words


@check
def core_reports_each_failure_once():
    got = plain(core("told", "echo 'bloodshot: my reason' >&2; exit 1"), "record")
    assert got.returncode == 1 and got.stderr.count("bloodshot:") == 1 and "my reason" in got.stderr, got.stderr
    got = plain(core("old", "exit 3"), "record")
    assert got.returncode == 1 and "another version" in got.stderr, got.stderr


# The real gsettings, shell and bus must not see these checks.
FAKES = {
    "gsettings": 'f="$HOME/enabled"; [ -f "$f" ] || echo "@as []" > "$f"\n'
                 'case "$1 $3" in\n"get enabled-extensions") cat "$f" ;;\n"set enabled-extensions") echo "$4" > "$f" ;;\n*) echo false ;;\nesac\n',
    "gnome-shell": 'echo "GNOME Shell 51.0"\n',
    "busctl": 'echo "b false"\n',
}


@check
def install_copies_the_extension_and_the_cli_uses_it():
    """A private PREFIX and HOME. The build in build/ must be current."""
    uuid = "bloodshot@klectr.dev"
    os.makedirs(os.path.join(BUILD, "part-check"), exist_ok=True)
    with tempfile.TemporaryDirectory(dir=os.path.join(BUILD, "part-check")) as top:
        home, prefix, bin = os.path.join(top, "home"), os.path.join(top, "prefix"), os.path.join(top, "bin")
        os.makedirs(home); os.makedirs(bin)
        for name, script in FAKES.items():
            with open(os.path.join(bin, name), "w") as f: f.write("#!/bin/sh\n" + script)
            os.chmod(os.path.join(bin, name), 0o755)
        env = {k: v for k, v in os.environ.items() if k not in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "DBUS_SESSION_BUS_ADDRESS")}
        env.update(HOME=home, PREFIX=prefix, PATH=bin + ":" + env["PATH"])
        def run(*command): return subprocess.run(command, cwd=base.ROOT, env=env, capture_output=True, text=True, timeout=600)
        got = run("./install.sh")
        assert got.returncode == 0 and "bloodshot extension install" in got.stdout, got.stderr[-400:]
        installed = os.path.join(home, ".local/share/gnome-shell/extensions", uuid)
        assert not os.path.exists(installed) and not os.path.exists(home + "/enabled"), "install.sh installed the extension"
        app, program = os.path.join(prefix, "lib/bloodshot"), os.path.join(prefix, "bin/bloodshot")
        assert os.access(app + "/tools/extension.sh", os.X_OK) and os.path.isfile(app + f"/extension/{uuid}/metadata.json")
        def ask(word):
            got = run(program, "extension", word)
            assert got.returncode == 0, (word, got.stderr)
            return got.stdout
        assert "not installed" in ask("status")
        assert "Log out" in ask("install") and os.path.isfile(installed + "/metadata.json")
        assert uuid in open(home + "/enabled").read()
        assert "not running" in ask("status")
        ask("remove")
        assert not os.path.exists(installed) and uuid not in open(home + "/enabled").read()
        # The program in build/ uses the repository.
        program = os.path.join(BUILD, "bloodshot")
        assert "not installed" in ask("status")
        got = run("./install.sh", "--remove")
        assert got.returncode == 0 and "extension.sh remove" in got.stdout
        assert not os.path.exists(app), os.listdir(app)


if __name__ == "__main__":
    bad = 0
    for f in CHECKS:
        if sys.argv[1:] and f.__name__ not in sys.argv[1:]: continue
        try: f(); print("ok  ", f.__name__, flush=True)
        except Exception as e: bad += 1; print("FAIL", f.__name__, repr(e)[:600], flush=True)
    sys.exit(1 if bad else 0)
