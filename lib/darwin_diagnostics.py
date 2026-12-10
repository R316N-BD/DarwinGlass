"""Create a local, narrowly scoped GNOME troubleshooting report."""
import contextlib
from datetime import datetime, timezone
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile


EVENTS = {
    "Tahoe dock switched to backup": "Switching to the backup dock",
    "Tahoe dock animation error": "Tahoe dock animation failed",
    "Tahoe dock health check error": "Tahoe dock health check failed",
    "Golden Gate backup failed": "Golden Gate backup dock also failed",
    "Tahoe dock configuration error": "could not load Tahoe dock settings",
    "Spotlight or top-bar search error": "Topbar search failed",
    "Extension named in Shell error": (
        r"(?i)(?:error|exception|failed).*"
        r"(?:darwin-glass-tahoe-dock|darwin-glass-lock|golden-gate-gnome|spotlight@nin)"
    ),
}
EVENT_PATTERNS = {name: re.compile(pattern) for name, pattern in EVENTS.items()}


def capture(*args, cwd=None):
    try:
        call = subprocess.run(
            args, cwd=cwd, env={**os.environ, "LC_ALL": "C"},
            capture_output=True, text=True, errors="replace", timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    # journalctl uses status 1 when its filter finds no matches.
    if call.returncode != 0:
        if args[0] == "journalctl" and call.returncode == 1 and not call.stderr.strip():
            return ""
        return None
    return call.stdout.strip()


def extension_summary(uuid):
    info = capture("gnome-extensions", "info", uuid)
    if info is None:
        return "unavailable or not installed"
    state = re.search(r"(?m)^\s*State:\s*([A-Z_]+)\s*$", info)
    enabled = re.search(r"(?m)^\s*Enabled:\s*(Yes|No)\s*$", info)
    if state:
        return state[1] + (f" (enabled: {enabled[1].lower()})" if enabled else "")
    return "installed, state unavailable"


def greeter_summary():
    query = capture("update-alternatives", "--query", "gdm-theme.gresource") or ""
    active = re.search(r"(?m)^Value:\s*(.+)$", query)
    if active is None:
        return "unavailable"
    return "Darwin Glass" if "/darwin-glass/" in active[1] else "different theme"


def shell_events():
    query = "|".join(EVENTS.values())
    raw = capture("journalctl", "--user", "-b", "--no-pager", "--output=cat",
                  "--lines=80", "--grep", query)
    if raw is None:
        return ["Unavailable for this session."]
    events = [
        f"{name}: {sum(bool(pattern.search(line)) for line in raw.splitlines())}"
        for name, pattern in EVENT_PATTERNS.items() if pattern.search(raw)
    ]
    return events or ["No matching events in this boot."]


CRASH_LINE = re.compile(r"GNOME Shell crashed with signal (\d+)")
EXTENSION_IN_TRACE = re.compile(r"/gnome-shell/extensions/([^/\s]+)/")


def extensions_switched_off():
    """True when GNOME's master switch has every user extension turned off."""
    return capture("gsettings", "get", "org.gnome.shell", "disable-user-extensions") == "true"


def crash_marker():
    """GNOME Shell writes this file when it turns extensions off after crashing."""
    return Path(f"/run/user/{os.getuid()}/gnome-shell-disable-extensions").exists()


def shell_crashes(raw=None):
    """GNOME Shell crashes this boot: the signal and the extensions in each crash's stack trace."""
    if raw is None:
        raw = capture("journalctl", "--user", "-b", "--no-pager", "--output=cat", "_COMM=gnome-shell")
    crashes = []
    lines = (raw or "").splitlines()
    for index, line in enumerate(lines):
        crash = CRASH_LINE.search(line)
        if not crash:
            continue
        extensions = []
        for frame in lines[index + 1:index + 40]:
            if CRASH_LINE.search(frame):
                break
            for uuid in EXTENSION_IN_TRACE.findall(frame):
                if uuid not in extensions:
                    extensions.append(uuid)
        crashes.append({"signal": int(crash[1]), "extensions": extensions})
    return crashes


def crash_summary():
    """Plain-language lines about the extensions switch and any GNOME Shell crash this boot."""
    off = extensions_switched_off()
    crashes = shell_crashes()
    lines = []
    if off:
        cause = " after GNOME Shell crashed" if crashes or crash_marker() else ""
        lines.append(f"Extensions are turned off{cause}, so the Darwin Glass dock and top bar are not running.")
        lines.append("Turn them back on: gsettings set org.gnome.shell disable-user-extensions false")
    else:
        lines.append("Extensions are turned on.")
    for crash in crashes:
        named = ", ".join(crash["extensions"]) or "no extension named in the stack trace"
        lines.append(f"GNOME Shell crashed (signal {crash['signal']}): {named}")
    if not crashes:
        lines.append("No GNOME Shell crash this boot.")
    return lines


def icon_names(folders):
    """Every icon name available in these folders, as file names without extension."""
    names = set()
    for folder in folders:
        for _parent, _dirs, files in os.walk(folder):
            names.update(name.rsplit(".", 1)[0] for name in files
                         if name.endswith((".svg", ".png", ".xpm", ".svgz")))
    return names


def missing_launcher_icons(home=None, data_dirs=None):
    """Your own launchers whose icon no installed theme provides (shown as a 'missing' symbol)."""
    home = Path(home or Path.home())
    data_dirs = data_dirs if data_dirs is not None else [
        Path(path) for path in (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":") if path]
    launchers = home / ".local/share/applications"
    if not launchers.is_dir():
        return []
    available = None
    missing = []
    for launcher in sorted(launchers.glob("*.desktop")):
        try:
            text = launcher.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        icon = re.search(r"(?m)^Icon=(.+)$", text)
        if not icon or not icon[1].strip():
            continue
        icon = icon[1].strip()
        if icon.startswith("/"):
            found = Path(icon).is_file()
        else:
            if available is None:
                available = icon_names([home / ".local/share/icons", home / ".icons",
                                        *(folder / "icons" for folder in data_dirs),
                                        *(folder / "pixmaps" for folder in data_dirs)])
            found = icon in available
        if not found:
            missing.append(f"{launcher.name}: {icon}")
    return missing


def report(root, installation, wallpapers, extension_ids):
    distro = "unavailable"
    with contextlib.suppress(OSError):
        os_release = platform.freedesktop_os_release()
        distro = " ".join(os_release.get(key, "") for key in ("NAME", "VERSION_ID")).strip() or distro
    shell = capture("gnome-shell", "--version") or ""
    version = re.fullmatch(r"GNOME Shell ([0-9.]+)", shell)
    session = os.environ.get("XDG_SESSION_TYPE")
    checkout = capture("git", "rev-parse", "--show-toplevel", cwd=root)
    revision = capture("git", "rev-parse", "--short", "HEAD", cwd=root) if checkout == str(root) else None
    lines = [
        "Darwin Glass diagnostics",
        f"Created (UTC): {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"Distribution: {distro}",
        f"GNOME Shell: {version[1] if version else 'unavailable'}",
        f"Session: {session if session in ('wayland', 'x11') else 'unavailable'}",
        f"Git revision: {revision if revision and re.fullmatch('[0-9a-f]+', revision) else 'unavailable'}",
        "",
        "Installation",
        *(f"{key}: {value}" for key, value in installation.items()),
        "",
        "Shell extensions",
        *(f"{uuid}: {extension_summary(uuid)}" for uuid in extension_ids),
        "",
        "Wallpaper and sign-in",
        *(f"{key}: {value}" for key, value in wallpapers.items()),
        f"Ubuntu sign-in theme: {greeter_summary()}",
        "",
        "GNOME Shell crashes and the extensions switch",
        *crash_summary(),
        "",
        "Your launchers with missing icons (they show a 'missing' symbol in the dock and app grid)",
        *(missing_launcher_icons() or ["none"]),
        "",
        "Relevant GNOME events (counts from recent matching user-journal lines this boot)",
        *shell_events(),
    ]
    return "\n".join(lines) + "\n"


def save_report(content, output=None):
    if output is None:
        fd, name = tempfile.mkstemp(prefix="darwin-glass-diagnostics-", suffix=".txt", dir=Path.home())
        output = Path(name)
    else:
        output = output.expanduser().absolute()
        fd = os.open(output, os.O_EXCL | os.O_CREAT | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(content)
    return output
