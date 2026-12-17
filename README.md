<p align="center">
  <img src="assets/darwin-glass-splash.png">
</p>

<h1 align="center">Darwin Glass</h1>

<p align="center">
  <b>A macOS-style desktop for GNOME on Linux.</b><br>
  Floating dock, glass panels, Spotlight-style search, widgets and matching app styling. Every change can be undone.
</p>

<p align="center">
  <a href="https://github.com/R316N-BD/DarwinGlass/actions/workflows/ci.yml"><img src="https://github.com/R316N-BD/DarwinGlass/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-GPL--3.0-blue" alt="Licence: GPL-3.0"></a>
  <img src="https://img.shields.io/badge/GNOME-48%E2%80%9351-4a86cf" alt="GNOME 48–51">
  <img src="https://img.shields.io/badge/Ubuntu-recommended-e95420" alt="Ubuntu recommended">
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#update">Update</a> ·
  <a href="#undo">Undo</a> ·
  <a href="#troubleshooting">Troubleshooting</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

## Features

- **Mac-style dock** with magnification, running-app indicators, Downloads and Trash.
- **Glass top bar and Quick Settings** with a battery percentage, side-by-side Wi-Fi and Bluetooth, and volume and brightness sliders.
- **Spotlight** on Ctrl+Space, with `>` actions for settings and folders.
- **Desktop widgets:** clock and calendar cards, plus an optional weather card.
- **Finishes:** 3D Holographic (default), Glass, 3D Tilt or Holographic, plus a Siri-style screen-edge glow.
- **Window motion:** windows pour into the dock with a genie effect when you minimize them, and wobble while you drag them.
- **Matching everywhere:** GTK3, GTK4/libadwaita, Flatpak, Qt (Kvantum), Firefox, the lock screen, the Ubuntu sign-in screen and the boot splash.
- **Safe to try:** extension code is checked before anything changes, a sign-in notice explains if GNOME turns extensions off after a crash, and `remove` restores your previous desktop.

Darwin Glass pairs the floating Dash2Dock Lite from MacOS-26-Gnome with the Golden Gate glass panel, WhiteSur icons, and MacTahoe or WhiteSur app styling. The dock shows running apps and includes Show Applications, Downloads, and Trash. Full enables the MacTahoe theme, Spotlight actions, and interactive clock and calendar cards.

## Desktop previews

![WhiteSur Dark and Light shown side by side](previews/desktop.webp)

![Golden Gate Quick Settings with Wi-Fi, Bluetooth, media controls, brightness and volume](previews/quick-settings.webp)

The images are design mockups made with earlier coastal artwork and WhiteSur icons. The installer includes a [Tahoe-style picture](assets/darwin-glass-tahoe.jpg), [Cyber midnight lake](assets/darwin-glass-cyber.jpg), or [Ubuntu coastal wallpaper](assets/darwin-glass-ubuntu.svg) depending on your palette. The [capture guide](previews/CAPTURE.md) lists scenes for a running GNOME session.

## Quick start

From a terminal inside your GNOME session (not as root):

```sh
git clone https://github.com/R316N-BD/DarwinGlass
cd DarwinGlass
./install.sh
```

`install.sh` checks that you are in a supported GNOME session, installs any missing apt packages, then opens the Darwin Glass window. Anything after `./install.sh` is passed to `darwin-glass.py`, for example `./install.sh install --spotlight --widgets both`. Log out and back in to finish.

## Update

Once installed, one command pulls the latest code, removes the current installation and installs again with the options you chose last time:

```sh
./install.sh update
```

If the pull fails, nothing is removed. If removing the old installation fails, nothing new is installed. Your options are saved in `~/.local/share/darwin-glass/install-options.json`; without them, `update` uses `--full --widgets both --solid --edge-glow`. A Full install also puts the login screen theme back, and `update` sets the boot splash up again if it was installed, so it may ask for your password. Sign out and back in, or restart, afterwards.

GNOME updates extensions from extensions.gnome.org by itself. Darwin Glass marks the extensions it installs so those updates leave them alone; otherwise an update could undo Darwin Glass's fixes. Use `./install.sh update` to get new versions.

### Check for updates

Check GitHub for a newer version at any time. The check never changes your files:

```sh
python3 darwin-glass.py check-updates
```

Turn on a daily check, and Darwin Glass sends a desktop notification when an update is ready. It still never installs anything on its own:

```sh
python3 darwin-glass.py auto-updates on
python3 darwin-glass.py auto-updates status
python3 darwin-glass.py auto-updates off
```

