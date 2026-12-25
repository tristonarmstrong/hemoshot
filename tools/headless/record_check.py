#!/usr/bin/env python3
"""The full recording path on a real screen cast: tools/headless/record_check.py [NAME...]

It starts `build/hemoshot record` in tools/headless/live.sh, presses Start, and uses
`hemoshot record pause` and `stop`. Then it reads the video with ffprobe.
"""
import json, os, re, shutil, subprocess, sys, time
from suite import no_gpu_memory, run_cases

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = os.environ.get("HEMOSHOT_APP") or os.path.join(ROOT, "build", "hemoshot")
WORK = os.path.join(ROOT, "build", "record-check")
#        settings, area command, steps of the inner run, seconds of video
CASES = {
    "mp4": ({"record_system_audio": True}, ["record"], ["rec 2.5", "stop"], 2.5),
    "webm": ({"record_format": "Webm", "record_system_audio": True}, ["record"], ["rec 2.5", "stop"], 2.5),
    "both-sounds": ({"record_system_audio": True, "record_mic": True}, ["record"], ["rec 2.5", "stop"], 2.5),
    "no-sound": ({}, ["record"], ["rec 2.5", "stop"], 2.5),
    "pause": ({"record_system_audio": True}, ["record"], ["rec 2", "pause", "rec 2", "pause", "rec 1.5", "stop"], 3.5),
    "toggle": ({}, ["record"], ["rec 2.5", ""], 2.5),
    "area": ({}, ["area"], ["rec 2.5", "stop"], 2.5),
    "top-bar-webm": ({"record_format": "Webm", "record_system_audio": True}, ["record"], [], 2.7),
    "top-bar-mp4": ({"record_system_audio": True}, ["record"], [], 2.7),
    "killed-webm": ({"record_format": "Webm"}, ["record"], ["rec 2.5", "kill"], 2.5),
    # A window of 500x300 in a cast of 1280x720. The video must have only the window, without its shadow.
    "window": ({}, ["record"], ["rec 2.5", "stop"], 2.5),
    "discard": ({}, ["record"], ["rec 1.5", "discard"], 0),
    "mono": ({"record_system_audio": True, "record_mono": True}, ["record"], ["rec 2.5", "stop"], 2.5),
    "size": ({"record_max_size": 480}, ["record"], ["rec 2.5", "stop"], 2.5),
    "quality": ({"record_quality": "Ultra"}, ["record"], ["rec 2.5", "argv", "stop"], 2.5),
    # The default tone plays all the time. The chosen program is silent, so the video must be silent.
    "one-app-silent": ({"record_system_audio": True, "record_app": "Quiet App"}, ["record"], ["rec 2.5", "stop"], 2.5),
    "one-app": ({"record_system_audio": True, "record_app": "Loud App"}, ["record"], ["rec 2.5", "stop"], 2.5),
    "app-stops": ({"record_system_audio": True, "record_app": "Loud App"}, ["record"], ["rec 2", "quit-apps", "rec 2.5", "graph", "stop"], 4.5),
    # As a browser at a pause: the stream of the program ends, and a new one starts. The video goes on.
    "app-returns": ({"record_system_audio": True, "record_app": "Loud App"}, ["record"], ["rec 2", "quit-apps", "rec 1", "play 880", "rec 2.5", "graph", "stop"], 5.5),
    "app-two-streams": ({"record_system_audio": True, "record_app": "Loud App"}, ["record"], ["rec 1.5", "play 2500", "rec 2.5", "graph", "stop"], 4.0),
    "app-pause": ({"record_system_audio": True, "record_app": "Loud App"}, ["record"], ["rec 2", "pause", "quit-apps", "rec 1", "play 880", "rec 0.5", "pause", "rec 2", "stop"], 4.0),
    # The helper process of the recorder dies. The recorder starts it again.
    "app-helper-dies": ({"record_system_audio": True, "record_app": "Loud App"}, ["record"], ["rec 2", "kill-helper", "rec 2.5", "graph", "stop"], 4.5),
    # A white flash and a tone at the same time, each second.
    "app-sync": ({"record_system_audio": True, "record_app": "Loud App"}, ["record"], ["rec 6", "stop"], 6.0),
    # All sounds, and also with the microphone. The two sound devices have different clocks.
    "all-sync": ({"record_system_audio": True}, ["record"], ["rec 6", "stop"], 6.0),
    "both-sync": ({"record_system_audio": True, "record_mic": True}, ["record"], ["rec 9", "stop"], 9.0),
    # The recorder dies. Its hub and its links must go away.
    "app-killed": ({"record_system_audio": True, "record_app": "Loud App"}, ["record"], ["rec 2", "graph", "crash", "rec 1", "graph", "stop!"], 2.0),
    "app-gone": ({"record_system_audio": True, "record_app": "No Such App"}, ["record"], ["term"], 0),
    "mic-chosen": ({"record_mic": True, "record_mic_device": "microphone"}, ["record"], ["rec 2.5", "stop"], 2.5),
    "mic-gone": ({"record_mic": True, "record_mic_device": "no-such-device"}, ["record"], ["rec 2.5", "stop"], 2.5),
    # The level meters run while the setup window is open, and end when the recording starts or the program dies.
    # The computer has no microphone at all: the headset is gone, and the lid of the laptop is closed.
    "no-mic": ({"record_mic": True, "record_mic_device": "no-such-device"}, ["record"], ["rec 2.5", "stop"], 2.5),
    "no-mic-both": ({"record_mic": True, "record_system_audio": True, "record_mic_device": "no-such-device"}, ["record"], ["rec 2.5", "stop"], 2.5),
    "meters": ({"record_mic": True, "record_system_audio": True}, ["record"], ["rec 1", "discard"], 0),
    "meters-killed": ({"record_mic": True, "record_app": "Loud App", "record_system_audio": True}, ["record"], [], 0),
    # The saved answer of the trials names an encoder that cannot work. The software encoder takes over.
    "encoder-falls-back": ({}, ["record"], ["rec 4", "stop"], 3.0),
    # A full laptop screen that moves, with two sound sources. A slow encoder makes the picture late, and then the sound gets holes.
    "large": ({"record_mic": True, "record_system_audio": True}, ["record"], ["rec 10", "stop"], 10.0),
    "disk-full": ({}, ["record"], ["rec 2.5", "fill", "rec 3"], 3.5),
    "disk-refused": ({}, ["record"], ["term"], 0),
    "quiet-discard": ({}, ["record"], ["rec 1.5", "discard"], 0),
    "quiet-crash": ({}, ["record"], ["rec 2", "crash", "rec 1", "stop!"], 2.0),
    "quiet-signal": ({}, ["record"], ["rec 2.5", "term"], 2.5),
    "quiet-off": ({"record_quiet": False}, ["record"], ["rec 1.5", "discard"], 0),
    # After Restart, the countdown runs again, and the video has only the second take.
    "restart": ({}, ["record"], ["rec 4", "restart", "rec 5.5", "stop"], 2.5),
    # "Editable pointer" is on, but this desktop has no extension. The pointer must be in the picture.
    "editable-no-extension": ({"record_pointer_apart": True}, ["record"], ["rec 2.5", "stop"], 2.5),
}


