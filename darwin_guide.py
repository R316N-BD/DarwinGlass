"""A step-by-step Darwin Glass guide: packages, desktop, sign-in screen, boot splash, restart.

Each step explains what it does and why, then runs one command in a visible terminal,
so sudo prompts and progress are never hidden. Steps are plain data so they can be
tested without a graphical session.
"""

from dataclasses import dataclass
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from darwin_setup_gui import APP_ID, CREDIT, GuiUnavailable, apply_app_icon, terminal_argv


@dataclass(frozen=True)
class Step:
    key: str
    title: str
    why: str
    argv: tuple | None          # None for a step that only shows information
    optional: bool = False
    needs: str | None = None    # a command that must exist before this step can work
    in_chain: bool = False      # included in "Run everything"


# Everything the installer needs from Ubuntu, plus the boot splash tools and the fonts the README names.
PACKAGES = (
    "git", "bash", "tar", "xz-utils", "dconf-cli", "libglib2.0-bin", "libglib2.0-dev-bin",
    "gtk-update-icon-cache", "python3", "python3-gi", "python3-gi-cairo", "gir1.2-gtk-4.0",
    "fontconfig", "fonts-inter", "fonts-jetbrains-mono", "plymouth", "initramfs-tools",
)


def steps(python=None):
    """The guide, in order. Commands run from the Darwin Glass folder."""
    python = python or sys.executable
    installer = (python, "darwin-glass.py")
    return (
        Step("update", "Get the latest Darwin Glass",
             "Downloads the newest version from GitHub before anything is installed, so the steps "
             "below use current code. If you have local edits, the download is skipped and the "
             "steps continue with what you have.",
             ("git", "pull", "--ff-only"), optional=True, in_chain=True),
        Step("check", "Check this computer",
             "Shows what Darwin Glass already has installed, so you know where you are before "
             "changing anything.",
             (*installer, "status"), optional=True, in_chain=True),
        Step("packages", "Install the system packages",
             "The boot splash needs Ubuntu's Plymouth package. The login-screen tools need the GLib "
             "build tools. Nothing here changes your look yet.",
             ("sudo", "apt-get", "install", "--yes", *PACKAGES), in_chain=True),
        Step("desktop", "Install the Darwin Glass desktop",
             "Applies the desktop theme, the menu bar, the widgets, the dock and the glow. "
             "Weather is off by default because it needs your city. Use Advanced setup to turn it on.",
             (*installer, "install", "--full", "--widgets", "both", "--solid", "--edge-glow",
              "--replace-old"),
             in_chain=True),
        Step("greeter", "Refresh the login screen (optional)",
             "Applies your current palette to the Ubuntu sign-in screen. Run it again after changing "
             "colors. Skip it if your system has no supported sign-in theme.",
             (*installer, "sync-greeter"), optional=True, in_chain=True),
        Step("splash", "Install the boot splash",
             "Backs up your current boot files first, then sets your picture as the boot splash. "
             "A failed install restores the backup automatically.",
             ("sudo", python, "darwin-splash.py", "install"), needs="update-initramfs",
             in_chain=True),
        Step("restart", "Restart to see it",
             "The boot splash and the sign-in screen appear on the next restart. The desktop "
             "desktop changes apply the first time you sign in after the restart.",
             None),
    )


# 'systemctl reboot -i' restarts even when an app holds a restart inhibitor (for example a
# session that is still saving). The button runs it in a visible terminal, so any password
# prompt from polkit is shown there instead of failing silently.
RESTART_COMMAND = ("systemctl", "reboot", "-i")


def python_for_guide():
    return sys.executable


def automatic_checks_on():
    """True when the daily update-check timer is installed."""
    from darwin_updates import UNIT, USER_UNITS
    return (USER_UNITS / f"{UNIT}.timer").exists()


def chained_argv(all_steps):
    """Everything in one terminal, with one password prompt.

    'sudo -v' asks for your password once. A background loop then refreshes that approval
    every 50 seconds, so a long install doesn't ask again when sudo's timeout runs out.
    The loop stops when the terminal session ends. Required steps stop the chain on
    failure. Optional steps (the status check and the login screen) are reported and skipped.
    """
    chain = [step for step in all_steps if step.in_chain and step.argv]
    if not chain:
        raise ValueError("Nothing to run.")
    keep_approval = ("(while true; do sudo -n true; sleep 50; done) >/dev/null 2>&1 & "
                     "keeper=$!; trap 'kill $keeper 2>/dev/null' EXIT")
    # A failed package-list refresh should not stop the install; the next steps report real problems.
    commands = ["(sudo apt-get update || echo 'Could not refresh the package list. Continuing.')"]
    for step in chain:
        command = shlex.join(step.argv)
        if step.optional:
            commands.append(f"({command} || echo 'Skipped: {step.title}')")
        else:
            commands.append(command)
    return ["bash", "-c", "sudo -v || exit 1; " + keep_approval + "; " + " && ".join(commands)]


def missing_for(step):
    """Return the required command if it is not installed, otherwise None."""
    if step.needs and shutil.which(step.needs) is None:
        return step.needs
    return None


