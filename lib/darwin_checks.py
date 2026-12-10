"""Check patched GNOME Shell extension code before it is installed.

Darwin Glass edits other people's extensions. Two of those edits once broke the
desktop at sign-in: one used GLib without importing it, another passed an option
GNOME Shell 50 had removed. GNOME Shell then crashed and turned every extension
off. These checks catch that kind of mistake while nothing has changed yet.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

# The chrome options every supported GNOME Shell accepts. GNOME Shell 50 removed
# affectsInputRegion and visibleInFullscreen and rejects them ("Unrecognized parameter").
COMMON_CHROME_OPTIONS = frozenset({"trackFullscreen", "affectsStruts"})
CHROME_CALL = re.compile(r"\badd(?:Top|Tracked)?Chrome\s*\(")
# GObject introspection namespaces extensions use as globals after importing them.
NAMESPACES = ("GLib", "Gio", "GObject", "St", "Clutter", "Meta", "Shell", "Pango",
              "Graphene", "Cogl", "Mtk", "Atk", "Soup", "Gdk", "Gtk", "Adw", "Cairo")
PARSE_ONLY = "import 'resource:///darwin-glass/parse-only';"


def strip_comments(text):
    """Blank out comments, keeping line numbers. Leaves 'resource:///' URLs alone."""
    text = re.sub(r"/\*.*?\*/", lambda match: re.sub(r"[^\n]", " ", match[0]), text, flags=re.S)
    return re.sub(r"(?m)(^|(?<=[\s;{}(),]))//.*$", "", text)


def accepted_chrome_options(run=subprocess.run):
    """The options this GNOME Shell's addChrome accepts, read from its own layout.js."""
    for library in sorted(Path("/usr/lib/gnome-shell").glob("libshell-*.so")):
        try:
            result = run(["gresource", "extract", str(library), "/org/gnome/shell/ui/layout.js"],
                         capture_output=True, text=True, timeout=10, check=False)
        except (OSError, subprocess.SubprocessError):
            continue
        block = re.search(r"const defaultParams = \{(.*?)\};", result.stdout or "", re.S)
        if block:
            return frozenset(re.findall(r"(\w+)\s*:", block[1]))
    return COMMON_CHROME_OPTIONS


def chrome_options(text):
    """(option, line) for every top-level key passed to an add*Chrome call."""
    found = []
    for call in CHROME_CALL.finditer(text):
        index = call.end()
        depth = 1  # inside the call's parentheses
        while index < len(text) and depth and text[index] != "{":
            depth += {"(": 1, ")": -1}.get(text[index], 0)
            index += 1
        if index >= len(text) or text[index] != "{" or depth != 1:
            continue  # no literal options object (a variable or nothing)
        start, depth = index, 0
        while index < len(text):
            char = text[index]
            if char in "({[":
                depth += 1
            elif char in ")}]":
                depth -= 1
                if depth == 0:
                    break
            elif depth == 1:
                key = re.match(r"(?<![\w$.])([A-Za-z_$][\w$]*)\s*:", text[index:])
                if key and (index == start + 1 or not re.match(r"[\w$]", text[index - 1])):
                    found.append((key[1], text.count("\n", 0, index) + 1))
                    index += len(key[1])
                    continue
            index += 1
    return found


def missing_namespaces(text):
    """(namespace, line) for GLib, St and the like used without being imported or declared."""
    problems = []
    for name in NAMESPACES:
        use = re.search(rf"(?<![\w$.'\"]){name}\.[A-Za-z_]", text)
        if not use:
            continue
        declared = (
            rf"\bimport\s+(?:\*\s+as\s+)?{name}\b",                  # import GLib from / import * as GLib
            rf"\bimport\s*\{{[^}}]*\b{name}\b[^}}]*\}}\s*from",       # import {GLib} from
            rf"\b(?:const|let|var)\s+{name}\b",                      # const GLib = ...
            rf"\b(?:const|let|var)\s*\{{[^}}]*\b{name}\b[^}}]*\}}\s*=",  # const {GLib} = imports.gi
            rf"\bfunction\b[^(]*\([^)]*\b{name}\b",                  # function (GLib) { ... }
            rf"\([^()]*\b{name}\b[^()]*\)\s*=>",                     # (Shell, file) => ...
            rf"(?<![\w$.]){name}\s*=>",                                # Shell => ...
        )
        if not any(re.search(pattern, text) for pattern in declared):
            problems.append((name, text.count("\n", 0, use.start()) + 1))
    return problems


def syntax_error(path, gjs="gjs", run=subprocess.run):
    """GJS's syntax error for this module, or None. The module is parsed, never run."""
    with tempfile.TemporaryDirectory(prefix="darwin-glass-parse-") as scratch:
        copy = Path(scratch) / path.name
        # An import that cannot resolve stops GJS after parsing and before running any code.
        # It shares line 1 so reported line numbers stay right.
        source = path.read_text(encoding="utf-8", errors="replace")
        if source.startswith("#!"):
            # A #! line must stay first, so the import goes at the start of line 2.
            first, _, rest = source.partition("\n")
            source = first + "\n" + PARSE_ONLY + rest
        else:
            source = PARSE_ONLY + source
        copy.write_text(source, encoding="utf-8")
        try:
            result = run([gjs, "-m", str(copy)], capture_output=True, text=True, timeout=20, check=False)
        except subprocess.TimeoutExpired:
            return "GJS did not finish parsing the file"
    output = (result.stderr or "") + (result.stdout or "")
    if "SyntaxError" in output:
        message = re.search(r"SyntaxError[^\n]*", output)
        line = re.search(r":(\d+):\d+", output)
        return (message[0] if message else "SyntaxError") + (f" (line {line[1]})" if line else "")
    return None


def check_extension(folder, accepted, gjs=None):
    """Problems in one extension folder, as human-readable strings."""
    problems = []
    for script in sorted(folder.rglob("*.js")):
        relative = script.relative_to(folder.parent)
        text = strip_comments(script.read_text(encoding="utf-8", errors="replace"))
        for option, line in chrome_options(text):
            if option not in accepted:
                problems.append(f"{relative}:{line}: uses the window option '{option}', "
                                "which this GNOME Shell does not accept")
        for name, line in missing_namespaces(text):
            problems.append(f"{relative}:{line}: uses {name} without importing it")
        if gjs and script.name != "prefs.js":
            error = syntax_error(script, gjs)
            if error:
                problems.append(f"{relative}: {error}")
    return problems


def check_extensions(folders, accepted=None, gjs=None):
    """Map each extension folder name to its problems. Folders without problems are left out."""
    accepted = accepted_chrome_options() if accepted is None else accepted
    gjs = shutil.which("gjs") if gjs is None else gjs or None
    results = {}
    for folder in folders:
        problems = check_extension(Path(folder), accepted, gjs)
        if problems:
            results[Path(folder).name] = problems
    return results
