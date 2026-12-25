# Architecture

One app with two parts. Small packages with one owner each. Read `docs/spec.md` first.

## The two parts

| Part | Program | Own packages |
|---|---|---|
| core | `hemoshot` | `app`, `mark`, `paint`, `pick`, `editor`, `scroll`, `shelf` |
| recorder | `hemoshot-recorder` | `recorder`, `reel` |

Both use `ui`, `image`, `desk`, `bus`, `base` and `part`.

- The user knows only `hemoshot`. It starts `hemoshot-recorder` from its own folder, and waits for it.
- `pkg/part` is the adapter. `part.Request` is the contract: record, control, or open a video. `part.Recorder` is the
  service that the core calls. `part.Program` is the layer behind it, which runs the program. Another recorder needs only
  another layer, or another program that reads the same request.
- The core must not depend on `reel` or `recorder`. The recorder must not depend on the packages of the core.
- If you change `part.Request` or its words, change `part.CONTRACT`. Then an old part gives a clear message.
- If the recorder is missing, the core hides the Record button, the Recording settings and the record shortcut.
- The recorder tells its own errors to the user, so the core does not repeat them (`base.Stop.Told`).

`tools/stage PART` copies the sources of one part to `build/PART`, and `build.sh` builds there. This is necessary: Blood reads
the full workspace, so one workspace for both parts lets an error in one part stop the other. A new package needs an entry
in `tools/stage` and in `workspace.blood`. The workspace at the root has all packages. Use it for checks and tests.

`python3 tools/headless/part_check.py` tests the core with no recorder, and with a fake one.

## Packages

| Package | Content | Depends on |
|---|---|---|
| `pkg/mark` | Annotation model, undo and redo, hit tests, JSON | none |
| `pkg/paint` | CPU renderer: scene + image -> image. FreeType text through a small C file | `mark`, `image` |
| `pkg/pick` | Area selection window: `pick.area(image, options)` | `mark`, `image`, `ui`, `ui.app` |
| `pkg/bus` | D-Bus client, portal Screenshot and ScreenCast, and the calls to our GNOME extension | std |
| `pkg/desk` | Settings, file names, history, clipboard, OCR, QR, hotkeys, upload, ffmpeg and GStreamer commands | std, `image` |
| `pkg/base` | Messages, settings, exit status and state files for both programs | `bus`, `desk` |
| `pkg/part` | The contract and the adapter between the parts | std |
| `pkg/scroll` | Scroll capture | `bus`, `desk`, `image`, `ui` |
| `pkg/shelf` | History and settings windows | `desk`, `image`, `ui` |
| `pkg/film` | Video project (pieces, zooms, frame, sound) and its renderer. No files and no processes | `image` |
| `pkg/reel` | Recorder window and video editor | `bus`, `desk`, `film`, `image`, `ui` |
| `app` | The core program: command line and glue | all packages of the core |
| `recorder` | The recorder program: it answers a `part.Request` | `reel`, `base`, `part` |
| `pkg/ui`, `pkg/abi`, `pkg/image`, `pkg/verify` | Local copies from Blood 0.0.19. Do not edit without a reason in this file | |

Rules:

- `pkg/paint` makes both the preview and the export. The preview is the same render at a smaller output size.
- Run blood only through `tools/b` (one at a time, 3 GB limit). Use paths: `tools/b test pkg/mark/`. Check and test only the package you own.
- External programs are optional at run time. If one is missing, show a clear message.
- No code from ApexShot. No network use, except an upload that the user configured and started.
- Tests must not need a display, a portal dialog, or a network.

## The GNOME extension

`extension/hemoshot@klectr.dev` gives the pointer and the clicks, and it has the menu in the top bar.
`pkg/bus/shell.blood` calls it. `pkg/reel/pointer.blood` makes the data fit the video. `pkg/desk/pointer_store.blood` keeps it.

- `tools/extension.sh install|remove|status` installs it for the user. It is the only installer.
- `pkg/desk/extension.blood` runs that script for `hemoshot extension` and for the button in the settings.
  It uses only `tools/extension.sh` beside the program, or the one of the repository for a program in `build/`.
- `install.sh` copies the script and `extension/` beside the programs. It does not install the extension.
- Limits: GNOME Shell 51 only. No pointer data for a window when two windows have the same size. Not at the lock screen.
- The extension answers only a program with the name of the recorder.
- A deleted recording keeps its pointer data, so that a restore from the trash loses nothing.
  `desk.prune_pointers` removes data that is more than 90 days old and has no video.
- `python3 tools/headless/pointer_check.py` tests the data against real video in a private GNOME Shell.
  Build first: `tools/b build reel.probe.main -o build/reel-probe`.

## Changes in `pkg/ui`

