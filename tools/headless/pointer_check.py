#!/usr/bin/env python3
"""The pointer data against the real video: tools/headless/pointer_check.py [NAME...]

It starts a private headless GNOME Shell with our extension, records it with `build/reel-probe pointer`, and finds the
pointer in each frame of the video. Build first: tools/b build reel.probe.main -o build/reel-probe

The sandbox has no network, no system bus, no user folder, no input devices and no sound devices of this computer.
So nothing here can reach the real desktop.
"""
import json, os, random, re, shutil, stat, subprocess, sys, time
from suite import REGISTRY, run_cases

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WORK = os.path.join(ROOT, "build", "pointer-check")
UUID = "bloodshot@klectr.dev"
LONG = "1500,go,5000,stop"
PAUSES = "1500,go,2500,pause,1300,pause,2600,pause,700,pause,2000,stop"
#        arguments of the recorder, size of the video, other choices
CASES = {
    "screen": ([f"script={LONG}"], (1280, 720), {}),
    "screen-pauses": ([f"script={PAUSES}"], (1280, 720), {}),
    "area": ([f"script={LONG}", "area=200,100,701,401"], (700, 400), {}),
    "editable": (["mode=editable", f"script={LONG}"], (1280, 720), {"square": True}),
    "editable-area-pauses": (["mode=editable", "area=200,100,701,401", f"script={PAUSES}"], (700, 400), {"square": True}),
    # The sound device gives the clock of the pipeline.
    "webm-sound-pauses": (["format=webm", "sound=1", f"script={PAUSES}"], (1280, 720), {}),
    "restart": (["script=1500,go,1500,restart,500,go,3500,stop"], (1280, 720), {}),
    "window": (["window=1", "script=2500,go,5000,stop"], (500, 300), {"window": 1}),
    # The user chose a smaller video. The places and the pictures of the pointer become smaller too.
    "small-video": (["mode=editable", "max=480", f"script={LONG}"], (854, 480), {"square": True, "pixels": 480 / 720}),
    # The hardware encoder is off.
    "software": (["mode=editable", "software=1", f"script={LONG}"], (1280, 720), {"square": True}),
    # A screen of 1280x720 pixels with a scale of 1.25.
    "scale": (["mode=editable", f"script={LONG}"], (1280, 720), {"square": True, "scale": (1.25, "1024x576")}),
    "scale-area": ([f"script={LONG}", "area=200,100,701,401"], (700, 400), {"scale": (1.25, "1024x576")}),
    # Mutter gives a window with a scale of 2 here, but it draws the pointer with a scale of 1.25 and at a wrong place.
    # So the window draws a square where the events say, and the desktop draws no pointer.
    "scale-window": (["mode=editable", "window=1", "script=2500,go,5000,stop"], (1000, 600), {"window": 1, "square": True, "pixels": 2, "scale": (1.25, "1024x576")}),
    "two-windows": (["window=1", "script=2500,go,5000,stop"], (500, 300), {"window": 2}),
    "no-extension": (["mode=editable", f"script={LONG}"], (1280, 720), {"extension": False, "track": False}),
    # The extension stops during the recording.
    "extension-ends": (["mode=editable", f"script={LONG}"], (1280, 720), {"square": True, "end_extension": True}),
    "killed": (["script=1500,go,9000,stop"], None, {"kill": True}),
    "menu": (["script=1500,go,9000,stop"], None, {"menu": True}),
}


# Inside the sandbox.

