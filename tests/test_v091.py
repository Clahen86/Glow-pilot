"""Each room offers the moods that fit it: no Film or Dinner in a hallway, Film only with a TV, Christmas in December -
and the owner can still show or hide any of them per room."""

import pytest

from homeassistant.exceptions import ServiceValidationError

from custom_components.glow_pilot import moods
from custom_components.glow_pilot.const import BATHROOM, BEDROOM, HALLWAY, KITCHEN, LIVING, OTHER

from pytest_homeassistant_custom_component.common import async_mock_service

from .common import add, home, setup


def test_what_fits_a_room():
    assert moods.fits("night", HALLWAY, False, 1) and not moods.fits("film", HALLWAY, True, 1)
    assert not moods.fits("dinner", BATHROOM, False, 1)
    assert moods.fits("film", LIVING, True, 1) and not moods.fits("film", LIVING, False, 1)
    assert moods.fits("christmas", KITCHEN, False, 12) and not moods.fits("christmas", KITCHEN, False, 1)
    assert not moods.fits("christmas", BEDROOM, False, 12)
    assert moods.fits("dinner", OTHER, False, 1)  # a room of another kind gets them all


def _area(engine, name):
    return next(a.area_id for a in engine.light_areas.values() if a.name == name)


async def _engine(hass, tmp_path):
    home(hass)
    entry = await setup(hass, tmp_path)
    return entry.runtime_data


async def test_options_follow_the_room(hass, tmp_path, freezer):
    freezer.move_to("2026-12-13 19:00:00+00:00")
    e = await _engine(hass, tmp_path)
    hall, living, bed = _area(e, "Hallway"), _area(e, "Living room"), _area(e, "Bedroom")
    assert e.mood_options(hall) == ["none", "bright", "night", "auto"]
    assert "film" in e.mood_options(living) and "christmas" in e.mood_options(living)
    assert "film" not in e.mood_options(bed)  # no TV in the bedroom
    state = hass.states.get("select.glow_pilot_hallway_mood")
    assert state.attributes["options"] == ["none", "bright", "night", "auto"]
    freezer.move_to("2027-01-02 19:00:00+00:00")
    assert "christmas" not in e.mood_options(living)


async def test_a_tv_brings_film_along(hass, tmp_path, freezer):
    freezer.move_to("2026-12-13 19:00:00+00:00")
    e = await _engine(hass, tmp_path)
    bed = _area(e, "Bedroom")
    assert "film" not in e.mood_options(bed)
    add(hass, "media_player.bedroom_tv", "Bedroom", "off", device_class="tv")
    await hass.async_block_till_done()
    await e.async_refresh()
    assert "film" in e.mood_options(bed)


async def test_the_owner_shows_and_hides(hass, tmp_path, freezer):
    freezer.move_to("2026-12-13 19:00:00+00:00")
    e = await _engine(hass, tmp_path)
    hall = _area(e, "Hallway")
    await hass.services.async_call("glow_pilot", "set_mood_shown", {"area_id": hall, "mood": "cosy", "shown": True}, blocking=True)
    await hass.services.async_call("glow_pilot", "set_mood_shown", {"area_id": hall, "mood": "night", "shown": False}, blocking=True)
    assert e.mood_options(hall) == ["none", "cosy", "bright", "auto"]
    assert e.mood_shown[hall] == {"cosy": True, "night": False}
    # back to what fits by itself: the choice is forgotten, so it follows the room again
    await hass.services.async_call("glow_pilot", "set_mood_shown", {"area_id": hall, "mood": "night", "shown": True}, blocking=True)
    assert e.mood_shown[hall] == {"cosy": True}
    with pytest.raises(ServiceValidationError):
        await e.async_set_mood_shown(hall, "disco", True)
    # the mood a room is in stays among its options, also when it is hidden
    async_mock_service(hass, "light", "turn_on")
    e.apply_mood(hall, "cosy")
    await hass.async_block_till_done()
    await e.async_set_mood_shown(hall, "cosy", False)
    assert "cosy" in e.mood_options(hall)
