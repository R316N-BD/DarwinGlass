"""Keep tests away from the real installation in your home folder.

The installer's modules point constants such as PENDING, JOURNAL and the autostart
entries at your real home folder. A test that runs install or remove code with a
temporary record can still reach those paths: one did, and deleted the list of desktop
changes waiting for the next sign-in, so the desktop came back as plain Ubuntu.

guard() moves every such constant into a temporary folder for the whole test module.
Tests that need their own paths still patch them as before, on top of this.
"""
import shutil
import tempfile
from pathlib import Path
from unittest import mock

_patchers = []
_folders = []


def _home_paths(module, home):
    root = getattr(module, "ROOT", None)
    for name, value in vars(module).items():
        if not isinstance(value, Path) or value == root:
            continue
        if value == home or home in value.parents:
            yield name, value


def guard(*modules):
    home = Path.home()
    folder = Path(tempfile.mkdtemp(prefix="darwin-glass-test-home-"))
    _folders.append(folder)
    for module in modules:
        replacements = {name: folder / value.relative_to(home)
                        for name, value in _home_paths(module, home)}
        if replacements:
            patcher = mock.patch.multiple(module, **replacements)
            patcher.start()
            _patchers.append(patcher)


def release():
    while _patchers:
        _patchers.pop().stop()
    while _folders:
        shutil.rmtree(_folders.pop(), ignore_errors=True)
