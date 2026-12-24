#!/usr/bin/env python3
"""Real exports through the code of the editor, checked with ffprobe: tools/headless/export_check.py [NAME...]

  tools/b build reel.probe.main -o build/reel-probe
  python3 tools/headless/export_check.py

It opens no window and uses no portal. It makes its own test videos in build/export-check, and it
removes them at the end. KEEP=1 keeps them. Two checks run at the same time if there is enough memory.
"""
import array
import concurrent.futures
import contextlib
import io
import json
import math
import multiprocessing
import os
import shutil
import signal
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROBE = os.path.join(ROOT, "build", "reel-probe")
WORK = os.path.join(ROOT, "build", "export-check")
# Each check runs in its own process and has its own folder.
CASE = OUT = HOME = ""
# No export may use more memory than this.
LIMIT = ["systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=2G", "-p", "MemorySwapMax=0"]
MB = 1_000_000
CHECKS = []


def check(f):
    CHECKS.append(f)
    return f


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", *args], check=True)


def make_videos():
    """`easy` looks like a screen with text that scrolls in steps. `hard` is noise that moves."""
    text = os.path.join(WORK, "text.txt")
    with open(text, "w") as f:
        for i in range(200):
            f.write("%3d  let line = input.trim()  // a line of code with words to read\n" % i)
    tone = ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000"]
    ffmpeg("-f", "lavfi", "-i", "color=c=0x1b1b1e:size=1388x996:rate=30", *tone,
           "-vf", f"drawtext=textfile={text}:fontcolor=white:fontsize=16:x=20:y=-mod(floor(t/3)*120\\,2000)",
           "-t", "20", "-c:v", "libopenh264", "-b:v", "8M", "-c:a", "aac", video("easy"))
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30", *tone, "-vf", "noise=alls=40:allf=t",
           "-t", "8", "-c:v", "libopenh264", "-b:v", "20M", "-c:a", "aac", video("hard"))
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=641x481:rate=60", "-t", "2", "-c:v", "libvpx-vp9", "-deadline", "realtime",
           "-cpu-used", "8", "-pix_fmt", "yuv444p", video("odd", "webm"))
    make_code_video("code", 30)
    make_code_video("film", "24000/1001")
    # Music with the same loudness at each moment.
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=300:sample_rate=44100:duration=3", "-af", "volume=6dB", "-c:a", "libmp3lame", video("music", "mp3"))


def make_code_video(name, rate):
    """Each frame has its number as 12 squares, black for 0 and white for 1. A tone of 1 kHz starts at each second."""
    squares = ",".join(f"drawbox=x={i * 40}:y=0:w=40:h=40:t=fill:color=white:enable='gte(mod(n\\,{2 ** (i + 1)})\\,{2 ** i})'"
                       for i in range(12))
    ffmpeg("-f", "lavfi", "-i", f"color=c=0x203040:size=1280x720:rate={rate}",
           "-f", "lavfi", "-i", "aevalsrc='0.4*sin(2*PI*1000*t)*lt(mod(t,1),0.1)':s=48000",
           "-vf", f"drawbox=x=0:y=0:w=480:h=40:t=fill:color=black,{squares},drawtext=text='%{{n}}':fontsize=200:x=500:y=300:fontcolor=white",
           "-t", "10", "-c:v", "libopenh264", "-b:v", "4M", "-g", "90", "-c:a", "aac", video(name))


def video(name, ext="mp4"):
    return os.path.join(WORK, f"{name}.{ext}")


def export(path, stem, path_dirs=None, **options):
    env = dict(os.environ, HOME=HOME, XDG_CONFIG_HOME=HOME + "/.config", XDG_STATE_HOME=HOME + "/.local/state",
               LD_LIBRARY_PATH=os.path.join(ROOT, "build", "lib"))
    if path_dirs:
        env["PATH"] = path_dirs + os.pathsep + env["PATH"]
    words = [f"{k}={v}" for k, v in options.items()]
    got = subprocess.run([*LIMIT, PROBE, "export", OUT, f"path={path}", f"stem={stem}", *words], env=env,
                         capture_output=True, text=True, timeout=300, cwd=CASE)
    assert got.returncode == 0, got.stderr
    return got.stdout.splitlines()


def saved(lines):
    last = lines[-1]
    assert last.startswith("Saved "), lines
    return last[6:last.index(" size=")]


def probe(path):
    got = subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_format", "-show_streams", path],
                         capture_output=True, text=True, check=True)
    data = json.loads(got.stdout)
    v = next(s for s in data["streams"] if s["codec_type"] == "video")
    a = next((s for s in data["streams"] if s["codec_type"] == "audio"), None)
    num, den = map(int, v["avg_frame_rate"].split("/"))
    return {"v": v, "a": a, "s": float(data["format"]["duration"]), "size": (v["width"], v["height"]),
            "fps": num / den if den else 0, "bytes": os.path.getsize(path), "format": data["format"]["format_name"]}


def near(a, b, slack):
    assert abs(a - b) <= slack, f"{a} is not near {b}"


def clean():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)


def aac_lc(got):
    assert got["a"]["codec_name"] == "aac" and got["a"]["profile"] == "LC", got["a"]


def whole(path):
    """The file decodes to its end."""
    subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", path, "-f", "null", "-"], check=True, capture_output=True)


