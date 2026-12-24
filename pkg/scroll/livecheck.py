#!/usr/bin/env python3
"""The full scroll capture on a real screen cast: python3 pkg/scroll/livecheck.py

First: tools/probe scroll.probe.main build/scroll-probe
It shows a page in the private headless desktop of tools/headless/live.sh, scrolls it by a known
amount, ends the capture with Enter, and compares the picture with the expected one.
"""
import os, shutil, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PROBE = os.path.join(ROOT, "build", "scroll-probe")
WORK = os.path.join(ROOT, "build", "scroll", "live")
W, H, HEAD, FOOT, TRAVEL = 1280, 720, 60, 40, 900
#        the area, and the steps of the test input
CASES = {
    # The bar opens left of the area.
    "clear": ((850, 0, 430, 720), "wait 17, key Return, wait 3"),
    # The bar opens in the area. The user moves it away before the page moves.
    "move-bar": ((640, 0, 600, 720), "wait 4, move 560 315, down, move 200 560, up, wait 13, key Return, wait 3"),
    "cancel": ((850, 0, 430, 720), "wait 6, key Escape, wait 3"),
    # A file ends the capture through `stop`, without a key. The page does not move yet.
    "stop": ((850, 0, 430, 720), "wait 10"),
}


def surfaces():
    """The header, the page and the footer as pictures, so that the screen shows exact pixels."""
    import cairo, random
    dice = random.Random(7)

    def sheet(height, color):
        s = cairo.ImageSurface(cairo.FORMAT_RGB24, W, height)
        c = cairo.Context(s)
        c.set_source_rgb(*color); c.paint()
        c.select_font_face("monospace"); c.set_font_size(15)
        c.set_source_rgb(0.05, 0.05, 0.05)
        return s, c

    page, c = sheet(H - HEAD - FOOT + TRAVEL, (1, 1, 1))
    y, n = 18, 0
    while y < page.get_height():
        n += 1
        if n % 9 != 0:
            words = " ".join("".join(dice.choice("abcdefghijklmnop") for _ in range(dice.randint(2, 8))) for _ in range(6))
            for x in (20, 660):
                c.move_to(x, y); c.show_text(f"{n:3} {words}")
        y += 22
    head, c = sheet(HEAD, (0.82, 0.86, 0.95))
    c.move_to(660, 36); c.show_text("A fixed header of the page")
    foot, c = sheet(FOOT, (0.9, 0.9, 0.82))
    c.move_to(660, 25); c.show_text("A fixed footer of the page")
    return head, page, foot


def paint(c, head, page, foot, offset):
    c.save(); c.rectangle(0, HEAD, W, H - HEAD - FOOT); c.clip()
    c.set_source_surface(page, 0, HEAD - offset); c.paint(); c.restore()
    c.set_source_surface(head, 0, 0); c.rectangle(0, 0, W, HEAD); c.fill()
    c.set_source_surface(foot, 0, H - FOOT); c.rectangle(0, H - FOOT, W, FOOT); c.fill()


def page_window():
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import GLib, Gtk
    head, page, foot = surfaces()
    state = {"offset": 0}
    app = Gtk.Application(application_id="test.bloodshot.Page")

    def activate(app):
        win = Gtk.ApplicationWindow(application=app, title="Page")
        area = Gtk.DrawingArea()
        area.set_draw_func(lambda _a, c, _w, _h: paint(c, head, page, foot, state["offset"]))
        win.set_child(area); win.fullscreen(); win.present()

        def step():
            state["offset"] = min(state["offset"] + 37, TRAVEL); area.queue_draw()
            return state["offset"] < TRAVEL

        GLib.timeout_add(7000, lambda: (GLib.timeout_add(150, step), False)[1])

    app.connect("activate", activate)
    app.run([])


def inner(out, area, stop):
    """Runs inside the headless desktop."""
    page = subprocess.Popen([sys.executable, "-B", __file__, "--page"])
    time.sleep(1.5)
    probe = subprocess.Popen([PROBE, "capture", out, *area, str(W), str(H)])
    try:
        if stop:
            time.sleep(4)
            open(out + ".stop", "w").close()
        print("probe exit", probe.wait(30), flush=True)
        folder = os.path.join(os.environ["XDG_RUNTIME_DIR"], "bloodshot")
        print("files left", sorted(os.listdir(folder)), flush=True)
        print("writers left", sum(1 for _ in subprocess.run(["pgrep", "-f", "multifilesink location=" + folder],
              capture_output=True, text=True).stdout.split()), flush=True)
    finally:
        page.kill()
        if probe.poll() is None: probe.kill()


def compare(out, area):
    import cairo
    head, page, foot = surfaces()
    x, _, w, _ = area
    want = cairo.ImageSurface(cairo.FORMAT_RGB24, w, H + TRAVEL)
    c = cairo.Context(want)
    c.translate(-x, 0)
    c.set_source_surface(head, 0, 0); c.rectangle(0, 0, W, HEAD); c.fill()
    c.set_source_surface(page, 0, HEAD); c.rectangle(0, HEAD, W, page.get_height()); c.fill()
    c.set_source_surface(foot, 0, HEAD + page.get_height()); c.rectangle(0, HEAD + page.get_height(), W, FOOT); c.fill()
    got = cairo.ImageSurface.create_from_png(out)
    size = (got.get_width(), got.get_height())
    print(f"size: expected {w}x{H + TRAVEL}, got {size[0]}x{size[1]}")
    if size != (w, H + TRAVEL): return False
    a, b = bytes(want.get_data()), bytes(got.get_data())
    sa, sb = want.get_stride(), got.get_stride()
    bad, rows = 0, set()
    for y in range(size[1]):
        p, q = a[y * sa:y * sa + w * 4], b[y * sb:y * sb + w * 4]
        for i in range(0, w * 4, 4):
            if abs(p[i + 1] - q[i + 1]) > 24: bad += 1; rows.add(y)
    print(f"pixels that differ: {bad}" + (f" in rows {min(rows)} to {max(rows)}" if rows else ""))
    return bad == 0


def outer(name):
    area, steps = CASES[name]
    work = os.path.join(WORK, name)
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work)
    out = os.path.join(work, "shot.png")
    env = dict(os.environ, HOME=work, XDG_CONFIG_HOME=work + "/config", XDG_STATE_HOME=work + "/state", PYTHONDONTWRITEBYTECODE="1")
    got = subprocess.run([os.path.join(ROOT, "tools", "headless", "live.sh"), steps, sys.executable, "-B", __file__, "--inner", out,
                          str(int(name == "stop")), *map(str, area)], env=env, capture_output=True, text=True, timeout=90)
    print(got.stdout)
    text = got.stdout
    clean = "files left []" in text and "writers left 0" in text
    if name == "cancel":
        ok = clean and "no picture" in text and "problem ''" in text and not os.path.exists(out)
    elif name == "stop":
        ok = clean and f"picture {area[2]}x{area[3]}\n" in text
    else:
        ok = clean and os.path.exists(out) and compare(out, area)
    if not ok: print("\n".join(got.stderr.splitlines()[-30:]))
    print("ok  " if ok else "FAIL", name, flush=True)
    return ok


if sys.argv[1:2] == ["--page"]: page_window()
elif sys.argv[1:2] == ["--inner"]: inner(sys.argv[2], sys.argv[4:], sys.argv[3] == "1")
else: sys.exit(0 if all([outer(n) for n in (sys.argv[1:] or CASES)]) else 1)
