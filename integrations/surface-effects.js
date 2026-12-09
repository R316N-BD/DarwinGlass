// SPDX-License-Identifier: GPL-3.0-or-later
import Clutter from 'gi://Clutter';
import St from 'gi://St';

export function attachTilt(trigger, surface) {
    if (!surface)
        return;

    const animations = St.Settings.get();
    surface.set_pivot_point(0.5, 0.5);
    trigger.track_hover = true;

    const reset = animate => {
        if (animate && animations.enable_animations) {
            surface.ease({
                rotation_angle_x: 0,
                rotation_angle_y: 0,
                duration: 150,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            });
        } else {
            surface.remove_transition('rotation-angle-x');
            surface.remove_transition('rotation-angle-y');
            surface.rotation_angle_x = 0;
            surface.rotation_angle_y = 0;
        }
    };

    trigger.connect('notify::hover', () => reset(!trigger.hover));
    trigger.connect('notify::mapped', () => {
        if (!trigger.mapped)
            reset(false);
    });
    animations.connectObject('notify::enable-animations', () => reset(false), trigger);
    trigger.connect('motion-event', (_actor, event) => {
        if (!animations.enable_animations || !trigger.hover || trigger.width <= 0 || trigger.height <= 0)
            return Clutter.EVENT_PROPAGATE;

        const [ok, x, y] = trigger.transform_stage_point(...event.get_coords());
        if (ok) {
            const centered = (point, size) => Math.max(-1, Math.min(1, 2 * point / size - 1));
            surface.rotation_angle_x = -8 * centered(y, trigger.height);
            surface.rotation_angle_y = 9 * centered(x, trigger.width);
        }
        return Clutter.EVENT_PROPAGATE;
    });
}

export function tiltDockIcon(renderer, icon, pointer, active) {
    let x = 0;
    let y = 0;
    if (active && icon.width > 0 && icon.height > 0) {
        const [ok, localX, localY] = icon.transform_stage_point(pointer[0], pointer[1]);
        if (ok) {
            x = Math.max(-1, Math.min(1, 2 * localX / icon.width - 1));
            y = Math.max(-1, Math.min(1, 2 * localY / icon.height - 1));
            renderer.set_pivot_point(0.5, 0.5);
        }
    }
    renderer.rotation_angle_x = -8 * y;
    renderer.rotation_angle_y = 9 * x;
}

export function dockFinish(effect, tint, opacity, highlighted = false) {
    if (opacity <= 0.01)
        return '';

    const color = (highlight, strength) => {
        const rgb = tint.map((channel, i) => Math.round(channel + (highlight[i] - channel) * strength));
        return `rgba(${rgb.join(',')},${opacity.toFixed(2)})`;
    };
    if (effect === 'glass') {
        const edge = (0.7 * opacity).toFixed(2);
        const halo = (0.28 * opacity).toFixed(2);
        return 'background-gradient-direction: vertical; ' +
            `background-gradient-start: ${color([186, 209, 236], 0.20)}; ` +
            `background-gradient-end: ${color([11, 15, 28], 0.12)}; ` +
            `border-top-color: rgba(216, 176, 255, ${edge}); ` +
            `border-left-color: rgba(244, 155, 189, ${edge}); ` +
            `border-right-color: rgba(255, 197, 146, ${edge}); ` +
            `border-bottom-color: rgba(134, 211, 219, ${edge}); ` +
            'box-shadow: 0 6px 8px rgba(10, 8, 17, 0.30), ' +
            `0 0 12px rgba(187, 142, 255, ${halo}); `;
    }

    if (effect === 'holographic') {
        const leading = highlighted ? [102, 172, 217] : [175, 110, 196];
        const trailing = highlighted ? [231, 146, 176] : [77, 169, 166];
        return 'background-gradient-direction: horizontal; ' +
            `background-gradient-start: ${color(leading, 0.55)}; ` +
            `background-gradient-end: ${color(trailing, 0.5)}; ` +
            'border-top-color: rgba(233, 188, 249, 0.78); ' +
            'border-left-color: rgba(249, 183, 125, 0.65); ' +
            'border-bottom-color: rgba(143, 222, 207, 0.62); ';
    }
    return 'background-gradient-direction: vertical; ' +
        `background-gradient-start: ${color([232, 213, 238], 0.25)}; ` +
        `background-gradient-end: ${color([12, 10, 22], 0.36)}; ` +
        'box-shadow: 0 9px 14px rgba(10, 8, 17, 0.44); ';
}
