/**
 * Minimal module registry for Golden Gate GNOME.
 * Modules are objects with: id, name, enable(), disable().
 */
export class GGModuleRegistry {
    constructor(logger) {
        this._logger = logger;
        this._modules = new Map();
        this._enabled = new Set();
    }

    register(module) {
        if (!module?.id || typeof module.enable !== 'function' || typeof module.disable !== 'function')
            throw new Error('Invalid GG module: expected {id, name, enable(), disable()}');

        if (this._modules.has(module.id)) {
            this._logger?.warn(`Module already registered: ${module.id}`);
            return false;
        }

        this._modules.set(module.id, module);
        this._logger?.debug(`Module registered: ${module.id}`);
        return true;
    }

    enable(id) {
        const module = this._modules.get(id);
        if (!module) {
            this._logger?.warn(`Cannot enable unknown module: ${id}`);
            return false;
        }
        if (this._enabled.has(id))
            return true;

        try {
            module.enable();
            this._enabled.add(id);
            this._logger?.info(`Module enabled: ${id}`);
            return true;
        } catch (error) {
            this._logger?.error(`Module enable failed: ${id}`, error);
            return false;
        }
    }

    disable(id) {
        const module = this._modules.get(id);
        if (!module || !this._enabled.has(id))
            return false;

        try {
            module.disable();
        } catch (error) {
            this._logger?.error(`Module disable failed: ${id}`, error);
        } finally {
            this._enabled.delete(id);
            this._logger?.info(`Module disabled: ${id}`);
        }
        return true;
    }

    enableAll() {
        for (const id of this._modules.keys())
            this.enable(id);
    }

    disableAll() {
        for (const id of [...this._enabled].reverse())
            this.disable(id);
    }

    list() {
        return [...this._modules.values()].map(module => ({
            id: module.id,
            name: module.name ?? module.id,
            enabled: this._enabled.has(module.id),
        }));
    }

    isEnabled(id) {
        return this._enabled.has(id);
    }

    get modules() {
        return [...this._modules.values()];
    }

    get enabledCount() {
        return this._enabled.size;
    }

    get size() {
        return this._modules.size;
    }
}
