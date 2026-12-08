import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as AppFavorites from 'resource:///org/gnome/shell/ui/appFavorites.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

import {GGMinimizeEffects} from '../lib/minimizeEffects.js';
import {createWindowThumbnail} from '../lib/windowThumbnails.js';

export class GGDockModule {
    constructor(core) {
        this.id = 'dock';
        this.name = 'GG Dock';
        this._core = core;
        this._logger = core?.logger ?? null;
        this._enabled = false;
        this._container = null;
        this._box = null;
        this._signals = [];
        this._settingsIds = [];
        this._blurEffect = null;
        this._nativeDashTargets = [];
        this._dockRect = null;
        this._autohideHidden = false;
        this._dodgeHidden = false;
        this._timers = [];
        this._items = new Map();
        this._launching = new Map();
        this._minimizedItems = new Map();
        this._minimizedWindows = [];
        // Exact restore start points, captured before `unminimize()` destroys
        // the thumbnail. Consumed by GGMinimizeEffects via getTarget.
        this._restoreTargets = new Map();
        this._stackPopup = null;
        this._stackPopupCloseId = 0;
        this._trashMonitor = null;
        this._trashChangedId = 0;
        this._trashItems = 0;
        this._minimizeEffects = null;
        this._dashLabel = null;
        this._dashLabelHideId = 0;
        this._dashLabelShowId = 0;
        this._dashLabelAnchor = null;
        this._glassHover = false;
        this._effectiveIconSize = 42;
        this._appSystem = Shell.AppSystem.get_default();
        this._appFavorites = AppFavorites.getAppFavorites();
        this._tracker = Shell.WindowTracker.get_default();
    }

    enable() {
        if (this._enabled)
            return;

        // One block: the container holds the icon row as its only child, and
        // the glass is painted on that row itself (see _applyDynamicStyles).
        this._container = new St.Bin({
            name: 'gg-dock-container',
            style_class: 'gg-dock-container',
            reactive: false,
            can_focus: false,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.END,
            x_expand: true,
            y_expand: true,
        });

        this._box = new St.BoxLayout({
            style_class: 'gg-dock',
            vertical: false,
            reactive: true,
        });
        this._container.set_child(this._box);

        Main.layoutManager.addChrome(this._container, {
            affectsStruts: false,
            // Keep the dock in the shell input region and above fullscreen
            // windows. Autohide/dodge slide it off the edge themselves.
            affectsInputRegion: true,
            trackFullscreen: false,
        });

        this._connectSignals();
        this._connectSettings();
        this._rebuild();
        // Dynamic padding changes the box natural height, so apply styles
        // before _reposition() computes the bottom anchor.
        this._applyDynamicStyles();
        this._reposition();
        // The stylesheet can finish loading after enable(). Re-apply the same
        // settings-derived geometry once the first layout has settled, so the
        // dock looks identical on every login instead of drifting.
        const settleId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 800, () => {
            this._timers = this._timers.filter(t => t !== settleId);
            if (!this._enabled)
                return GLib.SOURCE_REMOVE;
            this._applyDynamicStyles();
            this._reposition();
            this._refreshStates();
            return GLib.SOURCE_REMOVE;
        });
        this._timers.push(settleId);
        this._applyBlur();
        this._animateIn();
        this._dashLabel = this._createDashLabel();

        this._minimizeEffects = new GGMinimizeEffects({
            settings: this._settings(),
            logger: this._logger,
            getTarget: win => this._getDockTargetForWindow(win),
        });
        this._minimizeEffects.enable();

