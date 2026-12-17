# Changelog

All notable changes to Darwin Glass will be documented in this file.

## [Unreleased]

### Added
- Genie effect when you minimize a window, landing on its dock icon (`--genie`), and wobbly windows while you drag them (`--wobbly`, GNOME 49–51). Both are on in Full, have switches in the Setup tab, and are off with `--reduced-motion`.
- Step-by-step guide and setup window: packages, desktop, login screen, boot splash and restart, with a "Run everything" button that asks for your password once.
- Ubuntu sign-in screen theme with its own accent colour, the Darwin Glass picture, and no Ubuntu logo.
- Boot splash showing the Darwin Glass picture. Boot files are backed up and restored on remove.
- Siri-style screen-edge glow (`--edge-glow`, Ctrl+Alt+G plays it).
- Opt-in weather card (`--weather PLACE`), solid glass (`--solid`), custom wallpaper and fonts, more accents, and per-surface glass switches in Settings.
- Battery percentage beside Golden Gate's battery icon, following GNOME's Show Battery Percentage setting.
- Update check that never installs anything, with an optional daily timer (`check-updates`, `auto-updates on`).
- Install checks: before changing anything, the installer checks the extensions it prepared for missing imports, window options GNOME Shell rejects, and syntax errors. A problem in an extension Darwin Glass builds or edits stops the install.
- Crash notice: if GNOME Shell crashes and turns extensions off, a notification at sign-in explains why the dock and top bar are missing and offers to turn them back on or save a report. `doctor` and `diagnose` name the extension in the crash.
- `diagnose` lists launchers whose icon no installed theme provides.
- GPL-3.0 licence, licence notes for bundled parts, contributing guide and issue templates.
- Optional macOS Control Center + Notification Center integration: vendored Keyunge/MacOs-CC-Gnome, installer hides duplicate panel controls, Setup toggle, update/remove handling, and GNOME theme icon fallbacks instead of redistributing Apple SF Symbols/Icons8 artwork.

### Changed
- The sign-in screen and boot splash helpers moved to `system/` (`sudo python3 system/darwin-splash.py install`), and CONTRIBUTING to `.github/`.
- Tidier repository: installer modules moved to `lib/`, optional tweaks to `extras/` with their own README, duplicate font files removed, README rewritten around the Darwin Glass window with a project layout section.
- New default finish, 3D Holographic: the holographic colours with the 3D bevels and pointer tilt. Glass, 3D Tilt and Holographic are still available.
- One Darwin Glass window with Setup and Guide tabs; the Guide installs the choices from Setup.
- The desktop applies at your next sign-in, before GNOME Shell starts, instead of while GNOME Shell is running. Ubuntu's dock no longer shows for a moment first.
- Extensions Darwin Glass installs are marked so GNOME's automatic extension updates leave them alone; use `./install.sh update` to get new versions.
- `./install.sh update` keeps the options you chose last time and stops if removing the old installation fails.
- Reinstalling moves leftover Darwin Glass folders aside, and a folder in the way is explained with the exact command to move it.
- GTK menus and popovers have a solid background.
- Upstream files are vendored at pinned revisions, so installs need no network for them.

### Fixed
- Mac dock icons no longer sink below the glass bar after you hover over them with a 3D Tilt or 3D Holographic finish.
- The Mac dock no longer goes missing when the display settings change while an app is launching.
- The Mac dock rebuilds at the new size when you change the display scale.
- Turning Golden Gate's top bar off no longer crashes GNOME Shell when another extension destroyed one of its hidden items.
- The dock is now one Darwin Glass Dock extension: the Tahoe dock with Golden Gate's dock module and a runtime auto/forced backend selector. Golden Gate's dock module is never a second dock; its settings migrate into the extension and existing user tweaks are preserved. Golden Gate's top bar and Quick Settings remain installed with the dock module disabled.
- The Tahoe dock is the only dock. Golden Gate provides the top bar only, and a failing dock no longer crashes GNOME Shell.
- Today's date sits centred in a round marker in the calendar widget.
- Remove restores the boot splash, the login screen and Darwin Glass's extension settings.
- Unreadable app folders are skipped instead of failing the install.

## Earlier

Initial public release with Full / Desktop-only installer, MacTahoe + Golden Gate integration, palettes, surface effects, undo, and GNOME 48–51 support.
