// Golden Gate GNOME - window minimize/restore effects (macOS-like).
//
// GTK/CSS cannot drive a window's minimize geometry: the animation belongs to
// Mutter (Meta.WindowManager / ShellWM) and to the Shell WindowActor (Clutter).
// This module suppresses the native animation while ours runs, and defers
// completed_minimize/unminimize() until our animation is finished.
//
// The Genie effect is a port of the proven Compiz-alike Magic Lamp mesh:
// a Clutter.DeformEffect with a real subdivided mesh (set_n_tiles), a two
// phase k/j interpolation, and sine/default curvature. Without the subdivision
// the mesh is only 1x1 and no curvature is visible at all.
//
// Every wrapper and signal is restored on disable().

import Clutter from 'gi://Clutter';
import GObject from 'gi://GObject';
import GLib from 'gi://GLib';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const EPSILON = 40;
const COLLAPSE = 0.12; // final width/height ratio for the simplified mesh
const FALLBACK_ICON = 16;

function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
}


// ---------------------------------------------------------------- Genie mesh
class GGGenieEffect extends Clutter.DeformEffect {
    static {
        GObject.registerClass(this);
    }

    _init({icon, reverse = false, options = {}, onComplete = null, logger = null}) {
        super._init();
        this._icon = icon;                    // screen coordinates
        this._reverse = reverse;
        this._onComplete = onComplete;
        this._opts = options;
        this._logger = logger;
        this._initialized = false;
        this._finished = false;
        this._tickId = 0;
        this._startTime = 0;
        this._duration = 0;
        this._ticks = 0;

        // Beyond ~0.7 the bend phase is so long that the collapse looks like
        // an instant snap (macOS shows a clear diagonal fold for both phases).
        this.split = clamp(options.split ?? 0.55, 0.05, 0.7);
        this.effectMode = options.effect ?? 'default';
        this.progress = 0;
        this.k = reverse ? 1 : 0;
        this.j = reverse ? 1 : 0;

        // Geometry, all monitor-relative.
        this.monitor = null;
        this.iconMonitor = null;
        this.window = {x: 0, y: 0, width: 1, height: 1};
        this.icon = {x: 0, y: 0, width: 0, height: 0};
        this.iconPosition = St.Side.BOTTOM;
        this.width = 0;
        this.height = 0;
        this.fullWidth = 0;
        this.fullHeight = 0;
        this.expandWidth = 0;
        this.expandHeight = 0;
        this.x = 0;
        this.y = 0;
        this.offsetX = 0;
        this.offsetY = 0;
        this.effectX = 0;
        this.effectY = 0;
    }

    vfunc_set_actor(actor) {
        super.vfunc_set_actor(actor);
        if (!this.actor || this._initialized)
            return;
        this._initialized = true;
        try {
            this._setup(actor);
        } catch (e) {
            // Never leave a window stuck because the mesh could not start.
            this._finish();
        }
    }

