// Golden Gate GNOME - compact window thumbnails for the Dock.
//
// A Clutter.Clone of the Meta.WindowActor is the exact primitive GNOME Shell's
// Overview uses for its window previews. It keeps working for minimized
// windows: Clutter paints the source texture directly, regardless of the
// source actor's visibility. If the compositor texture cannot be cloned (old
// Shell, unusual window, Wayland buffer with several planes) we fall back to
// a framed application icon so the dock item is never empty.

import Clutter from 'gi://Clutter';
import St from 'gi://St';

/**
 * Build a fixed-size framed preview for one Meta.Window.
 * @param {Meta.Window} metaWindow window to preview
 * @param {number} width frame width in px
 * @param {number} height frame height in px
 * @param {St.Icon|null} fallbackIcon optional app icon used if cloning fails
 * @param {St.Icon|null} badgeIcon optional app icon painted over a live clone
 * @returns {St.Widget} the framed thumbnail actor
 */
export function createWindowThumbnail(metaWindow, width, height, fallbackIcon = null, badgeIcon = null) {
    const frame = new St.Widget({
        style_class: 'gg-dock-minimized-preview',
        reactive: false,
        clip_to_allocation: true,
    });
    frame.set_size(width, height);

    let cloned = false;
    try {
        const source = metaWindow?.get_compositor_private?.();
        if (source) {
            const rect = metaWindow.get_buffer_rect?.() ??
                         metaWindow.get_frame_rect?.();
            const sw = Math.max(1, rect?.width || 1);
            const sh = Math.max(1, rect?.height || 1);

            const clone = new Clutter.Clone({source});
            clone.reactive = false;
            clone.set_size(sw, sh);

            // Uniform fit, letterboxed inside the frame; never overflow.
            const scale = Math.min(width / sw, height / sh);
            clone.set_scale(scale, scale);
            clone.set_position(
                Math.round((width - sw * scale) / 2),
                Math.round((height - sh * scale) / 2)
            );
            frame.add_child(clone);
            cloned = true;
        }
    } catch (_e) {
        cloned = false;
    }

    if (!cloned) {
        const size = Math.max(14, Math.round(Math.min(width, height) * 0.7));
        const icon = fallbackIcon ?? new St.Icon({
            icon_name: 'window-symbolic',
            icon_size: size,
        });
        icon.style_class = 'gg-dock-icon';
        icon.x_align = Clutter.ActorAlign.CENTER;
        icon.y_align = Clutter.ActorAlign.CENTER;
        frame.add_child(icon);
    } else if (badgeIcon) {
        // Keep the app identity visible even when the live window clone is
        // shown, so every reduced window is clearly tied to its application.
        const size = Math.max(12, Math.min(16, Math.round(height * 0.56)));
        badgeIcon.set_icon_size?.(size);
        badgeIcon.set_size(size, size);
        badgeIcon.style_class = 'gg-dock-minimized-badge';
        badgeIcon.set_position(width - size - 2, height - size - 2);
        frame.add_child(badgeIcon);
    }

    return frame;
}
