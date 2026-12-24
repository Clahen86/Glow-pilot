"""Discovery, motion on/off, lux, manual holds, shadow vs control."""

from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.core import Context, HomeAssistant
from homeassistant.util import dt as dt_util

from .common import CT, DIM, home, setup

HALL = "switch.glow_pilot_hallway"


@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-06-01 12:00:00+00:00")
    home(hass)
    entry = await setup(hass, tmp_path)
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    return entry, calls


def decision(hass, area="hallway"):
    return hass.states.get(f"sensor.glow_pilot_{area}_last_decision")


async def motion(hass, eid="binary_sensor.hall_motion", state="on"):
    hass.states.async_set(eid, state)
    await hass.async_block_till_done()


async def control(hass, entity=HALL):
    await hass.services.async_call("switch", "turn_on", {"entity_id": entity}, blocking=True)


def later(hass, freezer, minutes):
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass, dt_util.utcnow())


def apply(hass, call, attrs):
    """What the real light would report after our call: same context."""
    for eid in call.data["entity_id"]:
        hass.states.async_set(eid, "on", attrs, context=call.context)


async def test_discovery(hass, gp):
    entry, _ = gp
    engine = entry.runtime_data
    areas = {a.name: a for a in engine.disc.areas.values()}
    assert areas["Hallway"].room == "hallway" and areas["Hallway"].lights == ["light.hall_1", "light.hall_2"]
    assert areas["Hallway"].caps["light.hall_1"] == ["brightness", "color_temp", "onoff"]
    assert areas["Hallway"].lux == ["sensor.hall_lux"]
    assert areas["Bathroom"].motion == ["binary_sensor.bath_motion", "binary_sensor.bath_motion_2"]
    assert areas["Living room"].media == ["media_player.tv"]
    status = hass.states.get("sensor.glow_pilot_status")
    assert status.state == "4"
    assert status.attributes["unassigned_lights"] == ["light.loose"]
    assert status.attributes["areas_without_motion"] == ["Living room"]
    assert hass.states.get(HALL).state == "off"  # shadow by default
    assert hass.states.get(HALL).attributes["timeout_min"] == 2


async def test_shadow_decides_but_does_not_act(hass, gp, freezer):
    _, calls = gp
    await motion(hass)
    d = decision(hass)
    assert d.state == "turn_on" and d.attributes["mode"] == "shadow"
    assert d.attributes["targets"] == ["light.hall_1", "light.hall_2"]
    # Daylight: full light by the sun, 5 lx of daylight against a 25 lx threshold takes a little off.
    assert d.attributes["brightness_pct"] == 90 and d.attributes["kelvin"] == 4000
    assert d.attributes["basis"] == "lux" and d.attributes["reason"] == "motion, day, 5 lx"
    # The old automation switches the light on: not a person, so no hold.
    hass.states.async_set("light.hall_1", "on", CT, context=Context(parent_id="old-automation"))
    await hass.async_block_till_done()
    assert decision(hass).state == "turn_on"
    await motion(hass, state="off")
    later(hass, freezer, 3)
    await hass.async_block_till_done()
    d = decision(hass)
    assert d.state == "turn_off" and d.attributes["targets"] == ["light.hall_1"]
    assert not calls["on"] and not calls["off"]


async def test_control_on_then_off_after_timeout(hass, gp, freezer):
    _, calls = gp
    await control(hass)
    await motion(hass)
    assert len(calls["on"]) == 2  # one call per payload
    data = {tuple(c.data["entity_id"]): c.data for c in calls["on"]}
    assert data[("light.hall_1",)]["color_temp_kelvin"] == 4000
    assert "color_temp_kelvin" not in data[("light.hall_2",)]
    apply(hass, calls["on"][0], CT)
    apply(hass, calls["on"][1], DIM)
    await hass.async_block_till_done()
    assert decision(hass).state == "turn_on"  # our own change is no manual hold
    await motion(hass, state="off")
    later(hass, freezer, 1)
    await hass.async_block_till_done()
    assert not calls["off"]
    later(hass, freezer, 1.5)
    await hass.async_block_till_done()
    assert calls["off"][0].data["entity_id"] == ["light.hall_1", "light.hall_2"]


async def test_motion_returns_cancels_timer(hass, gp, freezer):
    _, calls = gp
    await control(hass)
    await motion(hass)
    for c in calls["on"]:
        apply(hass, c, DIM)
    await motion(hass, state="off")
    later(hass, freezer, 1)
    await motion(hass)
    later(hass, freezer, 5)
    await hass.async_block_till_done()
    assert not calls["off"]


async def test_unavailable_sensor_never_counts_as_clear(hass, gp, freezer):
    _, calls = gp
    await control(hass, "switch.glow_pilot_bathroom")
    await motion(hass, "binary_sensor.bath_motion")
    apply(hass, calls["on"][0], CT)
    await motion(hass, "binary_sensor.bath_motion_2", "unavailable")
    await motion(hass, "binary_sensor.bath_motion", "off")
    later(hass, freezer, 30)
    await hass.async_block_till_done()
    assert not calls["off"]
    await motion(hass, "binary_sensor.bath_motion_2", "off")
    later(hass, freezer, 10.5)
    await hass.async_block_till_done()
    assert calls["off"][0].data["entity_id"] == ["light.bath"]


