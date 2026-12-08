const PREFIX = '[Golden Gate GNOME]';

export class GGLogger {
    constructor({enabled = true} = {}) {
        this._enabled = enabled;
    }

    setEnabled(enabled) {
        this._enabled = Boolean(enabled);
    }

    info(message) {
        if (this._enabled)
            console.log(`${PREFIX} ${message}`);
    }

    warn(message) {
        console.warn(`${PREFIX} ${message}`);
    }

    error(message, error) {
        if (error)
            console.error(`${PREFIX} ${message}`, error);
        else
            console.error(`${PREFIX} ${message}`);
    }

    debug(message) {
        if (this._enabled)
            console.debug(`${PREFIX} ${message}`);
    }
}
