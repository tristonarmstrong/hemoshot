#!/usr/bin/env python3
"""Checks that a problem never loses a picture or a recording: tools/headless/loss_check.py [NAME...]

It runs `build/bloodshot` in the private headless desktop with the mock portal.
"""
import json, os, shutil, stat, subprocess, sys, time
from suite import no_gpu_memory

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP, WORK = os.path.join(ROOT, "build", "bloodshot"), os.path.join(ROOT, "build", "loss-check")
CHECKS = []


def check(f): CHECKS.append(f); return f


# Runs the app and waits for it. drive.py closes the desktop, with all temporary files, only after this program ends.
# So the list has the files that are there when the app exits.
WAIT = r'''"$@" & app=$!
trap 'kill $app' TERM
wait $app; status=$?
wait $app 2>/dev/null
ls "$XDG_RUNTIME_DIR" | grep bloodshot-upload > "$HOME/left"
exit $status
'''


class NoGpuMemory(Exception): pass


class Home:
    def __init__(self, name, clip=True, **settings):
        self.dir = os.path.join(WORK, name)
        subprocess.run(["chmod", "-R", "u+w", self.dir], stderr=subprocess.DEVNULL)
        shutil.rmtree(self.dir, ignore_errors=True)
        self.pictures = os.path.join(self.dir, "Pictures", "bloodshot")
        self.bin = os.path.join(self.dir, "bin")
        for d in (self.pictures, self.bin, os.path.join(self.dir, ".config", "bloodshot")): os.makedirs(d)
        json.dump(settings, open(os.path.join(self.dir, ".config", "bloodshot", "settings.json"), "w"))
        tool = os.path.join(self.bin, "wl-copy")
        with open(tool, "w") as f: f.write('#!/bin/sh\ncat > "$HOME/clip.bin"\n' if clip else "#!/bin/sh\nexit 1\n")
        os.chmod(tool, 0o755)
        self.tool("wait-for-app", WAIT)
        self.env = dict(os.environ, HOME=self.dir, XDG_CONFIG_HOME=self.dir + "/.config", XDG_STATE_HOME=self.dir + "/.local/state",
                        PATH=self.bin + ":" + os.environ["PATH"], LD_LIBRARY_PATH=os.path.join(ROOT, "build", "lib"))

    def tool(self, name, script):
        path = os.path.join(self.bin, name)
        with open(path, "w") as f: f.write("#!/bin/sh\n" + script)
        os.chmod(path, 0o755)

    def read(self, name):
        p = os.path.join(self.dir, name)
        return open(p).read().strip() if os.path.exists(p) else None

    def run(self, steps, *args, mode="ok", size="1200x800"):
        got = subprocess.run([sys.executable, os.path.join(ROOT, "tools/mock-portal/run.py"), mode, sys.executable,
                              os.path.join(ROOT, "tools/headless/drive.py"), "--size", size, steps, "--", os.path.join(self.bin, "wait-for-app"), APP, *args],
                             env=self.env, capture_output=True, text=True, timeout=60)
        self.open = "still open" in got.stdout
        self.text = got.stdout + got.stderr
        if no_gpu_memory(self.text): raise NoGpuMemory
        return got.returncode

    def files(self): return sorted(os.listdir(self.pictures))
    def clip(self):
        p = os.path.join(self.dir, "clip.bin")
        return open(p, "rb").read() if os.path.exists(p) else None


@check
def no_folder_permission():
    h = Home("permission", after_edit=False, after_copy=False)
    os.chmod(h.pictures, 0o555)
    h.run("wait 3, combo Control_L+c, wait 2", "screen")
    assert h.open, "the editor did not open"
    assert h.clip()[:4] == b"\x89PNG", "the picture cannot be copied from the editor"


@check
def broken_clipboard():
    h = Home("clipboard", clip=False)
    h.run("wait 3", "screen")
    assert h.open and len(h.files()) == 1, "no editor or no file"


