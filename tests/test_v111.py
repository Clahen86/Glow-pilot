"""The full copy: the laundry's entry colour and its per-sensor off, the sun gate, the owner's warning wait and
manual hold, button hold pace, the TV evening's hours, the evening switch-off, and what stays the owner's."""

from datetime import timedelta

import pytest
import yaml
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import importer, learn

from .common import CT, DIM, add, setup

COLOUR = {"supported_color_modes": ["color_temp", "hs"], "color_mode": "color_temp",
          "min_color_temp_kelvin": 2000, "max_color_temp_kelvin": 6500}
PIR, RADAR = "binary_sensor.vaskerum_pir_detection", "binary_sensor.vaskerum_presence"

LAUNDRY = {
    "id": "vr", "alias": "Vaskerum - Lysstyring ved bevægelse",
    "triggers": [{"trigger": "state", "entity_id": PIR, "to": "on"}],
    "actions": [
        {"action": "light.turn_on", "target": {"entity_id": "light.vaskerum"},
         "data": {"color_temp_kelvin": 2700, "brightness_pct": 100}},
        {"if": [{"condition": "or", "conditions": [
            {"condition": "template", "value_template":
             "{{ states('sensor.vaskemaskine_power') | float(999) < 3 and is_state('input_boolean.vaskemaskine', 'off') }}"},
            {"condition": "template", "value_template":
             "{{ states('sensor.torretumbler_power') | float(999) < 6 and is_state('input_boolean.torretumbler', 'off') }}"}]}],
         "then": [{"action": "light.turn_on", "target": {"entity_id": "light.vaskerum"},
                   "data": {"rgb_color": "{% if is_state('sensor.vaskestatus', 'Billig') %}\n  [0, 255, 0]\n"
                                         "{% elif is_state('sensor.vaskestatus', 'Dyr') %}\n  [255, 0, 0]\n{% else %}\n"
                                         "  [255, 255, 0]\n{% endif %}\n", "brightness_pct": 100}},
                  {"delay": "00:00:05"},
                  {"action": "light.turn_on", "target": {"entity_id": "light.vaskerum"},
                   "data": {"color_temp_kelvin": 2700, "brightness_pct": 100}}]},
        {"repeat": {"sequence": [{"delay": {"seconds": 15}}], "until": [{"condition": "or", "conditions": [
            {"condition": "state", "entity_id": RADAR, "state": "off", "for": {"minutes": 2}},
            {"condition": "state", "entity_id": PIR, "state": "off", "for": {"minutes": 10}}]}]}},
        {"action": "light.turn_off", "target": {"entity_id": "light.vaskerum"}}]}

HALL = {"id": "g", "alias": "Ganglys",
        "triggers": [{"trigger": "state", "entity_id": "binary_sensor.gang_occupancy", "to": "on", "id": "ON"}],
        "actions": [{"choose": [{"conditions": [
            {"condition": "trigger", "id": "ON"},
            {"condition": "template", "value_template": "{{ state_attr('sun.sun', 'elevation') | float(0) < 2 }}"}],
            "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.gang"}, "data": {"brightness_pct": 60}}]}]}]}

KIDS = [
    {"id": "k", "alias": "Ida&Freja - Lys ved bevægelse",
     "triggers": [{"trigger": "state", "entity_id": "binary_sensor.kids_presence", "to": "on", "id": "on"},
                  {"trigger": "time", "at": "19:00:00", "id": "aften"}],
     "actions": [{"choose": [
         {"conditions": [{"condition": "trigger", "id": "on"},
                         {"condition": "not", "conditions": [
                             {"condition": "state", "entity_id": "input_boolean.manuel", "state": "on"}]}],
          "sequence": [{"action": "input_datetime.set_datetime", "target": {"entity_id": "input_datetime.sidst"}},
                       {"action": "light.turn_on", "target": {"entity_id": "light.wiz"}, "data": {"brightness_pct": 40}},
                       {"action": "switch.turn_on", "target": {"entity_id": "switch.led"}}]},
         {"conditions": [{"condition": "trigger", "id": "aften"}],
          "sequence": [{"action": "switch.turn_off", "target": {"entity_id": "switch.led"}},
                       {"action": "light.turn_on", "target": {"entity_id": "light.wiz"},
                        "data": {"brightness_pct": 1, "rgb_color": [255, 0, 0]}}]}]}]},
    {"id": "det", "alias": "Ida&Freja - Manuel lys detektor",
     "triggers": [{"trigger": "state", "entity_id": "light.wiz", "to": ["on", "off"]}],
     "actions": [{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.manuel"}},
                 {"delay": "00:45:00"},
                 {"action": "input_boolean.turn_off", "target": {"entity_id": "input_boolean.manuel"}}]},
]

BATH = {"id": "b", "alias": "Bad", "triggers": [
    {"trigger": "state", "entity_id": "binary_sensor.bad_occupancy", "to": "on", "id": "ON"},
    {"trigger": "state", "entity_id": "binary_sensor.bad_occupancy", "to": "off", "for": {"minutes": 5}, "id": "OFF"}],
    "actions": [{"choose": [
        {"conditions": [{"condition": "trigger", "id": "ON"}],
         "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bad"}, "data": {"brightness_pct": 100}}]},
        {"conditions": [{"condition": "trigger", "id": "OFF"}],
         "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bad"},
                       "data": {"brightness_pct": 1, "transition": 4}},
                      {"delay": {"seconds": 30}},
                      {"action": "light.turn_off", "target": {"entity_id": "light.bad"}}]}]}]}

