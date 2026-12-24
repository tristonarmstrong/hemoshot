#!/usr/bin/env python3
"""Run a program in a private headless mutter, and send it mouse and key events.

usage: run.py MODE tools/headless/drive.py [--size WxH] SCRIPT -- PROGRAM ARGS...
SCRIPT is steps with commas: "wait 1, move 100 100, down, move 500 400, up, key Return, click 20 20, rclick, type abc, combo Control_L+s"
"until Return bloodshot/record.lock" presses the key each second until the file is in XDG_RUNTIME_DIR.
It must run inside tools/mock-portal/run.py, which gives a private session bus.
MOCK_COMPOSITOR="gnome-shell --unsafe-mode" takes the place of `mutter`. MOCK_GSETTINGS=keyfile gives it settings from XDG_CONFIG_HOME.
"""
import os, shlex, subprocess, sys, tempfile, time
from gi.repository import Gio, GLib

if not os.environ.get("BLOODSHOT_MOCK"):
    sys.exit("run this through tools/mock-portal/run.py")
args = sys.argv[1:]
size = "1920x1080"
if args[0] == "--size":
    size, args = args[1], args[2:]
script, command = args[0], args[args.index("--") + 1:]
KEYS = {"Return": 0xFF0D, "Escape": 0xFF1B, "Tab": 0xFF09, "BackSpace": 0xFF08, "Delete": 0xFFFF, "Left": 0xFF51,
        "Up": 0xFF52, "Right": 0xFF53, "Down": 0xFF54, "Shift_L": 0xFFE1, "Control_L": 0xFFE3, "space": 0x20, "Home": 0xFF50, "End": 0xFF57, "Alt_L": 0xFFE9, "F4": 0xFFC1}
