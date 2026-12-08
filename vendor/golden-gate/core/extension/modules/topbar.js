// Golden Gate GNOME - macOS-style "Liquid Glass" top bar.
//
// This module does NOT replace GNOME Shell's panel: it re-arranges the three
// native panel boxes and styles them. Every change is reversible:
//   - our actors are destroyed on disable();
//   - Panel._updatePanel() is called on disable() so GNOME puts activities and
//     dateMenu back where the active session mode expects them;
//   - all signals (settings, Shell, Meta.Window) are disconnected.
//
// Layout target (strict, rebuilt in _applyLayout()):
//   #panelLeft   : [system logo] [bold active app name] [File] [Edit] [View]
//                  [Go] [Window] [Help]
//   #panelCenter : empty (every child is relocated)
//   #panelRight  : [indicators] [Wi-Fi] [Battery] [search] [control center]
//                  [date/time]
//
// GNOME 48 note: Panel._updatePanel() re-creates its layout from
// Main.sessionMode.panel, so we re-apply our layout on every 'updated' signal.

import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import Pango from 'gi://Pango';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {MprisSource} from 'resource:///org/gnome/shell/ui/mpris.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';

const SOLID_CLASS = 'golden-gate-panel-solid';

const SETTINGS_KEYS = [
    'topbar-blur-sigma',
    'topbar-opacity',
    'topbar-brightness',
    'topbar-button-radius',
    'topbar-menu-icon',
    'topbar-idle-label',
    'topbar-app-menu-enabled',
];

// GNOME 48 no longer exposes legacy GTK global menu labels. These definitions
// map the macOS-style menubar to desktop-app actions and native window
// operations. Entries with no backing action/window are hidden cleanly.
const MENU_DEFS = [
    {
        id: 'file',
        label: 'File',
        actions: ['new-window', 'new-document', 'open', 'print', 'save', 'save-as'],
        newWindowFallback: true,
        closeWindow: true,
    },
    {
        id: 'edit',
        label: 'Edit',
        actions: ['undo', 'redo', 'cut', 'copy', 'paste', 'delete',
            'select-all', 'preferences'],
    },
    {
        id: 'view',
        label: 'View',
        actions: ['zoom-in', 'zoom-out', 'zoom-reset', 'fullscreen',
            'toggle-fullscreen'],
        fullscreenFallback: true,
    },
    {
        id: 'go',
        label: 'Go',
        actions: ['back', 'forward', 'home', 'go-home', 'search', 'find', 'location'],
    },
    {
        id: 'window',
        label: 'Window',
        actions: ['new-window'],
        windowFallback: true,
    },
    {
        id: 'help',
        label: 'Help',
        actions: ['help', 'documentation', 'about'],
        aboutFallback: true,
    },
];

const clamp = (value, min, max) => Math.max(min, Math.min(max, value));

export class GGTopbarModule {
    constructor(core) {
        this.id = 'topbar';
        this.name = 'GG Topbar';
        this._core = core;
        this._logger = core?.logger ?? null;
        this._enabled = false;
        this._tracker = Shell.WindowTracker.get_default();

        this._signals = [];          // long-lived signals
        this._windowSignals = [];    // signals on the focused Meta.Window
        this._settingsIds = [];
        this._laterId = 0;

        this._blurEffect = null;
        this._solid = false;

        this._systemButton = null;
        this._appLabelButton = null;
        this._menuBarButtons = [];   // {def, button, label}
        this._wifiButton = null;
        this._batteryButton = null;
        this._searchButton = null;
        this._systemIcon = null;
        this._appLabel = null;
        this._wifiIcon = null;
        this._batteryIcon = null;
        this._controlCenterIcon = null;
        this._statusIconBindings = new Map();
        this._controlCenterPrepared = false;
        this._app = null;
        this._registeredRoles = [];
        this._taggedMenuActors = [];
        this._rebuildingLayout = false;
        this._hiddenPanelExtras = [];

        // Custom Liquid-Glass control centre.
        this._controlRoot = null;
        this._controlHost = null;
        this._controlNativeGrid = null;
        this._controlNativeItems = [];
        this._hiddenMenuButtons = [];
        this._controlSignals = [];
        this._controlSettings = [];
        this._mprisSource = null;
        this._mprisPlayer = null;
        this._mediaSignalId = 0;
        this._mediaTitle = null;
        this._mediaSubtitle = null;
        this._mediaIcon = null;
        this._mediaPlayIcon = null;
        this._mediaPrevButton = null;
        this._mediaNextButton = null;

        // Notification header injected into GNOME's CalendarMessageList.
        this._notificationHeader = null;
        this._notificationClearOriginal = null;
        this._notificationSignals = [];
    }

    // ------------------------------------------------------------- lifecycle
    enable() {
        if (this._enabled)
            return;

        const panel = Main.panel;
        if (!panel) {
            this._logger?.warn('Topbar module: Main.panel not found');
            return;
        }

        this._enabled = true;
        panel.add_style_class_name('gg-topbar');

        this._buildActors();
        this._connectSettings();
        this._connectShellSignals();
        this._rebindFocusWindow();

        this._applyBlur(panel);
        this._applyDynamicStyles(panel);
        this._compactNativePopups();
        this._applyPopupConstraints();
        this._applyLayout();
        this._syncApp();
        this._syncSolid();

        // Core adds its GG indicator just after this module is enabled. One
        // redraw later is enough to pick it up for radius/layout purposes.
        this._scheduleRelayout();

        this._logger?.info('Topbar module enabled (macOS layout)');
    }

    disable() {
        if (!this._enabled)
            return;
        this._enabled = false;

        this._disconnectSettings();
        this._disconnectSignals(this._signals);
        this._disconnectSignals(this._windowSignals);
        if (this._laterId !== 0) {
            try {
                global.compositor?.get_laters?.()?.remove(this._laterId);
            } catch (_e) {}
            this._laterId = 0;
        }

        const panel = Main.panel;
        if (panel) {
            this._removeBlur(panel);
            this._clearDynamicStyles(panel);
            panel.remove_style_class_name(SOLID_CLASS);
            panel.remove_style_class_name('gg-topbar');
            this._destroyActors();
            this._restoreNativeControlCenter();
            this._restoreHiddenPanelActors();
            this._restoreNotificationClearHeader();
            this._uncompactNativePopups();
            this._restoreNativeLayout(panel);
        } else {
            this._destroyActors();
            this._restoreNativeControlCenter();
            this._restoreNotificationClearHeader();
            this._uncompactNativePopups();
        }

        this._solid = false;
        this._logger?.info('Topbar module disabled');
    }

    // --------------------------------------------------------------- helpers
    _settings() {
        return this._core?._settings ?? null;
    }

    _getInt(key, fallback) {
        try {
            return this._settings()?.get_int(key) ?? fallback;
        } catch (_e) {
            return fallback;
        }
    }

    _getDouble(key, fallback) {
        try {
            return this._settings()?.get_double(key) ?? fallback;
        } catch (_e) {
            return fallback;
        }
    }

    _getBoolean(key, fallback) {
        try {
            return this._settings()?.get_boolean(key) ?? fallback;
        } catch (_e) {
            return fallback;
        }
    }

    _getString(key, fallback) {
        try {
            return this._settings()?.get_string(key) ?? fallback;
        } catch (_e) {
            return fallback;
        }
    }

    _connect(obj, signal, callback, store = this._signals) {
        if (!obj)
            return;
        try {
            store.push({obj, id: obj.connect(signal, callback)});
        } catch (e) {
            this._logger?.warn(`Topbar: cannot connect ${signal}: ${e}`);
        }
    }

    _disconnectSignals(list) {
        for (const {obj, id} of list) {
            try {
                obj.disconnect(id);
            } catch (_e) {}
        }
        list.length = 0;
    }

    /**
     * Register a real PanelMenu.Button with GNOME's menu manager so its popup
     * behaves like a native panel menu (grab, focus, auto-close). addToStatusArea
     * also gives us a statusArea role that is removed automatically on destroy.
     */
    _registerStatusButton(role, button, box) {
        const panel = Main.panel;
        if (!panel || !button)
            return;
        try {
            // Re-enable after a failed/partial cycle can leave a stale GG role
            // behind. Only evict roles we own (gg* prefix) to avoid touching
            // native GNOME indicators.
            const existing = panel.statusArea?.[role];
            if (existing && role.startsWith('gg')) {
                try {
                    existing.destroy?.();
                } catch (_e) {}
                try {
                    if (panel.statusArea?.[role] === existing)
                        delete panel.statusArea[role];
                } catch (_e) {}
            }
            panel.addToStatusArea(role, button, 0, box);
            if (!this._registeredRoles.includes(role))
                this._registeredRoles.push(role);
        } catch (e) {
            this._logger?.warn(`Topbar status role ${role} unavailable: ${e}`);
            try {
                if (button.menu && !button.menu._openChangedConnected) {
                    panel.menuManager?.addMenu?.(button.menu);
                    button.menu._openChangedConnected = true;
                }
            } catch (_e) {}
        }
    }

    /** Coalesce layout rebuilds caused by indicators added by other extensions. */
    _scheduleRelayout() {
        if (!this._enabled || this._rebuildingLayout || this._laterId !== 0)
            return;
        const laters = global.compositor?.get_laters?.();
        if (!laters) {
            this._applyLayout();
            return;
        }
        try {
            this._laterId = laters.add(Meta.LaterType.BEFORE_REDRAW, () => {
                this._laterId = 0;
                if (this._enabled)
                    this._applyLayout();
                return GLib.SOURCE_REMOVE;
            });
        } catch (e) {
            this._laterId = 0;
            this._applyLayout();
        }
    }

