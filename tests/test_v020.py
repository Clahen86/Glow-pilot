"""0.2.0: lux-based brightness, lamp-lux learning, richer import, no power, living rooms, reason labels."""

import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.core import Context, HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import circadian

from .common import CT, DIM, add, home, setup

FIXTURES = Path(__file__).parent / "fixtures" / "config"
HALL = "switch.glow_pilot_hallway"
CT_FULL = {**CT, "brightness": 255, "color_temp_kelvin": 4000}


@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-06-01 12:00:00+00:00")
    home(hass)
    add(hass, "binary_sensor.living_motion", "Living room", device_class="motion")
    entry = await setup(hass, tmp_path)
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    return entry, calls


def decision(hass, area="hallway"):
    return hass.states.get(f"sensor.glow_pilot_{area}_last_decision")


async def setstate(hass, eid, state, attrs=None, context=None):
    hass.states.async_set(eid, state, attrs or {}, context=context)
    await hass.async_block_till_done()


async def later(hass, freezer, minutes):
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def control(hass, entity=HALL):
    await hass.services.async_call("switch", "turn_on", {"entity_id": entity}, blocking=True)


def apply(hass, call, attrs):
    for eid in call.data["entity_id"]:
        hass.states.async_set(eid, "on", attrs, context=call.context)


def apply_bath(hass, call):
    """The bath bulb reports what it was sent: full brightness, the sent colour temperature."""
    apply(hass, call, {**CT_FULL, "color_temp_kelvin": call.data.get("color_temp_kelvin", 2700)})


# ---------- 1. brightness from the room's lux sensor, locked while lit ----------

def test_lux_mapping_darker_is_brighter():
    # No light test: down to half the level at the threshold
    assert circadian.top_up(100, 0, None, 25) == 100
    assert circadian.top_up(100, 25, None, 25) == 50
    assert circadian.top_up(100, 40, None, 25) == 50
    # A light test: the lamps add 7 lx at full on this sensor. Only what the daylight doesn't give is added.
    curve = [(0.0, 0.0), (50.0, 3.0), (100.0, 7.0)]
    assert circadian.top_up(60, 0, curve, 25) == 60
    need = circadian.lamp_lux_at(60, curve) - 1.5
    assert circadian.top_up(60, 1.5, curve, 25) == round(circadian.lamp_pct_for(need, curve))
    assert circadian.top_up(60, 9, curve, 25) == 18  # daylight gives it all: a low floor
    # Only measured at 10 %: past it, in proportion
    assert circadian.lamp_lux_at(60, [(0.0, 0.0), (10.0, 0.7)]) == pytest.approx(4.2)
    at = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)
    t = circadian.target(at, 40, "hallway", lux=5, lux_below=25)
    assert (t.brightness_pct, t.kelvin, t.basis) == (90, 4000, "lux")
    night = circadian.target(datetime(2026, 6, 1, 23, 30, tzinfo=timezone.utc), -20, "hallway", lux=0, lux_below=25)
    assert (night.brightness_pct, night.basis) == (10, "night")


async def test_lux_sampled_only_with_lights_off(hass, gp, freezer):
    # 5 lx with everything off is remembered.
    await setstate(hass, "sensor.hall_lux", "4")
    # The old automation lights hall_1; its own light now floods the sensor.
    await setstate(hass, "light.hall_1", "on", CT_FULL, Context(parent_id="old"))
    await setstate(hass, "sensor.hall_lux", "300")
    await setstate(hass, "binary_sensor.hall_motion", "on")
    d = decision(hass)
    # Shadow: the light the old automation lit counts as off, so both are proposed.
    assert d.state == "turn_on" and d.attributes["targets"] == ["light.hall_1", "light.hall_2"]
    assert d.attributes["lux"] == 4 and d.attributes["brightness_pct"] == 92
    # Over 30 minutes later, with the light still on, the old reading is stale: back to the sun curve.
    await setstate(hass, "binary_sensor.hall_motion", "off")
    await later(hass, freezer, 31)
    await setstate(hass, "binary_sensor.hall_motion", "on")
    assert decision(hass).attributes["basis"] == "sun"


async def test_lights_on_keep_brightness_only_colour_drifts(hass, gp, freezer):
    _, calls = gp
    await control(hass)
    await setstate(hass, "binary_sensor.hall_motion", "on")
    apply(hass, calls["on"][0], CT_FULL)
    apply(hass, calls["on"][1], {**DIM, "brightness": 255})
    await hass.async_block_till_done()
    n = len(calls["on"])
    freezer.move_to("2026-06-01 21:00:00+00:00")  # evening: 2500 K wanted
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -10})
    await later(hass, freezer, 5)
    drift = calls["on"][n:]
    assert [c.data["entity_id"] for c in drift] == [["light.hall_1"]]  # the dimmable-only bulb has no colour
    assert drift[0].data["color_temp_kelvin"] == 3850 and "brightness_pct" not in drift[0].data
    # A light changed by hand is left alone.
    freezer.tick(timedelta(seconds=10))
    hass.states.async_set("light.hall_1", "on", {**CT_FULL, "brightness": 90})
    await hass.async_block_till_done()
    await later(hass, freezer, 5)
    assert len(calls["on"]) == n + 1