The daily check is a user systemd timer named `darwin-glass-update`. `off` removes it. If you move your Darwin Glass folder, run `auto-updates on` again so the timer points to the new place.

## Install on Ubuntu

Use a terminal in the GNOME session you want to customize. The pinned Golden Gate extension declares GNOME Shell 48–51 compatibility. Run `gnome-shell --version` to check your version. Keep GNOME's Extensions switch enabled before installing.

For a fresh installation, clone the repository and enter its folder:

```sh
git clone https://github.com/R316N-BD/DarwinGlass.git
cd DarwinGlass
```

Open the Darwin Glass window as your regular user:

```sh
python3 darwin-glass.py gui
```

The window has two tabs:

- **Setup** is where you choose your desktop: install type, light or dark, colours, finish, dock, widgets, Spotlight, solid glass, edge glow, wallpaper, Flatpak and Qt themes, and the login screen. **Install** opens a terminal for progress and password prompts.
  - **Full install** sets up the desktop and uses sudo for missing Ubuntu packages and the supported GDM login theme.
  - **Desktop only** applies the same desktop with your existing packages, without sudo.
- **Guide** walks through packages, desktop, login screen, boot splash and restart, one step at a time, and explains each. Its desktop step installs the choices from the Setup tab. **Run everything** runs every step in one terminal and asks for your password once. Required steps stop at the first failure; the login screen is optional and is skipped if it can't be applied. The Guide also has **Update**, **Remove** and automatic update check buttons.

`python3 darwin-glass.py guide` opens the same window on the Guide tab. Running `python3 darwin-glass.py` from a GNOME terminal opens the window when GTK is available; `python3 darwin-glass.py setup --terminal` gives a text menu instead. The window needs `python3-gi` and `gir1.2-gtk-4.0`, which Full installs when needed. Once Darwin Glass is installed, the Setup tab offers **Open Appearance Settings**, **Install update** and **Restore previous desktop**.

If a previous install left files without a saved installation record, setup offers **Back up and replace old Darwin Glass files**. The installer prints the backup path and leaves unrelated themes and extensions in place. For the equivalent Full install from the terminal, run `python3 darwin-glass.py install --full --replace-old`.

For a direct Full install, use:

```sh
python3 darwin-glass.py install --full
```

For a direct Desktop only install, use `install --full --no-system`. Install any missing utilities first. The boot splash also needs `plymouth` and `initramfs-tools`:

```sh
sudo apt install git dconf-cli libglib2.0-bin libglib2.0-dev-bin gtk-update-icon-cache xz-utils python3 plymouth initramfs-tools
```

Restart after installing. Darwin Glass saves the desktop changes during install and applies them the first time you sign in after the restart, before GNOME Shell starts, so your desktop looks the same until then and Ubuntu's own dock never shows first. For a smaller command-line install with Spotlight and both widgets, use:

```sh
python3 darwin-glass.py install --spotlight --widgets both
```

The installer fetches theme components from pinned revisions. Standard and Expanded run in your user account. Full also prepares Ubuntu packages and the supported GDM greeter.