# The window can be late under load. So the key comes again until the recording takes its lock.
PRESS = "until Return hemoshot/record.lock"
START = f"wait 3.5, {PRESS}, wait 2"
STEPS = {"restart": f"wait 3.5, {PRESS}, wait 14", "area": f"wait 3, move 300 150, down, move 980 580, up, wait 0.5, key r, wait 2, {PRESS}, wait 2",
         # A place where the video is one color without the pointer.
         "editable-no-extension": f"wait 3.5, {PRESS}, wait 0.5, move 100 600, wait 2"}
SIZES = {"area": (680, 430), "window": (500, 300), "size": (854, 480), "large": (3024, 1964)}


def count_meters():
    """The level meters of this case that run now."""
    found = subprocess.run(["pgrep", "-f", "gst-launch-1.0 -m .*level interval"], capture_output=True, text=True).stdout.split()
    n = 0
    for pid in found:
        try: n += ("HOME=" + os.environ["HOME"] + "\0").encode() in open(f"/proc/{pid}/environ", "rb").read()
        except OSError: pass
    return n


def play(client, freq=880, wave="sine"):
    return subprocess.Popen(["gst-launch-1.0", "-q", "audiotestsrc", "is-live=true", f"wave={wave}", f"freq={freq}", "!", "pulsesink", f"client-name={client}"], stderr=subprocess.DEVNULL)


