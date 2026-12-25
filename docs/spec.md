# hemoshot v1 spec

Status: approved on 2026-12-23. The user asked for feature parity with ApexShot, and for assumptions instead of questions.

hemoshot is a screenshot and annotation app in Blood. This spec describes behavior only.
Write all code new. Do not copy code from ApexShot (GPL-3.0-or-later).

## Hard requirement: a light build

- A build from zero uses less than 1 GB of memory and less than 60 seconds.
- A rebuild after a small edit takes less than 5 seconds.
- The build tools are `blood`, Clang, and the system development headers. There is no Rust, Qt, GTK, or CMake.
- `wgpu-native` is a prebuilt file with a fixed version and a checksum. We do not compile it.
- Other tools (OCR, clipboard) are separate programs that we start. We do not link them.
- Each new dependency must keep these limits. Measure the build at the end of each milestone.

Baseline on 2026-12-23 (aarch64, Fedora 45, `ui` test window):
10.7 s and 0.6 GB from zero (largest process), 0.9 s for a rebuild.
We have not measured other systems.

Result on 2026-12-23, with an empty compiler cache. The app has two parts that build separately (`docs/architecture.md`):

| Part | From zero | Small edit |
|---|---|---|
| core | 15 s, 1.4 GB | 2.3 s, 1.1 GB |
| recorder | 10 s, 1.0 GB | 1.7 s, 0.6 GB |

As one program it needed 1.7 GB. The time limits are met. The core is still above the memory limit of 1 GB, and the
recorder is at the limit. The Blood compiler processes one whole program in one process. Fewer threads, no test files,
and a build in steps did not reduce the peak. A further split of the core is the only way that we know.

## Scope

1. Capture: full screen, area, window (through the portal dialog), delay timer.
2. Editor: arrow, line, rectangle, ellipse, pen, highlight, text, numbered step, pixelate, blur, focus, crop,
   backdrop, select and move, undo, redo. Projects stay editable (a JSON file beside the image).
3. Output: PNG, JPEG, WebP, clipboard.
4. Text (OCR) and QR codes.
5. Screen recording: screen, window or area, microphone and system sound, pause, stop.
6. Video editor: trim, speed, crop, mute, export to MP4, WebM and GIF.
7. History window, settings window, GNOME hotkeys, upload to a self-hosted XBackBone server.

Assumptions: no ApexShot Cloud, licences, accounts, telemetry, AI names, Motion, Windows or browser extension.
Scroll capture is done. The tray icon and the webcam picture are not: GNOME shows no tray icons without an extension.

## Design

| Part | Method |
|---|---|
| Capture | `org.freedesktop.portal.Screenshot` over D-Bus. It returns a file path to a PNG. On X11, XCB reads the root window. |
| Recording | `org.freedesktop.portal.ScreenCast` and PipeWire on Wayland; GStreamer `ximagesrc` on X11. |
| D-Bus | A small Blood client on `std.os.unix_connect`. It has only the calls we need. |
| Area select | A full-screen window shows the captured image. The user drags a rectangle on it. |
| Editor window | `ui` and `ui.app` |
| PNG and pixels | Blood `image` package |
| Annotations | A list of shapes. The original image does not change until export. |
| Export | A CPU renderer draws the shapes into the pixels. |
| Clipboard | `wl-copy --type image/png` |
| Hotkey | A GNOME custom shortcut that runs `hemoshot area` |

`pkg/ui` is a local copy from Blood 0.0.19 with changes (see `architecture.md`). Blood blocks inline assembly in
external packages, so the released `ui` does not compile here. The Apple GPU driver also needs one `wgpu` flag.

## Risks

- GNOME can ask for permission at the first capture.
- One full-screen window covers one monitor. Area select across monitors needs a test.
- `ui` canvas has a limit of 256 strokes. Long pen lines can need a different method.
- Preview (GPU) and export (CPU) must look the same. Tests must compare them.
- Blood is pre-alpha. Pin version 0.0.19.

## Milestones

1. D-Bus client and `hemoshot screen`: saves a PNG.
2. Area select, crop, save, copy. The app is useful at this point.
3. Editor with rectangle, arrow, pen, undo, and export.
4. Text, numbered step, highlight, pixelate, crop.
5. Install script, desktop entry, hotkey, README.
