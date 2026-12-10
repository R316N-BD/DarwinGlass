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
3. Run the tests. They never touch your real installation, and `gjs` (optional) adds the extension syntax checks:
   ```sh
   python3 -m unittest tests/test_*.py
   ```
4. For manual testing, use `python3 darwin-glass.py install --full --dry-run` to see what would change, then a disposable GNOME session or VM.

## Pull request guidelines

- Keep changes focused.
- Update the README and CHANGELOG if you change user-facing options or behaviour.
- Add or update tests; GitHub runs them on every pull request.
- Preserve pinned upstream revisions unless you have a strong reason to bump them (and document it).
- Describe the motivation and testing done in the PR.

## Code style

The project is plain Python 3. Prefer clear, readable code. The commands live in `darwin-glass.py`; the modules it uses are in `lib/`. Changes to bundled extensions are made at install time with `replace_once`, so the pinned upstream copies in `vendor/` stay untouched.

## Licensing

By contributing, you agree that your contributions will be licensed under the same GPL-3.0 terms as the project.
