import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';

function load(file, exports, globals = {}) {
    const source = readFileSync(new URL('../integrations/' + file, import.meta.url), 'utf8')
        .replace(/^import .*;$/gm, '').replace(/^export /gm, '');
    return new Function(...Object.keys(globals), source + '\nreturn {' + exports + '};')(
        ...Object.values(globals));
}

function watchdogFixture() {
    const monitor = {inFullscreen: false};
    let ready = false;
    const calls = {suspend: 0, fallback: 0, removed: 0};
    const dock = {
        darwinDockReady: () => ready,
        darwinSuspendDock: () => calls.suspend++,
    };
    const extension = {state: 1, stateObj: dock};
    const Main = {
        layoutManager: {primaryMonitor: monitor},
        sessionMode: {isLocked: false},
        overview: {visible: false},
        extensionManager: {lookup: () => extension},
    };
    const ExtensionState = {ERROR: 3, OUT_OF_DATE: 4};
    let tick;
    const GLib = {
        timeout_add(_priority, _interval, callback) { tick = callback; return 8; },
        source_remove(id) { assert.equal(id, 8); calls.removed++; },
    };
    const {DockWatchdog} = load('dock-watchdog.js', 'DockWatchdog', {
        Main, ExtensionState, GLib, console: {warn() {}, error() {}},
    });
    const watchdog = new DockWatchdog('tahoe@example.com', () => calls.fallback++);
    watchdog.start();
    return {watchdog, calls, extension, monitor, Main, setReady: value => ready = value,
        ticks: n => { for (let i = 0; i < n; i++) tick(); }};
}

test('a missing dock falls back once and late activation is suppressed', () => {
    const f = watchdogFixture();
    f.ticks(15);
    assert.equal(f.calls.fallback, 0);
    f.ticks(1);
    assert.equal(f.calls.fallback, 1);
    assert.equal(f.watchdog.usingFallback, true);
    f.setReady(true);
    f.ticks(2);
    assert.equal(f.calls.fallback, 1);
    assert.equal(f.calls.suspend, 3);
    f.watchdog.stop();
    assert.equal(f.calls.removed, 1);
});

test('fullscreen and locked sessions do not trigger a fallback, but runtime loss does', () => {
    const f = watchdogFixture();
    f.setReady(true);
    f.ticks(20);
    f.setReady(false);
    f.monitor.inFullscreen = true;
    f.ticks(20);
    f.monitor.inFullscreen = false;
    f.Main.sessionMode.isLocked = true;
    f.ticks(20);
    f.Main.sessionMode.isLocked = false;
    assert.equal(f.calls.fallback, 0);
    f.ticks(5);
    assert.equal(f.calls.fallback, 0);
    f.ticks(1);
    assert.equal(f.calls.fallback, 1);
});

test('extension errors and internal animation errors trigger immediate fallback', () => {
    const init = watchdogFixture();
    init.extension.state = 3;
    init.ticks(1);
    assert.equal(init.calls.fallback, 1);
    const runtime = watchdogFixture();
    runtime.extension.stateObj.darwinDockFailed = true;
    runtime.ticks(1);
    assert.equal(runtime.calls.fallback, 1);
    const staleActor = watchdogFixture();
    staleActor.extension.stateObj.darwinDockReady = () => { throw new Error('invalid actor'); };
    staleActor.ticks(1);
    assert.equal(staleActor.calls.fallback, 1);
});

test('health rejects a blank dock and hides primary actors before backup starts', () => {
    const {tahoeDockHealth} = load('tahoe-dock-health.js', 'tahoeDockHealth');
    const hidden = [];
    const icons = [];
    const dock = {
        _onChrome: true, mapped: true, opacity: 255,
        _monitor: {x: 0, y: 0, width: 800, height: 600},
        _background: {get_transformed_position: () => [350, 550], get_transformed_size: () => [80, 45]},
        renderArea: {opacity: 255, get_children: () => icons}, _icons: null,
        hide: () => hidden.push('dock'), struts: {hide: () => hidden.push('struts')},
        dwell: {hide: () => hidden.push('dwell')},
    };
    const source = {docks: [dock], destroyDocks: () => hidden.push('destroy'),
        _showMainOverviewDash: visible => hidden.push(visible ? 'restore dash' : 'hide dash')};
    assert.equal(tahoeDockHealth.ready(source), false);
    // Dash2Dock Lite clears _icons after animation, while the renderers stay on screen.
    icons.push({name: 'd2daIcon', visible: true, mapped: true, opacity: 255});
    assert.equal(tahoeDockHealth.ready(source), true);
    dock._background.get_transformed_position = () => [350, 601];
    assert.equal(tahoeDockHealth.ready(source), false);
    dock._hidden = true;
    assert.equal(tahoeDockHealth.ready(source), false);
    source.autohide_dash = true;
    assert.equal(tahoeDockHealth.ready(source), true);
    tahoeDockHealth.suspend(source);
    tahoeDockHealth.suspend(source);
    assert.deepEqual(hidden, ['dock', 'struts', 'dwell', 'destroy', 'restore dash']);
    assert.equal(tahoeDockHealth.ready(source), false);
});

