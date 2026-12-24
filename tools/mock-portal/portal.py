#!/usr/bin/env python3
"""A fake desktop portal and notification server for a private test bus. Use run.py to start it."""
import argparse
import os
import struct
import sys
import zlib
from urllib.parse import quote

from gi.repository import Gio, GLib

BASE = "/org/freedesktop/portal/desktop"
XML = """<node>
<interface name="org.freedesktop.portal.Screenshot">
 <method name="Screenshot"><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <property name="version" type="u" access="read"/>
</interface>
<interface name="org.freedesktop.portal.ScreenCast">
 <method name="CreateSession"><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <method name="SelectSources"><arg type="o" direction="in"/><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <method name="Start"><arg type="o" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <property name="version" type="u" access="read"/>
 <property name="AvailableSourceTypes" type="u" access="read"/>
 <property name="AvailableCursorModes" type="u" access="read"/>
</interface>
<interface name="org.freedesktop.portal.FileChooser">
 <method name="OpenFile"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <method name="SaveFile"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/></method>
 <property name="version" type="u" access="read"/>
</interface>
<interface name="org.freedesktop.portal.Request"><method name="Close"/></interface>
<interface name="org.freedesktop.portal.Session"><method name="Close"/></interface>
<interface name="org.freedesktop.Notifications">
 <method name="Notify"><arg type="s" direction="in"/><arg type="u" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="as" direction="in"/><arg type="a{sv}" direction="in"/><arg type="i" direction="in"/><arg type="u" direction="out"/></method>
</interface>
</node>"""
NODE = Gio.DBusNodeInfo.new_for_xml(XML)


