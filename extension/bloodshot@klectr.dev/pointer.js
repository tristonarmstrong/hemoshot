// The pointer data of one recording: positions, shapes and button presses.
//
// Mutter gives the clicks on a window only to that window, so an event filter does not see them. But the idle monitor
// tells about each input event, and then the event is the "current" one. This code reads it only if it is a button
// press. So it has no key data, and it cannot stop or delay an event.
import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Gio from 'gi://Gio';
import Shell from 'gi://Shell';

Gio._promisify(Shell.Screenshot, 'composite_to_stream');

/** The shortest time between two samples: about one frame at 60 Hz. */
const STEP_US = 16000;
/** The shortest time between two shapes, for a pointer with an animation. */
const SHAPE_STEP_US = 50000;
/** The caller takes the data each second. With so much data, the caller does not work. */
const MOST_SAMPLES = 200000;
const MOST_SHAPES = 500;
/** One D-Bus message of the recorder has a limit of 1 MB, so a large batch goes out in parts. */
const PART_SAMPLES = 4000;
const PART_CLICKS = 1000;
const PART_PNG = 200000;
const MOST_PNG = 600000;

const round = n => Math.round(n * 100) / 100;

function emptyBatch() {
    return {at: [], x: [], y: [], on: [], shape: [], click_at: [], click_x: [], click_y: [], button: [], shapes: [], same: []};
}

export class PointerLog {
    constructor(target) {
        this._target = target;
        this._tracker = global.backend.get_cursor_tracker();
        this._batch = emptyBatch();
        this._idle = global.backend.get_core_idle_monitor();
        this._watch = 0;
        this._running = false;
        this._last = '';
        this._lastUs = 0;
        this._timer = 0;
        this._shape = 0;
        this._shapes = 0;
        this._shapeUs = 0;
        this._shapeTimer = 0;
        /** The checksum of each shape that the caller has. */
        this._known = new Map();
        this._pending = new Set();
    }

    start() {
        if (this._running)
            return;
        this._running = true;
        this._last = '';
        this._tracker.connectObject(
            'position-invalidated', () => this._moved(),
            'visibility-changed', () => this._moved(),
            'cursor-changed', () => this._newShape(), this);
        this._target.watch(this, () => this._moved());
        this._waitForInput();
        this._newShape();
        this._sample();
    }

    stop() {
        if (!this._running)
            return;
        this._running = false;
        this._tracker.disconnectObject(this);
        this._target.unwatch(this);
        this._idle.remove_watch(this._watch);
        for (const id of [this._timer, this._shapeTimer]) {
            if (id)
                GLib.source_remove(id);
        }
        this._timer = this._shapeTimer = 0;
    }

    /** The oldest data that the caller does not have. `more` says that the next call gives more at once. */
    async take() {
        // After the stop, wait for the shapes that are not complete.
        if (!this._running)
            await Promise.all(this._pending);
        const all = this._batch;
        const part = {};
        for (const key of ['at', 'x', 'y', 'on', 'shape'])
            part[key] = all[key].splice(0, PART_SAMPLES);
        for (const key of ['click_at', 'click_x', 'click_y', 'button'])
            part[key] = all[key].splice(0, PART_CLICKS);
        part.same = all.same.splice(0, PART_CLICKS);
        let size = 0, count = 0;
        while (count < all.shapes.length && (count === 0 || size + all.shapes[count].png.length <= PART_PNG))
            size += all.shapes[count++].png.length;
        part.shapes = all.shapes.splice(0, count);
        part.more = all.at.length + all.click_at.length + all.same.length + all.shapes.length > 0;
        return part;
    }