def client():
    """A dark window. A click changes its color, and with "square" it draws a white square at the pointer."""
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gdk, Gtk
    square, small = "square" in sys.argv, "small" in sys.argv
    state = {"x": -100, "y": -100, "on": False}

    def draw(area, cr, w, h):
        cr.set_source_rgb(0, 0, 0.45 if state["on"] else 0); cr.paint()
        if square:
            cr.set_source_rgb(1, 1, 1); cr.rectangle(round(state["x"]) - 8, round(state["y"]) - 8, 16, 16); cr.fill()

    def start(app):
        window = Gtk.ApplicationWindow(application=app, title="target", default_width=500, default_height=300)
        window.set_titlebar(Gtk.Box(visible=False))
        area = Gtk.DrawingArea(); area.set_draw_func(draw); window.set_child(area)
        area.set_cursor(Gdk.Cursor.new_from_name("default"))
        def moved(_, x, y): state.update(x=x, y=y); area.queue_draw()
        def pressed(*_): state["on"] = not state["on"]; print("client click", round(time.monotonic() * 1000), flush=True); area.queue_draw()
        motion = Gtk.EventControllerMotion(); motion.connect("motion", moved); area.add_controller(motion)
        click = Gtk.GestureClick(button=0); click.connect("pressed", pressed); area.add_controller(click)
        if not small: window.fullscreen()
        window.present()

    app = Gtk.Application(application_id=None); app.connect("activate", start); app.run([])


def shell(script):
    """Runs JavaScript in the private shell, which has --unsafe-mode."""
    from gi.repository import Gio, GLib
    ok, text = Gio.bus_get_sync(Gio.BusType.SESSION).call_sync("org.gnome.Shell", "/org/gnome/Shell", "org.gnome.Shell", "Eval",
        GLib.Variant("(s)", (script,)), None, 0, 5000, None).unpack()
    if not ok: print("Eval failed:", text, flush=True)
    return text


def picture(name):
    from gi.repository import Gio, GLib
    Gio.bus_get_sync(Gio.BusType.SESSION).call_sync("org.gnome.Shell", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot", "Screenshot",
        GLib.Variant("(bbs)", (True, False, os.path.join(os.environ["HOME"], name))), None, 0, 5000, None)


def set_scale(scale):
    from gi.repository import Gio, GLib
    def ask(method, args=None):
        name = "org.gnome.Mutter.DisplayConfig"
        return Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(name, "/org/gnome/Mutter/DisplayConfig", name, method, args, None, 0, 5000, None).unpack()
    serial, monitors, _, _ = ask("GetCurrentState")
    (connector, *_), modes, _ = monitors[0]
    near = min(modes[0][5], key=lambda s: abs(s - scale))
    ask("ApplyMonitorsConfig", GLib.Variant("(uua(iiduba(ssa{sv}))a{sv})", (serial, 1, [(0, 0, near, 0, True, [(connector, modes[0][0], {})])], {})))
    time.sleep(0.5)
    print("scale", near, shell("[global.stage.width, global.stage.height].join()"), flush=True)


STATUS = f"""(() => {{ const e = Main.extensionManager.lookup('{UUID}').stateObj;
    return [e._menu._state, String(e._service._caller), String(e._service._log), e._menu.visible].join(' '); }})()"""


def inner(name):
    args, _, more = CASES[name]
    home = os.environ["HOME"]
    while shell("Main.layoutManager._startingUp") != "false": time.sleep(0.1)
    shell("Main.overview.hide()")
    while shell("Main.overview.visible || Main.modalCount > 0") != "false": time.sleep(0.1)
    if more.get("scale"): set_scale(more["scale"][0])
    windows = []
    for i in range(max(more.get("window", 0), 1)):
        flags = (["square"] if more.get("square") else []) + (["small"] if more.get("window") else [])
        windows.append(subprocess.Popen([sys.executable, __file__, "--client", *flags], env=dict(os.environ, GSK_RENDERER="cairo")))
        time.sleep(1)
    # The window is late on a busy computer. It draws without the GPU, so it does not need GPU memory.
    for _ in range(80):
        if shell("global.get_window_actors().length") == str(len(windows)): break
        time.sleep(0.1)
    else: print("no test window", flush=True)
    if more.get("window"):
        shell("global.display.focus_window.move_frame(true, 300, 150)")
        time.sleep(0.3)
        open(os.environ["MOCK_WINDOW"], "w").close()
        while os.path.exists(os.environ["MOCK_WINDOW"]): time.sleep(0.1)
    if name == "menu": windows[0].kill()
    app = subprocess.Popen([home + "/bloodshot-recorder", "pointer", home + "/Videos", *args])
    try:
        # Only where the desktop draws the pointer: a window gets no event when it moves below a pointer that rests.
        if name == "window":
            time.sleep(4.5); shell("global.display.focus_window.move_frame(true, 420, 260)")
        if more.get("end_extension"): time.sleep(5); shell(f"Main.extensionManager.disableExtension('{UUID}')")
        if more.get("kill"):
            time.sleep(4); print("before:", shell(STATUS), flush=True)
            app.kill(); time.sleep(0.5); print("after:", shell(STATUS), flush=True)
            subprocess.run(["pkill", "-INT", "gst-launch"])
            return
        if more.get("menu"): return menu_steps(app)
        print("recorder exit", app.wait(40), flush=True)
        time.sleep(0.2)
        if more.get("extension", True) and not more.get("end_extension"): print("end:", shell(STATUS), flush=True)
    finally:
        for w in windows: w.kill()
        if app.poll() is None: app.kill()


