import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import {GGCore} from './core.js';

/**
 * Golden Gate GNOME - GG Core
 *
 * Extension entry point. GNOME Shell calls enable() when the extension is
 * activated and disable() when it is deactivated. All runtime objects must be
 * created in enable() and fully cleaned up in disable().
 */
export default class GoldenGateExtension extends Extension {
    enable() {
        this._core = new GGCore(this);
        this._core.enable();
    }

    disable() {
        if (this._core) {
            this._core.disable();
            this._core = null;
        }
    }
}
