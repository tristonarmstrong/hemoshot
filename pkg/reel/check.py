#!/usr/bin/env python3
"""End to end checks of `pkg/reel` without a display, a screen, a microphone or the real portal.

  tools/b build reel.probe.main -o build/reel-probe
  python3 pkg/reel/check.py [PROBE] [NAME...]

It runs the probe with `tools/mock-portal/run.py`. Test pictures and tones take the place of the
devices. Each check has its own folder, and the script removes all of them at the end.
"""
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MOCK = os.path.join(ROOT, "tools", "mock-portal", "run.py")
CHECKS = []


def check(f):
    CHECKS.append(f)
    return f


def environment(folder):
    run = os.path.join(folder, "run")
    os.makedirs(run, mode=0o700, exist_ok=True)
    return dict(os.environ, XDG_RUNTIME_DIR=run, LD_LIBRARY_PATH=os.path.join(ROOT, "build", "lib"), SDL_AUDIODRIVER="dummy")


def children(folder):
    """The processes that have the folder in their command line, except the mock and the probe."""
    found = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            words = open(f"/proc/{pid}/cmdline", "rb").read().split(b"\0")
        except OSError:
            continue
        name = os.path.basename(words[0])
        if name in (b"gst-launch-1.0", b"ffmpeg", b"ffplay") and any(folder.encode() in w for w in words):
            found.append(int(pid))
    return found


class Take:
    """One run of the probe."""

    def __init__(self, folder, mode, *args, wrap=()):
        self.folder = folder
        self.out = os.path.join(folder, "video files")
        os.makedirs(self.out, exist_ok=True)
        self.process = subprocess.Popen(
            [*wrap, sys.executable, MOCK, mode, "timeout", "-k", "5", "90", PROBE, args[0], self.out, *args[1:]],
            env=environment(folder), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=ROOT)
        self.lines = []
        self.reader = threading.Thread(target=lambda: self.lines.extend(l.rstrip("\n") for l in self.process.stdout))
        self.reader.start()

    def end(self):
        self.log = self.process.stderr.read()
        self.process.wait(timeout=60)
        self.reader.join()
        time.sleep(0.1)
        left = children(self.folder)
        assert not left, f"processes that still run: {left}"
        return self

    def files(self):
        return sorted(os.listdir(self.out))

    def last(self):
        return self.lines[-1] if self.lines else ""


def wait_child(folder, limit=8):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        found = [p for p in children(folder) if b"location=" in open(f"/proc/{p}/cmdline", "rb").read()]
        if found:
            return found[0]
        time.sleep(0.05)
    raise AssertionError("the recorder did not start")


def control(folder, word):
    got = subprocess.run([PROBE, "control", word], env=environment(folder), capture_output=True, text=True, timeout=10)
    return got.stdout.strip()


def probe(path):
    got = subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams", path], capture_output=True, text=True, check=True)
    data = json.loads(got.stdout)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    return {"s": float(data["format"]["duration"]), "size": (video["width"], video["height"]), "codecs": sorted(s["codec_name"] for s in data["streams"])}


def near(a, b, slack=0.5):
    assert abs(a - b) <= slack, f"{a} is not near {b}"


@check
def engine_pause(folder):
    t = Take(folder, "ok", "engine", "script=go,1500,pause,800,pause,1500,stop", "mic=1").end()
    assert t.files() == ["take.mp4"], t.files()
    got = probe(os.path.join(t.out, "take.mp4"))
    near(got["s"], 2.8)
    assert got["codecs"] == ["aac", "h264"], got
    assert "closed Session" in t.log


@check
def engine_area_webm_restart(folder):
    t = Take(folder, "ok", "engine", "script=go,1200,restart,1200,stop", "area=1", "format=webm", "size=1920x1080", "sound=1").end()
    assert t.files() == ["take.webm"], t.files()
    got = probe(os.path.join(t.out, "take.webm"))
    near(got["s"], 1.0)
    assert got["size"] == (600, 300) and got["codecs"] == ["opus", "vp8"], got


