import GObject from 'gi://GObject';
import St from 'gi://St';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

import {DEFAULT_GLASS_PRESET, GG_GLASS_PRESETS} from './design/presets.js';
import {GGLogger} from './lib/logger.js';
import {GGModuleRegistry} from './lib/moduleRegistry.js';
import {detectConflicts, formatConflicts} from './lib/conflicts.js';
import {GGTopbarModule} from './modules/topbar.js';
import {GGDockModule} from './modules/dock.js';
import {GGWindowControlsModule} from './modules/windowControls.js';
import {GGShellBlurModule} from './modules/shellBlur.js';

const VERSION = '0.12.0';
const EXTENSION_NAME = 'Golden Gate GNOME';

/**
 * GGCore owns the shared runtime state for Golden Gate GNOME.
 * Sprint 2 adds: settings, diagnostics logger, module registry, conflict detection.
 */
export class GGCore {
    constructor(extension) {
        this._extension = extension;
        this._indicator = null;
        this._settings = null;
        this._settingsChangedIds = [];
        this._logger = new GGLogger({enabled: true});
        this._registry = new GGModuleRegistry(this._logger);
        this._conflicts = [];
    }

    enable() {
        if (this._indicator)
            return;

        this._loadSettings();
        this._registerBundledIconTheme();
        this._conflicts = detectConflicts();
        this._persistConflicts();
        this._registerModules();
        this._syncModules();
        this._logger.info(`enabled (preset=${this._getActivePreset()}, conflicts=${this._conflicts.length}, modules=${this._registry.enabledCount}/${this._registry.size})`);

        this._indicator = new GGIndicator(this);
        Main.panel.addToStatusArea(this._extension.uuid, this._indicator);
    }

    disable() {
        this._disconnectSettings();

        if (this._indicator) {
            this._indicator.destroy();
            this._indicator = null;
        }

        this._registry.disableAll();
        this._logger.info('disabled');
        this._settings = null;
        this._conflicts = [];
    }

    get version() {
        return VERSION;
    }

    get extensionName() {
        return EXTENSION_NAME;
    }

    get logger() {
        return this._logger;
    }

    get registry() {
        return this._registry;
    }

    get conflicts() {
        return this._conflicts;
    }

    get activePreset() {
        return this._getActivePreset();
    }

    get activePresetLabel() {
        const preset = GG_GLASS_PRESETS[this._getActivePreset()];
        return preset?.label ?? this._getActivePreset();
    }

    get settings() {
        return this._settings;
    }

    refreshConflicts() {
        this._conflicts = detectConflicts();
        this._persistConflicts();
        return this._conflicts;
    }

    _registerBundledIconTheme() {
        const iconTheme = St.IconTheme.get_default?.();
        if (!iconTheme)
            return;
        const iconsParent = GLib.build_filenamev([
            this._extension.path, 'assets', 'icons',
        ]);
        const themeDir = GLib.build_filenamev([iconsParent, 'GoldenGate-Icons']);
        if (!GLib.file_test(themeDir, GLib.FileTest.IS_DIR))
            return;
        try {
            if (iconTheme.prepend_search_path)
                iconTheme.prepend_search_path(iconsParent);
            else if (iconTheme.add_search_path)
                iconTheme.add_search_path(iconDir);
            else if (iconTheme.set_search_path && iconTheme.get_search_path) {
                const paths = iconTheme.get_search_path() || [];
                if (!paths.includes(iconDir))
                    iconTheme.set_search_path([iconDir, ...paths]);
            }
        } catch (e) {
            this._logger?.debug(`Icon theme search path unavailable: ${e}`);
        }
    }

    _registerModules() {
        if (this._registry.size > 0)
            return;
        this._registry.register(new GGTopbarModule(this));
        this._registry.register(new GGDockModule(this));
        this._registry.register(new GGWindowControlsModule(this));
        this._registry.register(new GGShellBlurModule(this));
    }

    _loadSettings() {
        try {
            this._settings = this._extension.getSettings();
        } catch (error) {
            this._logger.warn(`GSettings unavailable: ${error}`);
            this._settings = null;
            return;
        }

        this._logger.setEnabled(this._settings.get_boolean('diagnostics-enabled'));
        const presetId = this._settingsChangedIds;
        presetId.push(this._settings.connect('changed::diagnostics-enabled', () => {
            this._logger.setEnabled(this._settings.get_boolean('diagnostics-enabled'));
            this._logger.info('diagnostics setting changed');
        }));
        presetId.push(this._settings.connect('changed::enabled-modules', () => {
            this._syncModules();
            this._logger.info('enabled-modules setting changed');
        }));
    }

    _disconnectSettings() {
        if (this._settings) {
            for (const id of this._settingsChangedIds)
                this._settings.disconnect(id);
        }
        this._settingsChangedIds = [];
    }

    _getActivePreset() {
        if (!this._settings)
            return DEFAULT_GLASS_PRESET;
        try {
            return this._settings.get_string('active-preset') || DEFAULT_GLASS_PRESET;
        } catch (_error) {
            return DEFAULT_GLASS_PRESET;
        }
    }

