"""0.12.0: what motion does per room (on and off / only off / nothing), the TV room's own wait and hold, the
no-switch-on hours from the panel, readiness that counts only what tells, the entry signal that no longer hides
the motion's comparison, the owner's sensors only while copying, and buttons read from the blueprint as written."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
import yaml
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import importer, learn
from custom_components.glow_pilot.const import DOMAIN
from custom_components.glow_pilot.engine import _hours_pair
from custom_components.glow_pilot.takeover import ready_agreement, usable

from .common import CT, DIM, add, setup
from .test_v111 import oscar  # noqa: F401 - the fixture: the washer automation colours the stue table lamp

COLOUR = {"supported_color_modes": ["color_temp", "hs"], "color_mode": "color_temp",
          "min_color_temp_kelvin": 2000, "max_color_temp_kelvin": 6500}

DUAL = {"id": "dk", "alias": "Styr Noah Lys - Kontakt", "use_blueprint": {
    "path": "Skaronator/ikea-bilresa-dual-button.yaml", "input": {
        "button1_event": ["event.noah_button_1"], "button2_event": ["event.noah_button_2"],
        "button1_single": [{"action": "light.turn_on", "target": {"entity_id": "light.noah"}}],
        "button2_single": [{"action": "light.turn_off", "target": {"entity_id": "light.noah"}}],
        "button1_while_holding": [{"action": "light.turn_on", "target": {"entity_id": "light.noah"},
                                   "data": {"brightness_step_pct": 3}}],
        "button2_while_holding": [{"action": "light.turn_on", "target": {"entity_id": "light.noah"},
                                   "data": {"brightness_step_pct": -3}}]}}}

# The same automation as HA loads it: the blueprint filled in (one trigger per event, a choose on the trigger)
FILLED = {"id": "dk", "alias": "Styr Noah Lys - Kontakt",
          "triggers": [{"trigger": "state", "entity_id": ["event.noah_button_1", "event.noah_button_2"]}],
          "actions": [{"choose": [{"conditions": [{"condition": "template", "value_template": "{{ x }}"}],
                                   "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.noah"},
                                                 "data": {"brightness_step_pct": 3}}]}]}]}

# The living room as in the field: the table lamp on by the presence template, off at once; a TV evening by time,
# and a sofa light off 30 min after the presence ends
TABLE = {"id": "sb", "alias": "Stue - Bordlampe ved bevægelse",
         "triggers": [{"trigger": "state", "entity_id": "binary_sensor.stue_til_stede", "to": "on", "id": "on"},
                      {"trigger": "state", "entity_id": "binary_sensor.stue_til_stede", "to": "off", "id": "off"}],
         "actions": [{"choose": [
             {"conditions": [{"condition": "trigger", "id": "on"}],
              "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
                            "data": {"brightness_pct": 30}}]},
             {"conditions": [{"condition": "trigger", "id": "off"}],
              "sequence": [{"action": "light.turn_off", "target": {"entity_id": "light.bordlampe"}}]}]}]}
TV_EVENING = {"id": "tv", "alias": "Tv aften Samlet",
              "triggers": [{"trigger": "time", "at": "18:00:00"}],
              "conditions": [{"condition": "state", "entity_id": "binary_sensor.stue_til_stede", "state": "on"}],
              "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.sofa"}, "data": {"brightness_pct": 20}},
                          {"action": "light.turn_off", "target": {"entity_id": "light.bordlampe"}}]}
SOFA_OFF = {"id": "so", "alias": "Stue - Sofalys sluk efter 30 min",
            "triggers": [{"trigger": "state", "entity_id": "binary_sensor.stue_til_stede", "to": "off",
                          "for": {"minutes": 30}}],
            "actions": [{"action": "light.turn_off", "target": {"entity_id": "light.sofa"}}]}
# A dining room with only an off automation
DINING = {"id": "sp", "alias": "Spisestue sluk",
          "triggers": [{"trigger": "state", "entity_id": "binary_sensor.spisestue_presence", "to": "off",
                        "for": {"minutes": 10}}],
          "actions": [{"action": "light.turn_off", "target": {"entity_id": "light.spisestue"}}]}


def _area(e):
    for key, area in (("bordlampe", "stue"), ("sofa", "stue"), ("stue_til", "stue"), ("spisestue", "spisestue"),
                      ("noah", "noah")):
        if key in e:
            return area
    return None


def _analyse(configs):
    return importer.analyse(configs, _area, lambda a: a, importer.name_is_motion, importer.name_is_lux)


async def _set(hass, eid, state, attrs=None):
    hass.states.async_set(eid, state, attrs if attrs is not None else (hass.states.get(eid).attributes if hass.states.get(eid) else {}))
    await hass.async_block_till_done()


async def _later(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


# ---------- the importer ----------

def test_tv_and_time_automations_are_no_motion_on_or_lamp_off_time():
    st = _analyse([TABLE, TV_EVENING, SOFA_OFF]).areas["stue"]
    # only the presence automation switches on, and only the table lamp; the TV evening by time adds nothing
    assert st.auto_on_lights == {"light.bordlampe"}
    assert "light.sofa" not in st.auto_on_lights
    # the table lamp goes off at once (its own automation), the sofa 30 min later: the TV evening adds no 0 min
    assert st.light_timeout.get("light.sofa") == 30.0
    assert st.light_timeout.get("light.bordlampe") == 0.0


def test_blueprint_as_written_is_read_for_the_buttons():
    assert importer._button_blueprint(DUAL)
    assert not importer._button_blueprint(FILLED)
    assert not importer._button_blueprint({"use_blueprint": {"path": "x.yaml", "input": {"motion_sensor": "b"}}})
    roles = {k[0]: v.roles.get("press") for k, v in learn.learn([DUAL]).buttons.items()}
    assert roles["event.noah_button_1"] == "on" and roles["event.noah_button_2"] == "off"


def test_loaded_automations_gives_the_blueprint_as_written_for_buttons():
    motion = {"use_blueprint": {"path": "m.yaml", "input": {"motion_entity": "binary_sensor.x"}}}
    ents = [SimpleNamespace(raw_config=FILLED, _blueprint_inputs=DUAL),
            SimpleNamespace(raw_config=TABLE, _blueprint_inputs=None),
            SimpleNamespace(raw_config={"id": "m", "triggers": []}, _blueprint_inputs=motion)]
    hass = SimpleNamespace(data={"automation": SimpleNamespace(entities=ents)})
    assert importer.loaded_automations(hass) == [FILLED, TABLE, {"id": "m", "triggers": []}]
    assert importer.loaded_automations(hass, blueprints=True) == [DUAL, TABLE, {"id": "m", "triggers": []}]


def test_hours_pair():
    assert _hours_pair([23, 6]) == [23.0, 6.0]
    assert _hours_pair(["20:30", "06:15"]) == [20.5, 6.25]
    for bad in ([1, 1], ["x", 2], [25, 3], [1]):
        with pytest.raises(ServiceValidationError):
            _hours_pair(bad)


# ---------- readiness ----------

def _c(proposed="turn_on", by="automation", pct=50, apct=50, time="2026-12-26T18:00:00", **kw):
    return {"time": time, "proposed": proposed, "pct": pct, "k": None, "actual_by": by, "actual_pct": apct,
            "actual_k": None, **kw}


def test_readiness_counts_only_what_tells():
    assert not usable(_c(by="already on"))
    assert not usable(_c(proposed="skip", by="manual", pct=None, apct=40))
    assert not usable(_c(proposed="signal"))
    assert not usable(_c(time="2026-12-21T18:00:00"))  # from before the copy
    assert usable(_c())
    assert usable(_c(fp="abc"), "abc") and not usable(_c(fp="old"), "abc")
    comps = [_c(fp="abc")] * 10 + [_c(proposed="skip", by="manual", pct=None, apct=40, fp="abc")] * 5 \
        + [_c(pct=30, apct=100, time="2026-12-21T18:00:00")] * 5
    r = ready_agreement(comps, "abc")
    assert r == {"n": 10, "agree": 10, "pct": 100, "ready": True}


# ---------- in the house ----------

def house(hass):
    add(hass, "light.bordlampe", "Stue", **COLOUR)
    add(hass, "light.sofa", "Stue", **DIM)
    add(hass, "binary_sensor.stue_til_stede", "Stue", device_class="occupancy")
    add(hass, "binary_sensor.stue_radar", "Stue", device_class="occupancy")
    add(hass, "media_player.stue_tv", "Stue", "off")
    add(hass, "light.spisestue", "Spisestue", **DIM)
    add(hass, "binary_sensor.spisestue_presence", "Spisestue", device_class="presence")
    add(hass, "light.ida", "Ida vaerelse", **CT)
    add(hass, "binary_sensor.ida_motion", "Ida vaerelse", device_class="motion")
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -10})


@pytest.fixture
async def gp(hass, tmp_path, freezer):
    freezer.move_to("2026-12-26 17:00:00+00:00")
    house(hass)
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump([TABLE, TV_EVENING, SOFA_OFF, DINING], allow_unicode=True))
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    entry = await setup(hass, tmp_path)
    return entry, calls


def _on(calls, light):
    return [c for c in calls["on"] if light in c.data["entity_id"]]


def _off(calls, light):
    return [c for c in calls["off"] if light in c.data["entity_id"]]


async def _control(hass, room):
    await hass.services.async_call("switch", "turn_on", {"entity_id": f"switch.glow_pilot_{room}"}, blocking=True)


async def test_copying_listens_to_the_owners_sensor_only(hass, gp):
    entry, calls = gp
    e = entry.runtime_data
    stue = e.disc.areas["stue"]
    assert e.sensors_for(stue, "light.bordlampe") == {"binary_sensor.stue_til_stede"}
    await _control(hass, "stue")
    await _set(hass, "binary_sensor.stue_radar", "on")
    assert not _on(calls, "light.bordlampe")  # the raw radar: their automation would not have fired
    await _set(hass, "binary_sensor.stue_til_stede", "on")
    assert _on(calls, "light.bordlampe") and not _on(calls, "light.sofa")


async def test_only_off_room_never_switches_on(hass, gp, freezer):
    entry, calls = gp
    e = entry.runtime_data
    sp = e.disc.areas["spisestue"]
    assert e.motion_mode(sp) == "off_only" and e.auto_on_lights(sp) == []
    await _control(hass, "spisestue")
    await _set(hass, "binary_sensor.spisestue_presence", "on")
    assert not _on(calls, "light.spisestue")
    hass.states.async_set("light.spisestue", "on", {**DIM, "brightness": 200})
    await _set(hass, "binary_sensor.spisestue_presence", "off")
    await _later(hass, freezer, 11 * 60)
    assert _off(calls, "light.spisestue")


async def test_motion_mode_nothing_and_on_off_from_the_panel(hass, gp, freezer):
    entry, calls = gp
    e = entry.runtime_data
    ida = e.disc.areas["ida_vaerelse"]
    assert e.motion_mode(ida) == "on_off"
    await _control(hass, "ida_vaerelse")
    await hass.services.async_call(DOMAIN, "set_room_values", {"area_id": "ida_vaerelse", "motion_mode": "nothing"},
                                   blocking=True)
    assert e.motion_mode(ida) == "nothing" and e.values_payload(ida)["motion_mode"]["source"] == "own"
    await _set(hass, "binary_sensor.ida_motion", "on")
    assert not _on(calls, "light.ida")
    hass.states.async_set("light.ida", "on", {**CT, "brightness": 200})
    await _set(hass, "binary_sensor.ida_motion", "off")
    await _later(hass, freezer, 60 * 60)
    assert not _off(calls, "light.ida")
    # only off: the lights go off, motion still switches nothing on
    await hass.services.async_call(DOMAIN, "set_room_values", {"area_id": "ida_vaerelse", "motion_mode": "off_only"},
                                   blocking=True)
    await _set(hass, "binary_sensor.ida_motion", "on")
    await _set(hass, "binary_sensor.ida_motion", "off")
    await _later(hass, freezer, 60 * 60)
    assert _off(calls, "light.ida") and not _on(calls, "light.ida")
    with pytest.raises(Exception):
        await hass.services.async_call(DOMAIN, "set_room_values", {"area_id": "ida_vaerelse", "motion_mode": "x"},
                                       blocking=True)


async def test_no_on_hours_from_the_panel(hass, gp, freezer):
    entry, calls = gp
    e = entry.runtime_data
    ida = e.disc.areas["ida_vaerelse"]
    await _control(hass, "ida_vaerelse")
    await hass.services.async_call(DOMAIN, "set_room_values",
                                   {"area_id": "ida_vaerelse", "no_on": [["17:30", "06:00"]]}, blocking=True)
    assert e.values_payload(ida)["no_on"]["value"] == [[17.5, 6.0]]
    freezer.move_to("2026-12-26 18:00:00+00:00")  # inside 17:30-06:00 in the test's time zone
    await _set(hass, "binary_sensor.ida_motion", "on")
    assert not _on(calls, "light.ida")
    await hass.services.async_call(DOMAIN, "set_room_values", {"area_id": "ida_vaerelse", "no_on": []}, blocking=True)
    await _set(hass, "binary_sensor.ida_motion", "off")
    await _set(hass, "binary_sensor.ida_motion", "on")
    assert _on(calls, "light.ida")


async def test_tv_keeps_the_lights_on_and_its_own_wait(hass, gp, freezer):
    entry, calls = gp
    e = entry.runtime_data
    ida = e.disc.areas["ida_vaerelse"]
    add(hass, "media_player.ida_tv", "Ida vaerelse", "off")
    await e.async_refresh()
    await hass.async_block_till_done()
    assert e.routines.tvs.get("media_player.ida_tv") == "ida_vaerelse"
    await _control(hass, "ida_vaerelse")
    await hass.services.async_call(DOMAIN, "set_room_values", {"area_id": "ida_vaerelse", "tv_off_min": 5},
                                   blocking=True)
    assert e.value(ida, "tv_off_min") == 5 and e.value(ida, "tv_hold") is True
    await _set(hass, "binary_sensor.ida_motion", "on")
    hass.states.async_set("light.ida", "on", {**CT, "brightness": 200})
    await _set(hass, "media_player.ida_tv", "on")  # on, not playing: no Film mood hold
    await _set(hass, "binary_sensor.ida_motion", "off")
    await _later(hass, freezer, 3 * 60 * 60)
    assert not _off(calls, "light.ida")
    assert hass.states.get("sensor.glow_pilot_ida_vaerelse_last_decision").state == "hold"
    await _set(hass, "media_player.ida_tv", "off")
    await _later(hass, freezer, 4 * 60)
    assert not _off(calls, "light.ida")
    await _later(hass, freezer, 2 * 60)
    assert _off(calls, "light.ida")


async def test_tv_hold_off_lets_the_timeout_run(hass, gp, freezer):
    entry, calls = gp
    e = entry.runtime_data
    add(hass, "media_player.ida_tv", "Ida vaerelse", "off")
    await e.async_refresh()
    await hass.async_block_till_done()
    await _control(hass, "ida_vaerelse")
    await hass.services.async_call(DOMAIN, "set_room_values", {"area_id": "ida_vaerelse", "tv_hold": False},
                                   blocking=True)
    await _set(hass, "binary_sensor.ida_motion", "on")
    hass.states.async_set("light.ida", "on", {**CT, "brightness": 200})
    await _set(hass, "media_player.ida_tv", "on")  # on, not playing: no Film mood hold
    await _set(hass, "binary_sensor.ida_motion", "off")
    await _later(hass, freezer, 3 * 60 * 60)
    assert _off(calls, "light.ida")


async def test_entry_signal_does_not_hide_the_motion_comparison(hass, gp, freezer):
    entry, _ = gp
    e = entry.runtime_data
    stue = e.disc.areas["stue"]
    since = dt_util.utcnow()
    e._motion_decision["stue"] = {"action": "turn_on", "targets": ["light.bordlampe"], "brightness_pct": 30,
                                  "kelvin": None, "trigger": "binary_sensor.stue_til_stede", "time": since.isoformat()}
    e.decisions["stue"] = {"action": "signal", "targets": ["light.bordlampe"], "brightness_pct": 100,
                           "trigger": "binary_sensor.stue_til_stede", "time": since.isoformat()}
    e._compare_later(stue, ["light.bordlampe"], since)
    hass.states.async_set("light.bordlampe", "on", {**COLOUR, "brightness": 77})
    await _later(hass, freezer, 10)
    last = list(e.comparisons["stue"])[-1]
    assert last["proposed"] == "turn_on" and last["pct"] == 30
    assert last["fp"] == e.behaviour_fp(stue)


async def test_fingerprint_follows_the_rooms_settings(hass, gp):
    entry, _ = gp
    e = entry.runtime_data
    ida = e.disc.areas["ida_vaerelse"]
    before = e.behaviour_fp(ida)
    assert e.behaviour_fp(ida) == before
    await hass.services.async_call(DOMAIN, "set_room_values", {"area_id": "ida_vaerelse", "timeout_min": 7},
                                   blocking=True)
    assert e.behaviour_fp(ida) != before


# ---------- the owner's own signal lamp has its switch ----------


async def test_owner_signal_lamp_room_has_a_working_signals_switch(hass, oscar):
    entry, _ = oscar
    sig = entry.runtime_data.signals
    assert sig.steady_area == "stue" and "stue" not in sig.lamps and sig.has_switch("stue")
    st = hass.states.get("switch.glow_pilot_stue_signals")
    assert st is not None and st.state == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.glow_pilot_stue_signals"}, blocking=True)
    assert sig.acts_owner("stue") and hass.states.get("switch.glow_pilot_stue_signals").state == "on"
    assert not hass.states.get("switch.glow_pilot_oscar_vaerelse_signals") or sig.has_switch("oscar_vaerelse")
