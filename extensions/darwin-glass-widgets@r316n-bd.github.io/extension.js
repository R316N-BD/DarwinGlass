import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GnomeDesktop from 'gi://GnomeDesktop';
import Shell from 'gi://Shell';
import St from 'gi://St';

import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

function label(text, styleClass, align = Clutter.ActorAlign.START) {
    return new St.Label({text, style_class: styleClass, x_align: align});
}

function calendarStart(date, weekStart) {
    const first = new Date(date.getFullYear(), date.getMonth(), 1, 12);
    return 1 - (first.getDay() - weekStart + 7) % 7;
}

function openCalendar(date) {
    const dateMenu = Main.panel.statusArea.dateMenu;
    dateMenu?.menu?.open();
    if (date)
        dateMenu?._calendar?.setDate(date);
}

function actionButton(child, name, action, styleClass = 'darwin-widget-action') {
    const button = new St.Button({child, accessible_name: name, can_focus: true, x_expand: true,
        style_class: styleClass});
    button.connect('clicked', action);
    return button;
}

export default class DarwinGlassWidgets extends Extension {
    enable() {
        this._settings = this.getSettings();
        this._interface = new Gio.Settings({schema_id: 'org.gnome.desktop.interface'});
        this._wallClock = new GnomeDesktop.WallClock();
        this._stack = new St.BoxLayout({
            name: 'darwin-glass-widgets',
            style_class: 'darwin-glass-widgets',
            orientation: Clutter.Orientation.VERTICAL,
            reactive: false,
        });
        Main.layoutManager._backgroundGroup.add_child(this._stack);
        this._settings.connectObject(
            'changed::show-clock', () => this._rebuild(),
            'changed::show-calendar', () => this._rebuild(),
            this);
        this._interface.connectObject('changed::clock-format', () => this._refresh(), this);
        this._wallClock.connectObject('notify::clock', () => this._refresh(), this);
        Main.layoutManager.connectObject('monitors-changed', () => this._position(), this);
        global.display.connectObject('workareas-changed', () => this._position(), this);
        this._rebuild();
    }

    disable() {
        global.display.disconnectObject(this);
        Main.layoutManager.disconnectObject(this);
        this._settings?.disconnectObject(this);
        this._interface?.disconnectObject(this);
        this._wallClock?.disconnectObject(this);
        this._stack?.destroy();
        this._settings = null;
        this._interface = null;
        this._wallClock = null;
        this._stack = null;
        this._clockTime = null;
        this._clockDate = null;
        this._calendar = null;
        this._calendarStamp = null;
    }

    _rebuild() {
        this._stack.destroy_all_children();
        this._clockTime = null;
        this._clockDate = null;
        this._calendar = null;
        this._calendarStamp = null;

        if (this._settings.get_boolean('show-clock')) {
            const clock = this._card();
            const content = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL});
            this._clockTime = label('', 'darwin-clock-time');
            this._clockDate = label('', 'darwin-clock-date');
            content.add_child(this._clockTime);
            content.add_child(this._clockDate);
            clock.add_child(actionButton(content, 'Open Clocks', () => {
                const app = Shell.AppSystem.get_default().lookup_app('org.gnome.clocks.desktop');
                if (app)
                    app.activate();
                else
                    openCalendar();
            }));
        }
        if (this._settings.get_boolean('show-calendar'))
            this._calendar = this._card();

        this._refresh();
        this._position();
    }

    _card() {
        const card = new St.BoxLayout({
            style_class: 'darwin-widget-card',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        this._stack.add_child(card);
        return card;
    }

    _position() {
        const monitor = Main.layoutManager.primaryIndex;
        if (monitor < 0) {
            this._stack.hide();
            return;
        }
        const area = Main.layoutManager.getWorkAreaForMonitor(monitor);
        this._stack.width = Math.min(226, Math.max(1, area.width - 48));
        this._stack.set_position(area.x + 24, area.y + 24);
        this._stack.visible = area.width >= 220 && this._stack.get_n_children() > 0;
    }

    _refresh() {
        const now = new Date();
        if (this._clockTime) {
            const format = this._interface.get_string('clock-format') === '24h' ? '%H:%M' : '%l:%M %p';
            this._clockTime.text = GLib.DateTime.new_now_local().format(format).trim();
            this._clockDate.text = now.toLocaleDateString(undefined, {
                weekday: 'long', month: 'short', day: 'numeric',
            });
        }
        const stamp = now.toDateString();
        if (this._calendar && this._calendarStamp !== stamp) {
            this._calendarStamp = stamp;
            this._renderCalendar(now);
        }
    }

    _renderCalendar(now) {
        const month = now.getMonth();
        const year = now.getFullYear();
        const weekStart = Shell.util_get_week_start();
        this._calendar.destroy_all_children();
        const heading = label(now.toLocaleDateString(undefined, {
            month: 'long', year: 'numeric',
        }), 'darwin-calendar-heading');
        this._calendar.add_child(actionButton(heading, 'Open calendar', () => openCalendar()));
        const header = new St.BoxLayout({style_class: 'darwin-calendar-row'});
        this._calendar.add_child(header);
        for (let column = 0; column < 7; column++) {
            // January 7, 2024 was a Sunday.
            const date = new Date(2024, 0, 7 + (weekStart + column) % 7, 12);
            header.add_child(this._cell(date.toLocaleDateString(undefined, {weekday: 'narrow'}),
                'darwin-calendar-weekday'));
        }

        const first = calendarStart(now, weekStart);
        const last = new Date(year, month + 1, 0, 12).getDate();
        for (let firstInWeek = first; firstInWeek <= last; firstInWeek += 7) {
            const row = new St.BoxLayout({style_class: 'darwin-calendar-row'});
            this._calendar.add_child(row);
            for (let column = 0; column < 7; column++) {
                const day = firstInWeek + column;
                const current = day === now.getDate();
                if (day < 1 || day > last) {
                    row.add_child(this._cell('', ''));
                    continue;
                }
                const date = new Date(year, month, day, 12);
                let text = label(String(day), '', Clutter.ActorAlign.CENTER);
                if (current) {
                    // The round marker is its own box, so the number sits in its centre.
                    // Painting the label itself put the text in the label's top-left corner.
                    text.set({y_align: Clutter.ActorAlign.CENTER, x_expand: true, y_expand: true});
                    text = new St.Bin({style_class: 'darwin-calendar-today', child: text,
                        x_align: Clutter.ActorAlign.CENTER, y_align: Clutter.ActorAlign.CENTER});
                }
                const title = date.toLocaleDateString(undefined, {dateStyle: 'full'});
                row.add_child(actionButton(text, title, () => openCalendar(date),
                    'darwin-calendar-cell darwin-widget-action'));
            }
        }
    }

    _cell(text, extraClass) {
        const cell = new St.Bin({x_expand: true, style_class: 'darwin-calendar-cell'});
        cell.set_child(label(text, extraClass, Clutter.ActorAlign.CENTER));
        return cell;
    }
}
