"""Tests for Roth Touchline XML parsing."""

import pytest

from custom_components.roth_touchline.xml_parser import (
    RothTouchlineParseError,
    RothTouchlineXMLParser,
    RothTouchlineZone,
)


@pytest.mark.parametrize(
    ("xml", "expected"),
    [
        (
            "<body><i><n>G0.RaumTemp</n><v>2150</v></i></body>",
            {"G0.RaumTemp": "2150"},
        ),
        (
            "<body><item><name>G0.RaumTemp</name><value>2150</value></item></body>",
            {"G0.RaumTemp": "2150"},
        ),
    ],
)
def test_parse_supported_xml_formats(xml: str, expected: dict[str, str]) -> None:
    """Both known tag formats are parsed."""
    assert RothTouchlineXMLParser.parse_values_response(xml) == expected


@pytest.mark.parametrize("xml", ["", "not XML", "<html><body>Error</body></html>"])
def test_reject_invalid_responses(xml: str) -> None:
    """Invalid or unrelated responses cannot become empty successful updates."""
    with pytest.raises(RothTouchlineParseError):
        RothTouchlineXMLParser.parse_values_response(xml)


def test_extract_all_zones_from_bulk_response() -> None:
    """All zones are extracted from one parsed response."""
    values = {
        "G0.RaumTemp": "2050",
        "G0.SollTemp": "2100",
        "G0.name": "Living room",
        "G1.RaumTemp": "1875",
        "G1.SollTemp": "1900",
        "G1.name": "Bedroom",
    }

    zones = RothTouchlineXMLParser.extract_all_zone_data(values, max_zones=2)

    assert zones == {
        "G0": RothTouchlineZone("G0", "Living room", 20.5, 21.0),
        "G1": RothTouchlineZone("G1", "Bedroom", 18.75, 19.0),
    }


def test_zones_without_values_are_skipped() -> None:
    """Only zones that report something are returned, up to max_zones."""
    values = {"G1.RaumTemp": "2000", "G3.RaumTemp": "2000"}

    zones = RothTouchlineXMLParser.extract_all_zone_data(values, max_zones=3)

    assert list(zones) == ["G1"]


def test_missing_name_and_invalid_temperature() -> None:
    """A zone without a name gets a default; a bad value becomes None."""
    values = {"G0.RaumTemp": "n/a", "G0.SollTemp": "2100", "G0.name": ""}

    zone = RothTouchlineXMLParser.extract_all_zone_data(values, max_zones=1)["G0"]

    assert zone == RothTouchlineZone("G0", "Zone G0", None, 21.0)


def test_request_round_trip() -> None:
    """The request body lists every zone item in the controller's format."""
    items = RothTouchlineXMLParser.get_zone_request_items(2)

    assert items == [
        "G0.RaumTemp",
        "G0.SollTemp",
        "G0.name",
        "G1.RaumTemp",
        "G1.SollTemp",
        "G1.name",
    ]
    assert RothTouchlineXMLParser.create_request_xml(items[:1]) == (
        "<body><item_list><i><n>G0.RaumTemp</n></i></item_list></body>"
    )
