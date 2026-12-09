# Contributing to Darwin Glass

Thank you for your interest in improving Darwin Glass!

## Ways to contribute

- Report bugs or request features via GitHub Issues (use the templates).
- Improve documentation (README, previews/CAPTURE.md, troubleshooting).
- Test on different distros / GNOME versions and report results.
- Submit pull requests for fixes or enhancements.
- Share screenshots of your Darwin Glass desktop (see `previews/CAPTURE.md`).

## Development setup

1. Clone the repository.
2. Ensure you have a GNOME session (48–51) and the dependencies listed in the README.
3. Check that the Python files compile:
   ```sh
   python3 -m py_compile darwin-glass.py darwin-greeter.py darwin_extras.py
   ```
4. For manual testing, use the CLI in a disposable GNOME session or VM.

## Pull request guidelines

- Keep changes focused.
- Update the README if you change user-facing options or behavior.
- Preserve pinned upstream revisions unless you have a strong reason to bump them (and document it).
- Describe the motivation and testing done in the PR.

## Code style

The project is plain Python 3. Prefer clear, readable code. Existing modules (`darwin_*.py`) show the current structure.

## Licensing

By contributing, you agree that your contributions will be licensed under the same GPL-3.0 terms as the project.
