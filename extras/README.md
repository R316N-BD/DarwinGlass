# Optional extras

Small, separate tweaks that sit outside the main installer. `darwin-glass.py install` never runs them, and **`darwin-glass.py remove` does not undo them**: each one notes how to reverse it.

| Script | What it does | How to undo |
| --- | --- | --- |
| `scripts/install-auto-dark.sh` | Installs a user timer (`systemd/user/darwin-glass-auto-dark.*`) that switches between light and dark by time of day. | `systemctl --user disable --now darwin-glass-auto-dark.timer`, then delete the two files from `~/.config/systemd/user/`. |
| `scripts/detect-display-scaling.py` | Suggests a fractional scale for your display. It only prints a suggestion. | Nothing to undo. |
| `scripts/enable-mission-control.sh` | Binds the Overview to Super+Down and F3, and sets Super+Tab and Alt+Tab switching. | `gsettings reset org.gnome.shell.keybindings toggle-overview` and the same for `switch-applications` and `switch-windows` in `org.gnome.desktop.wm.keybindings`. |
| `scripts/install-spotlight-backend.sh` | Installs the Tracker 3 search packages so Spotlight can search file contents. Uses `sudo`. | Remove the `tracker3` and `tracker3-miners` packages. |
| `scripts/enable-dynamic-island.sh` | Placeholder. A Dynamic Island overlay is not available yet; the script only explains that. | Nothing to undo. |
| `scripts/apply-all-extras.sh` | Runs all of the above. It also **replaces** `~/.config/gtk-4.0/gtk.css` with `appearance/app-transparency.css`. | Back up `~/.config/gtk-4.0/gtk.css` first; restore it afterwards. |

Run any of them from the repository folder, for example:

```sh
bash extras/scripts/enable-mission-control.sh
```
