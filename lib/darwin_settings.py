"""GTK window for journal-managed Darwin Glass appearance options."""

import subprocess

from darwin_preferences import FIELDS, GG, GLASS_OPACITY_KEYS, GLASS_SWITCH_KEYS, WIDGETS


def launch(preferences, wallpaper):
    try:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Gdk", "4.0")
        gi.require_foreign("cairo")
        from gi.repository import Gdk, Gtk
    except (ImportError, ValueError) as error:
        raise RuntimeError("Settings requires GTK 4, python3-gi, and python3-gi-cairo.") from error

    if not Gtk.init_check() or Gdk.Display.get_default() is None:
        raise RuntimeError("Settings needs a graphical GNOME session.")

    class SettingsWindow(Gtk.ApplicationWindow):
        def __init__(self, application):
            super().__init__(application=application, title="Darwin Glass Settings",
                             default_width=860, default_height=600)
            self.add_css_class("darwin-settings")
            self.snapshot = None
            self.draft = {}
            self.controls = {}
            self.glass_scale = None
            self.updating = False

            header = Gtk.HeaderBar()
            header.set_title_widget(Gtk.Label(label="Darwin Glass Settings"))
            self.set_titlebar(header)

            root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            self.set_child(root)
            scroll = Gtk.ScrolledWindow(vexpand=True)
            root.append(scroll)
            content = Gtk.Box(spacing=24, margin_top=24, margin_bottom=24,
                              margin_start=24, margin_end=24)
            scroll.set_child(content)

            preview_column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
            preview_column.set_size_request(230, -1)
            heading = Gtk.Label(label="Desktop preview", xalign=0)
            heading.add_css_class("title-3")
            preview_column.append(heading)
            preview = Gtk.Overlay(overflow=Gtk.Overflow.HIDDEN)
            preview.add_css_class("darwin-preview")
            preview_column.append(preview)
            picture = Gtk.Picture.new_for_filename(str(wallpaper))
            picture.set_content_fit(Gtk.ContentFit.COVER)
            picture.set_can_shrink(True)
            picture.update_property([Gtk.AccessibleProperty.LABEL], ["Darwin Glass coastal wallpaper"])
            preview.set_child(picture)
            self.canvas = Gtk.DrawingArea(content_width=360, content_height=244)
            self.canvas.set_draw_func(self._draw)
            preview.add_overlay(self.canvas)
            preview.set_measure_overlay(self.canvas, True)
            caption = Gtk.Label(label="Changes appear here before you apply them.", xalign=0, wrap=True)
            caption.add_css_class("dim-label")
            preview_column.append(caption)
            content.append(preview_column)

            self.groups = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
            self.groups.set_size_request(300, -1)
            content.append(self.groups)

            self.message = Gtk.Label(xalign=0, wrap=True, margin_start=24, margin_end=24,
                                     margin_top=8, margin_bottom=8)
            root.append(self.message)

            actions = Gtk.ActionBar()
            root.append(actions)
            self.reload_button = self._button("Reload", self._reload)
            self.defaults_button = self._button("Restore preset defaults", self._defaults)
            self.revert_button = self._button("Revert", self._revert)
            self.apply_button = self._button("Apply", self._apply)
            self.apply_button.add_css_class("suggested-action")
            actions.pack_start(self.reload_button)
            actions.pack_start(self.defaults_button)
            actions.pack_end(self.apply_button)
            actions.pack_end(self.revert_button)
            self._reload()

        def _button(self, title, handler):
            button = Gtk.Button(label=title)
            button.connect("clicked", handler)
            return button

        def _configure_rows(self):
            while child := self.groups.get_first_child():
                self.groups.remove(child)
            self.controls.clear()
            self.glass_scale = None

            sections = (
                ("Dock and panel", GG, lambda key: key.startswith(GG) and key not in GLASS_SWITCH_KEYS),
                ("Glass surfaces", None, lambda key: key in GLASS_SWITCH_KEYS),
                ("Desktop widgets", WIDGETS, lambda key: key.startswith(WIDGETS)),
            )
            for name, marker, belongs in sections:
                title = Gtk.Label(label=name, xalign=0)
                title.add_css_class("title-3")
                self.groups.append(title)
                group = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
                group.add_css_class("boxed-list")
                self.groups.append(group)
                if marker == GG and all(key in self.snapshot.current for key in GLASS_OPACITY_KEYS):
                    group.append(self._glass_opacity_row())
                for key in self.snapshot.current:
                    if belongs(key):
                        group.append(self._row(key))
                if not group.get_first_child():
                    if marker == WIDGETS:
                        message = "Enable the clock or calendar in setup to control them here."
                    elif marker is None:
                        message = "Reinstall Darwin Glass to add per-surface glass switches."
                    else:
                        message = "Reload the active preset to edit these controls."
                    label = Gtk.Label(label=message, xalign=0, wrap=True,
                                      margin_start=12, margin_end=12, margin_top=10, margin_bottom=10)
                    group.append(label)

        def _glass_opacity_row(self):
            row = Gtk.ListBoxRow(activatable=False, selectable=False)
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4,
                          margin_start=12, margin_end=12, margin_top=10, margin_bottom=10)
            row.set_child(box)
            self.glass_label = Gtk.Label(label="Glass opacity", xalign=0)
            box.append(self.glass_label)
            self.glass_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.01)
            self.glass_scale.set_draw_value(True)
            self.glass_scale.set_format_value_func(lambda _scale, value: f"{value:.0%}")
            self.glass_scale.add_mark(0, Gtk.PositionType.BOTTOM, "Clear")
            self.glass_scale.add_mark(1, Gtk.PositionType.BOTTOM, "Tinted")
            self.glass_scale.update_property([Gtk.AccessibleProperty.LABEL], ["Dock and panel glass opacity"])
            self.glass_scale.connect("value-changed", self._change_glass_opacity)
            box.append(self.glass_scale)
            return row

        def _change_glass_opacity(self, scale):
            if self.updating:
                return
            value = round(scale.get_value(), 2)
            self._set_draft({**self.draft, **dict.fromkeys(GLASS_OPACITY_KEYS, value)})

        def _row(self, key):
            field = FIELDS[key]
            row = Gtk.ListBoxRow(activatable=False, selectable=False)
            box = Gtk.Box(spacing=12, margin_start=12, margin_end=12,
                          margin_top=7, margin_bottom=7)
            row.set_child(box)
            label = Gtk.Label(label=field.label, xalign=0, hexpand=True)
            box.append(label)
            if field.kind == "switch":
                control = Gtk.Switch(valign=Gtk.Align.CENTER)
                control.connect("notify::active", self._changed, key)
            elif field.kind == "color":
                control = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(with_alpha=False),
                                                valign=Gtk.Align.CENTER)
                control.connect("notify::rgba", self._changed, key)
            else:
                control = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, field.minimum,
                                                  field.maximum, field.step)
                control.set_size_request(116, -1)
                control.set_draw_value(True)
                if field.kind == "decimal":
                    control.connect("value-changed", self._changed_value, key)
                    control.set_format_value_func(lambda _scale, value: f"{value:.0%}")
                else:
                    control.set_digits(0)
                    control.connect("value-changed", self._changed_value, key)
            label.set_mnemonic_widget(control)
            control.update_property([Gtk.AccessibleProperty.LABEL], [field.label])
            box.append(control)
            self.controls[key] = control
            return row

        def _changed_value(self, control, key):
            self._changed(control, None, key)

        def _changed(self, control, _property, key):
            if self.updating:
                return
            kind = FIELDS[key].kind
            if kind == "switch":
                value = control.get_active()
            elif kind == "color":
                rgba = control.get_rgba()
                value = "#" + "".join(f"{round(part * 255):02x}" for part in (rgba.red, rgba.green, rgba.blue))
            elif kind == "integer":
                value = round(control.get_value())
            else:
                value = round(control.get_value(), 2)
            self.draft[key] = value
            self._refresh()

        def _set_draft(self, values):
            self.draft = values.copy()
            self.updating = True
            try:
                for key, value in values.items():
                    control = self.controls[key]
                    kind = FIELDS[key].kind
                    if kind == "switch":
                        control.set_active(value)
                    elif kind == "color":
                        rgba = Gdk.RGBA()
                        rgba.parse(value)
                        control.set_rgba(rgba)
                    else:
                        control.set_value(value)
            finally:
                self.updating = False
            self._refresh()

        def _refresh(self):
            if self.glass_scale is not None:
                dock, panel = (self.draft[key] for key in GLASS_OPACITY_KEYS)
                self.updating = True
                try:
                    self.glass_scale.set_value((dock + panel) / 2)
                    self.glass_label.set_text("Glass opacity" if dock == panel else "Glass opacity · Mixed")
                finally:
                    self.updating = False
            changed = bool(self.snapshot and self.draft != self.snapshot.current)
            self.apply_button.set_sensitive(changed)
            self.revert_button.set_sensitive(changed)
            self.defaults_button.set_sensitive(bool(self.snapshot and self.draft != self.snapshot.defaults))
            self.canvas.queue_draw()

        def _show_message(self, text, error=False):
            self.message.set_text(text)
            if error:
                self.message.add_css_class("error")
            else:
                self.message.remove_css_class("error")

        def _reload(self, _button=None):
            try:
                self.snapshot = preferences.load()
            except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as error:
                self.snapshot = None
                self.controls.clear()
                self.glass_scale = None
                while child := self.groups.get_first_child():
                    self.groups.remove(child)
                self._set_draft({})
                self._show_message(str(error), error=True)
                return
            if self.controls.keys() != self.snapshot.current.keys():
                self._configure_rows()
            self._set_draft(self.snapshot.current)
            self._show_message("")

        def _apply(self, _button):
            try:
                self.snapshot = preferences.apply(self.snapshot, self.draft)
            except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as error:
                self._show_message(str(error), error=True)
                return
            if self.controls.keys() != self.snapshot.current.keys():
                self._configure_rows()
            self._set_draft(self.snapshot.current)
            self._show_message("Appearance updated.")

        def _revert(self, _button):
            self._set_draft(self.snapshot.current)
            self._show_message("Unapplied changes reverted.")

        def _defaults(self, _button):
            self._set_draft(self.snapshot.defaults)
            self._show_message("Preset defaults are ready to apply.")

        def _draw(self, _area, ctx, width, height):
            preview(self.draft, ctx, width, height)

    class SettingsApplication(Gtk.Application):
        def __init__(self):
            super().__init__(application_id="io.github.r316n_bd.DarwinGlass.Settings")

        def do_activate(self):
            window = self.get_active_window()
            if window is None:
                provider = Gtk.CssProvider()
                provider.load_from_data(b"""
                    .darwin-settings .title-3 { font-weight: 700; font-size: 1.1em; }
                    .darwin-preview { background: #122338; border-radius: 12px; }
                    .boxed-list { border-radius: 10px; }
                    .boxed-list row:not(:last-child) { border-bottom: 1px solid alpha(currentColor, 0.13); }
                """)
                Gtk.StyleContext.add_provider_for_display(
                    Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
                window = SettingsWindow(self)
            window.present()

    return SettingsApplication().run([])


def card(ctx, x, y, width, height, radius, color):
    ctx.new_sub_path()
    ctx.arc(x + width - radius, y + radius, radius, -1.5708, 0)
    ctx.arc(x + width - radius, y + height - radius, radius, 0, 1.5708)
    ctx.arc(x + radius, y + height - radius, radius, 1.5708, 3.14159)
    ctx.arc(x + radius, y + radius, radius, 3.14159, 4.71239)
    ctx.close_path()
    ctx.set_source_rgba(*color)
    ctx.fill_preserve()
    ctx.set_source_rgba(0.83, 0.91, 0.99, 0.34)
    ctx.set_line_width(1)
    ctx.stroke()


def preview(values, ctx, width, height):
    if width < 100 or height < 100:
        return
    panel_opacity = values.get(GG + "topbar-opacity", 0.45)
    panel_blur = values.get(GG + "topbar-blur-sigma", 30)
    ctx.rectangle(0, 0, width, 23)
    ctx.set_source_rgba(0.1, 0.19, 0.28, min(1, panel_opacity + panel_blur / 500))
    ctx.fill()
    ctx.set_source_rgba(0.96, 0.98, 1, 1)
    ctx.set_font_size(10)
    ctx.move_to(12, 15)
    ctx.show_text("Desktop")

    y = 37
    for widget, title in (("show-clock", "9:41"), ("show-calendar", "Calendar")):
        if not values.get(WIDGETS + widget):
            continue
        card(ctx, 12, y, 92, 39, 9, (0.13, 0.25, 0.36, 0.83))
        ctx.set_source_rgb(0.95, 0.98, 1)
        ctx.set_font_size(14 if widget == "show-clock" else 10)
        ctx.move_to(23, y + 24)
        ctx.show_text(title)
        y += 45

    size = min((width - 32) / 7, values.get(GG + "dock-icon-size", 44) * 0.62)
    dock_width = size * 6 + 16
    x = (width - dock_width) / 2
    y = height - size - 18
    tint = values.get(GG + "dock-liquid-glass-color", "#152a40")
    color = tuple(int(tint[i:i + 2], 16) / 255 for i in (1, 3, 5))
    opacity = values.get(GG + "dock-liquid-glass-alpha", 0.45)
    blur = values.get(GG + "dock-blur-sigma", 16)
    card(ctx, x, y, dock_width, size + 10, min(13, size / 2), (*color, min(1, opacity + blur / 500)))
    swatches = ((0.24, 0.65, 0.83), (0.95, 0.56, 0.41), (0.89, 0.93, 0.95),
                (0.44, 0.68, 0.61), (0.27, 0.34, 0.43), (0.77, 0.86, 0.93))
    for index, swatch in enumerate(swatches):
        card(ctx, x + 10 + size * index, y + 5, size - 4, size - 2,
             min(6, (size - 4) / 3), (*swatch, 0.99))
