// The menu in the top bar. Each item runs the bloodshot command line.
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import St from 'gi://St';

import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import * as Util from 'resource:///org/gnome/shell/misc/util.js';

const IDLE = [
    ['Capture area', 'camera-photo-symbolic', ['area']],
    ['Capture screen', 'video-display-symbolic', ['screen']],
    ['Record', 'media-record-symbolic', ['record']],
    null,
    ['Video editor', 'video-x-generic-symbolic', ['video']],
    ['History', 'document-open-recent-symbolic', ['history']],
    ['Settings', 'emblem-system-symbolic', ['settings']],
];

/** The program comes only from these places, never from a caller. */
function program() {
    const own = GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'bloodshot']);
    return GLib.file_test(own, GLib.FileTest.IS_EXECUTABLE) ? own : GLib.find_program_in_path('bloodshot') ?? 'bloodshot';
}

function clock(ms) {
    const s = Math.floor(ms / 1000);
    const two = n => String(n).padStart(2, '0');
    const head = s >= 3600 ? `${Math.floor(s / 3600)}:${two(Math.floor(s / 60) % 60)}` : `${Math.floor(s / 60)}`;
    return `${head}:${two(s % 60)}`;
}

export const Menu = GObject.registerClass(
class BloodshotMenu extends PanelMenu.Button {
    _init() {
        super._init(0.5, 'bloodshot');
        this._box = new St.BoxLayout({style_class: 'panel-status-menu-box'});
        this._icon = new St.Icon({style_class: 'system-status-icon'});
        this._time = new St.Label({style_class: 'bloodshot-time', y_align: Clutter.ActorAlign.CENTER});
        this._box.add_child(this._icon);
        this._box.add_child(this._time);
        this.add_child(this._box);
        this._state = 'idle';
        this._doneMs = 0;
        this._sinceUs = 0;
        this._timer = 0;
        this._watchSettings();
        this._draw();
    }

    /** The settings file of the app has the choice to show the menu all the time. */
    _watchSettings() {
        this._settings = Gio.File.new_for_path(GLib.build_filenamev([GLib.get_user_config_dir(), 'bloodshot', 'settings.json']));
        this._readSettings();
        try {
            this._monitor = this._settings.monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, null);
            this._monitor.connect('changed', () => {
                this._readSettings();
                this._draw();
            });
        } catch (e) {
            console.warn(`bloodshot: cannot watch the settings: ${e.message}`);
        }
    }

    _readSettings() {
        try {
            const [, bytes] = this._settings.load_contents(null);
            this._always = JSON.parse(new TextDecoder().decode(bytes)).top_bar_menu === true;
        } catch {
            this._always = false;
        }
    }

    /** `ms` is the recorded time until now. */
    show_state(state, ms) {
        this._state = state;
        this._doneMs = ms;
        this._sinceUs = GLib.get_monotonic_time();
        this._draw();
    }

    _draw() {
        const running = this._state === 'recording';
        const active = running || this._state === 'paused';
        this.visible = active || this._always;
        this._icon.icon_name = running ? 'media-record-symbolic' : active ? 'media-playback-pause-symbolic' : 'camera-photo-symbolic';
        this._icon.style_class = `system-status-icon${running ? ' bloodshot-dot' : ''}`;
        this._time.visible = active;
        this._tick();
        this._setTimer(running);
        this.menu.removeAll();
        if (active)
            this._addControls();
        else
            this._addIdle();
    }

    _tick() {
        const more = this._state === 'recording' ? (GLib.get_monotonic_time() - this._sinceUs) / 1000 : 0;
        this._time.text = clock(this._doneMs + more);
    }

    _setTimer(on) {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = on ? GLib.timeout_add(GLib.PRIORITY_DEFAULT, 500, () => {
            this._tick();
            return GLib.SOURCE_CONTINUE;
        }) : 0;
    }

    _run(words) {
        Util.spawn([program(), ...words]);
    }

    _addIdle() {
        for (const item of IDLE) {
            if (item)
                this.menu.addAction(item[0], () => this._run(item[2]), item[1]);
            else
                this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        }
    }

    _addControls() {
        const paused = this._state === 'paused';
        this.menu.addAction(paused ? 'Resume' : 'Pause', () => this._run(['record', 'pause']),
            paused ? 'media-playback-start-symbolic' : 'media-playback-pause-symbolic');
        this.menu.addAction('Stop and save', () => this._run(['record', 'stop']), 'media-playback-stop-symbolic');
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        // These two delete the recording, so they need a second click.
        this._addSure('Restart', 'view-refresh-symbolic', 'Delete this recording and start again', 'restart');
        this._addSure('Discard', 'user-trash-symbolic', 'Delete this recording', 'discard');
    }

    _addSure(name, icon, sentence, word) {
        const item = new PopupMenu.PopupSubMenuMenuItem(name, true);
        item.icon.icon_name = icon;
        item.menu.addAction(sentence, () => this._run(['record', word]));
        this.menu.addMenuItem(item);
    }

    destroy() {
        this._setTimer(false);
        this._monitor?.cancel();
        this._monitor = null;
        super.destroy();
    }
});
