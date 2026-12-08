import Adw from 'gi://Adw';
import Gio from 'gi://Gio';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

export default class DarwinGlassWidgetPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();
        const page = new Adw.PreferencesPage({title: 'Darwin Glass Widgets'});
        const group = new Adw.PreferencesGroup({title: 'Desktop widgets'});
        for (const [key, title, subtitle] of [
            ['show-clock', 'Clock', 'Local time and date'],
            ['show-calendar', 'Calendar', 'Current month with today highlighted'],
        ]) {
            const toggle = new Gtk.Switch({valign: Gtk.Align.CENTER});
            const row = new Adw.ActionRow({title, subtitle, activatable_widget: toggle});
            settings.bind(key, toggle, 'active', Gio.SettingsBindFlags.DEFAULT);
            row.add_suffix(toggle);
            group.add(row);
        }
        page.add(group);
        window.add(page);
    }
}
