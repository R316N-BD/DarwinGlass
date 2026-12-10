// Darwin Glass Effects: a Siri-style glow around the screen edges.
// Off unless the installer (or the user) turns it on with --edge-glow.
// Everything the extension adds is removed again in disable().

import cairo from 'cairo';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

// Edge glow timing, in milliseconds. It fades in, holds while the colours move, then fades out.
const GLOW_FADE_IN_MS = 350;
const GLOW_HOLD_MS = 1400;
const GLOW_FADE_OUT_MS = 700;
const GLOW_FRAME_MS = 50;
const GLOW_WIDTH = 28;

export default class DarwinGlassEffects extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._glow = null;
        this._glowTimer = null;
        this._glowHue = 0;
        this._overviewId = null;
        this._keyBound = false;
        if (this._settings.get_boolean('glow-enabled'))
            this._enableGlow();
    }

    disable() {
        this._disableGlow();
        this._settings = null;
    }

    // ---- Siri-style edge glow ----------------------------------------------------------
    // The glow is drawn on the primary monitor's edges above all windows. It plays when
    // the Overview opens (the closest GNOME equivalent of invoking Siri) and when the
    // user presses the shortcut in the 'glow-shortcut' setting.

    _enableGlow() {
        const monitor = Main.layoutManager.primaryMonitor;
        if (!monitor)
            return;
        this._glow = new St.DrawingArea({reactive: false, opacity: 0});
        this._glow.set_size(monitor.width, monitor.height);
        this._glow.connect('repaint', area => this._paintGlow(area));
        // Only parameters the Shell accepts for addTopChrome. affectsInputRegion
        // was removed: it is rejected on current Shell versions ("Unrecognized
        // parameter"), and the glow is already non-reactive, so it never takes clicks.
        Main.layoutManager.addTopChrome(this._glow, {trackFullscreen: false});
        this._glow.set_position(monitor.x, monitor.y);

        this._overviewId = Main.overview.connect('showing', () => this.playGlow());
        Main.wm.addKeybinding('glow-shortcut', this._settings,
            Meta.KeyBindingFlags.NONE, Shell.ActionMode.NORMAL, () => this.playGlow());
        this._keyBound = true;
    }

    _disableGlow() {
        if (this._glowTimer) {
            GLib.source_remove(this._glowTimer);
            this._glowTimer = null;
        }
        if (this._overviewId) {
            Main.overview.disconnect(this._overviewId);
            this._overviewId = null;
        }
        if (this._keyBound) {
            Main.wm.removeKeybinding('glow-shortcut');
            this._keyBound = false;
        }
        if (this._glow) {
            Main.layoutManager.removeChrome(this._glow);
            this._glow.destroy();
            this._glow = null;
        }
    }

    playGlow() {
        // The shortcut can be bound while the glow is off, so check before playing.
        if (!this._glow || !this._settings.get_boolean('glow-enabled'))
            return;
        if (this._glowTimer)
            GLib.source_remove(this._glowTimer);
        const started = GLib.get_monotonic_time() / 1000;
        this._glowHue = 0;
        this._glowTimer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, GLOW_FRAME_MS, () => {
            const elapsed = GLib.get_monotonic_time() / 1000 - started;
            const total = GLOW_FADE_IN_MS + GLOW_HOLD_MS + GLOW_FADE_OUT_MS;
            if (elapsed >= total) {
                this._glow.opacity = 0;
                this._glowTimer = null;
                return GLib.SOURCE_REMOVE;
            }
            // Brightness rises, holds, and falls. The colours keep moving while it is visible.
            let level = 1;
            if (elapsed < GLOW_FADE_IN_MS)
                level = elapsed / GLOW_FADE_IN_MS;
            else if (elapsed > GLOW_FADE_IN_MS + GLOW_HOLD_MS)
                level = 1 - (elapsed - GLOW_FADE_IN_MS - GLOW_HOLD_MS) / GLOW_FADE_OUT_MS;
            this._glowHue = (this._glowHue + 0.012) % 1;
            this._glow.opacity = Math.round(255 * level);
            this._glow.queue_repaint();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _paintGlow(area) {
        const [width, height] = area.get_surface_size();
        const cr = area.get_context();
        cr.setOperator(cairo.Operator.OVER);
        const hue = this._glowHue;
        // One colour per edge, each offset around the colour wheel so the edges differ.
        const colour = offset => {
            const angle = 2 * Math.PI * (hue + offset);
            return [0.5 + 0.5 * Math.cos(angle), 0.5 + 0.5 * Math.cos(angle + 2.09),
                0.5 + 0.5 * Math.cos(angle + 4.19)];
        };
        // Each strip runs from the screen edge inwards and fades to transparent.
        const strips = [
            [0, 0, width, GLOW_WIDTH, 0, 0, 0, GLOW_WIDTH, 0.0],
            [0, height - GLOW_WIDTH, width, GLOW_WIDTH, 0, height, 0, height - GLOW_WIDTH, 0.25],
            [0, 0, GLOW_WIDTH, height, 0, 0, GLOW_WIDTH, 0, 0.5],
            [width - GLOW_WIDTH, 0, GLOW_WIDTH, height, width, 0, width - GLOW_WIDTH, 0, 0.75],
        ];
        for (const [x, y, w, h, gx0, gy0, gx1, gy1, offset] of strips) {
            const gradient = new cairo.LinearGradient(gx0, gy0, gx1, gy1);
            const [r, g, b] = colour(offset);
            gradient.addColorStopRGBA(0, r, g, b, 0.9);
            gradient.addColorStopRGBA(1, r, g, b, 0);
            cr.setSource(gradient);
            cr.rectangle(x, y, w, h);
            cr.fill();
        }
        cr.$dispose();
    }
}
