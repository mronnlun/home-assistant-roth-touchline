# Notes for coding agents

Read [CONTRIBUTING.md](CONTRIBUTING.md) first; it describes the layout, checks
and release process. The essentials:

- Read-only Home Assistant custom integration for Roth Touchline controllers.
  Never add anything that writes to the controller.
- Python 3.14. Home Assistant version pinned in `requirements.txt` together with
  `pytest-homeassistant-custom-component` in `requirements-dev.txt`.
- Run black, isort, flake8, mypy, pylint (must stay 10.00/10) and pytest before
  opening a pull request. pytest does not run on Windows (`fcntl`); CI runs it.
- Use `probatio` for schemas, not voluptuous.
- `xml_parser.py` must not import Home Assistant (`tester.py` loads it directly).
- Keep `strings.json` identical to `translations/en.json`.
- Don't change entity unique ID or device identifier formats without a config
  entry migration.
- Pull request titles use Conventional Commits; every merge to `main` publishes
  a release, so a `feat:` title bumps the minor version.
- Update `README.md` when user-visible behaviour changes.