def menu_steps(app):
    menu = f"Main.panel.statusArea['{UUID}'].menu"
    def click(label): shell(f"(() => {{ const all = m => m._getMenuItems().flatMap(i => i.menu ? [i, ...all(i.menu)] : [i]);"
                            f"all({menu}).find(i => i.label?.text === '{label}').activate(null); }})()")
    time.sleep(4)
    shell(f"{menu}.open()"); time.sleep(0.7); picture("menu-recording.png")
    shell(f"{menu}._getMenuItems().find(i => i.label?.text === 'Discard').menu.open()"); time.sleep(0.5); picture("menu-discard.png")
    for label in ("Pause", "Stop and save", "Delete this recording", "Delete this recording and start again"): click(label); time.sleep(0.3)
    shell(f"{menu}.close()")
    app.kill(); time.sleep(0.5)
    print("hidden:", shell(STATUS), flush=True)
    settings = os.path.join(os.environ["HOME"], ".config", "bloodshot", "settings.json")
    open(settings, "w").write('{"top_bar_menu": true}')
    time.sleep(1.5); shell(f"{menu}.open()"); time.sleep(0.7); picture("menu-idle.png")
    print("shown:", shell(STATUS), flush=True)
    for label in ("Capture area", "Capture screen", "Record", "Video editor", "History", "Settings"): click(label); time.sleep(0.3)
    time.sleep(0.5)
    print("commands:", open(os.environ["HOME"] + "/commands").read().split("\n"), flush=True)
    # This program has another name than the recorder.
    got = subprocess.run("busctl --user call dev.klectr.Bloodshot /dev/klectr/Bloodshot dev.klectr.Bloodshot Begin s {}".split(), capture_output=True, text=True)
    print("other program:", got.returncode, got.stderr.strip(), flush=True)


# Outside the sandbox.

SYSTEM_BUS = """<busconfig><type>custom</type><listen>unix:path=/run/dbus/system_bus_socket</listen><auth>EXTERNAL</auth>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>"""


def moves(name):
    """Pointer steps for the full time of the recording. The size of each step is different, so a wrong time gives wrong places."""
    dice = random.Random(name)
    x0, x1, y0, y1 = (240, 860, 120, 460) if "area" in name else (310, 780, 160, 430) if "window" in name else (40, 1230, 40, 670)
    if name == "scale-window": x0, x1, y0, y1 = 410, 960, 220, 530   # In pixels of the monitor.
    if name == "area": x0, y0 = 100, 40   # Also outside the area.
    steps = ["wait 2.5"]
    for n in range(75):
        steps.append(f"{'click' if n % 5 == 4 else 'move'} {dice.randint(x0, x1)} {dice.randint(y0, y1)}")
        if n % 7 == 6: steps.append("wait 0.4")
    return ", ".join(steps)