    _setup(actor) {
        const metaWindow = actor.meta_window ?? actor.get_meta_window?.();
        const monitors = Main.layoutManager.monitors ?? [];
        const index = metaWindow?.get_monitor?.() ?? 0;
        this.monitor = monitors[index] ?? Main.layoutManager.primaryMonitor ??
                       {x: 0, y: 0, width: global.stage.width, height: global.stage.height};

        this.window = {
            x: actor.get_x() - this.monitor.x,
            y: actor.get_y() - this.monitor.y,
            width: Math.max(1, actor.get_width()),
            height: Math.max(1, actor.get_height()),
        };

        const finite = v => typeof v === 'number' && Number.isFinite(v);
        const fallbackIcon = {
            x: this.monitor.x + this.monitor.width / 2,
            y: this.monitor.y + this.monitor.height,
            width: 0,
            height: 0,
        };
        const raw = this._icon;
        const icon = raw && [raw.x, raw.y, raw.width ?? 0, raw.height ?? 0].every(finite)
            ? raw
            : fallbackIcon;
        this.icon = {
            x: icon.x - this.monitor.x,
            y: icon.y - this.monitor.y,
            width: icon.width ?? 0,
            height: icon.height ?? 0,
        };
        this.iconMonitor = this.monitor;
        for (const monitor of monitors) {
            const scale = global.display?.get_monitor_scale?.(monitor.index ?? 0) ?? 1;
            if (icon.x >= monitor.x && icon.x <= monitor.x + monitor.width * scale &&
                icon.y >= monitor.y && icon.y <= monitor.y + monitor.height * scale)
                this.iconMonitor = monitor;
        }

        // Which edge of the screen does the target sit on? The dock tells us
        // explicitly; guessing from coordinates is unsafe while they are still
        // settling after a layout pass (that used to produce side=TOP).
        const sideMap = {
            bottom: St.Side.BOTTOM,
            top: St.Side.TOP,
            left: St.Side.LEFT,
            right: St.Side.RIGHT,
        };
        if (sideMap[this._opts.side] !== undefined) {
            this.iconPosition = sideMap[this._opts.side];
        } else if (this.icon.y + this.icon.height >= this.monitor.height - EPSILON) {
            this.iconPosition = St.Side.BOTTOM;
        } else if (this.icon.x <= EPSILON) {
            this.iconPosition = St.Side.LEFT;
        } else if (this.icon.x + this.icon.width >= this.monitor.width - EPSILON) {
            this.iconPosition = St.Side.RIGHT;
        } else {
            this.iconPosition = St.Side.TOP;
        }

        // Snap the target to that edge when it is a dock/dash icon.
        if (this.iconPosition === St.Side.BOTTOM) {
            this.icon.y = this.iconMonitor.y + this.iconMonitor.height - this.monitor.y;
            this.icon.height = 0;
        } else if (this.iconPosition === St.Side.LEFT) {
            this.icon.x = this.iconMonitor.x - this.monitor.x;
            this.icon.width = 0;
        } else if (this.iconPosition === St.Side.RIGHT) {
            this.icon.x = this.iconMonitor.x + this.iconMonitor.width - this.monitor.x;
            this.icon.width = 0;
        } else {
            this.icon.y = this.iconMonitor.y - this.monitor.y;
            this.icon.height = 0;
        }

        // This is the critical part: without tiles the mesh has no interior
        // vertices and the sine curvature cannot be drawn.
        this.set_n_tiles(
            Math.round(clamp(this._opts.xTiles ?? 10, 2, 48)),
            Math.round(clamp(this._opts.yTiles ?? 10, 2, 48))
        );

        // Area compensation: big windows get a little more time.
        const extra = (this.monitor.width * this.monitor.height) /
                      (this.window.width * this.window.height);
        this._duration = Math.max(80,
            Math.round((this._opts.duration ?? 400) + extra));
        this._logger?.info(`Genie started: side=${this._opts.side ?? this.iconPosition} ` +
            `win=${Math.round(this.window.width)}x${Math.round(this.window.height)} ` +
            `icon=${Math.round(this.icon.x)},${Math.round(this.icon.y)} ` +
            `tiles=${Math.round(this._opts.xTiles ?? 10)}x${Math.round(this._opts.yTiles ?? 10)} ` +
            `duration=${this._duration}ms`);

        // Drive the deformation from the main loop. A Clutter.Timeline tied to
        // a window actor can stop ticking when Mutter hides/unmaps that actor
        // during minimize, which makes the whole effect invisible.
        this._startTime = GLib.get_monotonic_time();
        this._tickId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 16, () => this._onTick());
    }

    _onTick() {
        if (this._finished)
            return GLib.SOURCE_REMOVE;
        if (Main.overview.visible) {
            this._finish();
            return GLib.SOURCE_REMOVE;
        }
        const elapsed = (GLib.get_monotonic_time() - this._startTime) / 1000;
        this.progress = clamp(elapsed / this._duration, 0, 1);
        this._ticks++;
        if (this._ticks === 1 || this._ticks % 12 === 0)
            this._logger?.info(`Genie tick ${this._ticks}: progress=${this.progress.toFixed(2)} ` +
                `k=${this.k.toFixed(2)} j=${this.j.toFixed(2)}`);
        const s = this.split;
        if (!this._reverse) {
            this.k = this.progress <= s ? this.progress / s : 1;
            this.j = this.progress > s ? (this.progress - s) / (1 - s) : 0;
        } else {
            this.k = this.progress > 1 - s
                ? 1 - (this.progress - (1 - s)) / s
                : 1;
            this.j = this.progress <= 1 - s
                ? 1 - this.progress / (1 - s)
                : 0;
        }
        try { this.actor.get_parent()?.queue_redraw(); } catch (_e) {}
        this.invalidate();
        if (this.progress >= 1) {
            this._finish();
            return GLib.SOURCE_REMOVE;
        }
        return GLib.SOURCE_CONTINUE;
    }

    vfunc_deform_vertex(w, h, v) {
        if (!this._initialized)
            return;
        const propX = w / this.window.width;
        const propY = h / this.window.height;

        if (this.iconPosition === St.Side.LEFT) {
            this.width = this.window.width - this.icon.width + this.window.x * this.k;
            this.x = (this.width - this.j * this.width) * v.tx;
            this.y = v.ty * this.window.height *
                     (this.x + (this.width - this.x) * (1 - this.k)) / this.width +
                     v.ty * this.icon.height * (this.width - this.x) / this.width;
            this.offsetX = this.icon.width - this.window.x * this.k;
            this.offsetY = (this.icon.y - this.window.y) *
                           ((this.width - this.x) / this.width) * this.k;
            this.effectX = 0;
            this.effectY = this._curvatureY(v);
        } else if (this.iconPosition === St.Side.TOP) {
            this.height = this.window.height - this.icon.height + this.window.y * this.k;
            this.y = (this.height - this.j * this.height) * v.ty;
            this.x = v.tx * this.window.width *
                     (this.y + (this.height - this.y) * (1 - this.k)) / this.height +
                     v.tx * this.icon.width * (this.height - this.y) / this.height;
            this.offsetX = (this.icon.x - this.window.x) *
                           ((this.height - this.y) / this.height) * this.k;
            this.offsetY = this.icon.height - this.window.y * this.k;
            this.effectY = 0;
            this.effectX = this._curvatureX(v);
        } else if (this.iconPosition === St.Side.RIGHT) {
            this.expandWidth = this.iconMonitor.width - this.icon.width -
                               this.window.x - this.window.width;
            this.fullWidth = this.iconMonitor.width - this.icon.width -
                             this.window.x - this.expandWidth * (1 - this.k);
            this.width = this.fullWidth - this.j * this.fullWidth;
            this.x = v.tx * this.width;
            this.y = v.ty * this.icon.height +
                     v.ty * (this.window.height - this.icon.height) *
                     (1 - this.j) * (1 - v.tx) +
                     v.ty * (this.window.height - this.icon.height) *
                     (1 - this.k) * v.tx;
            this.offsetY = (this.icon.y - this.window.y) *
                           (this.x / this.fullWidth) * this.k +
                           (this.icon.y - this.window.y) * this.j;
            this.offsetX = this.iconMonitor.width - this.icon.width -
                           this.window.x - this.width - this.expandWidth * (1 - this.k);
            this.effectY = this._curvatureYRight(v);
            this.effectX = 0;
        } else {
            this.expandHeight = this.iconMonitor.height - this.icon.height -
                                this.window.y - this.window.height;
            this.fullHeight = this.iconMonitor.height - this.icon.height -
                              this.window.y - this.expandHeight * (1 - this.k);
            this.height = this.fullHeight - this.j * this.fullHeight;
            this.y = v.ty * this.height;
            this.x = v.tx * this.icon.width +
                     v.tx * (this.window.width - this.icon.width) *
                     (1 - this.j) * (1 - v.ty) +
                     v.tx * (this.window.width - this.icon.width) *
                     (1 - this.k) * v.ty;
            this.offsetX = (this.icon.x - this.window.x) *
                           (this.y / this.fullHeight) * this.k +
                           (this.icon.x - this.window.x) * this.j;
            this.offsetY = this.iconMonitor.height - this.icon.height -
                           this.window.y - this.height -
                           this.expandHeight * (1 - this.k);
            this.effectX = this._curvatureXBottom(v);
            this.effectY = 0;
        }

        v.x = (this.x + this.offsetX + this.effectX) * propX;
        v.y = (this.y + this.offsetY + this.effectY) * propY;
    }

    _curvatureY(v) {
        if (this.effectMode === 'sine')
            return Math.sin(this.x / Math.max(1, this.width) * Math.PI * 4) *
                   this.window.height / 14 * this.k;
        return Math.sin((0.5 - (this.width - this.x) / Math.max(1, this.width)) *
                        2 * Math.PI) *
               (this.window.y + this.window.height * v.ty -
                (this.icon.y + this.icon.height * v.ty)) / 7 * this.k;
    }

    _curvatureX(v) {
        if (this.effectMode === 'sine')
            return Math.sin(this.y / Math.max(1, this.height) * Math.PI * 4) *
                   this.window.width / 14 * this.k;
        return Math.sin((0.5 - (this.height - this.y) / Math.max(1, this.height)) *
                        2 * Math.PI) *
               (this.window.x + this.window.width * v.tx -
                (this.icon.x + this.icon.width * v.tx)) / 7 * this.k;
    }

    // Right edge: the reference Compiz mesh uses the remaining width and a
    // half-turn phase shift; the generic LEFT/TOP formulas do not apply here.
    _curvatureYRight(v) {
        const full = Math.max(1, this.fullWidth);
        if (this.effectMode === 'sine')
            return Math.sin((this.width - this.x) / full * Math.PI * 4) *
                   this.window.height / 14 * this.k;
        return Math.sin((this.width - this.x) / full * 2 * Math.PI + Math.PI) *
               (this.window.y + this.window.height * v.ty -
                (this.icon.y + this.icon.height * v.ty)) / 7 * this.k;
    }

    // Bottom edge: this is the one used by the Golden Gate dock.
    _curvatureXBottom(v) {
        const full = Math.max(1, this.fullHeight);
        if (this.effectMode === 'sine')
            return Math.sin((this.height - this.y) / full * Math.PI * 4) *
                   this.window.width / 14 * this.k;
        return Math.sin((this.height - this.y) / full * 2 * Math.PI + Math.PI) *
               (this.window.x + this.window.width * v.tx -
                (this.icon.x + this.icon.width * v.tx)) / 7 * this.k;
    }

    vfunc_modify_paint_volume(_pv) {
        return false;
    }

    _finish() {
        if (this._finished)
            return;
        this._finished = true;
        if (this._tickId) {
            try { GLib.source_remove(this._tickId); } catch (_e) {}
            this._tickId = 0;
        }
        this._logger?.info(`Genie finished after ${this._ticks} ticks`);
        const actor = this.get_actor();
        if (actor) {
            try { actor.remove_effect(this); } catch (_e) {}
        }
        const cb = this._onComplete;
        this._onComplete = null;
        try { cb?.(); } catch (_e) {}
    }
}


