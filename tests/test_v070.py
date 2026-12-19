"""0.7.0: the Automatic mood (follows the light outside), the night light's colour, and grey days a little brighter."""
from datetime import datetime

from custom_components.glow_pilot import circadian, moods
from homeassistant.components.light import ColorMode

from .test_v030 import SELECT, gp  # noqa: F401 - the fixture

COLOUR = {"supported_color_modes": [ColorMode.COLOR_TEMP, ColorMode.HS], "min_color_temp_kelvin": 2000, "max_color_temp_kelvin": 6500}
WHITE = {"supported_color_modes": [ColorMode.COLOR_TEMP], "min_color_temp_kelvin": 2200, "max_color_temp_kelvin": 6500}


def test_night_light_is_amber_by_default_red_or_warm_when_chosen():
    night = datetime(2026, 12, 19, 2, 0)
    t = circadian.target(night, -40, "living")
    assert t.basis == "night" and t.hs == circadian.NIGHT_COLOURS["amber"]
    assert circadian.payload(t, COLOUR)["hs_color"] == circadian.NIGHT_COLOURS["amber"]
    assert "hs_color" not in circadian.payload(t, WHITE) and circadian.payload(t, WHITE)["color_temp_kelvin"] == 2200
    assert circadian.target(night, -40, "living", night_colour="red").hs == circadian.NIGHT_COLOURS["red"]
    warm = circadian.target(night, -40, "living", night_colour="warm")
    assert warm.hs is None and "color_temp_kelvin" in circadian.payload(warm, COLOUR)


def test_a_grey_day_is_a_little_brighter_and_cooler():
    noon = datetime(2026, 12, 19, 12, 0)
    clear = circadian.target(noon, 12, "living", cloud=0)
    grey = circadian.target(noon, 12, "living", cloud=100)
    assert grey.brightness_pct > clear.brightness_pct and grey.kelvin > clear.kelvin and grey.basis == "weather"
    # A light sensor wins: the clouds aren't used then
    assert circadian.target(noon, 12, "living", lux=5, lux_below=50, cloud=100).basis == "lux"


async def test_automatic_is_a_mood_and_lights_the_room(hass, gp):  # noqa: F811
    entry, calls = gp
    assert "auto" in hass.states.get(SELECT).attributes["options"]
    await hass.services.async_call("glow_pilot", "set_mood", {"area_id": "living_room", "mood": "auto"}, blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get(SELECT).state == moods.AUTO
    assert {c.data["entity_id"][0] for c in calls["on"]} >= {"light.sofa"}


async def test_night_colour_is_set_and_kept(hass, gp):  # noqa: F811
    entry, _calls = gp
    await hass.services.async_call("glow_pilot", "set_night_colour", {"colour": "red"}, blocking=True)
    assert entry.runtime_data.night_colour == "red"
    import pytest
    with pytest.raises(Exception):
        await hass.services.async_call("glow_pilot", "set_night_colour", {"colour": "blue"}, blocking=True)
    assert entry.runtime_data.night_colour == "red"
