// The part of the desktop that a recording shows.
import Meta from 'gi://Meta';

/** A fixed part of the desktop, in the units of the compositor. */
class Place {
    constructor(x, y, w, h) {
        this._rect = [x, y, w, h];
    }

    rect() {
        return this._rect;
    }

    shows(_x, _y) {
        return true;
    }

    /** A fixed place never moves. */
    watch(_owner, _moved) {}

    unwatch(_owner) {}
}

/** A window. The recording follows it when it moves. */
class WindowPlace {
    constructor(window) {
        this._window = window;
        const f = window.get_frame_rect();
        this._last = [f.x, f.y, f.width, f.height];
    }

    /** The picture keeps the first size of the window. */
    rect() {
        if (this._window.get_compositor_private()) {
            const f = this._window.get_frame_rect();
            this._last = [f.x, f.y, this._last[2], this._last[3]];
        }
        return this._last;
    }

    /** The place of the pointer also changes when the window moves below it. */
    watch(owner, moved) {
        this._window.connectObject('position-changed', moved, owner);
    }

    unwatch(owner) {
        this._window.disconnectObject(owner);
    }

    /** False when another window is above this one at the point. */
    shows(x, y) {
        const actors = global.get_window_actors();
        for (let i = actors.length - 1; i >= 0; i--) {
            const w = actors[i].meta_window;
            if (!w || w.minimized || !w.showing_on_its_workspace())
                continue;
            const f = w.get_frame_rect();
            if (x < f.x || y < f.y || x >= f.x + f.width || y >= f.y + f.height)
                continue;
            return w === this._window || w.get_transient_for() === this._window;
        }
        return false;
    }
}

const KINDS = [Meta.WindowType.NORMAL, Meta.WindowType.DIALOG, Meta.WindowType.MODAL_DIALOG, Meta.WindowType.UTILITY];

/** The size that the recorder finds in the picture can be some pixels too small. */
const NEAR = 12;

/** How many pixels the size of a window differs from w x h. */
function difference(m, w, h) {
    const f = m.get_frame_rect();
    const scale = global.display.get_monitor_scale(m.get_monitor());
    // Mutter makes the picture of a window with a whole scale: 2 on a monitor with a scale of 1.25.
    return Math.min(...[Math.ceil(scale), scale, 1].map(k => Math.max(Math.abs(f.width * k - w), Math.abs(f.height * k - h))));
}

/**
 * The window that has the size w x h in pixels. The desktop does not tell which window it records, and all maximized
 * windows have one size. Then the window that the user used last is the best answer.
 */
function windowOfSize(w, h) {
    const near = global.get_window_actors().map(a => a.meta_window)
        .filter(m => m && !m.minimized && KINDS.includes(m.get_window_type()))
        .map(m => ({m, off: difference(m, w, h)})).filter(c => c.off <= NEAR);
    // A window with the exact size is better than one that is only near.
    const exact = near.filter(c => c.off <= 2);
    const found = (exact.length ? exact : near).map(c => c.m);
    // This list has the window that was used last at its start.
    return global.display.get_tab_list(Meta.TabList.NORMAL_ALL, null).find(m => found.includes(m)) ?? found[0] ?? null;
}

/** The target that the recorder asks for. Null when it is not certain. */
export function findTarget({kind, x, y, w, h}) {
    if (![w, h].every(n => Number.isFinite(n) && n > 0))
        return null;
    if (kind === 'place' && Number.isFinite(x) && Number.isFinite(y))
        return new Place(x, y, w, h);
    if (kind === 'window') {
        const found = windowOfSize(w, h);
        return found ? new WindowPlace(found) : null;
    }
    return null;
}
