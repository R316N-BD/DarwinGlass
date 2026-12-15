# Licences for vendored and borrowed code

Each vendored folder keeps the licence files that came with its upstream. This page lists them in one place.

| Component | Where it's used | Licence | Licence file in this repo |
| --- | --- | --- | --- |
| Golden Gate GNOME (dock, panel) | `vendor/golden-gate/` | GPL-3.0 | `LICENSE`, `THIRD_PARTY_NOTICES.md` |
| MacOS-26-Gnome (Spotlight, GTK4 configs, blur, Liner icon) | `vendor/tahoe/` | MIT (Copyright 2026 xnoviq) | `vendor/tahoe/LICENSE` |
| macOS Control Center + Notification Center (Keyunge fork) | `vendor/macos-control-center@keyunge.dev/` | GPL-3.0-or-later (MIT portions; Liquid Glass MIT/GPL) | `LICENSE-GPL3.txt`, `THIRD-PARTY-LICENSES.txt`, `lg/LICENSE`, `VENDOR-NOTICES.md`, `VENDOR-MANIFEST.json` |
| Just Perfection (top-bar and shell tweaks) | `vendor/tahoe/extensions/just-perfection-desktop@just-perfection/` | GPL-3.0 | `LICENSE` in that folder |
| Blur My Shell | `vendor/tahoe/extensions/blur-my-shell@aunetx/` | GPL-3.0 | `LICENSE` in that folder |
| Spotlight | `vendor/tahoe/extensions/spotlight@nin/` | GPL-3.0 | `LICENSE` in that folder |
| Magic Lamp (genie minimize) | `vendor/tahoe/extensions/compiz-alike-magic-lamp-effect@hermes83.github.com/` | GPL-3.0 | `LICENSE` in that folder |
| Compiz windows effect (wobbly windows) | `vendor/wobbly/` | GPL-3.0 | `vendor/wobbly/LICENSE` |
| WhiteSur GTK theme (including the solid variants) | `vendor/whitesur/` | MIT (Copyright 2021 WhiteSur Developers) | `vendor/whitesur/COPYING` |
| WhiteSur icon theme | `vendor/icons/` | GPL-3.0 | `vendor/icons/COPYING`, `AUTHORS` |
| Accent palette (16 colours) | `lib/darwin_extras.py` | MIT (Copyright 2025 Kayozxo, GNOME-macOS-Tahoe) | Notice in the code comment |

## Still missing or unverified

- **Rounded window corners (`rounded-windows`):** not added. Its upstream repo could not be found to check the licence.
- **Tray icons (AppIndicator Support):** not added. Its upstream LICENSE is GPL-2.0, which is not compatible with GPL-3.0-only code unless it says "or later".
- **Global Menu (`global-menu@unmade.space`, Orbit):** installed by the expanded preset, but its licence file isn't in this repo, and I haven't confirmed its licence.
- **Liquid Glass widgets (`liquidglass-widgets@local`):** the standalone folder now has `NOTICE.md` pointing to the GPL-3.0 source and the macOS Control Center bundle's notice. The expanded preset still installs it; verify the upstream license before redistributing if it differs.
- **Icon assets:** the vendored macOS Control Center copy no longer includes Apple SF Symbols/Icons8 artwork. `icons.js` falls back to GNOME theme icons; see `VENDOR-NOTICES.md`. Upstream should replace them with permissively licensed icons for a redistributable release.
- **Darwin Glass's own code** is GPL-3.0 (the top-level `LICENSE`), which matches the GPL-3.0 code it modifies.

Check these before publishing widely. This is not legal advice.
