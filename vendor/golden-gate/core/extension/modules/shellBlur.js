// Golden Gate GNOME - Liquid Glass blur for the whole Shell surface set.
//
// GNOME Shell 48 exposes one backdrop-blur primitive: Shell.BlurEffect in
// BACKGROUND mode. This module applies it to the Shell surfaces that are not
// already covered by the Topbar and Dock modules:
//   - panel (only when the topbar blur is not active)
//   - GG dock (only when the dock blur is not active)
//   - popup menus / quick settings / calendar / notifications
//   - overview
//   - modal dialogs and on-screen displays
//
// Everything is reversible: every named effect is removed and every signal is
// disconnected in disable(). GNOME 48 actors are resolved defensively:
// Main.layoutManager.modalDialogGroup is public, OSD windows are discovered by
// style class, and the overview uses Main.overview._overview with a public
// overviewGroup fallback.

import Shell from 'gi://Shell';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const EFFECT_NAME = 'gg-shell-blur';

const SETTINGS_KEYS = [
    'shell-blur-radius',
    'shell-blur-brightness',
    'shell-blur-panel',
    'shell-blur-dock',
    'shell-blur-popups',
    'shell-blur-overview',
    'shell-blur-dialogs',
];

const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

function hasStyle(actor, name) {
    if (!actor)
        return false;
    try {
        if (typeof actor.has_style_class_name === 'function')
            return actor.has_style_class_name(name);
    } catch (_e) {}
    try {
        return String(actor.style_class ?? '').split(/\s+/).includes(name);
    } catch (_e) {
        return false;
    }
}

function hasDescendantStyle(actor, name) {
    if (!actor?.get_children)
        return false;
    for (const child of actor.get_children()) {
        if (hasStyle(child, name) || hasDescendantStyle(child, name))
            return true;
    }
    return false;
}

export class GGShellBlurModule {
    constructor(core) {
        this.id = 'shell-blur';
        this.name = 'GG Shell Blur';
        this._core = core;
        this._logger = core?.logger ?? null;
        this._settings = core?.settings ?? null;
        this._enabled = false;

        this._effects = new Map();       // Clutter.Actor -> Shell.BlurEffect
        this._signals = [];              // {obj, id}
        this._settingsIds = [];
    }

    // ------------------------------------------------------------- lifecycle
    enable() {
        if (this._enabled)
            return;
        this._settings = this._core?.settings ?? this._settings;
        if (!this._settings) {
            this._logger?.warn('Shell blur module: GSettings unavailable');
            return;
        }

        this._enabled = true;
        this._connectSettings();
        this._connectActors();
        this._refresh();
        this._logger?.info(
            `Shell blur module enabled (radius=${this._radius()}, brightness=${this._brightness().toFixed(2)})`);
    }

    disable() {
        if (!this._enabled)
            return;
        this._enabled = false;

        this._disconnectSettings();
        this._disconnectSignals();
        this._removeAllEffects();
        this._logger?.info('Shell blur module disabled');
    }

    // --------------------------------------------------------------- settings
    _getInt(key, fallback) {
        try {
            return this._settings.get_int(key);
        } catch (_e) {
            return fallback;
        }
    }

    _getDouble(key, fallback) {
        try {
            return this._settings.get_double(key);
        } catch (_e) {
            return fallback;
        }
    }

    _getBool(key, fallback) {
        try {
            return this._settings.get_boolean(key);
        } catch (_e) {
            return fallback;
        }
    }

    _radius() {
        return clamp(this._getInt('shell-blur-radius', 20), 0, 100);
    }

    _brightness() {
        return clamp(this._getDouble('shell-blur-brightness', 1.0), 0, 1);
    }

    _connectSettings() {
        for (const key of SETTINGS_KEYS) {
            try {
                this._settingsIds.push(this._settings.connect(
                    `changed::${key}`, () => this._onSettingsChanged(key)));
            } catch (e) {
                this._logger?.warn(`Shell blur: cannot watch ${key}: ${e}`);
            }
        }
    }

    _disconnectSettings() {
        for (const id of this._settingsIds) {
            try {
                this._settings.disconnect(id);
            } catch (_e) {}
        }
        this._settingsIds = [];
    }

    _onSettingsChanged(key) {
        if (!this._enabled)
            return;
        if (key === 'shell-blur-radius' || key === 'shell-blur-brightness')
            this._updateAllEffects();
        else
            this._refresh();
    }

    // ----------------------------------------------------------------- actors
    _connectActors() {
        // Popups and OSD windows are added directly to Main.uiGroup.
        this._watchActorAdded(Main.uiGroup);
        // Modal dialogs are children of the public modalDialogGroup.
        this._watchActorAdded(Main.layoutManager?.modalDialogGroup);
    }

    _watchActorAdded(group) {
        if (!group || typeof group.connect !== 'function')
            return;
        try {
            this._signals.push({
                obj: group,
                id: group.connect('actor-added', (_group, actor) => this._onActorAdded(actor)),
            });
        } catch (e) {
            this._logger?.warn(`Shell blur: actor-added unavailable: ${e}`);
        }
    }

