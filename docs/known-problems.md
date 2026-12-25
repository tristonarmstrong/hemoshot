# Known problems

## To correct

- Choose a license for hemoshot, and add the `LICENSE` file. The README says now that there is none.

## Corrected on 2026-12-24, to confirm by the user

- Pause in the top bar menu: the first click worked, but the recorder was slow and the menu did not change. A second click then continued
  the recording. Now the menu and the control bar change at once.
- The pointer kept the resize shape inside our windows.
- No pointer data for a window when another window had the same size, or when the portal did not tell the size. Now the extension uses the
  window of that size that was used last. Not done: the app does not tell the user when there is no pointer data.
- The app stopped at the start with "Not enough memory left" when the programs of the user were at their memory limit.
  Now it releases file cache first (`make_room` in `pkg/ui/linux/wgpu_linux.c`).
- A recording stopped at once and saved nothing when the computer had no microphone (headset gone, internal microphone off).
  Now it records without the microphone, and tells the user. Tests: `no-mic` and `no-mic-both` in `record_check.py`.
- The frame rate choice is gone. A recording has 30 pictures a second. The export panel keeps its choice.

## Seen in tests

- The sound can be up to 0.11 s before the picture (`both-sync` in `record_check.py`).
- On a busy computer, the picture can stop 0.7 to 1.5 s before the sound at the end of a video. Not seen again since the encoder change,
  but not tested under load.
- On a busy computer, pointer clicks near a pause and the pause time can be a little wrong (`webm-sound-pauses`, `engine_pause`).
- A Bluetooth microphone is not tested.
- Two tests in `pkg/ui/linux_shell_tests.blood` fail because their C test programs do not compile: "a Wayland window the compositor stops
  showing" and "present_scene enforces live_frame_limit". They also failed before the memory correction.
