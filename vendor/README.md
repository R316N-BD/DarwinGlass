# Vendored upstream files

These are copies of the upstream files Darwin Glass needs, taken from the exact commits pinned in `darwin-glass.py` (`SOURCES`). Each folder has a `PINNED` file with the repository and commit.

The installer uses these copies automatically, so it no longer downloads anything from GitHub. To use a different checkout, pass `--sources PATH` (the directory must contain a checkout at the pinned commit).

| Folder | Upstream | Commit | Licence (kept in the folder) |
| --- | --- | --- | --- |
| `golden-gate/` | CarmiMbantu/golden-gate-gnome | `a3a40ad` | GPL-3.0 (`LICENSE`) |
| `tahoe/` | xnoviiq/MacOS-26-Gnome | `c3eb105` | MIT (`LICENSE`) |
| `wobbly/` | hermes83/compiz-windows-effect | `891f372` | GPL-3.0 (`LICENSE`) |
| `whitesur/` | vinceliuice/WhiteSur-gtk-theme | `d578265` | MIT (`COPYING`) |
| `icons/` | vinceliuice/WhiteSur-icon-theme | `73d8040` | GPL-3.0 (`COPYING`) |

Only the parts the installer uses are included. Darwin Glass's own changes are not stored here as patch files. They are still applied in code by `integrate_panel`, `integrate_spotlight` and `darwin_extras.py`, so the modified copies are made at install time and the originals in this folder stay unchanged.

To update an upstream, fetch the new commit, copy the needed paths into its folder, update `PINNED`, and update `SOURCES` in `darwin-glass.py` to match.

## Solid variants (`--solid`)

`whitesur/release/WhiteSur-Dark-solid.tar.xz` and `WhiteSur-Light-solid.tar.xz` come from a newer WhiteSur snapshot (the `WhiteSur-gtk-theme-2026-09-10` archive, whose `release-info.txt` says GNOME Shell 48.0). They are not part of the pinned commit above, so they are the only files here from a different version. Check them again when you bump the pin.
