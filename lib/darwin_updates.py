"""Check whether Darwin Glass has a newer version, and optionally check every day.

The check only reads from GitHub. It never changes your files or installation.
Applying an update is still your choice: run ./install.sh update.
"""

from pathlib import Path
import shutil
import subprocess

UNIT = "darwin-glass-update"
USER_UNITS = Path.home() / ".config" / "systemd" / "user"


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], text=True,
                            capture_output=True, check=False)
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def behind_count(root):
    """How many commits the upstream branch has that this copy does not have.

    Returns (count, upstream_name). Raises RuntimeError with a plain message on failure.
    """
    code, upstream, _ = git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if code != 0:
        raise RuntimeError("This copy is not tracking a remote branch. Run: git branch --set-upstream-to origin/main")
    code, _, error = git(root, "fetch", "--quiet")
    if code != 0:
        raise RuntimeError(f"Could not reach GitHub to check for updates: {error or 'fetch failed'}")
    code, count, error = git(root, "rev-list", "--count", f"HEAD..{upstream}")
    if code != 0:
        raise RuntimeError(f"Could not compare with {upstream}: {error}")
    return int(count), upstream


def check(root, notify=False):
    """Print the update status. Return 0 when up to date, 1 when an update is ready, 2 on error."""
    try:
        count, upstream = behind_count(root)
    except RuntimeError as error:
        print(f"Darwin Glass update check: {error}")
        return 2
    if count == 0:
        print("Darwin Glass is up to date.")
        return 0
    message = f"{count} new change{'s' if count != 1 else ''} on {upstream}. Run ./install.sh update to apply them."
    print(f"Darwin Glass update available: {message}")
    if notify and shutil.which("notify-send"):
        subprocess.run(["notify-send", "Darwin Glass update available", message], check=False)
    return 1


def unit_files(root, python):
    service = (
        "[Unit]\nDescription=Check for Darwin Glass updates (never installs them)\n\n"
        "[Service]\nType=oneshot\n"
        # The CLI returns 1 for an available update; that is a successful check.
        "SuccessExitStatus=1\n"
        f"WorkingDirectory={root}\n"
        f"ExecStart={python} {root / 'darwin-glass.py'} check-updates --notify\n"
    )
    timer = (
        "[Unit]\nDescription=Daily Darwin Glass update check\n\n"
        "[Timer]\nOnCalendar=daily\nPersistent=true\nRandomizedDelaySec=1h\n\n"
        "[Install]\nWantedBy=timers.target\n"
    )
    return {f"{UNIT}.service": service, f"{UNIT}.timer": timer}


def _systemctl(*args):
    if shutil.which("systemctl") is None:
        raise RuntimeError("systemd is not available, so automatic checks can't be scheduled.")
    result = subprocess.run(["systemctl", "--user", *args], text=True, capture_output=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"systemctl --user {' '.join(args)} failed")
    return result.stdout


def enable(root, python):
    USER_UNITS.mkdir(parents=True, exist_ok=True)
    for name, text in unit_files(root, python).items():
        (USER_UNITS / name).write_text(text, encoding="utf-8")
    _systemctl("daemon-reload")
    _systemctl("enable", "--now", f"{UNIT}.timer")
    print("Automatic update checks are on. Darwin Glass checks once a day and tells you when an update is ready. It never installs one by itself.")


def disable():
    if (USER_UNITS / f"{UNIT}.timer").exists():
        _systemctl("disable", "--now", f"{UNIT}.timer")
    for name in unit_files(Path("/"), "python3"):
        (USER_UNITS / name).unlink(missing_ok=True)
    _systemctl("daemon-reload")
    print("Automatic update checks are off.")


def status():
    timer = USER_UNITS / f"{UNIT}.timer"
    if not timer.exists():
        print("Automatic update checks: off")
        return 0
    state = subprocess.run(["systemctl", "--user", "is-enabled", f"{UNIT}.timer"],
                           text=True, capture_output=True, check=False).stdout.strip()
    print(f"Automatic update checks: {'on' if state == 'enabled' else 'off (' + (state or 'unknown') + ')'}")
    return 0
