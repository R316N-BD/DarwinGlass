# Review: install, rollback and remove in `darwin-glass.py`

Scope: `darwin-glass.py` (install, `apply`, `rollback`, `restore`, `setup`, `main`) and the helpers it calls in `darwin_extras.py`. Reviewed at commit `28be58f`. The code was read, not run, and the repo has no tests for rollback.

## What works well

- **Journal before every change.** Each step is saved to `installation.json` before it runs, so an interrupted install leaves a record that `restore` can use (`apply`, lines 417–452).
- **Safe deletion.** Directories are removed only when they hold an ownership marker matching this install's UUID (`rollback`, lines 272–276).
- **Staged, then renamed.** Assets are built in a temp directory and moved into place only when ready.
- **Extension lists are diffed.** Only entries Darwin Glass added or removed are reverted, so extensions enabled later survive removal.
- **Locking.** An `flock` prevents two runs from colliding (`main`, lines 551–556).

## Findings

### 1. Rollback errors hide the real failure (bug)

If an install fails after changes have started, `apply` calls `rollback(state, interrupted=True)` (line 456). Rollback's first step is `extras.require_closed_firefox` (line 250). That raises when Firefox is running (`darwin_extras.py`, lines 158–164). Python then reports the Firefox error instead of the original one. `main()` prints only the last error (line 575), so the user sees "Close Firefox before applying or removing its theme." and never sees the real cause.

Nothing is restored in that case, and the journal stays at phase `installing`. Recovery is possible (close Firefox, then run `setup` and restore), but the message points the wrong way.

**Suggested fix:** in `apply`, wrap the rollback call in its own `try`, print the original error and the rollback error, and keep the journal.

### 2. Interrupted rollback overwrites later user changes

Normal removal keeps settings the user changed after install ("Kept later change", line 271). The interrupted path (line 256) writes the recorded `before` value for every key without that check. A setting the user changed during a failed install is silently reverted.

This may be intended for an interrupted install, but it is inconsistent with the normal path. Consider applying the same check.

### 3. Silent no-op patches in the icon installer

Lines 341–342 patch upstream `install.sh` with plain `str.replace`. Unlike `replace_once` (lines 129–133), these calls do not check that the text was found. If the pinned upstream changes, the quoting fix is skipped and the script runs unpatched, with no warning. The pinned commit makes this unlikely, but the check is cheap to add.

### 4. Third-party code runs at install time

Line 345 runs WhiteSur's `install.sh` with `bash`. The pinned commit protects against drift, and the fetch is over HTTPS. The README does not say that upstream scripts run during install, or that Golden Gate code runs inside GNOME Shell. A sentence in the README would set expectations.

### 5. Fragile parsing (low)

`strings()` (line 83) parses `gsettings` and `dconf` output with `ast.literal_eval`. That works for normal extension UUIDs. A value containing an apostrophe or an unusual escape would break it.

## Not verified

- Whether the wallpaper SVG displays as a GNOME background.
- The icon build output names.
- Behaviour in a live GNOME session.
- Rollback under real failure conditions. Adding tests for this path is the most valuable next step.