    _connectSettings() {
        const settings = this._settings();
        if (!settings)
            return;
        for (const key of SETTINGS_KEYS) {
            try {
                this._settingsIds.push(
                    settings.connect(`changed::${key}`, () => this._onSettingsChanged()));
            } catch (_e) {}
        }
    }

    _disconnectSettings() {
        const settings = this._settings();
        if (settings) {
            for (const id of this._settingsIds) {
                try {
                    settings.disconnect(id);
                } catch (_e) {}
            }
        }
        this._settingsIds = [];
    }

    _onSettingsChanged() {
        const panel = Main.panel;
        if (!panel || !this._enabled)
            return;
        this._applyBlur(panel);
        this._applyDynamicStyles(panel);
        this._compactNativePopups();
        this._applyPopupConstraints();
        this._applyLayout();
        this._updateSystemIcon();
        this._syncApp();
    }

    // ------------------------------------------------------ popover sizing
    /**
     * Wrap a native GNOME popover's content in a real St.ScrollView. The
     * wrapper is idempotent and fully reversible, so disable() hands the
     * untouched widget tree back to GNOME.
     */
    _wrapPopupMenu(menu, kind) {
        if (menu?._ggWrapper?.menu === menu)
            return;
        const box = menu.box;
        const children = box?.get_children ? [...box.get_children()] : [];
        if (!box || children.length === 0)
            return;

        const inner = new St.BoxLayout({
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            style_class: 'gg-topbar-popover-content',
        });
        for (const child of children) {
            try {
                box.remove_child(child);
            } catch (_e) {
                continue;
            }
            inner.add_child(child);
        }

        const scroll = new St.ScrollView({
            child: inner,
            style_class: `gg-topbar-popover-scroll gg-topbar-popover-${kind}`,
            x_expand: true,
            y_expand: true,
            hscrollbar_policy: St.PolicyType.NEVER,
            vscrollbar_policy: St.PolicyType.AUTOMATIC,
            overlay_scrollbars: true,
        });
        box.add_child(scroll);

        menu._ggWrapper = {menu, box, scroll, inner};
    }

    _unwrapPopupMenu(menu) {
        const wrapper = menu?._ggWrapper;
        if (!wrapper || wrapper.menu !== menu)
            return;
        const children = wrapper.inner?.get_children
            ? [...wrapper.inner.get_children()]
            : [];
        for (const child of children) {
            try {
                wrapper.inner.remove_child(child);
            } catch (_e) {
                continue;
            }
            try {
                wrapper.box.add_child(child);
            } catch (_e) {}
        }
        try {
            wrapper.scroll.destroy();
        } catch (_e) {}
        delete menu._ggWrapper;
    }

    _compactNativePopups() {
        const panel = Main.panel;
        if (!panel)
            return;
        const dateMenu = panel.statusArea?.dateMenu;
        const quickSettings = panel.statusArea?.quickSettings;
        // DateMenu is built with a single content bin; QuickSettings with a
        // single grid. Both are safe to wrap without touching menu managers.
        // A failure in the optional Liquid-Glass panel must never abort the
        // topbar enable path: the macOS layout still has to be applied.
        try {
            if (dateMenu?.menu) {
                this._wrapPopupMenu(dateMenu.menu, 'date');
                this._installNotificationClearHeader();
            }
            if (quickSettings?.menu) {
                this._wrapPopupMenu(quickSettings.menu, 'control');
                this._buildCustomControlCenter(quickSettings.menu);
            }
        } catch (e) {
            this._logger?.warn(`Topbar control-centre setup failed: ${e}`);
            try {
                this._restoreNativeControlCenter();
            } catch (_e) {}
        }
    }

    _uncompactNativePopups() {
        const panel = Main.panel;
        if (!panel)
            return;
        this._unwrapPopupMenu(panel.statusArea?.dateMenu?.menu);
        this._unwrapPopupMenu(panel.statusArea?.quickSettings?.menu);
    }

    /**
     * GNOME 48 already ships a "Clear" button, but at the bottom of the
     * notification list beside Do Not Disturb. Move that same live button into
     * a compact top header so DND stays bottom-left and Clear sits top-right.
     * The original parent and layout flags are restored on disable().
     */
    _installNotificationClearHeader() {
        if (this._notificationHeader)
            return;
        const messageList =
            Main.panel?.statusArea?.dateMenu?.menu?._messageList;
        const clear = messageList?._clearButton;
        const content = messageList?._scrollView?.get_parent?.();
        const parent = clear?.get_parent?.();
        if (!messageList || !clear || !content || !parent)
            return;

        const children = parent.get_children?.() ?? [];
        const header = new St.BoxLayout({
            style_class: 'gg-notifications-header',
            x_expand: true,
            y_expand: false,
        });
        const title = new St.Label({
            style_class: 'gg-notifications-title',
            text: 'Notifications',
            x_expand: true,
            y_align: Clutter.ActorAlign.CENTER,
        });
        header.add_child(title);

        this._notificationClearOriginal = {
            parent,
            index: Math.max(0, children.indexOf(clear)),
            x_expand: clear.x_expand,
            x_align: clear.x_align,
            visible: clear.visible,
        };
        try {
            parent.remove_child(clear);
        } catch (_e) {
            this._notificationClearOriginal = null;
            header.destroy();
            return;
        }
        clear.x_expand = false;
        clear.x_align = Clutter.ActorAlign.END;
        clear.add_style_class_name('gg-notifications-clear');
        header.add_child(clear);

        // GNOME hides Clear when the "No Notifications" placeholder is shown.
        // In this layout the button is a permanent header affordance, so keep
        // it visible even on an empty list. Reactivity still follows can-clear.
        const keepClearVisible = () => {
            try {
                clear.visible = true;
            } catch (_e) {}
        };
        if (messageList._placeholder) {
            this._connect(messageList._placeholder, 'notify::visible',
                keepClearVisible, this._notificationSignals);
        }
        keepClearVisible();

        try {
            content.insert_child_at_index(header, 0);
        } catch (_e) {
            try {
                content.add_child(header);
            } catch (_ignored) {}
        }
        this._notificationHeader = header;
    }

    _restoreNotificationClearHeader() {
        const header = this._notificationHeader;
        this._disconnectSignals(this._notificationSignals);
        this._notificationSignals = [];
        if (!header)
            return;
        const clear = Main.panel?.statusArea?.dateMenu?.menu?._messageList?._clearButton;
        const original = this._notificationClearOriginal ?? {};

        try {
            header.remove_child(clear);
        } catch (_e) {}
        if (clear) {
            clear.remove_style_class_name?.('gg-notifications-clear');
            if (original.x_expand !== undefined)
                clear.x_expand = original.x_expand;
            if (original.x_align !== undefined)
                clear.x_align = original.x_align;
            if (original.visible !== undefined)
                clear.visible = original.visible;
        }
        const parent = original.parent;
        if (parent && clear) {
            try {
                parent.insert_child_at_index(clear, original.index ?? 0);
            } catch (_e) {
                try {
                    parent.add_child(clear);
                } catch (_ignored) {}
            }
        }
        try {
            header.get_parent?.()?.remove_child?.(header);
        } catch (_e) {}
        try {
            header.destroy();
        } catch (_e) {}
        this._notificationHeader = null;
        this._notificationClearOriginal = null;
    }

    /** Keep every popover inside the primary monitor, whatever it contains. */
    _applyPopupConstraints() {
        const monitor = Main.layoutManager?.primaryMonitor;
        const screenW = monitor?.width ?? 1366;
        const screenH = monitor?.height ?? 768;
        const maxW = Math.max(240, Math.min(360, screenW - 48));
        const dateH = Math.max(220, Math.min(430, screenH - 92));
        // The macOS control centre is a tall stack of independent tiles.
        const controlH = Math.max(dateH, Math.min(640, screenH - 72));

        const menus = [
            [Main.panel?.statusArea?.dateMenu?.menu, dateH],
            [Main.panel?.statusArea?.quickSettings?.menu, controlH],
        ];
        for (const [menu, maxH] of menus) {
            const scroll = menu?._ggWrapper?.scroll;
            if (!scroll)
                continue;
            try {
                scroll.set_style(`max-width: ${maxW}px; max-height: ${maxH}px;`);
            } catch (_e) {}
        }
    }

    // ------------------------------------------- liquid-glass control centre
    _ccIcon(name, size = 16) {
        const icon = new St.Icon({
            style_class: 'gg-cc-icon',
            icon_name: name,
            icon_size: size,
        });
        return icon;
    }

    _ccLabel(text, styleClass, options = {}) {
        const label = new St.Label({
            style_class: styleClass,
            text: text ?? '',
            y_align: Clutter.ActorAlign.CENTER,
            ...options,
        });
        try {
            label.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        } catch (_e) {}
        return label;
    }

