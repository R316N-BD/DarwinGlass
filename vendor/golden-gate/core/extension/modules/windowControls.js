// Golden Gate GNOME - macOS-style traffic-light window controls.
//
// Window geometry and decorations belong to Mutter / GNOME Shell, never to GTK
// CSS. This module adds three chrome actors per normal window, positioned on
// the window frame, and drives them through Meta.Window:
//   red    -> close the window (menu: close / quit the whole application)
//   yellow -> minimize (the genie/scale effect from GGMinimizeEffects applies)
//   green  -> menu: fullscreen, maximize, halves, quarters, Split View
//
// Every signal is disconnected and every actor destroyed on disable().

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const PAD_X = 12;
const PAD_Y = 11;
const MENU_GRACE_MS = 260;

export class GGWindowControlsModule {
    constructor(core) {
        this.id = 'window-controls';
        this.name = 'GG Window Controls';
        this._core = core;
        this._logger = core?.logger ?? null;
        this._enabled = false;
        this._settings = core?.settings ?? null;
        this._tracker = Shell.WindowTracker.get_default();
        this._signals = [];
        this._controls = new Map();
        this._menu = null;
        this._menuHideId = 0;
        this._menuAnchor = null;
    }

    enable() {
        if (this._enabled)
            return;
        this._enabled = true;
        this._menu = this._createMenu();

        this._connect(global.window_manager, 'minimize', (_wm, actor) =>
            this._syncWindow(actor?.meta_window ?? actor?.get_meta_window?.()));
        this._connect(global.window_manager, 'unminimize', (_wm, actor) =>
            this._syncWindow(actor?.meta_window ?? actor?.get_meta_window?.()));
        this._connect(global.window_manager, 'switch-workspace', () => this._syncAll());
        this._connect(global.display, 'notify::focus-window', () => this._syncAll());
        this._connect(Main.overview, 'showing', () => {
            for (const c of this._controls.values())
                c.actor.visible = false;
            this._hideMenu(true);
        });
        this._connect(Main.overview, 'hidden', () => this._syncAll());
        this._connect(this._settings, 'changed::window-controls-enabled', () => this._syncAll());
        this._connect(this._settings, 'changed::window-controls-size', () => {
            for (const {buttons} of this._controls.values())
                this._styleButton(buttons);
        });
        // Clicking anywhere outside the menu closes it (with a grace period
        // so a click on one of our buttons can open a new menu first).
        this._connect(global.stage, 'button-press-event', (_stage, event) => {
            if (!this._menu?.visible)
                return Clutter.EVENT_PROPAGATE;
            const [px, py] = event.get_coords();
            const b = this._menu.get_allocation_box();
            if (px < b.x1 || px > b.x2 || py < b.y1 || py > b.y2)
                this._hideMenu();
            return Clutter.EVENT_PROPAGATE;
        });

        this._syncAll();
        this._logger?.info('Window controls enabled');
    }

    disable() {
        if (!this._enabled)
            return;
        this._enabled = false;
        this._hideMenu(true);
        for (const {obj, id} of this._signals) {
            try { obj.disconnect(id); } catch (_e) {}
        }
        this._signals = [];
        for (const win of [...this._controls.keys()])
            this._destroyControls(win);
        if (this._menu) {
            try {
                Main.layoutManager.removeChrome(this._menu);
                this._menu.destroy();
            } catch (_e) {}
            this._menu = null;
        }
        this._logger?.info('Window controls disabled');
    }

    get _isWanted() {
        try {
            return this._settings?.get_boolean('window-controls-enabled') ?? true;
        } catch (_e) {
            return true;
        }
    }

    _connect(obj, signal, cb) {
        if (!obj)
            return;
        try {
            this._signals.push({obj, id: obj.connect(signal, cb)});
        } catch (e) {
            this._logger?.warn(`Window controls: cannot connect ${signal}: ${e}`);
        }
    }

    _connectWindow(win, signal, cb) {
        try {
            const id = win.connect(signal, cb);
            return {obj: win, id};
        } catch (_e) {
            return null;
        }
    }

