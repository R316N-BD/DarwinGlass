import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const KNOWN_CONFLICTS = [
    {
        uuid: 'dash-to-dock@micxgx.gmail.com',
        name: 'Dash to Dock',
        affects: ['dock'],
        severity: 'high',
    },
    {
        uuid: 'dash2dock-lite@icedman.github.com',
        name: 'Dash2Dock Lite',
        affects: ['dock'],
        severity: 'high',
    },
    {
        uuid: 'ubuntu-dock@ubuntu.com',
        name: 'Ubuntu Dock',
        affects: ['dock'],
        severity: 'high',
    },
    {
        uuid: 'blur-my-shell@aunetx',
        name: 'Blur my Shell',
        affects: ['glass', 'panel', 'overview'],
        severity: 'medium',
    },
    {
        uuid: 'search-light@icedman.github.com',
        name: 'Search Light',
        affects: ['launcher'],
        severity: 'low',
    },
];

function isExtensionEnabled(uuid) {
    try {
        const ext = Main.extensionManager?.lookup?.(uuid);
        if (!ext)
            return false;
        // GNOME Shell 45+ uses numeric ExtensionState; ENABLED/ACTIVE is 1.
        return ext.state === 1 || ext.active === true;
    } catch (_error) {
        return false;
    }
}

export function detectConflicts() {
    return KNOWN_CONFLICTS.filter(item => isExtensionEnabled(item.uuid)).map(item => ({
        ...item,
        enabled: true,
    }));
}

export function formatConflicts(conflicts) {
    if (!conflicts?.length)
        return 'No known conflicts detected.';
    return conflicts.map(c => `${c.name} (${c.severity})`).join(', ');
}
