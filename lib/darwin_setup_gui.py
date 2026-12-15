"""Clickable setup for the Darwin Glass installer."""

import os
import shutil
import subprocess
import sys
from pathlib import Path


CREDIT = "Made by R316N-BD · github.com/R316N-BD/DarwinGlass"
APP_ID = "io.github.r316n_bd.DarwinGlass"
ICON_DIR = Path(__file__).resolve().parents[1] / "assets" / "icons"


def apply_app_icon(window, gtk):
    """Use the Darwin Glass picture as this window's icon. The icon lives in the repo, not in the system."""
    from gi.repository import Gdk
    theme = gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    theme.add_search_path(str(ICON_DIR))
    window.set_icon_name(APP_ID)
    return gtk.Image.new_from_icon_name(APP_ID)


class GuiUnavailable(RuntimeError):
    """The chooser needs GTK and a graphical session."""


def install_arguments(mode, appearance, palette, effect, widgets, *,
                      spotlight, keep_wallpaper, reduced_motion, flatpak, qt, greeter,
                      replace_old=False, dock="auto", edge_glow=False, solid=False,
                      genie=True, wobbly=True, control_center=True):
    args = ["install", "--full", "--palette", palette, "--effect", effect, "--widgets", widgets]
    if not control_center:
        args.append("--no-control-center")
    # Full turns both on, so only a switch turned off needs saying.
    if not genie:
        args.append("--no-genie")
    if not wobbly:
        args.append("--no-wobbly")
    if solid:
        args.append("--solid")
    if edge_glow:
        args.append("--edge-glow")
    if mode == "desktop":
        args.append("--no-system")
    if appearance == "light":
        args.append("--light")
    if not spotlight:
        args.append("--no-spotlight")
    if keep_wallpaper:
        args.append("--keep-wallpaper")
    if reduced_motion:
        args.append("--reduced-motion")
    if not flatpak:
        args.append("--no-flatpak-gtk")
    if not qt:
        args.append("--no-qt-theme")
    if not greeter:
        args.append("--no-greeter")
    if replace_old:
        args.append("--replace-old")
    if dock != "auto":
        args.extend(("--dock", dock))
    return args


def terminal_command(script, args):
    return terminal_argv([sys.executable, str(script), *args])


def terminal_argv(argv):
    """Open any command in a terminal so sudo prompts and progress are visible."""
    # Keep the output available for inspection after the command finishes.
    interactive = '"$@"; result=$?; printf "\\nPress Enter to close this terminal. "; read -r; exit "$result"'
    command = ["bash", "-c", interactive, "darwin-glass", *argv]
    for name, options in (
        ("ptyxis", ("--new-window", "--")),
        ("gnome-terminal", ("--",)),
        ("kgx", ("--",)),
        ("xdg-terminal-exec", ("--",)),
    ):
        terminal = shutil.which(name)
        if terminal:
            return [terminal, *options, *command]
    raise RuntimeError("Install a terminal such as GNOME Terminal or run setup --terminal.")


