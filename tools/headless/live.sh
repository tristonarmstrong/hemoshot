#!/bin/sh
# Run a program in a private headless desktop with a real PipeWire screen cast and a fake speaker.
# usage: live.sh "STEPS" PROGRAM ARGS...   (steps: see drive.py; SIZE=1280x720)
# The sandbox has no sound devices, no cameras, and no PipeWire configuration of the user or the system.
# Do not remove it: without it, a test tone can reach the real speakers.
here=$(cd "$(dirname "$0")" && pwd); steps=$1; shift
export MOCK_LIVE=1 MOCK_SIZE="${SIZE:-1280x720}"
set -- python3 "$here/../mock-portal/run.py" live python3 "$here/drive.py" --size "$MOCK_SIZE" "$steps" -- "$@"
hide=""
for d in /dev/snd /dev/v4l "$HOME/.config/pipewire" "$HOME/.config/wireplumber" /etc/pipewire /etc/wireplumber \
    /usr/share/pipewire/pipewire.conf.d /usr/share/wireplumber/wireplumber.conf.d; do
    [ -d "$d" ] && hide="$hide --tmpfs $d"
done
# With its own process list, the sandbox stops all its programs when it ends. Pids inside it are not the pids outside.
# shellcheck disable=SC2086
exec bwrap --unshare-pid --die-with-parent --dev-bind / / --proc /proc $hide --setenv MOCK_SANDBOX 1 "$@"