    _persistConflicts() {
        if (!this._settings)
            return;
        try {
            this._settings.set_strv('detected-conflicts', this._conflicts.map(c => c.uuid));
        } catch (error) {
            this._logger.warn(`Could not persist conflicts: ${error}`);
        }
    }

    _getEnabledModuleIds() {
        if (!this._settings)
            return null;
        try {
            const ids = this._settings.get_strv('enabled-modules');
            return ids.length > 0 ? ids : null;
        } catch (_e) {
            return null;
        }
    }

    _syncModules() {
        const enabledIds = this._getEnabledModuleIds();
        for (const mod of this._registry.modules) {
            const shouldEnable = enabledIds === null || enabledIds.includes(mod.id);
            const isEnabled = this._registry.isEnabled(mod.id);
            if (shouldEnable && !isEnabled)
                this._registry.enable(mod.id);
            else if (!shouldEnable && isEnabled)
                this._registry.disable(mod.id);
        }
    }
}

const GGIndicator = GObject.registerClass(
class GGIndicator extends PanelMenu.Button {
    _init(core) {
        super._init(0.0, core.extensionName, false);
        this._core = core;
        this._signals = [];

        this.add_style_class_name('gg-indicator');
        if (this.menu?.actor)
            this.menu.actor.add_style_class_name('gg-menu');

        const box = new St.BoxLayout({
            style_class: 'panel-status-menu-box gg-indicator-box',
        });

        const extPath = core?._extension?.path;
        const logoPath = extPath
            ? GLib.build_filenamev([extPath, 'assets', 'icons', 'GoldenGate-Icons', 'scalable', 'actions', 'golden-gate-logo-symbolic.svg'])
            : null;
        const hasLogo = logoPath && GLib.file_test(logoPath, GLib.FileTest.EXISTS);
        const icon = hasLogo
            ? new St.Icon({
                gicon: new Gio.FileIcon({file: Gio.File.new_for_path(logoPath)}),
                style_class: 'system-status-icon gg-indicator-icon',
                icon_size: 16,
            })
            : new St.Icon({
                icon_name: 'emblem-favorite-symbolic',
                style_class: 'system-status-icon gg-indicator-icon',
            });

        const label = new St.Label({
            text: 'GG',
            y_align: Clutter.ActorAlign.CENTER,
            style_class: 'gg-indicator-label',
        });

        box.add_child(icon);
        box.add_child(label);
        this.add_child(box);

        this._buildMenu();
    }

    _buildMenu() {
        const header = new PopupMenu.PopupMenuItem(this._core.extensionName, {
            reactive: false,
            can_focus: false,
        });
        header.label.add_style_class_name('gg-menu-header');
        this.menu.addMenuItem(header);

        this._addInfoItem(`Version: ${this._core.version}`);
        this._addInfoItem(`Preset: ${this._core.activePresetLabel}`, 'gg-menu-hint');
        this._addInfoItem('Status: active', 'gg-menu-status');

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        const shellVersion = Main?.config?.PACKAGE_VERSION ?? 'unknown';
        const sessionType = GLib.getenv('XDG_SESSION_TYPE') ?? 'unknown';
        this._addInfoItem(`GNOME Shell: ${shellVersion}`);
        this._addInfoItem(`Session: ${sessionType}`);
        this._addInfoItem(`Modules: ${this._core.registry.size} registered`);

        const conflicts = this._core.conflicts;
        const conflictText = conflicts.length > 0
            ? `Conflicts: ${conflicts.length} detected`
            : 'Conflicts: none detected';
        this._addInfoItem(conflictText, conflicts.length > 0 ? 'gg-menu-hint' : 'gg-menu-status');

        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        const refreshItem = new PopupMenu.PopupMenuItem('Refresh conflict check');
        const refreshId = refreshItem.connect('activate', () => {
            const found = this._core.refreshConflicts();
            this._showNotification(
                this._core.extensionName,
                found.length > 0 ? formatConflicts(found) : 'No known conflicts detected.'
            );
            this._core.logger.info(`conflict refresh: ${found.length} found`);
        });
        this._signals.push({obj: refreshItem, id: refreshId});
        this.menu.addMenuItem(refreshItem);

        const aboutItem = new PopupMenu.PopupMenuItem('About Golden Gate GNOME');
        const aboutId = aboutItem.connect('activate', () => {
            this._showNotification(
                this._core.extensionName,
                `GG Core ${this._core.version} is running on GNOME Shell ${shellVersion}.`
            );
        });
        this._signals.push({obj: aboutItem, id: aboutId});
        this.menu.addMenuItem(aboutItem);

        this._addInfoItem('Disable from Extensions app', 'gg-menu-hint');
    }

    _addInfoItem(text, styleClass) {
        const item = new PopupMenu.PopupMenuItem(text, {
            reactive: false,
            can_focus: false,
        });
        if (styleClass)
            item.label.add_style_class_name(styleClass);
        this.menu.addMenuItem(item);
        return item;
    }

    _showNotification(title, body) {
        try {
            Main.notify(title, body);
        } catch (error) {
            this._core.logger.warn(`notification failed: ${error}`);
        }
    }

    destroy() {
        for (const signal of this._signals)
            signal.obj.disconnect(signal.id);
        this._signals = [];
        super.destroy();
    }
});