    /** True for normal, decorated windows we are allowed to manage. */
    _isDecoratable(win) {
        if (!win || win.skip_taskbar)
            return false;
        try {
            if (win.get_frame_type?.() !== Meta.FrameType.NORMAL)
                return false;
            if (win.is_attached_dialog?.())
                return false;
        } catch (_e) {
            return false;
        }
        return true;
    }

    _syncAll() {
        if (!this._enabled)
            return;
        const seen = new Set();
        for (const actor of global.get_window_actors?.() ?? []) {
            const win = actor?.meta_window ?? actor?.get_meta_window?.();
            if (!this._isDecoratable(win))
                continue;
            seen.add(win);
            if (!this._controls.has(win))
                this._createControls(win);
            this._placeControls(win);
        }
        for (const win of [...this._controls.keys()]) {
            if (!seen.has(win))
                this._destroyControls(win);
        }
    }

    _syncWindow(win) {
        if (!this._enabled || !this._isDecoratable(win))
            return;
        if (!this._controls.has(win))
            this._createControls(win);
        this._placeControls(win);
    }

    _createControls(win) {
        const actor = new St.BoxLayout({
            style_class: 'gg-window-controls',
            reactive: true,
            can_focus: false,
            track_hover: false,
            x_align: Clutter.ActorAlign.START,
            y_align: Clutter.ActorAlign.START,
        });

        const red = this._makeButton('gg-wc-red', 'Fermer la fenêtre', '×');
        const yellow = this._makeButton('gg-wc-yellow', 'Réduire la fenêtre', '−');
        const green = this._makeButton('gg-wc-green', 'Plein écran et mosaïque', '+');
        this._styleButton([red, yellow, green]);

        red.connect('clicked', () => {
            try { win.delete(global.get_current_time()); } catch (_e) {}
        });
        red.connect('button-press-event', (_a, event) => {
            if (event.get_button() !== 3)
                return Clutter.EVENT_PROPAGATE;
            this._showMenu(red, win, 'red');
            return Clutter.EVENT_STOP;
        });

        yellow.connect('clicked', () => {
            try { win.minimize(); } catch (_e) {}
        });
        yellow.connect('button-press-event', (_a, event) => {
            if (event.get_button() !== 3)
                return Clutter.EVENT_PROPAGATE;
            this._showMenu(yellow, win, 'yellow');
            return Clutter.EVENT_STOP;
        });

        green.connect('clicked', () => this._showMenu(green, win, 'green'));

        actor.add_child(red);
        actor.add_child(yellow);
        actor.add_child(green);
        Main.layoutManager.addChrome(actor, {
            affectsStruts: false,
            trackFullscreen: true,
        });

        const winSignals = [
            this._connectWindow(win, 'position-changed', () => this._placeControls(win)),
            this._connectWindow(win, 'size-changed', () => this._placeControls(win)),
            this._connectWindow(win, 'workspace-changed', () => this._placeControls(win)),
            this._connectWindow(win, 'notify::minimized', () => this._placeControls(win)),
            this._connectWindow(win, 'unmanaging', () => this._destroyControls(win)),
            this._connectWindow(win, 'raised', () => this._raise(win)),
        ].filter(Boolean);

        this._controls.set(win, {actor, buttons: [red, yellow, green], winSignals});
        this._placeControls(win);
    }

    _styleButton(buttons) {
        const size = Math.max(8, Math.min(24,
            this._settings?.get_int('window-controls-size') ?? 14));
        for (const btn of buttons) {
            btn.set_style(`width: ${size}px; height: ${size}px;`);
            const glyph = btn.get_child();
            if (glyph)
                glyph.set_style(`font-size: ${Math.max(6, Math.round(size * 0.7))}pt;`);
        }
    }

    _makeButton(styleClass, name, glyph) {
        const btn = new St.Button({
            style_class: `gg-wc-button ${styleClass}`,
            reactive: true,
            can_focus: true,
            track_hover: true,
        });
        btn.set_child(new St.Label({text: glyph, style_class: 'gg-wc-glyph'}));
        btn.accessible_name = name;
        return btn;
    }

    _destroyControls(win) {
        const c = this._controls.get(win);
        if (!c)
            return;
        this._controls.delete(win);
        for (const {obj, id} of c.winSignals) {
            try { obj.disconnect(id); } catch (_e) {}
        }
        if (this._menuAnchor === c.buttons[2])
            this._hideMenu(true);
        try {
            Main.layoutManager.removeChrome(c.actor);
            c.actor.destroy();
        } catch (_e) {}
    }

