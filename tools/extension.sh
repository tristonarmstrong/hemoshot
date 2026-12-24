#!/bin/sh
# The GNOME Shell extension of bloodshot, for this user: tools/extension.sh install|remove|status
# It gives the pointer and the clicks to the recorder, and it shows a menu in the top bar while you record.
# GNOME finds a new extension, or a new version of it, only after the next login.
set -eu
uuid=bloodshot@klectr.dev
source=$(cd "$(dirname "$0")/.." && pwd)/extension/$uuid
folder=${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions
key="org.gnome.shell enabled-extensions"

fail() { echo "extension.sh: $*" >&2; exit 1; }
enabled() { gsettings get $key | grep -qF "'$uuid'"; }
# Whether the shell of this session runs the extension now.
running() {
    [ "$(busctl --user call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus NameHasOwner s dev.klectr.Bloodshot 2>/dev/null)" = "b true" ]
}
# The list stays as it is, except for our name.
enable() {
    enabled && return
    list=$(gsettings get $key)
    case $list in
        "@as []"|"[]") gsettings set $key "['$uuid']" ;;
        *"]") gsettings set $key "${list%]}, '$uuid']" ;;
        *) fail "cannot read the list of extensions" ;;
    esac
}
disable() {
    enabled || return 0
    gsettings set $key "$(gsettings get $key | sed "s/'$uuid', //; s/, '$uuid'//; s/\['$uuid'\]/[]/")"
}

command -v gsettings >/dev/null || fail "gsettings is not installed"
case "${1:-}" in
    install)
        command -v gnome-shell >/dev/null || fail "this extension needs GNOME Shell"
        version=$(gnome-shell --version | sed 's/[^0-9]*\([0-9]*\).*/\1/')
        grep '"shell-version"' "$source/metadata.json" | grep -qF "\"$version\"" || fail "the extension does not support GNOME Shell $version"
        mkdir -p "$folder"
        rm -rf "$folder/$uuid.new"
        cp -R "$source" "$folder/$uuid.new"
        rm -rf "${folder:?}/$uuid"
        mv "$folder/$uuid.new" "$folder/$uuid"
        enable
        [ "$(gsettings get org.gnome.shell disable-user-extensions)" = "false" ] || echo "Extensions are off for this user. Turn them on in the Extensions app."
        echo "Installed the extension. Log out and log in again to start it." ;;
    remove)
        disable
        rm -rf "${folder:?}/$uuid"
        echo "Removed the extension. Pointer data of old recordings stays." ;;
    status)
        if running; then echo "running"
        elif [ -d "$folder/$uuid" ] && enabled; then echo "installed, but not running: log out and log in again"
        elif [ -d "$folder/$uuid" ]; then echo "installed, but not enabled"
        else echo "not installed"; fi ;;
    *) echo "usage: tools/extension.sh install|remove|status" >&2; exit 2 ;;
esac