// ---------------------------------------------------------------- controller
export class GGMinimizeEffects {
    constructor({settings, logger, getTarget}) {
        this._settings = settings;
        this._logger = logger;
        this._getTarget = getTarget;
        this._enabled = false;
        this._pending = new Map();
        this._completed = new WeakSet();
        this._signals = [];
        this._orig = {};
    }

    get _mode() {
        try {
            return this._settings?.get_string('dock-minimize-effect') ?? 'scale';
        } catch (_e) {
            return 'scale';
        }
    }

    _num(key, fallback) {
        try {
            const value = this._settings?.get_double?.(key);
            return Number.isFinite(value) ? value : fallback;
        } catch (_e) {
            return fallback;
        }
    }

    get _options() {
        let effect = 'default';
        try { effect = this._settings?.get_string('dock-minimize-genie-effect') ?? 'default'; }
        catch (_e) {}
        return {
            effect,
            duration: this._num('dock-minimize-genie-duration', 1100),
            xTiles: this._num('dock-minimize-genie-x-tiles', 16),
            yTiles: this._num('dock-minimize-genie-y-tiles', 16),
            split: clamp(this._num('dock-minimize-genie-split', 0.55), 0.05, 0.7),
        };
    }

    enable() {
        if (this._enabled)
            return;
        this._enabled = true;

        const wm = Main.wm;
        const shellwm = wm?._shellwm;

        if (wm && typeof wm._shouldAnimateActor === 'function') {
            this._orig.shouldAnimate = wm._shouldAnimateActor;
            wm._shouldAnimateActor = (actor, types) => {
                const stack = new Error().stack ?? '';
                if (this._enabled && this._mode !== 'none' &&
                    (stack.includes('_minimizeWindow') ||
                     stack.includes('_unminimizeWindow')))
                    return false;
                return this._orig.shouldAnimate.call(wm, actor, types);
            };
            this._wrappedShouldAnimate = true;
        }

        // GNOME Shell's _minimizeWindow() calls completed_minimize() itself as
        // soon as _shouldAnimateActor() returns false (our wrapper does). That
        // call happens BEFORE our window_manager 'minimize' signal handler, so
        // checking _pending here is too late and Mutter gets validated twice
        // ("Error in minimize accounting"). Swallow every completion while our
        // effects own the animation, then call the original exactly once from
        // _callOriginal() when our effect finishes.
        if (shellwm && typeof shellwm.completed_minimize === 'function') {
            this._orig.completedMinimize = shellwm.completed_minimize;
            shellwm.completed_minimize = actor => {
                if (this._enabled && this._mode !== 'none')
                    return;
                return this._orig.completedMinimize.call(shellwm, actor);
            };
            this._wrappedMinimize = true;
        }
        if (shellwm && typeof shellwm.completed_unminimize === 'function') {
            this._orig.completedUnminimize = shellwm.completed_unminimize;
            shellwm.completed_unminimize = actor => {
                if (this._enabled && this._mode !== 'none')
                    return;
                return this._orig.completedUnminimize.call(shellwm, actor);
            };
            this._wrappedUnminimize = true;
        }

        this._connect(global.window_manager, 'minimize', (_wm, actor) =>
            this._onMinimize(actor));
        this._connect(global.window_manager, 'unminimize', (_wm, actor) =>
            this._onUnminimize(actor));
        this._logger?.info(`Minimize effects enabled (mode=${this._mode}, ticker=glib, geom=hardened)`);
    }

