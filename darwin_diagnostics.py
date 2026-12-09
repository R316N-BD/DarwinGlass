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