DUAL = {"id": "dk", "alias": "Styr Oscar Lys - Kontakt", "use_blueprint": {
    "path": "Skaronator/ikea-bilresa-dual-button.yaml", "input": {
        "button1_event": ["event.oscar_button_1"], "button2_event": ["event.oscar_button_2"],
        "button1_single": [{"action": "light.turn_on", "target": {"entity_id": "light.oscar"}}],
        "button2_single": [{"action": "light.turn_off", "target": {"entity_id": "light.oscar"}}],
        "button1_while_holding": [{"action": "light.turn_on", "target": {"entity_id": "light.oscar"},
                                   "data": {"brightness_step_pct": 3, "transition": 0.5}}],
        "button2_while_holding": [{"action": "light.turn_on", "target": {"entity_id": "light.oscar"},
                                   "data": {"brightness_step_pct": -3}}],
        "button1_holding_interval": 0.15, "button2_holding_interval": 0.15}}}

SOFA_CLICK = {"id": "sc", "alias": "BILRESA - Sofa toggle (klik)",
              "triggers": [{"trigger": "state", "entity_id": "event.wheel_button_9", "not_to": ["unknown", "unavailable"]}],
              "conditions": [{"condition": "template",
                              "value_template": '{{ trigger.to_state.attributes.event_type == "multi_press_1" }}'}],
              "actions": [{"action": "light.toggle", "target": {"entity_id": "light.sofa"}}]}

WASHER = {"id": "w", "alias": "Vaskemaskine", "triggers": [
    {"trigger": "numeric_state", "entity_id": "sensor.vaskemaskine_power", "below": 4, "for": {"minutes": 5},
     "id": "washer_finished"},
    {"trigger": "state", "entity_id": "binary_sensor.vaskemaskine_lage_contact", "from": "on", "to": "off", "id": "opened"},
    {"trigger": "state", "entity_id": "sensor.vaskestatus", "id": "price_change"}],
    "actions": [{"choose": [
        {"conditions": [{"condition": "trigger", "id": "price_change"}], "sequence": [{"choose": [
            {"conditions": [{"condition": "state", "entity_id": "sensor.vaskestatus", "state": "Billig"}],
             "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
                           "data": {"color_name": "blue", "brightness_pct": 60}}]},
            {"conditions": [{"condition": "state", "entity_id": "sensor.vaskestatus", "state": "Dyr"}],
             "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
                           "data": {"color_name": "red", "brightness_pct": 30}}]}],
            "default": [{"action": "light.turn_off", "target": {"entity_id": "light.bordlampe"}}]}]},
        {"conditions": [{"condition": "trigger", "id": "washer_finished"}],
         "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
                       "data": {"rgb_color": [0, 255, 0]}},
                      {"action": "switch.turn_on", "target": {"entity_id": "switch.vaskemaskine"}}]}]}]}


def _area(e):
    for key, area in (("vaskerum", "vaskerum"), ("gang", "gang"), ("wiz", "kids"), ("led", "kids"), ("bad", "bad"),
                      ("bordlampe", "stue"), ("oscar", "oscar")):
        if key in e:
            return area
    return None


def _analyse(configs):
    return importer.analyse(configs, _area, lambda a: a, importer.name_is_motion, importer.name_is_lux)