    disable() {
        if (!this._enabled)
            return;
        this._enabled = false;

        for (const actor of [...this._pending.keys()])
            this._complete(actor, this._pending.get(actor)?.kind ?? 'minimize');

        for (const {obj, id} of this._signals) {
            try { obj.disconnect(id); } catch (_e) {}
        }
        this._signals = [];

        const wm = Main.wm;
        const shellwm = wm?._shellwm;
        if (this._wrappedShouldAnimate && this._orig.shouldAnimate)
            wm._shouldAnimateActor = this._orig.shouldAnimate;
        if (this._wrappedMinimize && this._orig.completedMinimize)
            shellwm.completed_minimize = this._orig.completedMinimize;
        if (this._wrappedUnminimize && this._orig.completedUnminimize)
            shellwm.completed_unminimize = this._orig.completedUnminimize;
        this._wrappedShouldAnimate = this._wrappedMinimize = this._wrappedUnminimize = false;
        this._orig = {};
        this._logger?.info('Minimize effects disabled');
    }

    _connect(obj, signal, cb) {
        if (!obj)
            return;
        try {
            this._signals.push({obj, id: obj.connect(signal, cb)});
        } catch (e) {
            this._logger?.warn(`Cannot connect ${signal}: ${e}`);
        }
    }

    /** Prefer Mutter's icon geometry (set by docks/dash), then our dock target.
     *  Docks can publish NaN geometry while animating; never feed that to the
     *  mesh because it makes every deformed vertex NaN and the effect invisible. */
    _iconForWindow(win) {
        const finite = v => typeof v === 'number' && Number.isFinite(v);
        // With separate reduced-window thumbnails the icon geometry published
        // by Mutter still points at the app icon; use our dock slot instead so
        // the window visibly folds into its own thumbnail.
        let intoAppIcon = false;
        try { intoAppIcon = !!this._settings?.get_boolean('dock-minimize-to-app-icon'); }
        catch (_e) {}
        if (intoAppIcon) {
            try {
                const [ok, rect] = win.get_icon_geometry?.() ?? [false, null];
                if (ok && rect && [rect.x, rect.y, rect.width, rect.height].every(finite) &&
                    (rect.width > 0 || rect.height > 0))
                    return {x: rect.x, y: rect.y, width: rect.width, height: rect.height};
            } catch (_e) {}
        }
        const target = this._getTarget?.(win);
        if (target && finite(target.x) && finite(target.y))
            return {
                x: target.x - FALLBACK_ICON / 2,
                y: target.y - FALLBACK_ICON / 2,
                width: FALLBACK_ICON,
                height: FALLBACK_ICON,
            };
        return null;
    }