        this._enabled = true;
        this._syncNativeDash();
        this._connectAutohide();
        this._syncDodge();
        this._logger?.info('Dock module enabled');
    }

    disable() {
        if (!this._enabled)
            return;

        this._minimizeEffects?.disable();
        this._minimizeEffects = null;
        this._glassHover = false;
        this._destroyDashLabel();
        this._disconnectSignals();
        this._disconnectSettings();
        this._stopAllLaunchAnimations();
        this._closeStackPopup();
        this._destroyTrashMonitor();
        this._clearTimers();
        this._removeBlur();
        this._restoreNativeDash();
        this._items.clear();
        this._minimizedItems.clear();
        this._restoreTargets.clear();
        if (this._box)
            this._clearDynamicStyles();
        if (this._container) {
            Main.layoutManager.removeChrome(this._container);
            this._container.destroy();
            this._container = null;
        }
        this._box = null;
        this._enabled = false;
        this._logger?.info('Dock module disabled');
    }

    _connectSignals() {
        this._connect(this._appFavorites, 'changed', () => this._rebuild());
        this._connect(this._appSystem, 'installed-changed', () => this._rebuild());
        this._connect(this._appSystem, 'app-state-changed', () => {
            this._refreshStates();
            this._syncRunningApps();
        });
        this._connect(this._tracker, 'tracked-windows-changed', () => { this._refreshStates(); this._syncDodge(); this._maybeRebuildRightSection(); });
        this._connect(global.window_manager, 'switch-workspace', () => { this._refreshStates(); this._syncDodge(); this._maybeRebuildRightSection(); });
        this._connect(global.display, 'notify::focus-window', () => { this._refreshStates(); this._syncDodge(); });
        // Minimize/restore animation is owned by GGMinimizeEffects (see enable()).
        // The right section still needs to follow minimized windows.
        this._connect(global.window_manager, 'minimize', () =>
            this._maybeRebuildRightSection());
        this._connect(global.window_manager, 'unminimize', () =>
            this._maybeRebuildRightSection());
        this._connect(Main.layoutManager, 'monitors-changed', () => this._reposition());
    }

    _connect(obj, signal, cb) {
        if (!obj)
            return;
        const id = obj.connect(signal, cb);
        this._signals.push({obj, id});
    }

    _disconnectSignals() {
        for (const {obj, id} of this._signals) {
            try { obj.disconnect(id); } catch (_e) {}
        }
        this._signals = [];
    }

    _clearTimers() {
        for (const id of this._timers) {
            try { GLib.source_remove(id); } catch (_e) {}
        }
        this._timers = [];
    }

    _settings() {
        return this._core?.settings ?? this._core?._settings ?? null;
    }

    _connectSettings() {
        const settings = this._settings();
        if (!settings)
            return;
        for (const key of ['dock-blur-sigma', 'dock-opacity', 'dock-radius', 'dock-brightness', 'dock-spacing',
            'dock-padding', 'dock-autohide', 'dock-autohide-speed', 'dock-liquid-glass',
            'dock-liquid-glass-color', 'dock-liquid-glass-alpha', 'dock-liquid-glass-highlight',
            'dock-liquid-glass-bounce', 'dock-button-radius']) {
            try {
                const id = settings.connect(`changed::${key}`, () => this._onSettingsChanged());
                this._settingsIds.push(id);
            } catch (_e) {}
        }
        for (const key of ['dock-icon-size', 'dock-position', 'dock-show-trash', 'dock-show-minimized-windows', 'dock-minimize-to-app-icon', 'dock-stack-folders', 'dock-stack-display']) {
            try {
                const id = settings.connect(`changed::${key}`, () => {
                    this._rebuild();
                    this._applyDynamicStyles();
                    this._reposition();
                    this._refreshStates();
                });
                this._settingsIds.push(id);
            } catch (_e) {}
        }
        for (const key of ['dock-running-indicator', 'dock-indicator-style']) {
            try {
                const id = settings.connect(`changed::${key}`, () => this._refreshStates());
                this._settingsIds.push(id);
            } catch (_e) {}
        }
        try {
            const id = settings.connect('changed::dock-edge-margin', () => this._reposition());
            this._settingsIds.push(id);
        } catch (_e) {}
        try {
            const id = settings.connect('changed::hide-native-dash', () => this._syncNativeDash());
            this._settingsIds.push(id);
        } catch (_e) {}
        try {
            const id = settings.connect('changed::dock-dodge', () => this._syncDodge());
            this._settingsIds.push(id);
        } catch (_e) {}
        // The effect mode is read live by GGMinimizeEffects: switching
        // genie/scale takes effect on the very next minimize, no relogin.
        try {
            const id = settings.connect('changed::dock-minimize-effect', () => {
                this._logger?.info(`Minimize effect set to ${settings.get_string('dock-minimize-effect')}`);
            });
            this._settingsIds.push(id);
        } catch (_e) {}
    }

    _disconnectSettings() {
        const settings = this._settings();
        if (settings) {
            for (const id of this._settingsIds) {
                try { settings.disconnect(id); } catch (_e) {}
            }
        }
        this._settingsIds = [];
    }

    _onSettingsChanged() {
        if (!this._enabled)
            return;
        this._applyBlur();
        this._applyDynamicStyles();
        this._reposition();
        this._syncAutohide();
    }

    _getInt(key, fallback) {
        try {
            return this._settings()?.get_int(key) ?? fallback;
        } catch (_e) {
            return fallback;
        }
    }

    _getDouble(key, fallback) {
        try {
            return this._settings()?.get_double(key) ?? fallback;
        } catch (_e) {
            return fallback;
        }
    }

    _getString(key, fallback) {
        try {
            return this._settings()?.get_string(key) ?? fallback;
        } catch (_e) {
            return fallback;
        }
    }

    _getBool(key, fallback) {
        try {
            return this._settings()?.get_boolean(key) ?? fallback;
        } catch (_e) {
            return fallback;
        }
    }

    _getStrv(key, fallback = []) {
        try {
            return this._settings()?.get_strv(key) ?? fallback;
        } catch (_e) {
            return fallback;
        }
    }

    _liquidGlassEnabled() {
        return this._getBool('dock-liquid-glass', true);
    }

    _glassRgb() {
        const hex = (this._getString('dock-liquid-glass-color', '#ffffff') || '').trim();
        const match = /^#?([0-9a-f]{6})$/i.exec(hex);
        if (!match)
            return [255, 255, 255];
        const n = parseInt(match[1], 16);
        return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
    }

    // Hover must not brighten the glass: with the default white tint that
    // looked like a white layer appearing behind the icons. The pointer only
    // drives the per-icon magnification now.
    _glassAlpha(_hover = false) {
        return Math.max(0, Math.min(1, this._getDouble('dock-liquid-glass-alpha', 0.50)));
    }

    _glassHighlight(_hover = false) {
        return Math.max(0, Math.min(1,
            this._getDouble('dock-liquid-glass-highlight', 0.65)));
    }

    /** Stable dock height derived from the settings that drive the CSS.
     *  icon + .gg-dock-item padding (6+2) + indicator (6) +
     *  .gg-dock-item-inner spacing (4) + box padding (x2) +
     *  glass border (2, when enabled). */
    _expectedDockHeight() {
        const iconSize = this._effectiveIconSize ||
            Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39)));
        const padding = Math.max(0, Math.min(64, this._getInt('dock-padding', 1)));
        const border = this._liquidGlassEnabled() ? 2 : 0;
        return Math.max(24, Math.round(iconSize + 8 + 6 + 4 + padding * 2 + border));
    }

    /** Uniform height for every dock item. App buttons use icon + 6px top
     *  padding + 4px inner spacing + 6px indicator + 2px bottom padding;
     *  thumbnails are shorter but are centred inside this same slot. */
    _dockItemHeight() {
        const iconSize = this._effectiveIconSize ||
            Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39)));
        return Math.round(iconSize + 18);
    }

    /** Width fallback for the first layout pass, when St cannot report a
     *  reliable preferred width for the icon row yet. */
    _expectedDockWidth() {
        const iconSize = this._effectiveIconSize ||
            Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39)));
        const spacing = Math.max(0, Math.min(48, this._getInt('dock-spacing', 6)));
        const padding = Math.max(0, Math.min(64, this._getInt('dock-padding', 1)));
        const paddingX = padding === 0 ? 0 : Math.max(padding + 4, Math.round(padding * 1.8));
        const border = this._liquidGlassEnabled() ? 2 : 0;
        const count = Math.max(1, this._box?.get_children().length ?? 1);
        return Math.max(iconSize,
            Math.round(count * iconSize + (count - 1) * spacing + paddingX * 2 + border));
    }

    /** Finite natural size of the icon row, with settings-derived fallbacks. */
    _dockContentSize(vertical) {
        const finite = v => typeof v === 'number' && Number.isFinite(v);
        let width = 0;
        let height = 0;
        try {
            const w = this._box.get_preferred_width(-1);
            const h = this._box.get_preferred_height(-1);
            if (Array.isArray(w) && finite(w[1]))
                width = Math.round(w[1]);
            if (Array.isArray(h) && finite(h[1]))
                height = Math.round(h[1]);
        } catch (_e) {}
        if (width <= 0)
            width = vertical
                ? Math.max(24, Math.round(this._effectiveIconSize || 42))
                : this._expectedDockWidth();
        if (height <= 0)
            height = this._expectedDockHeight();
        return {width: Math.max(1, width), height: Math.max(1, height)};
    }

    _reposition() {
        if (!this._container || !this._box)
            return;
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor) {
            this._container.hide();
            return;
        }
        const pos = this._getString('dock-position', 'bottom');
        const margin = Math.max(0, Math.min(120, this._getInt('dock-edge-margin', 0)));
        const vertical = pos === 'left' || pos === 'right';
        const wasHidden = this._autohideHidden;
        this._box.vertical = vertical;

        // A stale entrance translation would keep the dock lifted off the
        // edge even with dock-edge-margin = 0.
        this._container.translation_x = 0;
        this._container.translation_y = 0;
        this._box.translation_x = 0;
        this._box.translation_y = 0;

        if (vertical) {
            const width = 140;
            const height = monitor.height - margin * 2;
            const x = pos === 'left'
                ? monitor.x + margin
                : monitor.x + monitor.width - width - margin;
            const y = monitor.y + margin;
            const xAlign = pos === 'left'
                ? Clutter.ActorAlign.START
                : Clutter.ActorAlign.END;
            const content = this._dockContentSize(true);
            this._container.x_align = xAlign;
            this._container.y_align = Clutter.ActorAlign.CENTER;
            this._box.x_align = xAlign;
            this._box.y_align = Clutter.ActorAlign.CENTER;
            this._box.x_expand = false;
            this._box.y_expand = false;
            this._box.x_fill = false;
            this._box.y_fill = false;
            // Natural width: the glass is painted on _box, so it must grow with
            // every child (separators, thumbnails, trash) instead of using a
            // cached estimate that can leave the last icons outside.
            this._box.set_size(-1, content.height);
            this._container.set_position(x, y);
            this._container.set_size(width, height);
            this._dockRect = {x, y, width, height, pos};
        } else {
            const width = monitor.width - margin * 2;
            const content = this._dockContentSize(false);
            // get_preferred_height() is unreliable at enable() time (CSS and
            // the first layout may not have happened yet: it returns 0 or
            // Infinity). Use the settings-derived height as a stable floor and
            // only grow for a genuinely larger, finite measured height.
            const height = Math.max(this._expectedDockHeight(),
                Math.min(140, content.height));
            const x = monitor.x + margin;
            const y = monitor.y + monitor.height - height - margin;
            this._container.x_align = Clutter.ActorAlign.CENTER;
            this._container.y_align = Clutter.ActorAlign.END;
            this._container.x_expand = true;
            this._container.y_expand = false;
            this._container.x_fill = true;
            this._container.y_fill = false;
            this._box.x_align = Clutter.ActorAlign.CENTER;
            this._box.y_align = Clutter.ActorAlign.END;
            this._box.x_expand = false;
            this._box.y_expand = false;
            this._box.x_fill = false;
            this._box.y_fill = false;
            // Let the BoxLayout compute its own width so the inline glass
            // covers the complete row, including the right-hand items.
            this._box.set_size(-1, height);
            this._container.set_position(x, y);
            this._container.set_size(width, height);
            this._dockRect = {x, y, width, height, pos};
        }
        // Keep a slid-away dock off-screen after a geometry refresh; otherwise
        // resetting the translation would make it flash back momentarily.
        if (wasHidden) {
            const off = this._dockSlideOffset();
            this._container.translation_x = off.x;
            this._container.translation_y = off.y;
        }
        this._container.show();
        this._container.opacity = 255;
        const r = this._dockRect;
        this._logger?.info(`Dock rect: pos=${r.pos} x=${r.x} y=${r.y} w=${r.width} h=${r.height} margin=${margin}`);
        this._syncAutohide();
    }

    _computeEffectiveIconSize(favCount, runningCount, vertical) {
        const base = Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39)));
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return base;

        const margin = Math.max(0, Math.min(120, this._getInt('dock-edge-margin', 0)));
        const padding = Math.max(0, Math.min(64, this._getInt('dock-padding', 10)));
        const spacing = Math.max(0, Math.min(48, this._getInt('dock-spacing', 6)));
        const folders = this._getStackFolders().length;
        const minimized = this._getBool('dock-show-minimized-windows', true) ? this._getMinimizedWindows().length : 0;
        const trash = this._getBool('dock-show-trash', true) ? 1 : 0;
        const rightCount = folders + minimized + trash;
        const separators = (favCount > 0 && runningCount > 0 ? 1 : 0) + ((favCount + runningCount > 0 && rightCount > 0) ? 1 : 0);
        const items = favCount + runningCount + rightCount;
        if (items <= 0)
            return base;

        const available = vertical
            ? (monitor.height - margin * 2 - padding * 2 - 24)
            : (monitor.width - margin * 2 - padding * 2 - 24);
        // Item horizontal padding is 0 (see .gg-dock-item); only the 1px
        // border on each side remains. The old +10 reserve shrank icons
        // even when dock-spacing was 0.
        const perItem = base + spacing + 2;
        const sepSpace = separators * (Math.max(12, Math.round(base * 0.3)) + spacing);
        const needed = items * perItem + sepSpace;
        if (needed <= available)
            return base;

        const ratio = available / needed;
        return Math.max(24, Math.min(base, Math.floor(base * ratio)));
    }

    _rebuild() {
        if (!this._box)
            return;
        this._stopAllLaunchAnimations();
        this._closeStackPopup();
        this._box.destroy_all_children();
        this._items.clear();
        this._minimizedItems.clear();
        this._minimizedWindows = this._getMinimizedWindows();

        const favs = this._appFavorites.getFavorites();
        const seen = new Set(favs.map(a => a.get_id()));
        const running = this._appSystem.get_running().filter(a => !seen.has(a.get_id()));
        const pos = this._getString('dock-position', 'bottom');
        const vertical = pos === 'left' || pos === 'right';
        this._effectiveIconSize = this._computeEffectiveIconSize(favs.length, running.length, vertical);

        for (const app of favs) {
            const {btn, indicator} = this._createAppButton(app);
            this._box.add_child(btn);
            this._items.set(app.get_id(), {app, btn, indicator});
        }

        if (favs.length > 0 && running.length > 0)
            this._box.add_child(this._createSeparator(vertical));

        for (const app of running) {
            const {btn, indicator} = this._createAppButton(app);
            this._box.add_child(btn);
            this._items.set(app.get_id(), {app, btn, indicator});
        }

        const rightItems = this._buildRightSection(vertical);
        if (rightItems.length > 0 && (favs.length > 0 || running.length > 0))
            this._box.add_child(this._createSeparator(vertical));
        for (const actor of rightItems)
            this._box.add_child(actor);

        // New buttons must inherit the transparent icon container styling too.
        this._applyButtonStyles();
        this._refreshStates();
    }

    _createSeparator(vertical) {
        const iconSize = (this._effectiveIconSize || Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39))));
        const thickness = Math.max(1, Math.round(iconSize * 0.04));
        const length = Math.max(20, Math.round(iconSize * 0.72));
        const margin = Math.max(2, Math.round(iconSize * 0.12));
        const sep = new St.Widget({
            style_class: 'gg-dock-separator',
            reactive: false,
            can_focus: false,
            y_align: vertical ? Clutter.ActorAlign.FILL : Clutter.ActorAlign.CENTER,
            x_align: vertical ? Clutter.ActorAlign.CENTER : Clutter.ActorAlign.FILL,
        });
        if (vertical) {
            sep.set_style(`width: ${length}px; height: ${thickness}px; margin: ${margin}px 0;`);
        } else {
            sep.set_style(`width: ${thickness}px; height: ${length}px; margin: 0 ${margin}px;`);
        }
        return sep;
    }

    _createIndicator() {
        return new St.BoxLayout({
            style_class: 'gg-dock-indicator',
            vertical: false,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
            reactive: false,
        });
    }

    _createAppButton(app) {
        const btn = new St.Button({
            style_class: 'gg-dock-item',
            reactive: true,
            can_focus: true,
            track_hover: true,
        });

        const iconSize = (this._effectiveIconSize || Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39))));
        const icon = app.create_icon_texture(iconSize);
        icon.style_class = 'gg-dock-icon';

        const indicator = this._createIndicator();
        const inner = new St.BoxLayout({
            vertical: true,
            x_align: Clutter.ActorAlign.CENTER,
            style_class: 'gg-dock-item-inner',
        });
        inner.add_child(icon);
        inner.add_child(indicator);

        // BinLayout lets a compact preview sit inside the icon button without
        // changing its preferred size (the preview is smaller than the icon).
        const wrapper = new Clutter.Actor({layout_manager: new Clutter.BinLayout()});
        wrapper.add_child(inner);
        btn.set_child(wrapper);

        btn.set_pivot_point(0.5, 1.0);
        btn.connect('notify::hover', () => {
            this._updateMagnification();
            if (!btn.hover) {
                this._hideDashLabel();
                return;
            }
            const name = app.get_name?.() ?? app.get_id?.() ?? '';
            const reduced = this._getMinimizedWindowsForApp(app);
            if (reduced.length > 0 && this._getBool('dock-minimize-to-app-icon', false))
                this._showDashLabel(btn, reduced, name, app);
            else
                this._showDashLabel(btn, [], name);
        });

        btn.connect('clicked', () => this._launchApp(app, btn));
        btn.connect('button-press-event', (_actor, event) => {
            if (event.get_button() === 3) {
                // Right click - for MVP, just activate/focus
                this._activateApp(app);
                return Clutter.EVENT_STOP;
            }
            return Clutter.EVENT_PROPAGATE;
        });

        return {btn, indicator};
    }

    /**
     * Refresh running/focused state without rebuilding the dock actors.
     * Every indicator style goes through the same state machine so dot, dots,
     * line and none all react identically to app activation.
     */
    _refreshStates() {
        for (const item of this._items.values()) {
            const appId = item.app?.get_id?.();
            if (appId && this._launching.has(appId) && item.app.get_n_windows() > 0)
                this._stopLaunchAnimation(appId);
            this._updateIndicator(item);
        }
    }

    _updateIndicator(item) {
        const {app, btn, indicator} = item;
        if (!btn || !indicator)
            return;

        const style = this._getString('dock-indicator-style', 'dot');
        const enabled = this._getBool('dock-running-indicator', true) && style !== 'none';
        const running = app.get_n_windows() > 0;
        const focused = this._tracker.focus_app === app;

        btn.remove_style_class_name('gg-dock-item-running');
        btn.remove_style_class_name('gg-dock-item-focused');
        if (running)
            btn.add_style_class_name('gg-dock-item-running');
        if (focused)
            btn.add_style_class_name('gg-dock-item-focused');

        indicator.destroy_all_children();
        indicator.style_class = `gg-dock-indicator gg-dock-indicator-${style}`;

        // Always keep one marker so icon geometry is identical for all styles.
        if (!enabled || !running) {
            const hidden = new St.Widget({style_class: 'gg-dock-dot'});
            hidden.opacity = 0;
            indicator.add_child(hidden);
            return;
        }

        const focusedClass = focused ? ' gg-dock-dot-focused' : '';
        if (style === 'dots') {
            const count = Math.min(4, Math.max(1, app.get_windows().length));
            for (let i = 0; i < count; i++) {
                indicator.add_child(new St.Widget({
                    style_class: `gg-dock-dot gg-dock-dot-running${focusedClass}`,
                }));
            }
            return;
        }

        const shapeClass = style === 'line' ? ' gg-dock-dot-line' : '';
        indicator.add_child(new St.Widget({
            style_class: `gg-dock-dot${shapeClass} gg-dock-dot-running${focusedClass}`,
        }));
    }

    _launchApp(app, btn) {
        if (!app || !this._enabled)
            return;

        const profile = this._getString('animation-profile', 'dynamic');
        const animate = this._getBool('dock-launch-animation', true) && profile !== 'none';
        const appId = app.get_id();

        if (!animate || !btn) {
            this._activateApp(app);
            return;
        }

        this._stopLaunchAnimation(appId);
        this._activateApp(app);
        if (app.get_n_windows() > 0)
            return;

        const dynamic = profile === 'dynamic';
        const bounce = Math.max(0, Math.min(15, this._getDouble('dock-launch-bounce', 6)));
        const height = Math.max(4, Math.round(bounce * (dynamic ? 2.2 : 1.4)));
        const period = dynamic ? 420 : 520;
        const upDur = Math.round(period * 0.45);
        const downDur = Math.round(period * 0.55);
        const state = {timerIds: [], stopped: false};
        this._launching.set(appId, state);

        const register = id => {
            state.timerIds.push(id);
            this._timers.push(id);
            return id;
        };
        const removeTimer = id => {
            this._timers = this._timers.filter(t => t !== id);
            state.timerIds = state.timerIds.filter(t => t !== id);
        };

        const finish = () => {
            if (state.stopped)
                return;
            state.stopped = true;
            try {
                btn.ease({
                    translation_y: 0,
                    scale_x: 1.0,
                    scale_y: 1.0,
                    duration: dynamic ? 160 : 120,
                    mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                });
            } catch (_e) {
                btn.translation_y = 0;
            }
            for (const id of state.timerIds) {
                try { GLib.source_remove(id); } catch (_e) {}
                this._timers = this._timers.filter(t => t !== id);
            }
            this._launching.delete(appId);
        };

        const step = () => {
            if (state.stopped || !this._enabled || !this._items.has(appId))
                return finish();
            if (app.get_n_windows() > 0)
                return finish();
            try {
                btn.ease({
                    translation_y: -height,
                    duration: upDur,
                    mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                });
            } catch (_e) {
                btn.translation_y = -height;
            }
            const downId = register(GLib.timeout_add(GLib.PRIORITY_DEFAULT, upDur, () => {
                removeTimer(downId);
                if (state.stopped || !this._enabled || !this._items.has(appId))
                    return GLib.SOURCE_REMOVE;
                if (app.get_n_windows() > 0) {
                    finish();
                    return GLib.SOURCE_REMOVE;
                }
                try {
                    btn.ease({
                        translation_y: 0,
                        duration: downDur,
                        mode: Clutter.AnimationMode.EASE_IN_QUAD,
                    });
                } catch (_e) {
                    btn.translation_y = 0;
                }
                const nextId = register(GLib.timeout_add(GLib.PRIORITY_DEFAULT, downDur, () => {
                    removeTimer(nextId);
                    step();
                    return GLib.SOURCE_REMOVE;
                }));
                return GLib.SOURCE_REMOVE;
            }));
        };

        step();
        const timeoutId = register(GLib.timeout_add(GLib.PRIORITY_DEFAULT, 10000, () => {
            removeTimer(timeoutId);
            finish();
            return GLib.SOURCE_REMOVE;
        }));
    }

    _stopLaunchAnimation(appId) {
        const state = this._launching.get(appId);
        if (!state)
            return;
        state.stopped = true;
        for (const id of state.timerIds) {
            try { GLib.source_remove(id); } catch (_e) {}
            this._timers = this._timers.filter(t => t !== id);
        }
        const item = this._items.get(appId);
        if (item?.btn) {
            try {
                item.btn.ease({
                    translation_y: 0,
                    scale_x: 1.0,
                    scale_y: 1.0,
                    duration: 120,
                    mode: Clutter.AnimationMode.EASE_OUT_QUAD,
                });
            } catch (_e) {
                item.btn.translation_y = 0;
            }
        }
        this._launching.delete(appId);
    }

    _stopAllLaunchAnimations() {
        for (const appId of [...this._launching.keys()])
            this._stopLaunchAnimation(appId);
        this._launching.clear();
    }

    _activateApp(app) {
        if (!app)
            return;
        const windows = app.get_windows();
        const focused = this._tracker.focus_app === app;
        if (focused && windows.length > 0) {
            // Simple toggle: minimize if focused (MVP behavior)
            windows[0].minimize();
            return;
        }
        if (windows.length > 0) {
            Main.activateWindow(windows[0]);
            return;
        }
        app.activate();
    }

    _applyBlur() {
        const target = this._box;
        if (!target)
            return;
        try {
            // Liquid glass uses the same backdrop blur primitive as the
            // source demo (blur(3px)); the user value can raise it further.
            const glass = this._liquidGlassEnabled();
            const configured = this._getInt('dock-blur-sigma', 24);
            const sigma = glass ? Math.max(3, configured) : configured;
            if (sigma <= 0) {
                this._removeBlur();
                return;
            }
            const brightness = glass ? 1.0 : this._getDouble('dock-brightness', 0.80);
            let effect = target.get_effect('gg-dock-blur');
            if (!effect) {
                effect = new Shell.BlurEffect({
                    brightness,
                    mode: Shell.BlurMode?.BACKGROUND ?? 0,
                });
                target.add_effect_with_name('gg-dock-blur', effect);
            }
            effect.brightness = brightness;
            if ('sigma' in effect)
                effect.sigma = sigma;
            if ('radius' in effect)
                effect.radius = sigma;
            this._blurEffect = effect;
        } catch (error) {
            this._blurEffect = null;
            this._logger?.warn(`Dock blur unavailable, CSS fallback: ${error}`);
        }
    }

    _removeBlur() {
        const target = this._box;
        if (!target) {
            this._blurEffect = null;
            return;
        }
        try {
            if (target.get_effect('gg-dock-blur'))
                target.remove_effect_by_name('gg-dock-blur');
        } catch (error) {
            this._logger?.warn(`Dock blur cleanup failed: ${error}`);
        } finally {
            this._blurEffect = null;
        }
    }

    /** St ignores some CSS shorthands, so use explicit fully-transparent
     *  rgba() values. Applied recursively so no descendant can paint a white
     *  square that the magnification would then scale up. */
    _transparentStyle() {
        return 'background-color: rgba(0,0,0,0); ' +
            'border: 0px solid rgba(0,0,0,0); ' +
            'box-shadow: none;';
    }

    _forceTransparent(actor) {
        if (!actor)
            return;
        // Running indicators must keep their painted dots: an inline
        // transparent background would override the CSS running/focused
        // colours and make every marker disappear.
        const keep = [
            'gg-dock-minimized-preview', 'gg-dock-minimized-badge',
            'gg-dock-indicator', 'gg-dock-indicator-dots',
            'gg-dock-dot', 'gg-dock-dot-line', 'gg-dock-separator',
        ];
        if (!keep.some(cls => actor.has_style_class_name?.(cls)))
            actor.set_style?.(this._transparentStyle());
        for (const child of actor.get_children?.() ?? [])
            this._forceTransparent(child);
    }

    /** Give every icon actor the same square box and centre it. A theme SVG
     *  with its own transparent padding can otherwise sit a few pixels high
     *  or low, which reads as a misaligned row (Musique / Thumbnails / T). */
    _alignButtonIcons(actor) {
        if (!actor)
            return;
        if (actor.has_style_class_name?.('gg-dock-minimized-preview') ||
            actor.has_style_class_name?.('gg-dock-minimized-badge'))
            return;
        if (actor.has_style_class_name?.('gg-dock-icon')) {
            const size = this._effectiveIconSize ||
                Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39)));
            actor.set_icon_size?.(size);
            actor.set_size?.(size, size);
            actor.x_align = Clutter.ActorAlign.CENTER;
            actor.y_align = Clutter.ActorAlign.CENTER;
        }
        for (const child of actor.get_children?.() ?? [])
            this._alignButtonIcons(child);
    }

    _applyButtonStyles() {
        if (!this._box)
            return;
        const radius = Math.max(0, Math.min(32, this._getInt('dock-button-radius', 14)));
        const itemHeight = this._dockItemHeight();
        for (const child of this._box.get_children()) {
            const isButton = ['gg-dock-item', 'gg-dock-trash', 'gg-stack-item']
                .some(cls => child?.has_style_class_name?.(cls));
            if (isButton) {
                // Children first: set_style() replaces the whole inline style.
                this._forceTransparent(child);
                child.set_style(
                    `border-radius: ${radius}px; ` + this._transparentStyle()
                );
                child.y_align = Clutter.ActorAlign.CENTER;
                child.y_expand = false;
                child.set_height(itemHeight);
                this._alignButtonIcons(child);
            }
        }
    }

    _applyDynamicStyles() {
        if (!this._box)
            return;
        this._applyButtonStyles();
        const opacity = Math.max(0, Math.min(1, this._getDouble('dock-opacity', 0.42)));
        const radius = Math.max(0, Math.min(64, this._getInt('dock-radius', 22)));
        const spacing = Math.max(0, Math.min(48, this._getInt('dock-spacing', 6)));
        const padding = Math.max(0, Math.min(64, this._getInt('dock-padding', 10)));
        const paddingY = padding;
        const paddingX = padding === 0 ? 0 : Math.max(padding + 4, Math.round(padding * 1.8));

        if (this._liquidGlassEnabled()) {
            // Adaptation of the supplied liquid-glass demos: user tint/alpha,
            // shader-style luminous edge and the two soft shadows.
            // St has no backdrop-filter/feDisplacementMap, so the backdrop
            // blur is provided by Shell.BlurEffect in _applyBlur().
            const [r, g, b] = this._glassRgb();
            const a = this._glassAlpha();
            const h = this._glassHighlight();
            // The user radius is authoritative: hovering must never reset it
            // to a hard-coded 40px default.
            const glassRadius = radius;
            const rgba = alpha => `rgba(${r},${g},${b},${Math.max(0, Math.min(1, alpha)).toFixed(2)})`;
            const transparent = a <= 0.01;
            this._box.set_style(
                `background-color: ${rgba(a)}; ` +
                `border-radius: ${glassRadius}px; ` +
                `border: 1px solid ${rgba(transparent ? 0 : h * 0.75)}; ` +
                `border-top: 1px solid ${rgba(transparent ? 0 : Math.min(1, h + 0.07))}; ` +
                `border-bottom: 1px solid ${rgba(transparent ? 0 : h * 0.4)}; ` +
                `box-shadow: ${transparent ? 'none' :
                    '0 6px 6px rgba(0,0,0,0.20), 0 0 20px rgba(0,0,0,0.10)'}; ` +
                `spacing: ${spacing}px; ` +
                `padding: ${paddingY}px ${paddingX}px;`
            );
            return;
        }

        this._box.set_style(
            `background-color: rgba(34, 30, 26, ${opacity.toFixed(2)}); ` +
            `border-radius: ${radius}px; ` +
            `spacing: ${spacing}px; ` +
            `padding: ${paddingY}px ${paddingX}px;`
        );
    }

    _clearDynamicStyles() {
        if (!this._box)
            return;
        try {
            this._box.set_style(null);
        } catch (_e) {}
    }

    _syncNativeDash() {
        if (!this._enabled || !this._getBool('hide-native-dash', true)) {
            this._restoreNativeDash();
            return;
        }
        if (this._nativeDashTargets.length === 0)
            this._hideNativeDash();
    }

    _hideNativeDash() {
        const overview = Main.overview;
        const candidates = [
            overview?.dash,
            overview?.dash?.actor,
            overview?._dash,
            overview?._dash?.actor,
            overview?.dashActor,
            overview?._dashActor,
            overview?._dashContainer,
        ].filter(Boolean);
        const seen = new Set();
        for (const actor of candidates) {
            if (seen.has(actor) || typeof actor.hide !== 'function')
                continue;
            seen.add(actor);
            try {
                this._nativeDashTargets.push({actor, visible: actor.visible});
                actor.hide();
            } catch (_e) {}
        }
    }

    _restoreNativeDash() {
        for (const {actor, visible} of this._nativeDashTargets) {
            try {
                if (visible && typeof actor.show === 'function')
                    actor.show();
            } catch (_e) {}
        }
        this._nativeDashTargets = [];
    }

    _connectAutohide() {
        // captured-event sees motion before a fullscreen window actor can
        // consume it, so the bottom-edge reveal stays reliable.
        this._connect(global.stage, 'captured-event', (_stage, event) => {
            if (event?.type?.() === Clutter.EventType.MOTION) {
                this._syncAutohide();
                this._updateMagnification();
                this._updateGlassHover();
            }
            return Clutter.EVENT_PROPAGATE;
        });
        this._connect(this._box, 'leave-event', () => {
            this._resetMagnification();
            this._updateGlassHover(true);
            return Clutter.EVENT_PROPAGATE;
        });
        // Windows can grow, shrink or move without any pointer motion (keyboard
        // resize, app-initiated layout). Poll their geometry so the dock still
        // slides away / resurfaces in those cases too.
        const pollId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 400, () => {
            if (!this._enabled)
                return GLib.SOURCE_REMOVE;
            this._syncAutohide();
            return GLib.SOURCE_CONTINUE;
        });
        this._timers.push(pollId);
        this._syncAutohide();
    }

    /** Spring response from the liquid-glass demo: the glass grows its
     *  radius/tint and gives a slight overshooting scale on pointer entry. */
    _updateGlassHover(forceOut = false) {
        if (!this._enabled || !this._box || !this._container ||
            !this._liquidGlassEnabled()) {
            return;
        }
        let inside = false;
        if (!forceOut) {
            const [px, py] = global.get_pointer();
            const [cx, cy] = this._container.get_transformed_position();
            const [cw, ch] = this._container.get_transformed_size();
            inside = [px, py, cx, cy, cw, ch].every(Number.isFinite) &&
                px >= cx && px <= cx + cw && py >= cy && py <= cy + ch;
        }
        if (inside === this._glassHover)
            return;
        // Never scale the whole box: it made the dock stretch and shifted the
        // left/right proportions while an app was hovered. Only the glass
        // tint/highlight reacts to the pointer.
        this._glassHover = inside;
        this._applyDynamicStyles();
    }

    _updateMagnification() {
        if (!this._enabled || !this._box || !this._container)
            return;

        const profile = this._getString('animation-profile', 'dynamic');
        const maxScale = Math.max(1.0, Math.min(2.5, this._getDouble('dock-magnification', 1.09)));
        if (profile === 'none' || maxScale <= 1.01) {
            this._resetMagnification();
            return;
        }

        const [px, py] = global.get_pointer();
        const [cx, cy] = this._container.get_transformed_position();
        const [cw, ch] = this._container.get_transformed_size();
        const inside = px >= cx && px <= cx + cw && py >= cy && py <= cy + ch;
        if (!inside) {
            this._resetMagnification();
            return;
        }

        const pos = this._getString('dock-position', 'bottom');
        const vertical = pos === 'left' || pos === 'right';
        const iconSize = (this._effectiveIconSize || Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39))));
        const range = iconSize * 2.2;
        const dynamic = profile === 'dynamic';
        const duration = dynamic ? 90 : 70;

        const buttons = this._box.get_children().filter(c => c?.has_style_class_name?.('gg-dock-item'));
        for (const btn of buttons) {
            const [bx, by] = btn.get_transformed_position();
            const [bw, bh] = btn.get_transformed_size();
            // A NaN transform (e.g. an ease interrupted mid-flight) must not
            // spread to scale_x/scale_y, otherwise every later target is NaN.
            if (![bx, by, bw, bh].every(Number.isFinite))
                continue;
            const center = vertical ? (by + bh / 2) : (bx + bw / 2);
            const pointer = vertical ? py : px;
            const dist = Math.abs(pointer - center);
            let scale = 1.0;
            if (dist < range) {
                const t = dist / range;
                const influence = Math.cos(t * Math.PI / 2);
                scale = 1 + (maxScale - 1) * influence * influence;
            }
            if (!Number.isFinite(scale))
                scale = 1.0;
            let launching = false;
            for (const [appId, item] of this._items.entries()) {
                if (item.btn === btn) {
                    launching = this._launching.has(appId);
                    break;
                }
            }
            const lift = (vertical || launching) ? undefined : -Math.round((scale - 1) * 10);
            // Direct updates during pointer tracking avoid stutter from overlapping eases.
            btn.scale_x = scale;
            btn.scale_y = scale;
            if (lift !== undefined)
                btn.translation_y = lift;
        }
    }

    _resetMagnification() {
        if (!this._box)
            return;
        const buttons = this._box.get_children().filter(c => c?.has_style_class_name?.('gg-dock-item'));
        for (const btn of buttons) {
            let launching = false;
            for (const [appId, item] of this._items.entries()) {
                if (item.btn === btn) {
                    launching = this._launching.has(appId);
                    break;
                }
            }
            const props = {
                scale_x: 1.0,
                scale_y: 1.0,
                duration: 120,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            };
            if (!launching)
                props.translation_y = 0;
            try {
                btn.ease(props);
            } catch (_e) {
                btn.scale_x = 1.0;
                btn.scale_y = 1.0;
                if (!launching)
                    btn.translation_y = 0;
            }
        }
    }

    _syncDodge() {
        if (!this._enabled) {
            this._dodgeHidden = false;
            return;
        }
        if (!this._getBool('dock-dodge', false)) {
            this._dodgeHidden = false;
            this._syncAutohide();
            return;
        }
        const windows = this._visibleAppWindows();
        this._dodgeHidden = windows.some(w => w.maximized_vertically || w.is_fullscreen?.());
        this._syncAutohide();
    }

    /** Offset that parks the dock completely outside the screen edge.
     *  The actor stays mapped: "hide" means slid below the screen, not hidden. */
    _dockSlideOffset() {
        const {width, height, pos} = this._dockRect ?? {};
        const margin = Math.max(0, Math.min(120, this._getInt('dock-edge-margin', 0)));
        const extra = 8;
        if (pos === 'bottom')
            return {x: 0, y: (height ?? 0) + margin + extra};
        if (pos === 'left')
            return {x: -((width ?? 0) + margin + extra), y: 0};
        if (pos === 'right')
            return {x: (width ?? 0) + margin + extra, y: 0};
        return {x: 0, y: 0};
    }

    /** All real app windows, not just the focused one or a browser:
     *  normal, dialog, modal dialog and utility windows all count. */
    _visibleAppWindows() {
        const appTypes = new Set([
            Meta.WindowType.NORMAL,
            Meta.WindowType.DIALOG,
            Meta.WindowType.MODAL_DIALOG,
            Meta.WindowType.UTILITY,
        ]);
        let actors = [];
        try { actors = global.get_window_actors?.() ?? []; } catch (_e) { return []; }
        return actors.map(a => a?.meta_window).filter(w =>
            w && !w.minimized && !w.is_hidden?.() &&
            appTypes.has(w.get_window_type?.()) &&
            (w.is_on_primary_monitor?.() ?? true));
    }

    /** Any application window that grows or moves close enough to meet the
     *  dock's screen strip makes the dock slide away. When the window is made
     *  small again (or moved away) the dock comes back automatically. */
    _windowsNeedAutohide() {
        const monitor = Main.layoutManager.primaryMonitor;
        const dock = this._dockRect;
        if (!monitor || !dock || monitor.width <= 0 || monitor.height <= 0)
            return false;

        let windows;
        try {
            windows = this._visibleAppWindows();
        } catch (_e) {
            return false;
        }
        const approach = 48;

        for (const w of windows) {
            const r = w.get_frame_rect?.();
            if (!r || r.width <= 0 || r.height <= 0)
                continue;
            const x1 = Math.max(monitor.x, r.x);
            const y1 = Math.max(monitor.y, r.y);
            const x2 = Math.min(monitor.x + monitor.width, r.x + r.width);
            const y2 = Math.min(monitor.y + monitor.height, r.y + r.height);
            if (x2 <= x1 || y2 <= y1)
                continue;

            if (dock.pos === 'bottom') {
                if (y2 >= dock.y - approach && x2 > dock.x && x1 < dock.x + dock.width)
                    return true;
            } else if (dock.pos === 'left') {
                if (x1 <= dock.x + dock.width + approach &&
                    y2 > dock.y && y1 < dock.y + dock.height)
                    return true;
            } else if (dock.pos === 'right') {
                if (x2 >= dock.x - approach &&
                    y2 > dock.y && y1 < dock.y + dock.height)
                    return true;
            }
        }
        return false;
    }

    _pointerNearDock(px, py) {
        const {x, y, width, pos} = this._dockRect;
        const threshold = pos === 'bottom' ? 48 : 24;
        const monitor = Main.layoutManager.primaryMonitor;
        // The stage spans the whole virtual screen (several monitors, or a
        // virtual size larger than the physical one). Motion that belongs to
        // another monitor must never reveal a dock anchored to this one.
        if (monitor &&
            (px < monitor.x || px > monitor.x + monitor.width ||
             py < monitor.y || py > monitor.y + monitor.height))
            return false;

        if (pos === 'bottom') {
            const bottom = monitor ? monitor.y + monitor.height : y + 58;
            // Reveal only at the exact bottom edge of the dock's own monitor.
            // The old `py >= y - 48` rule made the dock pop up while the
            // pointer was still ~100px above the edge, very visible over a
            // fullscreen window or on a neighbouring monitor.
            if (py >= bottom - 4)
                return true;
            // Stay up while the pointer is genuinely on the visible dock,
            // but never use this to reveal a dock that is already hidden.
            return !this._autohideHidden &&
                px >= x && px <= x + width && py >= y && py <= bottom;
        }
        if (pos === 'left')
            return px <= x + width + threshold;
        if (pos === 'right')
            return px >= x - threshold;
        return false;
    }

    _setDockHidden(hidden) {
        if (!this._container)
            return;
        const target = hidden ? this._dockSlideOffset() : {x: 0, y: 0};
        const unchanged = Math.abs(this._container.translation_x - target.x) < 1 &&
            Math.abs(this._container.translation_y - target.y) < 1 &&
            this._autohideHidden === hidden;
        if (unchanged)
            return;

        this._autohideHidden = hidden;
        const speed = Math.max(0.1, Math.min(2, this._getDouble('dock-autohide-speed', 0.5)));
        const duration = Math.round(180 / speed);
        // Never hide() or fade the actor: it slides off the edge and back.
        this._container.show();
        this._container.opacity = 255;
        try {
            this._container.ease({
                translation_x: target.x,
                translation_y: target.y,
                duration,
                mode: hidden
                    ? Clutter.AnimationMode.EASE_IN_QUAD
                    : Clutter.AnimationMode.EASE_OUT_QUAD,
            });
        } catch (_e) {
            this._container.translation_x = target.x;
            this._container.translation_y = target.y;
        }
    }

    _syncAutohide() {
        if (!this._enabled || !this._container || !this._dockRect)
            return;
        const [px, py] = global.get_pointer();
        const near = this._pointerNearDock(px, py);
        // Pointer in the trigger zone always makes the dock resurface, for
        // both autohide and dodge. Otherwise only slide away when a window
        // really occupies enough of the screen (or dodge requests it).
        const wanted = !near && (this._dodgeHidden ||
            (this._getBool('dock-autohide', false) && this._windowsNeedAutohide()));
        this._setDockHidden(wanted);
    }

    _maybeRebuildRightSection() {
        if (!this._enabled)
            return;
        if (!this._getBool('dock-show-minimized-windows', true))
            return;
        const minimized = this._getMinimizedWindows();
        const current = this._minimizedWindows ?? [];
        if (minimized.length !== current.length || minimized.some((w, i) => w !== current[i]))
            this._rebuild();
    }

    _syncRunningApps() {
        if (!this._enabled || !this._box)
            return;
        const favs = this._appFavorites.getFavorites();
        const seen = new Set(favs.map(a => a.get_id()));
        const running = this._appSystem.get_running().filter(a => !seen.has(a.get_id()));
        const expected = [...favs, ...running].map(a => a.get_id());
        const current = [...this._items.keys()];
        if (expected.length !== current.length || expected.some((id, i) => id !== current[i]))
            this._rebuild();
    }

    _buildRightSection(vertical) {
        const actors = [];
        const showMinimized = this._getBool('dock-show-minimized-windows', true);
        const showTrash = this._getBool('dock-show-trash', true);
        const folders = this._getStackFolders();

        for (const folder of folders)
            actors.push(this._createStackButton(folder, vertical));

        // Reduced windows sit after the stacks (e.g. Downloads) and before
        // the trash, each as its own compact thumbnail.
        if (showMinimized) {
            const minimized = this._getMinimizedWindows();
            for (const win of minimized)
                actors.push(this._createMinimizedButton(win, vertical));
        }

        if (showTrash)
            actors.push(this._createTrashButton(vertical));

        return actors;
    }

    _getMinimizedWindows() {
        const windows = [];
        try {
            const actors = global.get_window_actors?.() ?? [];
            for (const actor of actors) {
                const win = actor?.meta_window ?? actor?.get_meta_window?.();
                if (!win)
                    continue;
                if (!win.minimized)
                    continue;
                if (win.skip_taskbar)
                    continue;
                windows.push(win);
            }
        } catch (_e) {}
        return windows;
    }

    _createDockIconButton({icon, label, onClick, styleClass = ''}) {
        const btn = new St.Button({
            style_class: `gg-dock-item ${styleClass}`.trim(),
            reactive: true,
            can_focus: true,
            track_hover: true,
        });
        const iconSize = (this._effectiveIconSize || Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39))));
        if (icon) {
            icon.style_class = 'gg-dock-icon';
            icon.set_icon_size?.(iconSize);
        }
        const indicator = this._createIndicator();
        const hidden = new St.Widget({style_class: 'gg-dock-dot'});
        hidden.opacity = 0;
        indicator.add_child(hidden);
        const inner = new St.BoxLayout({
            vertical: true,
            x_align: Clutter.ActorAlign.CENTER,
            style_class: 'gg-dock-item-inner',
        });
        if (icon)
            inner.add_child(icon);
        inner.add_child(indicator);
        btn.set_child(inner);
        btn.set_pivot_point(0.5, 1.0);
        if (label)
            btn.tooltip_text = label;
        btn.connect('notify::hover', () => this._updateMagnification());
        btn.connect('clicked', () => onClick?.(btn));
        return btn;
    }

    _createMinimizedButton(metaWindow, _vertical) {
        const app = this._tracker.get_window_app(metaWindow);
        const iconSize = (this._effectiveIconSize || Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39))));
        const width = Math.max(30, Math.round(iconSize * 1.05));
        const height = Math.max(20, Math.round(iconSize * 0.62));

        let fallbackIcon = null;
        let badgeIcon = null;
        try {
            fallbackIcon = app ? app.create_icon_texture(Math.max(14, Math.round(height * 0.8))) : null;
            badgeIcon = app ? app.create_icon_texture(14) : null;
        } catch (_e) {}

        const preview = createWindowThumbnail(metaWindow, width, height, fallbackIcon, badgeIcon);
        preview.x_align = Clutter.ActorAlign.CENTER;
        preview.y_align = Clutter.ActorAlign.CENTER;
        const btn = new St.Button({
            style_class: 'gg-dock-item gg-dock-minimized',
            reactive: true,
            can_focus: true,
            track_hover: true,
        });
        btn.set_child(preview);
        btn.set_pivot_point(0.5, 1.0);

        const appName = app?.get_name?.() ?? '';
        const title = metaWindow.get_title?.() || appName || 'Window';
        const label = appName && appName !== title ? `${appName} — ${title}` : title;
        btn.tooltip_text = label;
        btn.connect('notify::hover', () => {
            this._updateMagnification();
            if (!btn.hover) {
                this._hideDashLabel();
                return;
            }
            // Several reduced windows of the same app: keep this one first,
            // then offer the others in the floating selector.
            const sameApp = this._getMinimizedWindowsForApp(app);
            const ordered = [metaWindow, ...sameApp.filter(w => w !== metaWindow)];
            this._showDashLabel(btn, ordered, label);
        });
        btn.connect('clicked', () => this._restoreWindow(metaWindow));

        this._minimizedItems.set(metaWindow, btn);
        return btn;
    }

    /** All currently minimized windows belonging to one application. */
    _getMinimizedWindowsForApp(app) {
        if (!app)
            return [];
        const id = app.get_id?.();
        return this._getMinimizedWindows().filter(win => {
            const wa = this._tracker.get_window_app(win);
            return wa?.get_id?.() === id;
        });
    }

    /** Restore a window and give it focus immediately; the reverse
     *  genie/scale animation is triggered by GGMinimizeEffects. */
    _restoreWindow(metaWindow) {
        if (!metaWindow)
            return;
        try {
            if (metaWindow.minimized) {
                // `unminimize` fires _maybeRebuildRightSection() BEFORE the
                // effect's handler, which destroys the clicked thumbnail.
                // Read its exact stage center now and keep it for the reverse
                // animation instead of falling back to a right-edge estimate.
                this._captureRestoreTarget(metaWindow);
                metaWindow.unminimize();
            }
            Main.activateWindow(metaWindow);
        } catch (e) {
            this._logger?.warn(`Restore failed: ${e}`);
        }
        this._hideDashLabel();
    }

    /** Remember the precise dock slot a minimized window is currently shown
     *  at, so its restore animation can start from that very thumbnail even
     *  after the right section has been rebuilt. */
    _captureRestoreTarget(metaWindow) {
        if (!metaWindow)
            return;
        this._restoreTargets.delete(metaWindow); // drop a stale prior restore
        const target = this._computeDockTargetForWindow(metaWindow);
        if (!target)
            return;
        this._restoreTargets.set(metaWindow, {
            ...target,
            until: Date.now() + 2000,
        });
        const id = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 2000, () => {
            this._timers = this._timers.filter(t => t !== id);
            this._restoreTargets.delete(metaWindow);
            return GLib.SOURCE_REMOVE;
        });
        this._timers.push(id);
    }

    /** Floating .dash-label capsule above the Dock. With several reduced
     *  windows it becomes a small clickable selector. */
    _createDashLabel() {
        const box = new St.BoxLayout({
            vertical: true,
            style_class: 'dash-label gg-dash-label',
            reactive: true,
            can_focus: false,
        });
        box.visible = false;
        box.connect('notify::hover', () => {
            if (box.hover) {
                if (this._dashLabelHideId) {
                    GLib.source_remove(this._dashLabelHideId);
                    this._dashLabelHideId = 0;
                }
            }
        });
        Main.layoutManager.addChrome(box);
        return box;
    }

    /** Debounced entry point. Magnification moves the button under the
     *  pointer and fires notify::hover repeatedly; rebuilding the capsule on
     *  every event made it flicker. */
    _showDashLabel(anchor, windows = [], fallbackText = '', app = null) {
        if (!this._dashLabel || !anchor)
            return;
        if (this._dashLabelAnchor === anchor && this._dashLabel.visible) {
            if (this._dashLabelHideId) {
                GLib.source_remove(this._dashLabelHideId);
                this._dashLabelHideId = 0;
            }
            return;
        }
        if (this._dashLabelShowId) {
            GLib.source_remove(this._dashLabelShowId);
            this._dashLabelShowId = 0;
        }
        this._dashLabelAnchor = anchor;
        this._dashLabelShowId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 120, () => {
            this._dashLabelShowId = 0;
            if (this._enabled && this._dashLabelAnchor === anchor)
                this._renderDashLabel(anchor, windows, fallbackText, app);
            return GLib.SOURCE_REMOVE;
        });
        this._timers.push(this._dashLabelShowId);
    }

    _renderDashLabel(anchor, windows, fallbackText, app) {
        const box = this._dashLabel;
        if (!box || !anchor || !this._enabled)
            return;
        if (this._dashLabelHideId) {
            GLib.source_remove(this._dashLabelHideId);
            this._dashLabelHideId = 0;
        }
        box.destroy_all_children();

        // macOS "minimize into application icon": hovering that icon reveals a
        // real preview of each reduced window, clickable to restore it. The
        // separate thumbnails stay in the right dock section as before.
        if (app && windows.length > 0 && this._getBool('dock-minimize-to-app-icon', false)) {
            for (const win of windows) {
                const row = new St.Button({
                    style_class: 'gg-dash-preview-row',
                    reactive: true,
                    can_focus: true,
                });
                const hbox = new St.BoxLayout({
                    vertical: false,
                    style_class: 'gg-dash-preview-box',
                });
                let icon = null;
                try { icon = app.create_icon_texture?.(24) ?? null; } catch (_e) {}
                hbox.add_child(createWindowThumbnail(win, 128, 72, icon));
                const title = win.get_title?.() || fallbackText || 'Window';
                hbox.add_child(new St.Label({
                    text: title.length > 28 ? `${title.slice(0, 27)}…` : title,
                    style_class: 'gg-dash-preview-label',
                }));
                row.set_child(hbox);
                row.connect('clicked', () => this._restoreWindow(win));
                box.add_child(row);
            }
        } else if (windows.length > 1) {
            for (const win of windows) {
                const row = new St.Button({
                    style_class: 'gg-dash-label-row',
                    reactive: true,
                    can_focus: true,
                });
                const text = win.get_title?.() || fallbackText || 'Window';
                row.set_child(new St.Label({text, style_class: 'gg-dash-label-text'}));
                row.connect('clicked', () => this._restoreWindow(win));
                box.add_child(row);
            }
        } else {
            const text = windows.length === 1
                ? (windows[0].get_title?.() || fallbackText)
                : fallbackText;
            box.add_child(new St.Label({text, style_class: 'gg-dash-label-text'}));
        }

        box.visible = true;
        box.opacity = 0;
        const [minW, natW] = box.get_preferred_width(-1);
        const [minH, natH] = box.get_preferred_height(-1);
        const w = Math.ceil(natW || minW);
        const h = Math.ceil(natH || minH);
        const [sx] = anchor.get_transformed_position();
        const aw = anchor.get_width();
        // Anchor just above the Dock, not above the magnified button's top:
        // a bottom-pivot scale lifts that top by ~20px, which pushed the
        // capsule too high. A fixed gap keeps it stable during zoom.
        const [dx, dy] = this._container.get_transformed_position();
        const y = Math.max(0, Math.round(dy - h - 4));
        const x = Math.max(0, Math.min(Math.round(sx + (aw - w) / 2), global.stage.width - w));
        box.set_position(x, y);
        box.ease({
            opacity: 255,
            duration: 140,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
    }

    _hideDashLabel(immediate = false) {
        const box = this._dashLabel;
        if (this._dashLabelShowId) {
            GLib.source_remove(this._dashLabelShowId);
            this._dashLabelShowId = 0;
        }
        this._dashLabelAnchor = null;
        if (!box || !box.visible)
            return;
        if (this._dashLabelHideId) {
            GLib.source_remove(this._dashLabelHideId);
            this._dashLabelHideId = 0;
        }
        const hide = () => {
            box.visible = false;
            box.destroy_all_children();
        };
        if (immediate) {
            box.opacity = 0;
            hide();
            return;
        }
        // Small grace period so the pointer can travel onto the selector.
        this._dashLabelHideId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 180, () => {
            this._dashLabelHideId = 0;
            box.ease({opacity: 0, duration: 120, onComplete: hide});
            return GLib.SOURCE_REMOVE;
        });
        this._timers.push(this._dashLabelHideId);
    }

    _destroyDashLabel() {
        if (this._dashLabelHideId) {
            GLib.source_remove(this._dashLabelHideId);
            this._dashLabelHideId = 0;
        }
        if (this._dashLabelShowId) {
            GLib.source_remove(this._dashLabelShowId);
            this._dashLabelShowId = 0;
        }
        this._dashLabelAnchor = null;
        if (!this._dashLabel)
            return;
        try {
            Main.layoutManager.removeChrome(this._dashLabel);
            this._dashLabel.destroy();
        } catch (_e) {}
        this._dashLabel = null;
    }

    _getStackFolders() {
        const values = this._getStrv('dock-stack-folders', ['Downloads']);
        const folders = [];
        for (const value of values) {
            const folder = this._resolveStackFolder(value);
            if (folder)
                folders.push(folder);
        }
        return folders;
    }

    _resolveStackFolder(value) {
        const raw = String(value || '').trim();
        if (!raw)
            return null;
        const special = {
            Downloads: GLib.UserDirectory.DIRECTORY_DOWNLOAD,
            Documents: GLib.UserDirectory.DIRECTORY_DOCUMENTS,
            Applications: null,
            Home: null,
        };
        let path = raw;
        let name = raw;
        let iconName = 'folder';
        if (raw in special) {
            name = raw;
            if (raw === 'Home') {
                path = GLib.get_home_dir();
                iconName = 'user-home';
            } else if (raw === 'Applications') {
                path = '/usr/share/applications';
                iconName = 'view-app-grid-symbolic';
            } else {
                path = GLib.get_user_special_dir(special[raw]) || GLib.get_home_dir();
                if (raw === 'Downloads')
                    iconName = 'folder-download';
                if (raw === 'Documents')
                    iconName = 'folder-documents';
            }
        } else {
            if (raw.startsWith('~'))
                path = GLib.get_home_dir() + raw.slice(1);
            name = GLib.path_get_basename(path);
        }
        return {name, path, iconName};
    }

    _stackBundledParts(folder) {
        const name = String(folder?.name || '');
        if (name === 'Downloads' || folder?.iconName === 'folder-download')
            return ['assets', 'icons', 'GoldenGate-Icons', 'scalable', 'places', 'folder-download.svg'];
        return ['assets', 'icons', 'GoldenGate-Icons', 'scalable', 'places', 'folder.svg'];
    }

    _createStackButton(folder, _vertical) {
        const iconSize = (this._effectiveIconSize || Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39))));
        const icon = this._createBundledOrThemeIcon({
            bundledParts: this._stackBundledParts(folder),
            iconName: folder.iconName || 'folder-symbolic',
            iconSize,
        });
        return this._createDockIconButton({
            icon,
            label: folder.name,
            styleClass: 'gg-dock-stack',
            onClick: btn => this._toggleStackPopup(folder, btn),
        });
    }

    _toggleStackPopup(folder, anchor) {
        if (this._stackPopup?._ggFolderPath === folder.path) {
            this._closeStackPopup();
            return;
        }
        this._openStackPopup(folder, anchor);
    }

    _closeStackPopup() {
        if (this._stackPopupCloseId) {
            try { global.stage.disconnect(this._stackPopupCloseId); } catch (_e) {}
            this._stackPopupCloseId = 0;
        }
        if (this._stackPopup) {
            try { this._stackPopup.destroy(); } catch (_e) {}
            this._stackPopup = null;
        }
    }

    _readStackItems(folder) {
        const items = [];
        try {
            const dir = Gio.File.new_for_path(folder.path);
            const enumerator = dir.enumerate_children(
                'standard::name,standard::display-name,standard::icon,standard::type',
                Gio.FileQueryInfoFlags.NONE,
                null
            );
            let info;
            while ((info = enumerator.next_file(null)) !== null) {
                const file = dir.get_child(info.get_name());
                items.push({
                    name: info.get_display_name() || info.get_name(),
                    icon: info.get_icon(),
                    file,
                });
                if (items.length >= 24)
                    break;
            }
            enumerator.close(null);
        } catch (_e) {}
        items.sort((a, b) => a.name.localeCompare(b.name));
        return items;
    }

    _openStackPopup(folder, anchor) {
        this._closeStackPopup();
        const mode = this._getString('dock-stack-display', 'fan');
        const items = this._readStackItems(folder);
        const popup = new St.BoxLayout({
            style_class: 'gg-stack-popup',
            vertical: true,
            reactive: true,
        });
        popup._ggFolderPath = folder.path;

        const title = new St.Label({text: folder.name, style_class: 'gg-stack-title'});
        popup.add_child(title);

        const content = this._createStackContent(items, mode);
        popup.add_child(content);

        Main.layoutManager.addChrome(popup, {affectsInputRegion: true, trackFullscreen: true});
        this._stackPopup = popup;
        this._positionStackPopup(anchor);
        popup.opacity = 0;
        try {
            popup.ease({opacity: 255, duration: 140, mode: Clutter.AnimationMode.EASE_OUT_QUAD});
        } catch (_e) {
            popup.opacity = 255;
        }

        this._stackPopupCloseId = global.stage.connect('button-press-event', (_stage, event) => {
            const [ex, ey] = event.get_coords();
            const [px, py] = popup.get_transformed_position();
            const [pw, ph] = popup.get_transformed_size();
            const [ax, ay] = anchor.get_transformed_position();
            const [aw, ah] = anchor.get_transformed_size();
            const inPopup = ex >= px && ex <= px + pw && ey >= py && ey <= py + ph;
            const inAnchor = ex >= ax && ex <= ax + aw && ey >= ay && ey <= ay + ah;
            if (!inPopup && !inAnchor)
                this._closeStackPopup();
            return Clutter.EVENT_PROPAGATE;
        });
    }

    _positionStackPopup(anchor) {
        const popup = this._stackPopup;
        if (!popup || !anchor)
            return;
        const [ax, ay] = anchor.get_transformed_position();
        const [aw, ah] = anchor.get_transformed_size();
        const monitor = Main.layoutManager.primaryMonitor;
        popup.set_position(0, 0);
        const [pw, ph] = popup.get_size();
        let x = Math.round(ax + aw / 2 - pw / 2);
        let y = Math.round(ay - ph - 12);
        if (monitor) {
            x = Math.max(monitor.x + 8, Math.min(x, monitor.x + monitor.width - pw - 8));
            y = Math.max(monitor.y + 8, Math.min(y, monitor.y + monitor.height - ph - 8));
        }
        popup.set_position(x, y);
    }

    _createStackContent(items, mode) {
        if (items.length === 0) {
            const empty = new St.Label({text: 'Empty', style_class: 'gg-stack-empty'});
            const box = new St.BoxLayout({vertical: true});
            box.add_child(empty);
            return box;
        }
        if (mode === 'list')
            return this._createStackList(items);
        if (mode === 'fan')
            return this._createStackFan(items);
        return this._createStackGrid(items);
    }

    _createStackGrid(items) {
        const grid = new St.Widget({layout_manager: new Clutter.GridLayout(), style_class: 'gg-stack-grid'});
        const layout = grid.layout_manager;
        layout.column_spacing = 8;
        layout.row_spacing = 8;
        const cols = 4;
        items.slice(0, 16).forEach((item, i) => {
            const btn = this._createStackItemButton(item, 40);
            layout.attach(btn, i % cols, Math.floor(i / cols), 1, 1);
        });
        return grid;
    }

    _createStackList(items) {
        const box = new St.BoxLayout({vertical: true, style_class: 'gg-stack-list'});
        for (const item of items.slice(0, 12)) {
            const row = new St.Button({style_class: 'gg-stack-list-item', reactive: true, can_focus: true});
            const inner = new St.BoxLayout({vertical: false, style_class: 'gg-stack-list-inner'});
            const icon = new St.Icon({gicon: item.icon, icon_size: 20});
            const label = new St.Label({text: item.name, y_align: Clutter.ActorAlign.CENTER});
            label.clutter_text?.set_ellipsize?.(3);
            inner.add_child(icon);
            inner.add_child(label);
            row.set_child(inner);
            row.connect('clicked', () => {
                try { Gio.AppInfo.launch_default_for_uri(item.file.get_uri(), null); } catch (_e) {}
                this._closeStackPopup();
            });
            box.add_child(row);
        }
        return box;
    }

    _createStackFan(items) {
        const fanItems = items.slice(0, 5);
        const box = new St.Widget({style_class: 'gg-stack-fan'});
        const width = 220;
        const height = 120;
        box.set_size(width, height);
        const mid = (fanItems.length - 1) / 2;
        fanItems.forEach((item, i) => {
            const btn = this._createStackItemButton(item, 36);
            const offset = i - mid;
            const x = Math.round(width / 2 + offset * 42 - 24);
            const y = Math.round(height - 52 - Math.abs(offset) * 10);
            btn.set_position(x, y);
            btn.set_pivot_point(0.5, 1.0);
            btn.rotation_angle_z = offset * 8;
            box.add_child(btn);
        });
        return box;
    }

    _createStackItemButton(item, iconSize) {
        const btn = new St.Button({style_class: 'gg-stack-item', reactive: true, can_focus: true});
        const box = new St.BoxLayout({vertical: true, x_align: Clutter.ActorAlign.CENTER, style_class: 'gg-stack-item-inner'});
        const icon = new St.Icon({gicon: item.icon, icon_size: iconSize});
        const label = new St.Label({text: item.name, style_class: 'gg-stack-item-label'});
        label.clutter_text?.set_ellipsize?.(3);
        label.clutter_text?.set_line_wrap?.(false);
        box.add_child(icon);
        box.add_child(label);
        btn.set_child(box);
        btn.connect('clicked', () => {
            try { Gio.AppInfo.launch_default_for_uri(item.file.get_uri(), null); } catch (_e) {}
            this._closeStackPopup();
        });
        return btn;
    }

    _trashIconSpec() {
        const full = this._trashItems > 0;
        return {
            bundledParts: ['assets', 'icons', 'GoldenGate-Icons', 'scalable', 'places', full ? 'user-trash-full.svg' : 'user-trash.svg'],
            iconName: full ? 'user-trash-full' : 'user-trash',
        };
    }

    _createTrashButton(_vertical) {
        this._setupTrashMonitor();
        const iconSize = (this._effectiveIconSize || Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39))));
        const spec = this._trashIconSpec();
        const icon = this._createBundledOrThemeIcon({...spec, iconSize});
        const btn = this._createDockIconButton({
            icon,
            label: 'Trash',
            styleClass: 'gg-dock-trash',
            onClick: () => {
                try { Gio.AppInfo.launch_default_for_uri('trash:///', null); } catch (_e) {}
            },
        });
        btn._ggTrashButton = true;
        btn._ggTrashIcon = icon;
        return btn;
    }

    _setupTrashMonitor() {
        if (this._trashMonitor)
            return;
        try {
            const file = Gio.File.new_for_uri('trash:///');
            this._trashMonitor = file.monitor_directory(Gio.FileMonitorFlags.NONE, null);
            this._trashChangedId = this._trashMonitor.connect('changed', () => this._updateTrashState());
            this._updateTrashState();
        } catch (_e) {
            this._trashMonitor = null;
            this._trashChangedId = 0;
        }
    }

    _destroyTrashMonitor() {
        if (this._trashMonitor && this._trashChangedId) {
            try { this._trashMonitor.disconnect(this._trashChangedId); } catch (_e) {}
        }
        if (this._trashMonitor) {
            try { this._trashMonitor.cancel(); } catch (_e) {}
        }
        this._trashMonitor = null;
        this._trashChangedId = 0;
        this._trashItems = 0;
    }

    _updateTrashState() {
        try {
            const file = Gio.File.new_for_uri('trash:///');
            const info = file.query_info('trash::item-count', Gio.FileQueryInfoFlags.NONE, null);
            this._trashItems = info.get_attribute_uint32('trash::item-count');
        } catch (_e) {
            this._trashItems = 0;
        }
        if (!this._box)
            return;
        const spec = this._trashIconSpec();
        for (const child of this._box.get_children()) {
            if (child?._ggTrashIcon)
                this._updateBundledOrThemeIcon(child._ggTrashIcon, spec);
        }
    }

    _bundledIconPath(...parts) {
        const extPath = this._core?._extension?.path;
        if (!extPath)
            return null;
        const path = GLib.build_filenamev([extPath, ...parts]);
        return GLib.file_test(path, GLib.FileTest.EXISTS) ? path : null;
    }

    _themeIconName(name) {
        if (!name)
            return null;
        if (!this._iconTheme) {
            try { this._iconTheme = new St.IconTheme(); } catch (_e) { this._iconTheme = null; }
        }
        const has = n => {
            try { return !!this._iconTheme?.has_icon(n); } catch (_e) { return false; }
        };
        if (has(name))
            return name;
        // Accept both full-colour and symbolic names: user icon themes often
        // only provide one of the two forms.
        const alt = name.endsWith('-symbolic')
            ? name.slice(0, -'-symbolic'.length)
            : `${name}-symbolic`;
        return has(alt) ? alt : null;
    }

    _createBundledOrThemeIcon({bundledParts, iconName, iconSize, styleClass = null}) {
        const themed = this._themeIconName(iconName);
        let icon;
        if (themed) {
            icon = new St.Icon({icon_name: themed, icon_size: iconSize});
        } else {
            const bundled = bundledParts ? this._bundledIconPath(...bundledParts) : null;
            icon = bundled
                ? new St.Icon({gicon: new Gio.FileIcon({file: Gio.File.new_for_path(bundled)}), icon_size: iconSize})
                : new St.Icon({icon_name: iconName, icon_size: iconSize});
        }
        if (styleClass)
            icon.add_style_class_name(styleClass);
        icon._ggBundledParts = themed ? null : (bundledParts || null);
        icon._ggFallbackIconName = iconName;
        return icon;
    }

    _updateBundledOrThemeIcon(icon, {bundledParts, iconName}) {
        if (!icon)
            return;
        const themed = this._themeIconName(iconName);
        if (themed) {
            icon.gicon = null;
            icon.icon_name = themed;
            icon._ggBundledParts = null;
            return;
        }
        const bundled = bundledParts ? this._bundledIconPath(...bundledParts) : null;
        if (bundled) {
            icon.gicon = new Gio.FileIcon({file: Gio.File.new_for_path(bundled)});
            icon.icon_name = null;
            icon._ggBundledParts = bundledParts;
        } else {
            icon.gicon = null;
            icon.icon_name = iconName;
            icon._ggBundledParts = null;
        }
    }

    /** Stage-space centre of an actor. get_transformed_position() can return
     *  NaN while a magnification ease is in flight, so fall back to the layout
     *  allocation (which is always finite) plus the dock origin. */
    _actorCenterOnStage(actor) {
        const finite = v => typeof v === 'number' && Number.isFinite(v);
        if (!actor)
            return null;
        try {
            const [x, y] = actor.get_transformed_position();
            const [w, h] = actor.get_transformed_size();
            if ([x, y, w, h].every(finite) && w > 0 && h > 0)
                return {x: x + w / 2, y: y + h / 2};
        } catch (_e) {}
        try {
            const a = actor.get_allocation_box();
            const b = this._box.get_allocation_box();
            const [ox, oy] = this._container.get_transformed_position();
            const w = a.x2 - a.x1;
            const h = a.y2 - a.y1;
            if ([ox, oy, b.x1, b.y1, a.x1, a.y1, w, h].every(finite) && w > 0 && h > 0)
                return {x: ox + b.x1 + a.x1 + w / 2, y: oy + b.y1 + a.y1 + h / 2};
        } catch (_e) {}
        return null;
    }

    _getDockTargetForWindow(metaWindow) {
        if (!metaWindow)
            return null;
        const cached = this._restoreTargets.get(metaWindow);
        if (cached && cached.until > Date.now()) {
            const {x, y, scale, side} = cached;
            return {x, y, scale, side};
        }
        if (cached)
            this._restoreTargets.delete(metaWindow);
        return this._computeDockTargetForWindow(metaWindow);
    }

    _computeDockTargetForWindow(metaWindow) {
        if (!this._box || !this._container)
            return null;
        const finite = v => typeof v === 'number' && Number.isFinite(v);
        const side = this._getString('dock-position', 'bottom');
        const toAppIcon = this._getBool('dock-minimize-to-app-icon', false);
        const app = this._tracker.get_window_app(metaWindow);
        const appId = app?.get_id?.();
        let center = null;
        let scale = 0.2;

        if (toAppIcon && appId && this._items.has(appId))
            center = this._actorCenterOnStage(this._items.get(appId).btn);

        // Right-section thumbnail: converge exactly on its representative.
        if (!center) {
            const thumbnail = this._minimizedItems.get(metaWindow);
            if (thumbnail) {
                center = this._actorCenterOnStage(thumbnail);
                scale = 0.3;
            }
        }

        const r = this._dockRect;
        if (!center || !finite(center.x) || !finite(center.y)) {
            const monitor = Main.layoutManager.primaryMonitor ??
                {x: 0, y: 0, width: global.stage.width, height: global.stage.height};
            // With separate reduced-window thumbnails the newly created button
            // has no allocation yet on this tick. Aim at its future slot: the
            // right end of the dock, just before the trash icon.
            if (!toAppIcon && finite(r?.x) && finite(r?.y) && finite(r?.width) && finite(r?.height)) {
                const [cx, cy] = this._container.get_transformed_position();
                const [cw, ch] = this._container.get_transformed_size();
                const iconSize = this._effectiveIconSize ||
                    Math.max(20, Math.min(96, this._getInt('dock-icon-size', 39)));
                const spacing = Math.max(0, Math.min(48, this._getInt('dock-spacing', 4)));
                const trashSlot = this._getBool('dock-show-trash', true) ? iconSize + spacing : 0;
                const right = finite(cx) && finite(cw) ? cx + cw : r.x + r.width;
                center = {
                    x: right - trashSlot - Math.max(iconSize / 2, spacing),
                    y: finite(cy) && finite(ch) ? cy + ch / 2 : r.y + r.height / 2,
                };
                this._logger?.warn(`Genie target: thumbnail not allocated yet, using right dock slot ` +
                    `${Math.round(center.x)},${Math.round(center.y)}`);
            } else {
                center = finite(r?.x) && finite(r?.y) && finite(r?.width) && finite(r?.height)
                    ? {x: r.x + r.width / 2, y: r.y + r.height / 2}
                    : {x: monitor.x + monitor.width / 2,
                       y: monitor.y + monitor.height - 16};
                this._logger?.warn(`Genie target: invalid icon geometry, using dock centre ` +
                    `${Math.round(center.x)},${Math.round(center.y)}`);
            }
        }
        return {x: center.x, y: center.y, scale, side};
    }

    _animateIn() {
        if (!this._container)
            return;
        const profile = this._getString('animation-profile', 'dynamic');
        if (profile === 'none')
            return;
        const dynamic = profile === 'dynamic';
        const pos = this._getString('dock-position', 'bottom');
        const offset = dynamic ? 18 : 8;
        try {
            this._container.translation_x = pos === 'left' ? -offset : pos === 'right' ? offset : 0;
            this._container.translation_y = pos === 'bottom' ? offset : 0;
            this._container.opacity = 0;
            this._container.ease({
                translation_x: 0,
                translation_y: 0,
                opacity: 255,
                duration: dynamic ? 220 : 160,
                mode: dynamic
                    ? (Clutter.AnimationMode.EASE_OUT_BACK ?? Clutter.AnimationMode.EASE_OUT_QUAD)
                    : Clutter.AnimationMode.EASE_OUT_QUAD,
            });
        } catch (_e) {
            this._container.translation_x = 0;
            this._container.translation_y = 0;
            this._container.opacity = 255;
        }
    }
}
