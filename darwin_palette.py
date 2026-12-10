"""Shared color roles for the Darwin Glass desktop palettes."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Palette:
    accent: str
    accent_dark: str
    dark: str
    light: str
    wallpaper: str


PALETTES = {
    "iphone": Palette("#095fc5", "#84baff", "#191b22", "#f2f4fa", "darwin-glass-tahoe.jpg"),
    "ubuntu": Palette("#ae3c15", "#ffa676", "#2c1024", "#faf1eb", "darwin-glass-ubuntu.svg"),
    "cyber": Palette("#17734b", "#79ecae", "#0d1b21", "#edf7f1", "darwin-glass-cyber.jpg"),
}
GNOME_ACCENTS = {
    "iphone": "blue", "ubuntu": "orange", "cyber": "green", "ocean": "teal",
    "iris": "purple", "amber": "orange", "rose": "pink",
}


def rgb(color):
    return tuple(int(color[index:index + 2], 16) for index in (1, 3, 5))


def rgb_css(color):
    return ",".join(map(str, rgb(color)))


def mix(color, overlay, share):
    return "#" + "".join(f"{round(base + (other - base) * share):02x}"
                         for base, other in zip(rgb(color), rgb(overlay), strict=True))


def rgba(color, opacity):
    return f"rgba({rgb_css(color)},{opacity})"


def shell_css(palette, surface):
    dark = palette.dark
    light = palette.light
    active = rgba(palette.accent_dark, 0.21)
    if surface == "panel":
        return f"""
.gg-topbar-menu .popup-menu-content, .gg-topbar-menu .popup-menu,
.gg-menu .popup-menu-content {{
  background-color: {rgba(dark, 0.92)};
}}
.gg-topbar-menu .datemenu-popover, .gg-topbar-menu .quick-toggle-menu {{
  background-color: {rgba(dark, 0.96)} !important;
}}
.darwin-quick-settings {{ background-color: {rgba(dark, 0.94)}; }}
.darwin-quick-settings.darwin-effect-holographic {{
  background-gradient-start: {rgba(mix(dark, '#aa76d0', 0.23), 0.96)};
  background-gradient-end: {rgba(mix(dark, '#5ab6ab', 0.17), 0.96)};
}}
.darwin-quick-settings .darwin-connectivity .gg-cc-pill {{
  background-color: {active} !important;
}}
.darwin-quick-settings .darwin-connectivity .gg-cc-pill:hover,
.darwin-quick-settings .darwin-connectivity .gg-cc-pill:focus {{
  background-color: {rgba(palette.accent_dark, 0.32)} !important;
}}
.darwin-quick-settings .darwin-connectivity .gg-cc-pill:active {{
  background-color: {rgba(palette.accent_dark, 0.44)} !important;
}}
.darwin-quick-settings .darwin-quick-slider .slider {{
  -slider-active-background-color: {palette.accent_dark};
}}
"""
    if surface == "spotlight":
        return f"""
.spotlight-container {{
  background-color: {rgba(dark, 0.92)};
}}
.spotlight-container.theme-light {{
  background-color: {rgba(light, 0.94)};
}}
.spotlight-container .grid-search-result:selected,
.spotlight-container .grid-search-result:focus {{
  background-color: {active};
}}
.spotlight-container.theme-light .grid-search-result:selected,
.spotlight-container.theme-light .grid-search-result:focus {{
  background-color: {rgba(palette.accent, 0.14)};
}}
"""
    if surface == "widgets":
        return f"""
.darwin-widget-card {{
  background-gradient-start: {rgba(mix(dark, palette.accent_dark, 0.20), 0.89)};
  background-gradient-end: {rgba(dark, 0.83)};
}}
.darwin-calendar-today {{
  color: {dark};
  background-color: {palette.accent_dark};
}}
"""
    if surface == "lock":
        return f"""
.darwin-lock-wallpaper {{
  background-color: {dark};
  background-image: url("{palette.wallpaper}");
}}
.unlock-dialog-clock .unlock-dialog-clock-time,
.unlock-dialog-clock .unlock-dialog-clock-date {{ color: {light}; }}
.unlock-dialog-clock .unlock-dialog-clock-hint {{ color: {palette.accent_dark}; }}
.unlock-dialog .login-dialog-prompt-layout {{ background-color: {rgba(dark, 0.94)}; }}
.unlock-dialog .login-dialog-prompt-entry:focus {{ border-color: {palette.accent_dark}; }}
"""
    raise ValueError(f"Unknown palette surface: {surface}")


def firefox_css(palette):
    return f"""
:root {{
  --darwin-accent: light-dark({palette.accent}, {palette.accent_dark});
  --darwin-surface: light-dark({palette.light}, {palette.dark});
  --darwin-outline: light-dark({mix(palette.light, palette.accent, 0.35)}, {mix(palette.dark, palette.accent_dark, 0.41)});
  --darwin-field: light-dark({mix(palette.light, '#ffffff', 0.66)}, {mix(palette.dark, '#ffffff', 0.07)});
  --darwin-selection: light-dark({mix(palette.light, palette.accent, 0.15)}, {mix(palette.dark, palette.accent_dark, 0.27)});
}}
"""


def gtk_css(palette, light, accent, toolkit):
    background = palette.light if light else palette.dark
    foreground = "#202128" if light else "#f4f5fa"
    raised = mix(background, "#ffffff", 0.26 if light else 0.07)
    # Menus and popovers get a solid, opaque background so their text stays readable
    # over busy wallpapers. Windows and headerbars keep the glass look.
    menu_surface = mix(background, "#ffffff", 0.14 if light else 0.10)
    menu = f"""
menu, .menu, .popup, popover.menu > contents, popover > contents {{
  background-color: {menu_surface};
  color: {foreground};
  border: 1px solid rgba(128, 128, 128, 0.45);
}}
"""
    if toolkit == "gtk-3.0":
        return f"""
@define-color theme_selected_bg_color {accent};
@define-color theme_selected_fg_color #ffffff;
.view:selected, treeview.view:selected, iconview:selected,
entry selection, textview text selection {{
  background-color: {accent};
  color: #ffffff;
}}
headerbar.titlebar {{
  background-color: {raised};
  color: {foreground};
}}
{menu}"""
    return f"""
@define-color window_bg_color {background};
@define-color window_fg_color {foreground};
@define-color headerbar_bg_color {raised};
@define-color headerbar_fg_color {foreground};
:root {{
  --window-bg-color: {background};
  --window-fg-color: {foreground};
  --headerbar-bg-color: {raised};
  --headerbar-fg-color: {foreground};
}}
{menu}"""
