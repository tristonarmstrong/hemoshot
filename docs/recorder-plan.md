# Plan: recording features

Goal: the recording features that work in ApexShot on Linux, plus what bloodshot has now. No code from ApexShot (GPL-3.0).
Describe and test behaviour only. The build must stay light: no new build dependency, except a small C file where Blood cannot do the work.

Not in the plan, because they do not work in ApexShot on Linux: webcam, keystroke display, captions.
Also not in the plan: a search for faces and private text. The user does not want it.

## Decisions

1. **One renderer.** `pkg/film` draws a finished frame from a decoded frame, the project and a time. The preview and the export
   both use it, so they are equal. The export reads raw frames from one `ffmpeg`, draws them, and writes them to a second `ffmpeg`.
   If the project needs no drawing (only one piece, crop, size, speed), the export uses the present direct `ffmpeg` command.
2. **Source time.** Pieces, zooms and hidden regions store times of the source video in milliseconds. So a zoom or a hidden region
   stays on its content when the user cuts, moves or copies a piece. A hidden region must never move off the private content.
3. **Order of drawing:** hide regions, pointer, crop, zoom, then the frame (background, padding, round corners, shadow).
4. **No data loss.** The recording never changes. A project saves by itself in the data folder, with a temporary file and a rename.
5. **Old settings files stay valid.** Each new setting has a default.
6. **The core stays light.** Only the recorder part depends on `pkg/film`.
7. **Pointer.** The portal can give the pointer apart from the picture (cursor mode 4). Clicks need a small GNOME extension of our own.
   Without pointer data, the pointer settings are disabled, with a sentence that says why. The user starts the install of the extension.

## Steps

1. Recorder options, and export options.
2. `pkg/film` (model and renderer), then the timeline, the sound and the saved projects.
3. Frame, manual zoom, hidden regions, presets.
4. Pointer data, pointer effects, click effects, automatic zoom.