# ---------- importer ----------

def test_laundry_entry_signal_and_per_sensor_off():
    v = _analyse([LAUNDRY]).areas["vaskerum"]
    assert v.light_pct == {"light.vaskerum": 100} and v.light_k == {"light.vaskerum": 2700}
    assert v.sensor_off == {RADAR: 2.0, PIR: 10.0} and RADAR in v.motion
    sig = v.entry_signal
    assert sig["lights"] == ["light.vaskerum"] and sig["seconds"] == 5.0 and sig["pct"] == 100
    assert sig["ready"] == [{"power": "sensor.vaskemaskine_power", "below": 3.0, "flag": "input_boolean.vaskemaskine"},
                            {"power": "sensor.torretumbler_power", "below": 6.0, "flag": "input_boolean.torretumbler"}]
    assert sig["status"] == "sensor.vaskestatus"
    assert sig["states"] == {"Billig": [120.0, 100.0], "Dyr": [0.0, 100.0]} and sig["default"] == [60.0, 100.0]


def test_sun_gate_warn_wait_and_manual_hold():
    assert _analyse([HALL]).areas["gang"].sun_below == 2.0
    assert _analyse([BATH]).areas["bad"].warn_s == 30.0
    assert importer.manual_detectors(KIDS) == {"input_boolean.manuel": 45.0}
    kids = _analyse(KIDS)
    assert kids.areas["kids"].manual_hold == 45.0
    # the LED strip is switched on together with the lamp on motion: taken as a lamp (0.13.0), no gap left
    assert "Ida&Freja - Lys ved bevægelse" not in kids.gaps
    assert kids.areas["kids"].switch_lamps == {"switch.led"}


def test_the_washer_signal_gaps_and_price_status():
    res = _analyse([WASHER])
    # only the machines' power stays the owner's; the lamp is copied exactly (learn._lamp_signal)
    assert res.gaps["Vaskemaskine"] == ["service:switch (switch.vaskemaskine)"]
    assert learn.learn([WASHER]).price_map == {"entity": "sensor.vaskestatus", "states": {"Billig": "cheap", "Dyr": "dear"}}


def test_button_hold_pace_single_press_only_and_evening_switch():
    ex = learn.learn([DUAL, SOFA_CLICK, *KIDS])
    b1 = ex.buttons[("event.oscar_button_1", None)]
    assert b1.roles == {"press": "on", "hold": "up"} and b1.hold_step == 3.0 and b1.hold_every == 0.15
    assert ex.buttons[("event.wheel_button_9", None)].roles == {"press": "toggle", "double": "nothing"}
    assert ex.evening[0]["off_switches"] == ["switch.led"]


def test_tv_evening_hours():
    tv = {"id": "tv", "alias": "Tv aften", "triggers": [
        {"trigger": "state", "entity_id": ["media_player.tv"], "to": "on", "id": "on"}],
        "actions": [{"choose": [{"conditions": [
            {"condition": "state", "entity_id": "media_player.tv", "state": "on"},
            {"condition": "time", "after": "17:59:59", "before": "23:59:00"}],
            "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
                          "data": {"brightness_pct": 100, "rgb_color": [255, 0, 0]}}]}]}]}
    assert learn.learn([tv]).tv_times["window"] == [17.983333333333334, 23.983333333333334]


# ---------- in the house ----------

def house(hass):
    add(hass, "light.vaskerum", "Vaskerum", **COLOUR)
    add(hass, PIR, "Vaskerum", device_class="motion")
    add(hass, RADAR, "Vaskerum", device_class="presence")
    add(hass, "light.gang", "Gang", **DIM)
    add(hass, "binary_sensor.gang_occupancy", "Gang", device_class="occupancy")
    hass.states.async_set("sensor.vaskemaskine_power", "1")
    hass.states.async_set("input_boolean.vaskemaskine", "off")
    hass.states.async_set("sensor.torretumbler_power", "300")
    hass.states.async_set("input_boolean.torretumbler", "on")
    hass.states.async_set("sensor.vaskestatus", "Dyr")
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -10})


@pytest.fixture
async def gp(hass, tmp_path, freezer):
    freezer.move_to("2026-12-14 18:00:00+00:00")
    house(hass)
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump([LAUNDRY, HALL], allow_unicode=True))
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    entry = await setup(hass, tmp_path)
    for room in ("vaskerum", "gang"):
        await hass.services.async_call("switch", "turn_on", {"entity_id": f"switch.glow_pilot_{room}"}, blocking=True)
    await hass.async_block_till_done()
    return entry, calls