    _placeControls(win) {
        const c = this._controls.get(win);
        if (!c)
            return;
        const visible = this._isWanted && !Main.overview.visible && !win.minimized &&
                        (win.showing_on_its_workspace?.() ?? true);
        c.actor.visible = !!visible;
        if (!visible)
            return;
        try {
            const r = win.get_frame_rect();
            c.actor.set_position(r.x + PAD_X, r.y + PAD_Y);
        } catch (_e) {}
        if (global.display.get_focus_window?.() === win)
            this._raise(win);
    }

    _raise(win) {
        const c = this._controls.get(win);
        const parent = c?.actor?.get_parent?.();
        if (!parent)
            return;
        try { parent.set_child_above_sibling(c.actor, null); } catch (_e) {}
    }

    // ---------------------------------------------------------------- menu
    _createMenu() {
        const menu = new St.BoxLayout({
            vertical: true,
            style_class: 'gg-wc-menu',
            reactive: true,
            can_focus: true,
        });
        menu.visible = false;
        menu.connect('notify::hover', () => {
            if (menu.hover && this._menuHideId) {
                GLib.source_remove(this._menuHideId);
                this._menuHideId = 0;
            }
        });
        Main.layoutManager.addChrome(menu, {affectsStruts: false});
        return menu;
    }

    _showMenu(anchor, win, kind) {
        if (!this._menu || !win)
            return;
        this._cancelMenuHide();
        this._menu.destroy_all_children();
        this._menuAnchor = anchor;

        let items;
        if (kind === 'red') {
            items = [
                {label: 'Fermer la fenêtre', action: () => {
                    try { win.delete(global.get_current_time()); } catch (_e) {}
                }},
                {label: 'Quitter l’application', action: () => this._quitApp(win)},
            ];
        } else if (kind === 'yellow') {
            items = [
                {label: 'Réduire la fenêtre', action: () => {
                    try { win.minimize(); } catch (_e) {}
                }},
                {label: 'Réduire toutes les fenêtres de l’application',
                    action: () => this._minimizeAppWindows(win)},
            ];
        } else {
            const fullscreen = win.is_fullscreen?.() ?? false;
            const maximized = win.get_maximized?.() === Meta.MaximizeFlags.BOTH;
            items = [
                {label: fullscreen ? 'Quitter le plein écran' : 'Plein écran',
                    action: () => this._toggleFullscreen(win)},
                {label: maximized ? 'Restaurer la taille' : 'Maximiser',
                    action: () => this._toggleMaximize(win)},
                {label: 'Moitié gauche', action: () => this._tile(win, 'left')},
                {label: 'Moitié droite', action: () => this._tile(win, 'right')},
                {label: 'Quart en haut à gauche', action: () => this._tile(win, 'tl')},
                {label: 'Quart en haut à droite', action: () => this._tile(win, 'tr')},
                {label: 'Quart en bas à gauche', action: () => this._tile(win, 'bl')},
                {label: 'Quart en bas à droite', action: () => this._tile(win, 'br')},
                {label: 'Split View (deux fenêtres)', action: () => this._splitView(win)},
            ];
        }

        for (const item of items) {
            const row = new St.Button({
                style_class: 'gg-wc-menu-item',
                reactive: true,
                can_focus: true,
            });
            row.set_child(new St.Label({
                text: item.label,
                style_class: 'gg-wc-menu-label',
            }));
            row.connect('clicked', () => {
                this._hideMenu(true);
                try { item.action(); } catch (e) {
                    this._logger?.warn(`Window action failed: ${e}`);
                }
            });
            this._menu.add_child(row);
        }

        this._menu.visible = true;
        this._menu.opacity = 0;
        const [, natW] = this._menu.get_preferred_width(-1);
        const [, natH] = this._menu.get_preferred_height(-1);
        const [ax, ay] = anchor.get_transformed_position();
        const w = Math.ceil(natW);
        const h = Math.ceil(natH);
        this._menu.set_position(
            Math.max(0, Math.min(Math.round(ax), global.stage.width - w)),
            Math.max(0, Math.min(Math.round(ay + 26), global.stage.height - h))
        );
        this._menu.ease({
            opacity: 255,
            duration: 130,
            mode: Clutter.AnimationMode.EASE_OUT_QUAD,
        });
    }

