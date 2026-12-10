"""Ubuntu package setup and the privileged GDM step for the Full preset."""

from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
UBUNTU_PACKAGES = (
    "git", "bash", "tar", "xz-utils", "dconf-cli", "libglib2.0-bin",
    "libglib2.0-dev-bin", "gtk-update-icon-cache", "python3-gi",
    "python3-gi-cairo", "gir1.2-gtk-4.0", "fontconfig",
)
GTK2_PACKAGES = ("gnome-themes-extra", "gtk2-engines-murrine", "gtk2-engines-pixbuf")
KVANTUM_PACKAGES = ("qt-style-kvantum", "qt6-style-kvantum", "qt5-style-kvantum")


def is_ubuntu():
    try:
        return platform.freedesktop_os_release().get("ID") == "ubuntu"
    except OSError:
        return False


def sudo(*args):
    if not shutil.which("sudo"):
        raise RuntimeError("Install sudo or use --no-system for a user-only installation.")
    subprocess.run(("sudo", "--", *args), check=True)


def installed_packages(run):
    result = run("dpkg-query", "-W", "-f=${binary:Package}\t${db:Status-Status}\n", capture=True)
    return {line.split("\t", 1)[0].split(":", 1)[0]
            for line in result.splitlines() if line.endswith("\tinstalled")}


def package_plan(args, shell, run):
    packages = list(UBUNTU_PACKAGES)
    if args.app_theme == "tahoe":
        packages.extend(GTK2_PACKAGES)
    if args.flatpak_gtk:
        packages.append("flatpak")
    if args.shell_theme and shell in {"48", "49"}:
        packages.append("gnome-shell-extension-user-theme")
    installed = installed_packages(run)
    missing = [package for package in packages if package not in installed]
    needs_kvantum = args.qt_theme and not shutil.which("kvantummanager")
    return missing, needs_kvantum


def install_packages(packages, needs_kvantum):
    if not (packages or needs_kvantum):
        return
    print("Preparing Ubuntu packages for Darwin Glass.", flush=True)
    sudo("/usr/bin/apt-get", "update")
    if needs_kvantum:
        available = []
        for index, candidate in enumerate(KVANTUM_PACKAGES):
            result = subprocess.run(("/usr/bin/apt-cache", "show", "--no-all-versions", candidate),
                                    capture_output=True, text=True)
            if result.returncode == 0 and result.stdout.startswith("Package: "):
                available.append(candidate)
                if index == 0:
                    break
        if not available:
            raise RuntimeError("Kvantum is unavailable from the configured APT sources. Enable Ubuntu Universe or use --no-qt-theme.")
        packages = [*packages, *available]
    print("Installing Ubuntu packages: " + ", ".join(packages), flush=True)
    sudo("/usr/bin/apt-get", "install", "--yes", "--no-remove", *packages)


def greeter_status(run, owner=None):
    args = ("--owner", owner) if owner else ()
    return run(sys.executable, "-I", ROOT / "system" / "darwin-greeter.py", "probe", *args, capture=True).strip()


def change_greeter(action, owner, *, palette=None):
    palette_args = ("--palette", palette) if palette else ()
    sudo("/usr/bin/python3", "-I", ROOT / "system" / "darwin-greeter.py", action, "--owner", owner, *palette_args)