@check
def formats():
    encoders = export(video("easy"), "f", format="mp4", end=3000)[0]
    for name, codec, sound in [("mp4", "h264", "aac"), ("hevc", "hevc", "aac"), ("webm", "vp9", "opus"), ("gif", "gif", None)]:
        if name == "hevc" and "hevc= " in encoders and encoders.endswith("hw_hevc="):
            print("     no HEVC encoder here")
            continue
        path = saved(export(video("easy"), name, format=name, end=3000))
        got = probe(path)
        assert got["v"]["codec_name"] == codec, got["v"]
        assert got["size"] == (1388, 996), got["size"]
        near(got["s"], 3.0, 0.15)
        whole(path)
        if sound is None:
            assert got["a"] is None
            continue
        assert got["a"]["codec_name"] == sound
        if sound == "aac":
            aac_lc(got)
            near(float(got["a"]["duration"]), float(got["v"]["duration"]), 0.15)
        if name == "hevc":
            assert got["v"]["codec_tag_string"] == "hvc1", got["v"]["codec_tag_string"]


@check
def sizes_and_rates():
    for side, size in [(720, (1004, 720)), (480, (670, 480)), (1080, (1388, 996))]:
        assert probe(saved(export(video("easy"), "s", side=side, end=2000)))["size"] == size, side
    for fps, want in [(15, 15), (24, 24), (60, 30), (0, 30)]:
        near(probe(saved(export(video("easy"), "r", fps=fps, end=3000)))["fps"], want, 0.6)
    for fps in [10, 25]:
        got = probe(saved(export(video("easy"), "g", format="gif", gif=fps, end=3000, side=480)))
        near(got["fps"], fps, 0.8)
        near(got["s"], 3.0, 0.2)
    got = probe(saved(export(video("odd", "webm"), "odd", format="mp4")))
    assert got["size"] == (640, 480) and got["a"] is None, got["size"]
    near(got["fps"], 60, 1)


@check
def qualities():
    sizes = [probe(saved(export(video("hard"), "q", format="webm", quality=q, end=2000, side=480)))["bytes"]
             for q in ["maximum", "high", "balanced", "compact"]]
    assert sizes == sorted(sizes, reverse=True) and sizes[0] > sizes[-1] * 1.5, sizes


@check
def mute_and_trim():
    got = probe(saved(export(video("easy"), "m", mute=1, start=2000, end=7000)))
    assert got["a"] is None
    near(got["s"], 5.0, 0.15)
    got = probe(saved(export(video("easy"), "t", start=2000, end=7000)))
    aac_lc(got)
    near(float(got["a"]["duration"]), 5.0, 0.15)


def limit_case(name, limit, **options):
    clean()
    lines = export(video(name), "l", limit=limit, **options)
    path = saved(lines)
    got = probe(path)
    print(f"     {name} {options} limit={limit} got={got['bytes']} {got['size']} tries={sorted(set(l for l in lines if l.startswith('Try')))}")
    assert got["bytes"] <= limit, got["bytes"]
    assert os.listdir(OUT) == [os.path.basename(path)], os.listdir(OUT)
    assert not any(l.startswith("Back") for l in lines), lines
    near(got["s"], 8 if name == "hard" else 20, 0.3)
    whole(path)
    if options.get("format", "mp4") != "webm":
        aac_lc(got)
    return got


@check
def limits():
    for name in ["easy", "hard"]:
        for format in ["mp4", "hevc", "webm"]:
            limit_case(name, 5 * MB, format=format)
    limit_case("hard", 2 * MB)
    limit_case("hard", 2 * MB, hw=1)
    limit_case("easy", 1 * MB)
    assert limit_case("easy", 400_000)["size"][1] < 996
    limit_case("hard", 800_000, format="webm")


@check
def limit_too_small():
    for name, limit in [("easy", 100_000), ("hard", 150_000)]:
        clean()
        last = export(video(name), "n", limit=limit)[-1]
        assert last.startswith("Failed ") and "does not fit" in last, last
        assert os.listdir(OUT) == [], os.listdir(OUT)


@check
def stopped():
    for options in [{}, {"format": "webm", "limit": 3 * MB}, {"format": "gif"}]:
        clean()
        lines = export(video("hard"), "x", stop=100, **options)
        assert lines[-1] == "Stopped", lines
        assert os.listdir(OUT) == [], os.listdir(OUT)


@check
def save_as():
    clean()
    dest = os.path.join(OUT, "my file.mp4")
    open(dest, "w").write("old")
    assert saved(export(video("easy"), "a", dest=dest, end=2000)) == dest
    assert probe(dest)["v"]["codec_name"] == "h264" and os.listdir(OUT) == ["my file.mp4"]
    # A failed export leaves the old file.
    before = os.path.getsize(dest)
    assert export(video("easy"), "a", dest=dest, limit=100_000)[-1].startswith("Failed ")
    assert os.path.getsize(dest) == before and os.listdir(OUT) == ["my file.mp4"]
    source = open(video("easy"), "rb").read()
    assert export(video("easy"), "a", dest=video("easy"))[-1].startswith("Failed ")
    assert open(video("easy"), "rb").read() == source
    # Save never replaces a file.
    one = saved(export(video("easy"), "same", end=1000))
    two = saved(export(video("easy"), "same", end=1000))
    assert one != two and os.path.exists(one) and os.path.exists(two)