@check
def engine_refusals(folder):
    for mode, words in [("cancel", "closed the desktop's dialog"), ("deny", "did not allow"), ("none", "portal failed")]:
        t = Take(folder, mode, "engine", "script=go,500,stop").end()
        assert t.last().startswith("Failed ") and words in t.last() and "token=old" in t.last(), t.lines
        assert t.files() == []


@check
def engine_wrong_screen(folder):
    """The area is not on the screen, so the next try must ask for the screen again."""
    t = Take(folder, "ok", "engine", "script=go,900,stop", "area=1", "size=640x360").end()
    assert "not on the screen" in t.last() and "token-2" not in t.last() and t.files() == [], t.lines


@check
def engine_desktop_ends_cast(folder):
    t = Take(folder, "end-cast", "engine", "script=go,8000,stop").end()
    assert t.last().startswith("Saved "), t.lines
    assert t.files() == ["take.mp4"] and probe(os.path.join(t.out, "take.mp4"))["s"] > 0.2


@check
def engine_discard_and_early_stop(folder):
    for script in ["go,900,discard", "stop", "discard", "go,900,pause,300,discard"]:
        t = Take(folder, "ok", "engine", f"script={script}").end()
        assert t.last().startswith("Dropped token=token-2"), t.lines
        assert t.files() == [], t.files()


@check
def engine_window_gone(folder):
    t = Take(folder, "ok", "engine", "script=go,1200,close").end()
    assert t.last().startswith("Saved ") and t.files() == ["take.mp4"], t.lines


@check
def engine_recorder_dies(folder):
    t = Take(folder, "ok", "engine", "script=go,9000,stop")
    pid = wait_child(folder)
    time.sleep(4)
    os.kill(pid, signal.SIGKILL)
    t.end()
    assert t.last().startswith("Saved ") and "stopped early" in t.last(), t.lines
    assert t.files() == ["take.mp4"], t.files()
    assert probe(os.path.join(t.out, "take.mp4"))["s"] >= 2


@check
def engine_bad_pipeline(folder):
    t = Take(folder, "ok", "engine", "script=go,1500,stop", "broken=1").end()
    assert t.last().startswith("Failed ") and "no-such-element" in t.last(), t.lines
    assert t.files() == [], t.files()


@check
def engine_control_and_busy(folder):
    t = Take(folder, "ok", "engine", "script=go,9000,stop")
    wait_child(folder)
    time.sleep(1)
    assert control(folder, "pause") == "done"
    second = Take(folder, "ok", "engine", "script=go,500,stop", "stem=second").end()
    assert "a recording runs already" in second.last(), second.lines
    assert control(folder, "pause") == "done"
    time.sleep(1)
    assert control(folder, "stop") == "done"
    time.sleep(1)
    assert control(folder, "stop") == "there is no recording"
    t.end()
    assert t.files() == ["take.mp4"], t.files()
    assert any(l.startswith("Stage.Paused") for l in t.lines), t.lines


@check
def engine_disk_full(folder):
    """A small file system in a private mount namespace. The final file does not fit either."""
    small = os.path.join(folder, "video files")
    os.makedirs(small)
    script = f'mount -t tmpfs -o size=700k none "{small}" && "$@"; ls "{small}" >&2; for f in "{small}"/*.mp4; do ffprobe -v error -show_entries format=duration "$f" >&2; done'
    t = Take(folder, "ok", "engine", "script=go,9000,stop", wrap=("unshare", "-rm", "sh", "-c", script, "sh")).end()
    assert t.last().startswith("Saved ") and "space" in t.last(), (t.lines, t.log)
    assert "duration=" in t.log, t.log


@check
def engine_bad_folder(folder):
    os.makedirs(os.path.join(folder, "video files"))
    os.chmod(os.path.join(folder, "video files"), 0o500)
    t = Take(folder, "ok", "engine", "script=go,600,stop").end()
    assert t.last().startswith("Failed "), t.lines


def words(text):
    return [l.split(" ")[0].replace("Phase.", "") for l in text]