    _cancelMenuHide() {
        if (this._menuHideId) {
            GLib.source_remove(this._menuHideId);
            this._menuHideId = 0;
        }
    }

    _hideMenu(immediate = false) {
        this._cancelMenuHide();
        if (!this._menu || !this._menu.visible)
            return;
        const hide = () => {
            this._menu.visible = false;
            this._menu.destroy_all_children();
            this._menuAnchor = null;
        };
        if (immediate) {
            this._menu.opacity = 0;
            hide();
            return;
        }
        this._menuHideId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, MENU_GRACE_MS, () => {
            this._menuHideId = 0;
            this._menu.ease({opacity: 0, duration: 120, onComplete: hide});
            return GLib.SOURCE_REMOVE;
        });
    }

    // -------------------------------------------------------------- actions
    _appForWindow(win) {
        try { return this._tracker?.get_window_app(win) ?? null; } catch (_e) { return null; }
    }

    _quitApp(win) {
        const app = this._appForWindow(win);
        try { app?.request_quit?.(); } catch (_e) {}
    }

    _minimizeAppWindows(win) {
        const app = this._appForWindow(win);
        const id = app?.get_id?.();
        if (!id)
            return;
        for (const actor of global.get_window_actors?.() ?? []) {
            const w = actor?.meta_window ?? actor?.get_meta_window?.();
            if (!w || this._appForWindow(w)?.get_id?.() !== id)
                continue;
            try { w.minimize(); } catch (_e) {}
        }
    }

    _toggleFullscreen(win) {
        if (win.is_fullscreen?.())
            win.unmake_fullscreen?.();
        else
            win.make_fullscreen?.();
        this._placeControls(win);
    }

    _toggleMaximize(win) {
        try {
            if (win.get_maximized?.() === Meta.MaximizeFlags.BOTH)
                win.unmaximize?.(Meta.MaximizeFlags.BOTH);
            else
                win.maximize?.(Meta.MaximizeFlags.BOTH);
        } catch (_e) {
            win.maximize?.(Meta.MaximizeFlags.BOTH);
        }
        this._placeControls(win);
    }

    _resetGeometry(win) {
        try {
            if (win.is_fullscreen?.())
                win.unmake_fullscreen?.();
            if (win.get_maximized?.() !== 0)
                win.unmaximize?.(Meta.MaximizeFlags.BOTH);
        } catch (_e) {}
    }

    /** Place a window on half or a quarter of the current monitor. */
    _tile(win, zone) {
        try {
            this._resetGeometry(win);
            const area = win.get_work_area_current_monitor?.();
            if (!area)
                return;
            const {x, y, width, height} = area;
            const hw = Math.floor(width / 2);
            const hh = Math.floor(height / 2);
            let nx = x, ny = y, nw = width, nh = height;
            switch (zone) {
                case 'left':  nw = hw; break;
                case 'right': nx = x + hw; nw = width - hw; break;
                case 'tl':    nw = hw; nh = hh; break;
                case 'tr':    nx = x + hw; nw = width - hw; nh = hh; break;
                case 'bl':    ny = y + hh; nw = hw; nh = height - hh; break;
                case 'br':    nx = x + hw; ny = y + hh; nw = width - hw; nh = height - hh; break;
                default: break;
            }
            win.move_resize_frame(0, Math.round(nx), Math.round(ny),
                                  Math.round(nw), Math.round(nh));
            this._placeControls(win);
        } catch (e) {
            this._logger?.warn(`Tiling failed: ${e}`);
        }
    }

    /** Put this window on the left and the other recent window on the right. */
    _splitView(win) {
        const ws = win.get_workspace?.();
        let other = null;
        for (const actor of global.get_window_actors?.() ?? []) {
            const w = actor?.meta_window ?? actor?.get_meta_window?.();
            if (!w || w === win || w.minimized || !this._isDecoratable(w))
                continue;
            if (ws && w.get_workspace?.() !== ws)
                continue;
            other = w;
            break;
        }
        this._tile(win, 'left');
        if (other)
            this._tile(other, 'right');
    }
}
