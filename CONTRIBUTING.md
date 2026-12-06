# Contributing

Thanks for helping out. This document covers how the code is organised, how to
run the checks and how releases are made.

## Project layout

```
custom_components/roth_touchline/
  __init__.py       Config entry setup/unload, option handling, migrations, device removal
  config_flow.py    Setup, reconfigure and options flows
  coordinator.py    DataUpdateCoordinator: one poll per interval, per-zone "last seen"
  hub.py            HTTP client (uses Home Assistant's shared aiohttp session)
  xml_parser.py     Controller protocol: request XML, headers, response parsing,
                    RothTouchlineZone dataclass. No Home Assistant imports.
  sensor.py         Temperature and last-seen sensors, added per zone
  const.py          Constants and small helpers
  strings.json      Source strings (must equal translations/en.json)
  translations/     Strings Home Assistant actually loads for custom integrations
  brand/            Icons shown in Home Assistant and HACS
tests/              pytest suite using pytest-homeassistant-custom-component
scripts/            Release helpers used by GitHub Actions
tester.py           Standalone controller tester (see TESTER_README.md)
```

`xml_parser.py` must stay free of Home Assistant imports: `tester.py` loads it
directly so the tester runs with only `aiohttp` installed.

## Development setup

The tooling targets Python 3.14, the version Home Assistant runs on.

```bash
python3.14 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pre-commit install
```

`requirements.txt` pins the Home Assistant version the tests run against.
`pytest-homeassistant-custom-component` pins Home Assistant exactly, so bump both
together: pick the newest harness release and the Home Assistant version it
requires.

## Checks

CI runs all of these on every pull request:

```bash
black --check custom_components scripts tests tester.py
isort --check-only custom_components scripts tests tester.py
flake8 custom_components scripts tests tester.py
mypy custom_components/roth_touchline
pylint custom_components/roth_touchline scripts tests tester.py
pytest
```

CI also runs the HACS validation action and Hassfest. Hassfest additionally
runs weekly; GitHub turns scheduled workflows off after 60 days without
commits, so re-enable it in the Actions tab if it stops.

**Windows:** Home Assistant imports `fcntl`, so `pytest` only runs on Linux or
macOS. Use WSL, or rely on CI. The linters work on Windows; run them with
`PYTHONUTF8=1` so isort can read the emoji in `tester.py`.

## Writing code

- Validation schemas use `probatio`, which replaced voluptuous in Home
  Assistant 2026.9 (`import voluptuous` still works at runtime but doesn't
  type-check against Home Assistant).
- Keep `strings.json` and `translations/en.json` identical; a test enforces it.
  Custom integrations only load `translations/<language>.json`.
- Entity unique IDs are `<host>:<port>_<zone>_<sensor>` and device identifiers
  `<host>:<port>_<zone>`, where `<host>:<port>` is the config entry's unique ID.
  Changing this format orphans users' history: add a migration and bump
  `CONFIG_ENTRY_VERSION` in `const.py` if you must.
- Avoid state attributes that change on every poll. Each attribute change makes
  the recorder store a new state row.
- In tests, use `async_get_device_by_identifier` rather than the deprecated
  `async_get_device`, and make fixtures that set up the integration depend on
  `enable_custom_integrations`.

## Pull requests and releases

Pull request titles must follow
[Conventional Commits](https://www.conventionalcommits.org/); a workflow checks
this. Pull requests are squash-merged, so the title becomes the commit message.

Every merge into `main` triggers a release:

| Title | Release |
| --- | --- |
| `feat: …` | Minor (`1.2.0` → `1.3.0`) |
| `type!: …` or a `BREAKING CHANGE:` footer in the description | Major |
| anything else (`fix:`, `docs:`, `build:`, `ci:`, …) | Patch |

The release workflow bumps `version` in `manifest.json`, commits it as
`chore(release): vX.Y.Z [skip ci]`, tags it, builds `roth_touchline.zip` with
`scripts/build_release_archive.py` and publishes a GitHub release with generated
notes. HACS installs from that zip.

The minimum Home Assistant version for HACS users is `homeassistant` in
`hacs.json`. Raise it when the integration starts relying on newer APIs.