test('dock effects produce glow and changing holographic reflections, and tilt resets', () => {
    const {dockFinish, tiltDockIcon} = load('surface-effects.js', 'dockFinish, tiltDockIcon');
    assert.match(dockFinish('glass', [40, 60, 70], 0.5), /box-shadow:[^;]*0 0 12px/);
    assert.match(dockFinish('tilt', [40, 60, 70], 0.5), /background-gradient-direction: vertical/);
    const idle = dockFinish('holographic', [40, 60, 70], 0.5);
    assert.match(idle, /background-gradient-direction: horizontal/);
    assert.notEqual(idle, dockFinish('holographic', [40, 60, 70], 0.5, true));
    const renderer = {set_pivot_point() {}};
    const icon = {width: 100, height: 80, transform_stage_point: () => [true, 75, 60]};
    tiltDockIcon(renderer, icon, [0, 0], true);
    assert.equal(renderer.rotation_angle_x, -4);
    assert.equal(renderer.rotation_angle_y, 4.5);
    tiltDockIcon(renderer, icon, [0, 0], false);
    assert.equal(Math.abs(renderer.rotation_angle_x), 0);
    assert.equal(renderer.rotation_angle_y, 0);
});

test('folder shortcuts use configured XDG locations and escape desktop entry field codes', () => {
    const GLib = {
        get_user_special_dir: dir => dir === 'download' ? '/home/demo/My downloads % café' : null,
        get_home_dir: () => '/home/demo',
        build_filenamev: tokens => tokens.join('/'),
        uri_escape_string: value => value.split('/').map(encodeURIComponent).join('/'),
    };
    const {folderLauncher, specialFolder} = load('tahoe-dock-options.js', 'folderLauncher, specialFolder', {GLib});
    const downloads = specialFolder('download', 'Downloads');
    assert.equal(downloads, '/home/demo/My downloads % café');
    assert.equal(folderLauncher(downloads), 'gio open file:///home/demo/My%%20downloads%%20%%25%%20caf%%C3%%A9');
    assert.equal(specialFolder('documents', 'Documents'), '/home/demo/Documents');
});

test('configured docks use their requested monitor without duplicating on repeated updates', () => {
    const {syncMonitorDocks} = load('tahoe-dock-options.js', 'syncMonitorDocks', {GLib: {}});
    const monitorA = {x: 0, y: 0, index: 0};
    const monitorB = {x: 1920, y: 0, index: 1};
    const configured = {monitor: {x: 1920, y: 0}};
    const ext = {
        docks: [],
        destroyDocks() { this.docks = []; },
        createDock(index, config) { this.docks.push({_monitorIndex: index, _config: config}); },
    };
    syncMonitorDocks(ext, [monitorA, monitorB], [configured]);
    assert.deepEqual(ext.docks, [{_monitorIndex: 1, _config: configured}]);
    const firstDock = ext.docks[0];
    syncMonitorDocks(ext, [monitorA, monitorB], [configured]);
    assert.equal(ext.docks[0], firstDock);
    syncMonitorDocks(ext, [monitorA], [configured]);
    assert.deepEqual(ext.docks, [{_monitorIndex: null, _config: null}]);
    syncMonitorDocks(ext, [monitorA, monitorB], [configured]);
    assert.deepEqual(ext.docks, [{_monitorIndex: 1, _config: configured}]);
});

test('dock hover raises and separates nearby icons while keeping the wave centered', () => {
    const {dockMagnification} = load('dock-magnification.js', 'dockMagnification');
    const icons = dockMagnification([40, 90, 140, 190, 240], 140, 48, 1.45);
    assert.equal(icons[2].scale, 1.45);
    assert.ok(icons[2].lift > icons[1].lift);
    assert.ok(icons[1].scale > icons[0].scale);
    assert.ok(Math.abs(icons[2].spread) < 1e-10);
    assert.ok(Math.abs(icons[1].spread + icons[3].spread) < 1e-10);
    for (let i = 1; i < icons.length; i++) {
        const visibleGap = 50 + icons[i].spread - icons[i - 1].spread;
        const combinedHalfWidth = (icons[i].scale + icons[i - 1].scale) * 24;
        assert.ok(visibleGap >= combinedHalfWidth);
    }
    const reduced = dockMagnification([40, 90], 43, 48, 1);
    assert.deepEqual(reduced, [{scale: 1, spread: 0, lift: 0}, {scale: 1, spread: 0, lift: 0}]);
});
