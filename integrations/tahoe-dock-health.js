// SPDX-License-Identifier: GPL-3.0-or-later

export const tahoeDockHealth = {
    ready(extension) {
        if (extension.darwinDockFailed || extension.darwinDockSuspended)
            return false;

        return (extension.docks ?? []).some(dock => {
            if (!dock._onChrome || !dock._monitor)
                return false;
            // The animator drops _icons when it idles. Its renderers remain mounted.
            const icons = dock.renderArea?.get_children().filter(actor =>
                actor.name === 'd2daIcon' && actor.visible && actor.opacity > 0);
            if (!icons?.length)
                return false;
            if (dock._hidden)
                return Boolean(extension.autohide_dash);
            if (!dock.mapped || !dock.opacity || !dock.renderArea?.opacity || !dock._background)
                return false;
            if (!icons.some(actor => actor.mapped))
                return false;

            const [x, y] = dock._background.get_transformed_position();
            const [width, height] = dock._background.get_transformed_size();
            const monitor = dock._monitor;
            return width > 0 && height > 0 &&
                x < monitor.x + monitor.width && x + width > monitor.x &&
                y < monitor.y + monitor.height && y + height > monitor.y;
        });
    },

    suspend(extension) {
        if (extension.darwinDockSuspended)
            return;

        extension.darwinDockSuspended = true;
        // Hide all actors first in case an incomplete dock cannot clean itself up.
        for (const dock of extension.docks ?? []) {
            dock.hide();
            dock.struts?.hide();
            dock.dwell?.hide();
        }
        try {
            extension.destroyDocks();
        } finally {
            extension._showMainOverviewDash(true);
        }
    },
};