async def _set(hass, eid, state, attrs=None):
    hass.states.async_set(eid, state, attrs if attrs is not None else (hass.states.get(eid).attributes if hass.states.get(eid) else {}))
    await hass.async_block_till_done()


async def _later(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def test_laundry_colour_on_entry_then_the_work_light(hass, gp, freezer):
    _, calls = gp
    await _set(hass, PIR, "on")
    seq = [c.data for c in calls["on"] if "light.vaskerum" in c.data["entity_id"]]
    assert seq[0] == {"entity_id": ["light.vaskerum"], "brightness_pct": 100, "color_temp_kelvin": 2700}
    assert seq[1] == {"entity_id": ["light.vaskerum"], "hs_color": [0.0, 100.0], "brightness_pct": 100}  # "Dyr": red
    hass.states.async_set("light.vaskerum", "on", COLOUR)
    await _later(hass, freezer, 6)
    last = [c.data for c in calls["on"] if "light.vaskerum" in c.data["entity_id"]][-1]
    assert last == {"entity_id": ["light.vaskerum"], "brightness_pct": 100, "color_temp_kelvin": 2700}


async def test_no_colour_when_no_machine_is_ready(hass, gp):
    _, calls = gp
    hass.states.async_set("input_boolean.vaskemaskine", "on")  # still running
    await _set(hass, PIR, "on")
    assert len([c for c in calls["on"] if "light.vaskerum" in c.data["entity_id"]]) == 1


async def test_off_when_the_radar_has_been_off_2_min(hass, gp, freezer):
    _, calls = gp
    await _set(hass, RADAR, "on")
    await _set(hass, PIR, "on")
    hass.states.async_set("light.vaskerum", "on", COLOUR, context=calls["on"][0].context)
    await _set(hass, RADAR, "off")
    await _later(hass, freezer, 60)
    assert not calls["off"]  # the PIR is still on, the radar off only 1 min
    await _later(hass, freezer, 61)
    assert calls["off"] and calls["off"][-1].data["entity_id"] == ["light.vaskerum"]


async def test_or_off_when_the_pir_has_been_off_10_min(hass, gp, freezer):
    _, calls = gp
    await _set(hass, RADAR, "on")
    await _set(hass, PIR, "on")
    hass.states.async_set("light.vaskerum", "on", COLOUR, context=calls["on"][0].context)
    await _set(hass, PIR, "off")  # the radar sees someone still (or is stuck): the PIR's 10 min decide
    await _later(hass, freezer, 9 * 60)
    assert not calls["off"]
    await _later(hass, freezer, 61)
    assert calls["off"]


async def test_hall_only_switches_on_with_the_sun_down(hass, gp):
    entry, calls = gp
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 5})
    await _set(hass, "binary_sensor.gang_occupancy", "on")
    assert not [c for c in calls["on"] if "light.gang" in c.data["entity_id"]]
    assert "the sun is up" in entry.runtime_data.decisions["gang"]["reason"]
    await _set(hass, "binary_sensor.gang_occupancy", "off")
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": 1})
    await _set(hass, "binary_sensor.gang_occupancy", "on")
    assert [c for c in calls["on"] if "light.gang" in c.data["entity_id"]]


async def test_manual_hold_is_the_owners(hass, tmp_path, freezer):
    freezer.move_to("2026-12-14 12:00:00+00:00")
    add(hass, "light.wiz", "Kids", **COLOUR)
    add(hass, "binary_sensor.kids_presence", "Kids", device_class="presence")
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 10})
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump(KIDS, allow_unicode=True))
    entry = await setup(hass, tmp_path)
    engine = entry.runtime_data
    assert engine.manual_hold_min(engine.disc.areas["kids"]) == 45.0
    hass.states.async_set("light.wiz", "on", {**COLOUR, "brightness": 100})
    await hass.async_block_till_done()
    hass.states.async_set("light.wiz", "on", {**COLOUR, "brightness": 200})
    await hass.async_block_till_done()
    assert "45 min" in engine.decisions["kids"]["reason"]


# ---------- the owner's signal lamp, copied exactly ----------