def prepare(home, more):
    shutil.rmtree(home, ignore_errors=True)
    extensions = os.path.join(home, ".local/share/gnome-shell/extensions")
    for d in (extensions, home + "/.config/glib-2.0/settings", home + "/.local/bin", home + "/Videos", home + "/.config/bloodshot"): os.makedirs(d)
    if more.get("extension", True): shutil.copytree(os.path.join(ROOT, "extension", UUID), os.path.join(extensions, UUID))
    with open(home + "/.config/glib-2.0/settings/keyfile", "w") as f:
        f.write(f"[org/gnome/shell]\nenabled-extensions=['{UUID}']\nwelcome-dialog-last-shown-version='99'\n"
                "[org/gnome/desktop/interface]\nenable-animations=false\nenable-hot-corners=false\n")
    with open(home + "/system-bus.conf", "w") as f: f.write(SYSTEM_BUS)
    with open(home + "/.local/bin/bloodshot", "w") as f: f.write('#!/bin/sh\necho "$@" >> "$HOME/commands"\n')
    os.chmod(home + "/.local/bin/bloodshot", 0o755)
    # The extension answers only a program with this name.
    shutil.copy(os.path.join(ROOT, "build", "reel-probe"), home + "/bloodshot-recorder")


def sandbox(home, name, more):
    user = os.path.expanduser("~")
    env = dict(HOME=home, PATH="/usr/bin:/bin", LANG="C.UTF-8", LD_LIBRARY_PATH=os.path.join(ROOT, "build", "lib"),
               MOCK_COMPOSITOR="gnome-shell --unsafe-mode", MOCK_GSETTINGS="keyfile", MOCK_LOG="1", GST_REGISTRY=REGISTRY)
    if more.get("window"): env.update(MOCK_WINDOW=home + "/choose", MOCK_WINDOW_CURSOR="0" if more.get("square") else "1")
    if more.get("scale"): env["MOCK_LOGICAL"] = more["scale"][1]
    box = ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--dev-bind", "/dev/dri", "/dev/dri", "--proc", "/proc", "--tmpfs", "/run", "--tmpfs", "/tmp",
           "--tmpfs", user, "--ro-bind", ROOT, ROOT, "--bind", home, home, "--unshare-net", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--die-with-parent", "--clearenv"]
    for k, v in env.items(): box += ["--setenv", k, v]
    steps = "wait 14" if more.get("menu") else moves(name)
    start = 'mkdir -p /run/dbus && dbus-daemon --config-file="$HOME/system-bus.conf" --fork && exec "$@"'
    command = [*box, "--chdir", ROOT, "sh", "-c", start, "sh", os.path.join(ROOT, "tools/headless/live.sh"), steps, sys.executable, __file__, "--inner", name]
    limit = ["systemd-run", "--user", "--scope", "-q", "-p", "MemoryMax=1500M", "-p", "MemorySwapMax=0"]
    got = subprocess.run(limit + command, capture_output=True, text=True, timeout=120)
    open(home + "/log", "w").write(got.stdout + got.stderr)
    return got.stdout, got.stderr


def frames(video):
    """For each frame: the time in ms, the box of the bright pixels or None, and if the window is blue."""
    text = subprocess.run(["ffmpeg", "-v", "error", "-i", video, "-an", "-vf", "bbox=min_val=100,signalstats,metadata=print:file=-", "-f", "null", "-"],
                          capture_output=True, text=True, check=True).stdout
    out = []
    for part in text.split("frame:")[1:]:
        at = float(re.search(r"pts_time:(\S+)", part)[1]) * 1000
        box = [int(m[1]) if (m := re.search(rf"bbox\.{k}=(\d+)", part)) else None for k in ("x1", "y1", "x2", "y2")]
        out.append((at, None if box[0] is None else box, float(re.search(r"UAVG=(\S+)", part)[1]) > 134))
    return out


