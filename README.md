# Darwin Glass

High-fidelity macOS Tahoe desktop experience for GNOME Linux.

Darwin Glass pairs Golden Gate's floating dock and glass panel with WhiteSur's GTK application theme and icons. The preset adds a translucent dock with running-app indicators, Downloads and Trash, left-aligned window buttons, and an original coastal wallpaper. An optional launcher comes from the macOS 26 GNOME bundle.

## Desktop previews

![WhiteSur Dark and Light shown side by side](previews/desktop.webp)

![Golden Gate Quick Settings with Wi-Fi, Bluetooth, media controls, brightness and volume](previews/quick-settings.webp)

The images are design mockups made with the project's wallpaper and WhiteSur icons. The installer, extension schema values, and rollback were checked in an isolated test environment. The live GNOME appearance and animations still need verification.

## Install on Ubuntu

Use a terminal in the GNOME session you want to customize. The pinned Golden Gate extension declares GNOME Shell 48–51 compatibility. Run `gnome-shell --version` to check your version. Keep GNOME's Extensions switch enabled before installing.

Install the required utilities if they're missing:

```sh
sudo apt install git dconf-cli libglib2.0-bin libglib2.0-dev-bin gtk-update-icon-cache xz-utils python3
```

Open a terminal in this repository and run:

```sh
python3 darwin-glass.py install --spotlight
```

Log out and back in. Press **Ctrl+Space** for Spotlight. If you had a Spotlight shortcut set previously, it will be reused. The installation uses the existing account and fetches pinned revisions from GitHub. The package setup above is the only step that needs sudo.

| Install option | Effect |
| --- | --- |
| `--spotlight` | Use Tahoe’s Spotlight launcher. Its search takes over GNOME’s overview search while the extension is active. Omit this option to keep native overview search. |
| `--light` | Use WhiteSur Light and a pale glass dock. The default uses WhiteSur Dark. |
| `--reduced-motion` | Reduce dock and panel blur, turn off dock magnification and bounce, and use GNOME’s minimize behavior. |
| `--keep-wallpaper` | Keep the current background and picture mode. |

The dock replaces Ubuntu Dock and temporarily suspends known overlapping docks, shell themes, blur effects, global menus and minimize effects. Configure dock position, motion, and panel opacity from **Extensions → Golden Gate GNOME → Preferences**. Global menu coverage depends on the app’s exported menu. WhiteSur styles GTK3 apps and supplies the icon theme. Modern libadwaita apps use their own styling and follow the color preference. GTK4 overrides, the display manager, Firefox profiles, fonts, keyboard layouts, pinned apps, and extension compatibility policies are outside the installer’s scope.

## Undo

```sh
python3 darwin-glass.py status
python3 darwin-glass.py remove
```

Log out and back in after removing. Removal restores the settings captured at install. Changes made to those settings after installation are kept where possible, and other extensions added later stay in the extension lists. The new installer can also remove installations made before the rename. To switch variants or apply the renamed theme, remove the current installation and rerun the install command. The installer stops if a target already contains a user-installed copy of Golden Gate or Spotlight.

## Upstreams

| Component | Source |
| --- | --- |
| Dock, panel, preferences, and shell blur | [Golden Gate GNOME](https://github.com/CarmiMbantu/golden-gate-gnome/tree/a3a40adef4248c96531d536d0f4a4415de767c2f) |
| Optional launcher | [Spotlight from MacOS-26-Gnome](https://github.com/xnoviiq/MacOS-26-Gnome/tree/c3eb105e79d9ea832ffacf188196065ad5c68a8d/extensions/spotlight%40nin) |
| GTK theme | [WhiteSur GTK](https://github.com/vinceliuice/WhiteSur-gtk-theme/tree/d5782652d412137e26fb8ff55b55a5572e4c6995) |
| Icons | [WhiteSur icons](https://github.com/vinceliuice/WhiteSur-icon-theme/tree/73d8040da51a9ed74e47c7366e7e9ff437601a5c) |

The installer fetches each upstream component from its pinned revision. The editable preview artwork is in [previews/source](previews/source). The artwork includes WhiteSur icons and the Golden Gate bridge mark. See the [WhiteSur authors](previews/WHITESUR-AUTHORS) and the [GPL 3.0 license for the included upstream artwork](previews/COPYING-GPL-3.0).
