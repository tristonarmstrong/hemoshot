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
    # The editor keeps the last export choices, so it must not see the folders of the user.
    # The software encoder, so that the times do not depend on this computer.
    return dict(os.environ, BLOODSHOT_ENCODER="software", PATH=os.path.join(folder, "bin") + ":" + os.environ["PATH"],
                XDG_RUNTIME_DIR=run, HOME=folder, XDG_DATA_HOME=os.path.join(folder, "data"),
                XDG_CONFIG_HOME=os.path.join(folder, "config"),
                XDG_STATE_HOME=os.path.join(folder, "state"), LD_LIBRARY_PATH=os.path.join(ROOT, "build", "lib"), SDL_AUDIODRIVER="dummy")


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
    t = Take(folder, "ok", "engine", "script=go,1200,restart,300,go,1200,stop", "area=1", "format=webm", "size=1920x1080", "sound=1").end()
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
    # The check of the free space must pass, so that the disk is full while it records.
    room = os.path.join(folder, "free")
    with open(room, "w") as f: f.write("100000\n")
    t = Take(folder, "ok", "engine", "script=go,9000,stop", wrap=("env", f"BLOODSHOT_FREE_FILE={room}", "unshare", "-rm", "sh", "-c", script, "sh")).end()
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
    steps = "wait 200;click 360 562;until Recording;wait 1300;key 32;until Paused;wait 600;key 32;until Recording;wait 1300;click 240 30;wait 100;key 27;wait 100;key 13;until Saving"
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
    for cancel in ["click 212 356", "key 27", "quit"]:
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


RIGHT, SPACE, ESCAPE, ENTER = 63235, 32, 27, 13
# Ctrl+S opens the export panel, and Enter saves. The wait is for the trials of the encoders.
PANEL = "key 115 1;wait 1500"
EXPORT = f"{PANEL};key {ENTER}"
# The places in the panel of a window of 1120x736.
WEBM, GIF, P480 = "click 662 214", "click 765 214", "click 784 302"


@check
def cut_trim_and_export(folder):
    """The keys I and O keep exactly the frames 30 to 59, and the source does not change."""
    src = clip(folder)
    before = open(src, "rb").read()
    steps = f"until Ready;key {RIGHT} 2;key 105;" + f"key {RIGHT};" * 29 + "key 111;wait 100;" + f"{EXPORT};until Exporting;until Done"
    t = Take(folder, "ok", "edit", f"path={src}", f"steps={steps}").end()
    assert t.files() == ["a clip-edited.mp4"], (t.files(), t.lines)
    assert any("pieces=30-60" in l for l in t.lines), t.lines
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
    steps = f"until Ready;click 1048 193;key 99;wait 400;move 26 102;down;move 226 209;up;wait 100;key 99;wait 100;{PANEL};{P480};wait 200;{WEBM};wait 200;key {ENTER};until Exporting;until Done"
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
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;wait 1200;key {SPACE};until Playing;until Ready;wait 200;key {SPACE};until Playing;wait 700;key {SPACE};until Ready;wait 200").end()
    shown = [int(l.split()[1]) for l in t.lines if l.startswith("Shown")]
    assert len(shown) == 2 and shown[0] > 60 and 8 <= shown[1] <= 30, t.lines
    assert any(l.startswith("Ready at=89 ") for l in t.lines), t.lines


@check
def cut_player_dies(folder):
    src = clip(folder)
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;wait 1200;key {SPACE};until Playing;until Ready;wait 300;key {RIGHT};wait 300")
    end = time.monotonic() + 10
    # The process that decodes the pictures. The one for a single picture ends at once.
    pid, seen = None, {}
    while not pid and time.monotonic() < end:
        for p in children(folder):
            try:
                if b"rawvideo" in open(f"/proc/{p}/cmdline", "rb").read():
                    seen.setdefault(p, time.monotonic())
            except OSError:
                pass
        pid = next((p for p, at in seen.items() if time.monotonic() > at + 0.6 and os.path.exists(f"/proc/{p}")), None)
        time.sleep(0.02)
    os.kill(pid, signal.SIGKILL)
    t.end()
    assert t.last() == "Result " and any("note=" in l or "why=" in l for l in t.lines), t.lines