def launch_guide(root=None):
    root = Path(root or Path(__file__).resolve().parent)
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise GuiUnavailable("Open the guide from your GNOME desktop to use it.")
    os.environ.setdefault("GSK_RENDERER", "cairo")
    try:
        import gi

        gi.require_version("Gtk", "4.0")
        from gi.repository import Gtk
    except (ImportError, ValueError) as error:
        raise GuiUnavailable("The guide requires python3-gi and gir1.2-gtk-4.0.") from error
    if not Gtk.init_check():
        raise GuiUnavailable("The guide could not open a display.")

    all_steps = steps()

    def open_in_terminal(argv):
        try:
            subprocess.Popen(terminal_argv(list(argv)), cwd=root)
        except (OSError, RuntimeError) as error:
            return str(error)
        return None

    class GuideWindow(Gtk.ApplicationWindow):
        def __init__(self, application):
            super().__init__(application=application, title="Darwin Glass Guide",
                             default_width=560, default_height=520)
            header = Gtk.HeaderBar()
            self.set_titlebar(header)
            icon = apply_app_icon(self, Gtk)
            icon.set_pixel_size(20)
            header.pack_start(icon)
            self.index = 0
            self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14,
                               margin_top=24, margin_bottom=24, margin_start=24, margin_end=24)
            self.set_child(self.box)
            self._show()

        def _clear(self):
            child = self.box.get_first_child()
            while child is not None:
                self.box.remove(child)
                child = self.box.get_first_child()

        def _label(self, text, *, css=None, wrap=True):
            label = Gtk.Label(label=text, xalign=0, wrap=wrap)
            if css:
                label.add_css_class(css)
            self.box.append(label)
            return label

        def _show(self):
            self._clear()
            step = all_steps[self.index]
            total = len(all_steps)
            self._label(f"Step {self.index + 1} of {total}", css="dim-label")
            self._label(step.title, css="title-2")
            self._label(step.why)
            if step.optional:
                self._label("Optional. You can skip this.", css="dim-label")
            self.status = self._label("", css="dim-label")
            missing = missing_for(step)
            if missing:
                self.status.set_text(
                    f"'{missing}' is not installed yet. Run the system packages step first.")

            buttons = Gtk.Box(spacing=8, halign=Gtk.Align.END)
            self.box.append(buttons)
            if self.index > 0 and step.key != "restart":
                buttons.append(self._button("Back", self._back))
            if step.argv:
                buttons.append(self._button("Run this step", lambda *_: self._run(step.argv),
                                            suggested=not missing))
            if step.key == "check":
                buttons.append(self._button("Check for updates", lambda *_: self._run(
                    [python_for_guide(), "darwin-glass.py", "check-updates"])))
                buttons.append(self._button("Run everything", self._run_everything))
            if step.key == "restart":
                buttons.append(self._button("Restart now", lambda *_: self._run(list(RESTART_COMMAND))))
            if self.index < total - 1 and step.key != "restart":
                label = "Skip" if step.optional else "Next"
                buttons.append(self._button(label, self._next))
            else:
                buttons.append(self._button("Close", lambda *_: self.close(), suggested=True))
            # Maintenance lives here too, so you never need a terminal command for it.
            upkeep = Gtk.Box(spacing=8, halign=Gtk.Align.START)
            self.box.append(upkeep)
            upkeep.append(self._button("Update Darwin Glass", self._update))
            upkeep.append(self._button(
                "Turn off automatic update checks" if automatic_checks_on()
                else "Turn on automatic update checks", self._toggle_automatic_checks))
            upkeep.append(self._button("Remove Darwin Glass", self._remove))
            footer = self._label(CREDIT, css="dim-label")
            footer.set_xalign(0.5)

        def _button(self, label, handler, *, suggested=False):
            button = Gtk.Button(label=label)
            if suggested:
                button.add_css_class("suggested-action")
            button.connect("clicked", handler)
            return button

        def _run(self, argv):
            error = open_in_terminal(argv)
            self.status.set_text(error or "Opened in a terminal. Watch it for prompts, then press Next.")

        def _run_everything(self, *_):
            # Everything runs in one terminal, so the guide goes straight to the restart step.
            error = open_in_terminal(chained_argv(all_steps))
            self.index = len(all_steps) - 1
            self._show()
            self.status.set_text(error or "Running in a terminal. Restart when it finishes.")

        def _update(self, *_):
            self._run(["bash", "install.sh", "update"])

        def _toggle_automatic_checks(self, *_):
            state = "off" if automatic_checks_on() else "on"
            self._run([python_for_guide(), "darwin-glass.py", "auto-updates", state])

        def _remove(self, *_):
            self._run([python_for_guide(), "darwin-glass.py", "remove"])

        def _next(self, *_):
            self.index = min(self.index + 1, len(all_steps) - 1)
            self._show()

        def _back(self, *_):
            self.index = max(self.index - 1, 0)
            self._show()

    app = Gtk.Application(application_id="io.github.r316n_bd.DarwinGlass.Guide")

    def activate(application):
        window = application.get_active_window() or GuideWindow(application)
        window.present()

    app.connect("activate", activate)
    return app.run([])