    _moved() {
        if (this._timer)
            return;
        // The signal comes before the tracker has the new place, so also the first sample waits for a moment.
        const wait = Math.max(this._lastUs + STEP_US - GLib.get_monotonic_time(), 1000);
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.ceil(wait / 1000), () => {
            this._timer = 0;
            this._sample();
            return GLib.SOURCE_REMOVE;
        });
    }

    /** The point inside the target, and if the recording shows it. */
    _place(px, py) {
        const [x, y, w, h] = this._target.rect();
        const inside = px >= x && py >= y && px < x + w && py < y + h && this._target.shows(px, py);
        return [round(Math.clamp(px - x, 0, w)), round(Math.clamp(py - y, 0, h)), inside];
    }

    _sample() {
        const now = GLib.get_monotonic_time();
        const [point] = this._tracker.get_pointer();
        const [x, y, inside] = this._place(point.x, point.y);
        const on = inside && this._shape !== 0 && this._tracker.get_pointer_visible();
        this._lastUs = now;
        const key = on ? `${x} ${y} ${this._shape}` : 'off';
        if (key === this._last || this._batch.at.length >= MOST_SAMPLES)
            return;
        this._last = key;
        const b = this._batch;
        b.at.push(now);
        b.x.push(x);
        b.y.push(y);
        b.on.push(on);
        b.shape.push(this._shape);
    }

    /** A watch ends when it tells about an event, so each event starts the next one. */
    _waitForInput() {
        this._watch = this._idle.add_user_active_watch(() => {
            const event = Clutter.get_current_event();
            if (event?.type() === Clutter.EventType.BUTTON_PRESS)
                this._click(event);
            this._waitForInput();
        });
    }

    _click(event) {
        const [px, py] = event.get_coords();
        const [x, y, inside] = this._place(px, py);
        if (!inside)
            return;
        const now = GLib.get_monotonic_time();
        const own = event.get_time_us();
        const b = this._batch;
        // Some devices give a time from another clock.
        b.click_at.push(own <= now && own > now - 200000 ? own : now);
        b.click_x.push(x);
        b.click_y.push(y);
        b.button.push(Math.min(event.get_button(), 255));
    }

    _newShape() {
        if (this._shapeTimer)
            return;
        const wait = this._shapeUs + SHAPE_STEP_US - GLib.get_monotonic_time();
        if (wait <= 0) {
            this._readShape();
            return;
        }
        this._shapeTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, Math.ceil(wait / 1000), () => {
            this._shapeTimer = 0;
            this._readShape();
            return GLib.SOURCE_REMOVE;
        });
    }

    _readShape() {
        this._shapeUs = GLib.get_monotonic_time();
        const texture = this._tracker.get_sprite();
        if (!texture) {
            this._shape = 0;
        } else if (this._shapes < MOST_SHAPES) {
            this._shape = ++this._shapes;
            const work = this._saveShape(this._shape, texture).catch(e => console.warn(`bloodshot: no pointer picture: ${e.message}`));
            this._pending.add(work);
            work.finally(() => this._pending.delete(work));
        }
        this._moved();
    }

    /** Give the caller the picture of a shape, or the id of an equal shape. */
    async _saveShape(id, texture) {
        const [hotX, hotY] = this._tracker.get_hot();
        const scale = this._tracker.get_scale();
        const stream = Gio.MemoryOutputStream.new_resizable();
        const pixels = await Shell.Screenshot.composite_to_stream(texture, 0, 0, -1, -1, 1, null, 0, 0, 1, stream);
        stream.close(null);
        const png = stream.steal_as_bytes();
        // The PNG has the time in it, so only the pixels tell if two shapes are equal.
        const sum = `${GLib.compute_checksum_for_bytes(GLib.ChecksumType.SHA256, pixels.read_pixel_bytes())} ${pixels.width} ${hotX} ${hotY} ${scale}`;
        const known = this._known.get(sum);
        if (known) {
            this._batch.same.push(id, known);
            return;
        }
        const png64 = GLib.base64_encode(png.toArray());
        if (png64.length > MOST_PNG)
            return;
        this._known.set(sum, id);
        this._batch.shapes.push({id, hot_x: hotX, hot_y: hotY, scale, png: png64});
    }
}