    _onMinimize(actor) {
        const mode = this._mode;
        if (mode === 'none' || !actor || this._pending.has(actor))
            return;
        this._completed.delete(actor);
        if (Main.overview?.visible) {
            this._callOriginal('minimize', actor);
            return;
        }
        const win = actor.meta_window ?? actor.get_meta_window?.();
        const finite = v => typeof v === 'number' && Number.isFinite(v);
        const target = win ? this._getTarget?.(win) : null;
        const icon = win ? this._iconForWindow(win) : null;
        const validTarget = target && finite(target.x) && finite(target.y) ? target : null;
        const validIcon = icon && finite(icon.x) && finite(icon.y) ? icon : null;
        this._logger?.info(`Minimize: mode=${mode} side=${validTarget?.side ?? '?'} ` +
            `target=${validTarget ? `${Math.round(validTarget.x)},${Math.round(validTarget.y)}` : 'none'} ` +
            `icon=${validIcon ? `${Math.round(validIcon.x)},${Math.round(validIcon.y)} ` +
                `${Math.round(validIcon.width)}x${Math.round(validIcon.height)}` : 'none'}`);
        if (!validTarget && !validIcon)
            this._logger?.warn('Minimize: no finite dock geometry; genie uses screen bottom');
        // Keep the actor paintable while we animate it toward the dock; Mutter
        // only hides it when completed_minimize() is finally called.
        try { actor.show(); actor.opacity = 255; } catch (_e) {}
        const destroyId = actor.connect('destroy', () => this._complete(actor, 'minimize'));
        this._pending.set(actor, {kind: 'minimize', done: false, destroyId});
        try {
            if (mode === 'genie')
                this._startGenie(actor, validIcon, 'minimize', false, validTarget?.side);
            else
                this._startScale(actor, validTarget ?? validIcon, 'minimize');
        } catch (e) {
            this._logger?.warn(`Minimize ${mode} failed, using scale: ${e}`);
            this._startScale(actor, validTarget ?? validIcon, 'minimize');
        }
    }