def write_png(path, width, height):
    """A color gradient, so that crops and annotations are easy to see."""
    rows = b"".join(
        b"\0" + b"".join(bytes((x * 255 // width, y * 255 // height, 128)) for x in range(width))
        for y in range(height)
    )

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class Mock:
    def __init__(self, bus, mode, out):
        self.bus, self.mode, self.out = bus, mode, out
        self.shots = 0
        self.objects = {}
        # MOCK_WINDOW is a file name. When the file appears, the window with the focus is the one to cast, as after a
        # choice of "Window" in the dialog. The file goes away when the choice is made.
        self.window_file = os.environ.get("MOCK_WINDOW")
        if self.window_file: GLib.timeout_add(100, self.choose_window)

    def log(self, text):
        print(text, file=sys.stderr, flush=True)

    def export(self, path, iface):
        self.objects[path] = self.bus.register_object(
            path, NODE.lookup_interface(iface), self.on_object_call, None, None)

    def drop(self, path):
        key = self.objects.pop(path, None)
        if key is not None:
            self.bus.unregister_object(key)

    def on_object_call(self, bus, sender, path, iface, method, args, call):
        self.log(f"closed {iface.rsplit('.', 1)[1]} {path}")
        self.drop(path)
        call.return_value(None)

    def emit(self, dest, path, iface, member, args):
        self.bus.emit_signal(dest, path, iface, member, args)

    def respond(self, sender, options, call, results):
        """Makes the Request object, then answers the call and sends its Response."""
        name = sender[1:].replace(".", "_")
        path = f"{BASE}/request/{name}/{options.get('handle_token', 'none')}"
        if self.mode == "old-path":
            path = f"{BASE}/request/mock{len(self.objects)}"
        self.export(path, "org.freedesktop.portal.Request")
        code = {"cancel": 1, "deny": 2}.get(self.mode, 0)
        reply = GLib.Variant("(ua{sv})", (code, {} if code else results))
        response = (sender, path, "org.freedesktop.portal.Request", "Response", reply)

        def send():
            self.drop(path)
            self.emit(*response)
            return False

        if self.mode == "early":
            send()
            call.return_value(GLib.Variant("(o)", (path,)))
            return
        call.return_value(GLib.Variant("(o)", (path,)))
        if self.mode != "timeout":
            GLib.timeout_add(30, send)

    def on_call(self, bus, sender, path, iface, method, args, call):
        self.log(f"call {method} {args.unpack()}")
        if method == "Notify":
            call.return_value(GLib.Variant("(u)", (17,)))
            return
        if self.mode == "error":
            call.return_dbus_error("org.freedesktop.portal.Error.NotAllowed", "the mock does not allow this")
            return
        options = args.unpack()[-1]
        if method == "Screenshot":
            self.shots += 1
            interactive = options.get("interactive", False)
            file = os.path.join(self.out, f"Screenshot é {self.shots}.png")
            write_png(file, *((320, 200) if interactive else (1280, 720)))
            self.respond(sender, options, call, {"uri": GLib.Variant("s", "file://" + quote(file))})
        elif method in ("OpenFile", "SaveFile"):
            # MOCK_FILE is the file that the user "chooses".
            file = os.environ.get("MOCK_FILE", "/tmp/none.png")
            self.respond(sender, options, call, {"uris": GLib.Variant("as", ["file://" + quote(file)])})
        elif method == "CreateSession":
            session = f"{BASE}/session/{sender[1:].replace('.', '_')}/{options['session_handle_token']}"
            self.export(session, "org.freedesktop.portal.Session")
            self.respond(sender, options, call, {"session_handle": GLib.Variant("s", session)})
        elif method == "SelectSources":
            self.cursor_mode = options.get("cursor_mode", 1)
            self.respond(sender, options, call, {})
        elif method == "Start" and self.mode == "live":
            self.live_start(sender, options, call)
        elif method == "Start":
            stream = (42, {"size": GLib.Variant("(ii)", (1920, 1080)), "position": GLib.Variant("(ii)", (-1920, 0)),
                           "source_type": GLib.Variant("u", 1)})
            self.respond(sender, options, call, {
                "streams": GLib.Variant("a(ua{sv})", [stream]), "restore_token": GLib.Variant("s", "token-2")})
            if self.mode == "end-cast":
                session = args.unpack()[0]
                GLib.timeout_add(400, lambda: self.emit(
                    sender, session, "org.freedesktop.portal.Session", "Closed", None))

    def choose_window(self):
        if not os.path.exists(self.window_file): return True
        self.live_start(None, None, None)
        os.remove(self.window_file)
        return False

    def live_start(self, sender, options, call):
        """A real screen cast of the headless mutter on this private bus."""
        name, base = "org.gnome.Mutter.ScreenCast", "/org/gnome/Mutter/ScreenCast"

        def ask(path, iface, method, args=None):
            return self.bus.call_sync(name, path, iface, method, args, None, 0, 5000, None).unpack()

        if options is None:  # Only choose the window that has the focus now, for a later cast.
            self.window = ask(base, name, "CreateSession", GLib.Variant("(a{sv})", ({},)))[0]
            self.window = (self.window, ask(self.window, name + ".Session", "RecordWindow",
                                            GLib.Variant("(a{sv})", ({"cursor-mode": GLib.Variant("u", int(os.environ.get("MOCK_WINDOW_CURSOR", "1")))},)))[0])
            return
        chosen = getattr(self, "window", None)
        session = chosen[0] if chosen else ask(base, name, "CreateSession", GLib.Variant("(a{sv})", ({},)))[0]
        monitor = os.environ.get("MOCK_MONITOR", "Meta-0")
        stream = chosen[1] if chosen else ask(session, name + ".Session", "RecordMonitor",
                     GLib.Variant("(sa{sv})", (monitor, {"cursor-mode": GLib.Variant("u", self.cursor_mode >> 1)})))[0]

        def added(bus, dest, path, iface, member, args):
            node = args.unpack()[0]
            self.log(f"live node {node}")
            # MOCK_LOGICAL is the size in the units of the compositor, for a screen with a scale.
            size = tuple(int(n) for n in os.environ.get("MOCK_LOGICAL", os.environ["MOCK_SIZE"]).split("x"))
            self.respond(sender, options, call, {
                "streams": GLib.Variant("a(ua{sv})", [(node, {"size": GLib.Variant("(ii)", size), "position": GLib.Variant("(ii)", (0, 0))})]),
                "restore_token": GLib.Variant("s", "token-live")})
            if os.environ.get("MOCK_END_MS"):
                GLib.timeout_add(int(os.environ["MOCK_END_MS"]), end)

        def end():
            """The user stops the cast in the top bar: the stream ends, and the portal closes the session."""
            self.log("the desktop ends the cast")
            ask(session, name + ".Session", "Stop")
            self.emit(sender, call.get_parameters().unpack()[0], "org.freedesktop.portal.Session", "Closed", None)
            return False

        self.bus.signal_subscribe(name, name + ".Stream", "PipeWireStreamAdded", stream, None, 0, added)
        ask(session, name + ".Session", "Start")

    def on_get(self, bus, sender, path, iface, name):
        value = {"version": 5, "AvailableSourceTypes": 3, "AvailableCursorModes": 7}[name]
        return GLib.Variant("u", value)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", default="ok")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    if "BLOODSHOT_MOCK" not in os.environ:
        sys.exit("Start this program through run.py. It must not run on the real session bus.")
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    mock = Mock(bus, a.mode, a.out)
    for iface in ("Screenshot", "ScreenCast", "FileChooser"):
        bus.register_object(BASE, NODE.lookup_interface("org.freedesktop.portal." + iface), mock.on_call, mock.on_get, None)
    bus.register_object("/org/freedesktop/Notifications", NODE.lookup_interface("org.freedesktop.Notifications"), mock.on_call, None, None)
    loop = GLib.MainLoop()
    names = ["org.freedesktop.portal.Desktop", "org.freedesktop.Notifications"]
    owned = []

    def acquired(_bus, name):
        owned.append(name)
        if len(owned) == len(names):
            print("ready", flush=True)

    for name in names:
        Gio.bus_own_name_on_connection(bus, name, Gio.BusNameOwnerFlags.NONE, acquired, lambda *_: loop.quit())
    loop.run()


if __name__ == "__main__":
    main()
