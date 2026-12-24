#!/bin/sh
# Install hemoshot for this user: ./install.sh [core|recorder]. Without a name, it installs both parts.
# Remove it: ./install.sh --remove [recorder]
# It writes only below $PREFIX (default ~/.local). It does not need sudo.
set -eu
cd "$(dirname "$0")"
prefix=${PREFIX:-$HOME/.local}
app=$prefix/lib/hemoshot
desktop=$prefix/share/applications/hemoshot.desktop
icon=$prefix/share/icons/hicolor/scalable/apps/hemoshot.svg

if [ "${1:-}" = "--remove" ] && [ "${2:-}" = "recorder" ]; then
    rm -f "$app/hemoshot-recorder"
    echo "Removed the recorder. The other functions of hemoshot still work."
    exit 0
fi
if [ "${1:-}" = "--remove" ]; then
    rm -rf "${app:?}/tools" "${app:?}/extension"
    rm -f "$prefix/bin/hemoshot" "$desktop" "$icon" "$app/hemoshot" "$app/hemoshot-recorder" "$app/lib/libwgpu_native.so"
    rmdir "$app/lib" "$app" 2>/dev/null || true
    echo "Removed hemoshot. Your pictures and settings are still there."
    echo "If you installed the shortcuts, remove them in Settings > Keyboard."
    echo "If you installed the GNOME extension, remove it: ./tools/extension.sh remove"
    exit 0
fi

if [ "${1:-}" = "recorder" ] && [ ! -x "$app/hemoshot" ]; then
    echo "install.sh: the recorder needs the core. Run: ./install.sh core" >&2; exit 1
fi
# A build without changes takes about one second.
./build.sh "$@"
put() {
    install -Dm755 "build/$1" "$app/$1.new"
    mv -f "$app/$1.new" "$app/$1"
}
# The extension and its installer. `hemoshot extension install` uses them.
install -Dm755 tools/extension.sh "$app/tools/extension.sh"
rm -rf "${app:?}/extension"
cp -R extension "$app/extension"
case "${1:-all}" in
    recorder)
        put hemoshot-recorder
        echo "Installed the recorder. Add its shortcut: hemoshot hotkeys install"
        exit 0 ;;
    core) put hemoshot ;;
    all) put hemoshot; put hemoshot-recorder ;;
esac
install -Dm755 build/lib/libwgpu_native.so "$app/lib/libwgpu_native.so"
mkdir -p "$prefix/bin"
ln -sf "$app/hemoshot" "$prefix/bin/hemoshot"
install -Dm644 data/hemoshot.svg "$icon"
mkdir -p "$(dirname "$desktop")"
sed "s|^Exec=hemoshot|Exec=\"$prefix/bin/hemoshot\"|" data/hemoshot.desktop > "$desktop"

echo "Installed $prefix/bin/hemoshot"
case ":$PATH:" in *":$prefix/bin:"*) ;; *) echo "Add $prefix/bin to your PATH." ;; esac
for t in wl-copy tesseract ffmpeg gst-launch-1.0 curl; do
    command -v "$t" >/dev/null || echo "Optional program not found: $t"
done
echo "Add the shortcuts: hemoshot hotkeys install"
echo "Add the GNOME extension, for an editable pointer and a menu in the top bar: hemoshot extension install"