@check
def record_window(folder):
    """The whole way through the window: pause, resume, keep, stop."""
    steps = "wait 200;click 360 450;until Recording;wait 1300;key 32;until Paused;wait 600;key 32;until Recording;wait 1300;click 240 30;wait 100;key 27;wait 100;key 13;until Saving"
    t = Take(folder, "ok", "record", f"steps={steps}", "hide=0").end()
    assert words(t.lines)[:7] == ["Setup", "Asking", "Counting", "Recording", "Paused", "Recording", "Saving"], t.lines
    assert t.files() == ["take.mp4"] and "token=token-2" in t.last(), t.lines
    near(probe(os.path.join(t.out, "take.mp4"))["s"], 2.8, 0.8)


@check
def record_hidden(folder):
    """The bar goes away, one notification tells how to stop, and another process stops it."""
    t = Take(folder, "ok", "record", "now=1", "countdown=3", "steps=until Over")
    wait_child(folder, 12)
    time.sleep(1.5)
    assert control(folder, "pause") == "done"
    time.sleep(1)
    assert control(folder, "pause") == "done"
    time.sleep(1.5)
    assert control(folder, "stop") == "done"
    t.end()
    assert "Phase.Recording hidden=true " in t.lines, t.lines
    assert t.files() == ["take.mp4"], t.files()
    assert t.log.count("notify") + t.log.count("Notify") == 1, t.log


@check
def record_refused(folder):
    """The window shows the reason, and the user can try again or cancel."""
    for mode in ["cancel", "deny", "none"]:
        t = Take(folder, mode, "record", f"shots={folder}", "steps=wait 200;key 13;wait 50;until Setup;wait 600;until Setup;shot refused;key 27").end()
        said = [l for l in t.lines if l.startswith("Phase.Setup") and len(l) > 30]
        assert said and "Result path= " in t.last(), t.lines
        assert t.files() == []


@check
def record_cancelled_at_dialog(folder):
    """The user cancels while the desktop's dialog is open and nobody answers it."""
    for cancel in ["click 212 300", "key 27", "quit"]:
        start = time.monotonic()
        t = Take(folder, "timeout", "record", f"steps=wait 200;key 13;until Asking;wait 300;{cancel};until Over").end()
        assert "Result path= " in t.last() and t.files() == [], t.lines
        assert time.monotonic() - start < 6, "it waited for the dialog"


@check
def record_restart_and_discard(folder):
    steps = "wait 200;key 13;until Recording;wait 900;click 200 30;wait 100;key 13;wait 1200;until Recording;wait 900;click 240 30;wait 100;key 13;until Over"
    t = Take(folder, "ok", "record", f"steps={steps}", "hide=0").end()
    assert "Result path= token=token-2" in t.last() and t.files() == [], t.lines


@check
def record_window_closed(folder):
    """A closed window and a signal both save the recording."""
    t = Take(folder, "ok", "record", "steps=wait 200;key 13;until Recording;wait 1200;quit", "hide=0").end()
    assert t.files() == ["take.mp4"], (t.files(), t.lines)
    other = os.path.join(folder, "signal")
    os.makedirs(other)
    t = Take(other, "ok", "record", "now=1", "steps=until Over")
    wait_child(other)
    time.sleep(1.5)
    mine = subprocess.run(["pgrep", "-f", "-x", f"{PROBE} record {t.out} .*"], capture_output=True, text=True).stdout.split()
    assert len(mine) == 1, mine
    os.kill(int(mine[0]), signal.SIGTERM)
    t.end()
    assert t.files() == ["take.mp4"] and t.last().startswith("Result path=/"), (t.files(), t.lines)


@check
def record_cancelled_in_countdown(folder):
    t = Take(folder, "ok", "record", "now=1", "countdown=10", "steps=until Counting;wait 300;key 27;until Over").end()
    assert "Result path= " in t.last() and t.files() == [], t.lines