    _onUnminimize(actor) {
        const mode = this._mode;
        if (mode === 'none' || !actor || this._pending.has(actor))
            return;
        this._completed.delete(actor);
        if (Main.overview?.visible) {
            this._callOriginal('unminimize', actor);
            return;
        }
        const win = actor.meta_window ?? actor.get_meta_window?.();
        const finite = v => typeof v === 'number' && Number.isFinite(v);
        const target = win ? this._getTarget?.(win) : null;
        const icon = win ? this._iconForWindow(win) : null;
        const validTarget = target && finite(target.x) && finite(target.y) ? target : null;
        const validIcon = icon && finite(icon.x) && finite(icon.y) ? icon : null;
        this._logger?.info(`Unminimize: mode=${mode} side=${validTarget?.side ?? '?'} ` +
            `target=${validTarget ? `${Math.round(validTarget.x)},${Math.round(validTarget.y)}` : 'none'} ` +
            `icon=${validIcon ? `${Math.round(validIcon.x)},${Math.round(validIcon.y)}` : 'none'}`);
        try { actor.show(); } catch (_e) {}
        const destroyId = actor.connect('destroy', () => this._complete(actor, 'unminimize'));
        this._pending.set(actor, {kind: 'unminimize', done: false, destroyId});
        try {
            if (mode === 'genie')
                this._startGenie(actor, validIcon, 'unminimize', true, validTarget?.side);
            else
                this._startScale(actor, validTarget ?? validIcon, 'unminimize');
        } catch (e) {
            this._logger?.warn(`Unminimize ${mode} failed, using scale: ${e}`);
            this._startScale(actor, validTarget ?? validIcon, 'unminimize');
        }
    }