- `linux/wgpu_linux.c`: allow the Apple GPU driver, which reports itself as non-conformant.
- `linux/wgpu_linux.c`: `make_room` releases file cache in a control group that is at its memory limit, before the window gets
  its GPU memory. Without it, `wgpuSurfaceConfigure` stops the program with "Not enough memory left".
- `linux/wgpu_linux.c`: `ui_gpu_resize` builds the surface of a window only with the next frame. A build takes 10 to 14 ms. A 144 Hz
  screen can send a new size every 7 ms, so a build for each size left no time to draw, and the window did not follow the pointer.
- `package.blood`: find `wgpu-native` in `linux/third_party/lib`, and at run time in `lib/` beside the program.
- `linux/wayland_linux.c`: bind `xdg-output`, so the display rects are correct with fractional scale and rotation.
  `WindowHost.window_display` fills all outputs if the slice has room. The output of the window is the first one.
- `ui_host_abi.h`, `window/display.blood`: the flag `DISPLAY_HOLDS_WINDOW`. The compositor said that the window is on this output.
- `linux/shell_linux.{c,h}`, `linux/wayland_linux.c`, `linux/x11_linux.c`: pointer and scroll events carry the modifier keys,
  so Shift with a drag and Ctrl with the wheel work. On Wayland, the middle button and the horizontal wheel also send events.
- `linux/wayland_linux.c`, `linux/shell_linux.{c,h}`, `linux/protocols_linux.c`: set the pointer shape each time the pointer enters a
  window, and when `Window.set_cursor` asks for it. It uses `cursor-shape-v1`, or `libwayland-cursor` (loaded with `dlopen`) without it.

## Windows: the pattern to use

`pkg/editor/probe.blood` is a working example. It saves the window as a PNG without a display.

- Use `ui.app.Runner` and a `while r.next(...)` loop, not `ui.app.run`. Do slow work and image uploads in the loop body.
- Upload the picture with `r.with_window(id) { mut win => ... win.replace_image(...) }`, then call `r.invalidate_all()`.
- Keep the picture as `ui.ImageId` in the state. Draw it with `v.image`, and read the mouse with `v.on_input`.
- Test without a display: `Runner.open_headless` plus `win.screenshot(path)`. Look at the PNG.
- `dbg` prints only with `tools/b build --dev`.
- At run time, the binary finds `libwgpu_native.so` in `lib/` beside it (`build/lib`).

## `pkg/pick`

- `geometry.blood`, `layout.blood` and `model.blood` have no UI types. `window.blood` draws the model and sends events to it.
- The window opens hidden, goes full screen, and then shows. So no small window flashes.
- With more than one output, the window shows only the part of the picture that belongs to its output.
  If the layout is not known (X11, or a picture of another shape), it shows the full picture, fitted.
- Tests: `tools/b test pkg/pick/ --engine vm`. The native engine does not find `libwgpu_native.so`, because `blood test` removes `LD_LIBRARY_PATH`.
- Pictures and input checks without a display: `build/pick-probe shots build` and `build/pick-probe routes`. See `probe.blood`.

## End-to-end tests

`tools/headless/drive.py` runs a program in a private headless `mutter` and sends it real mouse and key events.
It runs inside the mock portal, so it never touches the real desktop:

    tools/mock-portal/run.py ok tools/headless/drive.py --size 1280x720 \
      "wait 1.5, move 200 100, down, move 600 400, up, wait 0.3, key s" -- build/hemoshot area

Set `HOME`, `LD_LIBRARY_PATH`, and a fake `wl-copy` in `PATH` first. The program can save files and copy.

## `pkg/editor`

- `state.blood`, `update.blood`, `typing.blood` and `stage.blood` hold the logic. `draw.blood` only reads the state. `window.blood` renders and uploads.
- The editor does no work outside its window. It gives an `editor.Job` to the caller, and the caller reports an `editor.Outcome`.
- Tests: `tools/b test pkg/editor/` (native engine). `pkg/editor/testlib` is a test dependency that adds `build/lib` to the library path.
  The path is relative to the project folder. Blood runs a test without host effects in a temporary folder, so it does not
  find the library there. For `reel`, `shelf`, `app` and `recorder`, run `--engine vm` for those tests, and
  `tools/lab-test` for the tests with host effects.
- Look at it: `tools/probe editor.probe.main build/editor-probe`, then `LD_LIBRARY_PATH=build/lib build/editor-probe shots build/shots`.

## The video editor in `pkg/reel`

- `film.Project` is the only state of the edit. `cutter.blood` has the state of the window, `cutter_edit.blood` the changes with
  undo, and `cutter_line.blood` the drags on the timeline. They have no files and no processes, so tests can use them.
- `lane.blood` has the geometry of the timeline. The view (`line_draw.blood`) and the drags use the same functions.
- `source.blood` starts the decoders, one for each part of the output, and the next one early. The player and the export use it.
  `sound_plan.blood` makes the sound graph for both.