FULL = {"id": "vf", "alias": "Vaskemaskine og Tørretumbler",
        "triggers": [
            {"trigger": "numeric_state", "entity_id": "sensor.torretumbler_power", "below": 6, "for": {"minutes": 5},
             "id": "dryer_finished"},
            {"trigger": "numeric_state", "entity_id": "sensor.torretumbler_power", "above": 15, "id": "dryer_started"},
            {"trigger": "state", "entity_id": "binary_sensor.tumbler_dor", "from": "on", "to": "off", "id": "dryer_opened"},
            {"trigger": "numeric_state", "entity_id": ["sensor.vaskemaskine_power"], "below": 4, "for": {"minutes": 5},
             "id": "washer_finished"},
            {"trigger": "numeric_state", "entity_id": "sensor.vaskemaskine_power", "above": 10, "id": "washer_started"},
            {"trigger": "state", "entity_id": "binary_sensor.vaskemaskine_lage_contact", "from": "on", "to": "off",
             "id": "washer_opened"},
            {"trigger": "state", "entity_id": "sensor.vaskestatus", "id": "price_change"}],
        "conditions": [{"condition": "template",
                        "value_template": "{{ is_state('person.a', 'home') or is_state('device_tracker.b', 'home') }}"}],
        "actions": [{"choose": [
            {"conditions": [{"condition": "trigger", "id": "price_change"},
                            {"condition": "state", "entity_id": "input_boolean.vaskemaskine", "state": "off"},
                            {"condition": "template", "value_template":
                             "{{ states('sensor.torretumbler_power') | float(0) < 10 and states('sensor.vaskemaskine_power') | float(0) < 10 }}"},
                            {"condition": "template", "value_template":
                             "{{ is_state('media_player.tv', 'on') or is_state('sun.sun', 'below_horizon') }}"},
                            {"condition": "state", "entity_id": "binary_sensor.stue_presence", "state": "on"}],
             "sequence": [{"choose": [
                 {"conditions": [{"condition": "state", "entity_id": "sensor.vaskestatus", "state": "Billig"}],
                  "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
                                "data": {"color_name": "blue", "brightness_pct": 60}}]},
                 {"conditions": [{"condition": "state", "entity_id": "sensor.vaskestatus", "state": "Dyr"}],
                  "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
                                "data": {"color_name": "red", "brightness_pct": 30}}]}],
                 "default": [{"action": "light.turn_off", "target": {"entity_id": "light.bordlampe"}}]}]},
            {"conditions": [{"condition": "trigger", "id": ["washer_finished", "dryer_finished", "washer_opened",
                                                             "dryer_opened", "washer_started", "dryer_started"]}],
             "sequence": [
                 {"action": "input_boolean.turn_{{ 'on' if is_start else 'off' }}",
                  "target": {"entity_id": "input_boolean.{{ 'vaskemaskine' }}"}},
                 {"choose": [{"conditions": [{"condition": "template", "value_template": "{{ is_open }}"}],
                              "sequence": [{"action": "light.turn_off", "target": {"entity_id": "light.bordlampe"}}]}],
                  "default": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"}, "data": {
                      "color_name": "{% if is_finished and ran %}\n  {{ 'green' if 'washer' in trigger.id else 'purple' }}\n"
                                    "{% elif is_start %}\n  red\n{% else %} red {% endif %}\n",
                      "brightness_pct": "{% if is_finished and ran %} 60   {% elif is_start %} 60 {% else %} 30 {% endif %}"}}]}]},
            {"conditions": [{"condition": "trigger", "id": ["price_change"]}],
             "sequence": [{"action": "switch.turn_{{ 'on' }}", "target": {"entity_id": "switch.vaskemaskine"}}]}]}]}


def test_signal_lamp_learned_exactly():
    ls = learn.learn([FULL]).lamp_signal
    assert ls["lamp"] == "light.bordlampe" and ls["people"] == ["device_tracker.b", "person.a"]
    p = ls["price"]
    assert p["entity"] == "sensor.vaskestatus" and p["default_off"]
    assert p["levels"] == {"Billig": {"hs": [240.0, 100.0], "pct": 60}, "Dyr": {"hs": [0.0, 100.0], "pct": 30}}
    assert p["power_below"] == {"sensor.torretumbler_power": 10.0, "sensor.vaskemaskine_power": 10.0}
    assert p["tv_or_dark"] == {"tv": ["media_player.tv"], "dark": True} and p["presence"] == ["binary_sensor.stue_presence"]
    w, d = ls["machines"]["washer"], ls["machines"]["dryer"]
    assert (w["power"], w["below"], w["for_min"], w["above"], w["door"]) == (
        "sensor.vaskemaskine_power", 4.0, 5.0, 10.0, "binary_sensor.vaskemaskine_lage_contact")
    assert w["done_hs"] == [120.0, 100.0] and d["done_hs"] == [277.0, 87.0]  # green washer, purple dryer
    assert w["start_hs"] == [0.0, 100.0] and (w["done_pct"], w["start_pct"]) == (60, 60)