@check
def cut_cancel(folder):
    """Cancel, "Stop and close" and a signal end the export, and leave no file."""
    src = clip(folder, size="1920x1080", seconds=14)
    for ends in [f"wait 700;key {ESCAPE};until Ready;wait 200", "wait 500;quit;wait 200;click 656 410;wait 5000"]:
        for button in [GIF, WEBM]:
            t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;wait 300;{PANEL};{button};wait 200;key {ENTER};until Exporting;{ends}").end()
            assert t.last() == "Result " and t.files() == [], (t.files(), t.lines)
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;{PANEL};{WEBM};wait 200;key {ENTER};until Exporting;until Never")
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
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;{EXPORT};until Exporting;until Ready;wait 200").end()
    os.chmod(t.out, 0o700)
    assert any("note=The export failed" in l for l in t.lines) and t.files() == [], t.lines


@check
def cut_without_sound(folder):
    """A video without sound, in GIF, with a slow speed. The name of the file starts with a dash."""
    src = clip(folder, "-x: 50%'s.mp4", seconds=1, sound=False)
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;click 903 193;wait 300;key {SPACE};until Playing;until Ready;wait 200;{PANEL};{GIF};wait 200;key {ENTER};until Exporting;until Done").end()
    assert t.files() == ["-x: 50%'s-edited.gif"], (t.files(), t.lines)
    near(probe(os.path.join(t.out, t.files()[0]))["s"], 2.0, 0.2)


# ---- Pieces, playback and saved edits

DELETE, SPLIT, UNDO, REDO, DUPLICATE = 63272, "key 115", "key 122 1", "key 122 3", "key 100 1"
# The timeline of a window of 1120x736: the track goes from x = 28 to x = 1092.
LANE = 690


def track_x(part):
    return round(28 + 1064 * part)


def edits(folder):
    place = os.path.join(folder, "data", "bloodshot", "edits")
    return sorted(os.listdir(place)) if os.path.isdir(place) else []


@check
def cut_pieces(folder):
    """Split, move with the pointer, delete, undo and redo, and an export of the result."""
    src = clip(folder)
    x = track_x
    steps = (f"until Ready;click {x(1/3)} {LANE};wait 200;{SPLIT};click {x(2/3) + 1} {LANE};wait 200;{SPLIT};wait 100;"
             # The first piece goes to the end.
             f"move {x(0.1)} {LANE};down;move {x(0.5)} {LANE};wait 50;move {x(0.97)} {LANE};wait 50;up;wait 100;"
             f"click {x(0.1)} {LANE};key {DELETE};wait 100;{UNDO};wait 100;{UNDO};wait 100;{REDO};{REDO};wait 200;"
             f"{EXPORT};until Exporting;until Done")
    t = Take(folder, "ok", "edit", f"path={src}", f"steps={steps}").end()
    seen = [l.split("pieces=")[1].split()[0] for l in t.lines if "pieces=" in l and l.split("pieces=")[1]]
    order = [p for i, p in enumerate(seen) if i == 0 or p != seen[i - 1]]
    assert order == ["0-180", "0-60,60-180", "0-60,60-120,120-180", "60-120,120-180,0-60", "120-180,0-60", "60-120,120-180,0-60", "0-60,60-120,120-180",
                     "60-120,120-180,0-60", "120-180,0-60"], order
    assert frames(os.path.join(t.out, "a clip-edited.mp4")) == 120, t.lines


@check
def cut_wheel_and_menu(folder):
    src = clip(folder, seconds=3)
    steps = (f"until Ready;move {track_x(0.5)} {LANE};wheel -240 1;wait 100;wheel 120;wait 100;menu;wait 200;shot menu;click {track_x(0.5) + 40} 300;wait 300;"
             f"key {ESCAPE};key {ESCAPE};wait 200;{DUPLICATE};wait 200")
    t = Take(folder, "ok", "edit", f"path={src}", f"steps={steps}", f"shots={folder}").end()
    assert "pieces=0-90,0-90" in t.lines[-2], t.lines


