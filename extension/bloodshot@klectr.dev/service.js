// The D-Bus object that the recorder calls. One caller has it at a time.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import {PointerLog} from './pointer.js';
import {findTarget} from './target.js';

const NAME = 'dev.klectr.Bloodshot';
const PATH = '/dev/klectr/Bloodshot';
const IFACE = `<node><interface name="dev.klectr.Bloodshot">
  <method name="Begin"><arg type="s" direction="in" name="target"/><arg type="s" direction="out" name="answer"/></method>
  <method name="State"><arg type="s" direction="in" name="state"/><arg type="t" direction="in" name="done_ms"/></method>
  <method name="Take"><arg type="s" direction="out" name="batch"/></method>
  <method name="End"/>
  <property name="Version" type="u" access="read"/>
</interface></node>`;
const STATES = ['waiting', 'recording', 'paused', 'saving'];
// Only these programs get data. A program outside a sandbox can still give itself such a name.
const PROGRAMS = ['bloodshot-recorder', 'bloodshot'];

/** The name of the program that owns a bus name. */
async function programOf(bus, sender) {
    const reply = await new Promise((resolve, reject) => {
        bus.call('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'GetConnectionUnixProcessID',
            new GLib.Variant('(s)', [sender]), new GLib.VariantType('(u)'), Gio.DBusCallFlags.NONE, 2000, null,
            (_, result) => {
                try {
                    resolve(bus.call_finish(result));
                } catch (e) {
                    reject(e);
                }
            });
    });
    const [pid] = reply.deepUnpack();
    // After an update, the file of a program that runs is "deleted".
    return GLib.path_get_basename(GLib.file_read_link(`/proc/${pid}/exe`).replace(/ \(deleted\)$/, ''));
}

export class Service {
    constructor(onState) {
        this.Version = 1;
        this._onState = onState;
        this._bus = Gio.DBus.session;
        this._object = Gio.DBusExportedObject.wrapJSObject(IFACE, this);
        this._object.export(this._bus, PATH);
        this._name = Gio.bus_own_name_on_connection(this._bus, NAME, Gio.BusNameOwnerFlags.NONE, null, null);
    }

    destroy() {
        this._drop();
        Gio.bus_unown_name(this._name);
        this._object.unexport();
        this._bus = null;
    }

    /** Forget the caller and its data. */
    _drop() {
        if (this._watch)
            Gio.bus_unwatch_name(this._watch);
        this._watch = 0;
        this._caller = null;
        this._log?.stop();
        this._log = null;
        this._onState('idle', 0);
    }

    /** Run a method, and answer the caller with its result or its error. */
    async _answer(invocation, work) {
        try {
            invocation.return_value(await work(invocation.get_sender()));
        } catch (e) {
            invocation.return_dbus_error(`${NAME}.Error`, `${e.message}`);
        }
    }

    _check(sender) {
        if (!this._caller || sender !== this._caller)
            throw new Error('call Begin first');
    }

    BeginAsync([text], invocation) {
        this._answer(invocation, async sender => {
            const program = await programOf(this._bus, sender);
            if (!PROGRAMS.includes(program))
                throw new Error('this program has no access');
            if (this._caller && this._caller !== sender)
                throw new Error('another recording runs');
            this._drop();
            this._caller = sender;
            this._watch = Gio.bus_watch_name_on_connection(this._bus, sender, Gio.BusNameWatcherFlags.NONE, null, () => this._drop());
            const target = findTarget(JSON.parse(text));
            if (target)
                this._log = new PointerLog(target);
            const [, , w, h] = target?.rect() ?? [0, 0, 0, 0];
            return new GLib.Variant('(s)', [JSON.stringify({track: !!target, w, h})]);
        });
    }

    StateAsync([state, ms], invocation) {
        this._answer(invocation, async sender => {
            this._check(sender);
            if (!STATES.includes(state))
                throw new Error('unknown state');
            if (state === 'recording')
                this._log?.start();
            else
                this._log?.stop();
            this._onState(state, Number(ms));
            return null;
        });
    }

    TakeAsync(_, invocation) {
        this._answer(invocation, async sender => {
            this._check(sender);
            return new GLib.Variant('(s)', [JSON.stringify(await this._log?.take() ?? {})]);
        });
    }

    EndAsync(_, invocation) {
        this._answer(invocation, async sender => {
            this._check(sender);
            this._drop();
            return null;
        });
    }
}