@pytest.fixture
async def lamp(hass, tmp_path, freezer):
    freezer.move_to("2026-12-14 18:00:00+00:00")
    add(hass, "light.bordlampe", "Stue", **COLOUR)
    add(hass, "binary_sensor.stue_presence", "Stue", "on", device_class="presence")
    for e, v in (("sensor.vaskemaskine_power", "0"), ("sensor.torretumbler_power", "0"),
                 ("binary_sensor.vaskemaskine_lage_contact", "off"), ("binary_sensor.tumbler_dor", "off"),
                 ("sensor.vaskestatus", "Normal"), ("person.a", "home"), ("media_player.tv", "off")):
        hass.states.async_set(e, v)
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -10})
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump([FULL], allow_unicode=True))
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    entry = await setup(hass, tmp_path)
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.glow_pilot_stue"}, blocking=True)
    await hass.async_block_till_done()
    return entry, calls


async def test_finished_colour_stays_until_the_door_opens(hass, lamp, freezer):
    entry, calls = lamp
    assert entry.runtime_data.signals.steady and "stue" not in entry.runtime_data.signals.lamps
    await _set(hass, "sensor.vaskemaskine_power", "800")
    assert calls["on"][-1].data == {"entity_id": ["light.bordlampe"], "hs_color": [0.0, 100.0], "brightness_pct": 60}
    await _set(hass, "sensor.vaskemaskine_power", "2")
    await _later(hass, freezer, 5 * 60 + 1)
    assert calls["on"][-1].data == {"entity_id": ["light.bordlampe"], "hs_color": [120.0, 100.0], "brightness_pct": 60}
    n_on = len(calls["on"])
    await _later(hass, freezer, 3600)
    assert len(calls["on"]) == n_on and not calls["off"]  # stays green: no pulses, nothing restored
    await _set(hass, "binary_sensor.vaskemaskine_lage_contact", "on")
    await _set(hass, "binary_sensor.vaskemaskine_lage_contact", "off")  # the lid opened: emptied
    assert calls["off"][-1].data == {"entity_id": ["light.bordlampe"]}


async def test_price_colour_turns_the_lamp_on_as_the_automation_did(hass, lamp):
    _, calls = lamp
    await _set(hass, "sensor.vaskestatus", "Billig")
    assert calls["on"][-1].data == {"entity_id": ["light.bordlampe"], "hs_color": [240.0, 100.0], "brightness_pct": 60}
    await _set(hass, "sensor.vaskestatus", "Dyr")
    assert calls["on"][-1].data == {"entity_id": ["light.bordlampe"], "hs_color": [0.0, 100.0], "brightness_pct": 30}
    await _set(hass, "sensor.vaskestatus", "Normal")
    assert calls["off"][-1].data == {"entity_id": ["light.bordlampe"]}
    n = len(calls["on"])
    await _set(hass, "binary_sensor.stue_presence", "off")  # nobody in the room: no price colour
    await _set(hass, "sensor.vaskestatus", "Billig")
    assert len(calls["on"]) == n
    await _set(hass, "binary_sensor.stue_presence", "on")
    hass.states.async_set("person.a", "not_home")  # nobody home: nothing at all
    await _set(hass, "sensor.vaskestatus", "Dyr")
    assert len(calls["on"]) == n


async def test_the_washer_automation_is_covered_but_its_power_switching_stays(hass, lamp):
    entry, _ = lamp
    from custom_components.glow_pilot import panel

    stue = next(r for r in panel.payload(hass, entry.runtime_data, {})["rooms"] if r["area_id"] == "stue")
    row = next(m for m in panel.migration(entry.runtime_data) if m["alias"] == "Vaskemaskine og Tørretumbler")
    assert row["covered_by"] == {"signals": True}
    assert [k for k in stue["kept"] if k["alias"] == "Vaskemaskine og Tørretumbler"] == [
        {"alias": "Vaskemaskine og Tørretumbler", "entity_id": None, "reason": "partly",
         "gaps": ["service:switch (switch.vaskemaskine)"]}]


