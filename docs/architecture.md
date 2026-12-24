# Architecture

One app with two parts. Small packages with one owner each. Read `docs/spec.md` first.

## The two parts

| Part | Program | Own packages |
|---|---|---|
| core | `bloodshot` | `app`, `mark`, `paint`, `pick`, `editor`, `scroll`, `shelf` |
| recorder | `bloodshot-recorder` | `recorder`, `reel` |

Both use `ui`, `image`, `desk`, `bus`, `base` and `part`.

- The user knows only `bloodshot`. It starts `bloodshot-recorder` from its own folder, and waits for it.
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
| `pkg/bus` | D-Bus client, portal Screenshot and ScreenCast | std |
| `pkg/desk` | Settings, file names, history, clipboard, OCR, QR, hotkeys, upload, ffmpeg and GStreamer commands | std, `image` |
| `pkg/base` | Messages, settings, exit status and state files for both programs | `bus`, `desk` |
| `pkg/part` | The contract and the adapter between the parts | std |
| `pkg/scroll` | Scroll capture | `bus`, `desk`, `image`, `ui` |
| `pkg/shelf` | History and settings windows | `desk`, `image`, `ui` |
| `pkg/reel` | Recorder window and video editor | `bus`, `desk`, `image`, `ui` |
| `app` | The core program: command line and glue | all packages of the core |
| `recorder` | The recorder program: it answers a `part.Request` | `reel`, `base`, `part` |
| `pkg/ui`, `pkg/abi`, `pkg/image`, `pkg/verify` | Local copies from Blood 0.0.19. Do not edit without a reason in this file | |

Rules:

- `pkg/paint` makes both the preview and the export. The preview is the same render at a smaller output size.
- Run blood only through `tools/b` (one at a time, 3 GB limit). Use paths: `tools/b test pkg/mark/`. Check and test only the package you own.
- External programs are optional at run time. If one is missing, show a clear message.
- No code from ApexShot. No network use, except an upload that the user configured and started.
- Tests must not need a display, a portal dialog, or a network.

## Changes in `pkg/ui`

- `linux/wgpu_linux.c`: allow the Apple GPU driver, which reports itself as non-conformant.
- `package.blood`: find `wgpu-native` in `linux/third_party/lib`, and at run time in `lib/` beside the program.
- `linux/wayland_linux.c`: bind `xdg-output`, so the display rects are correct with fractional scale and rotation.
  `WindowHost.window_display` fills all outputs if the slice has room. The output of the window is the first one.
- `ui_host_abi.h`, `window/display.blood`: the flag `DISPLAY_HOLDS_WINDOW`. The compositor said that the window is on this output.
- `linux/shell_linux.{c,h}`, `linux/wayland_linux.c`, `linux/x11_linux.c`: pointer and scroll events carry the modifier keys,
  so Shift with a drag and Ctrl with the wheel work. On Wayland, the middle button and the horizontal wheel also send events.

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
      "wait 1.5, move 200 100, down, move 600 400, up, wait 0.3, key s" -- build/bloodshot area

Set `HOME`, `LD_LIBRARY_PATH`, and a fake `wl-copy` in `PATH` first. The program can save files and copy.

## `pkg/editor`

- `state.blood`, `update.blood`, `typing.blood` and `stage.blood` hold the logic. `draw.blood` only reads the state. `window.blood` renders and uploads.
- The editor does no work outside its window. It gives an `editor.Job` to the caller, and the caller reports an `editor.Outcome`.
- Tests: `tools/b test pkg/editor/` (native engine). `pkg/editor/testlib` is a test dependency that adds `build/lib` to the library path.
- Look at it: `tools/probe editor.probe.main build/editor-probe`, then `LD_LIBRARY_PATH=build/lib build/editor-probe shots build/shots`.

## Live recording test

`python3 tools/headless/record_check.py` runs the app in a private headless desktop with a real PipeWire screen cast.
It records MP4 and WebM, with a pause, an area, and sound, and it reads each video with `ffprobe`.
`tools/headless/live.sh` hides `/dev/snd` with `bwrap`. Always use it for sound tests: a private PipeWire server without
this block can load the user's configuration and open the real speakers.

## A limit in Blood 0.0.19

When the workspace has a `main` that provides `std.sys.Host`, Blood refuses some other entry points and tests
("unsupported generics", or missing `.Ffi`). `tools/probe` and `tools/lab-test` use a workspace without them.

## Checks for lost data

`python3 tools/headless/loss_check.py` repeats failures that lost a picture or a project before: a folder without write
permission, no clipboard program, a project that exists, and an unsaved capture. The rule: a picture that is in no file and
not in the clipboard goes to the editor. A recording part with data is never deleted, except on Discard or Restart.