| Install option | Effect |
| --- | --- |
| `--spotlight` / `--no-spotlight` | Enable Spotlight and its desktop actions, or keep native GNOME overview search. Full enables Spotlight by default. |
| `--widgets clock`, `--widgets calendar`, `--widgets both`, or `--widgets none` | Select the Darwin Glass desktop cards. Full defaults to both cards. Choose `none` to turn off all Darwin Glass desktop widgets, including Timer and Music. |
| `--light` | Use the light variant of the selected theme and a pale glass dock. The default is dark. |
| `--reduced-motion` | Reduce dock and panel blur, turn off dock magnification and bounce, and use GNOME’s minimize behavior. Also turns off the genie and wobbly windows. |
| `--genie` / `--no-genie` | Minimized windows pour into their dock icon (Magic Lamp). On in Full. |
| `--wobbly` / `--no-wobbly` | Windows wobble like jelly while you drag them (Compiz windows effect, GNOME 49–51). This one comes from Compiz on Linux, not macOS. On in Full. |
| `--dock auto` or `--dock golden-gate` | One Darwin Glass Dock extension contains both backends. Automatic uses Tahoe on GNOME 48–49 and the Golden Gate dock with Darwin Glass magnification and app menus on GNOME 50–51. `--dock golden-gate` forces that backend. Golden Gate's separate top-bar/Quick Settings extension keeps its dock module disabled, so only one dock is visible. |
| `--effect 3d-holographic`, `glass`, `tilt`, or `holographic` | 3D Holographic (the default) combines iridescent edges with beveled depth and pointer-responsive tilt. Glass uses a soft edge glow, Tilt adds the depth and tilt alone, and Holographic the iridescent edges alone. |
| `--palette iphone`, `ubuntu`, or `cyber` | Choose Tahoe blue, aubergine and orange, or midnight tones and phosphor green. The palette applies to Darwin Glass surfaces, themed apps, the included wallpaper, and the greeter when installed. The default is `iphone`. |
| `--keep-wallpaper` | Keep the current desktop background and picture mode. The lock screen still uses the selected palette's wallpaper. |
| `--expanded` | Add Firefox, MacTahoe GTK4, the app-grid launcher, icon overrides, Orbit menus, desktop extras, and the optional macOS Control Center extension. |
| `--control-center` / `--no-control-center` | Install/enable the macOS Control Center + Notification Center extension (Keyunge/MacOs-CC-Gnome, vendored). On with `--expanded`/`--full`; the installer hides its duplicate panel icons. UxPlay/scrcpy are needed only for the mirroring card. |
| `--accent` (`iphone`, `ubuntu`, `cyber`, `ocean`, `iris`, `amber`, `rose`) | Override the palette's dock tint and GTK accents. |
| `--window-buttons left` or `right` | Choose the side for window controls. |
| `--controls traffic` or `standard` | Choose expanded GTK4 title-button styling. |
| `--solid` | Use WhiteSur's solid variant, which is more opaque. |
| `--edge-glow` | Add a Siri-style glow around the screen edges when the Overview opens. Ctrl+Alt+G plays it on demand. Works with any `--effect`. Off by default. |
| `--weather PLACE` | Turn on the weather widget for a place name such as `"Your City, Country"`. The widget finds that place by name. It stays off unless you pass this flag. Requires `--expanded`. |
| `--wallpaper PATH` | Use your own image (png, jpg, jpeg, webp or svg) as the wallpaper. Can't be combined with `--keep-wallpaper`. |
| `--font-dir PATH --font-name "NAME SIZE"` | Install the `.otf`/`.ttf` fonts in PATH for your account and use NAME as the interface font. Only install fonts whose licence allows it. |
| `--firefox-profile PATH` | Style the selected Firefox profile. Can also be set on a standard install. |
| `--rounded-corners` | Round application window corners (25px, includes libadwaita apps). The bundled extension declares GNOME 48–50 and is skipped on 51. |
| `--cursor` | Install the macOS Tahoe-style dark cursor theme (MacTahoe cursors, pinned revision). |
| `--fonts` | Install OFL-licensed Inter and JetBrains Mono in your user font folder. Inter is applied to the desktop. You can select JetBrains Mono in your terminal preferences. |
| `--wallpapers-extra` | Add the MacOS-26 abstract wallpaper set to the Darwin Glass wallpaper folder. |
| `--shell-theme` | Apply upstream MacTahoe to the GNOME overview, menus, and OSD via User Themes. |
| `--app-theme tahoe` or `whitesur` | Choose MacTahoe or WhiteSur for GTK apps. |
| `--flatpak-gtk` | Apply MacTahoe to GTK3 and GTK4 apps installed through Flatpak. Full enables this by default. Use `--no-flatpak-gtk` to skip it. |
| `--qt-theme` | Add the matching theme for native Qt Widgets apps when Kvantum Manager is installed. Full enables this by default. Use `--no-qt-theme` to skip it. |
| `--tray` | Surface app status icons in the top bar through a compatible AppIndicator extension. |
| `--app-grid` | Organize a default GNOME app grid with installed apps and optional Utilities and Productivity folders. |
| `--full` | Enable the full theme and desktop modules. On Ubuntu, also install missing APT dependencies and apply the supported GDM login theme. |
| `--no-system` | Skip APT and the GDM login theme. |
| `--no-greeter` | Install Ubuntu dependencies and the desktop preset with the current login theme. |
| `--replace-old` | Back up leftover Darwin Glass assets before installing when there is no saved installation record. |
| `--sources <dir>` | Replace GitHub downloads with existing checkouts at the pinned commits. Use `--no-system` to skip APT downloads. |
| `--dry-run` | Print the planned paths, downloads, and settings changes without applying anything. |

### Surface effects

