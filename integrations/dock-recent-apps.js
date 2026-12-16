// Keep the macOS-style recent row distinct from favorites and running apps.
// The host's lookup returns Shell.Apps; this filter is intentionally independent
// of GNOME Shell so its ordering and de-duplication can be tested with Node.
export function recentDockApps(ids, favorites, running, lookup) {
    const seen = new Set([...favorites, ...running]);
    const apps = [];
    for (const id of ids) {
        if (seen.has(id))
            continue;
        seen.add(id);
        const app = lookup(id);
        if (app)
            apps.push(app);
        if (apps.length === 3)
            break;
    }
    return apps;
}
