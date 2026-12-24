#!/bin/sh
# Install bloodshot for this user: ./install.sh [core|recorder]. Without a name, it installs both parts.
# Remove it: ./install.sh --remove [recorder]
# It writes only below $PREFIX (default ~/.local). It does not need sudo.
set -eu
cd "$(dirname "$0")"
prefix=${PREFIX:-$HOME/.local}
app=$prefix/lib/bloodshot
desktop=$prefix/share/applications/bloodshot.desktop
icon=$prefix/share/icons/hicolor/scalable/apps/bloodshot.svg

if [ "${1:-}" = "--remove" ] && [ "${2:-}" = "recorder" ]; then
    rm -f "$app/bloodshot-recorder"
    echo "Removed the recorder. The other functions of bloodshot still work."
    exit 0
fi
if [ "${1:-}" = "--remove" ]; then
    rm -rf "${app:?}/tools" "${app:?}/extension"
    rm -f "$prefix/bin/bloodshot" "$desktop" "$icon" "$app/bloodshot" "$app/bloodshot-recorder" "$app/lib/libwgpu_native.so"
    rmdir "$app/lib" "$app" 2>/dev/null || true
    echo "Removed bloodshot. Your pictures and settings are still there."
    echo "If you installed the shortcuts, remove them in Settings > Keyboard."
    echo "If you installed the GNOME extension, remove it: ./tools/extension.sh remove"
    exit 0
fi

if [ "${1:-}" = "recorder" ] && [ ! -x "$app/bloodshot" ]; then
    echo "install.sh: the recorder needs the core. Run: ./install.sh core" >&2; exit 1
fi
# A build without changes takes about one second.
./build.sh "$@"
put() {
    install -Dm755 "build/$1" "$app/$1.new"
    mv -f "$app/$1.new" "$app/$1"
}
# The extension and its installer. `bloodshot extension install` uses them.
install -Dm755 tools/extension.sh "$app/tools/extension.sh"
rm -rf "${app:?}/extension"
cp -R extension "$app/extension"
case "${1:-all}" in
    recorder)
        put bloodshot-recorder
        echo "Installed the recorder. Add its shortcut: bloodshot hotkeys install"
        exit 0 ;;
    core) put bloodshot ;;
    all) put bloodshot; put bloodshot-recorder ;;
esac
install -Dm755 build/lib/libwgpu_native.so "$app/lib/libwgpu_native.so"
mkdir -p "$prefix/bin"
ln -sf "$app/bloodshot" "$prefix/bin/bloodshot"
install -Dm644 data/bloodshot.svg "$icon"
mkdir -p "$(dirname "$desktop")"
sed "s|^Exec=bloodshot|Exec=\"$prefix/bin/bloodshot\"|" data/bloodshot.desktop > "$desktop"

echo "Installed $prefix/bin/bloodshot"
case ":$PATH:" in *":$prefix/bin:"*) ;; *) echo "Add $prefix/bin to your PATH." ;; esac
for t in wl-copy tesseract ffmpeg gst-launch-1.0 curl; do
    command -v "$t" >/dev/null || echo "Optional program not found: $t"
done
echo "Add the shortcuts: bloodshot hotkeys install"
echo "Add the GNOME extension, for an editable pointer and a menu in the top bar: bloodshot extension install"