@check
def record_desktop_ends_cast(folder):
    t = Take(folder, "end-cast", "record", "now=1", "hide=0", "steps=until Over").end()
    assert t.files() == ["take.mp4"] and t.last().startswith("Result path=/"), t.lines


def clip(folder, name="a clip.mp4", size="640x360", seconds=6, sound=True):
    """A small video. Each picture has its number in it."""
    path = os.path.join(folder, name)
    tone = ["-f", "lavfi", "-i", "sine=frequency=440"] if sound else []
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30", *tone, "-t", str(seconds), "-c:v", "libopenh264", "-b:v", "1M", path], check=True)
    return path


def frames(path):
    got = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", path], capture_output=True, text=True, check=True)
    return int(got.stdout.strip().strip(","))


RIGHT, SPACE, ESCAPE = 63235, 32, 27


@check
def cut_trim_and_export(folder):
    """The keys I and O keep exactly the frames 30 to 59, and the source does not change."""
    src = clip(folder)
    before = open(src, "rb").read()
    steps = f"until Ready;key {RIGHT} 2;key 105;" + f"key {RIGHT};" * 29 + "key 111;wait 100;key 115 1;until Exporting;until Ready"
    t = Take(folder, "ok", "edit", f"path={src}", f"steps={steps}").end()
    assert t.files() == ["a clip-edited.mp4"], (t.files(), t.lines)
    assert any("span=30-60" in l for l in t.lines), t.lines
    out = os.path.join(t.out, "a clip-edited.mp4")
    assert frames(out) == 30, frames(out)
    assert open(src, "rb").read() == before
    # The first picture is frame 30 of the source.
    pick = lambda path, n: subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", f"select=eq(n\\,{n}),scale=64:36", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    far = lambda a, b: sum(abs(x - y) for x, y in zip(a, b)) / len(a)
    first = pick(out, 0)
    distances = {n: far(first, pick(src, n)) for n in range(26, 35)}
    assert min(distances, key=distances.get) == 30, distances


@check
def cut_speed_crop_size(folder):
    src = clip(folder, size="1280x720", seconds=3)
    # 2x, a crop from the corner, 480p, WebM.
    steps = "until Ready;click 1048 109;key 99;wait 100;move 26 109;down;move 226 209;up;wait 100;key 99;click 1071 186;click 976 263;wait 100;key 115 1;until Exporting;until Ready"
    t = Take(folder, "ok", "edit", f"path={src}", f"steps={steps}").end()
    assert t.files() == ["a clip-edited.webm"], (t.files(), t.lines)
    got = probe(os.path.join(t.out, t.files()[0]))
    near(got["s"], 1.5, 0.15)
    assert got["size"][1] == 480 and got["codecs"] == ["opus", "vp9"], got
    assert t.last() == "Result " + os.path.join(t.out, "a clip-edited.webm")


@check
def cut_playback(folder):
    """It plays about 30 pictures in one second, stops at once, and starts again after the end."""
    src = clip(folder, seconds=3)
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;wait 1200;key {SPACE};until Ready;wait 200;key {SPACE};until Playing;wait 700;key {SPACE};until Ready;wait 200").end()
    shown = [int(l.split()[1]) for l in t.lines if l.startswith("Shown")]
    assert len(shown) == 2 and shown[0] > 60 and 8 <= shown[1] <= 30, t.lines
    assert any(l.startswith("Ready at=89 ") for l in t.lines), t.lines


@check
def cut_player_dies(folder):
    src = clip(folder)
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;wait 1200;key {SPACE};until Ready;wait 300;key {RIGHT};wait 300")
    end = time.monotonic() + 10
    pid = None
    while not pid and time.monotonic() < end:
        for p in children(folder):
            try:
                if b"rawvideo" in open(f"/proc/{p}/cmdline", "rb").read() and b"setpts" in open(f"/proc/{p}/cmdline", "rb").read():
                    pid = p
            except OSError:
                pass
        time.sleep(0.02)
    time.sleep(0.5)
    os.kill(pid, signal.SIGKILL)
    t.end()
    assert t.last() == "Result ", t.lines


