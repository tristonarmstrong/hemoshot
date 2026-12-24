#!/bin/sh
# Build bloodshot into build/: ./build.sh [core|recorder]. Without a name, it builds both parts, one after the other.
# Needs: blood 0.0.19, Clang, and the headers that it lists below.
set -eu
cd "$(dirname "$0")"
case "${1:-all}" in
    all) parts="core recorder" ;;
    core|recorder) parts=$1 ;;
    *) echo "usage: ./build.sh [core|recorder]" >&2; exit 2 ;;
esac
WGPU=v29.0.1.1

fail() { echo "build.sh: $*" >&2; exit 1; }

command -v clang >/dev/null || fail "install clang (version 16 or newer)"
command -v blood >/dev/null || fail "install blood 0.0.19: https://github.com/anomalyco/blood/releases"
case "$(blood --version)" in
    *0.0.19*) ;;
    *) echo "build.sh: warning: this code is for blood 0.0.19, and you have $(blood --version)" >&2 ;;
esac

missing=
for m in wayland-client xkbcommon xcb xcb-randr harfbuzz freetype2 fontconfig dbus-1; do
    pkg-config --exists "$m" 2>/dev/null || missing="$missing $m"
done
if [ -n "$missing" ]; then
    echo "build.sh: these development files are missing:$missing" >&2
    echo "  Fedora: sudo dnf install wayland-devel libxkbcommon-devel libxcb-devel harfbuzz-devel freetype-devel fontconfig-devel dbus-devel" >&2
    echo "  Debian: sudo apt install libwayland-dev libxkbcommon-dev libxcb1-dev libxcb-randr0-dev libharfbuzz-dev libfreetype-dev libfontconfig-dev libdbus-1-dev" >&2
    echo "  Arch:   sudo pacman -S wayland libxkbcommon libxcb harfbuzz freetype2 fontconfig dbus" >&2
    exit 1
fi

# The GPU library is a prebuilt file with a fixed checksum. It is the only download.
libdir=pkg/ui/linux/third_party/lib
case "$(uname -m)" in
    aarch64) arch=aarch64 sum=015fcdf1dbae82e614a783cc38017e5399ae0927a889fe9b69c9b664bc61b47a ;;
    x86_64) arch=x86_64 sum=95a4d90c071005a98d03eab348beaa6b07e16eb00d1dcdb9f8348f75eb97ec5a ;;
    *) fail "there is no build for $(uname -m)" ;;
esac
stamp="$WGPU $arch"
if [ "$(cat "$libdir/VERSION" 2>/dev/null)" != "$stamp" ] || [ ! -f "$libdir/libwgpu_native.so" ]; then
    for t in curl unzip sha256sum; do command -v "$t" >/dev/null || fail "install $t"; done
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    echo "Downloading wgpu-native $WGPU for $arch"
    curl -fsSL -o "$tmp/w.zip" "https://github.com/gfx-rs/wgpu-native/releases/download/$WGPU/wgpu-linux-$arch-release.zip"
    echo "$sum  $tmp/w.zip" | sha256sum -c - >/dev/null || fail "the download has a wrong checksum"
    mkdir -p "$libdir"
    unzip -qo -j "$tmp/w.zip" lib/libwgpu_native.so -d "$libdir"
    echo "$stamp" > "$libdir/VERSION"
fi

mkdir -p build/lib
cp -f "$libdir/libwgpu_native.so" build/lib/
# Without BLOOD_JOBS, Blood runs one Clang at a time, and the first build takes three times longer.
jobs=$(nproc 2>/dev/null || echo 4)
[ "$jobs" -le 8 ] || jobs=8
export BLOOD_JOBS="${BLOOD_JOBS:-$jobs}"
for part in $parts; do
    case $part in
        core) entry=bloodshot.main program=bloodshot ;;
        recorder) entry=recorder.main program=bloodshot-recorder ;;
    esac
    tools/stage "$part"
    (cd "build/$part" && blood build "$entry" -o "../$program")
    echo "Built build/$program"
done