- `render_export.blood` exports with the renderer. A project that is only a trim, a crop and one speed uses one direct `ffmpeg` command.
- `cutter_save.blood` saves the edits. The files are in `$XDG_DATA_HOME/hemoshot/edits`, and `desk` can list and delete them.
- A new page of the side panel: a name in `tabs` (`cutter.blood`), a value in `Change` (`cutter_edit.blood`), a function in `side_draw.blood`.
- A new lane: its height in `line_h` (`lane.blood`), a function in `line_draw.blood`, a value in `Hit` and in `Drag`.
- `Tab` has the pages of the side panel. `side_draw.blood` has Edit and Sound, and each other page has its own file: `frame_page`, `zoom_page`, `hide_page` and `pointer_page`. `swatch.blood` and `knobs.blood` have the controls.
- `stage.blood` tells what the picture shows. For a crop, for the place of a zoom and on the page Hide, it is the full recording without its frame and its zooms.
- `CutterState.set_track(track, apart)` takes the pointer data. `load_track` in `track_source.blood` gives it when a video opens. `apart` is true if the picture has no pointer.
- `book.blood` keeps the presets and the last background pictures in `$XDG_DATA_HOME/hemoshot/looks.json`. The preset for new recordings is the start of a new project. Saved edits win over it.
- Tests: `tools/lab-test pkg/reel/` (it runs each test on the engine that works), `python3 pkg/reel/check.py cut_`, and `python3 tools/headless/export_check.py`.

## Live recording test

`python3 tools/headless/record_check.py` runs the app in a private headless desktop with a real PipeWire screen cast.
It records MP4 and WebM, with a pause, an area, and sound, and it reads each video with `ffprobe`. It also checks the
recording options. A fake `gsettings` keeps the settings of the user safe. `HEMOSHOT_FREE_FILE` takes the place of the
free disk space, and `HEMOSHOT_ENCODER=software` forces the software video encoder.
`tools/headless/live.sh` hides `/dev/snd` with `bwrap`. Always use it for sound tests: a private PipeWire server without
this block can load the user's configuration and open the real speakers.

## The sound of one program

`pkg/desk/app_sound.blood` records one program. The video never depends on the streams of the program, because a browser ends
and starts them at each pause.

- For each recording, one `pw-cli` process makes a private node, the hub. GStreamer reads the hub, and `AppSound` links each
  stream of the program to it. The program also plays on its usual speaker. Without a stream, the hub gives silence.
- `pw-cli` tells about new streams at once. `AppSound` also looks at the full list two times each second.
- PipeWire removes the hub and the links when `pw-cli` ends, and `pw-cli` dies with the recorder (`setpriv --pdeathsig`).
- The hub has the media class `Hemoshot/Hub`. So the session manager and the desktop do not see a new speaker. It has the lowest
  driver priority, so the real speaker sets the speed.
- A GStreamer source without a link stops the full pipeline. So `AppSound.open` fails if there is no hub, before the recording starts.
- If `pw-cli` dies, the recorder starts it again, and a sentence at the end tells about the gap.
- The level meter in the setup window reads the streams directly (`desk.app_source`). It can stop without harm.

`record_check.py` has a case for each of these: `app-stops`, `app-returns`, `app-two-streams`, `app-pause`, `app-helper-dies`,
`app-killed` and `app-sync`.

## The clock of a recording

No source in the GStreamer command gives a clock (`provide-clock=false`), so the pipeline uses the clock of the system. The clock of a
sound device stands still at the start and moves in steps. With it, the pointer data and the picture differed by up to 40 ms.
`pulsesrc` follows the system clock with `slave-method=skew`. In a test of 60 s the sound moved by 16 ms, and with
`re-timestamp` by 96 ms. `audiomixer` waits 0.3 s for its sources (`latency`). Without this, it dropped the sound of the computer
after some seconds when the microphone was also on. The cases `both-sync` and `all-sync` check this.

## The speed of the video encoder

A hardware encoder can be slower than the software one. On an Apple M1 Pro, `vah264enc` takes about 20 pictures of 3020x1814 each
second, and `openh264enc` more than 50. So `reel.h264_encoder` measures the speed one time, and uses hardware only when it is fast enough
for the size and the rate of the video. When the encoder is too slow, the picture becomes late, and the sound gets holes.
The case `large` of `record_check.py` records a full laptop screen.

## A limit in Blood 0.0.19

When the workspace has a `main` that provides `std.sys.Host`, Blood refuses some other entry points and tests
("unsupported generics", or missing `.Ffi`). `tools/probe` and `tools/lab-test` use a workspace without them.

## Checks for lost data

`python3 tools/headless/loss_check.py` repeats failures that lost a picture or a project before: a folder without write
permission, no clipboard program, a project that exists, and an unsaved capture. The rule: a picture that is in no file and
not in the clipboard goes to the editor. A recording part with data is never deleted, except on Discard or Restart.