@check
def cut_cancel(folder):
    """Cancel, "Stop and close" and a signal end the export, and leave no file."""
    src = clip(folder, size="1920x1080", seconds=14)
    for ends in [f"wait 700;key {ESCAPE};until Ready;wait 200", "wait 500;quit;wait 200;click 652 398;wait 5000"]:
        for button in ["click 1060 263", "click 976 263"]:
            t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;wait 300;{button};key 115 1;until Exporting;{ends}").end()
            assert t.last() == "Result " and t.files() == [], (t.files(), t.lines)
    t = Take(folder, "ok", "edit", f"path={src}", "steps=until Ready;click 976 263;key 115 1;until Exporting;until Never")
    end = time.monotonic() + 10
    while not any(l.startswith("Exporting") for l in t.lines) and time.monotonic() < end:
        time.sleep(0.05)
    time.sleep(0.8)
    mine = subprocess.run(["pgrep", "-f", "-x", f"{PROBE} edit {t.out} .*"], capture_output=True, text=True).stdout.split()
    assert len(mine) == 1, mine
    os.kill(int(mine[0]), signal.SIGTERM)
    t.end()
    assert t.last() == "Result " and t.files() == [], (t.files(), t.lines)


@check
def cut_bad_files(folder):
    text = os.path.join(folder, "text.mp4")
    open(text, "w").write("this is not a video\n" * 50)
    whole = clip(folder, "whole.mp4", seconds=1)
    half = os.path.join(folder, "half.mp4")
    data = open(whole, "rb").read()
    open(half, "wb").write(data[:len(data) // 2])
    tone = os.path.join(folder, "tone.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine", "-t", "1", tone], check=True)
    for path, words in [(text, "cannot read"), (half, "cannot read"), (tone, "cannot read"), (os.path.join(folder, "gone.mp4"), "does not exist"), (folder, "cannot read")]:
        t = Take(folder, "ok", "edit", f"path={path}", "steps=until Broken;wait 200").end()
        assert any(l.startswith("Broken") and words in l for l in t.lines), (path, t.lines)
    t = Take(folder, "ok", "edit", "steps=until Empty;wait 200").end()
    assert t.last() == "Result ", t.lines


@check
def cut_bad_folder(folder):
    """The export says why it failed, and the editor stays open."""
    src = clip(folder, seconds=1)
    os.makedirs(os.path.join(folder, "video files"))
    os.chmod(os.path.join(folder, "video files"), 0o500)
    t = Take(folder, "ok", "edit", f"path={src}", "steps=until Ready;key 115 1;until Exporting;until Ready;wait 200").end()
    os.chmod(t.out, 0o700)
    assert any("note=The export failed" in l for l in t.lines) and t.files() == [], t.lines


@check
def cut_without_sound(folder):
    """A video without sound, in GIF, with a slow speed. The name of the file starts with a dash."""
    src = clip(folder, "-x: 50%'s.mp4", seconds=1, sound=False)
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;click 903 109;click 1060 263;wait 300;key {SPACE};until Ready;wait 200;key 115 1;until Exporting;until Ready").end()
    assert t.files() == ["-x: 50%'s-edited.gif"], (t.files(), t.lines)
    near(probe(os.path.join(t.out, t.files()[0]))["s"], 2.0, 0.2)


def main():
    global PROBE
    args = sys.argv[1:]
    PROBE = os.path.abspath(args.pop(0)) if args and os.path.exists(args[0]) else os.path.join(ROOT, "build", "reel-probe")
    bad = 0
    for f in CHECKS:
        if args and not any(a in f.__name__ for a in args):
            continue
        # Not in /tmp, because that folder uses memory.
        base = os.path.join(os.path.expanduser("~"), ".cache")
        with tempfile.TemporaryDirectory(prefix="reel-check-", dir=base) as folder:
            try:
                f(folder)
                print("ok  ", f.__name__, flush=True)
            except (AssertionError, OSError, subprocess.SubprocessError, StopIteration) as e:
                bad += 1
                print("FAIL", f.__name__, repr(e), flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
