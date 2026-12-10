/**
 * Golden Gate GNOME - "Liquid Glass" controls for the GTK4 / libadwaita
 * preferences window.
 *
 * Adapted from the two supplied web demos (liquid toggle switch + liquid
 * glass range slider). SVG goo filters, GSAP and view timelines do not exist
 * in GTK, so the liquid behaviour is reproduced with GTK CSS primitives:
 *   - a rounded translucent track with a specular inner border;
 *   - a gold gradient fill (GG token accent) instead of the demo's green;
 *   - a white knob that stretches and changes shading while pressed, which
 *     is the closest GTK equivalent of the goo/bounce transition.
 *
 * Loaded by prefs.js through Gtk.CssProvider. Keep class names in sync.
 */
export const GG_PREFS_CSS = `
/* ---------------------------------------------------------------- switch */
switch.gg-liquid-switch {
    min-width: 52px;
    min-height: 30px;
    border-radius: 9999px;
    border: 1px solid rgba(255, 255, 255, 0.16);
    background-color: rgba(24, 21, 19, 0.62);
    background-clip: padding-box;
    box-shadow: inset 0 1px 2px rgba(255, 255, 255, 0.10),
                inset 0 -1px 3px rgba(0, 0, 0, 0.28);
    transition: background-color 200ms cubic-bezier(0.25, 0.46, 0.45, 0.94),
                box-shadow 200ms cubic-bezier(0.25, 0.46, 0.45, 0.94);
}

switch.gg-liquid-switch:hover {
    background-color: rgba(38, 33, 28, 0.72);
}

switch.gg-liquid-switch:checked {
    background-image: linear-gradient(135deg, #F5D27A 0%, #F5B041 45%, #C98A1F 100%);
    background-color: #F5B041;
    border-color: rgba(255, 248, 236, 0.45);
    box-shadow: inset 0 1px 2px rgba(255, 255, 255, 0.45),
                inset 0 -1px 3px rgba(120, 74, 10, 0.35),
                0 2px 10px rgba(245, 176, 65, 0.28);
}

switch.gg-liquid-switch > slider {
    min-width: 24px;
    min-height: 24px;
    margin: 2px -4px 2px 2px;
    border-radius: 9999px;
    border: 1px solid rgba(255, 255, 255, 0.65);
    background-color: #ffffff;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35),
                0 4px 10px rgba(0, 0, 0, 0.18);
    transition: min-width 200ms cubic-bezier(0.25, 0.46, 0.45, 0.94),
                margin 200ms cubic-bezier(0.25, 0.46, 0.45, 0.94),
                background-color 200ms cubic-bezier(0.25, 0.46, 0.45, 0.94);
}

switch.gg-liquid-switch:checked > slider {
    margin: 2px 2px 2px -4px;
}

/* The "goo" stretch: the knob elongates while the pointer is down. */
switch.gg-liquid-switch:active > slider {
    min-width: 32px;
    background-color: #fff8ec;
}

switch.gg-liquid-switch:checked:active > slider {
    background-color: rgba(255, 248, 236, 0.92);
}

switch.gg-liquid-switch:disabled {
    filter: opacity(0.45);
}

/* ----------------------------------------------------------------- scale */
scale.gg-liquid-scale {
    min-height: 30px;
    padding: 10px 0;
}

scale.gg-liquid-scale > trough {
    min-height: 10px;
    border-radius: 9999px;
    border: 1px solid rgba(255, 255, 255, 0.16);
    background-color: rgba(24, 21, 19, 0.62);
    background-clip: padding-box;
    box-shadow: inset 0 1px 2px rgba(255, 255, 255, 0.10),
                inset 0 -1px 3px rgba(0, 0, 0, 0.30);
}

scale.gg-liquid-scale > trough highlight {
    border-radius: 9999px;
    background-image: linear-gradient(90deg, #C98A1F 0%, #F5B041 70%, #F5D27A 100%);
    box-shadow: inset 0 1px 2px rgba(255, 255, 255, 0.38);
}

scale.gg-liquid-scale > trough > slider {
    min-width: 20px;
    min-height: 20px;
    margin: -5px;
    border-radius: 9999px;
    border: 1px solid rgba(255, 255, 255, 0.70);
    background-color: #ffffff;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.38),
                0 4px 10px rgba(0, 0, 0, 0.20);
    transition: min-width 180ms cubic-bezier(0.25, 0.46, 0.45, 0.94),
                background-color 180ms cubic-bezier(0.25, 0.46, 0.45, 0.94);
}

scale.gg-liquid-scale > trough > slider:hover {
    background-color: #fff8ec;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.42),
                0 6px 14px rgba(0, 0, 0, 0.26);
}

/* Same stretch language as the switch, plus a gold-tinted wet highlight. */
scale.gg-liquid-scale > trough > slider:active {
    min-width: 28px;
    background-color: rgba(255, 248, 236, 0.92);
    box-shadow: inset 0 1px 2px rgba(255, 255, 255, 0.80),
                inset 0 -1px 2px rgba(245, 176, 65, 0.55),
                0 2px 8px rgba(0, 0, 0, 0.30);
}

scale.gg-liquid-scale:disabled > trough > slider {
    filter: opacity(0.45);
}

/* Numeric readout next to a liquid scale. */
label.gg-liquid-value {
    font-feature-settings: "tnum";
    min-width: 3.6em;
    color: #f5b041;
    font-weight: 700;
}
`;
