"""The Darwin Glass window: Setup and Guide as two tabs of one window.

Setup is where you choose your desktop (effect, colours, dock, widgets...). Guide walks
through packages, desktop, sign-in screen, boot splash and restart, and its desktop step
installs the choices from the Setup tab, so you choose once and can still go step by step.
"""

from darwin_guide import guide_page
from darwin_setup_gui import APP_ID, apply_app_icon, load_gtk, setup_page

TABS = (("setup", "Setup"), ("guide", "Guide"))


def launch(script, read_state, has_old_files, start="setup"):
    Gtk = load_gtk()
    state = read_state()
    root = script.parent

    class DarwinGlassWindow(Gtk.ApplicationWindow):
        def __init__(self, application):
            super().__init__(application=application, title="Darwin Glass",
                             default_width=580, default_height=640)
            header = Gtk.HeaderBar()
            icon = apply_app_icon(self, Gtk)
            icon.set_pixel_size(20)
            header.pack_start(icon)
            self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
            header.set_title_widget(Gtk.StackSwitcher(stack=self.stack))
            self.set_titlebar(header)
            self.set_child(self.stack)

            self.setup = setup_page(Gtk, script, state, has_old_files, self.close)
            self.guide = guide_page(Gtk, root, self.setup.chosen_arguments)
            self.stack.add_titled(self.setup, "setup", "Setup")
            self.stack.add_titled(self.guide, "guide", "Guide")
            # Rebuild the guide's step when you open its tab, so it shows your latest choices.
            self.stack.connect("notify::visible-child-name", self._tab_changed)
            self.stack.set_visible_child_name(start if start in dict(TABS) else "setup")

        def _tab_changed(self, stack, _param):
            if stack.get_visible_child_name() == "guide":
                self.guide.show_step()

    app = Gtk.Application(application_id=APP_ID)

    def activate(application):
        window = application.get_active_window() or DarwinGlassWindow(application)
        window.present()

    app.connect("activate", activate)
    return app.run([])
