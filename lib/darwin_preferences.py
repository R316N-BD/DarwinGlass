"""Journal-backed appearance controls shared by the installer and settings window."""

import ast
from dataclasses import dataclass
import json
import re
import subprocess

GG = "/org/gnome/shell/extensions/golden-gate-gnome/"
WIDGETS = "/org/gnome/shell/extensions/darwin-glass-widgets/"
TAHOE_DOCK = "/org/gnome/shell/extensions/darwin-glass-tahoe-dock/"
GLASS_OPACITY_KEYS = (TAHOE_DOCK + "dock-liquid-glass-alpha", GG + "dock-liquid-glass-alpha", GG + "topbar-opacity")
BLUR = "/org/gnome/shell/extensions/blur-my-shell/"
# Glass per surface. Each switch is one Blur My Shell component (or dock) that the installer records.
GLASS_SURFACES = {
    BLUR + "panel/blur": "Menu bar glass",
    BLUR + "popup/blur": "Menus and Quick Settings glass",
    BLUR + "applications/blur": "Window glass",
}
# The dock is one extension; both backends read the Tahoe schema's glass switch.
DOCK_GLASS = {"tahoe": TAHOE_DOCK + "blur-background", "golden-gate": TAHOE_DOCK + "blur-background"}
GLASS_SWITCH_KEYS = frozenset(GLASS_SURFACES) | frozenset(DOCK_GLASS.values())


@dataclass(frozen=True)
class Field:
    label: str
    kind: str
    minimum: float = 0
    maximum: float = 1
    step: float = 1

    def accepts(self, value):
        if self.kind == "switch":
            return type(value) is bool
        if self.kind == "color":
            return isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) is not None
        if self.kind == "integer":
            return type(value) is int and self.minimum <= value <= self.maximum
        return type(value) in (int, float) and self.minimum <= value <= self.maximum


FIELDS = {
    GG + "dock-liquid-glass-color": Field("Dock tint", "color"),
    GG + "dock-icon-size": Field("Dock icon size", "integer", 20, 96),
    TAHOE_DOCK + "dock-liquid-glass-alpha": Field("Dock opacity", "decimal", 0, 1, 0.01),
    GG + "dock-liquid-glass-alpha": Field("Dock opacity", "decimal", 0, 1, 0.01),
    GG + "dock-blur-sigma": Field("Dock blur", "integer", 0, 100),
    GG + "topbar-opacity": Field("Panel opacity", "decimal", 0, 1, 0.01),
    GG + "topbar-blur-sigma": Field("Panel blur", "integer", 0, 100),
    GG + "dock-launch-animation": Field("Animate app launches", "switch"),
    WIDGETS + "show-clock": Field("Clock", "switch"),
    WIDGETS + "show-calendar": Field("Calendar", "switch"),
    **{key: Field(label, "switch") for key, label in GLASS_SURFACES.items()},
    DOCK_GLASS["tahoe"]: Field("Dock glass", "switch"),
    DOCK_GLASS["golden-gate"]: Field("Dock glass", "switch"),
}


def decode(raw):
    if raw is None:
        return None
    if raw in ("true", "false"):
        return raw == "true"
    try:
        return ast.literal_eval(raw)
    except (SyntaxError, ValueError):
        return None


def recover(state, journal, read_key, write_key, save):
    """Undo only writes from a settings operation that never finished."""
    pending = state.get("pending_preferences")
    if not pending:
        return
    for key, entry in reversed(tuple(pending.items())):
        current = read_key(key)
        if current != entry["prior"] and decode(current) == entry["target"]:
            write_key(key, entry["prior"])
    del state["pending_preferences"]
    save(state, journal)


@dataclass
class Snapshot:
    owner: str
    current: dict
    raw: dict
    defaults: dict


class Preferences:
    def __init__(self, locked_journal, read_key, write_key, save, variant):
        self.locked_journal = locked_journal
        self.read_key = read_key
        self.write_key = write_key
        self.save = save
        self.variant = variant

    def _load(self, journal):
        if not journal.is_file():
            raise RuntimeError("Install Darwin Glass before opening its settings.")
        state = json.loads(journal.read_text())
        if state["phase"] != "installed":
            raise RuntimeError("Restore the interrupted installation before changing appearance.")
        recover(state, journal, self.read_key, self.write_key, self.save)
        return state

    def _snapshot(self, state):
        raw = {}
        current = {}
        defaults = {}
        for key, field in FIELDS.items():
            if state.get("dock") == "tahoe" and key.startswith(GG + "dock-"):
                continue
            if key in DOCK_GLASS.values() and DOCK_GLASS.get(state.get("dock")) != key:
                # Only the switch for the dock that is installed is shown.
                continue
            record = state["keys"].get(key)
            if record is None:
                continue
            value = self.read_key(key)
            default = decode(record.get("preset", record["applied"]))
            actual = decode(value)
            if not field.accepts(actual) or not field.accepts(default):
                # An externally reset or malformed setting isn't ours to overwrite.
                continue
            raw[key] = value
            current[key] = actual
            defaults[key] = default
        return Snapshot(state["owner"], current, raw, defaults)

    def load(self):
        with self.locked_journal() as journal:
            return self._snapshot(self._load(journal))

    def apply(self, snapshot, draft):
        changes = {}
        for key, value in draft.items():
            if key not in snapshot.current or not FIELDS[key].accepts(value):
                raise RuntimeError(f"Invalid appearance setting: {key}.")
            if value != snapshot.current[key]:
                changes[key] = value
        if not changes:
            return snapshot

        with self.locked_journal() as journal:
            state = self._load(journal)
            if state["owner"] != snapshot.owner:
                raise RuntimeError("Darwin Glass was reinstalled. Reload the settings and try again.")
            for key in changes:
                if self.read_key(key) != snapshot.raw[key]:
                    raise RuntimeError(f"{FIELDS[key].label} changed outside this window. Reload to see the latest value.")
            state["pending_preferences"] = {
                key: {"prior": snapshot.raw[key], "target": value}
                for key, value in changes.items()
            }
            self.save(state, journal)
            try:
                new_records = state["keys"].copy()
                for key, value in changes.items():
                    self.write_key(key, self.variant(value))
                    actual = self.read_key(key)
                    if decode(actual) != value:
                        raise RuntimeError(f"GNOME did not accept {FIELDS[key].label}.")
                    record = state["keys"][key].copy()
                    record.setdefault("preset", record["applied"])
                    record["applied"] = actual
                    new_records[key] = record

                # Keep the pre-install value so full removal still restores
                # the original desktop after appearance edits.
                committed = {key: value for key, value in state.items() if key != "pending_preferences"}
                committed["keys"] = new_records
                self.save(committed, journal)
            except (OSError, RuntimeError, subprocess.CalledProcessError, KeyboardInterrupt):
                recover(state, journal, self.read_key, self.write_key, self.save)
                raise
            return self._snapshot(committed)
