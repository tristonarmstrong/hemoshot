#!/usr/bin/env python3
"""The full recording path on a real screen cast: tools/headless/record_check.py [NAME...]

It starts `build/bloodshot record` in tools/headless/live.sh, presses Start, and uses
`bloodshot record pause` and `stop`. Then it reads the video with ffprobe.
"""
import json, os, re, shutil, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.path.join(ROOT, "build", "bloodshot")
WORK = os.path.join(ROOT, "build", "record-check")
#        settings, area command, steps of the inner run, seconds of video
CASES = {
    "mp4": ({"record_system_audio": True}, ["record"], ["rec 2.5", "stop"], 2.5),
    "webm": ({"record_format": "Webm", "record_system_audio": True}, ["record"], ["rec 2.5", "stop"], 2.5),
    "both-sounds": ({"record_system_audio": True, "record_mic": True}, ["record"], ["rec 2.5", "stop"], 2.5),
    "no-sound": ({}, ["record"], ["rec 2.5", "stop"], 2.5),
    "pause": ({"record_system_audio": True}, ["record"], ["rec 2", "pause", "rec 2", "pause", "rec 1.5", "stop"], 3.5),
    "toggle": ({}, ["record"], ["rec 2.5", ""], 2.5),
    "area": ({}, ["area"], ["rec 5", "stop"], 2.5),
    "top-bar-webm": ({"record_format": "Webm", "record_system_audio": True}, ["record"], [], 2.7),
    "top-bar-mp4": ({"record_system_audio": True}, ["record"], [], 2.7),
    "killed-webm": ({"record_format": "Webm"}, ["record"], ["rec 2.5", "kill"], 2.5),
    # A window of 500x300 in a cast of 1280x720. The video must have only the window, without its shadow.
    "window": ({}, ["record"], ["rec 2.5", "stop"], 2.5),
    "discard": ({}, ["record"], ["rec 1.5", "discard"], 0),
}


START = "wait 3.5, key Return, wait 2"
STEPS = {"area": "wait 3, move 300 150, down, move 980 580, up, wait 0.5, key r, wait 2, key Return, wait 2"}
SIZES = {"area": (680, 430), "window": (500, 300)}


def inner(name):
    """Runs inside the headless desktop."""
    settings, command, steps, _ = CASES[name]
    if name == "window": ball = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "headless", "window.py")], stderr=subprocess.DEVNULL)
    else: ball = subprocess.Popen("gst-launch-1.0 -q videotestsrc pattern=ball is-live=true ! video/x-raw,width=640,height=400,framerate=30/1 "
                            "! videoconvert ! waylandsink".split(), stderr=subprocess.DEVNULL)
    time.sleep(1)
    if name == "window":
        open(os.environ["MOCK_WINDOW"], "w").close()
        for _ in range(30):
            if not os.path.exists(os.environ["MOCK_WINDOW"]): break
            time.sleep(0.1)
    app = subprocess.Popen([APP, *command], stderr=subprocess.DEVNULL)
    try:
        time.sleep(4)  # drive.py presses Return in this time
        for step in steps:
            word, _, seconds = step.partition(" ")
            if word == "kill": subprocess.run(["pkill", "-KILL", "-f", "gst-launch-1.0 -e -q pipewiresrc.*" + os.environ["HOME"]]); continue
            if word == "rec": time.sleep(float(seconds)); continue
            print("control", repr(word), subprocess.run([APP, "record", *filter(None, [word])], timeout=10).returncode, flush=True)
        print("app exit", app.wait(8), flush=True)
    finally:
        ball.kill()
        subprocess.run(["pkill", "-P", str(app.pid)])
        if app.poll() is None: app.kill()


def outer(name):
    settings, _, _, seconds = CASES[name]
    home = os.path.join(WORK, name)
    shutil.rmtree(home, ignore_errors=True)
    os.makedirs(os.path.join(home, ".config", "bloodshot"))
    os.makedirs(os.path.join(home, ".local", "state", "bloodshot"))
    json.dump({"after_edit": False, **settings}, open(os.path.join(home, ".config", "bloodshot", "settings.json"), "w"))
    json.dump({"token": "", "window": name == "window", "countdown": 0}, open(os.path.join(home, ".local", "state", "bloodshot", "recorder.json"), "w"))
    env = dict(os.environ, HOME=home, XDG_CONFIG_HOME=home + "/.config", XDG_STATE_HOME=home + "/.local/state",
               LD_LIBRARY_PATH=os.path.join(ROOT, "build", "lib"))
    if name == "window": env["MOCK_WINDOW"] = home + "/choose"
    if name.startswith("top-bar"): env["MOCK_END_MS"] = "3200"
    got = subprocess.run([os.path.join(ROOT, "tools", "headless", "live.sh"), STEPS.get(name, START), sys.executable, __file__, "--inner", name],
                         env=env, capture_output=True, text=True, timeout=60)
    text, why = got.stdout, []
    if "app exit 0" not in text: why.append("the app did not end well")
    files = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(home, "Videos")) for f in fs]
    videos = [f for f in files if re.search(r"\.(mp4|webm)$", f)]
    if seconds == 0:
        if files: why.append(f"files are left: {files}")
        print("FAIL" if why else "ok  ", name, "; ".join(why)); return not why
    if len(files) != 1 or len(videos) != 1: why.append(f"wrong files: {files}")
    facts = ""
    if videos:
        p = json.loads(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", videos[0]], capture_output=True, text=True).stdout)
        v = [s for s in p["streams"] if s["codec_type"] == "video"]; a = [s for s in p["streams"] if s["codec_type"] == "audio"]
        length, frames = float(p["format"].get("duration", 0)), int(v[0]["nb_read_frames"])
        facts = f"{v[0]['codec_name']} {v[0]['width']}x{v[0]['height']} {length:.1f} s {frames} frames" + (f" + {a[0]['codec_name']}" if a else "")
        if (v[0]["width"], v[0]["height"]) != SIZES.get(name, (1280, 720)): why.append("wrong size")
        if not seconds - 0.8 <= length <= seconds + 1.5: why.append(f"the length is not about {seconds} s")
        if frames < length * 24: why.append("too few frames")
        sound = bool(settings.get("record_system_audio"))
        if bool(a) != sound: why.append("wrong sound tracks")
        if a:
            vol = subprocess.run(["ffmpeg", "-hide_banner", "-i", videos[0], "-vn", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
            m = re.search(r"mean_volume: (\S+) dB", vol); facts += f" {m and m[1]} dB"
            if not m or float(m[1]) < -40: why.append("the sound is silent")
        moves = subprocess.run(["ffmpeg", "-v", "error", "-i", videos[0], "-an", "-vf", "mpdecimate", "-f", "framemd5", "-"], capture_output=True, text=True).stdout
        if len(moves.splitlines()) < 20: why.append("the picture does not move")
    print("FAIL" if why else "ok  ", name, facts, "; ".join(why), flush=True)
    if why: print("   ", "\n    ".join((text + got.stderr).splitlines()[-25:]))
    return not why


if sys.argv[1:2] == ["--inner"]:
    inner(sys.argv[2])
else:
    results = [outer(n) for n in (sys.argv[1:] or CASES)]
    print(f"{sum(results)} of {len(results)} checks passed")
    sys.exit(0 if all(results) else 1)
