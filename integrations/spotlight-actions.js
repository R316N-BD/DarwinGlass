// SPDX-License-Identifier: GPL-3.0-or-later
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import St from 'gi://St';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const PANELS = [
    ['wifi', 'Wi-Fi', 'network-wireless-symbolic', 'wireless network'],
    ['bluetooth', 'Bluetooth', 'bluetooth-symbolic', 'pair device'],
    ['sound', 'Sound', 'audio-volume-high-symbolic', 'audio volume microphone'],
    ['display', 'Displays', 'video-display-symbolic', 'monitor resolution'],
    ['appearance', 'Appearance', 'preferences-desktop-theme-symbolic', 'theme light dark'],
    ['keyboard', 'Keyboard', 'input-keyboard-symbolic', 'shortcuts typing'],
    ['sharing', 'Sharing', 'folder-publicshare-symbolic', 'share files'],
];

const FOLDERS = [
    ['downloads', 'Downloads', 'folder-download-symbolic', GLib.UserDirectory.DIRECTORY_DOWNLOAD],
    ['documents', 'Documents', 'folder-documents-symbolic', GLib.UserDirectory.DIRECTORY_DOCUMENTS],
    ['pictures', 'Pictures', 'folder-pictures-symbolic', GLib.UserDirectory.DIRECTORY_PICTURES],
];

function actionsForSession() {
    const actions = new Map();
    const settings = GLib.find_program_in_path('gnome-control-center');
    if (settings) {
        for (const [id, name, icon, aliases] of PANELS) {
            actions.set(id, {
                name, icon, aliases,
                run: () => Gio.Subprocess.new([settings, id], Gio.SubprocessFlags.NONE),
            });
        }
    }
    const home = GLib.get_home_dir();
    for (const [id, name, icon, directory] of FOLDERS) {
        const path = GLib.get_user_special_dir(directory);
        if (path && path !== home && GLib.file_test(path, GLib.FileTest.IS_DIR)) {
            actions.set(id, {
                name, icon, aliases: 'folder files',
                run: () => {
                    const uri = Gio.File.new_for_path(path).get_uri();
                    const context = global.create_app_launch_context(0, -1);
                    Gio.AppInfo.launch_default_for_uri(uri, context);
                },
            });
        }
    }
    return actions;
}

class ActionProvider {
    id = 'darwin-glass-actions';
    appInfo = null;
    canLaunchSearch = false;
    isRemoteProvider = false;

    constructor(popup) {
        this._popup = popup;
        this._actions = actionsForSession();
    }

    getInitialResultSet(terms, cancellable) {
        const input = terms.join(' ').trim();
        if (!input.startsWith('>') || cancellable.is_cancelled())
            return [];

        const query = input.slice(1).toLowerCase().replace(/[-\s]+/g, ' ').trim();
        if (this._actions.has(query))
            return [query];

        const words = query ? query.split(' ') : [];
        return [...this._actions].filter(([id, {name, aliases}]) => {
            const keywords = `${id} ${name.toLowerCase()} ${aliases}`;
            return words.every(word => keywords.includes(word));
        }).map(([id]) => id);
    }

    getSubsearchResultSet(_previous, terms, cancellable) {
        return this.getInitialResultSet(terms, cancellable);
    }

    getResultMetas(ids, cancellable) {
        if (cancellable.is_cancelled())
            return [];
        return ids.map(id => {
            const {name, icon} = this._actions.get(id);
            return {
                id, name,
                createIcon: size => new St.Icon({icon_name: icon, icon_size: size}),
            };
        });
    }

    filterResults(ids, limit) {
        return ids.slice(0, limit);
    }

    activateResult(id) {
        const action = this._actions.get(id);
        if (!action)
            return;
        try {
            action.run();
        } catch (error) {
            console.error(error);
            Main.notifyError('Darwin Glass', `Could not open ${action.name}.`);
        }
        this._popup.close();
    }
}

export function registerSpotlightActions(popup, results) {
    // Spotlight already reuses GNOME's overview search results and their keyboard navigation.
    if (!results?._registerProvider || !results._unregisterProvider)
        return null;
    const provider = new ActionProvider(popup);
    results._registerProvider(provider);
    return () => {
        results.setTerms([]);
        results._unregisterProvider(provider);
    };
}