@check
def cut_saved_edits(folder):
    """The edits come back. A replaced video, a damaged file and "Start over" give the full video."""
    src = clip(folder)
    before = open(src, "rb").read()
    run = lambda steps: Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;{steps}").end()
    run(f"click {track_x(0.5)} {LANE};wait 100;key 105;wait 100")
    names = edits(folder)
    path = os.path.join(folder, "data", "bloodshot", "edits", names[0])
    assert len(names) == 1 and os.stat(path).st_mode & 0o777 == 0o600, names
    t = run("wait 300")
    assert any("pieces=90-180" in l and "Your earlier edits are back" in l for l in t.lines), t.lines
    # A signal can stop the editor: the edits are on the disk two seconds after the change.
    good = open(path).read()
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;key {RIGHT} 2;key 111;until Never")
    end = time.monotonic() + 12
    while open(path).read() == good and time.monotonic() < end:
        time.sleep(0.1)
    assert open(path).read() != good
    pid = subprocess.run(["pgrep", "-f", "-x", f"{PROBE} edit {t.out} .*"], capture_output=True, text=True).stdout.split()
    os.kill(int(pid[0]), signal.SIGKILL)
    t.end()
    open(path, "w").write(good[:300])
    t = run("wait 300")
    assert any("pieces=0-180" in l and "damaged" in l for l in t.lines) and edits(folder) == [names[0] + ".bak"], (t.lines, edits(folder))
    # "Start over" removes the file.
    open(path, "w").write(good)
    os.remove(path + ".bak")
    t = run("wait 200;click 510 554;wait 300")
    assert "pieces=0-180" in t.lines[-2] and edits(folder) == [], (t.lines, edits(folder))
    # Another video in the same place.
    open(path, "w").write(good)
    assert open(src, "rb").read() == before
    clip(folder, "other.mp4", seconds=5)
    os.replace(os.path.join(folder, "other.mp4"), src)
    t = run("wait 300")
    assert "pieces=0-150" in t.lines[-2] and "back" not in t.lines[-2], t.lines


def write_edits(folder, src, change):
    """Saves edits for a video, as an earlier run of the editor."""
    Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;key 109;wait 100").end()
    path = os.path.join(folder, "data", "bloodshot", "edits", edits(folder)[0])
    outer = json.load(open(path))
    project = json.loads(outer["project"])
    project["pieces"][0]["mute"] = False
    change(project)
    outer["project"] = json.dumps(project)
    json.dump(outer, open(path, "w"))


# It takes the sound as ffplay does, and tells its clock in the same way. The sound itself goes to a file.
FFPLAY = """#!/usr/bin/env python3
import os, sys, time
data, start = bytearray(), None
os.set_blocking(0, False)
log = open(LOG, "w")
channels = 1 if "mono" in " ".join(sys.argv) else 2
ends = False
while True:
    try:
        got = os.read(0, 1 << 16) if len(data) < 48000 * 2 * channels * 60 else None
        if got == b"": ends = True
        elif got: data += got
    except BlockingIOError:
        got = None
    if start is None and len(data) > 9600 * channels:
        start = time.monotonic() + 0.08
        log.write(f"start {time.clock_gettime(time.CLOCK_MONOTONIC) + 0.08}\\n"); log.flush()
    if start is not None:
        sys.stderr.write(f"{time.monotonic() - start:7.2f} M-A:  0.000 fd=   0 aq=   10KB vq=    0KB sq=    0B \\r"); sys.stderr.flush()
        if ends and (time.monotonic() - start) * 48000 * 2 * channels > len(data): break
    time.sleep(0.02)
"""


@check
def cut_playback_effects(folder):
    """A 1080p recording with a frame, a shadow, a zoom and several pieces keeps 30 pictures in a second, also over the cuts."""
    src = clip(folder, size="1920x1080", seconds=8)

    def change(p):
        a = p["pieces"][0]
        p["pieces"] = [dict(a, id=1, start=4000, end=6000), dict(a, id=2, start=0, end=2000), dict(a, id=3, start=6000, end=8000, speed=2.0, gap_before_ms=500, hold_ms=500)]
        p["frame"].update(fill="Gradient", padding=0.08, radius=0.03, shadow=0.5)

    write_edits(folder, src, change)
    sound = fake_ffplay(folder)
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;wait 2500;key {SPACE};until Playing;until Ready;wait 200").end()
    # Nothing uses frame 0: it shows before the playback.
    times = shown_times(t)
    zero = float(open(sound).read().split()[1]) * 1000
    off = [at - (zero + n * 1000 / 30) for n, at in times]
    gap = max(b[1] - a[1] for a, b in zip(times, times[1:]))
    print(f"      {len(times)} of 180 pictures, against the sound {min(off):.0f} to {max(off):.0f} ms, longest gap {gap} ms")
    assert len(times) >= 0.97 * 179 and min(off) > -20 and max(off) < 60 and gap <= 85, t.lines


