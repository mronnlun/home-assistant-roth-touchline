"""Tests for the integration's translation files."""

import json
from pathlib import Path

INTEGRATION = Path(__file__).parent.parent / "custom_components" / "roth_touchline"


def test_strings_match_english_translation() -> None:
    """strings.json and translations/en.json must not drift apart.

    Home Assistant only loads translations/en.json for custom integrations;
    strings.json is kept as the conventional source file for tooling.
    """
    strings = json.loads((INTEGRATION / "strings.json").read_text(encoding="utf-8"))
    english = json.loads(
        (INTEGRATION / "translations" / "en.json").read_text(encoding="utf-8")
    )

    assert strings == english