async def test_lux_gating_with_hysteresis(hass, gp, freezer):
    _, calls = gp
    await control(hass)
    hass.states.async_set("sensor.hall_lux", "200")
    await motion(hass)
    assert decision(hass).state == "skip" and "bright" in decision(hass).attributes["reason"]
    await motion(hass, state="off")
    hass.states.async_set("sensor.hall_lux", "28")  # just above 25: still counts as bright
    await motion(hass)
    assert decision(hass).state == "skip"
    await motion(hass, state="off")
    hass.states.async_set("sensor.hall_lux", "20")
    await motion(hass)
    assert decision(hass).state == "turn_on"
    # Back off again; a little above the threshold is still dark until clearly brighter.
    await motion(hass, state="off")
    hass.states.async_set("sensor.hall_lux", "28")
    await motion(hass)
    assert decision(hass).state == "turn_on"
    await motion(hass, state="off")
    hass.states.async_set("sensor.hall_lux", "40")
    await motion(hass)
    assert decision(hass).state == "skip"


async def test_manual_change_holds_light(hass, gp, freezer):
    entry, calls = gp
    await control(hass)
    await motion(hass)
    apply(hass, calls["on"][0], CT)
    apply(hass, calls["on"][1], DIM)
    freezer.tick(timedelta(seconds=10))
    # Someone dims hall_1 at the wall: no context of ours.
    hass.states.async_set("light.hall_1", "on", {**CT, "brightness": 40})
    await hass.async_block_till_done()
    assert decision(hass).state == "hold"
    assert "light.hall_1" in hass.states.get("sensor.glow_pilot_status").attributes["held_lights"]
    await motion(hass, state="off")
    later(hass, freezer, 3)
    await hass.async_block_till_done()
    # The hold keeps motion from changing hall_1, but an empty room still goes dark: both off.
    assert sorted(calls["off"][0].data["entity_id"]) == ["light.hall_1", "light.hall_2"]


async def test_manual_off_blocks_until_room_empty(hass, gp, freezer):
    _, calls = gp
    await control(hass, "switch.glow_pilot_bathroom")
    await motion(hass, "binary_sensor.bath_motion")
    apply(hass, calls["on"][0], CT)
    freezer.tick(timedelta(seconds=10))
    hass.states.async_set("light.bath", "off", CT)  # switched off by hand
    await hass.async_block_till_done()
    await motion(hass, "binary_sensor.bath_motion", "off")
    await motion(hass, "binary_sensor.bath_motion")
    d = decision(hass, "bathroom")
    assert d.state == "skip" and "by hand" in d.attributes["reason"]
    assert len(calls["on"]) == 1
    # A fresh cycle: everybody leaves, the timeout passes, someone comes back.
    await motion(hass, "binary_sensor.bath_motion", "off")
    later(hass, freezer, 11)
    await hass.async_block_till_done()
    await motion(hass, "binary_sensor.bath_motion")
    assert len(calls["on"]) == 2


async def test_bedroom_stays_dark_at_night(hass, gp, freezer):
    _, calls = gp
    await control(hass, "switch.glow_pilot_bedroom")
    freezer.move_to("2026-06-01 23:30:00+00:00")
    await motion(hass, "binary_sensor.bedroom_motion")
    assert decision(hass, "bedroom").state == "skip" and not calls["on"]


async def test_night_light_in_hallway(hass, gp, freezer):
    _, calls = gp
    await control(hass)
    freezer.move_to("2026-06-01 23:30:00+00:00")
    await motion(hass)
    data = {tuple(c.data["entity_id"]): c.data for c in calls["on"]}
    assert data[("light.hall_1",)] == {"entity_id": ["light.hall_1"], "brightness_pct": 10, "color_temp_kelvin": 2200}


async def test_control_survives_restart(hass, gp):
    entry, _ = gp
    await control(hass)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(HALL).state == "on"


async def test_new_area_gets_entities(hass, gp, freezer):
    from .common import add

    add(hass, "light.kitchen", "Kitchen", **DIM)
    later(hass, freezer, 0.1)
    await hass.async_block_till_done()
    assert hass.states.get("switch.glow_pilot_kitchen") is not None
    assert hass.states.get("switch.glow_pilot_kitchen").attributes["timeout_min"] == 10


async def test_light_group_is_skipped_but_placed(hass: HomeAssistant, tmp_path, freezer):
    from .common import add

    home(hass)
    add(hass, "light.hall_group", None, **DIM)
    hass.states.async_set("light.hall_group", "off", {**DIM, "entity_id": ["light.hall_1", "light.hall_2"]})
    entry = await setup(hass, tmp_path)
    engine = entry.runtime_data
    hall = next(a for a in engine.disc.areas.values() if a.name == "Hallway")
    assert "light.hall_group" not in hall.lights and "light.hall_group" not in engine.disc.unassigned_lights
    assert engine.disc.area_of["light.hall_group"] == hall.area_id
