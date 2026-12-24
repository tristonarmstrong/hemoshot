#!/usr/bin/env python3
"""Checks the pointer shape on Wayland: tools/headless/cursor_check.py

It runs the editor in the private headless desktop, and reads the protocol messages of the app (WAYLAND_DEBUG).
"""
import os, re, shutil, sys
from loss_check import ROOT, Home, NoGpuMemory

DEFAULT, TEXT = 1, 9


def main():
    h = Home("cursor", after_edit=False, after_copy=False)
    picture = os.path.join(h.pictures, "a.png")
    shutil.copy(os.path.join(ROOT, "pkg/desk/fixtures/ocr.png"), picture)
    h.env["WAYLAND_DEBUG"] = "client"
    # Enter, ask for the text shape (tool Text over the picture), leave the window, and enter again.
    h.run("wait 3, move 960 540, wait 0.5, key t, move 970 545, wait 0.5, move 5 5, wait 0.5, move 960 540, wait 0.5",
          "edit", picture, size="1920x1080")
    seen = []  # ("enter", serial), ("leave", serial) and ("shape", serial, shape), in order
    for line in h.text.splitlines():
        if m := re.search(r"wl_pointer[#@]\d+\.(enter|leave)\((\d+),", line): seen.append((m[1], int(m[2])))
        elif m := re.search(r"wp_cursor_shape_device_v1[#@]\d+\.set_shape\((\d+), (\d+)\)", line): seen.append(("shape", int(m[1]), int(m[2])))
    for s in seen: print(*s)
    assert "protocol error" not in h.text.lower(), "a protocol error"
    enters = [i for i, s in enumerate(seen) if s[0] == "enter"]
    assert len(enters) >= 2, "the pointer did not enter two times; check the window place"
    for i in enters:
        assert i + 1 < len(seen) and seen[i + 1][:2] == ("shape", seen[i][1]), "no set_shape with the serial of the enter"
    assert seen[enters[0] + 1][2] == DEFAULT, "the first shape is not the arrow"
    assert any(s[0] == "shape" and s[2] == TEXT for s in seen), "the editor did not get the text shape"
    before = [s[2] for s in seen[:enters[-1]] if s[0] == "shape"]
    assert seen[enters[-1] + 1][2] == before[-1], "the shape of the window was not kept"
    print("ok   pointer shape")


if __name__ == "__main__":
    try: main()
    except NoGpuMemory: sys.exit("not run: no GPU memory")
