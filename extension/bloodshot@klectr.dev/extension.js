// The shell part of bloodshot: pointer data for the recorder, and a menu in the top bar.
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {Menu} from './menu.js';
import {Service} from './service.js';

export default class BloodshotExtension extends Extension {
    enable() {
        this._menu = new Menu();
        Main.panel.addToStatusArea(this.uuid, this._menu);
        this._service = new Service((state, ms) => this._menu.show_state(state, ms));
    }

    disable() {
        this._service?.destroy();
        this._service = null;
        this._menu?.destroy();
        this._menu = null;
    }
}