- **3D Holographic** (the default) combines the two finishes below: holographic violet, amber, and teal reflections with 3D bevels, and dock icons and Quick Settings tiles that tilt toward the pointer.
- **Glass** keeps the flat glass surfaces and adds a soft violet, amber, and teal rim to the dock, Quick Settings, and Spotlight. The dock’s glow fades with its opacity.
- **3D Tilt** adds bevels and deeper shadows. Quick Settings tile contents and dock icons tilt toward the pointer on supported GNOME sessions. `--reduced-motion` and GNOME’s animation setting keep those surfaces still.
- **Holographic** adds violet, amber, and teal reflections to Quick Settings, the dock, and Spotlight. Quick Settings buttons and Spotlight grid results shift color on hover or keyboard focus.

Clock and calendar cards get matching static finishes when installed. Expanded and Full carry the finish into GTK4 header bars and the styled Firefox toolbar. To switch effects after installing, restore the current preset and rerun setup or use `python3 darwin-glass.py install --full --effect holographic`.

The default **Tahoe** dock supports every finish while retaining Dash2Dock Lite’s magnification and launch effects. Glass adds a colored rim and soft glow. 3D Tilt adds beveled shading plus pointer-driven icon tilt. Holographic shifts its colors as you move between icons. Reduced motion and GNOME’s animation setting keep the pointer-driven finishes still.

To switch palettes on an existing installation, restore the current preset and rerun setup. For the Cyber palette, use `python3 darwin-glass.py install --full --palette cyber`.

Check a machine before installing (read-only):

```sh
python3 darwin-glass.py doctor
```

For the complete desktop:

```sh
python3 darwin-glass.py install --full
```

Full pairs MacTahoe's GTK3 and GTK4 styling with the Tahoe dock, Golden Gate Quick Settings, WhiteSur icons, and Darwin Glass Spotlight actions. It fetches prepared theme archives from a pinned MacTahoe revision. It reuses a compatible AppIndicator extension when installed and keeps the app folders and ordering you already configured. The **Darwin Glass Settings** app and **restore** action work with this preset.

