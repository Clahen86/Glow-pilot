"""0.2.1: auto-on per light, and shadow mode compares its proposal with what really happened."""

from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.core import Context, HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import importer

from .common import CT, DIM, add, home, setup

LIVING_AUTOMATION = """
- id: stue_bordlampe
  alias: "Stue - Bordlampe ved bevægelse"
  triggers:
    - trigger: state
      entity_id: binary_sensor.living_motion
      to: "on"
      id: motion
    - trigger: state
      entity_id: binary_sensor.living_motion
      to: "off"
      id: empty
  actions:
    - choose:
        - conditions:
            - condition: trigger
              id: motion
          sequence:
            - action: light.turn_on
              target:
                entity_id: light.bordlampe
              data:
                brightness_pct: 30
        - conditions:
            - condition: trigger
              id: empty
          sequence:
            - action: light.turn_off
              target:
                entity_id: [light.bordlampe, light.sofa]
- id: gang
  alias: "Gang - kun loftlampen"
  triggers:
    - trigger: state
      entity_id: binary_sensor.hall_motion
      to: "on"
  actions:
    - action: light.turn_on
      target:
        entity_id: light.hall_group
"""


def decision(hass, area="hallway"):
    return hass.states.get(f"sensor.glow_pilot_{area}_last_decision")


async def setstate(hass, eid, state, attrs=None, context=None):
    hass.states.async_set(eid, state, attrs or {}, context=context)
    await hass.async_block_till_done()


async def later(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def control(hass, entity):
    await hass.services.async_call("switch", "turn_on", {"entity_id": entity}, blocking=True)


# ---------- 1. auto-on per light ----------

def _rules(text):
    import yaml

    return importer.analyse(yaml.safe_load(text), {"light.bordlampe": "living", "light.sofa": "living",
                                                   "light.hall_group": "hall"}.get,
                            str, importer.name_is_motion, importer.name_is_lux)


def test_importer_records_lights_switched_on_by_motion():
    res = _rules(LIVING_AUTOMATION)
    living = res.areas["living"]
    assert living.auto_on is True and living.auto_on_lights == {"light.bordlampe"} and not living.auto_on_all
    assert res.automations["Stue - Bordlampe ved bevægelse"]["living"]["auto_on_lights"] == ["light.bordlampe"]
    assert res.areas["hall"].auto_on_lights == {"light.hall_group"}
    # A motion automation that only switches a light off doesn't make it auto-on.
    off_only = LIVING_AUTOMATION.replace("entity_id: light.bordlampe\n              data:\n"
                                         "                brightness_pct: 30", "entity_id: light.bordlampe")
    off_only = off_only.replace("action: light.turn_on\n              target:\n                entity_id: light.bordlampe",
                                "action: light.turn_off\n              target:\n                entity_id: light.bordlampe")
    assert _rules(off_only).areas["living"].auto_on is False


def test_area_target_means_every_light():
    text = """
- alias: area
  triggers: [{trigger: state, entity_id: binary_sensor.living_motion, to: "on"}]
  actions: [{action: light.turn_on, target: {area_id: living}}]
"""
    living = _rules(text).areas["living"]
    assert living.auto_on and living.auto_on_all and "auto_on_lights" not in living.as_dict()


@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-12-13 20:00:00+00:00")  # evening, dark
    (tmp_path / "automations.yaml").write_text(LIVING_AUTOMATION, encoding="utf-8")
    home(hass)
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -20})
    add(hass, "binary_sensor.living_motion", "Living room", device_class="motion")
    add(hass, "light.bordlampe", "Living room", **CT)
    add(hass, "light.hall_group", None)
    hass.states.async_set("light.hall_group", "off", {"entity_id": ["light.hall_1"]})
    hass.states.async_set("light.sofa", "on", {**DIM, "brightness": 200})  # on before Glow Pilot started
    entry = await setup(hass, tmp_path)
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    return entry, calls


async def test_living_room_switches_on_only_the_owners_lamp(hass, gp, freezer):
    _, calls = gp
    sw = hass.states.get("switch.glow_pilot_living_room").attributes
    assert sw["auto_on"] is True and sw["auto_on_lights"] == ["light.bordlampe"]
    await control(hass, "switch.glow_pilot_living_room")
    await setstate(hass, "binary_sensor.living_motion", "on")
    assert [c.data["entity_id"] for c in calls["on"]] == [["light.bordlampe"]]
    assert decision(hass, "living_room").attributes["targets"] == ["light.bordlampe"]
    hass.states.async_set("light.bordlampe", "on", {**CT, "brightness": 77, "color_temp_kelvin": 2500},
                          context=calls["on"][0].context)
    await setstate(hass, "binary_sensor.living_motion", "off")
    await later(hass, freezer, 21 * 60)
    # The sofa light is kept on by motion and goes off with the room, but is never switched on.
    assert calls["off"][0].data["entity_id"] == ["light.bordlampe", "light.sofa"]


