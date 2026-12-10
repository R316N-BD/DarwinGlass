import Adw from 'gi://Adw';
import Gdk from 'gi://Gdk';
import GLib from 'gi://GLib';
import Gtk from 'gi://Gtk';

import {ExtensionPreferences} from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';

import {GG_PREFS_CSS} from './design/prefsStyles.js';

export default class GoldenGatePreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings();

        // Liquid Glass controls. Keep the provider referenced by the window so
        // it is not garbage-collected while the preferences window is open.
        const cssProvider = new Gtk.CssProvider();
        cssProvider.load_from_string(GG_PREFS_CSS);
        const display = Gdk.Display.get_default();
        if (display)
            Gtk.StyleContext.add_provider_for_display(
                display, cssProvider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION);
        window._ggCssProvider = cssProvider;

        const topbarPage = this._page(window, 'Topbar', 'preferences-system-symbolic');
        const topbarGroup = this._group(topbarPage, 'Glass', 'Golden Gate top bar appearance.');
        topbarGroup.add(this._liquidScale({settings, key: 'topbar-blur-sigma',
            title: 'Blur intensity', subtitle: 'Shell blur sigma/radius (0 = no blur)',
            min: 0, max: 100, type: 'int'}));
        topbarGroup.add(this._liquidScale({settings, key: 'topbar-opacity',
            title: 'Background opacity', subtitle: 'Topbar translucency (0.00 - 1.00)',
            min: 0, max: 1, digits: 2, step: 0.01, type: 'double'}));
        topbarGroup.add(this._liquidScale({settings, key: 'topbar-brightness',
            title: 'Blur brightness', subtitle: 'Blur brightness (0.00 - 1.00)',
            min: 0, max: 1, digits: 2, step: 0.01, type: 'double'}));
        topbarGroup.add(this._liquidScale({settings, key: 'topbar-button-radius',
            title: 'Button radius', subtitle: 'Panel button corner radius (0 - 40)',
            min: 0, max: 40, type: 'int'}));

        const topbarLayoutGroup = this._group(topbarPage, 'Layout & Identity',
            'macOS-style zones, system menu and active application label.');
        topbarLayoutGroup.add(this._combo({
            settings,
            key: 'topbar-menu-icon',
            title: 'System menu icon',
            subtitle: 'Icon shown at the far left of the top bar',
            values: [
                'apple-white',
                'computer-symbolic',
                'go-home-symbolic',
                'preferences-system-symbolic',
                'golden-gate-symbolic',
            ],
        }));
        topbarLayoutGroup.add(this._combo({
            settings,
            key: 'topbar-idle-label',
            title: 'Idle application label',
            subtitle: 'Shown when no window has focus',
            values: ['Bureau', 'Finder', 'Desktop'],
        }));
        topbarLayoutGroup.add(this._switch({settings, key: 'topbar-app-menu-enabled',
            title: 'Global application menu',
            subtitle: 'D-Bus app actions beside the active application name'}));

        const shellBlurPage = this._page(window, 'Shell Blur', 'applications-graphics-symbolic');
        const shellBlurGroup = this._group(shellBlurPage, 'Liquid Glass surfaces',
            'Backdrop blur for Shell surfaces: popups, overview, dialogs, and panel/dock when their own blur is off.');
        shellBlurGroup.add(this._liquidScale({settings, key: 'shell-blur-radius', type: 'int',
            title: 'Blur radius', subtitle: 'Shell surface blur (0 - 100, 0 = off)',
            min: 0, max: 100, digits: 0, step: 1}));
        shellBlurGroup.add(this._liquidScale({settings, key: 'shell-blur-brightness', type: 'double',
            title: 'Brightness', subtitle: 'Brightness of the blurred backdrop (0.00 - 1.00)',
            min: 0, max: 1, digits: 2, step: 0.01}));
        shellBlurGroup.add(this._switch({settings, key: 'shell-blur-panel',
            title: 'Panel', subtitle: 'Blur the panel when the Topbar module is not already doing it'}));
        shellBlurGroup.add(this._switch({settings, key: 'shell-blur-dock',
            title: 'Dock', subtitle: 'Blur the dock when the Dock module is not already doing it'}));
        shellBlurGroup.add(this._switch({settings, key: 'shell-blur-popups',
            title: 'Popups', subtitle: 'Menus, quick settings, calendar and notifications'}));
        shellBlurGroup.add(this._switch({settings, key: 'shell-blur-overview',
            title: 'Overview', subtitle: 'Blur behind the activities overview'}));
        shellBlurGroup.add(this._switch({settings, key: 'shell-blur-dialogs',
            title: 'Dialogs & OSD', subtitle: 'Modal dialogs and on-screen displays'}));

        const dockPage = this._page(window, 'Dock', 'dock-symbolic');

        const layoutGroup = this._group(dockPage, 'Layout', 'Position and spacing of the Golden Gate dock.');
        layoutGroup.add(this._combo({
            settings,
            key: 'dock-position',
            title: 'Position',
            subtitle: 'Screen edge hosting the dock',
            values: ['bottom', 'left', 'right'],
        }));
        layoutGroup.add(this._spin({settings, key: 'dock-edge-margin', title: 'Edge margin',
            subtitle: 'Distance from screen edge (0 = flush)', min: 0, max: 120}));
        layoutGroup.add(this._spin({settings, key: 'dock-padding', title: 'Padding',
            subtitle: 'Inner dock padding (0 - 64)', min: 0, max: 64}));
        layoutGroup.add(this._spin({settings, key: 'dock-spacing', title: 'Spacing',
            subtitle: 'Spacing between items (0 - 48)', min: 0, max: 48}));
        layoutGroup.add(this._spin({settings, key: 'dock-icon-size', title: 'Icon size',
            subtitle: 'Application icon size (20 - 96)', min: 20, max: 96}));

        const appearanceGroup = this._group(dockPage, 'Appearance', 'Dock glass styling.');
        appearanceGroup.add(this._switch({settings, key: 'dock-liquid-glass',
            title: 'Liquid glass', subtitle: 'Frosted glass, edge highlights and spring hover'}));
        appearanceGroup.add(this._liquidScale({settings, key: 'dock-opacity', type: 'double',
            title: 'Background opacity', subtitle: 'Translucency when liquid glass is off',
            min: 0, max: 1, digits: 2, step: 0.01}));
        appearanceGroup.add(this._liquidScale({settings, key: 'dock-radius', type: 'int',
            title: 'Dock radius', subtitle: 'Container corner radius (0 - 64)',
            min: 0, max: 64, digits: 0, step: 1}));
        appearanceGroup.add(this._liquidScale({settings, key: 'dock-blur-sigma', type: 'int',
            title: 'Blur intensity', subtitle: 'Backdrop blur (0 - 100, 0 = none)',
            min: 0, max: 100, digits: 0, step: 1}));
        appearanceGroup.add(this._liquidScale({settings, key: 'dock-brightness', type: 'double',
            title: 'Blur brightness', subtitle: 'Brightness when liquid glass is off',
            min: 0, max: 1, digits: 2, step: 0.01}));

        const glassGroup = this._group(dockPage, 'Fond & boutons',
            'Réglages rapides du verre et des boutons.');
        glassGroup.add(this._glassPreset(settings, 'Fond du Dock',
            'Clair, foncé, transparent ou personnalisé'));
        glassGroup.add(this._colorButton({settings, key: 'dock-liquid-glass-color',
            title: 'Couleur du fond', subtitle: 'Couleur de la teinte (hex)'}));
        glassGroup.add(this._liquidScale({settings, key: 'dock-liquid-glass-alpha', type: 'double',
            title: 'Opacité du fond', subtitle: '0 = transparent, 1 = opaque',
            min: 0, max: 1, digits: 2, step: 0.01}));
        glassGroup.add(this._liquidScale({settings, key: 'dock-liquid-glass-highlight', type: 'double',
            title: 'Reflet du bord', subtitle: 'Intensité du liseré lumineux (shader demo)',
            min: 0, max: 1, digits: 2, step: 0.01}));
        glassGroup.add(this._switch({settings, key: 'dock-liquid-glass-bounce',
            title: 'Ressort au survol', subtitle: 'Overshoot du ressort (slider demo)'}));
        glassGroup.add(this._liquidScale({settings, key: 'dock-button-radius', type: 'int',
            title: 'Arrondi des boutons', subtitle: 'Rayon des icônes du Dock',
            min: 0, max: 32, digits: 0, step: 1}));
        glassGroup.add(this._liquidScale({settings, key: 'window-controls-size', type: 'int',
            title: 'Taille des pastilles', subtitle: 'Boutons rouge / jaune / vert',
            min: 8, max: 24, digits: 0, step: 1}));
        appearanceGroup.add(this._switch({settings, key: 'dock-running-indicator',
            title: 'Running indicator', subtitle: 'Show an indicator under running apps'}));
        appearanceGroup.add(this._combo({
            settings,
            key: 'dock-indicator-style',
            title: 'Indicator style',
            subtitle: 'Shape of the running indicator (dots = one per window)',
            values: ['dot', 'dots', 'line', 'none'],
        }));

        const behaviorGroup = this._group(dockPage, 'Behavior', 'Dock interaction and integration.');
        behaviorGroup.add(this._double({settings, key: 'dock-magnification', title: 'Magnification',
            subtitle: 'Hover scale (1.00 - 2.50)', min: 1, max: 2.5}));
        behaviorGroup.add(this._switch({settings, key: 'dock-launch-animation',
            title: 'Launch animation', subtitle: 'Bounce/wobble icon before the window appears'}));
        behaviorGroup.add(this._double({settings, key: 'dock-launch-scale',
            title: 'Launch peak scale', subtitle: 'Icon scale at the top of the bounce (1.00 - 2.00)',
            min: 1, max: 2}));
        behaviorGroup.add(this._double({settings, key: 'dock-launch-bounce', digits: 1, step: 0.5,
            title: 'Launch wobble angle', subtitle: 'Tilt in degrees during the bounce (0.0 - 15.0)',
            min: 0, max: 15}));
        behaviorGroup.add(this._spin({settings, key: 'dock-launch-duration',
            title: 'Launch duration', subtitle: 'Delay before activating the app (80 - 400 ms)',
            min: 80, max: 400}));
        behaviorGroup.add(this._switch({settings, key: 'dock-autohide',
            title: 'Autohide',
            subtitle: 'Slides off-screen when any app comes close to the dock; it resurfaces on hover or when the app shrinks away'}));
        behaviorGroup.add(this._double({settings, key: 'dock-autohide-speed', title: 'Autohide speed',
            subtitle: 'Relative speed (0.10 - 2.00)', min: 0.1, max: 2}));
        behaviorGroup.add(this._switch({settings, key: 'dock-dodge',
            title: 'Dodge', subtitle: 'Slides off-screen behind maximized windows and resurfaces on hover'}));
        behaviorGroup.add(this._switch({settings, key: 'hide-native-dash',
            title: 'Hide native GNOME dash', subtitle: 'Hide the built-in dash while GG Dock is active'}));

        const stacksGroup = this._group(dockPage, 'Stacks & Trash', 'Folders, minimized windows, and trash in the right dock section.');
        stacksGroup.add(this._switch({settings, key: 'dock-show-minimized-windows',
            title: 'Minimized windows', subtitle: 'Show minimized windows in the dock'}));
        stacksGroup.add(this._switch({settings, key: 'dock-show-trash',
            title: 'Trash', subtitle: 'Show the trash at the end of the dock'}));
        stacksGroup.add(this._combo({
            settings,
            key: 'dock-stack-display',
            title: 'Stack display',
            subtitle: 'How folder stacks open: fan, grid, or list',
            values: ['fan', 'grid', 'list'],
        }));
        stacksGroup.add(this._strvEntry({
            settings,
            key: 'dock-stack-folders',
            title: 'Stack folders',
            subtitle: 'Comma-separated: Downloads, Documents, Applications, Home, or absolute paths',
        }));
        stacksGroup.add(this._combo({
            settings,
            key: 'dock-minimize-effect',
            title: 'Minimize effect',
            subtitle: 'Genie = curved mesh toward the Dock (falls back to Scale); Scale = uniform and direct',
            values: ['scale', 'genie', 'none'],
        }));
        stacksGroup.add(this._switch({settings, key: 'dock-minimize-to-app-icon',
            title: 'Minimize into app icon', subtitle: 'Target the app icon in dock when minimizing'}));

        const meshGroup = this._group(dockPage, 'Genie & Scale details',
            'Options ported from the Compiz Magic Lamp effect.');
        meshGroup.add(this._combo({
            settings,
            key: 'dock-minimize-genie-effect',
            title: 'Curvature',
            subtitle: 'default = Compiz phase-shifted wave, sine = smooth wave',
            values: ['default', 'sine'],
        }));
        meshGroup.add(this._double({settings, key: 'dock-minimize-genie-duration',
            title: 'Genie duration', subtitle: 'Milliseconds (80 - 2000)', min: 80, max: 2000,
            digits: 0, step: 10}));
        meshGroup.add(this._double({settings, key: 'dock-minimize-genie-x-tiles', digits: 0, step: 1,
            title: 'Mesh X tiles', subtitle: 'Horizontal subdivisions (2 - 48)', min: 2, max: 48}));
        meshGroup.add(this._double({settings, key: 'dock-minimize-genie-y-tiles', digits: 0, step: 1,
            title: 'Mesh Y tiles', subtitle: 'Vertical subdivisions (2 - 48)', min: 2, max: 48}));
        meshGroup.add(this._double({settings, key: 'dock-minimize-genie-split', digits: 2, step: 0.05,
            title: 'Genie split', subtitle: 'Bend phase vs collapse phase (0.05 - 0.7)',
            min: 0.05, max: 0.7}));
        meshGroup.add(this._double({settings, key: 'dock-minimize-scale-duration',
            title: 'Scale duration', subtitle: 'Milliseconds (60 - 800)', min: 60, max: 800,
            digits: 0, step: 10}));

        const modulesPage = this._page(window, 'Modules', 'preferences-system-symbolic');
        const modulesGroup = this._group(modulesPage, 'Modules', 'Enable or disable Golden Gate modules.');
        for (const mod of [
            {id: 'topbar', title: 'Topbar', subtitle: 'Golden Gate top bar styling and blur'},
            {id: 'dock', title: 'Dock', subtitle: 'Golden Gate dock with favorites and running apps'},
            {id: 'window-controls', title: 'Window controls', subtitle: 'macOS-style traffic-light buttons'},
            {id: 'shell-blur', title: 'Shell blur', subtitle: 'Liquid glass blur for popups, overview and dialogs'},
        ])
            modulesGroup.add(this._moduleSwitch(settings, mod));

        const wcGroup = this._group(modulesPage, 'Window buttons',
            'Red = close / quit, yellow = minimize, green = fullscreen and tiling.');
        wcGroup.add(this._switch({settings, key: 'window-controls-enabled',
            title: 'Traffic-light buttons',
            subtitle: 'Show the macOS-style buttons on normal windows'}));

        const animPage = this._page(window, 'Animations', 'preferences-desktop-remote-desktop-symbolic');
        const animGroup = this._group(animPage, 'Profile', 'Choose how Golden Gate animates interface elements.');
        animGroup.add(this._combo({
            settings,
            key: 'animation-profile',
            title: 'Animation profile',
            subtitle: 'None, subtle, or dynamic (call-like bounce feel)',
            values: ['none', 'subtle', 'dynamic'],
        }));

        const aboutPage = this._page(window, 'About', 'help-about-symbolic');
        const infoGroup = this._group(aboutPage, 'Golden Gate GNOME', 'GNOME-native Golden Gate experience.');
        infoGroup.add(new Adw.ActionRow({
            title: 'Golden Gate GNOME',
            subtitle: 'Settings apply live to the active modules.',
        }));
    }

    _page(window, title, icon) {
        const page = new Adw.PreferencesPage({title, icon_name: icon});
        window.add(page);
        return page;
    }

    _group(page, title, description) {
        const group = new Adw.PreferencesGroup({title, description});
        page.add(group);
        return group;
    }

    /** Coalesce slider/spin writes so dragging never floods GSettings and
     *  makes the shell rebuild the dock on every motion event. */
    _debounce(widget, apply) {
        if (widget._ggDebounceId)
            GLib.source_remove(widget._ggDebounceId);
        widget._ggDebounceId = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 120, () => {
            widget._ggDebounceId = 0;
            apply();
            return GLib.SOURCE_REMOVE;
        });
        if (!widget._ggDebounceCleanup) {
            widget._ggDebounceCleanup = true;
            widget.connect('destroy', () => {
                if (widget._ggDebounceId) {
                    GLib.source_remove(widget._ggDebounceId);
                    widget._ggDebounceId = 0;
                }
            });
        }
    }

    /** Keep a widget in sync when a value changes outside Preferences. */
    _watchSetting(settings, key, widget, read, write) {
        const id = settings.connect(`changed::${key}`, () => {
            if (widget._ggDebounceId || widget._ggSyncing)
                return;
            const value = read();
            widget._ggSyncing = true;
            write(value);
            widget._ggSyncing = false;
        });
        widget.connect('destroy', () => {
            try { settings.disconnect(id); } catch (_e) {}
        });
    }

    _spin({settings, key, title, subtitle, min, max, step = 1}) {
        const row = new Adw.ActionRow({title, subtitle});
        const adjustment = new Gtk.Adjustment({
            lower: min,
            upper: max,
            step_increment: step,
            page_increment: step * 5,
            value: settings.get_int(key),
        });
        const spin = new Gtk.SpinButton({adjustment, valign: Gtk.Align.CENTER, numeric: true});
        spin.connect('value-changed', () => {
            if (spin._ggSyncing)
                return;
            const value = spin.get_value_as_int();
            this._debounce(spin, () => settings.set_int(key, value));
        });
        this._watchSetting(settings, key, spin,
            () => settings.get_int(key),
            value => spin.set_value(value));
        row.add_suffix(spin);
        row.activatable_widget = spin;
        return row;
    }

    _double({settings, key, title, subtitle, min, max, digits = 2, step = 0.01}) {
        const row = new Adw.ActionRow({title, subtitle});
        const adjustment = new Gtk.Adjustment({
            lower: min,
            upper: max,
            step_increment: step,
            page_increment: step * 5,
            value: settings.get_double(key),
        });
        const spin = new Gtk.SpinButton({
            adjustment,
            digits,
            valign: Gtk.Align.CENTER,
            numeric: true,
        });
        spin.connect('value-changed', () => {
            if (spin._ggSyncing)
                return;
            const value = spin.get_value();
            this._debounce(spin, () => settings.set_double(key, value));
        });
        this._watchSetting(settings, key, spin,
            () => settings.get_double(key),
            value => spin.set_value(value));
        row.add_suffix(spin);
        row.activatable_widget = spin;
        return row;
    }

    /**
     * Liquid Glass toggle switch (adapted from the supplied web demo).
     * Every boolean preference goes through this helper, so all switches
     * inherit the same look without changing call sites.
     */
    _switch({settings, key, title, subtitle}) {
        const row = new Adw.ActionRow({title, subtitle});
        const sw = new Gtk.Switch({
            valign: Gtk.Align.CENTER,
            active: settings.get_boolean(key),
        });
        sw.add_css_class('gg-liquid-switch');
        sw.connect('notify::active', () => settings.set_boolean(key, sw.active));
        row.add_suffix(sw);
        row.activatable_widget = sw;
        return row;
    }

    /**
     * Liquid Glass range slider with a live numeric readout.
     * `type` selects the GSettings accessor: 'int' or 'double'.
     */
    _liquidScale({settings, key, title, subtitle, min, max, digits = 0,
                  step = 1, type = 'double'}) {
        const row = new Adw.ActionRow({title, subtitle});
        const value = type === 'int'
            ? settings.get_int(key)
            : settings.get_double(key);
        const adjustment = new Gtk.Adjustment({
            lower: min,
            upper: max,
            step_increment: step,
            page_increment: step * 5,
            value,
        });
        const scale = new Gtk.Scale({
            adjustment,
            orientation: Gtk.Orientation.HORIZONTAL,
            draw_value: false,
            hexpand: true,
            valign: Gtk.Align.CENTER,
            width_request: 180,
        });
        scale.add_css_class('gg-liquid-scale');

        const readout = new Gtk.Label({
            label: type === 'int' ? String(value) : value.toFixed(digits),
            css_classes: ['gg-liquid-value'],
            xalign: 1,
            valign: Gtk.Align.CENTER,
        });

        scale.connect('value-changed', () => {
            if (scale._ggSyncing)
                return;
            const current = scale.get_value();
            readout.label = type === 'int'
                ? String(Math.round(current))
                : current.toFixed(digits);
            this._debounce(scale, () => {
                if (type === 'int')
                    settings.set_int(key, Math.round(current));
                else
                    settings.set_double(key, current);
            });
        });
        this._watchSetting(settings, key, scale,
            () => type === 'int' ? settings.get_int(key) : settings.get_double(key),
            value => {
                scale.set_value(value);
                readout.label = type === 'int'
                    ? String(Math.round(value))
                    : value.toFixed(digits);
            });

        const box = new Gtk.Box({
            orientation: Gtk.Orientation.HORIZONTAL,
            spacing: 12,
            hexpand: true,
            valign: Gtk.Align.CENTER,
        });
        box.append(scale);
        box.append(readout);
        row.add_suffix(box);
        row.activatable_widget = scale;
        return row;
    }

    _combo({settings, key, title, subtitle, values}) {
        const row = new Adw.ComboRow({title, subtitle});
        const model = new Gtk.StringList();
        for (const label of values)
            model.append(label);
        row.model = model;
        const current = settings.get_string(key);
        const idx = values.indexOf(current);
        row.selected = idx >= 0 ? idx : 0;
        row.connect('notify::selected', () => {
            settings.set_string(key, values[row.selected] ?? values[0]);
        });
        return row;
    }

    /** Background presets inspired by the supplied liquid-glass demos:
     *  one click for light / dark / transparent, plus a custom colour. */
    _glassPreset(settings, title, subtitle) {
        const row = new Adw.ComboRow({title, subtitle});
        const model = new Gtk.StringList();
        const presets = [
            {label: 'Clair', color: '#ffffff', alpha: 0.50},
            {label: 'Foncé', color: '#000000', alpha: 0.45},
            {label: 'Transparent', color: '#ffffff', alpha: 0.00},
            {label: 'Personnalisé', color: null, alpha: null},
        ];
        for (const p of presets)
            model.append(p.label);
        row.model = model;
        row.selected = 0;

        const guess = () => {
            const color = settings.get_string('dock-liquid-glass-color').toLowerCase();
            const alpha = settings.get_double('dock-liquid-glass-alpha');
            const idx = presets.findIndex(p =>
                p.color === color && Math.abs(p.alpha - alpha) < 0.01);
            row._ggSyncing = true;
            row.selected = idx >= 0 ? idx : presets.length - 1;
            row._ggSyncing = false;
        };
        guess();
        const ids = [
            settings.connect('changed::dock-liquid-glass-color', guess),
            settings.connect('changed::dock-liquid-glass-alpha', guess),
        ];
        row.connect('destroy', () => {
            for (const id of ids) {
                try { settings.disconnect(id); } catch (_e) {}
            }
        });
        row.connect('notify::selected', () => {
            if (row._ggSyncing)
                return;
            const p = presets[row.selected];
            if (!p || !p.color)
                return;
            settings.set_string('dock-liquid-glass-color', p.color);
            settings.set_double('dock-liquid-glass-alpha', p.alpha);
        });
        return row;
    }

    _colorButton({settings, key, title, subtitle}) {
        const row = new Adw.ActionRow({title, subtitle});
        const button = new Gtk.ColorButton({
            valign: Gtk.Align.CENTER,
            use_alpha: false,
        });
        const hex = settings.get_string(key);
        const rgba = new Gdk.RGBA();
        if (rgba.parse(hex))
            button.set_rgba(rgba);
        button.connect('color-set', () => {
            const c = button.get_rgba();
            const toByte = v => Math.round(Math.max(0, Math.min(1, v)) * 255)
                .toString(16).padStart(2, '0');
            settings.set_string(key, `#${toByte(c.red)}${toByte(c.green)}${toByte(c.blue)}`);
        });
        this._watchSetting(settings, key, button,
            () => settings.get_string(key),
            value => {
                const parsed = new Gdk.RGBA();
                if (parsed.parse(value))
                    button.set_rgba(parsed);
            });
        row.add_suffix(button);
        row.activatable_widget = button;
        return row;
    }

    _strvEntry({settings, key, title, subtitle}) {
        const row = new Adw.ActionRow({title, subtitle});
        const entry = new Gtk.Entry({
            valign: Gtk.Align.CENTER,
            hexpand: true,
            width_chars: 24,
            text: settings.get_strv(key).join(', '),
        });
        const apply = () => {
            const values = entry.text
                .split(',')
                .map(s => s.trim())
                .filter(Boolean);
            settings.set_strv(key, values);
        };
        entry.connect('activate', apply);
        const focusController = new Gtk.EventControllerFocus();
        focusController.connect('leave', apply);
        entry.add_controller(focusController);
        row.add_suffix(entry);
        row.activatable_widget = entry;
        return row;
    }

    _moduleSwitch(settings, mod) {
        const row = new Adw.ActionRow({title: mod.title, subtitle: mod.subtitle});
        const sw = new Gtk.Switch({valign: Gtk.Align.CENTER});
        sw.add_css_class('gg-liquid-switch');
        const enabledIds = settings.get_strv('enabled-modules');
        const allKnown = ['topbar', 'dock'];
        sw.active = enabledIds.length === 0 || enabledIds.includes(mod.id);
        sw.connect('notify::active', () => {
            let current = settings.get_strv('enabled-modules');
            if (current.length === 0)
                current = [...allKnown];
            const set = new Set(current);
            if (sw.active)
                set.add(mod.id);
            else
                set.delete(mod.id);
            const next = allKnown.filter(id => set.has(id));
            settings.set_strv('enabled-modules', next.length === allKnown.length ? [] : next);
        });
        row.add_suffix(sw);
        row.activatable_widget = sw;
        return row;
    }
}