The MacTahoe Shell appearance reuses a compatible User Themes extension when available. On Ubuntu, Full installs the distro extension for GNOME 48 or 49 when needed. The installer can also stage User Themes for GNOME 50 or the official 51.0 release for GNOME 51. The lock screen uses the user preset. The [Ubuntu login theme](#ubuntu-login-screen) applies the next time GDM starts.

## App theme coverage

| Apps | Full preset behavior |
| --- | --- |
| Native GTK | Applies MacTahoe GTK3 and GTK4 styling. Legacy GTK2 apps can also use the matching theme if their GTK2 engines are installed. |
| Flatpak GTK | Copies light or dark theme assets into each installed app’s configuration directory. Existing GTK styles are loaded after the Darwin Glass imports. Reopen the apps to apply the theme. Reinstall the preset to include apps added later. |
| Native Qt Widgets | Uses the MacTahoe Kvantum theme. Ubuntu Full installs Kvantum if needed. Log out and back in to load the style. If you already configured Qt styling, select **MacTahoe** or **MacTahoeDark** in Kvantum Manager. |
| Firefox | Styles the toolbar in a selected profile. |
| Apps with custom interfaces | Web pages, Electron apps, Qt Quick apps, and apps with a built-in appearance setting use their own colors and layouts. |

Flatpak configuration is per app and uses the app’s existing configuration directory. Restore removes the managed files and imports while keeping later changes to user CSS.

## Expanded appearance

Close Firefox before applying or removing its toolbar. If you already installed Darwin Glass, run the **restore** action in setup before installing the expanded preset.

```sh
python3 darwin-glass.py install --expanded --spotlight --widgets both --accent ocean
```

| Feature | Behavior |
| --- | --- |
| Firefox | Adds a compact Darwin Glass toolbar, rounded address bar, and light and dark tab styling. If a single default Firefox profile is found, it is selected automatically. Pass `--firefox-profile` for a specific regular, Snap, or Flatpak profile. Firefox shows the change after restart. |
| GTK4 and libadwaita | Uses upstream MacTahoe with the chosen Darwin Glass accent. The installer adds managed imports to the user's GTK configuration. `--controls standard` switches the GTK4 header buttons to a neutral appearance. |
| Typography | Applies Inter when available and makes JetBrains Mono available for manual selection. On Ubuntu the packages are `fonts-inter` and `fonts-jetbrains-mono`. |
| Dock and app grid | The dock extension includes the Darwin Glass Show Applications icon. Expanded orders common installed apps first in GNOME's app grid. |
| Snap and AppImage icons | Applies per-user overrides for detected Obsidian, GitHub Desktop, Wireshark, Liner, and LibreOffice entries that have matching icons. AppImages need an existing desktop entry. |
| Lock screen | Styles the native GNOME lock-screen clock and surfaces with Darwin Glass colors. GNOME handles unlocking. |
| Terminal | Sets 78% opacity for the current Ptyxis profile or a GNOME Terminal build that exposes background transparency. Open the terminal once so it has a profile. |
| Glass effects and widgets | Settings has a **Glass surfaces** section with a switch for the menu bar, the dock, windows, and menus with Quick Settings. Each switch turns on the liquid-glass look for that surface. All of them are off after install, so turn on the ones you want. Uses the fork’s refraction pipeline in the overview and app folders. The extended widgets include a timer, media controls, clock, calendar, and optional weather in their preferences. The bundled widgets declare GNOME 48–50 compatibility. On GNOME 51, use the Darwin Glass clock and calendar. Reduced motion omits the extra effects and widget bundle. |
| Global menu and keyboard | Installs Orbit’s global menu alongside Golden Gate. Shows **Finder** while Nautilus is active and a **⌘** glyph for the native input-source menu when several layouts are configured. Orbit provides fallback menus. Exported app menus use [Orbit’s companion daemon](https://github.com/Unmade760/orbit-global-menu#installing-the-daemon). |

For example, choose `--accent iris --window-buttons right --controls standard` when installing to change the accent and header controls. Existing user styles can override the expanded CSS. Close affected apps before switching presets or restoring the desktop.

## Boot splash

The boot splash shows the Darwin Glass picture while the computer starts. It needs root, and it changes your boot files, so it is separate from the desktop install:

```sh
sudo python3 system/darwin-splash.py install
python3 system/darwin-splash.py status
sudo python3 system/darwin-splash.py remove
```

Ubuntu selects the boot theme through `update-alternatives` for `default.plymouth`. The install adds Darwin Glass as a choice, selects it, and rebuilds the boot image with `update-initramfs`. Before changing anything, it backs up your current theme choice, Plymouth config, and boot image to `/usr/local/share/darwin-glass/splash/`. `remove` restores that choice and those files, then rebuilds the boot image. If an install fails partway, it rolls back the same way. Reboot after installing or removing to see the change.

## MacOS-26-Gnome features in Full

| Part of the reference bundle | Darwin Glass Full |
| --- | --- |
| GTK app themes and window controls | Matching Tahoe light or dark GTK3 and GTK4 styling, adjustable colors and button placement |
| Spotlight, Launchpad, and dock | Spotlight with panel integration and a floating bottom dock with Show Applications, magnification, and running indicators |
| Global menu and tray | Orbit menus, a native input-source indicator, and AppIndicator status icons |
| Glass, widgets, and terminal | Refraction in the overview and app folders, widget controls, and transparency in supported terminals |
| Firefox, lock screen, and login | Darwin Glass Firefox styling, a GNOME lock-screen theme, and an optional Ubuntu GDM greeter |
| Fonts, cursor, and background | Inter, JetBrains Mono, the Tahoe cursor, and abstract wallpapers |

## Ubuntu login screen

The GNOME lock screen uses the wallpaper for your selected palette, including when you keep a personal desktop background. Full applies the same palette to the Ubuntu login screen when GDM has a compatible `gdm-theme.gresource` alternative. The login screen uses the palette wallpaper, a glass sign-in card, rounded avatars, and a pill-shaped password field. It also replaces Ubuntu's orange highlight with the palette's accent colour (blue, orange, or green) and hides the Ubuntu logo under the sign-in box; these two settings are kept in `/usr/share/gdm/dconf/95-darwin-glass` and removed with the greeter. Full records the previous greeter so `python3 darwin-glass.py remove` can restore it. Reboot after installing to load the updated greeter.

If the sign-in screen still shows an old wallpaper, open the graphical installer and choose **Sync Ubuntu sign-in screen**, or run `python3 darwin-glass.py sync-greeter` from your checkout. This uses the installed desktop palette and prompts for admin access. It also works after a Desktop only install. Reboot to see the result. Run `python3 darwin-glass.py status` to see which sign-in theme is selected.

## Diagnostic report

Run the following from your GNOME desktop after reproducing an issue. For install and uninstall comparisons, run it once before and once afterward.

```bash
python3 darwin-glass.py diagnose
```

The command prints the path of a new text report in your home folder. It records GNOME and extension states, wallpaper file availability, the selected sign-in theme, counts of relevant shell log events, GNOME Shell crashes this boot with the extensions in each crash, and launchers whose icon no installed theme provides. It writes the report locally without changing desktop settings or uploading logs. You can use `--output PATH` to choose a new file.

To manage a standalone greeter separately:

```sh
sudo apt install libglib2.0-bin libglib2.0-dev-bin
python3 system/darwin-greeter.py status
sudo python3 system/darwin-greeter.py install
```

Restore a standalone greeter with:

```sh
sudo python3 system/darwin-greeter.py remove
```

A non-administrative build test is available with `python3 system/darwin-greeter.py build BASE.gresource OUTPUT.gresource`.

## Desktop controls

- **Search** opens Spotlight when installed, or GNOME Overview otherwise. Spotlight also opens with **Ctrl+Space** by default. Change the shortcut in its GNOME Extensions preferences.
- **Quick Settings** puts Wi-Fi and Bluetooth side by side above aligned volume and brightness sliders. The tinted menu uses GNOME’s controls, including audio output and per-display options when available. The **Sharing** tile opens GNOME Settings → Sharing.
- **Dock** floats above the bottom edge. Hover over an app to see its name and magnify it along with its neighbors. Right-click an app for its windows and actions. Use GNOME Extensions → **Darwin Glass Tahoe Dock** → Preferences to customize it. To use Golden Gate's dock instead, install with `--dock golden-gate`.
- **Desktop widgets** respond to clicks. Click the clock to open GNOME Clocks (or the panel calendar when Clocks is unavailable). Click a date to select it in the panel calendar. The timer and media widgets on GNOME 48–50 use the reference’s controls. The media widget controls a running MPRIS player, such as an app playing music. Ubuntu Desktop Icons is paused while the widgets are installed so the Home icon and desktop window do not cover them. Restore re-enables it if it was previously enabled.
- **Clock and calendar** display local time and the current month. Each card has its own switch under **GNOME Extensions → Darwin Glass Widgets → Preferences**.
- **Spotlight actions** open GNOME settings and folders from the launcher. Type `>` for suggestions, then type an action and press **Enter** or click its result. Ordinary typing continues to search with GNOME's usual providers.

| Spotlight query | Opens |
| --- | --- |
| `>wifi`, `>bluetooth`, `>sound`, `>display` | The matching GNOME Settings panel |
| `>appearance`, `>keyboard`, `>sharing` | The matching GNOME Settings panel |
| `>downloads`, `>documents`, `>pictures` | The corresponding folder configured for your account, if it exists |

### macOS Control Center

With `--control-center` (on by default with `--expanded`/`--full`), Darwin Glass also installs and enables the **macOS Control Center + Notification Center** extension from [Keyunge/MacOs-CC-Gnome](https://github.com/Keyunge/MacOs-CC-Gnome). It adds a macOS-style Control Center and Notification Center, a Spotlight launcher, desktop widgets, dock glass, and an iPhone/Android mirroring card. The card launches **UxPlay** for iPhone AirPlay over Wi-Fi or **scrcpy** for Android/ADB; install `uxplay` or `scrcpy` + `adb` if you want mirroring. The extension tells you which tool is missing instead of failing.

It is vendored under `vendor/macos-control-center@keyunge.dev/` (GPL-3.0-or-later with MIT portions; see `vendor/LICENSES.md`). The installer hides the extension's duplicate Wi-Fi/Bluetooth/Battery/percentage panel buttons; it also hides its Spotlight button when `--spotlight` uses Tahoe's Spotlight, so the extension's Spotlight remains the only one otherwise. The extension's desktop widgets are off by default; enable them in its preferences if wanted. `--no-control-center` disables it and removes it from GNOME's enabled list; `remove` deletes it and restores its settings. The vendored copy does not redistribute Apple SF Symbols/Icons8 artwork; it falls back to GNOME theme icons (see `VENDOR-NOTICES.md`). The Setup window has a macOS Control Center switch; turning it off skips the component.

## Appearance settings

Open the graphical settings window from a GNOME session with Darwin Glass installed.

```sh
sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0
/usr/bin/python3 darwin-glass.py settings
```

With either backend, use **Glass opacity** to move the dock and top panel together from clear to tinted. The individual opacity and blur controls let you tune each surface. You can also adjust the dock's tint, icon size, and launch animation, and toggle each installed widget. The unified dock extension's schema holds both backends' keys; use the Darwin Glass Settings app for the shared controls.

- **Apply** writes the selected GNOME settings while the desktop is running.
- **Revert** discards the current draft.
- **Restore preset defaults** loads the original preset values into the draft. Select **Apply** to use them.
- **Reload** reads the current desktop settings again.

Use **Restore previous desktop** in the Darwin Glass window, or `remove`, to restore the desktop settings from before installation.

## Undo

```sh
python3 darwin-glass.py status
python3 darwin-glass.py remove
```

Log out and back in after removing. If Full themed the Ubuntu sign-in screen, reboot to reload the restored GDM theme. Removal restores the settings captured at install and keeps later changes where possible. If a desktop or lock wallpaper points to a Darwin Glass file that is missing or being removed, that setting returns to the GNOME session’s default. Running `remove` again also clears links to missing theme wallpapers when an earlier uninstall already removed the installation record. The installer can remove installations made before the rename. To switch variants, remove the current installation and rerun the install command.

## Upstreams

| Component | Source |
| --- | --- |
| Dock, panel, preferences, and shell blur | [Golden Gate GNOME](https://github.com/CarmiMbantu/golden-gate-gnome/tree/a3a40adef4248c96531d536d0f4a4415de767c2f) |
| Dash2Dock Lite, refraction, widgets, Orbit menus, and optional launcher | [MacOS-26-Gnome pinned source](https://github.com/xnoviiq/MacOS-26-Gnome/tree/c3eb105e79d9ea832ffacf188196065ad5c68a8d) and [Spotlight](https://github.com/xnoviiq/MacOS-26-Gnome/tree/c3eb105e79d9ea832ffacf188196065ad5c68a8d/extensions/spotlight%40nin) |
| macOS Control Center + Notification Center | [Keyunge/MacOs-CC-Gnome](https://github.com/Keyunge/MacOs-CC-Gnome) (GPL-3.0-or-later; MIT portions), vendored at `vendor/macos-control-center@keyunge.dev/` |
| Tahoe GTK3, GTK4, and Shell | [MacTahoe GTK by vinceliuice](https://github.com/vinceliuice/MacTahoe-gtk-theme/tree/1e45e19f510edb8cde18fa84d6cd5319f60b086b) |
| Qt Widgets | [MacTahoe Kvantum by vinceliuice](https://github.com/vinceliuice/MacTahoe-kde/tree/cbf6a1f71b591d143184855d62f6272ce533e7c3/Kvantum/MacTahoe) |
| User Themes for GNOME 51 | [GNOME Shell Extensions 51.0](https://github.com/GNOME/gnome-shell-extensions/tree/c981667a97cbd9ef3a743b00803467b843e65c85/extensions/user-theme) |
| Standard GTK3 | [WhiteSur GTK](https://github.com/vinceliuice/WhiteSur-gtk-theme/tree/99247ecd219bdc1c7409baff062b4aafcf1102a7) |
| Icons | [WhiteSur icons](https://github.com/vinceliuice/WhiteSur-icon-theme/tree/73d8040da51a9ed74e47c7366e7e9ff437601a5c) |
| Cursor theme | [MacTahoe cursors](https://github.com/vinceliuice/MacTahoe-icon-theme/tree/839848b9a8a38a92a6936e30c4abe35cc6f2546d) (GPL-3.0) |
| Genie and wobbly windows | [Magic Lamp](https://github.com/hermes83/compiz-alike-magic-lamp-effect) (in the MacOS-26-Gnome bundle) and [Compiz windows effect](https://github.com/hermes83/compiz-windows-effect/tree/891f3721a9f8935e6f8b2b01948e0394af2dce48) (GPL-3.0) |
| Fonts | [Inter](https://github.com/rsms/inter) and [JetBrains Mono](https://github.com/JetBrains/JetBrainsMono) via [google/fonts](https://github.com/google/fonts/tree/1179807583d55291a13604e30b6affd988d08bb4) (OFL-1.1) |

The installer fetches upstream components from pinned revisions and preserves their license notices. Offline installs use the `mactahoe` checkout for GTK, `mactahoe-qt` for Kvantum, and `user-themes` when staging User Themes for GNOME 51. The editable preview artwork is in [previews/source](previews/source). The artwork includes WhiteSur icons and the Golden Gate bridge mark. See the [WhiteSur authors](previews/WHITESUR-AUTHORS) and the [GPL 3.0 license for the included upstream artwork](previews/COPYING-GPL-3.0).

## Licence

Darwin Glass is licensed under the GNU General Public License v3.0 (see `LICENSE`). Vendored and borrowed components keep their own licences, listed in `vendor/LICENSES.md`. The vendored macOS Control Center extension is GPL-3.0-or-later with MIT portions.

## Theming internals

- **GTK3:** the WhiteSur or MacTahoe theme goes into your user themes folder (`~/.local/share/themes`).
- **GTK4 / libadwaita:** newer GNOME apps ignore the classic GTK theme setting. The expanded install writes CSS into `~/.config/gtk-4.0/`, which libadwaita loads on top of Adwaita.
- **GNOME Shell:** the shell look comes from the theme's `gnome-shell` files, the bundled extensions, and the User Themes extension where it applies.
- **Blur and glass:** the backdrop blur and glass refraction come from the extensions (Blur My Shell and the Liquid Glass widgets), not from CSS alone. The finish is set with `--effect 3d-holographic` (default), `glass`, `tilt` or `holographic`, and motion with `--reduced-motion`.
- **Reproducibility:** upstream components are pinned to specific commits, and their licence notices are kept.

## Supported distributions

- **Ubuntu (recommended):** the one-command install handles missing packages and the optional GDM greeter.
- **Other GNOME distros:** the desktop install can work with the packages already present. You may need to install dependencies yourself (`git`, `dconf-cli`, `python3-gi`). The GDM greeter is Ubuntu-specific.
- Run `python3 darwin-glass.py status` to check the current install before changing anything.

## Troubleshooting

- **Dock and top bar suddenly missing:** GNOME Shell probably crashed, and GNOME turned every extension off to protect itself. While Darwin Glass is installed, a notice appears at sign-in when this happens, with buttons to turn extensions back on or save a report. `python3 darwin-glass.py doctor` and `diagnose` also say whether GNOME Shell crashed and which extension was in the crash. To turn extensions back on by hand: `gsettings set org.gnome.shell disable-user-extensions false`.
- **Install stopped with "Stopped before changing anything":** before installing, Darwin Glass checks the extension code it prepared: missing imports, window options your GNOME Shell rejects, and syntax errors (with `gjs`). Nothing on your desktop has changed. Run `git pull` for a fixed version, or open an issue with the lines it printed.
- **Extensions not enabling:** make sure extensions are allowed, then log out and back in. Check `gnome-extensions list`.
- **GTK4 apps still look default:** reopen the apps.
- **Blur or glass missing or slow:** check that the extensions are enabled, try `--reduced-motion` or a lighter `--effect glass`, and check your GPU drivers.
- **GNOME version mismatch:** run `gnome-shell --version`. Some bundled pieces declare GNOME 48–50 and are skipped on 51.
- **Login screen not themed:** the greeter is optional and Ubuntu-only. Reboot after installing it, and use `python3 system/darwin-greeter.py status`.
- **Want to undo:** run `python3 darwin-glass.py remove`, then log out and back in.
- **Control Center or Spotlight duplicates:** the extension includes its own Spotlight and widgets. If you see duplicate controls, disable the extra extension or use `--no-control-center`.
- **UxPlay/scrcpy missing:** install `uxplay` and/or `scrcpy` + `adb`; the mirroring card notifies you instead of failing.
- **Still stuck?** Open an issue with your distro and GNOME version, and the output of `python3 darwin-glass.py status`.

## How Darwin Glass differs

- Pinned, reproducible upstreams (MacTahoe, Golden Gate, MacOS-26-Gnome pieces).
- Full undo and restore of your previous desktop settings.
- Finishes (3D Holographic, Glass, 3D Tilt and Holographic, plus a Siri-style edge glow) and accent palettes.
- Careful GNOME 48–51 compatibility handling.

## Project layout

| Path | Contents |
| --- | --- |
| `install.sh` | Entry point: checks the session, installs packages, opens the window; `update` reinstalls with your options |
| `darwin-glass.py` | The installer and every command (`install`, `remove`, `status`, `doctor`, `diagnose`, `gui`, `guide`, `settings`…) |
| `system/` | Ubuntu sign-in screen (`darwin-greeter.py`) and boot splash (`darwin-splash.py`); they need sudo |
| `lib/` | Installer modules: window, guide, settings, palettes, extension checks, diagnostics, updates |
| `extensions/` | Darwin Glass's own GNOME Shell extensions (widgets, effects, lock screen). The dock is built from the pinned Tahoe and Golden Gate sources and installed as one extension. |
| `integrations/` | Code Darwin Glass adds to the bundled extensions |
| `appearance/` | CSS for GTK4, Firefox, Quick Settings, finishes and the sign-in screen |
| `assets/`, `fonts/`, `previews/` | Wallpapers, icons, fonts and README images |
| `vendor/` | Pinned copies of the upstream themes and extensions, including the macOS Control Center extension, with their licences |
| `extras/` | Optional tweaks outside the installer, see [extras/README.md](extras/README.md) |
| `tests/` | Unit tests, run with `python3 -m unittest tests/test_*.py` |

## Contributing

See [CONTRIBUTING.md](.github/CONTRIBUTING.md). Bug reports and feature requests are welcome; please use the issue templates.