    _ccPill({icon, title, subtitle, onClick, onMenuOpen, menuLabel = 'Options',
        styleClass = ''}) {
        const button = new St.Button({
            style_class: `gg-cc-pill ${styleClass}`.trim(),
            can_focus: true,
            reactive: true,
        });
        const box = new St.BoxLayout({style_class: 'gg-cc-pill-box', x_expand: true});
        const iconActor = typeof icon === 'string' ? this._ccIcon(icon) : icon;
        const iconWrap = new St.Bin({style_class: 'gg-cc-round-icon', child: iconActor});
        box.add_child(iconWrap);

        const textBox = new St.BoxLayout({
            style_class: 'gg-cc-pill-text',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        const titleActor = this._ccLabel(title, 'gg-cc-title');
        textBox.add_child(titleActor);
        let subtitleActor = null;
        if (subtitle !== undefined && subtitle !== null) {
            subtitleActor = this._ccLabel(subtitle, 'gg-cc-subtitle');
            textBox.add_child(subtitleActor);
        }
        box.add_child(textBox);

        // A dedicated chevron opens the selection submenu. Using a separate
        // reactive child prevents the quick-action click from firing too.
        let menuButton = null;
        if (onMenuOpen) {
            menuButton = new St.Button({
                style_class: 'gg-cc-menu-button',
                can_focus: true,
                reactive: true,
                child: new St.Icon({
                    icon_name: 'go-next-symbolic',
                    icon_size: 12,
                }),
            });
            try {
                menuButton.set_accessible_name?.(menuLabel);
            } catch (_e) {}
            menuButton.connect('button-press-event', (_actor, event) => {
                if (event?.get_button?.() !== 1)
                    return Clutter.EVENT_PROPAGATE;
                try {
                    onMenuOpen();
                } catch (_e) {}
                return Clutter.EVENT_STOP;
            });
            box.add_child(menuButton);
        }

        button.set_child(box);
        if (onClick)
            button.connect('clicked', onClick);
        return {
            button, title: titleActor, subtitle: subtitleActor,
            icon: iconWrap, menuButton,
        };
    }

    _ccRoundButton({icon, label, onClick, styleClass = ''}) {
        const button = new St.Button({
            style_class: `gg-cc-round-button ${styleClass}`.trim(),
            can_focus: true,
            reactive: true,
        });
        const iconActor = this._ccIcon(icon, 18);
        button.set_child(iconActor);
        button._ggIcon = iconActor;
        try {
            button.set_accessible_name?.(label ?? '');
        } catch (_e) {}
        if (onClick)
            button.connect('clicked', onClick);
        return button;
    }

    /**
     * A glass pill with two clearly separate actions:
     *   - clicking the body fires the native toggle (Wi-Fi/Bluetooth on/off);
     *   - clicking the chevron opens the native selection submenu.
     * We keep the native item in GNOME's grid (alive and functional) and only
     * mirror its state, so no actor has to be reparented or restored later.
     */
    _ccStatusPill({item, icon, title, subtitleOf, fallbackSubtitle, panel}) {
        const openMenu = () => {
            if (item?.menu) {
                try {
                    item.menu.open();
                    return;
                } catch (_e) {}
            }
            this._spawn(`gnome-control-center ${panel}`);
        };
        const pill = this._ccPill({
            icon,
            title,
            subtitle: fallbackSubtitle,
            // Quick action: emit 'clicked' on the native toggle, which is
            // wired to activate()/toggleActive() by GNOME. No menu opens.
            onClick: () => {
                if (item) {
                    try {
                        item.emit('clicked');
                        return;
                    } catch (_e) {}
                }
                this._spawn(`gnome-control-center ${panel}`);
            },
            onMenuOpen: openMenu,
            menuLabel: `${title} — options`,
        });
        if (item && subtitleOf) {
            const sync = () => {
                let value;
                try {
                    value = subtitleOf(item);
                } catch (_e) {
                    value = null;
                }
                pill.subtitle.text = value || fallbackSubtitle;
            };
            this._connect(item, 'notify::subtitle', sync, this._controlSignals);
            this._connect(item, 'notify::checked', sync, this._controlSignals);
            sync();
        }
        return pill.button;
    }

    _ccFindItem(items, regex) {
        return (items ?? []).find(item => regex.test(item.title ?? '')) ?? null;
    }

    _ccPrivacyPill(quick) {
        const sources = [
            {label: 'Caméra', indicator: quick?._camera?._indicator},
            {label: 'Localisation', indicator: quick?._location?._indicator},
            {label: 'Partage', indicator: quick?._remoteAccess?._indicator},
        ].filter(source => source.indicator?.visible);
        if (sources.length === 0)
            return null;
        return this._ccPill({
            icon: 'channel-secure-symbolic',
            title: 'Accès récent',
            subtitle: sources.map(source => source.label).join(', '),
            onClick: () => this._spawn('gnome-control-center privacy'),
            styleClass: 'gg-cc-privacy',
        }).button;
    }

    _ccMediaTile() {
        const tile = new St.Bin({style_class: 'gg-cc-media-tile'});
        const box = new St.BoxLayout({
            style_class: 'gg-cc-media-box',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });

        // Album art at the top-left, title/artist stacked below it.
        const artBox = new St.BoxLayout({
            style_class: 'gg-cc-media-art-box',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            x_align: Clutter.ActorAlign.START,
        });
        this._mediaIcon = new St.Icon({
            style_class: 'gg-cc-art',
            icon_name: 'music-app-symbolic',
            icon_size: 34,
        });
        artBox.add_child(this._mediaIcon);
        const textBox = new St.BoxLayout({
            style_class: 'gg-cc-media-text',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        this._mediaTitle = this._ccLabel('Not Playing', 'gg-cc-media-title');
        this._mediaSubtitle = this._ccLabel('', 'gg-cc-media-subtitle');
        textBox.add_child(this._mediaTitle);
        textBox.add_child(this._mediaSubtitle);
        artBox.add_child(textBox);
        box.add_child(artBox);

        const controls = new St.BoxLayout({
            style_class: 'gg-cc-media-controls',
            x_align: Clutter.ActorAlign.CENTER,
            x_expand: true,
        });
        this._mediaPrevButton = this._ccRoundButton({
            icon: 'media-skip-backward-symbolic',
            label: 'Précédent',
            onClick: () => this._mprisPlayer?.previous?.(),
            styleClass: 'gg-cc-media-button',
        });
        const play = this._ccRoundButton({
            icon: 'media-playback-start-symbolic',
            label: 'Lecture / Pause',
            onClick: () => this._mprisPlayer?.playPause?.(),
            styleClass: 'gg-cc-media-button gg-cc-media-play',
        });
        this._mediaPlayIcon = play._ggIcon ?? null;
        this._mediaNextButton = this._ccRoundButton({
            icon: 'media-skip-forward-symbolic',
            label: 'Suivant',
            onClick: () => this._mprisPlayer?.next?.(),
            styleClass: 'gg-cc-media-button',
        });
        controls.add_child(this._mediaPrevButton);
        controls.add_child(play);
        controls.add_child(this._mediaNextButton);
        box.add_child(controls);

        // The two round utility buttons live directly under the media player,
        // spanning the same width.
        const roundRow = new St.BoxLayout({
            style_class: 'gg-cc-round-row',
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
        });
        const screenButton = this._ccRoundButton({
            icon: 'screen-shared-symbolic',
            label: 'Recopie d’écran',
            onClick: () => this._spawn('gnome-control-center display'),
        });
        const layoutButton = this._ccRoundButton({
            icon: 'view-grid-symbolic',
            label: 'Organisation des fenêtres',
            onClick: () => this._spawn('gnome-control-center multitasking'),
        });
        screenButton.x_expand = true;
        layoutButton.x_expand = true;
        roundRow.add_child(screenButton);
        roundRow.add_child(layoutButton);
        box.add_child(roundRow);

        tile.child = box;
        return tile;
    }

    _setMprisPlayer(player) {
        if (this._mediaSignalId) {
            try {
                this._mprisPlayer?.disconnect(this._mediaSignalId);
            } catch (_e) {}
            this._mediaSignalId = 0;
        }
        this._mprisPlayer = player;
        if (player) {
            try {
                this._mediaSignalId = player.connect('changed',
                    () => this._updateMprisTile());
            } catch (_e) {
                this._mediaSignalId = 0;
            }
        }
        this._updateMprisTile();
    }

    _updateMprisTile() {
        if (!this._mediaTitle)
            return;
        const player = this._mprisPlayer;
        const playing = player?.status === 'Playing';
        this._mediaTitle.text = player?.trackTitle || 'Not Playing';
        this._mediaSubtitle.text = (player?.trackArtists ?? []).join(', ');

        const cover = player?.trackCoverUrl;
        try {
            if (cover?.startsWith('file://')) {
                this._mediaIcon.gicon =
                    new Gio.FileIcon({file: Gio.File.new_for_uri(cover)});
                this._mediaIcon.icon_name = null;
            } else {
                this._mediaIcon.gicon = null;
                this._mediaIcon.icon_name = 'music-app-symbolic';
            }
        } catch (_e) {
            this._mediaIcon.gicon = null;
            this._mediaIcon.icon_name = 'music-app-symbolic';
        }

        if (this._mediaPlayIcon) {
            this._mediaPlayIcon.icon_name = playing
                ? 'media-playback-pause-symbolic'
                : 'media-playback-start-symbolic';
        }
        for (const [button, can] of [
            [this._mediaPrevButton, player?.canGoPrevious],
            [this._mediaNextButton, player?.canGoNext],
        ]) {
            try {
                button.reactive = !!can;
                button.can_focus = !!can;
            } catch (_e) {}
        }
    }

    _ccFocusPill() {
        const settings = new Gio.Settings({
            schema_id: 'org.gnome.desktop.notifications',
        });
        this._controlSettings.push(settings);
        const pill = this._ccPill({
            icon: 'weather-clear-night-symbolic',
            title: 'Concentration',
            subtitle: '',
            onClick: () => {
                settings.set_boolean('show-banners',
                    !settings.get_boolean('show-banners'));
            },
            // Focus options live in GNOME Settings → Notifications.
            onMenuOpen: () => this._spawn('gnome-control-center notifications'),
            menuLabel: 'Concentration — options',
            styleClass: 'gg-cc-focus',
        });
        const sync = () => {
            pill.subtitle.text = settings.get_boolean('show-banners')
                ? 'Désactivée'
                : 'Activée';
        };
        this._connect(settings, 'changed::show-banners', sync, this._controlSignals);
        sync();
        return pill.button;
    }

    _ccSliderTile(item, title, fallbackIcon) {
        const tile = new St.BoxLayout({
            style_class: 'gg-cc-slider-pill gg-cc-slider-tile',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        const head = new St.BoxLayout({
            style_class: 'gg-cc-slider-head',
            x_expand: true,
        });
        const sliderIcon = this._ccIcon(fallbackIcon, 16);
        sliderIcon.x_align = Clutter.ActorAlign.CENTER;
        sliderIcon.y_align = Clutter.ActorAlign.CENTER;
        const iconWrap = new St.Bin({
            style_class: 'gg-cc-round-icon gg-cc-slider-icon',
            child: sliderIcon,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });
        head.add_child(iconWrap);
        const label = this._ccLabel(title, 'gg-cc-title');
        head.add_child(label);
        tile.add_child(head);

        if (item) {
            // Follow GNOME's own icon-name so mute/level changes are reflected
            // on our glass disc too, not only on the embedded native slider.
            const syncIcon = () => {
                try {
                    const name = item.icon_name || fallbackIcon;
                    if (name)
                        sliderIcon.icon_name = name;
                } catch (_e) {}
            };
            this._connect(item, 'notify::icon-name', syncIcon,
                this._controlSignals);
            syncIcon();

            item.add_style_class_name('gg-cc-native-slider');
            try {
                if (item._menuButton && item._menuButton.visible) {
                    this._hiddenMenuButtons.push({
                        button: item._menuButton,
                        visible: item._menuButton.visible,
                    });
                    item._menuButton.visible = false;
                }
            } catch (_e) {}
            if (!this._controlNativeItems.includes(item))
                this._controlNativeItems.push(item);
            tile.add_child(item);
        } else {
            // No native backend (e.g. VM without backlight): keep the tile
            // visible with a neutral placeholder instead of an empty box.
            const placeholder = this._ccLabel('—', 'gg-cc-subtitle');
            tile.add_child(placeholder);
        }
        return tile;
    }

    /**
     * Replace the native quick-settings grid with a macOS-style modular panel.
     * Native items (Wi-Fi, Bluetooth, brightness, volume) are reused so every
     * control stays bound to GNOME; only their container/presentation changes.
     */
    _buildCustomControlCenter(menu) {
        if (this._controlRoot || !menu)
            return;
        const quick = Main.panel?.statusArea?.quickSettings;
        if (!quick)
            return;

        const host = menu._ggWrapper?.inner ?? menu.box;
        if (!host)
            return;

        const nativeGrid = menu._grid ??
            (host.get_children?.() ?? []).find(child =>
                child.has_style_class_name?.('quick-settings-grid'));
        if (nativeGrid && nativeGrid.get_parent?.() === host) {
            try {
                host.remove_child(nativeGrid);
            } catch (_e) {}
        }
        this._controlNativeGrid = nativeGrid;
        this._controlHost = host;
        try {
            menu.box.add_style_class_name?.('gg-cc-host');
        } catch (_e) {}

        const root = new St.BoxLayout({
            style_class: 'gg-cc-root',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
            y_expand: true,
        });
        this._controlRoot = root;

        const privacy = this._ccPrivacyPill(quick);
        if (privacy)
            root.add_child(privacy);

        const main = new St.BoxLayout({
            style_class: 'gg-cc-main',
            x_expand: true,
        });
        const left = new St.BoxLayout({
            style_class: 'gg-cc-column gg-cc-left',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        const right = new St.BoxLayout({
            style_class: 'gg-cc-column gg-cc-right',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });

        // Left stack: Wi-Fi (live network name), Bluetooth (On/Off), AirDrop.
        // GNOME's Wi-Fi toggle title is the device name, so locate it by its
        // fixed position: wired(0), wireless(1), modem(2), bt(3), vpn(4).
        const networkItems = quick._network?.quickSettingsItems ?? [];
        const wifiItem = networkItems[1] ?? null;
        left.add_child(this._ccStatusPill({
            item: wifiItem,
            icon: 'network-wireless-symbolic',
            title: 'Wi-Fi',
            subtitleOf: item => item.subtitle,
            fallbackSubtitle: 'Not connected',
            panel: 'wifi',
        }));
        const btItem = this._ccFindItem(quick._bluetooth?.quickSettingsItems,
            /bluetooth|blueetooth/i);
        left.add_child(this._ccStatusPill({
            item: btItem,
            icon: 'bluetooth-symbolic',
            title: 'Bluetooth',
            subtitleOf: item => item.checked ? 'On' : 'Off',
            fallbackSubtitle: 'On',
            panel: 'bluetooth',
        }));
        left.add_child(this._ccPill({
            icon: 'multimedia-share-symbolic',
            title: 'AirDrop',
            subtitle: 'Everyone',
            onClick: () => this._spawn('gnome-control-center sharing'),
        }).button);

        // Media tile now contains the two round buttons under the player.
        right.add_child(this._ccMediaTile());
        main.add_child(left);
        main.add_child(right);
        root.add_child(main);

        // Sound and brightness sit directly under the toggles/media row so
        // their glass icon tiles stay in view without scrolling.
        const sliders = new St.BoxLayout({
            style_class: 'gg-cc-sliders',
            orientation: Clutter.Orientation.VERTICAL,
            x_expand: true,
        });
        sliders.add_child(this._ccSliderTile(
            quick._brightness?.quickSettingsItems?.[0],
            'Display', 'display-brightness-symbolic'));
        sliders.add_child(this._ccSliderTile(
            quick._volumeOutput?.quickSettingsItems?.[0],
            'Sound', 'audio-volume-high-symbolic'));
        root.add_child(sliders);

        const utilities = new St.BoxLayout({
            style_class: 'gg-cc-utilities',
            x_expand: true,
        });
        utilities.add_child(this._ccRoundButton({
            icon: 'preferences-system-accessibility-symbolic',
            label: 'Accessibilité',
            onClick: () => this._spawn('gnome-control-center universal-access'),
        }));
        const interfaceSettings = new Gio.Settings({
            schema_id: 'org.gnome.desktop.interface',
        });
        this._controlSettings.push(interfaceSettings);
        const darkIcon = {name: 'weather-clear-night-symbolic'};
        const darkButton = this._ccRoundButton({
            icon: darkIcon.name,
            label: 'Mode sombre',
            onClick: () => {
                const dark = interfaceSettings.get_string('color-scheme') === 'prefer-dark';
                interfaceSettings.set_string('color-scheme',
                    dark ? 'prefer-default' : 'prefer-dark');
                darkIcon.name = dark
                    ? 'weather-clear-symbolic'
                    : 'weather-clear-night-symbolic';
                darkButton.set_child(this._ccIcon(darkIcon.name, 18));
            },
        });
        utilities.add_child(darkButton);
        utilities.add_child(this._ccFocusPill());
        root.add_child(utilities);

        const editControls = new St.Button({
            style_class: 'gg-cc-edit-controls',
            can_focus: true,
            reactive: true,
            x_expand: true,
            x_align: Clutter.ActorAlign.CENTER,
        });
        const editLabel = this._ccLabel('Edit Controls', 'gg-cc-title');
        editLabel.x_align = Clutter.ActorAlign.CENTER;
        editControls.set_child(editLabel);
        try {
            editControls.set_accessible_name?.('Edit Controls');
        } catch (_e) {}
        editControls.connect('clicked', () => this._spawn('gnome-control-center'));
        root.add_child(editControls);

        host.add_child(root);

        this._mprisSource = new MprisSource();
        this._connect(this._mprisSource, 'player-added',
            (_source, player) => this._setMprisPlayer(player), this._controlSignals);
        this._connect(this._mprisSource, 'player-removed',
            (_source, player) => {
                if (this._mprisPlayer === player)
                    this._setMprisPlayer(null);
            }, this._controlSignals);
        this._updateMprisTile();
    }

    /** Re-layout once GNOME finishes creating its quick-settings indicators. */
    _rebuildCustomControlCenter() {
        if (!this._enabled || !this._controlRoot)
            return;
        const menu = Main.panel?.statusArea?.quickSettings?.menu;
        if (!menu)
            return;
        try {
            this._restoreNativeControlCenter();
            this._wrapPopupMenu(menu, 'control');
            this._buildCustomControlCenter(menu);
        } catch (e) {
            this._logger?.warn(`Topbar control-centre rebuild failed: ${e}`);
            try {
                this._restoreNativeControlCenter();
            } catch (_e) {}
        }
    }

    _restoreNativeControlCenter() {
        this._disconnectSignals(this._controlSignals);
        this._controlSettings = [];
        if (this._mediaSignalId) {
            try {
                this._mprisPlayer?.disconnect(this._mediaSignalId);
            } catch (_e) {}
            this._mediaSignalId = 0;
        }
        try {
            this._mprisSource?.run_dispose?.();
        } catch (_e) {}
        this._mprisSource = null;
        this._mprisPlayer = null;

        // Reparent native GNOME items back into their grid before we destroy
        // our custom tree, otherwise destroy() would kill live indicators.
        for (const item of this._controlNativeItems) {
            try {
                const parent = item.get_parent?.();
                if (parent)
                    parent.remove_child(item);
            } catch (_e) {}
            try {
                this._controlNativeGrid?.add_child(item);
            } catch (_e) {}
        }
        this._controlNativeItems = [];

        // Restore native menu buttons we hid while embedding sliders.
        for (const {button, visible} of this._hiddenMenuButtons) {
            try {
                button.visible = visible;
            } catch (_e) {}
        }
        this._hiddenMenuButtons = [];

        if (this._controlRoot && this._controlHost) {
            try {
                this._controlHost.remove_child(this._controlRoot);
            } catch (_e) {}
            try {
                this._controlRoot.destroy();
            } catch (_e) {}
        }
        if (this._controlNativeGrid && this._controlHost) {
            try {
                this._controlHost.add_child(this._controlNativeGrid);
            } catch (_e) {}
        }
        try {
            Main.panel?.statusArea?.quickSettings?.menu?.box
                ?.remove_style_class_name?.('gg-cc-host');
        } catch (_e) {}
        this._controlRoot = null;
        this._controlHost = null;
        this._controlNativeGrid = null;
        this._mediaTitle = this._mediaSubtitle = this._mediaIcon = null;
        this._mediaPlayIcon = this._mediaPrevButton = this._mediaNextButton = null;
    }

    // ------------------------------------------------------------------ blur
    _applyBlur(panel) {
        try {
            const sigma = this._getInt('topbar-blur-sigma', 30);
            if (sigma <= 0) {
                this._removeBlur(panel);
                return;
            }
            const brightness = this._getDouble('topbar-brightness', 0.82);
            let effect = panel.get_effect('gg-topbar-blur');
            if (!effect) {
                effect = new Shell.BlurEffect({
                    brightness,
                    mode: Shell.BlurMode?.BACKGROUND ?? 0,
                });
                panel.add_effect_with_name('gg-topbar-blur', effect);
            }
            effect.brightness = brightness;
            if ('sigma' in effect)
                effect.sigma = sigma;
            if ('radius' in effect)
                effect.radius = sigma;
            this._blurEffect = effect;
        } catch (error) {
            this._blurEffect = null;
            this._logger?.warn(`Topbar blur unavailable, CSS fallback: ${error}`);
        }
    }

    _removeBlur(panel) {
        try {
            if (panel.get_effect('gg-topbar-blur'))
                panel.remove_effect_by_name('gg-topbar-blur');
        } catch (error) {
            this._logger?.warn(`Topbar blur cleanup failed: ${error}`);
        } finally {
            this._blurEffect = null;
        }
    }

    // ------------------------------------------------------- dynamic styling
    _applyDynamicStyles(panel) {
        const base = clamp(this._getDouble('topbar-opacity', 0.30), 0, 1);
        const opacity = this._solid ? clamp(base + 0.52, 0, 1) : base;
        const startOpacity = clamp(opacity + 0.08, 0, 1);
        const endOpacity = clamp(opacity - 0.04, 0, 1);
        // Warm translucent brown sampled from the supplied macOS wallpaper
        // strip (#795841 -> #6B5543), with a darker warm state for solid mode.
        const startColor = this._solid ? '46,34,28' : '121,88,65';
        const endColor = this._solid ? '28,21,18' : '107,85,67';

        panel.set_style(
            `background-gradient-direction: vertical; ` +
            `background-gradient-start: rgba(${startColor},${startOpacity.toFixed(2)}); ` +
            `background-gradient-end: rgba(${endColor},${endOpacity.toFixed(2)});`
        );

        // 40 matches the prefs spin range; the old code silently clamped at 20.
        this._applyButtonRadius(
            panel, clamp(this._getInt('topbar-button-radius', 6), 0, 40));
    }

    _applyButtonRadius(panel, radius) {
        const boxes = [panel._leftBox, panel._centerBox, panel._rightBox].filter(Boolean);
        for (const box of boxes) {
            for (const child of box.get_children?.() ?? []) {
                try {
                    if (child.has_style_class_name?.('panel-button'))
                        child.set_style(`border-radius: ${radius}px;`);
                } catch (_e) {}
            }
        }
    }

    _clearDynamicStyles(panel) {
        try {
            panel.set_style(null);
        } catch (_e) {}
        const boxes = [panel._leftBox, panel._centerBox, panel._rightBox].filter(Boolean);
        for (const box of boxes) {
            for (const child of box.get_children?.() ?? []) {
                try {
                    if (child.has_style_class_name?.('panel-button'))
                        child.set_style(null);
                } catch (_e) {}
            }
        }
    }

    // ------------------------------------------------------------- actors
    _buildActors() {
        // 1. System logo/menu (replaces the native Activities button).
        this._systemButton = new PanelMenu.Button(0.0, 'Golden Gate System Menu');
        this._systemButton.add_style_class_name('gg-topbar-system-button');
        this._systemIcon = new St.Icon({
            style_class: 'gg-topbar-system-icon',
            icon_size: 16,
        });
        this._systemButton.add_child(this._systemIcon);
        this._updateSystemIcon();
        this._fillSystemMenu(this._systemButton.menu);
        this._registerStatusButton('ggSystemMenu', this._systemButton, 'left');

        // 2. Bold active application name. It is itself a real panel menu
        //    button: About / Hide / Quit, matching the macOS top bar.
        this._appLabelButton = new PanelMenu.Button(
            0.0, 'Golden Gate Active Application');
        this._appLabelButton.add_style_class_name('gg-topbar-app-label-button');
        const appBox = new St.BoxLayout({style_class: 'gg-topbar-app-box'});
        this._appLabel = new St.Label({
            style_class: 'gg-topbar-app-label',
            text: this._getString('topbar-idle-label', 'Bureau'),
            y_align: Clutter.ActorAlign.CENTER,
        });
        try {
            this._appLabel.clutter_text.ellipsize = Pango.EllipsizeMode.END;
        } catch (_e) {}
        appBox.add_child(this._appLabel);
        this._appLabelButton.add_child(appBox);
        this._fillAppNameMenu(this._appLabelButton.menu);
        this._registerStatusButton('ggAppName', this._appLabelButton, 'left');

        // 3. Textual macOS-style menubar. Each button owns a real popup menu
        //    populated from the focused app's GAppInfo actions and its windows.
        for (const def of MENU_DEFS) {
            const button = new PanelMenu.Button(0.0, `${def.label} menu`);
            button.add_style_class_name(
                'gg-topbar-app-menu-button gg-topbar-menubar-button');
            const label = new St.Label({
                style_class: 'gg-topbar-menubar-label',
                text: def.label,
                y_align: Clutter.ActorAlign.CENTER,
            });
            button.add_child(label);
            button.container.visible = false;
            button.visible = false;
            this._menuBarButtons.push({def, button, label});
            this._registerStatusButton(`ggMenu${def.id}`, button, 'left');
        }

        // 4. Wi-Fi and Battery mirrors. They reuse the live icons from GNOME's
        //    quick-settings indicators, but sit before Search as requested.
        this._wifiButton = new PanelMenu.Button(0.0, 'Wi-Fi');
        this._wifiButton.add_style_class_name('gg-topbar-status-button gg-topbar-wifi-button');
        this._wifiIcon = new St.Icon({
            style_class: 'gg-topbar-status-icon gg-topbar-wifi-icon',
            icon_size: 16,
        });
        this._wifiButton.add_child(this._wifiIcon);
        this._fillWifiMenu(this._wifiButton.menu);
        this._registerStatusButton('ggWifi', this._wifiButton, 'right');

        this._batteryButton = new PanelMenu.Button(0.0, 'Battery');
        this._batteryButton.add_style_class_name('gg-topbar-status-button gg-topbar-battery-button');
        this._batteryIcon = new St.Icon({
            style_class: 'gg-topbar-status-icon gg-topbar-battery-icon',
            icon_size: 16,
        });
        this._batteryButton.add_child(this._batteryIcon);
        this._fillBatteryMenu(this._batteryButton.menu);
        this._registerStatusButton('ggBattery', this._batteryButton, 'right');

        // 5. Spotlight-like search button. PanelMenu.Button has no 'clicked'
        //    signal in GNOME 48, so use a primary button-press handler.
        this._searchButton = new PanelMenu.Button(0.0, 'Golden Gate Search', true);
        this._searchButton.add_style_class_name('gg-topbar-search-button');
        this._searchIcon = new St.Icon({
            style_class: 'gg-topbar-search-icon',
            icon_size: 16,
        });
        this._setBundledOrThemeIcon(this._searchIcon, {
            bundledParts: ['assets', 'icons', 'GoldenGate-Icons', 'scalable', 'actions', 'system-search-symbolic.svg'],
            iconName: 'system-search-symbolic',
        });
        this._searchButton.add_child(this._searchIcon);
        this._onPrimaryAction(this._searchButton, () => {
            try {
                Main.overview.toggle();
            } catch (e) {
                this._logger?.warn(`Topbar search failed: ${e}`);
            }
        });

        // Tag our real dropdowns for the glass CSS. The dummy menu on the
        // search button has the button as its actor: skip it.
        const menuButtons = [
            this._systemButton,
            this._appLabelButton,
            this._wifiButton,
            this._batteryButton,
            ...this._menuBarButtons.map(entry => entry.button),
        ];
        for (const button of menuButtons) {
            try {
                button.menu?.actor?.add_style_class_name?.('gg-topbar-menu');
            } catch (_e) {}
        }
    }

    /** PanelMenu.Button uses vfunc_event(), not a 'clicked' signal. */
    _onPrimaryAction(button, callback) {
        button.connect('button-press-event', (_actor, event) => {
            if (event?.get_button?.() !== 1)
                return Clutter.EVENT_PROPAGATE;
            callback(event);
            return Clutter.EVENT_STOP;
        });
    }

    _bundledIconPath(...parts) {
        const extPath = this._core?._extension?.path;
        if (!extPath)
            return null;
        const path = GLib.build_filenamev([extPath, ...parts]);
        return GLib.file_test(path, GLib.FileTest.EXISTS) ? path : null;
    }

    _setBundledOrThemeIcon(icon, {bundledParts, iconName}) {
        if (!icon)
            return;
        const bundled = bundledParts ? this._bundledIconPath(...bundledParts) : null;
        const symbolic = bundledParts?.some(p => p.endsWith('-symbolic.svg'));
        // Prefer theme icon names for symbolics so GNOME Shell can recolor them.
        if (symbolic && iconName) {
            try {
                if (St.IconTheme.get_default()?.has_icon?.(iconName)) {
                    icon.gicon = null;
                    icon.icon_name = iconName;
                    return;
                }
            } catch (_e) {}
        }
        if (bundled) {
            icon.gicon = new Gio.FileIcon({file: Gio.File.new_for_path(bundled)});
            icon.icon_name = null;
        } else {
            icon.gicon = null;
            icon.icon_name = iconName;
        }
    }

    _updateSystemIcon() {
        if (!this._systemIcon)
            return;
        let name = this._getString('topbar-menu-icon', 'computer-symbolic') ||
                   'computer-symbolic';
        // White Apple mark extracted from the supplied reference image: this
        // is the new first icon at the far left, replacing the gear.
        if (name === 'apple-white' || name === 'apple-white-symbolic') {
            this._setBundledOrThemeIcon(this._systemIcon, {
                bundledParts: ['assets', 'icons', 'apple-white.png'],
                iconName: name,
            });
            return;
        }
        const useGGLogo = name === 'golden-gate-symbolic' || name === 'golden-gate-logo-symbolic';
        if (useGGLogo) {
            this._setBundledOrThemeIcon(this._systemIcon, {
                bundledParts: ['assets', 'icons', 'GoldenGate-Icons', 'scalable', 'actions', 'golden-gate-logo-symbolic.svg'],
                iconName: 'start-here-symbolic',
            });
            return;
        }
        try {
            if (!St.IconTheme.get_default()?.has_icon?.(name))
                name = 'computer-symbolic';
        } catch (_e) {}
        this._setBundledOrThemeIcon(this._systemIcon, {iconName: name});
    }

    _fillSystemMenu(menu) {
        if (!menu)
            return;
        menu.removeAll();
        const add = (label, callback) => {
            const item = new PopupMenu.PopupMenuItem(label);
            item.connect('activate', callback);
            menu.addMenuItem(item);
            return item;
        };

        add('À propos de ce système', () => this._spawn('gnome-control-center info'));
        add('Réglages système', () => this._spawn('gnome-control-center'));
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        add('Verrouiller', () => this._lock());
        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        add('Redémarrer', () => this._power('Reboot'));
        add('Éteindre', () => this._power('PowerOff'));
    }

    // -------------------------------------------------- app/menubar helpers
    _addPopupItem(menu, label, callback) {
        if (!menu)
            return null;
        const item = new PopupMenu.PopupMenuItem(label ?? '');
        if (callback)
            item.connect('activate', callback);
        menu.addMenuItem(item);
        return item;
    }

    _appActionLabel(info, action) {
        try {
            return info?.get_action_name?.(action) ||
                action.replace(/-/g, ' ').replace(/^./, c => c.toUpperCase());
        } catch (_e) {
            return action.replace(/-/g, ' ').replace(/^./, c => c.toUpperCase());
        }
    }

    _activateAppAction(app, action, event) {
        const info = app?.app_info ?? app?.appInfo ?? null;
        if (!info?.list_actions?.()?.includes(action))
            return false;
        try {
            const time = event?.get_time?.() ?? global.get_current_time?.() ?? 0;
            app.launch_action(action, time, -1);
            Main.overview.hide();
            return true;
        } catch (e) {
            this._logger?.warn(`Topbar action ${action} failed: ${e}`);
            return false;
        }
    }

    _focusedWindowForApp(app) {
        const focused = global.display?.get_focus_window?.();
        if (focused && (!app || this._tracker?.get_window_app?.(focused) === app))
            return focused;
        return app?.get_windows?.().find(w => !w.skip_taskbar && !w.minimized) ?? null;
    }

    _hideAppWindows(app) {
        for (const win of app?.get_windows?.() ?? []) {
            if (win.skip_taskbar)
                continue;
            try {
                if (!win.minimized)
                    win.minimize();
            } catch (_e) {}
        }
    }

    _fillAppNameMenu(menu) {
        if (!menu)
            return;
        menu.removeAll();
        const app = this._app;
        const idle = this._getString('topbar-idle-label', 'Bureau') || 'Bureau';
        const name = app?.get_name?.() ?? idle;

        this._addPopupItem(menu, `À propos de ${name}`, (_item, event) => {
            if (!this._activateAppAction(app, 'about', event))
                this._spawn('gnome-control-center info');
        });

        const hide = this._addPopupItem(menu, 'Masquer', () => this._hideAppWindows(app));
        hide.visible = !!app && (app.get_windows?.() ?? []).some(w => !w.skip_taskbar);

        const quit = this._addPopupItem(menu, 'Quitter', () => {
            try {
                app?.request_quit?.();
            } catch (e) {
                this._logger?.warn(`Topbar quit failed: ${e}`);
            }
        });
        quit.visible = !!app;
    }

    _openQuickSettings() {
        const menu = Main.panel?.statusArea?.quickSettings?.menu;
        if (!menu)
            return;
        try {
            if (menu.isOpen)
                menu.close();
            else
                menu.open();
        } catch (e) {
            this._logger?.warn(`Topbar quick settings failed: ${e}`);
        }
    }

    _fillWifiMenu(menu) {
        if (!menu)
            return;
        menu.removeAll();
        this._addPopupItem(menu, 'Réglages Wi-Fi',
            () => this._spawn('gnome-control-center wifi'));
        this._addPopupItem(menu, 'Centre de contrôle',
            () => this._openQuickSettings());
    }

    _fillBatteryMenu(menu) {
        if (!menu)
            return;
        menu.removeAll();
        this._addPopupItem(menu, "Réglages d'alimentation",
            () => this._spawn('gnome-control-center power'));
        this._addPopupItem(menu, 'Centre de contrôle',
            () => this._openQuickSettings());
    }

    _populateMenuBarButton(entry, app) {
        const {def, button} = entry;
        if (!button?.menu)
            return;
        const menu = button.menu;
        menu.removeAll();
        const info = app?.app_info ?? app?.appInfo ?? null;
        const available = info?.list_actions?.() ?? [];
        const windows = (app?.get_windows?.() ?? []).filter(w => !w.skip_taskbar);
        let added = 0;
        const add = (label, callback) => {
            this._addPopupItem(menu, label, callback);
            added++;
        };

        for (const action of def.actions) {
            if (!available.includes(action))
                continue;
            add(this._appActionLabel(info, action),
                (_item, event) => this._activateAppAction(app, action, event));
        }

        if (def.newWindowFallback && !available.includes('new-window') &&
            app?.can_open_new_window?.()) {
            add('New Window', (_item, event) => {
                try {
                    app.open_new_window(-1);
                    Main.overview.hide();
                } catch (e) {
                    this._logger?.warn(`Topbar new window failed: ${e}`);
                }
            });
        }

        if (def.closeWindow && windows.length > 0)
            add('Close Window', () => this._focusedWindowForApp(app)?.close?.());

        if (def.fullscreenFallback &&
            !available.some(action => action.includes('fullscreen')) &&
            windows.length > 0) {
            add('Toggle Fullscreen', () => {
                const win = this._focusedWindowForApp(app);
                if (!win)
                    return;
                if (win.is_fullscreen?.())
                    win.unmake_fullscreen?.();
                else
                    win.make_fullscreen?.();
            });
        }

        if (def.windowFallback && windows.length > 0) {
            add('Minimize', () => this._hideAppWindows(app));
            const win = this._focusedWindowForApp(app);
            if (win) {
                add(win.get_maximized?.() === Meta.MaximizeFlags.BOTH
                    ? 'Restore' : 'Zoom', () => {
                    if (win.get_maximized?.() === Meta.MaximizeFlags.BOTH)
                        win.unmaximize?.(Meta.MaximizeFlags.BOTH);
                    else
                        win.maximize?.(Meta.MaximizeFlags.BOTH);
                });
            }
            if (windows.length > 1) {
                for (const win2 of windows) {
                    add(win2.title || app?.get_name?.() || 'Window',
                        (_item, event) => {
                            Main.activateWindow(win2, event?.get_time?.() ?? 0);
                        });
                }
            }
        }

        if (def.aboutFallback && !available.includes('about') && app) {
            add('About', (_item, event) => {
                if (!this._activateAppAction(app, 'about', event))
                    this._spawn('gnome-control-center info');
            });
        }

        const enabled = this._getBoolean('topbar-app-menu-enabled', true) && added > 0;
        button.container.visible = enabled;
        button.visible = enabled;
    }

    _spawn(command) {
        try {
            GLib.spawn_command_line_async(command);
        } catch (e) {
            this._logger?.warn(`Topbar action failed (${command}): ${e}`);
        }
    }

    _lock() {
        try {
            if (!Main.screenShield?.lock?.(true))
                this._spawn('gnome-screensaver-command -l');
        } catch (_e) {
            this._spawn('gnome-screensaver-command -l');
        }
    }

    /** logind is used so the action goes through the normal polkit flow. */
    _power(method) {
        try {
            const proxy = new Gio.DBusProxy({
                g_connection: Gio.DBus.system,
                g_name: 'org.freedesktop.login1',
                g_object_path: '/org/freedesktop/login1',
                g_interface_name: 'org.freedesktop.login1.Manager',
            });
            proxy.init_async(GLib.PRIORITY_DEFAULT, null, (_p, res) => {
                try {
                    if (!proxy.init_finish(res))
                        throw new Error('logind proxy init failed');
                    proxy.call(
                        method,
                        GLib.Variant.new('(b)', [true]),
                        Gio.DBusCallFlags.NONE,
                        -1,
                        null,
                        (p, callRes) => {
                            try {
                                p.call_finish(callRes);
                            } catch (e) {
                                this._logger?.warn(`Topbar ${method} failed: ${e}`);
                            }
                        });
                } catch (e) {
                    this._logger?.warn(`Topbar ${method} failed: ${e}`);
                    this._spawn(method === 'Reboot' ? 'systemctl reboot' : 'systemctl poweroff');
                }
            });
        } catch (e) {
            this._logger?.warn(`Topbar ${method} failed: ${e}`);
            this._spawn(method === 'Reboot' ? 'systemctl reboot' : 'systemctl poweroff');
        }
    }

    // ------------------------------------------------ native status/control
    /**
     * GNOME 48 aggregates every status icon inside quickSettings._indicators.
     * We hide that aggregate and put our two-slider icon directly on the
     * native quick-settings button, which becomes the macOS control-centre
     * trigger after Search.
     */
    _prepareControlCenter() {
        const quick = Main.panel?.statusArea?.quickSettings;
        if (!quick)
            return;

        if (quick._indicators)
            quick._indicators.visible = false;

        if (!this._controlCenterIcon) {
            this._controlCenterIcon = new St.Icon({
                style_class: 'gg-topbar-control-icon',
                icon_size: 16,
            });
            // The control-centre trigger is the second gear of the top bar.
            // It uses the second image supplied by the user, not the Apple
            // mark used by the far-left system icon.
            const secondGear = this._bundledIconPath('assets', 'icons',
                'control-center-gear.png');
            if (secondGear) {
                try {
                    this._controlCenterIcon.gicon =
                        new Gio.FileIcon({file: Gio.File.new_for_path(secondGear)});
                    this._controlCenterIcon.icon_name = null;
                } catch (_e) {}
            }
            if (!this._controlCenterIcon.gicon) {
                const bundled = this._bundledIconPath(
                    'assets', 'icons', 'GoldenGate-Icons', 'scalable', 'status',
                    'golden-gate-control-center-symbolic.svg');
                if (bundled) {
                    try {
                        this._controlCenterIcon.gicon =
                            new Gio.FileIcon({file: Gio.File.new_for_path(bundled)});
                    } catch (_e) {
                        this._controlCenterIcon.icon_name = 'preferences-system-symbolic';
                    }
                } else {
                    this._controlCenterIcon.icon_name = 'preferences-system-symbolic';
                }
            }
        }

        if (this._controlCenterIcon.get_parent?.() !== quick) {
            try {
                quick.insert_child_at_index(this._controlCenterIcon, 0);
            } catch (_e) {
                quick.add_child(this._controlCenterIcon);
            }
        }
        quick.add_style_class_name?.('gg-topbar-control-center-button');
        this._controlCenterPrepared = true;
    }

    _restoreControlCenter() {
        const quick = Main.panel?.statusArea?.quickSettings;
        if (quick) {
            try {
                if (this._controlCenterIcon?.get_parent?.() === quick)
                    quick.remove_child(this._controlCenterIcon);
            } catch (_e) {}
            try {
                quick.remove_style_class_name?.('gg-topbar-control-center-button');
            } catch (_e) {}
            if (quick._indicators)
                quick._indicators.visible = true;
        }
        this._controlCenterIcon = null;
        this._controlCenterPrepared = false;
    }

    /** Mirror the live Wi-Fi / battery icons into our own panel buttons. */
    _syncNativeStatusIcons() {
        const quick = Main.panel?.statusArea?.quickSettings;
        if (!quick)
            return;
        this._bindStatusIcon(
            'wifi', quick._network?._primaryIndicator,
            this._wifiIcon, this._wifiButton);
        this._bindStatusIcon(
            'battery', quick._system?._indicator,
            this._batteryIcon, this._batteryButton);
    }

    _bindStatusIcon(key, source, icon, button) {
        if (!source || !icon || !button)
            return;
        const existing = this._statusIconBindings.get(key);
        if (existing?.source === source)
            return;
        if (existing)
            this._disconnectSignals(existing.signals);

        const signals = [];
        const sync = () => {
            try {
                icon.icon_name = source.icon_name ?? null;
                icon.gicon = source.gicon ?? null;
                icon.fallback_icon_name = source.fallback_icon_name ?? null;
            } catch (_e) {}
            const visible = !!source.visible;
            try {
                button.container.visible = visible;
                button.visible = visible;
            } catch (_e) {}
        };
        sync();
        for (const property of ['icon-name', 'gicon', 'fallback-icon-name', 'visible']) {
            this._connect(source, `notify::${property}`, sync, signals);
        }
        this._statusIconBindings.set(key, {source, signals});
    }

    _disconnectStatusIconBindings() {
        for (const {signals} of this._statusIconBindings.values())
            this._disconnectSignals(signals);
        this._statusIconBindings.clear();
    }

    _destroyActors() {
        const panel = Main.panel;
        this._disconnectStatusIconBindings();
        this._restoreControlCenter();

        const buttons = [
            this._systemButton,
            this._appLabelButton,
            this._wifiButton,
            this._batteryButton,
            this._searchButton,
            ...this._menuBarButtons.map(entry => entry.button),
        ];
        for (const button of buttons) {
            if (!button)
                continue;
            try {
                panel?.menuManager?.removeMenu?.(button.menu);
            } catch (_e) {}
            try {
                button.destroy();
            } catch (_e) {
                try {
                    button.menu?.destroy?.();
                } catch (__e) {}
            }
        }
        for (const role of this._registeredRoles) {
            try {
                if (panel?.statusArea?.[role])
                    delete panel.statusArea[role];
            } catch (_e) {}
        }
        this._registeredRoles = [];
        for (const actor of this._taggedMenuActors) {
            try {
                actor.remove_style_class_name?.('gg-topbar-menu');
            } catch (_e) {}
        }
        this._taggedMenuActors = [];
        this._systemButton = this._appLabelButton = null;
        this._wifiButton = this._batteryButton = this._searchButton = null;
        this._searchIcon = null;
        this._systemIcon = this._appLabel = null;
        this._wifiIcon = this._batteryIcon = null;
        this._menuBarButtons = [];
        this._app = null;
    }

    // ----------------------------------------------------------- panel layout
    _placeAt(box, actor, index) {
        if (!box || !actor)
            return;
        const parent = actor.get_parent?.();
        if (parent) {
            try {
                parent.remove_child(actor);
            } catch (_e) {
                return;
            }
        }
        const at = clamp(index, 0, box.get_n_children?.() ?? 0);
        box.insert_child_at_index(actor, at);
    }

    /**
     * Native Activities/workspace dots are the white shapes that used to sit
     * in the middle of the bar. Hide them AND take them out of the three panel
     * boxes so they can no longer be allocated. _updatePanel() re-adds them on
     * disable(), so this is fully reversible.
     */
    _removeNativeIntruders() {
        const panel = Main.panel;
        if (!panel)
            return;

        const isIntruder = actor => {
            if (!actor)
                return false;
            if (actor.get_name?.() === 'panelActivities')
                return true;
            if (actor.has_style_class_name?.('workspace-dot'))
                return true;
            return (actor.get_children?.() ?? []).some(isIntruder);
        };

        const boxes = [panel._leftBox, panel._centerBox, panel._rightBox]
            .filter(Boolean);
        for (const box of boxes) {
            for (const actor of [...(box.get_children?.() ?? [])]) {
                if (!isIntruder(actor))
                    continue;
                try {
                    actor.hide?.();
                } catch (_e) {}
                try {
                    box.remove_child(actor);
                } catch (_e) {}
            }
        }

        for (const role of ['activities', 'appMenu']) {
            const container = panel.statusArea?.[role]?.container;
            if (!container)
                continue;
            try {
                container.hide?.();
            } catch (_e) {}
            const parent = container.get_parent?.();
            if (parent) {
                try {
                    parent.remove_child(container);
                } catch (_e) {}
            }
        }
    }

    /**
     * Hide every panel actor that is not one of our fixed macOS slots: the
     * core "GG" item (heart icon + label), native leftovers and third-party
     * indicators. Each actor is remembered with its box/index so disable()
     * hands the untouched panel back to GNOME.
     */
    _hideExtraPanelActors(panel, allowed) {
        const boxes = [panel._leftBox, panel._centerBox, panel._rightBox]
            .filter(Boolean);
        for (const box of boxes) {
            for (const actor of [...(box.get_children?.() ?? [])]) {
                if (allowed.has(actor) ||
                    this._hiddenPanelExtras.some(entry => entry.actor === actor))
                    continue;
                const index = (box.get_children?.() ?? []).indexOf(actor);
                this._hiddenPanelExtras.push({actor, box, index});
                try {
                    actor.hide?.();
                } catch (_e) {}
                try {
                    box.remove_child(actor);
                } catch (_e) {}
            }
        }
    }

    _restoreHiddenPanelActors() {
        for (const {actor, box, index} of this._hiddenPanelExtras) {
            try {
                box.insert_child_at_index(actor,
                    Math.max(0, Math.min(index, box.get_n_children?.() ?? 0)));
            } catch (_e) {
                try {
                    box.add_child(actor);
                } catch (_e2) {}
            }
            try {
                actor.show?.();
            } catch (_e) {}
        }
        this._hiddenPanelExtras = [];
    }

    _applyLayout() {
        const panel = Main.panel;
        if (!panel || !this._enabled)
            return;
        const left = panel._leftBox;
        const center = panel._centerBox;
        const right = panel._rightBox;
        if (!left || !center || !right)
            return;

        this._rebuildingLayout = true;
        try {
            // Activities/workspace dots and the native app-menu button are
            // replaced by our own actors. Remove (not just hide) their
            // containers so they cannot be allocated in the centre.
            this._removeNativeIntruders();

            this._compactNativePopups();
            this._applyPopupConstraints();
            this._prepareControlCenter();
            this._syncNativeStatusIcons();

            const system = this._systemButton?.container;
            const appLabel = this._appLabelButton?.container;
            const menuBar = this._menuBarButtons.map(entry => entry.button.container);
            const wifi = this._wifiButton?.container;
            const battery = this._batteryButton?.container;
            const search = this._searchButton?.container;
            const quickSettings = panel.statusArea?.quickSettings?.container;
            const dateMenu = panel.statusArea?.dateMenu?.container;

            const leftOrder = [system, appLabel, ...menuBar].filter(Boolean);
            const rightOrder = [wifi, battery, search, quickSettings, dateMenu]
                .filter(Boolean);
            const anchors = new Set([...leftOrder, ...rightOrder]);

            // Only our fixed slots survive: no GG/heart, no duplicate Wi-Fi or
            // battery, no third-party extras, nothing left in the centre.
            this._hideExtraPanelActors(panel, anchors);

            // #panelLeft: logo, bold app name, then the textual menubar.
            leftOrder.forEach((actor, index) => this._placeAt(left, actor, index));

            // #panelRight: Wi-Fi, Battery, search, control centre, date/time
            // (always the final child).
            rightOrder.forEach((actor, index) => this._placeAt(right, actor, index));

            // Tag native menus so CSS can match them without global selectors.
            const menuActors = [
                panel.statusArea?.quickSettings?.menu?.actor,
                panel.statusArea?.dateMenu?.menu?.actor,
            ];
            for (const actor of menuActors) {
                if (actor?.add_style_class_name &&
                    !actor.has_style_class_name?.('gg-topbar-menu')) {
                    try {
                        actor.add_style_class_name('gg-topbar-menu');
                        this._taggedMenuActors.push(actor);
                    } catch (_e) {}
                }
            }
        } finally {
            this._rebuildingLayout = false;
        }

        // Keep notification banners aligned with the date menu now on the right.
        try {
            Main.messageTray.bannerAlignment = Clutter.ActorAlign.END;
        } catch (_e) {}

        this._applyButtonRadius(panel, clamp(this._getInt('topbar-button-radius', 6), 0, 40));
        this._verifyPanelLayout(panel);
    }

    /** Diagnostic: prove the centre is empty and date/time ends the right box. */
    _verifyPanelLayout(panel) {
        const centerCount = panel._centerBox?.get_children?.().length ?? -1;
        const rightKids = panel._rightBox?.get_children?.() ?? [];
        const dateIndex = rightKids.indexOf(panel.statusArea?.dateMenu?.container);
        this._logger?.info(
            `Topbar layout: center=${centerCount} right=${rightKids.length} ` +
            `dateLast=${dateIndex === rightKids.length - 1 && dateIndex >= 0}`);
    }

    _restoreNativeLayout(panel) {
        try {
            if (typeof panel._updatePanel === 'function')
                panel._updatePanel();
            return;
        } catch (e) {
            this._logger?.warn(`Topbar native layout restore failed: ${e}`);
        }
        // Minimal fallback if the private API is unavailable.
        const activities = panel.statusArea?.activities?.container;
        if (activities) {
            try {
                activities.show();
            } catch (_e) {}
        }
        const dateMenu = panel.statusArea?.dateMenu?.container;
        if (dateMenu && panel._centerBox)
            this._placeAt(panel._centerBox, dateMenu, 0);
    }

    // --------------------------------------------------------- shell signals
    _connectShellSignals() {
        // Re-apply after GNOME's own Panel._updatePanel() has run.
        this._connect(Main.sessionMode, 'updated', () => {
            this._applyLayout();
            this._syncApp();
            this._syncSolid();
        });

        // Third-party indicators can appear at runtime (and GNOME appends them
        // at the end of a box). Rebuild on child changes so they always land
        // before search / control centre / date.
        const panel = Main.panel;
        for (const box of [panel?._leftBox, panel?._centerBox, panel?._rightBox]) {
            this._connect(box, 'child-added', () => this._scheduleRelayout());
            this._connect(box, 'child-removed', () => this._scheduleRelayout());
        }

        this._connect(Main.layoutManager, 'monitors-changed', () => {
            this._applyPopupConstraints();
        });
        this._connect(this._tracker, 'notify::focus-app', () => {
            this._syncApp();
            this._syncSolid();
        });
        this._connect(Shell.AppSystem.get_default(), 'app-state-changed', () => {
            this._syncApp();
        });
        this._connect(global.display, 'notify::focus-window', () => {
            this._rebindFocusWindow();
            this._syncApp();
            this._syncSolid();
        });

        // GNOME creates quick-settings indicators asynchronously. Retry the
        // Wi-Fi / battery icon mirrors whenever a new indicator appears.
        const statusBox = panel?.statusArea?.quickSettings?._indicators;
        const keepAggregateHidden = () => {
            if (statusBox && this._controlCenterPrepared)
                statusBox.visible = false;
        };
        this._connect(statusBox, 'child-added', () => {
            keepAggregateHidden();
            this._syncNativeStatusIcons();
            this._rebuildCustomControlCenter();
        });
        this._connect(statusBox, 'notify::visible', keepAggregateHidden);
        this._connect(global.window_manager, 'switch-workspace', () => {
            this._rebindFocusWindow();
            this._syncApp();
            this._syncSolid();
        });
        this._connect(Main.overview, 'showing', () => this._syncSolid());
        this._connect(Main.overview, 'hidden', () => {
            this._syncApp();
            this._syncSolid();
        });
    }

    _rebindFocusWindow() {
        this._disconnectSignals(this._windowSignals);
        const win = global.display?.get_focus_window?.();
        if (!win)
            return;
        for (const signal of [
            'notify::maximized-horizontally',
            'notify::maximized-vertically',
            'notify::fullscreen',
        ]) {
            this._connect(win, signal, () => this._syncSolid(), this._windowSignals);
        }
        this._connect(win, 'unmanaging', () => this._rebindFocusWindow(), this._windowSignals);
    }

    // ------------------------------------------------------------ active app
    _syncApp() {
        if (!this._appLabelButton || !this._appLabel)
            return;

        const workspace = global.workspace_manager?.get_active_workspace?.();
        const focused = this._tracker?.focus_app ?? null;
        const app = focused &&
                    (!workspace || focused.is_on_workspace?.(workspace) !== false)
            ? focused
            : null;
        const idleLabel = this._getString('topbar-idle-label', 'Bureau') || 'Bureau';

        this._app = app;
        this._appLabel.text = app?.get_name?.() ?? idleLabel;
        try {
            this._appLabelButton.set_accessible_name?.(this._appLabel.text);
        } catch (e) {
            this._logger?.warn(`Topbar app sync failed: ${e}`);
        }

        // About / Hide / Quit follow the focused app; unavailable entries are
        // hidden inside the menu instead of leaving dead triggers in the bar.
        this._fillAppNameMenu(this._appLabelButton.menu);
        for (const entry of this._menuBarButtons)
            this._populateMenuBarButton(entry, app);
    }

    // ------------------------------------------------- solid on maximized/touch
    _windowIsSolid(win) {
        if (!win || win.minimized || win.skip_taskbar)
            return false;
        try {
            if (win.showing_on_its_workspace?.() === false)
                return false;
            if (win.is_fullscreen?.())
                return true;
            const maximized = win.get_maximized?.() ?? 0;
            const both = Meta.MaximizeFlags.HORIZONTALLY | Meta.MaximizeFlags.VERTICALLY;
            if ((maximized & both) === both)
                return true;
            const rect = win.get_frame_rect();
            const [px, py] = Main.panel.get_transformed_position();
            const [, panelHeight] = Main.panel.get_transformed_size();
            return rect.y <= py + panelHeight;
        } catch (_e) {
            return false;
        }
    }

    _syncSolid() {
        const panel = Main.panel;
        if (!panel || !this._enabled || Main.overview?.visible)
            return;

        let solid = false;
        const focused = global.display?.get_focus_window?.();
        if (this._windowIsSolid(focused)) {
            solid = true;
        } else {
            const workspace = global.workspace_manager?.get_active_workspace?.();
            for (const win of workspace?.list_windows?.() ?? []) {
                if (this._windowIsSolid(win)) {
                    solid = true;
                    break;
                }
            }
        }

        if (solid === this._solid)
            return;
        this._solid = solid;
        if (solid)
            panel.add_style_class_name(SOLID_CLASS);
        else
            panel.remove_style_class_name(SOLID_CLASS);
        this._applyDynamicStyles(panel);
    }
}
