"""0.13.0: light-control blueprints (a remote that drives exactly its light, read from the blueprint as written -
also as Home Assistant 2026.11+ keeps it), switches switched together with the lights taken as lamps, and in rooms
where motion only switches the lights off the turn-off is compared, so they can become ready to take over."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
import yaml
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from homeassistant.core import Context
from homeassistant.helpers import area_registry as ar, device_registry as dr
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import importer, learn, panel
from custom_components.glow_pilot.const import DOMAIN, OFF_AGREE_MIN
from custom_components.glow_pilot.takeover import ready_agreement, usable

from .common import CT, DIM, add, setup

RODRET = "damru/ikea-rodret_E2201_ZHA-Z2M_control-light.yaml"
REMOTE = {"id": "r1", "alias": "Anna loft knap", "use_blueprint": {"path": RODRET, "input": {
    "remote_name": "Kontakt Anna", "base_topic": "zigbee2mqtt_sensor", "light": "light.loft"}}}
# The same automation as Home Assistant loads it: the blueprint filled in (no motion, a templated topic)
REMOTE_FILLED = {"id": "r1", "alias": "Anna loft knap",
                 "triggers": [{"trigger": "event", "event_type": "zha_event"},
                              {"trigger": "mqtt", "topic": "{{ z2m_base_topic }}/{{ z2m_controller }}/action"}],
                 "actions": [{"choose": [{"conditions": [{"condition": "template", "value_template": "{{ x }}"}],
                                          "sequence": [{"action": "light.turn_on",
                                                        "target": {"entity_id": "{{ light }}"}}]}]}]}
# A blueprint that isn't a remote: a wake-up light by time
WAKE = {"id": "w1", "alias": "Cy vækkelys", "use_blueprint": {"path": "someone/wake_up_light.yaml", "input": {
    "light_entity": "light.cy", "time": "07:00:00"}}}
WAKE_FILLED = {"id": "w1", "alias": "Cy vækkelys", "triggers": [{"trigger": "time", "at": "07:00:00"}],
               "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.cy"},
                            "data": {"brightness_pct": 50}}]}

# Bo's room: the lamp and the LED strip on a plug come on and go off together
BO = {"id": "bo", "alias": "Bo lys ved bevægelse",
      "triggers": [{"trigger": "state", "entity_id": "binary_sensor.bo_presence", "to": "on", "id": "on"},
                   {"trigger": "state", "entity_id": "binary_sensor.bo_presence", "to": "off", "id": "off",
                    "for": {"minutes": 5}}],
      "actions": [{"choose": [
          {"conditions": [{"condition": "trigger", "id": "on"}], "sequence": [
              {"action": "input_datetime.set_datetime", "target": {"entity_id": "input_datetime.bo_sidst"},
               "data": {"datetime": "{{ now() }}"}},
              {"action": "light.turn_on", "target": {"entity_id": "light.bo"}, "data": {"brightness_pct": 40}},
              {"action": "switch.turn_on", "target": {"entity_id": "switch.bo_led"}}]},
          {"conditions": [{"condition": "trigger", "id": "off"}], "sequence": [
              {"action": "light.turn_off", "target": {"entity_id": "light.bo"}},
              {"action": "switch.turn_off", "target": {"entity_id": "switch.bo_led"}}]}]}]}
# One call for both
REX = {"id": "rex", "alias": "Rex gang", "triggers": [
    {"trigger": "state", "entity_id": "binary_sensor.rex_motion", "to": "on"}],
       "actions": [{"action": "homeassistant.turn_on",
                    "target": {"entity_id": ["light.rex", "switch.rex_lyskaede"]}}]}
# A machine's plug switched in a motion automation: never a lamp
DRYER = {"id": "dry", "alias": "Cy bryggers", "triggers": [
    {"trigger": "state", "entity_id": "binary_sensor.cy_motion", "to": "on"}],
         "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.cy"}},
                     {"action": "switch.turn_on", "target": {"entity_id": "switch.cy_torretumbler"}}]}
# Anna's dining room: lights on by hand, off 10 min after the presence ends
DINING = {"id": "sp", "alias": "Anna spisestue sluk",
          "triggers": [{"trigger": "state", "entity_id": "binary_sensor.spisestue_presence", "to": "off",
                        "for": {"minutes": 10}}],
          "actions": [{"action": "light.turn_off", "target": {"entity_id": "light.spisestue"}}]}


def _area(e):
    for key, area in (("loft", "stue"), ("bo", "bo"), ("rex", "rex"), ("cy", "cy"), ("spisestue", "spisestue")):
        if key in e:
            return area
    return None


def _analyse(configs):
    return importer.analyse(configs, _area, lambda a: a, importer.name_is_motion, importer.name_is_lux)


# ---------- 1. light-control blueprints ----------

def test_blueprint_inputs_as_home_assistant_keeps_them_now():
    new = SimpleNamespace(raw_config=REMOTE_FILLED, raw_blueprint_inputs=REMOTE, entity_id="automation.a")
    old = SimpleNamespace(raw_config=WAKE_FILLED, _blueprint_inputs=WAKE, entity_id="automation.b")
    plain = SimpleNamespace(raw_config=DINING, raw_blueprint_inputs=None, entity_id="automation.c")
    hass = SimpleNamespace(data={"automation": SimpleNamespace(entities=[new, old, plain])})
    assert importer.blueprint_inputs(new) is REMOTE and importer.blueprint_inputs(old) is WAKE
    assert importer.blueprint_inputs(plain) is None
    # the remote as written for the buttons; the wake-up light isn't a remote: filled in, as before
    assert importer.loaded_automations(hass, blueprints=True) == [REMOTE, WAKE_FILLED, DINING]
    assert importer.blueprint_paths(hass) == {"Anna loft knap": RODRET, "Cy vækkelys": "someone/wake_up_light.yaml"}


def test_blueprint_lights_from_the_usual_inputs():
    assert learn.blueprint_lights({"light": "light.loft"}) == ["light.loft"]
    assert learn.blueprint_lights({"light_entity": ["light.a", "light.b"]}) == ["light.a", "light.b"]
    assert learn.blueprint_lights({"target_light": {"entity_id": "light.c"}}) == ["light.c"]
    assert learn.blueprint_lights({"lights": "switch.anna_led"}) == ["switch.anna_led"]  # a lamp on a plug
    assert learn.blueprint_lights({"entity": "switch.fan", "remote_name": "x"}) == []  # not a light
    res = learn.learn([{**REMOTE, "use_blueprint": {"path": "x.yaml", "input": {
        "remote_name": "Kontakt Bo", "target_light": {"entity_id": ["light.bo"]}}}}])
    assert res.buttons[("z2m:Kontakt Bo", None)].lights == {"light.bo"}


# ---------- 2. switches switched with the lights ----------

def test_switch_switched_with_the_lights_is_a_lamp():
    res = _analyse([BO, REX, DRYER])
    bo = res.areas["bo"]
    assert bo.switch_lamps == {"switch.bo_led"}
    assert bo.auto_on_lights == {"light.bo", "switch.bo_led"}
    assert bo.light_timeout == {"light.bo": 5.0, "switch.bo_led": 5.0}
    assert "switch.bo_led" not in bo.light_pct  # on/off only
    assert "Bo lys ved bevægelse" not in res.gaps
    assert res.areas["rex"].auto_on_lights == {"light.rex", "switch.rex_lyskaede"}
    # the dryer's plug stays the owner's
    assert res.areas["cy"].switch_lamps == set()
    assert res.gaps["Cy bryggers"] == ["service:switch (switch.cy_torretumbler)"]


def test_switch_alone_or_the_other_way_is_not_together():
    assert importer.switch_lamps([{"action": "switch.turn_on", "target": {"entity_id": "switch.anna_led"}}]) == set()
    # off with a light switched on (the evening's colour): not together
    assert importer.switch_lamps([{"action": "switch.turn_off", "target": {"entity_id": "switch.anna_led"}},
                                  {"action": "light.turn_on", "target": {"entity_id": "light.anna"}}]) == set()


# ---------- 3. turn-off comparisons ----------

def _off(diff=30, by="automation", proposed="turn_off", fp="f"):
    return {"time": "2026-12-30T18:00:00", "kind": "off", "proposed": proposed, "pct": None, "k": None,
            "actual_by": by, "actual_pct": None, "actual_k": None, "diff_s": diff, "fp": fp}


def test_turn_off_comparisons_agree_within_two_minutes_and_count():
    assert OFF_AGREE_MIN == 2
    assert panel.agrees(_off(30)) and panel.agrees(_off(-120))
    assert not panel.agrees(_off(121)) and not panel.agrees(_off(-600))
    assert not panel.agrees(_off(None, by="still on"))
    assert usable(_off(), "f") and usable(_off(None, by="still on"), "f")
    already = {"time": "2026-12-30T18:00:00", "proposed": "skip", "pct": None, "actual_by": "already on",
               "actual_pct": 80, "fp": "f"}
    r = ready_agreement([already] * 10 + [_off()] * 10, "f")
    assert r == {"n": 10, "agree": 10, "pct": 100, "ready": True}


# ---------- in the house ----------

def remote_device(hass, name, area):
    entry = MockConfigEntry(domain="mqtt")
    entry.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("mqtt", name)},
                                                 name=name, model="RODRET Dimmer")
    dr.async_get(hass).async_update_device(dev.id, area_id=ar.async_get(hass).async_get_or_create(area).id)
    return dev


def _remote(hass):
    devs = list(dr.async_get(hass).devices)
    if devs and isinstance(devs[0], str):  # older Home Assistant gives the ids
        devs = [dr.async_get(hass).async_get(d) for d in devs]
    return next(d for d in devs if d.name == "Kontakt Anna")


def house(hass):
    add(hass, "light.loft", "Stue", **CT)
    add(hass, "light.sofa", "Stue", **DIM)
    add(hass, "light.bordlampe", "Stue", **DIM)
    add(hass, "light.bo", "Bo", **DIM)
    add(hass, "switch.bo_led", "Bo")
    add(hass, "binary_sensor.bo_presence", "Bo", device_class="occupancy")
    add(hass, "light.spisestue", "Spisestue", **DIM)
    add(hass, "binary_sensor.spisestue_presence", "Spisestue", device_class="presence")
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -10})
    remote_device(hass, "Kontakt Anna", "Stue")


@pytest.fixture
async def gp(hass, tmp_path, freezer):
    freezer.move_to("2026-12-30 17:00:00+00:00")
    house(hass)
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump([REMOTE, BO, DINING], allow_unicode=True))
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    entry = await setup(hass, tmp_path)
    # after the setup, which registers the switch platform's own services
    calls |= {"sw_on": async_mock_service(hass, "switch", "turn_on"),
              "sw_off": async_mock_service(hass, "switch", "turn_off")}
    return entry, calls


async def _set(hass, eid, state, attrs=None, context=None):
    st = hass.states.get(eid)
    hass.states.async_set(eid, state, attrs if attrs is not None else (st.attributes if st else {}), context=context)
    await hass.async_block_till_done()


async def _later(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


def _row(e, alias):
    return next(r for r in panel.migration(e) if r["alias"] == alias)


async def test_remote_blueprint_drives_exactly_its_light(hass, gp):
    entry, _ = gp
    e = entry.runtime_data
    dev = _remote(hass)
    m = e.buttons.mapping(dev.id, None)
    assert m.lights == ["light.loft"] and m.binding  # not the room's three lamps
    row = _row(e, "Anna loft knap")
    assert row["kinds"] == ["buttons"] and row["reason"] is None and row["covered_after_switch"]


async def test_remote_blueprint_as_loaded_by_home_assistant(hass, gp):
    """The live path: the automation integration's entities, the inputs in raw_blueprint_inputs."""
    entry, _ = gp
    e = entry.runtime_data
    ents = [SimpleNamespace(raw_config=REMOTE_FILLED, raw_blueprint_inputs=REMOTE, entity_id="automation.anna_loft"),
            SimpleNamespace(raw_config=WAKE_FILLED, raw_blueprint_inputs=WAKE, entity_id="automation.cy_wake")]
    hass.data["automation"] = SimpleNamespace(entities=ents)
    add(hass, "light.cy", "Cy", **DIM)
    try:
        await e.async_refresh()
        await hass.async_block_till_done()
        dev = _remote(hass)
        assert e.buttons.mapping(dev.id, None).lights == ["light.loft"]
        rows = {r["alias"]: r for r in panel.migration(e)}
        assert rows["Anna loft knap"]["kinds"] == ["buttons"] and rows["Anna loft knap"]["reason"] is None
        # a blueprint that isn't a remote says so, not "no motion trigger"
        assert rows["Cy vækkelys"]["reason"] == "blueprint"
    finally:
        hass.data.pop("automation", None)


