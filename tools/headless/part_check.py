#!/usr/bin/env python3
"""Checks of the core with and without the recorder part: tools/headless/part_check.py [NAME...]

The core alone must work. With a fake recorder, the checks read the request that the core sends.
"""
import os, shutil, subprocess, sys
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
    for args, want in ((["record"], "1|record|"), (["record", "pause"], "1|control|pause|"), (["video"], "1|video||"), (["video", "/a b.mp4"], "1|video|/a b.mp4|")):
        got = plain(h, *args)
        assert got.returncode == 0 and h.read("asked") == want, (h.read("asked"), got.stderr)
        os.remove(os.path.join(h.dir, "asked"))
    h.run("wait 2.5, move 200 100, down, move 600 400, up, wait 0.4, key r, wait 1", "area")
    words = (h.read("asked") or "").split("|")
    assert words[:2] == ["1", "record"] and len(words) == 12, words


@check
def core_reports_each_failure_once():
    got = plain(core("told", "echo 'bloodshot: my reason' >&2; exit 1"), "record")
    assert got.returncode == 1 and got.stderr.count("bloodshot:") == 1 and "my reason" in got.stderr, got.stderr
    got = plain(core("old", "exit 3"), "record")
    assert got.returncode == 1 and "another version" in got.stderr, got.stderr


if __name__ == "__main__":
    bad = 0
    for f in CHECKS:
        if sys.argv[1:] and f.__name__ not in sys.argv[1:]: continue
        try: f(); print("ok  ", f.__name__, flush=True)
        except Exception as e: bad += 1; print("FAIL", f.__name__, repr(e)[:600], flush=True)
    sys.exit(1 if bad else 0)