def fake_ffmpeg(name, rule):
    """An ffmpeg that fails when `rule` (a shell pattern on all arguments) matches."""
    folder = os.path.join(CASE, name)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "ffmpeg")
    with open(path, "w") as f:
        f.write(f'#!/bin/sh\ncase "$*" in {rule}) echo "it fails" >&2; exit 1 ;; esac\nexec {shutil.which("ffmpeg")} "$@"\n')
    os.chmod(path, 0o755)
    return folder


@check
def hardware_falls_back():
    lines = export(video("easy"), "h", hw=1, end=2000)
    if "hw_h264= " in lines[0]:
        print("     no hardware encoder here")
        return
    path = saved(lines)
    assert lines[-1].endswith("note="), lines
    got = subprocess.run(["ffmpeg", "-i", path, "-t", "2", "-i", video("easy"), "-lavfi", "psnr", "-f", "null", "-"],
                         capture_output=True, text=True, check=True).stderr
    assert float(got.split("average:")[1].split()[0]) > 28, got[-300:]
    # The trial works, and the real run fails.
    broken = fake_ffmpeg("broken-hw", "*testsrc*) ;; *h264_vaapi*")
    lines = export(video("easy"), "h2", path_dirs=broken, hw=1, end=2000)
    assert "used software" in lines[-1], lines
    whole(saved(lines))


@check
def no_hevc_encoder():
    clean()
    broken = fake_ffmpeg("no-hevc", "*testsrc*hevc_*")
    lines = export(video("easy"), "v", path_dirs=broken, format="hevc", end=1000)
    assert "hevc= " in lines[0] and lines[0].endswith("hw_hevc="), lines
    assert lines[-1].startswith("Failed ") and os.listdir(OUT) == [], lines


# ---- Projects. Each frame of the test video tells its number, so a result shows exactly which frames it has.

def frame_codes(path, scale=1.0):
    """The number in each frame, or None for a black frame."""
    w, h = round(480 * scale), round(40 * scale)
    # One more square has the color of the background, so an empty frame is different from frame 0.
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-fps_mode", "passthrough", "-vf",
                          f"crop={round(520 * scale)}:{h}:0:0,scale=13:1:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    rows = [raw[i:i + 13] for i in range(0, len(raw), 13)]
    return [None if r[12] < 26 else sum((r[i] > 128) << i for i in range(12)) for r in rows]