    _resetActor(actor) {
        try {
            actor.remove_all_transitions?.();
            actor.set_pivot_point(0.5, 0.5);
            actor.scale_x = actor.scale_y = 1;
            actor.translation_x = actor.translation_y = 0;
            actor.opacity = 255;
        } catch (_e) {}
    }

    _callOriginal(kind, actor) {
        if (!actor || this._completed.has(actor))
            return;
        this._completed.add(actor);
        const shellwm = Main.wm?._shellwm;
        const fn = kind === 'minimize'
            ? this._orig.completedMinimize
            : this._orig.completedUnminimize;
        try { fn?.call(shellwm, actor); }
        catch (e) { this._logger?.warn(`completed_${kind} failed: ${e}`); }
    }

    _complete(actor, kind) {
        const entry = this._pending.get(actor);
        if (!entry || entry.done)
            return;
        entry.done = true;
        this._pending.delete(actor);
        if (entry.destroyId) {
            try { actor.disconnect(entry.destroyId); } catch (_e) {}
        }
        this._callOriginal(kind, actor);
        this._resetActor(actor);
    }

    _startScale(actor, target, kind) {
        if (!target) {
            this._complete(actor, kind);
            return;
        }
        const [ax, ay] = actor.get_transformed_position();
        const [aw, ah] = actor.get_transformed_size();
        const minimizing = kind === 'minimize';
        const scale = minimizing ? 0.2 : 1;
        const duration = clamp(this._num('dock-minimize-scale-duration', 210), 60, 800);

        const dx = target.x - (ax + aw / 2);
        const dy = target.y - (ay + ah / 2);
        actor.remove_all_transitions?.();
        actor.set_pivot_point(0.5, 0.5);
        if (!minimizing) {
            // Start from the dock thumbnail so restore is the exact reverse.
            actor.scale_x = actor.scale_y = 0.2;
            actor.translation_x = dx;
            actor.translation_y = dy;
            actor.opacity = 0;
        }
        actor.ease({
            scale_x: scale,
            scale_y: scale,
            translation_x: minimizing ? dx : 0,
            translation_y: minimizing ? dy : 0,
            opacity: minimizing ? 0 : 255,
            duration,
            mode: minimizing
                ? Clutter.AnimationMode.EASE_IN_QUAD
                : Clutter.AnimationMode.EASE_OUT_QUAD,
            onComplete: () => this._complete(actor, kind),
        });
    }

    _startGenie(actor, icon, kind, reverse, side = null) {
        // A stale effect from an interrupted animation would keep deforming
        // the actor after completion, so drop it before adding a new one.
        try { actor.remove_effect_by_name?.('gg-genie-minimize'); } catch (_e) {}
        const effect = new GGGenieEffect({
            icon,
            reverse,
            options: {...this._options, side},
            logger: this._logger,
            onComplete: () => this._complete(actor, kind),
        });
        actor.add_effect_with_name('gg-genie-minimize', effect);
        return effect;
    }
}