def shown_times(t):
    line = next(l for l in t.lines if l.startswith("Shown"))
    return [tuple(map(int, x.split(":"))) for x in line.split()[2].split(",")]


def fake_ffplay(folder):
    os.makedirs(os.path.join(folder, "bin"), exist_ok=True)
    path = os.path.join(folder, "bin", "ffplay")
    log = os.path.join(folder, "sound.log")
    open(path, "w").write(FFPLAY.replace("LOG", repr(log)))
    os.chmod(path, 0o755)
    return log


@check
def cut_no_ffplay(folder):
    """Without a program for the sound, the pictures still play."""
    src = clip(folder, seconds=2)
    fake_ffplay(folder)
    open(os.path.join(folder, "bin", "ffplay"), "w").write("#!/bin/sh\nexit 1\n")
    t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;wait 800;key {SPACE};until Playing;until Ready;wait 200").end()
    assert len(shown_times(t)) >= 55, t.lines


# ---- The pages of the side panel

FRAME, ZOOM, HIDE = "click 1060 84", "click 890 120", "click 975 120"
# The kinds of the background, and the slider for the space with a plain color.
COLOR, GRADIENT, PADDING = "click 946 193", "click 1007 193", 370


def saved_project(folder, n=0):
    """The edits on the disk."""
    path = os.path.join(folder, "data", "bloodshot", "edits", edits(folder)[n])
    return json.loads(json.load(open(path))["project"])


def gray(path, w=160, h=90):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", f"scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return [raw[i:i + w * h] for i in range(0, len(raw), w * h)]


@check
def cut_hide_box(folder):
    """A box that the pointer draws, moves and resizes hides exactly its place in the new video."""
    src = clip(folder, seconds=2)
    steps = (f"until Ready;{HIDE};wait 300;move 200 200;down;move 260 240;wait 50;move 400 320;up;wait 200;"
             # Move it by 100, 50, and pull its lower right corner by 60, 30.
             "move 300 260;down;move 350 290;move 400 310;up;wait 200;move 500 370;down;move 530 380;move 560 400;up;wait 200;"
             f"{EXPORT};until Exporting;until Done")
    t = Take(folder, "ok", "edit", f"path={src}", f"steps={steps}").end()
    r = saved_project(folder)["regions"]
    assert len(r) == 1 and r[0]["cover"] == "Solid" and (r[0]["start"], r[0]["end"]) == (0, 2000), r
    r = r[0]
    # The width and the height have the shape of the box on the screen: 260 to 150.
    near(r["w"] * 16 / (r["h"] * 9), 260 / 150, 0.04)
    near(r["x"] / r["w"], (300 - 24) / 260, 0.15)
    a, b = gray(src), gray(os.path.join(t.out, "a clip-edited.mp4"))
    assert len(a) == len(b) == 60
    box = [r["x"] * 160, r["y"] * 90, (r["x"] + r["w"]) * 160, (r["y"] + r["h"]) * 90]
    wrong = 0
    for p, q in zip(a, b):
        for y in range(0, 90, 3):
            for x in range(0, 160, 3):
                i = y * 160 + x
                if box[0] + 1 < x < box[2] - 2 and box[1] + 1 < y < box[3] - 2:
                    assert q[i] < 24, (x, y, q[i])
                elif x < box[0] - 2 or x > box[2] + 1 or y < box[1] - 2 or y > box[3] + 1:
                    wrong += abs(p[i] - q[i]) > 40
    # The moving lines of the test picture are not exact after two encoders.
    assert wrong < 60 * 1600 * 0.005, wrong