def samples(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vn", "-af", "pan=mono|c0=0.5*c0+0.5*c1", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return array.array("f", raw)


def loudest(path):
    return max(map(abs, samples(path)), default=0)


def tones(path):
    """The seconds at which a sound starts."""
    a = samples(path)
    blocks = [max(map(abs, a[i:i + 48])) for i in range(0, len(a), 48)]
    most, out, quiet = max(blocks, default=0), [], 99
    if most < 0.01:
        return []
    for i, b in enumerate(blocks):
        if b > most * 0.3:
            if quiet > 40:
                out.append(i / 1000)
            quiet = 0
        else:
            quiet += 1
    return out


def level(path, start, end):
    """The mean loudness of a part."""
    a = samples(path)[int(start * 48000):int(end * 48000)]
    return math.sqrt(sum(x * x for x in a) / len(a))


def ms(frame, fps=30):
    return math.ceil(frame * 1000 / fps - 1e-6)


def piece(first, end, fps=30, **more):
    return dict(start=ms(first, fps), end=min(ms(end, fps), 10000), **more)


def project(pieces, w=1280, h=720, fps=30, **more):
    path = os.path.join(CASE, "project.json")
    with open(path, "w") as f:
        json.dump(dict(source=dict(w=w, h=h, length_ms=10000, fps=fps), pieces=pieces, **more), f)
    return path


def expected(pieces, fps=30, rate=None):
    """The frames that the output must have. It does not use the code of the app."""
    rate = rate or fps
    parts, at = [], 0.0
    for p in pieces:
        if p.get("hidden"):
            continue
        # A stored time is a full millisecond, rounded up from the start of its frame.
        first, last = (int(p[k] * fps / 1000 + 1e-6) for k in ("start", "end"))
        gap, speed, hold = p.get("gap_before_ms", 0) / 1000, p.get("speed", 1), p.get("hold_ms", 0) / 1000
        play = at + gap
        still = play + (last - first) / fps / speed
        parts.append((at, play, still, still + hold, first, last, speed))
        at = still + hold
    out = []
    for n in range(math.ceil(at * rate - 1 / 64)):
        t = (n + 1 / 64) / rate
        start, play, still, end, first, last, speed = next(p for p in parts if t < p[3] or p is parts[-1])
        out.append(None if t < play else last - 1 if t >= still else min(first + int((t - play) * speed * fps + 1e-6), last - 1))
    return out


def same_frames(got, want):
    if got == want:
        return
    i = next((i for i, (a, b) in enumerate(zip(got, want)) if a != b), min(len(got), len(want)))
    raise AssertionError(f"{len(got)} frames and {len(want)} expected; at {i}: {got[i:i + 6]} and {want[i:i + 6]}")


def one_project(pieces, stem="p", source="code", w=1280, h=720, source_fps=30, more=None, **options):
    clean()
    lines = export(video(source), stem, project=project(pieces, w, h, source_fps, **(more or {})), **options)
    assert not any(l.startswith("Back") for l in lines), lines
    return saved(lines), lines


def rate_of(lines):
    """Frames in one second of the export."""
    frames = int(next(l for l in lines if l.startswith("Direct ")).split()[3])
    return frames / max(int(next(l for l in lines if l.startswith("Took ")).split()[1]), 1) * 1000


@check
def cut_and_move():
    # Split at 60, 100 and 200. Delete 60-100 and put the last part first.
    pieces = [piece(200, 300), piece(0, 60), piece(100, 200)]
    path, lines = one_project(pieces)
    assert lines[0].startswith("Direct false"), lines
    same_frames(frame_codes(path), list(range(200, 300)) + list(range(60)) + list(range(100, 200)))
    got = probe(path)
    aac_lc(got)
    near(got["s"], 260 / 30, 0.05)
    # The tones of the seconds 7, 8, 9, then 0, 1, then 4, 5, 6.
    want = [1 / 3, 4 / 3, 7 / 3, 10 / 3, 13 / 3, 16 / 3 + 2 / 3, 7, 8]
    have = tones(path)
    assert len(have) == len(want) and all(abs(a - b) < 0.03 for a, b in zip(have, want)), (have, want)
    print(f"     {rate_of(lines):.0f} frames in one second")


@check
def many_cuts():
    pieces = [piece(i * 10, i * 10 + 10) for i in range(30)]
    path, _ = one_project(pieces)
    same_frames(frame_codes(path), list(range(300)))
    # Each cut is in the middle of the same second, so the sound must not change.
    near(len(samples(path)) / 48000, 10, 0.05)
    have = tones(path)
    assert len(have) == 10 and all(abs(a - i) < 0.03 for i, a in enumerate(have)), have


@check
def uneven_rate():
    fps = 24000 / 1001
    pieces = [piece(150, 239, fps), piece(3, 50, fps), piece(50, 101, fps, speed=2)]
    path, _ = one_project(pieces, source="film", source_fps=fps)
    want = expected(pieces, fps)
    assert want[:89] == list(range(150, 239)) and want[89:136] == list(range(3, 50)), want
    same_frames(frame_codes(path), want)


@check
def speeds():
    pieces = [piece(0, 30, speed=0.25), piece(30, 90, speed=2), piece(90, 150, speed=1.5), piece(0, 300, speed=4),
              piece(0, 300, speed=30), piece(15, 300, speed=7.3), piece(240, 300, speed=0.5)]
    path, lines = one_project(pieces)
    same_frames(frame_codes(path), expected(pieces))
    want, at = [], 0
    for p in pieces:
        for second in range(10):
            if p["start"] <= second * 1000 < p["end"] and p["speed"] <= 2:
                want.append(at + (second - p["start"] / 1000) / p["speed"])
        at += (p["end"] - p["start"]) / 1000 / p["speed"]
    have = tones(path)
    for w in want:
        # A slow piece at the start of the recording has no sound before it, so its first moment is less exact.
        assert min(abs(h - w) for h in have) < (0.05 if w > 0 else 0.1), (w, have)
    near(probe(path)["s"], at, 0.08)
    print(f"     {rate_of(lines):.0f} frames in one second")


@check
def hold_gap_mute_hide():
    pieces = [piece(0, 60, hold_ms=1000), piece(60, 120, hidden=True), piece(120, 180, gap_before_ms=1500),
              piece(180, 240, mute=True), piece(240, 300)]
    path, _ = one_project(pieces)
    want = list(range(60)) + [59] * 30 + [None] * 45 + list(range(120, 300))
    assert want == expected(pieces)
    same_frames(frame_codes(path), want)
    have = tones(path)
    # Seconds 0 and 1, then 4 and 5 after the still part, then 8 and 9. The seconds 6 and 7 are silent.
    want = [0, 1, 4.5, 5.5, 8.5, 9.5]
    assert len(have) == len(want) and all(abs(a - b) < 0.03 for a, b in zip(have, want)), have


@check
def other_rates_and_formats():
    pieces = [piece(100, 200), piece(0, 60, speed=2)]
    for options, rate in [(dict(fps=15), 15), (dict(fps=24), 24), (dict(format="webm"), 30), (dict(format="hevc"), 30),
                          (dict(format="gif", gif=10, side=360), 10)]:
        path, _ = one_project(pieces, **options)
        got = probe(path)
        assert got["size"] == ((640, 360) if "side" in options else (1280, 720)), got["size"]
        same_frames(frame_codes(path, 0.5 if "side" in options else 1), expected(pieces, rate=rate))
        assert (got["a"] is None) == (options.get("format") == "gif")
        whole(path)


@check
def simple_is_direct():
    path, lines = one_project([piece(45, 260)])
    assert lines[0].startswith("Direct true"), lines
    same_frames(frame_codes(path), list(range(45, 260)))


@check
def frame_and_colors():
    """The renderer and the direct command give the same colors."""
    crop = dict(x=0, y=0, w=1000, h=600)
    direct, _ = one_project([piece(0, 30)], stem="one", more=dict(crop=crop))
    keep = os.path.join(CASE, "direct.mp4")
    os.rename(direct, keep)
    drawn, _ = one_project([piece(0, 15), piece(15, 30)], stem="two", more=dict(crop=crop))
    got = subprocess.run(["ffmpeg", "-i", drawn, "-i", keep, "-lavfi", "psnr", "-f", "null", "-"], capture_output=True, text=True, check=True).stderr
    assert probe(drawn)["size"] == (1000, 600)
    value = float(got.split("average:")[1].split()[0])
    print(f"     PSNR between both ways: {value:.1f} dB")
    assert value > 34, value
    path, _ = one_project([piece(0, 30)], more=dict(frame=dict(fill="Color", color=dict(r=200, g=30, b=30, a=255), padding=0.1, radius=0.05, shadow=0.5, aspect="R1x1")))
    assert probe(path)["size"] == (720, 720), probe(path)["size"]
    dot = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-frames:v", "1", "-vf", "crop=2:2:10:10,format=rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout[:3]
    assert abs(dot[0] - 200) < 6 and abs(dot[1] - 30) < 6 and abs(dot[2] - 30) < 6, list(dot)


# ---- The look: backgrounds, shapes, zooms, hidden areas, clicks

def pixels(path, w, h, filters=""):
    """All frames as RGB in a size, without a program outside of ffmpeg."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-fps_mode", "passthrough", "-vf", f"{filters}scale={w}:{h}:flags=area,format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    n = w * h * 3
    return [raw[i:i + n] for i in range(0, len(raw), n)]


def apart(a, b):
    """The mean difference of two pictures."""
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def close(a, b, slack=8):
    assert max(abs(x - y) for x, y in zip(a, b)) <= slack, (list(a), list(b))


RED = dict(r=200, g=30, b=30, a=255)
BLUE = dict(r=20, g=40, b=220, a=255)


@check
def backgrounds():
    wall = os.path.join(CASE, "wall.png")
    ffmpeg("-f", "lavfi", "-i", "color=c=0xc81e1e:size=300x300", "-vf", "drawbox=x=150:y=0:w=150:h=300:t=fill:color=0x1428dc", "-frames:v", "1", wall)
    stops = [dict(at=0, color=RED), dict(at=1, color=BLUE)]
    red, blue, black = (200, 30, 30), (20, 40, 220), (0, 0, 0)
    for name, frame, left, right in [
        ("none", dict(fill="None"), black, black),
        ("color", dict(fill="Color", color=RED), red, red),
        ("line", dict(fill="Gradient", gradient=dict(shape="Linear", angle=0, stops=stops)), red, blue),
        ("circle", dict(fill="Gradient", gradient=dict(shape="Radial", angle=0, stops=stops)), blue, blue),
        ("picture", dict(fill="Image", image=wall), red, blue),
        ("gone", dict(fill="Image", image="/nowhere/gone.png", color=RED), red, red),
    ]:
        path, _ = one_project([piece(0, 6)], stem=name, more=dict(frame=dict(frame, padding=0.15)))
        # 40 cells: one cell at the left end, one at the right end, and one in the picture.
        one = pixels(path, 40, 1, "crop=1280:20:0:40,")[2]
        # The left and the right end are not the corners, so a circle is not fully blue there.
        close(one[:3], left, 18)
        close(one[-3:], right, 18)
        middle = pixels(path, 4, 4, "crop=40:40:900:560,")[2]
        close(middle, (32, 48, 64) * 16)
        print(f"     {name}: {list(one[:3])} {list(one[-3:])}")


@check
def shape_9_16():
    path, _ = one_project([piece(100, 130), piece(0, 30)], more=dict(frame=dict(fill="Color", color=RED, aspect="R9x16")))
    got = probe(path)
    assert got["size"] == (720, 1280), got["size"]
    # The picture is 720 x 405 in the middle, so its top is at 437.
    one = pixels(path, 8, 8, "crop=640:320:10:50,")
    close(one[0], (200, 30, 30) * 64)
    same_frames(shape_codes(path), list(range(100, 130)) + list(range(30)))
    path, _ = one_project([piece(0, 5)], more=dict(frame=dict(fill="Color", aspect="Custom", custom_w=1000, custom_h=1500)))
    assert probe(path)["size"] == (1000, 1500)


def shape_codes(path):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", "crop=270:22:0:438,scale=12:1:flags=area,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return [sum((raw[i + k] > 128) << k for k in range(12)) for i in range(0, len(raw), 12)]


@check
def zooms():
    """An instant zoom shows exactly a quarter of the recording, at the right frames, also after a move and with a speed."""
    zoom = dict(id=9, start=ms(60), end=ms(120), aim="Fixed", x=0.25, y=0.25, style=dict(level=2, smooth=False))
    pieces = [piece(90, 150), piece(0, 90, speed=1.5)]
    path, _ = one_project(pieces, more=dict(zooms=[zoom]), quality="maximum")
    got, src = pixels(path, 160, 90), pixels(video("code"), 160, 90)
    near_src = pixels(video("code"), 160, 90, "crop=640:360:0:0,")
    want = expected(pieces)
    assert len(got) == len(want)
    for i, n in enumerate(want):
        inside = 60 <= n < 120
        right, wrong = (near_src, src) if inside else (src, near_src)
        a, b = apart(got[i], right[n]), apart(got[i], wrong[n])
        assert a < 4 and a < b / 2, (i, n, a, b)
    # A smooth zoom that follows the pointer comes to the pointer.
    track = os.path.join(CASE, "track.json")
    with open(track, "w") as f:
        json.dump(dict(samples=[dict(at=t, x=960, y=540) for t in range(0, 10000, 50)]), f)
    zoom = dict(zoom, start=0, end=5000, aim="Follow", style=dict(level=2, smooth=True))
    path, _ = one_project([piece(0, 90)], more=dict(zooms=[zoom]), track=track, quality="maximum")
    last, corner = pixels(path, 160, 90)[50], pixels(video("code"), 160, 90, "crop=640:360:640:360,")[50]
    flat = src[50]
    print(f"     follow: {apart(last, corner):.1f} from the corner, {apart(last, flat):.1f} from the full picture")
    assert apart(last, corner) < apart(last, flat) / 2


def edges(p, w):
    """How much detail a gray picture has."""
    return sum(abs(p[i] - p[i + 1]) for i in range(len(p) - 1) if (i + 1) % w) / len(p)


@check
def hidden_areas():
    """Each cover hides its area in each of its frames and in no other one, after a cut, a move, a speed and a freeze."""
    x, y, w, h = 480, 280, 400, 200
    area = dict(id=9, start=ms(60), end=ms(120), x=x / 1280, y=y / 720, w=w / 1280, h=h / 720)
    pieces = [piece(90, 150), piece(0, 45), piece(45, 90, speed=2), piece(56, 60, hold_ms=500), piece(116, 120, hold_ms=500)]
    want = expected(pieces)
    gray = f"crop={w}:{h}:{x}:{y},"
    src = [p[::3] for p in pixels(video("code"), w // 4, h // 4, gray)]
    for cover in ["Solid", "Blur", "Pixelate"]:
        for strength in [0.5] if cover == "Solid" else [0.0, 0.5, 1.0]:
            path, _ = one_project(pieces, more=dict(regions=[dict(area, cover=cover, strength=strength, color=RED)]), quality="maximum")
            got = [p[::3] for p in pixels(path, w // 4, h // 4, gray)]
            same_frames(frame_codes(path), want)
            assert len(got) == len(want)
            least, most = 99, 0
            for i, n in enumerate(want):
                far = apart(got[i], src[n])
                if 60 <= n < 120:
                    least = min(least, far)
                    if cover == "Solid":
                        assert max(got[i]) - min(got[i]) < 12 and abs(got[i][0] - 200) < 8, (i, n)
                    assert far > 3 and edges(got[i], w // 4) < edges(src[n], w // 4) * 0.8, (cover, strength, i, n, far, edges(got[i], w // 4), edges(src[n], w // 4))
                elif n not in (59, 120, 121):
                    # The program hides one more frame at each end, because the times of a video can be a little wrong.
                    most = max(most, far)
            assert most < 3, (cover, most)
            print(f"     {cover} {strength}: hidden frames differ by {least:.0f} or more, other frames by {most:.1f} at most")
    # The area is exact: the pixels beside it stay.
    path, _ = one_project(pieces, more=dict(regions=[dict(area, cover="Solid", color=RED)]), quality="maximum")
    # The third picture is source frame 92.
    line = pixels(path, 1280, 1, f"crop=1280:2:0:{y + 2},")[2]
    reds = [i for i in range(1280) if line[i * 3] > 120 and line[i * 3 + 1] < 110]
    assert abs(reds[0] - x) <= 2 and abs(reds[-1] - (x + w - 1)) <= 2, (reds[0], reds[-1])


@check
def click_effects():
    """The pointer is in the picture, so only the clicks show."""
    track = os.path.join(CASE, "track.json")
    with open(track, "w") as f:
        json.dump(dict(samples=[dict(at=t, x=900, y=600) for t in range(0, 10000, 50)], clicks=[dict(at=2000, x=900, y=600)]), f)
    spot = "crop=200:200:800:500,"
    src = pixels(video("code"), 50, 50, spot)
    for effect in ["Ripple", "Circle", "Off"]:
        pieces = [piece(45, 90), piece(0, 30)]
        path, _ = one_project(pieces, more=dict(click=dict(effect=effect, color=dict(r=255, g=40, b=40, a=230))), track=track, quality="maximum")
        got, want = pixels(path, 50, 50, spot), expected(pieces)
        far = {n: apart(got[i], src[n]) for i, n in enumerate(want)}
        print(f"     {effect}: {far[64]:.1f} after the click, {far[58]:.1f} before it")
        assert (far[64] > far[58] + 0.8) == (effect != "Off") and max(far[58], far[85], far[10]) < 1.5, far


FULL = dict(
    crop=dict(x=0, y=0, w=1200, h=700),
    zooms=[dict(id=11, start=1000, end=3500, aim="Follow", style=dict(level=1.8, smooth=True, speed=1, smoothness=0.4, motion_blur=0.3)),
           dict(id=12, start=6000, end=8000, aim="Fixed", x=0.7, y=0.6, style=dict(level=2.5, smooth=True))],
    regions=[dict(id=13, start=0, end=10000, x=0.4, y=0.4, w=0.15, h=0.2, cover="Blur", strength=0.6),
             dict(id=14, start=2000, end=7000, x=0.55, y=0.45, w=0.1, h=0.15, cover="Pixelate", strength=0.4),
             dict(id=15, start=0, end=10000, x=0.05, y=0.6, w=0.2, h=0.1, cover="Solid", color=RED)],
    frame=dict(fill="Gradient", gradient=dict(shape="Linear", angle=45, stops=[dict(at=0, color=RED), dict(at=0.4, color=dict(r=240, g=200, b=90, a=255)), dict(at=1, color=BLUE)]),
               padding=0.1, radius=0.04, shadow=0.6, aspect="R4x3"),
    pointer=dict(theme="White", size=2, shadow=0.4, smoothing=0.4, tilt=0.3), has_pointer=True,
    click=dict(effect="Ripple", color=dict(r=255, g=40, b=40, a=230)))


@check
def preview_is_export():
    """A picture of the preview is the same as the frame of the export, for a project with everything."""
    track = os.path.join(CASE, "track.json")
    with open(track, "w") as f:
        json.dump(dict(samples=[dict(at=t, x=640 + 400 * math.sin(t / 900), y=360 + 200 * math.cos(t / 700)) for t in range(0, 10000, 40)],
                       clicks=[dict(at=2500, x=500, y=300), dict(at=6500, x=800, y=400)]), f)
    pieces = [piece(170, 260), piece(20, 120, speed=1.5, hold_ms=300)]
    path, lines = one_project(pieces, more=FULL, track=track, quality="maximum")
    w, h = probe(path)["size"]
    names = [0, 14, 26, 45, 80, 95, 110, 125, 150, 160]
    raw = os.path.join(CASE, "stills.rgba")
    said = export(video("code"), "none", project=os.path.join(CASE, "project.json"), track=track, stills=",".join(map(str, names)), w=w, h=h, dest=raw)
    assert said[-1].startswith("Stills 10 "), said
    choose = "+".join(f"eq(n\\,{n})" for n in names)
    got = subprocess.run(["ffmpeg", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", "30", "-i", raw, "-lavfi",
                          f"[0:v]select={choose},setpts=N/30/TB,format=yuv420p[a];[1:v]setpts=N/30/TB,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[b];[a][b]psnr=stats_file=-",
                          "-f", "null", "-"], capture_output=True, text=True, check=True).stdout
    values = [float(l.split("psnr_avg:")[1].split()[0]) for l in got.splitlines() if "psnr_avg:" in l]
    print(f"     {w}x{h}, {said[-1]}, PSNR of each picture: {[round(v) for v in values]}")
    assert len(values) == len(names) and min(values) > 36, values
    # The same pictures one frame later are different, so the check can see a wrong frame.
    print(f"     {rate_of(lines):.0f} frames in one second")


@check
def volume():
    pieces = [piece(0, 90)]
    full = loudest(one_project([piece(0, 45), piece(45, 90)])[0])
    half = loudest(one_project(pieces, more=dict(sound=dict(volume=0.5)))[0])
    near(half / full, 0.5, 0.05)
    assert probe(one_project(pieces, more=dict(sound=dict(volume=0)))[0])["a"] is None


@check
def music():
    song = dict(music=video("music", "mp3"), music_volume=0.5)
    pieces = [piece(0, 150, mute=True), piece(150, 300)]
    path, _ = one_project(pieces, more=dict(sound=song))
    near(probe(path)["s"], 10, 0.05)
    # The file has 3 seconds, so it starts again three times, and it becomes quiet at the end.
    base = level(path, 1, 2)
    assert base > 0.05, base
    near(level(path, 7.4, 7.9) / base, 1, 0.1)
    assert level(path, 9.9, 9.99) < base * 0.2, level(path, 9.9, 9.99)
    path, _ = one_project(pieces, more=dict(sound=dict(song, music_loop=False)))
    assert level(path, 1, 2) > 0.05 and level(path, 3.5, 4.5) < 0.001
    path, _ = one_project(pieces, more=dict(sound=dict(song, music_mute=True)))
    assert level(path, 1, 2) < 0.001
    # A name with all characters that a filter graph uses.
    odd = os.path.join(CASE, "a 'b': [c], d;e\\f %.mp3")
    shutil.copy(video("music", "mp3"), odd)
    path, _ = one_project(pieces, more=dict(sound=dict(song, music=odd)))
    near(level(path, 1, 2) / base, 1, 0.1)


@check
def voices():
    for voice in ["Standard", "Loud", "NoiseReduction", "Podcast", "Warm"]:
        path, _ = one_project([piece(0, 150), piece(210, 300)], more=dict(sound=dict(voice=voice)), format="webm")
        got, a = probe(path), samples(path)
        near(len(a) / 48000, 8, 0.03)
        most = max(map(abs, a))
        have = tones(path)
        print(f"     {voice}: peak {most:.2f}, {len(a) / 48000:.3f} s")
        assert 0.05 < most < 1.0, most
        want = [0, 1, 2, 3, 4, 5, 6, 7]
        assert len(have) == 8 and all(abs(a - b) < 0.04 for a, b in zip(have, want)), have
        near(got["s"], 8, 0.05)


@check
def click_sounds():
    track = os.path.join(CASE, "track.json")
    with open(track, "w") as f:
        json.dump(dict(clicks=[dict(at=500, x=0.5, y=0.5), dict(at=2500, x=0.5, y=0.5), dict(at=6000, x=0.5, y=0.5)]), f)
    more = dict(has_pointer=True, sound=dict(click="Soft", click_volume=1))
    path, _ = one_project([piece(0, 60, mute=True), piece(60, 120, mute=True, speed=2)], more=more, track=track)
    have = tones(path)
    assert len(have) == 2 and abs(have[0] - 0.5) < 0.02 and abs(have[1] - 2.25) < 0.02, have


@check
def project_limits():
    pieces = [piece(0, 150), piece(150, 300, speed=0.5)]
    for name, limit, options in [("code", 1 * MB, {}), ("code", 700_000, dict(format="webm"))]:
        path, lines = one_project(pieces, limit=limit, **options)
        got = probe(path)
        print(f"     limit={limit} got={got['bytes']} {got['size']} tries={sorted(set(l for l in lines if l.startswith('Try')))}")
        assert got["bytes"] <= limit and os.listdir(OUT) == [os.path.basename(path)], os.listdir(OUT)
        near(got["s"], 15, 0.1)


def programs():
    """The programs that still run in the folder of this check."""
    found = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            if int(pid) != os.getpid() and os.readlink(f"/proc/{pid}/cwd") == CASE:
                found.append(open(f"/proc/{pid}/cmdline").read().replace("\0", " "))
        except OSError:
            pass
    return found


@check
def project_stopped():
    pieces = [piece(0, 300), piece(0, 300), piece(0, 300)]
    for stop, options in [(5, {}), (100, {}), (500, {}), (100, dict(format="gif")), (100, dict(format="webm", limit=2 * MB))]:
        clean()
        begin = time.time()
        lines = export(video("code"), "x", project=project(pieces), stop=stop, **options)
        assert lines[-1] == "Stopped", lines
        assert os.listdir(OUT) == [] and programs() == [], (os.listdir(OUT), programs())
        assert time.time() - begin < 60


@check
def project_fails():
    """A program that dies gives an error, and nothing waits for ever."""
    pieces = [piece(0, 150), piece(200, 300)]
    real = shutil.which("ffmpeg")
    cases = {
        # The encoder does not start, or it dies after some data. The decoder dies in the middle, and the sound too.
        "no-encoder": ("*pipe:0*libopenh264*", 'echo "no encoder" >&2; exit 1'),
        "encoder-dies": ("*rawvideo*pipe:0*", 'head -c 9000000 >/dev/null; echo "no space" >&2; exit 1'),
        "decoder-dies": ("*noaccurate_seek*", f'{real} "$@" | head -c 20000000; exit 1'),
        "sound-dies": ("*f32le*pipe:0*", 'echo "no sound" >&2; exit 1'),
    }
    for name, (rule, action) in cases.items():
        clean()
        folder = os.path.join(CASE, name)
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "ffmpeg"), "w") as f:
            f.write(f'#!/bin/sh\ncase "$*" in *testsrc*) ;; {rule}) {action} ;; esac\nexec {real} "$@"\n')
        os.chmod(os.path.join(folder, "ffmpeg"), 0o755)
        begin = time.time()
        lines = export(video("code"), "x", path_dirs=folder, project=project(pieces))
        assert lines[-1].startswith("Failed "), (name, lines)
        assert os.listdir(OUT) == [] and time.time() - begin < 60, (name, os.listdir(OUT))
        print(f"     {name}: {lines[-1]}")
        time.sleep(0.3)
        assert programs() == [], (name, programs())


@check
def encoder_killed():
    clean()
    env = dict(os.environ, HOME=HOME, LD_LIBRARY_PATH=os.path.join(ROOT, "build", "lib"))
    p = subprocess.Popen([PROBE, "export", OUT, "path=" + video("code"), "project=" + project([piece(0, 300)] * 6)], env=env, cwd=CASE, stdout=subprocess.PIPE, text=True)
    pid = None
    for _ in range(400):
        # Only a child of this probe.
        kids = subprocess.run(["pgrep", "-a", "-P", str(p.pid), "ffmpeg"], capture_output=True, text=True).stdout.splitlines()
        pid = next((int(l.split()[0]) for l in kids if "rawvideo -pix_fmt rgba -s" in l), None)
        if pid:
            break
        time.sleep(0.05)
    assert pid, "the encoder did not start"
    time.sleep(0.3)
    os.kill(pid, signal.SIGKILL)
    out, _ = p.communicate(timeout=30)
    assert out.splitlines()[-1].startswith("Failed "), out
    assert os.listdir(OUT) == [], os.listdir(OUT)


def run(name):
    """One check in its own process. It gives its result and its words."""
    global CASE, OUT, HOME
    CASE = os.path.join(WORK, name)
    OUT, HOME = os.path.join(CASE, "out"), os.path.join(CASE, "home")
    os.makedirs(HOME)
    clean()
    said, bad = io.StringIO(), ""
    begin = time.time()
    with contextlib.redirect_stdout(said):
        try:
            globals()[name]()
            time.sleep(0.2)
            assert programs() == [], programs()
        except (AssertionError, OSError, subprocess.SubprocessError, StopIteration, KeyError, IndexError) as e:
            bad = repr(e)[:900]
    if not os.environ.get("KEEP"):
        shutil.rmtree(CASE, ignore_errors=True)
    return bad, said.getvalue(), time.time() - begin


def free_gb():
    return int(next(l for l in open("/proc/meminfo") if l.startswith("MemAvailable")).split()[1]) / 1e6


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    names = [f.__name__ for f in CHECKS if not sys.argv[1:] or any(a in f.__name__ for a in sys.argv[1:])]
    bad = 0
    try:
        make_videos()
        workers = 2 if free_gb() > 4 else 1
        with concurrent.futures.ProcessPoolExecutor(workers, multiprocessing.get_context("fork")) as pool:
            for name, (why, said, seconds) in zip(names, pool.map(run, names)):
                bad += why != ""
                print(f"{'FAIL' if why else 'ok  '} {name} {seconds:.0f} s {why}\n{said}", end="", flush=True)
    finally:
        if not os.environ.get("KEEP"):
            shutil.rmtree(WORK, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