async def test_other_rooms_use_the_owners_subset(hass, gp):
    _, calls = gp
    assert hass.states.get("switch.glow_pilot_hallway").attributes["auto_on_lights"] == ["light.hall_1"]
    assert hass.states.get("switch.glow_pilot_bathroom").attributes["auto_on_lights"] == ["light.bath"]
    await control(hass, "switch.glow_pilot_hallway")
    await setstate(hass, "binary_sensor.hall_motion", "on")
    assert [c.data["entity_id"] for c in calls["on"]] == [["light.hall_1"]]


# ---------- 2. shadow comparison ----------

@pytest.fixture
async def shadow(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-06-01 12:00:00+00:00")
    home(hass)
    entry = await setup(hass, tmp_path)
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    return entry, calls


AUTO = Context(parent_id="owner_automation")


async def test_shadow_compares_with_the_owners_automation(hass, shadow, freezer):
    _, calls = shadow
    await setstate(hass, "binary_sensor.hall_motion", "on")
    # The owner's automation answers the same motion.
    await setstate(hass, "light.hall_1", "on", {**CT, "brightness": 255, "color_temp_kelvin": 3000}, AUTO)
    await setstate(hass, "light.hall_2", "on", {**DIM, "brightness": 255}, AUTO)
    d = decision(hass)
    assert "compare" not in d.attributes
    await later(hass, freezer, 5)
    d = decision(hass)
    pct = d.attributes["brightness_pct"]
    assert d.state == "turn_on" and d.attributes["proposed_brightness_pct"] == pct
    assert d.attributes["proposed_kelvin"] == 4000
    assert d.attributes["actual_brightness_pct"] == 100 and d.attributes["actual_kelvin"] == 3000
    assert d.attributes["actual_by"] == "automation"
    assert d.attributes["compare"] == f"automation: 100 %, 3000 K · Glow Pilot: {pct} %, 4000 K"
    assert [{k: v for k, v in c.items() if k != "fp"} for c in d.attributes["comparisons"]] == [{
        "time": d.attributes["time"], "trigger": "binary_sensor.hall_motion", "proposed": "turn_on", "pct": pct, "k": 4000,
        "actual_by": "automation", "actual_pct": 100, "actual_k": 3000}]
    assert not calls["on"]


async def test_shadow_proposes_even_when_the_automation_was_first(hass, shadow, freezer):
    await setstate(hass, "light.hall_1", "on", {**CT, "brightness": 128, "color_temp_kelvin": 2700}, AUTO)
    await setstate(hass, "light.hall_2", "on", {**DIM, "brightness": 128}, AUTO)
    await later(hass, freezer, 1)
    await setstate(hass, "binary_sensor.hall_motion", "on")
    d = decision(hass)
    assert d.state == "turn_on" and d.attributes["targets"] == ["light.hall_1", "light.hall_2"]
    await later(hass, freezer, 5)
    d = decision(hass)
    assert d.attributes["actual_by"] == "already on" and d.attributes["actual_brightness_pct"] == 50


async def test_shadow_nothing_happened_and_history_is_capped(hass, shadow, freezer):
    for _ in range(25):
        await setstate(hass, "binary_sensor.hall_motion", "on")
        await later(hass, freezer, 6)
        await setstate(hass, "binary_sensor.hall_motion", "off")
    d = decision(hass)
    assert d.attributes["actual_by"] == "none" and d.attributes["actual_brightness_pct"] is None
    assert d.attributes["compare"].startswith("none: off · Glow Pilot: ")
    assert len(d.attributes["comparisons"]) == 20


async def test_shadow_skip_is_compared_too(hass, shadow, freezer):
    add(hass, "binary_sensor.living_motion", "Living room", device_class="motion")
    await shadow[0].runtime_data.async_refresh()
    await setstate(hass, "binary_sensor.living_motion", "on")
    await setstate(hass, "light.sofa", "on", {**DIM, "brightness": 255}, AUTO)
    await later(hass, freezer, 5)
    d = decision(hass, "living_room")
    assert d.state == "skip" and d.attributes["compare"] == "automation: 100 % · Glow Pilot: off"


async def test_control_mode_still_skips_already_on(hass, shadow, freezer):
    entry, calls = shadow
    await control(hass, "switch.glow_pilot_hallway")
    await setstate(hass, "light.hall_1", "on", {**CT, "brightness": 255}, AUTO)
    await setstate(hass, "light.hall_2", "on", {**DIM, "brightness": 255}, AUTO)
    await later(hass, freezer, 31 * 60)  # past the hand hold the control-mode change set
    await setstate(hass, "binary_sensor.hall_motion", "on")
    await later(hass, freezer, 5)
    d = decision(hass)
    assert d.state == "skip" and d.attributes["reason"] == "already on" and "compare" not in d.attributes
    assert not entry.runtime_data.comparisons and not calls["on"]


def test_not_night_is_not_a_night_branch() -> None:
    from custom_components.glow_pilot.importer import _night_condition
    night = [{"condition": "time", "after": "23:00:00", "before": "06:00:00"}]
    assert _night_condition(night)
    assert not _night_condition([{"condition": "not", "conditions": night}])