@check
def cut_zoom_lane(folder):
    """The key Z adds a zoom at the play head. Drags on the lane move it and change its length, and each is one step."""
    src = clip(folder)
    x = track_x
    lane = 711
    run = lambda more: Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;{more};wait 100").end()
    run(f"click {x(1/3)} {LANE};wait 200;key 122;wait 300;key {ESCAPE};wait 200;"
        f"move {x(0.5)} {lane};down;move {x(0.55)} {lane};wait 50;move {x(2/3)} {lane};up")
    z = saved_project(folder)["zooms"]
    assert len(z) == 1 and z[0]["aim"] == "Fixed" and z[0]["style"]["level"] == 2, z
    near(z[0]["start"], 3000, 70)
    near(z[0]["end"], 6000, 70)
    # The left edge.
    run(f"move {x(0.5) + 3} {lane};down;move {x(0.6)} {lane};move {x(0.7) + 3} {lane};up")
    z = saved_project(folder)["zooms"][0]
    near(z["start"], 4200, 70)
    near(z["end"], 6000, 70)
    run(f"move {x(0.8)} {lane};down;move {x(0.7)} {lane};move {x(0.5)} {lane};up;wait 100;{UNDO}")
    assert saved_project(folder)["zooms"][0] == z
    run(f"click {x(0.8)} {lane};wait 100;key {DELETE}")
    assert edits(folder) == [], edits(folder)


@check
def cut_slider(folder):
    """The pointer pulls the slider for the space: many values, one step."""
    src = clip(folder)
    pull = f"move 900 {PADDING};down;" + "".join(f"move {900 + i * 10} {PADDING};" for i in range(1, 11)) + "up;wait 200"
    run = lambda more: Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;{FRAME};wait 200;{COLOR};wait 300;{pull};{more}wait 100").end()
    run("")
    frame = saved_project(folder)["frame"]
    # The knob is in the middle of its track at x = 976.
    near(frame["padding"], 0.4 * (1000 - 855) / 242, 0.006)
    assert frame["fill"] == "Color", frame
    os.remove(os.path.join(folder, "data", "bloodshot", "edits", edits(folder)[0]))
    run(f"{UNDO};wait 100;")
    near(saved_project(folder)["frame"]["padding"], 0.08, 0.001)


@check
def cut_presets(folder):
    """A preset goes to the disk, new videos start with it, and saved edits win over it."""
    first = clip(folder, "first.mp4", seconds=2)
    second = clip(folder, "second.mp4", seconds=3)
    run = lambda path, more: Take(folder, "ok", "edit", f"path={path}", f"steps=until Ready;{more};wait 200").end()
    run(first, f"{FRAME};wait 200;{GRADIENT};wait 300;click 884 26;wait 300;click 860 218;wait 200;type W;type k;wait 100;key {ENTER};wait 300;click 981 185")
    place = os.path.join(folder, "data", "bloodshot", "looks.json")
    book = json.load(open(place))
    assert [l["name"] for l in book["looks"]] == ["Wk"] and book["first"] == "Wk" and os.stat(place).st_mode & 0o777 == 0o600, book
    # The first video gets a plain color. The present look of the second one comes from the preset.
    run(first, f"{FRAME};wait 200;{COLOR};wait 200")
    run(first, "wait 200")
    assert saved_project(folder)["frame"]["fill"] == "Color"
    one = edits(folder)
    run(second, "wait 200")
    assert edits(folder) == one, "a video without a change needs no file"
    run(second, "key 109;wait 100")
    two = json.loads(json.load(open(os.path.join(folder, "data", "bloodshot", "edits", next(n for n in edits(folder) if n not in one))))["project"])
    assert two["frame"] == book["looks"][0]["frame"] and two["pieces"][0]["mute"], two
    # A damaged file does not stop the editor.
    open(place, "w").write("{")
    t = run(second, "wait 200")
    assert any("presets are damaged" in l for l in t.lines), t.lines


@check
def cut_missing_picture(folder):
    src = clip(folder, seconds=2)
    write_edits(folder, src, lambda p: p["frame"].update(fill="Image", image="/nowhere/wall.png", padding=0.1))
    t = Take(folder, "ok", "edit", f"path={src}", "steps=until Ready;wait 900").end()
    assert any("The background picture does not open: wall.png" in l for l in t.lines), t.lines
    # The dialog of the desktop gives a good one.
    wall = os.path.join(folder, "a wall é.png")
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=400x300", "-frames:v", "1", wall], check=True)
    os.environ["MOCK_FILE"] = wall
    try:
        t = Take(folder, "ok", "edit", f"path={src}", f"steps=until Ready;{FRAME};wait 200;click 976 233;wait 1200").end()
    finally:
        del os.environ["MOCK_FILE"]
    book = json.load(open(os.path.join(folder, "data", "bloodshot", "looks.json")))
    assert saved_project(folder)["frame"]["image"] == wall and book["pictures"] == [wall], (t.lines, book)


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