def load_gtk():
    """Import GTK 4 for the Darwin Glass window, or explain what is missing."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise GuiUnavailable("Open Darwin Glass from your GNOME desktop to use the window.")
    # The window needs no accelerated graphics.
    os.environ.setdefault("GSK_RENDERER", "cairo")
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk, Gtk
    except (ImportError, ValueError) as error:
        raise GuiUnavailable("The Darwin Glass window requires python3-gi and gir1.2-gtk-4.0.") from error
    if not Gtk.init_check() or Gdk.Display.get_default() is None:
        raise GuiUnavailable("The Darwin Glass window could not open a display.")
    return Gtk


def launch_setup(script, read_state, has_old_files, start="setup"):
    """One window with two tabs: Setup (choose your desktop) and Guide (step by step)."""
    from darwin_app import launch
    return launch(Path(script), read_state, has_old_files, start=start)


def setup_page(Gtk, script, state, has_old_files, close_window):
    """The Setup tab. chosen_arguments() gives the install command for the choices, or None."""

    class SetupPage(Gtk.ScrolledWindow):
        def __init__(self):
            super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
            self.form = None
            self.content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                                   margin_top=24, margin_bottom=24, margin_start=24, margin_end=24)
            self.set_child(self.content)
            self.status = Gtk.Label(xalign=0, wrap=True)
            if state:
                self._installed()
            else:
                self._choices()
            self.content.append(self.status)
            footer = Gtk.Label(label=CREDIT, xalign=0.5, margin_top=12)
            footer.add_css_class("dim-label")
            self.content.append(footer)

        def _heading(self, title):
            heading = Gtk.Label(label=title, xalign=0)
            heading.add_css_class("title-2")
            self.content.append(heading)

        def _choices(self):
            self._heading("Choose your desktop")
            self.form = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            self.form.add_css_class("boxed-list")
            self.content.append(self.form)
            self.mode = self._dropdown("Install type", ("Desktop only", "Full install"))
            self.appearance = self._dropdown("Appearance", ("Dark", "Light"))
            self.palette = self._dropdown("Colors", ("iPhone-inspired", "Ubuntu", "Cyber"))
            self.effect = self._dropdown("Surface effect", ("3D Holographic", "Glass", "3D Tilt", "Holographic"))
            self.dock = self._dropdown("Dock", ("Tahoe (automatic)", "Golden Gate"))
            self.widgets = self._dropdown("Desktop widgets", ("Clock and calendar", "Clock", "Calendar", "None"))
            self.solid = self._switch("Solid glass (easier to read)", True)
            self.spotlight = self._switch("Spotlight", True)
            self.control_center = self._switch("macOS Control Center", True)
            self.edge_glow = self._switch("Screen-edge glow when Overview opens", True)
            self.genie = self._switch("Genie effect when minimizing", True)
            self.wobbly = self._switch("Wobbly windows while dragging", True)
            self.keep = self._switch("Keep my wallpaper", False)
            self.motion = self._switch("Reduced motion", False)
            self.flatpak = self._switch("Theme Flatpak apps", True)
            self.qt = self._switch("Theme Qt apps with Kvantum", True)
            self.greeter = self._switch("Theme the Ubuntu login screen", True)
            self.mode.connect("notify::selected", self._sync_install_mode)
            self._sync_install_mode()
            self.replace_old = None
            if has_old_files():
                self.replace_old = self._switch("Back up and replace old Darwin Glass files", True)
            self._button("Install", self._install, suggested=True)
            self.status.set_text("The installer opens a terminal for progress and sudo prompts. "
                                 "The Guide tab installs these same choices, plus the boot splash.")

        def _sync_install_mode(self, *_):
            self.greeter.set_sensitive(self.mode.get_selected() == 1)

        def _installed(self):
            if state["phase"] == "installed":
                self._heading("Darwin Glass is installed")
                self._button("Open Appearance Settings", self._open_settings, suggested=True)
                self._button("Sync Ubuntu sign-in screen", lambda *_: self._run_terminal(["sync-greeter"]))
                self._button("Check for updates", lambda *_: self._run_terminal(["check-updates"]))
                self.content.append(Gtk.Label(
                    label="Install update gets the latest Darwin Glass from GitHub and reinstalls it "
                          "with the options from your last install, including the login screen and "
                          "boot splash.", xalign=0, wrap=True))
                self._button("Install update", self._install_update)
            else:
                self._heading("Restore the previous desktop")
            label = Gtk.Label(label="Restore your previous desktop before choosing a different preset.",
                              xalign=0, wrap=True)
            self.content.append(label)
            self._button("Restore previous desktop", lambda *_: self._run_terminal(["remove"]))

        def _row(self, label, control):
            row = Gtk.ListBoxRow(activatable=False, selectable=False)
            box = Gtk.Box(spacing=12, margin_top=8, margin_bottom=8, margin_start=12, margin_end=12)
            row.set_child(box)
            box.append(Gtk.Label(label=label, xalign=0, hexpand=True))
            control.update_property([Gtk.AccessibleProperty.LABEL], [label])
            box.append(control)
            self.form.append(row)
            return control

        def _dropdown(self, label, entries):
            dropdown = Gtk.DropDown.new_from_strings(entries)
            dropdown.set_size_request(175, -1)
            return self._row(label, dropdown)

        def _switch(self, label, active):
            return self._row(label, Gtk.Switch(active=active, valign=Gtk.Align.CENTER))

        def _button(self, label, handler, *, suggested=False):
            button = Gtk.Button(label=label, halign=Gtk.Align.END)
            if suggested:
                button.add_css_class("suggested-action")
            button.connect("clicked", handler)
            self.content.append(button)

        def chosen_arguments(self):
            if self.form is None:
                return None
            return install_arguments(
                ("desktop", "full")[self.mode.get_selected()],
                ("dark", "light")[self.appearance.get_selected()],
                ("iphone", "ubuntu", "cyber")[self.palette.get_selected()],
                ("3d-holographic", "glass", "tilt", "holographic")[self.effect.get_selected()],
                ("both", "clock", "calendar", "none")[self.widgets.get_selected()],
                spotlight=self.spotlight.get_active(), control_center=self.control_center.get_active(),
                keep_wallpaper=self.keep.get_active(),
                reduced_motion=self.motion.get_active(), flatpak=self.flatpak.get_active(),
                qt=self.qt.get_active(), greeter=self.greeter.get_active(),
                replace_old=self.replace_old is not None and self.replace_old.get_active(),
                dock=("auto", "golden-gate")[self.dock.get_selected()],
                edge_glow=self.edge_glow.get_active(),
                solid=self.solid.get_active(),
                genie=self.genie.get_active(),
                wobbly=self.wobbly.get_active(),
            )

        def _install(self, _button):
            self._run_terminal(self.chosen_arguments())

        def _install_update(self, _button):
            try:
                subprocess.Popen(terminal_argv(["bash", str(script.parent / "install.sh"), "update"]),
                                 cwd=script.parent)
            except (OSError, RuntimeError) as error:
                self.status.set_text(str(error))
                return
            close_window()

        def _run_terminal(self, args):
            try:
                subprocess.Popen(terminal_command(script, args))
            except (OSError, RuntimeError) as error:
                self.status.set_text(str(error))
                return
            close_window()

        def _open_settings(self, _button):
            try:
                subprocess.Popen([sys.executable, str(script), "settings"])
            except OSError as error:
                self.status.set_text(str(error))
                return
            # Keep this window open: the Guide tab and the update buttons stay one click away.
            self.status.set_text("Opened Appearance Settings in its own window.")

    return SetupPage()
