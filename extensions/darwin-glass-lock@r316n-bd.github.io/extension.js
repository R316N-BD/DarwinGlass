import Clutter from 'gi://Clutter';
import St from 'gi://St';

import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';
import {UnlockDialog} from 'resource:///org/gnome/shell/ui/unlockDialog.js';

export default class DarwinGlassLock extends Extension {
    enable() {
        if (typeof UnlockDialog.prototype._createBackground !== 'function')
            return;

        const overlays = this._overlays = new Set();
        this._injections = new InjectionManager();
        this._injections.overrideMethod(UnlockDialog.prototype, '_createBackground',
            original => function (...args) {
                const previous = this._backgroundGroup?.get_last_child();
                const result = original.apply(this, args);
                const background = this._backgroundGroup?.get_last_child();
                if (!background || background === previous)
                    return result;

                // Keep the wallpaper in the background group, behind GNOME's prompts.
                const overlay = new St.Widget({style_class: 'darwin-lock-wallpaper'});
                overlay.add_constraint(new Clutter.BindConstraint({
                    source: background,
                    coordinate: Clutter.BindCoordinate.ALL,
                }));
                this._backgroundGroup.add_child(overlay);
                overlays.add(overlay);
                overlay.connect('destroy', () => overlays.delete(overlay));
                return result;
            });
    }

    disable() {
        this._injections?.clear();
        this._injections = null;
        for (const overlay of this._overlays ?? [])
            overlay.destroy();
        this._overlays = null;
    }
}
