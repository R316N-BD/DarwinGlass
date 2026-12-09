// SPDX-License-Identifier: GPL-3.0-or-later
import GLib from 'gi://GLib';
import {ExtensionState} from 'resource:///org/gnome/shell/misc/extensionUtils.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const POLL_MS = 500;
const STARTUP_MS = 8000;
const RECOVERY_MS = 3000;

export class DockWatchdog {
    constructor(uuid, enableFallback) {
        this._uuid = uuid;
        this._enableFallback = enableFallback;
        this._timer = 0;
        this._missingMs = 0;
        this._seenReady = false;
        this._failed = false;
    }

    start() {
        this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, POLL_MS, () => {
            this._check();
            return GLib.SOURCE_CONTINUE;
        });
    }

    stop() {
        if (this._timer)
            GLib.source_remove(this._timer);
        this._timer = 0;
    }

    get usingFallback() {
        return this._failed;
    }

    _suspend(dock) {
        try {
            dock?.darwinSuspendDock?.();
        } catch (error) {
            console.error(`Darwin Glass could not clean up the Tahoe dock: ${error}`);
        }
    }

    _check() {
        const extension = Main.extensionManager.lookup(this._uuid);
        const dock = extension?.stateObj;
        if (this._failed) {
            // A delayed activation must not put a second dock on screen.
            this._suspend(dock);
            return;
        }
        const monitor = Main.layoutManager.primaryMonitor;
        // Overview, lock, fullscreen, and monitor changes can intentionally hide a dock.
        if (!monitor || Main.layoutManager._startingUp || Main.sessionMode.isLocked ||
            Main.overview.visible || monitor.inFullscreen) {
            this._missingMs = 0;
            return;
        }

        let checkFailed = false;
        try {
            if (dock?.darwinDockReady?.()) {
                this._seenReady = true;
                this._missingMs = 0;
                return;
            }
        } catch (error) {
            checkFailed = true;
            console.error(`Darwin Glass: Tahoe dock health check failed: ${error}`);
        }

        this._missingMs += POLL_MS;
        const timedOut = this._missingMs >= (this._seenReady ? RECOVERY_MS : STARTUP_MS);
        if (extension?.state !== ExtensionState.ERROR &&
            extension?.state !== ExtensionState.OUT_OF_DATE && !dock?.darwinDockFailed &&
            !checkFailed && !timedOut)
            return;

        this._failed = true;
        this._suspend(dock);
        console.warn('Darwin Glass: Tahoe dock failed to become usable. Switching to the backup dock.');
        this._enableFallback();
    }
}