def tip(shape):
    """From the hot spot to the first bright pixels of a pointer picture."""
    w, px = shape["w"], shape["pixels"]
    lit = [(i % w, i // w) for i in range(w * shape["h"]) if (px[i * 4] + px[i * 4 + 1] + px[i * 4 + 2]) / 3 * px[i * 4 + 3] / 255 > 100]
    return min(x for x, _ in lit) - shape["hot_x"], min(y for _, y in lit) - shape["hot_y"]


def place(track, ms):
    """The pointer in the data, at the last sample. A frame of the screen also has the last position."""
    last = None
    for s in track["samples"]:
        if s["at"] > ms: break
        last = s
    return last


def median(v): return sorted(v)[len(v) // 2] if v else float("nan")


def compare(video, track, size, square, scale):
    """Gives the facts and the problems."""
    why, seen = [], frames(video)
    w, h = size
    shapes = {s["id"]: tip(s) for s in track["shapes"]}

    # At a pause, two samples follow each other in one millisecond. After it, the video shows the first frame of the
    # next segment also for the time before that frame came.
    joints = [b["at"] for a, b in zip(track["samples"], track["samples"][1:]) if b["at"] - a["at"] <= 1]
    def near_joint(ms): return any(-40 < ms - j < 150 for j in [0, *joints])

    def errors(shift, keep=lambda s, ms: True):
        out = []
        for ms, box, _ in seen:
            s = place(track, ms + shift)
            # Near the edge, the picture of the pointer is not complete.
            # A message of the shell can also be in the picture.
            if box and box[2] - box[0] > 60: continue
            if near_joint(ms) or not s or not s["visible"] or not box or not 20 < s["x"] < w - 40 or not 20 < s["y"] < h - 40 or not keep(s, ms + shift): continue
            dx, dy = (-8 * scale, -8 * scale) if square else shapes[s["shape"]]
            out.append(max(abs(box[0] - s["x"] - dx), abs(box[1] - s["y"] - dy)))
        return out

    # The delay with the smallest error: the frames against the data.
    total = {d: sum(min(e, 60) for e in errors(-d)) / max(len(errors(-d)), 1) for d in range(-100, 101, 2)}
    best = min(total.values()); good = [d for d, v in total.items() if v <= best + 0.5]; delay = sum(good) / len(good)
    # The places while the pointer rests.
    ats = [s["at"] for s in track["samples"]]
    rest = errors(0, lambda s, ms: ms - s["at"] > 60 and not any(ms - 60 < a <= ms + 40 for a in ats))
    # Each click changes the color in the next frames.
    turns = [b[0] for a, b in zip(seen, seen[1:]) if a[2] != b[2] and not near_joint(b[0])]
    clicks = [c["at"] for c in track["clicks"]]
    # The change of a click just before a pause or the end is not in that segment.
    clicks = [c for c in clicks if not near_joint(c) and not any(c < e <= c + 100 for e in [*joints, seen[-1][0]])]
    waits = [min((t - c for t in turns if t - c > -60), key=abs, default=999) for c in clicks]
    # The sample can come one step after the click, and the window can move in that step.
    exact = [min(max(abs(c["x"] - s["x"]), abs(c["y"] - s["y"])) for ms in (0, 17) if (s := place(track, c["at"] + ms))) for c in track["clicks"] if c["at"] >= ats[0]]
    if len({(s["w"], s["h"], bytes(s["pixels"])) for s in track["shapes"]}) != len(track["shapes"]): why.append("equal shapes are not one shape")
    facts = (f"{len(joints)} pauses, {len(seen)} frames, {len(ats)} samples, delay {delay:.0f} ms, at rest {median(rest):.1f} px (worst {max(rest, default=99):.1f}, {len(rest)} frames), "
             f"{len(clicks)} clicks for {len(turns)} changes, {median(waits):.0f} ms before (from {min(waits, default=0):.0f} to {max(waits, default=0):.0f})")
    if len(rest) < 10 or max(rest) > 3: why.append("wrong places")
    if abs(delay) > 34: why.append("the time error is more than one frame")
    # In an area or a window, a click outside the picture also changes the color.
    alone = [t for t in turns if not any(-34 < t - c["at"] <= 101 for c in track["clicks"])]
    if alone and w == 1280: why.append(f"lost clicks: {alone}")
    if not clicks or max(waits) > 101 or min(waits) < -34: why.append("wrong click times")
    if exact and max(exact) > 1: why.append("the clicks are not at the pointer")
    if len(seen) < ats[-1] * 0.024: why.append("too few frames")
    return facts, why


def outer(name):
    args, size, more = CASES[name]
    home = os.path.join(WORK, name)
    prepare(home, more)
    out, err = sandbox(home, name, more)
    why, facts = ["the test window did not open"] if "no test window" in out else [], ""
    if more.get("kill"):
        if "before: \"recording :" not in out or "after: \"idle null null false" not in out: why.append("the extension did not stop")
        facts = " | ".join(l for l in out.splitlines() if re.match("before|after", l))
    elif more.get("menu"):
        commands = ["record pause", "record stop", "record discard", "record restart", "area", "screen", "record", "video", "history", "settings", ""]
        if f"commands: {commands}" not in out: why.append("wrong commands")
        if 'hidden: "idle null null false"' not in out or 'shown: "idle null null true"' not in out: why.append("wrong visibility")
        if "no access" not in out: why.append("another program has access")
        if why: facts = "\n".join(l for l in out.splitlines() if re.match("hidden|shown|commands|other", l))
        else: facts = f"pictures: {home}/menu-*.png"
    else:
        videos = os.listdir(home + "/Videos")
        data = os.path.join(home, ".local/share/bloodshot/pointer")
        tracks = os.listdir(data) if os.path.isdir(data) else []
        if len(videos) != 1: why.append(f"wrong files: {videos}")
        if "recorder exit 0" not in out or "Saved" not in out: why.append("no recording")
        if more.get("extension", True) and not more.get("end_extension") and 'end: "idle null null false' not in out: why.append("the extension still works")
        if len(tracks) != (1 if more.get("track", True) else 0): why.append(f"wrong data files: {tracks}")
        elif videos and tracks:
            path = os.path.join(data, tracks[0])
            track = json.load(open(path))
            if stat.S_IMODE(os.stat(path).st_mode) != 0o600: why.append("other users can read the data")
            if track["mode"] != ("Editable" if "mode=editable" in args else "Video"): why.append("wrong mode")
            if more.get("end_extension"):
                last = track["samples"][-1]
                facts = f"{len(track['samples'])} samples, the last at {last['at']} ms"
                if "extension stopped" not in out: why.append("no warning")
                if last["visible"] or not 1500 < last["at"] < 4500: why.append("the pointer stays after the data ends")
                print("FAIL" if why else "ok  ", name, facts, "; ".join(why), flush=True)
                return not why
            facts, more_why = compare(os.path.join(home, "Videos", videos[0]), track, size, more.get("square"), more.get("pixels") or more.get("scale", [1])[0])
            why += more_why
        elif videos:
            seen = frames(os.path.join(home, "Videos", videos[0]))
            facts = f"{len(seen)} frames, {sum(b is not None for _, b, _ in seen)} with a pointer"
            if sum(b is not None for _, b, _ in seen) < len(seen) * 0.8: why.append("the pointer is not in the picture")
    # The driver tells this in the log of the shell or of the test window.
    if why and re.search("DRM_IOCTL.*Cannot allocate memory", err):
        print("--  ", name, "not run: no GPU memory", flush=True)
        return None
    if re.search(rf"JS ERROR|{UUID}.*(?:rror|xception)", err): why.append("JavaScript errors")
    print("FAIL" if why else "ok  ", name, facts, "; ".join(why), flush=True)
    if why: print(f"    log: {home}/log")
    return not why


if __name__ == "__main__":
    if sys.argv[1:2] == ["--client"]: client()
    elif sys.argv[1:2] == ["--inner"]: inner(sys.argv[2])
    else: sys.exit(run_cases(sys.argv[1:] or CASES, outer))