# ---------- 2. learning what the lights add to the lux reading ----------

async def test_lamp_lux_learned_then_daylight_switches_off(hass, gp, freezer):
    entry, calls = gp
    engine = entry.runtime_data
    await control(hass)
    await setstate(hass, "binary_sensor.hall_motion", "on")
    apply(hass, calls["on"][0], CT_FULL)
    apply(hass, calls["on"][1], {**DIM, "brightness": 255})
    await hass.async_block_till_done()
    await setstate(hass, "sensor.hall_lux", "105")  # 5 lx before, 105 with the lights
    await later(hass, freezer, 0.6)
    assert engine.lamp_lux[next(iter(engine._lux_areas["sensor.hall_lux"]))] == {"lux": 100.0, "samples": 1}
    assert hass.states.get(HALL).attributes["lamp_lux"] == 100.0
    # One sample is shown but not trusted: bright daylight switches nothing off yet.
    await setstate(hass, "sensor.hall_lux", "250")
    await later(hass, freezer, 11)
    assert not calls["off"]
    await setstate(hass, "sensor.hall_lux", "105")
    engine.lamp_lux[next(iter(engine._lux_areas["sensor.hall_lux"]))]["samples"] = 3
    # The sun comes in: 250 lx minus what the lamps add (≈120) is well above 25 lx.
    await setstate(hass, "sensor.hall_lux", "250")
    await later(hass, freezer, 5)
    assert not calls["off"]
    await later(hass, freezer, 5.5)
    assert calls["off"][0].data["entity_id"] == ["light.hall_1", "light.hall_2"]
    assert decision(hass).attributes["trigger"] == "daylight"


async def test_daylight_needs_to_last(hass, gp, freezer):
    entry, calls = gp
    entry.runtime_data.lamp_lux = {a: {"lux": 100.0, "samples": 3} for a in entry.runtime_data.light_areas}
    await control(hass)
    await setstate(hass, "binary_sensor.hall_motion", "on")
    apply(hass, calls["on"][0], CT_FULL)
    apply(hass, calls["on"][1], {**DIM, "brightness": 255})
    await setstate(hass, "sensor.hall_lux", "250")
    await later(hass, freezer, 5)
    await setstate(hass, "sensor.hall_lux", "140")  # a cloud: 140 − 120 = 20 lx of daylight is not enough
    await later(hass, freezer, 6)
    assert not calls["off"]


# ---------- 3. richer import: day/night level, warning dim, humidity, occupancy-off timeout ----------

async def _bath_home(hass, tmp_path, freezer, when="2026-06-01 12:00:00+00:00"):
    freezer.move_to(when)
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    add(hass, "light.ground_bath", "Ground bath", **CT_FULL)
    hass.states.async_set("light.ground_bath", "off", CT)
    add(hass, "binary_sensor.ground_bath_occupancy", "Ground bath", device_class="occupancy")
    add(hass, "sensor.ground_bath_humidity", "Ground bath", "75", device_class="humidity")
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 7})
    entry = await setup(hass, tmp_path)
    hass.config.config_dir = str(tmp_path)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    await control(hass, "switch.glow_pilot_ground_bath")
    return entry, calls


async def test_import_attributes_show_new_learning(hass: HomeAssistant, tmp_path, freezer):
    await _bath_home(hass, tmp_path, freezer)
    learned = hass.states.get("sensor.glow_pilot_import").attributes["areas"]["Ground bath"]
    assert learned["day_pct"] == 100 and learned["night_pct"] == 15 and learned["timeout_min"] == 5.0
    assert learned["warn_dim"] == {"brightness_pct": 1, "transition": 4}
    assert learned["humidity_hold"] == {"sensor.ground_bath_humidity": 60.0}
    assert learned["auto_on"] is True
    sw = hass.states.get("switch.glow_pilot_ground_bath").attributes
    # The night level is copied from the automation (the owner's way is the start)
    assert sw["timeout_min"] == 5.0 and sw["night_pct"] == 15 and sw["auto_on"] is True


async def test_learned_day_and_night_brightness(hass: HomeAssistant, tmp_path, freezer):
    _, calls = await _bath_home(hass, tmp_path, freezer)
    await setstate(hass, "binary_sensor.ground_bath_occupancy", "on")
    # The automation's own 100 % by day (copied), its 15 % at night
    assert calls["on"][0].data["brightness_pct"] == 100
    assert decision(hass, "ground_bath").attributes["reason"] == "motion, day"
    apply_bath(hass, calls["on"][0])
    await setstate(hass, "binary_sensor.ground_bath_occupancy", "off")
    await setstate(hass, "sensor.ground_bath_humidity", "40")
    await later(hass, freezer, 6)
    await later(hass, freezer, 0.5)
    assert calls["off"]
    freezer.move_to("2026-06-01 23:30:00+00:00")
    hass.states.async_set("light.ground_bath", "off", CT, context=calls["off"][0].context)
    await setstate(hass, "binary_sensor.ground_bath_occupancy", "on")
    assert calls["on"][-1].data["brightness_pct"] == 15


