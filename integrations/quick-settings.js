// SPDX-License-Identifier: GPL-3.0-or-later
import St from 'gi://St';

export function mountSlider(item, rows) {
    const parent = item?.get_parent();
    if (!parent)
        return null;
    const index = parent.get_children().indexOf(item);
    const layout = parent.layout_manager;
    const span = layout?.get_child_meta(parent, item)?.columnSpan;
    const expand = item.x_expand;
    const menuButton = item._menuButton;
    let spacer = null;
    let visibilityId = 0;

    // Reserve the same trailing space on both tracks. GNOME can still show
    // its output-device or per-display menu when one is available.
    if (menuButton) {
        spacer = new St.Widget({style_class: 'darwin-slider-menu-spacer', visible: !menuButton.visible});
        menuButton.get_parent().add_child(spacer);
        visibilityId = menuButton.connect('notify::visible', () => {
            spacer.visible = !menuButton.visible;
        });
    }

    item.add_style_class_name('darwin-quick-slider');
    item.x_expand = true;
    parent.remove_child(item);
    rows.add_child(item);

    return () => {
        if (visibilityId)
            menuButton.disconnect(visibilityId);
        spacer?.destroy();
        item.remove_style_class_name('darwin-quick-slider');
        item.x_expand = expand;
        item.get_parent()?.remove_child(item);
        parent.insert_child_at_index(item, index);
        if (span !== undefined)
            layout.child_set_property(parent, item, 'column-span', span);
    };
}
