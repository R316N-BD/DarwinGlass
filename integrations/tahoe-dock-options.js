// SPDX-License-Identifier: GPL-3.0-or-later
import GLib from 'gi://GLib';

export function folderLauncher(path) {
    const uriPath = GLib.uri_escape_string(path, '/', false);
    // Desktop Entry Exec values use %% for a literal percent.
    return `gio open file://${uriPath.replaceAll('%', '%%')}`;
}

export function specialFolder(directory, fallback) {
    return GLib.get_user_special_dir(directory) ??
        GLib.build_filenamev([GLib.get_home_dir(), fallback]);
}

export function syncMonitorDocks(extension, monitors, entries) {
    const wanted = entries.flatMap(config => {
        const position = config?.monitor;
        const monitor = position && monitors.find(item =>
            item.x === position.x && item.y === position.y);
        return monitor ? [{index: monitor.index, config}] : [];
    });

    // An unplugged configured display should leave a usable default desktop dock.
    if (!wanted.length && monitors.length)
        wanted.push({index: null, config: null});

    const current = extension.docks;
    if (current.length === wanted.length && wanted.every(({index, config}, i) =>
        (current[i]._config ?? null) === config &&
        (index === null || current[i]._monitorIndex === index)))
        return;

    extension.destroyDocks();
    for (const {index, config} of wanted)
        extension.createDock(index, config);
}
