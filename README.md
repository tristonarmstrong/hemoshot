<div align="center">

<img src="data/hemoshot.svg" width="128" alt="hemoshot logo">

<h1>hemoshot</h1>

<p>Screenshots, annotation and screen recording for GNOME on Wayland and X11.</p>

<p>
  <a href="#quick-start"><img src="https://img.shields.io/badge/platform-Linux-333333?style=flat-square" alt="Platform: Linux"></a>
  <a href="#quick-start"><img src="https://img.shields.io/badge/desktop-GNOME%20Wayland%20%2F%20X11-4a86cf?style=flat-square" alt="Desktop: GNOME on Wayland and X11"></a>
  <a href="#build-from-source"><img src="https://img.shields.io/badge/built%20with-Blood%200.0.19-b3261e?style=flat-square" alt="Built with Blood 0.0.19"></a>
</p>

<p>
  <a href="#quick-start"><strong>Install</strong></a> ·
  <a href="docs/">Documentation</a> ·
  <a href="https://github.com/tristonarmstrong/hemoshot/issues">Report a bug</a>
</p>

<img src="docs/readme/video-editor.webp" width="100%" alt="Video editor with a preview, a side panel and a timeline with a zoom">

</div>

[Features](#features) · [Quick start](#quick-start) · [Build](#build-from-source) · [FAQ](#faq) · [Limits](#limits) · [Contributing](#contributing)

## About

hemoshot takes screenshots, adds annotations to them, records the screen and edits the recordings.
It is for people who use GNOME on Wayland or X11.
It is written in [Blood](https://github.com/anomalyco/blood).
It is light and easy to compile: no Rust, Qt, GTK or CMake.

## Features

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/readme/image-editor.webp" width="100%" alt="Image editor with an arrow, a box, text, numbered steps, a highlight and blurred lines on a demo picture">
      <p><strong>Image editor</strong><br>Draw arrows, lines, boxes, ellipses, pen lines, text and numbered steps. Highlight, pixelate, blur, focus, crop and add a backdrop.</p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/readme/export-panel.webp" width="100%" alt="Export panel with format, quality, size, frame rate and file size choices">
      <p><strong>Export</strong><br>Save MP4 (H.264 or HEVC), WebM or GIF. Set the quality, the size and the largest file size.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <p align="center"><img src="docs/readme/recorder-setup.webp" width="60%" alt="Recorder setup window with picture, format, sound and countdown choices"></p>
      <p><strong>Screen recording</strong><br>Record a screen, a window or an area at 30 frames per second. Add the microphone, the system sound or the sound of one program.</p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/readme/settings.webp" width="100%" alt="Settings window with the capture choices">
      <p><strong>Settings</strong><br>Set the folders, file names, formats, shortcuts, text language and upload server.</p>
    </td>
  </tr>
</table>

- **Screenshots.** Capture all monitors, an area or a window, with an optional delay.
- **Scroll capture.** Scroll a page and get one tall picture.
- **Video editor.** Trim, split, crop and change the speed. Add zooms, a background frame and music. Hide parts of the picture.
- **Projects.** Save the annotations and change them later. Export PNG, JPEG or WebP.
- **Text and QR codes.** Read them from a picture.
- **History.** Find your screenshots, recordings and projects.
- **Upload.** Send a capture to your own XBackBone server.

## Quick start

hemoshot has no release download. You build and install it from the source.
First install the [requirements](#build-from-source).

```sh
git clone https://github.com/tristonarmstrong/hemoshot.git
cd hemoshot
./install.sh                  # builds and installs to ~/.local, without sudo
hemoshot hotkeys install     # adds the GNOME shortcuts
hemoshot area                # select an area
```

If the shell does not find `hemoshot`, add `~/.local/bin` to your `PATH`.
GNOME can ask for permission at the first capture and the first recording.

### Shortcuts

| Keys | Function |
|---|---|
| Ctrl+Shift+3 | Capture the screen |
| Ctrl+Shift+4 | Select an area |
| Ctrl+Shift+5 | Record. Press it again to stop. |
| Ctrl+Shift+Alt+P | Pause the recording |
| Ctrl+Shift+Alt+R | Delete the recording and start again |

You can change the shortcuts in the settings.

### Commands

| Command | Function |
|---|---|
| `hemoshot area [--delay N]` | Select an area. Then copy, save, edit, read the text, record or scroll. |
| `hemoshot screen [--delay N]` | Capture all monitors |
| `hemoshot scroll` | Select an area, scroll it and get one tall picture |
| `hemoshot window` | Select a window (click it on X11; right-click cancels) |
| `hemoshot edit [FILE]` | Annotate a picture or open a project |
| `hemoshot record` | Record. A second `record` stops the recording. |
| `hemoshot record stop\|pause\|restart\|discard` | Control the recording |
| `hemoshot video [FILE]` | Edit and export a video |
| `hemoshot text FILE`, `hemoshot qr FILE` | Print the text or the QR codes |
| `hemoshot history`, `hemoshot settings` | Open the history or the settings |
| `hemoshot hotkeys install\|remove` | Add or remove the GNOME shortcuts |
| `hemoshot extension install\|remove\|status` | Add, remove or show the GNOME extension |

### GNOME extension

The extension is optional and needs GNOME Shell 51. It gives two things:

- **Editable pointer.** hemoshot saves the pointer and the clicks apart from the picture. You change them in the video editor. The pointer shows in the exported video.
- **Menu in the top bar.** It shows while you record. A setting keeps it there all the time.

```sh
hemoshot extension install
```

Then log out and log in again. The extension never reads the keyboard.
Without the extension, the pointer is always in the picture.

The pointer data is in `~/.local/share/hemoshot/pointer`. It stays with its video after a new name or a move.
When a recording starts, hemoshot removes data that is more than 90 days old and has no video.

### Optional programs

hemoshot starts these programs when you use the function:

| Function | Program |
|---|---|
| Clipboard | `wl-copy`, or `xclip` on X11 |
| Recording | `gst-launch-1.0` with the PipeWire (Wayland) or ximagesrc (X11), openh264 and libav plugins |
| Sound devices and level meters | `pw-dump`, `pw-cli`, `setpriv`, and the GStreamer PulseAudio and level plugins |
| Do not disturb | `gsettings` |
| Video editor | `ffmpeg`, `ffprobe`, `ffplay` |
| Text recognition | `tesseract` and its language data |
| Upload | `curl` |

### X11

On an X11 session (`DISPLAY` set and no `WAYLAND_DISPLAY`), hemoshot uses X11 directly instead of desktop portals:
XCB for screenshots and window choice, and GStreamer `ximagesrc` for recordings and scroll capture.
To pick a window, click it; right-click cancels. The clipboard uses `xclip` when it is installed.
The GNOME shortcuts still use `gsettings`; on another X11 desktop, start the commands from your shortcut tool.

### Remove

```sh
./install.sh --remove             # removes hemoshot; your pictures and settings stay
./install.sh --remove recorder    # removes only the recorder
```

Run `hemoshot extension remove` before you remove hemoshot, if you installed the extension.

## Build from source

Requirements:

- `blood` 0.0.19
- Clang 16 or newer
- `curl`, `unzip` and `sha256sum`
- Development files for `wayland-client`, `xkbcommon`, `xcb`, `xcb-randr`, `harfbuzz`, `freetype2`, `fontconfig` and `dbus-1`

`build.sh` lists the missing files and the package names for Fedora, Debian and Arch.
It downloads one prebuilt library, `wgpu-native`, and checks its checksum.

```sh
./build.sh             # builds both parts, one after the other
./build.sh core        # or only one part
./build.sh recorder
```

hemoshot is one app. Its two parts build separately, so each build stays small:

| Part | Content | Time from an empty cache | Peak memory |
|---|---|---|---|
| core | Screenshots, image editor, history, settings | 9.5 s | 1.99 GB |
| recorder | Screen recording and video editor | 13.5 s | 1.76 GB |

We measured this on an Apple M1 Pro computer that runs Linux. A later build is faster.

The core works without the recorder. Then it hides the recording functions.
Use `./install.sh core` or `./install.sh recorder` to install one part. The recorder needs the core.
After you add or remove the recorder, run `hemoshot hotkeys install` again.

## FAQ

<details>
<summary>The extension does not work after the installation. Why?</summary>

GNOME finds a new extension only after a login. Log out and log in again.
Run `hemoshot extension status` to see its state.

</details>

<details>
<summary>Why does my video have no pointer data?</summary>

hemoshot saves pointer data only for its own recordings, and only with the GNOME extension.

</details>

<details>
<summary>Which window gives the pointer data when two windows have the same size?</summary>

hemoshot takes the window of that size that you used last.

</details>

## Limits

- The area selection covers one monitor.
- There is no webcam picture.
- Scroll capture goes down only. Move its small window out of the area before you scroll.
- The extension supports only GNOME Shell 51. It does not work at the lock screen.
- On X11 the editable pointer data and top bar menu of the extension are not available; the pointer stays in the recorded picture.
- We ran the build only on aarch64. `build.sh` also accepts x86_64.

## Contributing

Report bugs and ideas in [Issues](https://github.com/tristonarmstrong/hemoshot/issues).
Read [docs/spec.md](docs/spec.md) for the scope and [docs/architecture.md](docs/architecture.md) for the packages and the tests.
Run the tests of the package that you change. Use `tools/b`, which limits the memory of Blood:

```sh
tools/b test pkg/editor/
tools/lab-test pkg/reel/
```

## Acknowledgments

- `pkg/ui`, `pkg/image`, `pkg/abi` and `pkg/verify` are copies from [Blood](https://github.com/anomalyco/blood) 0.0.19, with changes in `pkg/ui`. Their license is [MIT](pkg/ui/LICENSE-blood).
- [wgpu-native](https://github.com/gfx-rs/wgpu-native) draws the windows.

## License

hemoshot has no license file yet. The copied Blood packages keep their [MIT license](pkg/ui/LICENSE-blood).