def show_graph():
    """Tells if the hub is there, which speaker is the default one, how often the programs play on it, and the segments."""
    nodes = subprocess.run(["pw-cli", "ls", "Node"], capture_output=True, text=True).stdout
    links = subprocess.run(["pw-link", "-l", "-i"], capture_output=True, text=True).stdout
    # On a busy computer, `pw-metadata` can end before it has the answer.
    default = None
    for _ in range(10):
        default = default or re.search(r'"name":\s*"([^"]*)"', subprocess.run(["pw-metadata", "0", "default.audio.sink"], capture_output=True, text=True).stdout)
    on_speaker = links.partition("speaker:playback_FL")[2].partition("speaker:")[0].count("Loud App:")
    parts = sum(f.count(".part") and not f.endswith(".log") for _, _, fs in os.walk(os.environ["HOME"] + "/Videos") for f in fs)
    print(f"graph hub={'hemoshot-hub' in nodes} default={default and default[1]} on-speaker={on_speaker} parts={parts}", flush=True)


def inner(name):
    """Runs inside the headless desktop."""
    settings, command, steps, _ = CASES[name]
    if name.endswith("-sync"):
        flash = os.environ["HOME"] + "/flash.mkv"
        ball = subprocess.Popen(["gst-launch-1.0", "-q", "filesrc", f"location={flash}", "!", "matroskademux", "name=d", "d.", "!", "queue", "!", "videoconvert", "!", "waylandsink",
                                 "d.", "!", "queue", "!", "audioconvert", "!", "audioresample", "!", "pulsesink", "client-name=Loud App"], stderr=subprocess.DEVNULL)
    elif name == "window": ball = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "headless", "window.py")], stderr=subprocess.DEVNULL)
    else:
        w, h = (2800, 1700) if name == "large" else (640, 400)
        ball = subprocess.Popen(f"gst-launch-1.0 -q videotestsrc pattern=ball is-live=true ! video/x-raw,width={w},height={h},framerate=30/1 "
                            "! videoconvert ! waylandsink".split(), stderr=subprocess.DEVNULL)
    apps = []
    for client, wave in (("Quiet App", "silence"), ("Loud App", "sine")):
        if name.startswith("one-app") or name in ("app-stops", "app-returns", "app-two-streams", "app-pause", "app-killed", "app-helper-dies", "meters-killed"): apps.append(play(client, wave=wave))
    time.sleep(1)
    if name == "window":
        open(os.environ["MOCK_WINDOW"], "w").close()
        for _ in range(30):
            if not os.path.exists(os.environ["MOCK_WINDOW"]): break
            time.sleep(0.1)
    # The errors of the program, for a case that fails.
    app = subprocess.Popen([APP, *command], stderr=open(os.environ["HOME"] + "/app.log", "w"))
    try:
        if name.startswith("meters"):
            time.sleep(1.5)  # The setup window is open. drive.py has not pressed Return yet.
            print("meters in setup", count_meters(), flush=True)
            if name == "meters-killed":
                subprocess.run(["pkill", "-KILL", "-P", str(app.pid)]); app.wait(8); time.sleep(1)
                print("meters after kill", count_meters(), flush=True)
                print("app exit 0", flush=True)
                return
        time.sleep(2.5)  # drive.py presses Return in this time
        # The times count from the start of the recording. Some cases never start one.
        end = time.monotonic() + (4 if name in ("app-gone", "disk-refused") else 12)
        while time.monotonic() < end and subprocess.run(["pgrep", "-f", "gst-launch-1.0 -e -q pipewiresrc.*" + os.environ["HOME"]], capture_output=True).returncode != 0:
            time.sleep(0.05)
        if name == "meters": time.sleep(1); print("meters while recording", count_meters(), flush=True)
        for step in steps:
            word, _, seconds = step.partition(" ")
            if word == "kill": subprocess.run(["pkill", "-KILL", "-f", "gst-launch-1.0 -e -q pipewiresrc.*" + os.environ["HOME"]]); continue
            if word == "rec": time.sleep(float(seconds)); continue
            if word == "quit-apps":
                for a in apps: a.kill(); a.wait()
                continue
            if word == "play": apps.append(play("Loud App", seconds)); continue
            if word == "kill-helper": subprocess.run(["pkill", "-KILL", "-x", "pw-cli"]); continue
            if word == "graph": show_graph(); continue
            if word == "fill":
                with open(os.environ["HEMOSHOT_FREE_FILE"], "w") as f: f.write("100\n")
                continue
            if word == "argv":
                for pid in filter(str.isdigit, os.listdir("/proc")):
                    try: words = open(f"/proc/{pid}/cmdline", "rb").read().decode().split("\0")
                    except OSError: continue
                    if "openh264enc" in words and any(os.environ["HOME"] in w for w in words): print("encoder", words[words.index("openh264enc") + 1], flush=True)
                continue
            if word == "crash": subprocess.run(["pkill", "-KILL", "-P", str(app.pid)]); app.wait(8); subprocess.run(["pkill", "-KILL", "-f", "gst-launch-1.0 -e -q pipewiresrc.*" + os.environ["HOME"]]); print("banners after crash", open(os.environ["HOME"] + "/banners").read().strip(), flush=True); continue
            # The signal goes to the recorder, the child of the program.
            if word == "term": subprocess.run(["pkill", "-TERM", "-P", str(app.pid)]); continue
            if word == "stop!": subprocess.run([APP, "record", "stop"], timeout=10); print("app exit 0", flush=True); continue
            print("control", repr(word), subprocess.run([APP, "record", *filter(None, [word])], timeout=10).returncode, flush=True)
        if name not in ("quiet-crash", "app-killed"): print("app exit", app.wait(8), flush=True)
    finally:
        for a in apps: a.kill()
        ball.kill()
        subprocess.run(["pkill", "-P", str(app.pid)])
        if app.poll() is None: app.kill()