async def test_room_page_gets_the_copied_facts(hass, gp):
    """The room page's sentences come from the payload: off per sensor, entry signal, levels, smart ways."""
    from custom_components.glow_pilot import panel

    entry, _ = gp
    rooms = {r["area_id"]: r for r in panel.payload(hass, entry.runtime_data, {})["rooms"]}
    v = rooms["vaskerum"]
    assert v["copy"]["sensor_off"] == {RADAR: 2.0, PIR: 10.0}
    assert v["copy"]["copied"] and v["copy"]["smart"] == []
    assert v["signal_info"]["entry"]["lights"] == ["light.vaskerum"]
    assert rooms["gang"]["copy"]["sun_below"] is not None


# ---------- the owner's signals stay on the owner's lamp ----------

@pytest.fixture
async def oscar(hass, tmp_path, freezer):
    """Live case: the washer automation colours the stue bordlampe; Oscar' room is in control without signals."""
    freezer.move_to("2026-12-14 18:00:00+00:00")
    add(hass, "light.bordlampe", "Stue", **COLOUR)
    add(hass, "binary_sensor.stue_presence", "Stue", "on", device_class="presence")
    add(hass, "light.oscar", "Oscar vaerelse", "on", **{**COLOUR, "brightness": 128})
    add(hass, "binary_sensor.oscar_presence", "Oscar vaerelse", "on", device_class="presence")
    for e, v in (("sensor.vaskemaskine_power", "0"), ("sensor.torretumbler_power", "0"),
                 ("binary_sensor.vaskemaskine_lage_contact", "off"), ("binary_sensor.tumbler_dor", "off"),
                 ("person.a", "home"), ("media_player.tv", "off")):
        hass.states.async_set(e, v)
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -10})
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump([FULL], allow_unicode=True))
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    entry = await setup(hass, tmp_path)
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.glow_pilot_oscar_vaerelse"},
                                   blocking=True)
    await hass.async_block_till_done()
    return entry, calls


def _oscar_calls(calls):
    return [c.data for c in calls["on"] if "light.oscar" in str(c.data.get("entity_id"))]


async def test_control_room_without_signals_switch_gets_no_price_colour(hass, oscar, freezer):
    entry, calls = oscar
    sig = entry.runtime_data.signals
    assert entry.runtime_data.is_control("oscar_vaerelse") and "oscar_vaerelse" not in sig.enabled
    assert sig.price != "sensor.vaskestatus"  # the owner's price status is no source of Glow Pilot's own
    # the price status restored at start-up, then a real change: still nothing on Oscar' lamp
    hass.states.async_set("sensor.vaskestatus", "Dyr")
    await hass.async_block_till_done()
    await _set(hass, "sensor.vaskestatus", "Normal")
    await _set(hass, "sensor.vaskestatus", "Dyr")
    await _set(hass, "sensor.vaskemaskine_power", "800")
    await _later(hass, freezer, 120)
    assert _oscar_calls(calls) == []


async def test_owner_lamp_still_shows_its_colours_but_not_on_a_restore(hass, oscar):
    entry, calls = oscar
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.glow_pilot_stue"}, blocking=True)
    hass.states.async_set("sensor.vaskestatus", "Dyr")  # restored at start-up: no colour by itself
    await hass.async_block_till_done()
    assert not [c for c in calls["on"] if c.data.get("entity_id") == ["light.bordlampe"]]
    await _set(hass, "sensor.vaskestatus", "Normal")
    await _set(hass, "sensor.vaskestatus", "Billig")
    assert [c for c in calls["on"] if c.data.get("entity_id") == ["light.bordlampe"] and c.data.get("hs_color")]
    await _set(hass, "sensor.vaskemaskine_power", "800")
    assert calls["on"][-1].data["entity_id"] == ["light.bordlampe"]
    assert _oscar_calls(calls) == []


async def test_generic_signals_need_the_switch(hass, oscar):
    entry, _ = oscar
    sig = entry.runtime_data.signals
    assert not sig.acts("oscar_vaerelse")
    await sig.async_set_enabled("oscar_vaerelse", True)
    assert sig.acts("oscar_vaerelse")