@check
def area_save_fails():
    h = Home("area-save")
    os.chmod(h.pictures, 0o555)
    h.run("wait 2, move 200 100, down, move 600 400, up, wait 0.3, key s, wait 2.5, combo Control_L+c, wait 2", "area")
    assert h.open and h.clip()[:4] == b"\x89PNG", "the picture is lost"


@check
def area_text_without_text():
    h = Home("no-text")
    h.run("wait 2, move 200 100, down, move 600 400, up, wait 0.3, key t, wait 4", "area")
    assert h.clip() is None, "the clipboard was cleared"
    assert h.open, "the editor did not open"


@check
def new_capture_asks():
    h = Home("asks")
    h.run("wait 2, move 200 100, down, move 600 400, up, wait 0.3, key e, wait 2, combo Control_L+w, wait 1", "area")
    assert h.open, "the editor closed without a question"
    h.run("wait 2, move 200 100, down, move 600 400, up, wait 0.3, key e, wait 2, combo Control_L+c, wait 1.5, combo Control_L+w, wait 1", "area")
    assert not h.open, "it asks after a copy too"


@check
def project_stays():
    h = Home("project")
    picture = os.path.join(h.pictures, "a.png")
    shutil.copy(os.path.join(ROOT, "pkg/desk/fixtures/ocr.png"), picture)
    save = "wait 0.5, click 978 63, wait 0.5, click 960 212, wait 2"
    for key in "ro": h.run(f"wait 2.5, key {key}, move 500 380, down, move 700 420, up, {save}", "edit", picture)
    names = [f for f in h.files() if f.endswith(".json")]
    assert len(names) == 2, f"projects: {names}"
    before = open(os.path.join(h.pictures, "a.bloodshot.json")).read()
    # The same window replaces its own project.
    h.run(f"wait 2.5, key r, move 400 380, down, move 450 400, up, {save}", "edit", os.path.join(h.pictures, "a.bloodshot.json"))
    assert len(h.files()) == 3 and open(os.path.join(h.pictures, "a.bloodshot.json")).read() != before, "the opened project was not saved"


@check
def save_as_over_the_original():
    h = Home("save-as")
    picture = os.path.join(h.pictures, "a.png")
    shutil.copy(os.path.join(ROOT, "pkg/desk/fixtures/ocr.png"), picture)
    before = open(picture, "rb").read()
    h.env["MOCK_FILE"] = picture
    h.run("wait 2.5, key r, move 500 380, down, move 700 420, up, wait 0.3, combo Control_L+Shift_L+s, wait 2", "edit", picture)
    assert open(picture, "rb").read() == before, "the original changed"


# A program that does not end in time. A watcher outside its process tree notes when it dies.
STUCK = r'''echo $$ > "$HOME/pid"
if [ "${0##*/}" = curl ]; then sed -n 's/^form = "upload=@\\"\(.*\)\\""$/\1/p' > "$HOME/sent"; fi
setsid -f sh -c 'start=$(date +%s.%N)
    while kill -0 "$1" 2>/dev/null; do sleep 0.05; done
    echo "$start $(date +%s.%N)" > "$HOME/died"' watch $$ </dev/null >/dev/null 2>&1
exec sleep 30
'''
REPLY = r'''cat > /dev/null
sleep 1
printf '{"url":"https://x.example/a.png"}\n200'
'''
WORDS = "cat > /dev/null\nsleep 1\necho some words\n"
UPLOAD = dict(upload_url="http://127.0.0.1:9/", upload_token="t")
MENU_UPLOAD = "wait 2.5, click 978 63, wait 0.5, click 960 317"
MENU_TEXT = "wait 2.5, click 978 63, wait 0.5, click 960 253"
# The history window fills a screen of its own size.
HISTORY = "1040x700"
BUTTON_UPLOAD, BUTTON_TEXT = "wait 3, click 908 670", "wait 3, click 814 670"


def jobs(name, program, script):
    h = Home(name, **UPLOAD)
    h.tool(program, script)
    picture = os.path.join(h.pictures, "a.png")
    shutil.copy(os.path.join(ROOT, "pkg/desk/fixtures/ocr.png"), picture)
    return h, picture