def tail(home, text):
    """The last lines of the run, and the errors of the program."""
    log = home + "/app.log"
    errors = open(log, errors="replace").read() if os.path.exists(log) else ""
    print("   ", "\n    ".join(text.splitlines()[-25:] + errors.splitlines()[:8]), flush=True)


def make_flash(path):
    """A small black video with a white flash and a tone of 3000 Hz for 0.1 s at the start of each second."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=black:s=160x100:r=30,format=yuv420p,drawbox=color=white:t=fill:enable='lt(mod(t,1),0.1)'",
                    "-f", "lavfi", "-i", "aevalsrc='sin(2*PI*3000*t)*lt(mod(t,1),0.1)':s=48000", "-t", "20", "-c:v", "rawvideo", "-c:a", "pcm_s16le", path], check=True)


def levels(video, hz, step=0.01):
    """The level of the tone `hz` for each `step` seconds of the video, from 0 to 1."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-vn", "-af", f"aresample=48000:async=1:first_pts=0,bandpass=f={hz}:w=300", "-ac", "1", "-f", "f32le", "-"], capture_output=True, check=True).stdout
    wave, n = memoryview(raw[:len(raw) // 4 * 4]).cast("f"), int(48000 * step)
    return [max(map(abs, wave[i:i + n])) for i in range(0, len(wave) - n, n)]


def starts(times, on):
    """The times where a list of values becomes true, not at the start."""
    return [t for t, a, b in zip(times[1:], on, on[1:]) if b and not a]


def picture_times(video, chain):
    """The time and the highest brightness of each frame that `chain` gives."""
    text = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-an", "-vf", f"{chain}signalstats,metadata=print:file=-", "-f", "null", "-"], capture_output=True, text=True, check=True).stdout
    return [(float(t), int(y)) for t, y in re.findall(r"pts_time:(\S+).*?YMAX=(\d+)", text, re.S)]


def sync_error(video):
    """The time from each flash to its tone, in ms."""
    seen, heard = picture_times(video, "crop=80:40,"), levels(video, 3000, 0.002)
    flashes = starts([t for t, _ in seen], [y > 150 for _, y in seen])
    # A tone has quiet moments of less than 2 ms only.
    tones = starts([i * 0.002 for i in range(len(heard))], [any(v > 0.1 for v in heard[max(i - 5, 0):i + 1]) for i in range(len(heard))])
    return [round((min(tones, key=lambda t: abs(t - f)) - f) * 1000) for f in flashes] if tones else []


def program_problems(name, video, length, seconds, text, errors):
    """The checks for the sound of one program: the video has no hole, and each part has the right sound."""
    why = []
    # The other cases have the same delay at the start and at the end. A new segment costs a second.
    joints = name == "app-pause"
    if abs(length - (seconds - 0.2 - 0.25 * joints)) > 0.3: why.append("the length is not exact")
    if "graph" in text and re.search(r"parts=(?!1\b)", text): why.append("there is a new segment")
    if re.search(r"default=(?!speaker\b)", text): why.append("the default speaker changed: " + re.search(r"default=(\S+)", text)[1])
    for step in re.findall(r"graph hub=(\w+)", text)[:1]:
        if step != "True": why.append("there is no hub")
    moving = [t for t, _ in picture_times(video, "mpdecimate,")]
    hole, at = max((b - a, a) for a, b in zip([0, *moving], [*moving, length]))
    if hole > 0.35: why.append(f"the picture stops for {hole:.1f} s at {at:.1f} s")
    level = levels(video, 880)
    loud = [max(level[i:i + 10]) > 0.1 for i in range(0, len(level), 10)]
    line = "".join("#" if l else "." for l in loud)
    # The time from the start until the program ends its sound, and the end of the video.
    want = {"app-stops": r"\.{0,3}#{14,22}\.{21,}$", "app-returns": r"\.{0,3}#{14,22}\.{8,14}#{20,}\.?$", "app-pause": r"\.{0,3}#{14,22}\.{0,4}#{12,}\.?$",
            "app-helper-dies": r"\.{0,3}#{14,}\.{0,14}#{10,}\.?$"}.get(name, r"\.{0,3}#+\.?$")
    if not re.match(want, line): why.append(f"the sound is at the wrong times: {line}")
    if name == "app-two-streams":
        second = [v > 0.1 for v in levels(video, 2500, 0.1)]
        if any(second[:10]) or not all(second[20:-2]): why.append("the second stream is not in the video")
    if ("stopped its sound" in errors) != (name == "app-stops"): why.append("wrong word about the program")
    return why, line


def outer(name):
    settings, _, _, seconds = CASES[name]
    home = os.path.join(WORK, name)
    shutil.rmtree(home, ignore_errors=True)
    os.makedirs(os.path.join(home, ".config", "hemoshot"))
    os.makedirs(os.path.join(home, ".local", "state", "hemoshot"))
    json.dump({"after_edit": False, **settings}, open(os.path.join(home, ".config", "hemoshot", "settings.json"), "w"))
    json.dump({"token": "", "window": name == "window", "countdown": 3 if name == "restart" else 0}, open(os.path.join(home, ".local", "state", "hemoshot", "recorder.json"), "w"))
    env = dict(os.environ, HOME=home, XDG_CONFIG_HOME=home + "/.config", XDG_STATE_HOME=home + "/.local/state",
               LD_LIBRARY_PATH=os.path.join(ROOT, "build", "lib"), PATH=home + "/bin:" + os.environ["PATH"],
               HEMOSHOT_FREE_FILE=home + "/free")
    if name == "encoder-falls-back":
        version = subprocess.run(["gst-launch-1.0", "--version"], capture_output=True, text=True).stdout.splitlines()[0].strip()
        with open(home + "/.local/state/hemoshot/encoder", "w") as f: f.write(version + "\nnvh264enc\n9000000000\n")
    # A fake gsettings, so that no setting of the user changes. It writes each value that it gets.
    os.makedirs(home + "/bin")
    with open(home + "/bin/gsettings", "w") as f:
        f.write('#!/bin/sh\ncase "$1 $3" in\n"get show-banners") cat "$HOME/banners" ;;\n"set show-banners") echo "$4" > "$HOME/banners"; echo "$4" >> "$HOME/banners.log" ;;\n*) echo "@as []" ;;\nesac\n')
    os.chmod(home + "/bin/gsettings", 0o755)
    with open(home + "/banners", "w") as f: f.write("true\n")
    with open(home + "/free", "w") as f: f.write("100\n" if name == "disk-refused" else "100000\n")
    # This case reads the settings of the software encoder. The others use the encoder that works here.
    if name == "quality": env["HEMOSHOT_ENCODER"] = "software"
    if name.endswith("-sync"): make_flash(home + "/flash.mkv")
    if name.startswith("no-mic"): env["MOCK_NO_MIC"] = "1"
    if name == "large": env["SIZE"] = "3024x1964"
    if name == "window": env["MOCK_WINDOW"] = home + "/choose"
    if name.startswith("top-bar"): env["MOCK_END_MS"] = "5500"
    try:
        got = subprocess.run([os.path.join(ROOT, "tools", "headless", "live.sh"), STEPS.get(name, START), sys.executable, __file__, "--inner", name],
                             env=env, capture_output=True, text=True, timeout=90)
    except subprocess.TimeoutExpired as e:
        print("FAIL", name, "it took too long", (e.stdout or b"").decode()[-600:], (e.stderr or b"").decode()[-1500:], flush=True)
        return False
    if os.path.exists(home + "/app.log") and no_gpu_memory(open(home + "/app.log", errors="replace").read()):
        print("--  ", name, "not run: no GPU memory", flush=True)
        return None
    text, why = got.stdout, []
    if "app exit 0" not in text: why.append("the app did not end well")
    files = [os.path.join(d, f) for d, _, fs in os.walk(os.path.join(home, "Videos")) for f in fs]
    # A program that died leaves the messages of the encoder beside the video.
    if name in ("quiet-crash", "app-killed"): files = [f for f in files if not f.endswith(".log")]
    videos = [f for f in files if re.search(r"\.(mp4|webm)$", f)]
    banners = open(home + "/banners.log").read().split() if os.path.exists(home + "/banners.log") else []
    want = [] if name in ("quiet-off", "app-gone", "disk-refused") else ["false", "true"]
    if name == "restart": want = ["false", "true"]
    if name in ("meters-killed",): want = []
    if banners != want: why.append(f"banners changed {banners}, not {want}")
    if os.path.exists(home + "/.local/state/hemoshot/banners-off"): why.append("the banner note is left")
    if name in ("quiet-crash", "app-killed") and "banners after crash false" not in text: why.append("the crash did not leave the banners off")
    if name == "quality" and "encoder bitrate=6635520" not in text: why.append("wrong bit rate")
    if name == "disk-full" and "Less than 512 MB" not in got.stderr: why.append("no word about the disk")
    if name == "app-killed" and re.findall(r"graph hub=(\w+)", text) != ["True", "False"]: why.append("the hub stays after the recorder died")
    if name == "app-helper-dies" and "has a gap" not in got.stderr: why.append("no word about the gap")
    if name == "meters" and ("meters in setup 2" not in text or "meters while recording 0" not in text): why.append("wrong meters")
    if name == "meters-killed" and ("meters in setup 2" not in text or "meters after kill 0" not in text): why.append("a meter did not end")
    if name == "mic-gone" and "not connected" not in got.stderr: why.append("no word about the microphone")
    if name.startswith("no-mic") and "No microphone is connected" not in got.stderr: why.append("no word about the microphone")
    if name == "mp4" and "Recording saved" not in got.stderr: why.append("no notification")
    if seconds == 0:
        if files: why.append(f"files are left: {files}")
        print("FAIL" if why else "ok  ", name, "; ".join(why), flush=True)
        if why: tail(home, text + got.stderr)
        return not why
    if len(files) != 1 or len(videos) != 1: why.append(f"wrong files: {files}")
    facts = ""
    if name == "encoder-falls-back" and "openh264enc" not in open(home + "/.local/state/hemoshot/encoder").read(): why.append("the bad encoder is still saved")
    if videos:
        p = json.loads(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format", "-of", "json", videos[0]], capture_output=True, text=True).stdout)
        if not p.get("streams"):
            print("FAIL", name, f"ffprobe cannot read {videos[0]} of {os.path.getsize(videos[0])} bytes", flush=True); return False
        v = [s for s in p["streams"] if s["codec_type"] == "video"]; a = [s for s in p["streams"] if s["codec_type"] == "audio"]
        length, frames = float(p["format"].get("duration", 0)), int(v[0]["nb_read_frames"])
        facts = f"{v[0]['codec_name']} {v[0]['width']}x{v[0]['height']} {length:.1f} s {frames} frames" + (f" + {a[0]['codec_name']}" if a else "")
        if name == "mono" and (not a or a[0]["channels"] != 1): why.append("not mono")
        if (v[0]["width"], v[0]["height"]) != SIZES.get(name, (1280, 720)): why.append("wrong size")
        if not seconds - 0.8 <= length <= seconds + 1.5: why.append(f"the length is not about {seconds} s")
        if frames < length * 24: why.append("too few frames")
        sound = bool(settings.get("record_system_audio") or settings.get("record_mic"))
        if name == "no-mic": sound = False
        if bool(a) != sound: why.append("wrong sound tracks")
        if a:
            vol = subprocess.run(["ffmpeg", "-hide_banner", "-i", videos[0], "-vn", "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True).stderr
            m = re.search(r"mean_volume: (\S+) dB", vol); facts += f" {m and m[1]} dB"
            if name == "one-app-silent":
                if not m or float(m[1]) > -60: why.append("the sound of another program is in the video")
            # The test microphone is silent.
            elif settings.get("record_system_audio") and (not m or float(m[1]) < -40): why.append("the sound is silent")
        if name in ("app-stops", "app-returns", "app-two-streams", "app-pause", "app-helper-dies"):
            more, line = program_problems(name, videos[0], length, seconds, text, got.stderr)
            why += more; facts += f" {line}"
        if name.endswith("-sync"):
            off = sync_error(videos[0]); facts += f", sound after picture {off} ms"
            # One frame takes 33 ms, so one value can be higher than the mean.
            if len(off) < 4 or abs(sum(off) / len(off)) > (50 if name == "app-sync" else 80) or max(map(abs, off)) > 110: why.append("sound and picture are not together")
        if name == "large":
            late = float(a[0]["duration"]) - float(v[0]["duration"]) if a else 0
            seen = len(picture_times(videos[0], "scale=756:-2,mpdecimate=hi=64:lo=32:frac=0.0001,"))
            # The first and the last parts of a second are not complete.
            holes = sum(x < 0.01 for x in levels(videos[0], 440, 0.02)[25:-25])
            facts += f", {seen / length:.0f} different pictures/s, sound {late:.1f} s longer, {holes * 20} ms of holes"
            if seen < length * 24: why.append("the picture is not smooth")
            if abs(late) > 0.4: why.append("the picture and the sound do not end together")
            if holes: why.append("the sound has holes")
        moves = subprocess.run(["ffmpeg", "-v", "error", "-i", videos[0], "-an", "-vf", "mpdecimate", "-f", "framemd5", "-"], capture_output=True, text=True).stdout
        if len(moves.splitlines()) < (12 if name.endswith("-sync") else 20): why.append("the picture does not move")
    if name == "editable-no-extension" and videos:
        crop = subprocess.run(["ffmpeg", "-v", "error", "-sseof", "-0.6", "-i", videos[0], "-frames:v", "1", "-vf", "crop=40:40:96:596,format=gray", "-f", "rawvideo", "-"], capture_output=True).stdout
        facts += f", contrast at the pointer {max(crop, default=0) - min(crop, default=0)}"
        if not crop or max(crop) - min(crop) < 60: why.append("the pointer is not in the picture")
        if os.path.exists(home + "/.local/share/hemoshot/pointer"): why.append("there is pointer data")
        if "after you export" in got.stderr or "Recording saved" not in got.stderr: why.append("wrong notification")
    print("FAIL" if why else "ok  ", name, facts, "; ".join(why), flush=True)
    if why: tail(home, text + got.stderr)
    return not why


if sys.argv[1:2] == ["--inner"]:
    inner(sys.argv[2])
else:
    sys.exit(run_cases(sys.argv[1:] or CASES, outer))
