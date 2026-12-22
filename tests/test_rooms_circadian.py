"""Room types from area names and the time-of-day light."""

from datetime import datetime, timezone

import pytest

from custom_components.glow_pilot import circadian
from custom_components.glow_pilot.rooms import room_type


@pytest.mark.parametrize(
    ("name", "kind"),
    [
        ("Gang", "hallway"), ("Gang stue", "hallway"), ("Kælder trappe", "hallway"), ("Entré", "hallway"),
        ("Flur", "hallway"), ("Hallway", "hallway"), ("Overloop", "hallway"),
        ("Badeværelse", "bathroom"), ("Stueetagen Badeværelse", "bathroom"), ("Badezimmer", "bathroom"),
        ("Gæstetoilet", "bathroom"), ("Badrum", "bathroom"), ("WC", "bathroom"), ("Badkamer", "bathroom"),
        ("Stue", "living"), ("Spisestue", "living"), ("Wohnzimmer", "living"), ("Vardagsrum", "living"),
        ("Woonkamer", "living"), ("Living room", "living"),
        ("Køkken", "kitchen"), ("Küche", "kitchen"), ("Kök", "kitchen"), ("Kjøkken", "kitchen"),
        ("Soveværelse", "bedroom"), ("Schlafzimmer", "bedroom"), ("Soverom", "bedroom"), ("Slaapkamer", "bedroom"),
        ("Børneværelse", "kids"), ("Kinderzimmer", "kids"), ("Barnerom", "kids"), ("Kids room", "kids"),
        ("Barnrum", "kids"),
        # People's names never make a kids room.
        ("Emma", "other"), ("Anna & Lily", "other"), ("Walk in", "other"), ("Bryggers", "other"),
        ("Kontor", "other"), ("Centre", "other"),
    ],
)
def test_room_type(name, kind):
    assert room_type(name) == kind


def _at(hour):
    return datetime(2026, 6, 1, hour, 0, tzinfo=timezone.utc)


def test_day_is_bright_and_neutral():
    t = circadian.target(_at(12), 40, "living")
    assert (t.brightness_pct, t.kelvin, t.phase) == (100, 4000, "day")


def test_evening_is_warm_and_dimmer():
    t = circadian.target(_at(20), -8, "living")
    assert (t.brightness_pct, t.kelvin, t.phase) == (70, 2500, "evening")
    assert circadian.target(_at(20), -8, "bedroom").brightness_pct == 60
    assert circadian.target(_at(20), -8, "hallway").brightness_pct == 40
    late = circadian.target(_at(22), -15, "living")  # an hour before the night: a little lower
    assert late.brightness_pct == round(70 * 0.85)
    mid = circadian.target(_at(18), 4.5, "living")
    assert 70 < mid.brightness_pct < 100 and 2500 < mid.kelvin < 4000


def test_night_light():
    for hour in (23, 2, 5):
        t = circadian.target(_at(hour), -20, "hallway")
        assert (t.brightness_pct, t.kelvin, t.phase) == (10, 2200, "night")
    assert circadian.target(_at(6), 5, "hallway").phase != "night"


def test_cap_and_payload_by_capability():
    t = circadian.target(_at(12), 40, "kitchen", max_pct=65)
    assert t.brightness_pct == 65
    warm = circadian.target(_at(23), -20, "hallway")
    ct = {"supported_color_modes": ["color_temp"], "min_color_temp_kelvin": 2700, "max_color_temp_kelvin": 6500}
    assert circadian.payload(warm, ct) == {"brightness_pct": 10, "color_temp_kelvin": 2700}
    assert circadian.payload(warm, {"supported_color_modes": ["brightness"]}) == {"brightness_pct": 10}
    assert circadian.payload(warm, {"supported_color_modes": ["onoff"]}) == {}
    rgb = circadian.payload(warm, {"supported_color_modes": ["hs"]})
    assert set(rgb) == {"brightness_pct", "hs_color"}