    _disconnectSignals() {
        for (const {obj, id} of this._signals) {
            try {
                obj.disconnect(id);
            } catch (_e) {}
        }
        this._signals = [];
    }

    _onActorAdded(actor) {
        if (!this._enabled || this._radius() <= 0)
            return;
        this._scanSurfaces(actor);
    }

    _scanSurfaces(actor) {
        if (!actor)
            return;
        if (this._getBool('shell-blur-popups', true) && this._isPopupSurface(actor))
            this._apply(actor);
        if (this._getBool('shell-blur-dialogs', true) &&
            (this._isDialogSurface(actor) || this._isOsdSurface(actor)))
            this._apply(actor);
        if (!actor.get_children)
            return;
        for (const child of actor.get_children())
            this._scanSurfaces(child);
    }

    _isPopupSurface(actor) {
        if (hasStyle(actor, 'popup-menu-content'))
            return true;
        // Some popups only expose the outer menu actor. Avoid stacking two
        // blurs when the content actor is present.
        return hasStyle(actor, 'popup-menu') &&
            !hasDescendantStyle(actor, 'popup-menu-content');
    }

    _isDialogSurface(actor) {
        return hasStyle(actor, 'modal-dialog');
    }

    _isOsdSurface(actor) {
        return hasStyle(actor, 'osd-window');
    }

    _findActor(root, className) {
        if (!root)
            return null;
        if (hasStyle(root, className))
            return root;
        if (!root.get_children)
            return null;
        for (const child of root.get_children()) {
            const found = this._findActor(child, className);
            if (found)
                return found;
        }
        return null;
    }

    // ----------------------------------------------------------------- refresh
    _refresh() {
        if (!this._enabled)
            return;

        this._removeAllEffects();
        if (this._radius() <= 0)
            return;

        if (this._getBool('shell-blur-panel', true))
            this._applyToPanel();
        if (this._getBool('shell-blur-dock', true))
            this._applyToDock();
        this._scanSurfaces(Main.uiGroup);
        if (this._getBool('shell-blur-overview', true))
            this._applyToOverview();
    }

    _applyToPanel() {
        const panel = Main.panel;
        if (!panel)
            return;
        // Topbar already owns the panel blur when it is enabled.
        if (panel.get_effect?.('gg-topbar-blur'))
            return;
        this._apply(panel);
    }

    _applyToDock() {
        const dock = this._findActor(Main.uiGroup, 'gg-dock');
        if (!dock)
            return;
        // Dock already owns its own backdrop blur.
        if (dock.get_effect?.('gg-dock-blur'))
            return;
        this._apply(dock);
    }

    _applyToOverview() {
        // _overview is private but stable across GNOME 45-48; the public
        // overviewGroup is used as a fallback on newer versions.
        const overview = Main.overview?._overview ?? Main.layoutManager?.overviewGroup;
        if (overview)
            this._apply(overview);
    }

    // ------------------------------------------------------------------ effect
    _apply(actor) {
        if (!actor || typeof actor.add_effect_with_name !== 'function')
            return;
        if (this._effects.has(actor)) {
            this._updateEffect(actor);
            return;
        }
        if (typeof actor.get_effect === 'function') {
            const existing = actor.get_effect(EFFECT_NAME);
            if (existing) {
                this._effects.set(actor, existing);
                this._updateEffect(actor);
                return;
            }
        }

        try {
            const effect = new Shell.BlurEffect({
                brightness: this._brightness(),
                mode: Shell.BlurMode?.BACKGROUND ?? 0,
            });
            if ('radius' in effect)
                effect.radius = this._radius();
            if ('sigma' in effect)
                effect.sigma = this._radius();
            actor.add_effect_with_name(EFFECT_NAME, effect);
            this._effects.set(actor, effect);

            try {
                const id = actor.connect('destroy', () => {
                    this._effects.delete(actor);
                    this._signals = this._signals.filter(s => s.obj !== actor);
                });
                this._signals.push({obj: actor, id});
            } catch (_e) {}
        } catch (e) {
            this._logger?.warn(`Shell blur unavailable for ${actor}: ${e}`);
        }
    }

    _updateEffect(actor) {
        const effect = this._effects.get(actor);
        if (!effect)
            return;
        try {
            effect.brightness = this._brightness();
            if ('radius' in effect)
                effect.radius = this._radius();
            if ('sigma' in effect)
                effect.sigma = this._radius();
        } catch (e) {
            this._logger?.warn(`Shell blur update failed: ${e}`);
        }
    }

    _updateAllEffects() {
        for (const actor of this._effects.keys())
            this._updateEffect(actor);
    }

    _removeEffect(actor) {
        try {
            if (typeof actor.remove_effect_by_name === 'function')
                actor.remove_effect_by_name(EFFECT_NAME);
        } catch (e) {
            this._logger?.warn(`Shell blur cleanup failed: ${e}`);
        }
        this._effects.delete(actor);
    }

    _removeAllEffects() {
        for (const actor of [...this._effects.keys()])
            this._removeEffect(actor);
    }
}