async def test_led_switch_goes_on_and_off_with_the_lamp(hass, gp, freezer):
    entry, calls = gp
    e = entry.runtime_data
    bo = e.disc.areas["bo"]
    assert "switch.bo_led" in bo.lights and "switch.bo_led" in e.auto_on_lights(bo)
    assert _row(e, "Bo lys ved bevægelse")["gaps"] == []
    assert _row(e, "Bo lys ved bevægelse")["covered_after_switch"]
    await e.async_set_control("bo", True)  # (switch.turn_on is mocked here, to see the LED strip's calls)
    await _set(hass, "binary_sensor.bo_presence", "on")
    assert any("switch.bo_led" in c.data["entity_id"] for c in calls["sw_on"])
    assert any("light.bo" in c.data["entity_id"] for c in calls["on"])
    assert not any("switch.bo_led" in str(c.data["entity_id"]) for c in calls["on"])  # never as a light
    hass.states.async_set("light.bo", "on", {**DIM, "brightness": 100})
    hass.states.async_set("switch.bo_led", "on")
    await _later(hass, freezer, 10)
    await _set(hass, "binary_sensor.bo_presence", "off")
    await _later(hass, freezer, 5 * 60 + 5)
    assert any("switch.bo_led" in c.data["entity_id"] for c in calls["sw_off"])


