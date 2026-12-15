# Vendor notices and Darwin Glass modifications

This copy of Keyunge/MacOs-CC-Gnome is modified for Darwin Glass.

## Removed icon assets

`icons/` and `icons-sfsymbols/` were removed from this vendor copy. They contain
Apple SF Symbols artwork and Icons8 icons. Apple describes SF Symbols as
system-provided images under Apple's license, and Icons8's free license requires
attribution and does not allow redistributing its icons as standalone files.
Keeping them in a theme that others can download would create a licensing risk.
`icons.js` now falls back to GNOME theme icons; the extension's icon lookup
checks for the files and uses the fallback when they are absent.

Upstream should replace those assets with permissively licensed icons for a
redistributable release. Until then, this vendor copy intentionally ships code
and theme fallbacks rather than the Apple/Icons8 artwork.

## Included licenses

- The extension as a whole: GNU GPL v3 or later (`LICENSE-GPL3.txt`).
- Liquid Glass Widgets: GNU GPL v3 or later; see `THIRD-PARTY-LICENSES.txt`.
- The Liquid Glass glass renderer: MIT; see `lg/LICENSE`.
- `nc-icons/messages-symbolic.svg` is a GNOME symbolic icon name, not a bundled
  third-party image.
- Do not run the upstream `install.sh`/`Makefile` from this folder; Darwin Glass
  stages this copy and applies its own icon fallback.

See `vendor/LICENSES.md` for the Darwin Glass-level inventory.