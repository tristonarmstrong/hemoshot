# bloodshot

Screenshots, annotation, and screen recording for Linux, written in [Blood](https://github.com/anomalyco/blood).
It is made for GNOME on Wayland.

## Build

```sh
./build.sh        # builds both parts, one after the other
./install.sh      # builds and installs to ~/.local; ./install.sh --remove removes it
```

bloodshot is one app with two parts. You can build and install each part separately:

| Part | Content | First build | Command |
|---|---|---|---|
| core | Screenshots, image editor, history, settings | 15 seconds, 1.4 GB of memory | `./build.sh core`, `./install.sh core` |
| recorder | Screen recording and the video editor | 10 seconds, 1.0 GB of memory | `./build.sh recorder`, `./install.sh recorder` |

The core works without the recorder. Then it hides the recording buttons and settings.
`./install.sh --remove recorder` removes only the recorder. After you add or remove it, run `bloodshot hotkeys install` again.

You need `blood` 0.0.19, Clang 16 or newer, and some development headers. `build.sh` lists the missing ones.
Those numbers are from an 8-core Apple Silicon computer, without the download. A later build is faster.
`build.sh` downloads one prebuilt file, `wgpu-native`, and checks its checksum.

These programs are optional. bloodshot starts them when you use the function:

| Function | Program |
|---|---|
| Clipboard | `wl-copy` |
| Recording | `gst-launch-1.0` with the PipeWire, openh264 and libav plugins |
| Video editor | `ffmpeg`, `ffprobe`, `ffplay` |
| Text recognition | `tesseract` and its language data |
| Upload | `curl` |

## Use

| Command | Function |
|---|---|
| `bloodshot area` | Select an area. Then copy, save, edit, read the text, record, or scroll. |
| `bloodshot screen [--delay N]` | Capture all monitors |
| `bloodshot scroll` | Select an area, scroll the page, and get one tall picture |
| `bloodshot window` | Select a window in the desktop dialog |
| `bloodshot edit [FILE]` | Annotate a picture or open a project |
| `bloodshot record` | Record a screen, a window or an area. A second `record` stops it. |
| `bloodshot record stop\|pause\|discard` | Control the running recording |
| `bloodshot video [FILE]` | Trim, crop, change the speed, and export |
| `bloodshot text FILE`, `bloodshot qr FILE` | Print the text or the QR codes |
| `bloodshot history`, `bloodshot settings` | Open the history or the settings |
| `bloodshot hotkeys install\|remove` | Add or remove the GNOME shortcuts |

The shortcuts are Ctrl+Shift+3 (screen), Ctrl+Shift+4 (area) and Ctrl+Shift+5 (record). Change them in the settings.

GNOME can ask for permission at the first capture and the first recording.

## Limits

- The area selection covers one monitor.
- There is no tray icon or webcam picture.
- Scroll capture works downward only. Move its small window out of the area before you scroll.
- X11 is not tested.

## Code

`docs/spec.md` has the scope. `docs/architecture.md` has the packages and the tests.
`pkg/ui`, `pkg/image`, `pkg/abi` and `pkg/verify` are copies from Blood 0.0.19, with small changes in `pkg/ui`.
Their licence is `pkg/ui/LICENSE-blood`.