async def test_humidity_holds_then_warning_dim_then_off(hass: HomeAssistant, tmp_path, freezer):
    _, calls = await _bath_home(hass, tmp_path, freezer)
    await setstate(hass, "binary_sensor.ground_bath_occupancy", "on")
    apply_bath(hass, calls["on"][0])
    await setstate(hass, "binary_sensor.ground_bath_occupancy", "off")
    await later(hass, freezer, 5.1)
    d = decision(hass, "ground_bath")
    assert d.state == "hold" and "humidity 75" in d.attributes["reason"]
    await later(hass, freezer, 3)
    assert not calls["off"] and len(calls["on"]) == 1
    await setstate(hass, "sensor.ground_bath_humidity", "55")
    await later(hass, freezer, 1.1)
    warn = calls["on"][1].data
    assert warn["brightness_pct"] == 1 and warn["transition"] == 4
    assert not calls["off"]
    freezer.tick(timedelta(seconds=11))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert not calls["off"]  # the owner's own wait after the dim (30 s), not Glow Pilot's 10 s
    freezer.tick(timedelta(seconds=20))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert calls["off"][0].data["entity_id"] == ["light.ground_bath"]


async def test_motion_during_warning_restores(hass: HomeAssistant, tmp_path, freezer):
    _, calls = await _bath_home(hass, tmp_path, freezer)
    await setstate(hass, "sensor.ground_bath_humidity", "40")
    await setstate(hass, "binary_sensor.ground_bath_occupancy", "on")
    apply_bath(hass, calls["on"][0])
    await setstate(hass, "binary_sensor.ground_bath_occupancy", "off")
    await later(hass, freezer, 5.1)
    assert calls["on"][1].data["brightness_pct"] == 1
    await setstate(hass, "binary_sensor.ground_bath_occupancy", "on")
    assert calls["on"][2].data == {"entity_id": ["light.ground_bath"], "brightness": 255}
    await later(hass, freezer, 0.5)
    assert not calls["off"]


# ---------- 4. no power ----------

async def test_unavailable_lights_mean_no_power(hass, gp):
    _, calls = gp
    await control(hass)
    hass.states.async_set("light.hall_1", "unavailable", {})
    hass.states.async_set("light.hall_2", "unavailable", {})
    await setstate(hass, "binary_sensor.hall_motion", "on")
    d = decision(hass)
    assert d.state == "skip" and d.attributes["reason"] == "no power" and not calls["on"]


# ---------- 5. living rooms: no auto-on unless the owner had it ----------

async def test_living_room_no_auto_on_but_switches_off(hass, gp, freezer):
    _, calls = gp
    await control(hass, "switch.glow_pilot_living_room")
    assert hass.states.get("switch.glow_pilot_living_room").attributes["auto_on"] is False
    await setstate(hass, "binary_sensor.living_motion", "on")
    d = decision(hass, "living_room")
    assert d.state == "skip" and "doesn't switch it on" in d.attributes["reason"] and not calls["on"]
    # Someone switches the sofa light on; once the room has been empty for its time it goes off (hand hold or not).
    await setstate(hass, "light.sofa", "on", {**DIM, "brightness": 120})
    await setstate(hass, "binary_sensor.living_motion", "off")
    await later(hass, freezer, 19)
    assert not calls["off"]
    await later(hass, freezer, 2)
    assert calls["off"][0].data["entity_id"] == ["light.sofa"]


def test_auto_on_learned_from_owner_automations():
    from custom_components.glow_pilot import importer

    configs = importer.load_yaml_automations(str(FIXTURES))
    area_of = {"light.sofa": "living", "light.hall_1": "hall", "light.ground_bath": "bath"}.get
    res = importer.analyse(configs, area_of, str, importer.name_is_motion, importer.name_is_lux)
    assert res.areas["living"].auto_on is False  # the sofa automation only switches off
    assert res.areas["hall"].auto_on is True


# ---------- 6. reason labels ----------

@pytest.mark.parametrize(
    ("hm", "elevation", "label"),
    [
        ((14, 14), 7, "day"), ((12, 0), 40, "day"), ((16, 30), 2, "day"),
        ((17, 30), 5, "evening"), ((16, 30), -1, "evening"), ((22, 59), -20, "evening"),
        ((23, 0), -20, "night"), ((5, 59), -10, "night"), ((7, 0), -3, "morning"), ((7, 0), 2, "day"),
        ((14, 0), None, "day"), ((18, 0), None, "evening"),
    ],
)
def test_reason_labels(hm, elevation, label):
    at = datetime(2026, 12, 13, *hm, tzinfo=timezone.utc)
    assert circadian.phase(at, elevation) == label
    if label != "night":
        assert circadian.target(at, elevation, "bathroom").phase == label
