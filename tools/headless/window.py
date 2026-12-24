"""A green window of 500x300 with a white bar that moves, for the window case of record_check.py."""
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gtk

at = [0]


def draw(area, cr, w, h):
    cr.set_source_rgb(0.12, 0.63, 0.25); cr.paint()
    cr.set_source_rgb(1, 1, 1); cr.rectangle(at[0] % w, 0, 20, h); cr.fill()


def start(app):
    window = Gtk.ApplicationWindow(application=app, title="target", default_width=500, default_height=300)
    area = Gtk.DrawingArea(); area.set_draw_func(draw); window.set_child(area)
    window.set_titlebar(Gtk.Box(visible=False))
    window.present()
    GLib.timeout_add(33, lambda: (at.__setitem__(0, at[0] + 5), area.queue_draw(), True)[2])


app = Gtk.Application(); app.connect("activate", start); app.run()