async def _spell(hass, freezer, owner_after_s):
    """Light on by hand, presence on and off; the owner's automation switches off after owner_after_s."""
    await _set(hass, "binary_sensor.spisestue_presence", "on")
    hass.states.async_set("light.spisestue", "on", {**DIM, "brightness": 200})
    await _later(hass, freezer, 30)
    await _set(hass, "binary_sensor.spisestue_presence", "off")
    for _ in range(owner_after_s // 10):  # in steps, so Glow Pilot's timer fires on time
        await _later(hass, freezer, 10)
    await _set(hass, "light.spisestue", "off", {**DIM}, context=Context(parent_id="owner_automation"))
    for _ in range(OFF_AGREE_MIN * 6 + 1):
        await _later(hass, freezer, 10)


async def test_only_off_room_compares_the_turn_off(hass, gp, freezer):
    entry, _ = gp
    e = entry.runtime_data
    sp = e.disc.areas["spisestue"]
    assert e.motion_mode(sp) == "off_only" and not e.is_control("spisestue")
    # the owner a little before Glow Pilot's 10 min: agree
    await _spell(hass, freezer, 10 * 60 - 20)
    await _later(hass, freezer, 60)
    offs = [c for c in e.comparisons["spisestue"] if c.get("kind") == "off"]
    assert len(offs) == 1 and offs[0]["proposed"] == "turn_off" and offs[0]["actual_by"] == "automation"
    assert -OFF_AGREE_MIN * 60 <= offs[0]["diff_s"] <= 0 and panel.agrees(offs[0])
    assert usable(offs[0], e.behaviour_fp(sp))
    # Glow Pilot first, the owner a little after: agree, counted once
    await _spell(hass, freezer, 10 * 60 + 30)
    offs = [c for c in e.comparisons["spisestue"] if c.get("kind") == "off"]
    assert len(offs) == 2 and 0 < offs[1]["diff_s"] <= OFF_AGREE_MIN * 60 and panel.agrees(offs[1])
    # Glow Pilot's own wait 20 min: the owner's off at 10 min doesn't agree
    await hass.services.async_call(DOMAIN, "set_room_values", {"area_id": "spisestue", "timeout_min": 20},
                                   blocking=True)
    await _spell(hass, freezer, 10 * 60)
    await _later(hass, freezer, 15 * 60)
    offs = [c for c in e.comparisons["spisestue"] if c.get("kind") == "off"]
    assert len(offs) == 3 and not panel.agrees(offs[2]) and offs[2]["diff_s"] < -OFF_AGREE_MIN * 60
    # the shadow log in the panel
    room = next(r for r in panel.payload(hass, e, {})["rooms"] if r["area_id"] == "spisestue")
    assert room["comparisons"][0]["kind"] == "off" and room["comparisons"][0]["agree"] is False


async def test_only_off_room_becomes_ready(hass, gp, freezer):
    entry, _ = gp
    e = entry.runtime_data
    for _ in range(10):
        await _spell(hass, freezer, 10 * 60)
        await _later(hass, freezer, 60)
    r = e.takeover.readiness("spisestue")
    assert r["ready"] and r["n"] >= 10 and r["pct"] >= 90
    # an off by hand is no comparison
    last = [c for c in e.comparisons["spisestue"] if c.get("kind") == "off"][-1]
    await _set(hass, "binary_sensor.spisestue_presence", "on")
    hass.states.async_set("light.spisestue", "on", {**DIM, "brightness": 200})
    await _later(hass, freezer, 30)
    await _set(hass, "light.spisestue", "off", {**DIM})
    await _later(hass, freezer, 5 * 60)
    assert [c for c in e.comparisons["spisestue"] if c.get("kind") == "off"][-1] is last


async def test_glow_pilot_off_while_the_owner_keeps_it_on(hass, gp, freezer):
    entry, _ = gp
    e = entry.runtime_data
    await hass.services.async_call(DOMAIN, "set_room_values", {"area_id": "spisestue", "timeout_min": 5},
                                   blocking=True)
    await _set(hass, "binary_sensor.spisestue_presence", "on")
    hass.states.async_set("light.spisestue", "on", {**DIM, "brightness": 200})
    await _set(hass, "binary_sensor.spisestue_presence", "off")
    for _ in range(5 * 6 + OFF_AGREE_MIN * 6 + 2):
        await _later(hass, freezer, 10)
    off = [c for c in e.comparisons["spisestue"] if c.get("kind") == "off"]
    assert len(off) == 1 and off[0]["actual_by"] == "still on" and off[0]["gp_at"] and not panel.agrees(off[0])
    # somebody in the room and an automation switches off (a time, a scene): not an off after no motion
    await _set(hass, "binary_sensor.spisestue_presence", "on")
    await _set(hass, "light.spisestue", "off", {**DIM}, context=Context(parent_id="owner_automation"))
    for _ in range(OFF_AGREE_MIN * 6 + 1):
        await _later(hass, freezer, 10)
    assert len([c for c in e.comparisons["spisestue"] if c.get("kind") == "off"]) == 1