def stopped(h, within):
    assert h.read("pid"), "the program did not start"
    limit = time.monotonic() + 5
    while not h.read("died") and time.monotonic() < limit: time.sleep(0.05)
    assert not os.path.exists("/proc/" + h.read("pid")), "the program still runs"
    start, end = map(float, h.read("died").split())
    assert end - start < within, f"it ran for {end - start:.1f} s"
    if "bloodshot-upload" in (h.read("sent") or ""): assert h.read("left") == "", f"the temporary upload file stayed: {h.read('left')}"
    assert h.clip() is None, "something was copied"


@check
def editor_stops_a_job_with_escape():
    for program, menu in (("curl", MENU_UPLOAD), ("tesseract", MENU_TEXT)):
        h, picture = jobs("escape-" + program, program, STUCK)
        # Draw a box while the program runs, stop it, then save.
        h.run(f"{menu}, wait 1, key r, move 500 380, down, move 700 420, up, wait 0.5, key Escape, wait 1.5, "
              "combo Control_L+s, wait 2", "edit", picture)
        assert h.open, "Escape closed the editor"
        stopped(h, 4)
        assert "a-edited.png" in h.files(), f"no saved mark: {h.files()}"


@check
def editor_close_stops_a_job():
    for program, menu in (("curl", MENU_UPLOAD), ("tesseract", MENU_TEXT)):
        for i, close in enumerate(("combo Control_L+w", "combo Alt_L+F4")):
            h, picture = jobs(f"close-{i}-{program}", program, STUCK)
            h.run(f"{menu}, wait 1.5, {close}, wait 2", "edit", picture)
            assert not h.open, f"{close} did not close the editor"
            stopped(h, 3.5)


@check
def editor_job_copies_its_result():
    for program, script, menu, want in (("curl", REPLY, MENU_UPLOAD, b"https://x.example/a.png"),
                                        ("tesseract", WORDS, MENU_TEXT, b"some words")):
        h, picture = jobs("result-" + program, program, script)
        h.run(f"{menu}, wait 3", "edit", picture)
        assert h.open and h.clip() == want, f"clipboard: {h.clip()}"


@check
def history_stops_a_job():
    for program, button in (("curl", BUTTON_UPLOAD), ("tesseract", BUTTON_TEXT)):
        h, _ = jobs("history-escape-" + program, program, STUCK)
        # The first Escape stops the job. The second one closes the window.
        h.run(f"{button}, wait 1.5, key Escape, wait 1.5, key Escape, wait 1", "history", size=HISTORY)
        assert not h.open, "the window does not react after Escape"
        stopped(h, 3.5)
        h, _ = jobs("history-stays-" + program, program, STUCK)
        h.run(f"{button}, wait 1.5, key Escape, wait 1.5", "history", size=HISTORY)
        assert h.open, "Escape closed the window"
        h, _ = jobs("history-close-" + program, program, STUCK)
        h.run(f"{button}, wait 1.5, combo Alt_L+F4, wait 2", "history", size=HISTORY)
        assert not h.open, "Alt+F4 did not close the window"
        stopped(h, 3.5)


@check
def history_job_copies_its_result():
    for program, script, button, want in (("curl", REPLY, BUTTON_UPLOAD, b"https://x.example/a.png"),
                                          ("tesseract", WORDS, BUTTON_TEXT, b"some words")):
        h, _ = jobs("history-result-" + program, program, script)
        h.run(f"{button}, wait 3", "history", size=HISTORY)
        assert h.open and h.clip() == want, f"clipboard: {h.clip()}"


if __name__ == "__main__":
    bad = 0
    for f in CHECKS:
        if sys.argv[1:] and f.__name__ not in sys.argv[1:]: continue
        try: f(); print("ok  ", f.__name__, flush=True)
        except NoGpuMemory: bad += 1; print("--  ", f.__name__, "not run: no GPU memory", flush=True)
        except Exception as e: bad += 1; print("FAIL", f.__name__, repr(e), flush=True)
    sys.exit(1 if bad else 0)