status = 1
with tempfile.TemporaryDirectory(prefix="bloodshot-") as run:
    os.chmod(run, 0o700)
    env = dict(os.environ, XDG_RUNTIME_DIR=run, GSETTINGS_BACKEND=os.environ.get("MOCK_GSETTINGS", "memory"), NO_AT_BRIDGE="1")
    env.pop("WAYLAND_DISPLAY", None); env.pop("DISPLAY", None)
    log = open(os.path.join(run, "mutter.log"), "w")
    helpers = []
    if os.environ.get("MOCK_LIVE"):
        if not os.environ.get("MOCK_SANDBOX") or (os.path.isdir("/dev/snd") and os.listdir("/dev/snd")):
            sys.exit("use tools/headless/live.sh: this program must not see the real sound devices")
        # A private sound and video server. It has no device monitors, so it never opens real hardware.
        conf = os.path.join(run, "config", "wireplumber", "wireplumber.conf.d")
        os.makedirs(conf)
        off = ["monitor.alsa", "monitor.alsa-midi", "monitor.bluez", "monitor.bluez-midi", "monitor.v4l2", "monitor.libcamera"]
        with open(os.path.join(conf, "no-devices.conf"), "w") as f:
            f.write("wireplumber.profiles = { main = { " + " ".join(f"{n} = disabled" for n in off) + " } }\n")
        pw_env = dict(env, XDG_CONFIG_HOME=os.path.join(run, "config"), XDG_STATE_HOME=os.path.join(run, "state"))
        for tool in ("pipewire", "wireplumber", "pipewire-pulse"):
            helpers.append(subprocess.Popen([tool], env=pw_env, stdout=log, stderr=log))
            time.sleep(0.5)
        # Something to hear: a silent speaker, and a tone that plays on it.
        subprocess.run(["pw-cli", "create-node", "adapter", "{ factory.name=support.null-audio-sink node.name=speaker media.class=Audio/Sink object.linger=true audio.position=[FL FR] }"], env=env, stdout=log, stderr=log)
        if not os.environ.get("MOCK_NO_MIC"):
            subprocess.run(["pw-cli", "create-node", "adapter", "{ factory.name=support.null-audio-sink node.name=microphone media.class=Audio/Source/Virtual object.linger=true audio.position=[MONO] }"], env=env, stdout=log, stderr=log)
        nodes = subprocess.run(["pw-dump"], env=env, capture_output=True, text=True).stdout
        if "api.alsa" in nodes or "RawSpeakers" in nodes: sys.exit("the private sound server has a real device; stopping")
        if not os.environ.get("MOCK_SILENT"): helpers.append(subprocess.Popen(["gst-launch-1.0", "-q", "audiotestsrc", "is-live=true", "freq=440", "!", "pulsesink"], env=env, stdout=log, stderr=log))
    mutter = subprocess.Popen([*shlex.split(os.environ.get("MOCK_COMPOSITOR", "mutter")), "--headless", "--wayland", "--no-x11", "--wayland-display", "shot-0", "--virtual-monitor", size],
                              env=env, stdout=log, stderr=log)
    app = None
    try:
        for _ in range(100):
            if os.path.exists(os.path.join(run, "shot-0")): break
            time.sleep(0.1)
        else:
            sys.exit("mutter did not start:\n" + open(log.name).read())
        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        def call(path, iface, name, sig=None, *a):
            v = GLib.Variant(sig, a) if sig else None
            return bus.call_sync("org.gnome.Mutter.RemoteDesktop", path, iface, name, v, None, 0, 5000, None).unpack()
        base = "org.gnome.Mutter.RemoteDesktop"
        for _ in range(100):
            if bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                             GLib.Variant("(s)", (base,)), None, 0, 5000, None).unpack()[0]: break
            time.sleep(0.1)
        session = call("/org/gnome/Mutter/RemoteDesktop", base, "CreateSession")[0]
        def send(name, sig=None, *a): call(session, base + ".Session", name, sig, *a)
        send("Start")
        # The compositor adds a keyboard at the first key event, so send one now.
        send("NotifyKeyboardKeysym", "(ub)", 0xFFE1, True); send("NotifyKeyboardKeysym", "(ub)", 0xFFE1, False)
        app = subprocess.Popen(command, env=dict(env, WAYLAND_DISPLAY="shot-0"))
        pos = [0, 0]
        def move(x, y):
            for i in range(1, 9):
                nx, ny = round(pos[0] + (x - pos[0]) * i / 8), round(pos[1] + (y - pos[1]) * i / 8)
                send("NotifyPointerMotionRelative", "(dd)", nx - move.at[0], ny - move.at[1])
                move.at = [nx, ny]; time.sleep(0.01)
            pos[:] = [x, y]
        move.at = [0, 0]
        def home():
            send("NotifyPointerMotionRelative", "(dd)", -9000.0, -9000.0); move.at = [0, 0]; pos[:] = [0, 0]
        def button(code, down): send("NotifyPointerButton", "(ib)", code, down)
        def key(name, down): send("NotifyKeyboardKeysym", "(ub)", KEYS.get(name, ord(name[0])), down)
        def press(name): key(name, True); time.sleep(0.02); key(name, False); time.sleep(0.02)
        home()
        for step in filter(None, (s.strip() for s in script.split(","))):
            if app.poll() is not None: break
            op, *rest = step.split(" ")
            if op == "wait": time.sleep(float(rest[0]))
            elif op == "move": move(int(rest[0]), int(rest[1]))
            elif op in ("down", "up"): button(0x110, op == "down")
            elif op in ("click", "rclick", "dclick"):
                if rest: move(int(rest[0]), int(rest[1]))
                for _ in range(2 if op == "dclick" else 1):
                    b = 0x111 if op == "rclick" else 0x110
                    button(b, True); time.sleep(0.03); button(b, False); time.sleep(0.03)
            elif op == "key":
                if rest[0] not in KEYS and len(rest[0]) != 1: sys.exit("unknown key: " + rest[0])
                press(rest[0])
            elif op == "until":
                end = time.monotonic() + 30
                while not os.path.exists(os.path.join(run, rest[1])) and app.poll() is None and time.monotonic() < end:
                    press(rest[0]); time.sleep(1)
            elif op == "type":
                for c in " ".join(rest): press(c if c != " " else "space")
            elif op == "combo":
                names = rest[0].split("+")
                for n in names: key(n, True)
                for n in reversed(names): key(n, False)
            else: sys.exit("unknown step: " + step)
            time.sleep(0.05)
        try: status = app.wait(10)
        except subprocess.TimeoutExpired: print("drive: the program is still open; stopping it"); status = 124
    finally:
        if app and app.poll() is None:
            app.terminate()
            try: app.wait(3)
            except subprocess.TimeoutExpired: app.kill()
        mutter.terminate()
        try: mutter.wait(5)
        except subprocess.TimeoutExpired: mutter.kill()
        for h in reversed(helpers):
            h.terminate()
            try: h.wait(3)
            except subprocess.TimeoutExpired: h.kill()
        if os.environ.get("MOCK_LOG"): sys.stderr.write(open(log.name).read())
sys.exit(status)
