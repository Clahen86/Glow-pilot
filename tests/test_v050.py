"""0.5.0: buttons and remotes, the TV evening, routines, smoke alarm light, mood scenes, Assist, rooms and nights."""

from datetime import timedelta

import pytest
import yaml
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from homeassistant.core import Event, HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import assist, buttons, learn, moods, routines
from custom_components.glow_pilot.buttons import Press, from_event_entity, from_hue, from_zha, parse
from custom_components.glow_pilot.const import STORE_KEY
from custom_components.glow_pilot.rooms import room_type

from .common import CT, DIM, add, setup

COL = {"supported_color_modes": ["color_temp", "hs"], "color_mode": "color_temp",
       "min_color_temp_kelvin": 2000, "max_color_temp_kelvin": 6500}
CLICK = ["multi_press_1", "multi_press_2", "multi_press_3", "long_press", "long_release"]
WHEEL = [f"multi_press_{i}" for i in range(1, 9)]
DUAL = ["multi_press_1", "multi_press_2", "long_press", "long_release"]
W = "event.stue_bilresa_scroll_wheel_button_"
BAD_W = "event.knap_bad_button_"


# ---------- the normaliser, one source at a time ----------

@pytest.mark.parametrize(("text", "expected"), [
    ("single", Press("press")), ("double", Press("double")), ("hold", Press("hold")), ("release", Press("release")),
    ("on", Press("press", hint="on")), ("off", Press("press", hint="off")), ("toggle", Press("press")),
    ("brightness_move_up", Press("hold", hint="up")), ("brightness_move_down", Press("hold", hint="down")),
    ("brightness_stop", Press("release")), ("brightness_step_up", Press("rotate_up", hint="up")),
    ("rotate_left", Press("rotate_down", hint="down")), ("rotate_right", Press("rotate_up", hint="up")),
    ("1_short_release", Press("press", channel=1)), ("2_double_press", Press("double", channel=2)),
    ("1_long_press", Press("hold", channel=1)), ("1_long_release", Press("release", channel=1)),
    ("on_press_release", Press("press", hint="on")), ("off_hold", Press("hold", hint="down")),
    ("up_hold_release", Press("release")),
    ("initial_press", None), ("", None), ("battery_low", None),
])
def test_parse_zigbee2mqtt_words(text, expected):
    assert parse(text) == expected


def test_event_entities():
    assert from_event_entity("multi_press_1", {}, None) == Press("press")
    assert from_event_entity("multi_press_2", {}, None) == Press("double")
    assert from_event_entity("long_press", {}, None) == Press("hold")
    assert from_event_entity("long_release", {}, None) == Press("release")
    # One direction of a BILRESA wheel: multi_press_N = N clicks.
    assert from_event_entity("multi_press_3", {}, "down") == Press("rotate_down", step=3, hint="down")
    # Hue rotary event entity.
    assert from_event_entity("repeat", {"direction": "clock_wise", "steps": 75}, None).kind == "rotate_up"
    assert from_event_entity("short_release", {}, None) == Press("press")
    assert from_event_entity("initial_press", {}, None) is None


def test_zha_and_hue_events():
    assert from_zha({"command": "on"}) == Press("press", hint="on")
    assert from_zha({"command": "toggle"}) == Press("press")
    assert from_zha({"command": "move_with_on_off", "args": [0, 83]}) == Press("hold", hint="up")
    assert from_zha({"command": "move", "args": [1, 83, 0, 0]}) == Press("hold", hint="down")
    assert from_zha({"command": "stop_with_on_off"}) == Press("release")
    assert from_zha({"command": "step", "args": [1, 64, 5]}) == Press("rotate_down", step=2, hint="down")
    assert from_zha({"command": "remote_button_double_press", "params": {"button": 2}}).kind == "double"
    assert from_hue({"type": "short_release", "subtype": 1}) == Press("press", channel=1)
    assert from_hue({"type": "long_press", "subtype": 4}) == Press("hold", channel=4)
    assert from_hue({"type": "initial_press", "subtype": 1}) is None


# ---------- learning from the owner's button automations ----------

OWNER = [
    {"id": "bilresa_sofa_toggle", "alias": "BILRESA - Sofa toggle (klik)",
     "triggers": [{"trigger": "state", "entity_id": W + "9", "not_to": ["unknown", "unavailable"]}],
     "actions": [{"action": "light.toggle", "target": {"entity_id": ["light.sofa_1", "light.sofa_2"]}}]},
    {"id": "bilresa_sofa_dim", "alias": "BILRESA - Sofa lysstyrke (drej)",
     "triggers": [{"trigger": "state", "entity_id": W + "7", "id": "scroll_up"},
                  {"trigger": "state", "entity_id": W + "8", "id": "scroll_down"}],
     "actions": [{"action": "light.turn_on", "target": {"entity_id": ["light.sofa_1", "light.sofa_2"]},
                  "data": {"brightness_pct": "{{ 50 }}"}}]},
    {"id": "1783244171413", "alias": "Badeværelse knap tænd/sluk", "use_blueprint": {
        "path": "Skaronator/ikea-bilresa-dual-button.yaml", "input": {
            "button1_event": [BAD_W + "1"], "button2_event": [BAD_W + "2"],
            "button1_single": [{"action": "light.turn_on", "target": {"entity_id": "light.bad"}}],
            "button2_single": [{"action": "light.turn_off", "target": {"entity_id": "light.bad"}}],
            "button1_while_holding": [{"action": "light.turn_on", "target": {"entity_id": "light.bad"},
                                       "data": {"brightness_step_pct": 10}}],
            "button2_while_holding": [{"action": "light.turn_on", "target": {"entity_id": "light.bad"},
                                       "data": {"brightness_step_pct": -10}}]}}},
    {"id": "1761759266724", "alias": "Sofa lys Tænd/sluk", "use_blueprint": {
        "path": "damru/ikea-rodret_E2201_ZHA-Z2M_control-light.yaml",
        "input": {"remote_name": "Kontakt stue", "base_topic": "zigbee2mqtt_sensor", "light": "light.loft"}}},
    {"id": "freja", "alias": "Freja LED", "triggers": [
        {"trigger": "device", "domain": "mqtt", "device_id": "dev_freja", "type": "action",
         "subtype": "1_short_release", "id": "ON"}],
     "actions": [{"choose": [{"conditions": [{"condition": "trigger", "id": "ON"}],
                              "sequence": [{"action": "switch.turn_on", "target": {"entity_id": "switch.led"}}]}]}]},
    {"id": "temp", "alias": "Stue termostat knap 3", "triggers": [
        {"trigger": "state", "entity_id": "event.stue_termostat_button_3"}],
     "actions": [{"action": "climate.set_temperature", "target": {"entity_id": "climate.stue"}}]},
    {"id": "1733509754935", "alias": "Tv aften Samlet", "triggers": [
        {"trigger": "state", "entity_id": ["media_player.hisense_television"], "to": "on", "id": "tv_on"},
        {"trigger": "time", "at": "18:00:00", "id": "klokken_18"}],
     "actions": [{"choose": [{"conditions": [{"condition": "or", "conditions": [
         {"condition": "state", "entity_id": "media_player.hisense_television", "state": "on"},
         {"condition": "trigger", "id": "klokken_18"}]}], "sequence": [
         {"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
          "data": {"rgb_color": [255, 0, 0], "brightness_pct": 100}},
         {"action": "light.turn_on", "target": {"entity_id": ["light.sofa_1", "light.sofa_2"]},
          "data": {"brightness_pct": 10, "color_temp_kelvin": 2200, "transition": 2}}]}]}]},
    {"id": "1768901728266", "alias": "Oscar - Godnat rutine (Dæmp og sluk)",
     "triggers": [{"trigger": "time", "at": "22:30:00", "id": "start_daemp"},
                  {"trigger": "time", "at": "23:30:00", "id": "sluk_helt"}],
     "conditions": [{"condition": "state", "entity_id": "person.oscar", "state": "home"}],
     "actions": [{"choose": [
         {"conditions": [{"condition": "trigger", "id": "start_daemp"}], "sequence": [
             {"action": "light.turn_on", "target": {"entity_id": "light.oscar"},
              "data": {"brightness_pct": 10, "transition": 3600}}]},
         {"conditions": [{"condition": "trigger", "id": "sluk_helt"}], "sequence": [
             {"action": "light.turn_off", "target": {"entity_id": "light.oscar"}}]}]}]},
    {"id": "1757797322002", "alias": "Blink alt lys røgalarm", "triggers": [
        {"trigger": "state", "entity_id": "binary_sensor.rogalarm_gang", "to": "on"}],
     "actions": [{"repeat": {"count": 10, "sequence": [
         {"action": "light.turn_on", "target": {"entity_id": ["light.sofa_1"]}, "data": {"brightness": 255}},
         {"delay": "00:00:01"},
         {"action": "light.turn_off", "target": {"entity_id": ["light.sofa_1"]}},
         {"delay": "00:00:01"}]}}]},
]


def test_learn_from_owner_automations():
    res = learn.learn(OWNER)
    toggle = res.buttons[(W + "9", None)]
    assert toggle.lights == {"light.sofa_1", "light.sofa_2"} and toggle.roles == {"press": "toggle"}
    assert res.buttons[(W + "7", None)].roles == {"rotate": "up", "hold": "up"}
    assert res.buttons[(W + "8", None)].roles["rotate"] == "down"
    assert res.buttons[(BAD_W + "1", None)].roles == {"press": "on", "hold": "up"}
    assert res.buttons[(BAD_W + "2", None)].roles == {"press": "off", "hold": "down"}
    assert res.buttons[("z2m:Kontakt stue", None)].lights == {"light.loft"}
    assert res.mqtt_bases == {"zigbee2mqtt_sensor"}
    assert res.other_use == {"event.stue_termostat_button_3": "Stue termostat knap 3"}
    # A LED strip on a plug, switched by a button, is a lamp too (the owner's way is copied)
    assert res.buttons[("dev_freja", 1)].lights == {"switch.led"}
    assert res.buttons[("dev_freja", 1)].roles == {"press": "on"}
    assert res.film == {"light.bordlampe": {"rgb_color": [255, 0, 0], "brightness_pct": 100},
                        "light.sofa_1": {"brightness_pct": 10, "color_temp_kelvin": 2200},
                        "light.sofa_2": {"brightness_pct": 10, "color_temp_kelvin": 2200}}
    assert res.bedtime == [{"alias": "Oscar - Godnat rutine (Dæmp og sluk)", "lights": ["light.oscar"],
                            "start": 22.5, "fade_s": 3600.0, "off": 23.5, "pct": 10, "persons": ["person.oscar"]}]
    assert res.smoke_autos == ["Blink alt lys røgalarm"] and res.smoke_blink


# ---------- the house ----------

def device(hass, name, area, model, platform="matter"):
    entry = MockConfigEntry(domain=platform)
    entry.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={(platform, name)},
                                                 name=name, model=model)
    area_id = ar.async_get(hass).async_get_or_create(area).id
    dr.async_get(hass).async_update_device(dev.id, area_id=area_id)
    return dev


def event_entity(hass, entity_id, dev, types):
    obj = entity_id.split(".")[1]
    er.async_get(hass).async_get_or_create("event", "matter", obj, suggested_object_id=obj, device_id=dev.id)
    hass.states.async_set(entity_id, "unknown", {"event_types": types})


def house(hass):
    add(hass, "light.sofa_1", "Stue", "off", **COL)
    add(hass, "light.sofa_2", "Stue", "off", **DIM)
    add(hass, "light.bordlampe", "Stue", "off", **{**COL, "friendly_name": "Bordlampe"})
    add(hass, "light.loft", "Stue", "off")  # on/off only
    add(hass, "media_player.hisense_television", "Stue", "off", device_class="tv")
    add(hass, "binary_sensor.stue_motion", "Stue", device_class="motion")
    add(hass, "light.bad", "Badeværelse", "off", **CT)
    add(hass, "binary_sensor.bad_motion", "Badeværelse", device_class="motion")
    add(hass, "light.oscar", "oscar værelse", "off", **CT)
    add(hass, "binary_sensor.oscar_presence", "oscar værelse", device_class="presence")
    add(hass, "light.freja", "Freja & Ida", "off", **CT)
    add(hass, "binary_sensor.freja_presence", "Freja & Ida", device_class="presence")
    add(hass, "light.anders", "Anders værelse", "off", **CT)
    add(hass, "binary_sensor.anders_motion", "Anders værelse", device_class="motion")
    add(hass, "light.kitchen", "Køkken", "off", **CT)
    add(hass, "binary_sensor.rogalarm_gang", "Køkken", device_class="smoke")
    hass.states.async_set("person.freja", "home", {"friendly_name": "Freja"})
    hass.states.async_set("person.ida", "home", {"friendly_name": "Ida"})
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -20})
    wheel = device(hass, "Stue BILRESA scroll wheel", "Stue", "BILRESA scroll wheel")
    for i in range(1, 10):
        event_entity(hass, f"{W}{i}", wheel, CLICK if i % 3 == 0 else WHEEL)
    dual = device(hass, "Knap badeværelse", "Badeværelse", "BILRESA dual button")
    event_entity(hass, BAD_W + "1", dual, DUAL)
    event_entity(hass, BAD_W + "2", dual, DUAL)
    loose = device(hass, "Køkken knap", "Køkken", "BILRESA dual button")
    event_entity(hass, "event.koekken_knap_button_1", loose, DUAL)
    w100 = device(hass, "Stue termostat", "Stue", "Aqara Climate Sensor W100")
    event_entity(hass, "event.stue_termostat_button_4", w100, DUAL)


@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-12-13 19:00:00+00:00")
    house(hass)
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump(OWNER, allow_unicode=True))
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off"),
             "all": []}
    hass.bus.async_listen("call_service", lambda ev: ev.data["domain"] == "light" and calls["all"].append(
        (ev.data["service"], ev.data["service_data"])))
    entry = await setup(hass, tmp_path)
    return entry, calls


async def later(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def setstate(hass, eid, state, attrs=None):
    hass.states.async_set(eid, state, attrs if attrs is not None else hass.states.get(eid).attributes)
    await hass.async_block_till_done()


PUSHES = [0]


async def push(hass, eid, event_type, freezer=None):
    attrs = {**hass.states.get(eid).attributes, "event_type": event_type}
    PUSHES[0] += 1
    hass.states.async_set(eid, f"{dt_util.utcnow().isoformat()}#{PUSHES[0]}", attrs)
    await hass.async_block_till_done()


async def switch(hass, entity_id, on=True):
    await hass.services.async_call("switch", "turn_on" if on else "turn_off", {"entity_id": entity_id}, blocking=True)
    await hass.async_block_till_done()


def sent(calls):
    """Every light call in the order it was made."""
    return calls["all"]


# ---------- rooms and nights ----------

@pytest.mark.parametrize(("name", "kind"), [
    ("Anders værelse", "bedroom"), ("oscar værelse", "bedroom"), ("Noah værelse", "bedroom"),
    ("Krea værelse", "other"), ("Vaskerum", "other"), ("Træningsrum", "other"), ("Freja & Ida", "other"),
    ("Badeværelse", "bathroom"), ("Børneværelse", "kids"),
])
def test_room_type_someones_room(name, kind):
    assert room_type(name) == kind


async def test_kids_rooms_are_bedrooms_and_dark_at_night(hass, gp, freezer):
    entry, calls = gp
    engine = entry.runtime_data
    assert engine.disc.areas["freja_ida"].room == "bedroom"
    assert engine.room_source["freja_ida"] == "a person's name"
    assert engine.disc.areas["anders_vaerelse"].room == "bedroom"
    assert engine.disc.areas["oscar_vaerelse"].room == "bedroom"
    for a in ("freja_ida", "anders_vaerelse"):
        await switch(hass, f"switch.glow_pilot_{a}")
    freezer.move_to("2026-12-14 02:00:00+00:00")
    await setstate(hass, "binary_sensor.freja_presence", "on")
    await setstate(hass, "binary_sensor.anders_motion", "on")
    assert calls["on"] == []
    assert "night in a bedroom" in hass.states.get("sensor.glow_pilot_anders_vaerelse_last_decision").attributes[
        "reason"]


async def test_set_room_type_overrides(hass, gp, hass_storage):
    entry, _ = gp
    await hass.services.async_call("glow_pilot", "set_room_type", {"area_id": "anders_vaerelse", "type": "kids"},
                                   blocking=True)
    await hass.async_block_till_done()
    assert entry.runtime_data.disc.areas["anders_vaerelse"].room == "kids"
    attrs = hass.states.get("switch.glow_pilot_anders_vaerelse").attributes
    assert attrs["room_type"] == "kids" and attrs["room_type_source"] == "set by you"
    assert hass_storage[STORE_KEY]["data"]["room_types"] == {"anders_vaerelse": "kids"}
    await hass.services.async_call("glow_pilot", "set_room_type", {"area_id": "anders_vaerelse", "type": "auto"},
                                   blocking=True)
    assert entry.runtime_data.disc.areas["anders_vaerelse"].room == "bedroom"


async def test_night_window_learned_and_set(hass, tmp_path, freezer):
    freezer.move_to("2026-12-13 22:15:00+00:00")
    add(hass, "light.gang", "Gang", "off", **CT)
    add(hass, "binary_sensor.gang_motion", "Gang", device_class="motion")
    auto = [{"id": "g", "alias": "Gang lys", "triggers": [
        {"trigger": "state", "entity_id": "binary_sensor.gang_motion", "to": "on"}],
        "actions": [{"choose": [{"conditions": [{"condition": "time", "after": "22:00:00", "before": "07:00:00"}],
                                 "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.gang"},
                                               "data": {"brightness_pct": 5}}]}],
                     "default": [{"action": "light.turn_on", "target": {"entity_id": "light.gang"},
                                  "data": {"brightness_pct": 80}}]}]}]
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump(auto))
    calls = async_mock_service(hass, "light", "turn_on")
    entry = await setup(hass, tmp_path)
    attrs = hass.states.get("switch.glow_pilot_gang").attributes
    assert (attrs["night_start"], attrs["night_end"], attrs["night_source"]) == ("22:00", "07:00", "learned")
    await switch(hass, "switch.glow_pilot_gang")
    await setstate(hass, "binary_sensor.gang_motion", "on")
    assert calls[-1].data["brightness_pct"] == 5  # 22:15 is night here (learned window): the automation's 5 %
    await hass.services.async_call("glow_pilot", "set_night", {"start": "23:30", "end": "05:00"}, blocking=True)
    attrs = hass.states.get("switch.glow_pilot_gang").attributes
    assert (attrs["night_start"], attrs["night_source"]) == ("23:30", "set for the house")
    await hass.services.async_call("glow_pilot", "set_night", {"area_id": "gang", "start": "21:00", "end": "06:30"},
                                   blocking=True)
    attrs = hass.states.get("switch.glow_pilot_gang").attributes
    assert (attrs["night_start"], attrs["night_end"], attrs["night_source"]) == ("21:00", "06:30", "set for the room")
    assert entry.runtime_data.nights == {"*": [23.5, 5.0], "gang": [21.0, 6.5]}


# ---------- buttons ----------

async def test_remotes_mapped(hass, gp):
    entry, _ = gp
    b = entry.runtime_data.buttons
    wheel = b.by_entity[W + "1"]
    assert b.remotes[wheel].entities[W + "1"] == (1, "up") and b.remotes[wheel].entities[W + "8"] == (3, "down")
    assert b.remotes[wheel].entities[W + "9"] == (3, None)
    m = b.mappings[(wheel, 3)]
    assert m.lights == ["light.sofa_1", "light.sofa_2"] and m.binding is not None
    assert b.mappings[(wheel, 1)].binding is None  # zone 1 not in the owner's automations: the room's lights
    loose = b.by_entity["event.koekken_knap_button_1"]
    assert b.mappings[(loose, None)].lights == ["light.kitchen"]  # no automation: the area's lights
    assert b.unmapped["Stue termostat"].startswith("not a remote")
    assert hass.states.get("switch.glow_pilot_stue_buttons").state == "off"
    assert hass.states.get("switch.glow_pilot_badevaerelse_buttons") is not None


async def test_shadow_only_logs_until_buttons_switch(hass, gp):
    _, calls = gp
    await push(hass, W + "9", "multi_press_1")
    assert calls["on"] == calls["off"] == []
    dec = hass.states.get("sensor.glow_pilot_stue_last_decision")
    assert dec.state == "button" and dec.attributes["reason"].startswith("would toggle")
    imp = hass.states.get("sensor.glow_pilot_import").attributes
    assert "BILRESA - Sofa toggle (klik)" in imp["not_covered"] and not imp["covered_by_buttons"]
    await switch(hass, "switch.glow_pilot_stue_buttons")
    await push(hass, W + "9", "multi_press_1")
    on = [d for s, d in sent(calls) if s == "turn_on"]
    assert {tuple(d["entity_id"]) for d in on} == {("light.sofa_1",), ("light.sofa_2",)}
    assert on[0]["brightness_pct"] == 70  # evening, living room: circadian
    imp = hass.states.get("sensor.glow_pilot_import").attributes
    assert imp["covered_by_buttons"]["BILRESA - Sofa toggle (klik)"] == ["Stue"]
    assert "BILRESA - Sofa toggle (klik)" not in imp["not_covered"]
    # The lights are now set by hand: motion leaves them alone.
    assert entry_engine(hass).lights["light.sofa_1"].hold_until is not None


def entry_engine(hass):
    return hass.config_entries.async_entries("glow_pilot")[0].runtime_data


async def test_press_toggles_off_and_double_cycles_moods(hass, gp):
    _, calls = gp
    await switch(hass, "switch.glow_pilot_stue_buttons")
    await setstate(hass, "light.sofa_1", "on", {**COL, "brightness": 128})
    await push(hass, W + "9", "multi_press_1")
    assert sent(calls)[-1] == ("turn_off", {"entity_id": ["light.sofa_1", "light.sofa_2"]})
    await push(hass, W + "9", "multi_press_2")
    assert entry_engine(hass).active_mood["stue"] == "cosy"
    await push(hass, W + "9", "multi_press_2")
    assert entry_engine(hass).active_mood["stue"] == "film"


async def test_rotate_dims_by_clicks_and_capabilities(hass, gp):
    _, calls = gp
    await switch(hass, "switch.glow_pilot_stue")  # control mode: buttons act too
    await setstate(hass, "light.sofa_1", "on", {**COL, "brightness": 128})
    await push(hass, W + "7", "multi_press_2")  # zone 3 up, 2 clicks
    assert sent(calls)[-1] == ("turn_on", {"entity_id": ["light.sofa_1", "light.sofa_2"], "brightness_step_pct": 24})
    await push(hass, W + "8", "multi_press_1")  # down one click: from 50 % to 38 %, never below 1 %
    assert sent(calls)[-1] == ("turn_on", {"entity_id": ["light.sofa_1"], "brightness_pct": 38})
    # Zone 1 (no automation): the room's dimmable lights only, the on/off loft light is left out.
    await push(hass, W + "1", "multi_press_1")
    assert sent(calls)[-1][1]["entity_id"] == ["light.bordlampe", "light.sofa_1", "light.sofa_2"]


async def test_dual_button_learned_roles_and_hold(hass, gp, freezer):
    _, calls = gp
    await switch(hass, "switch.glow_pilot_badevaerelse_buttons")
    await push(hass, BAD_W + "1", "multi_press_1")
    assert sent(calls)[-1][0] == "turn_on" and sent(calls)[-1][1]["entity_id"] == ["light.bad"]
    await setstate(hass, "light.bad", "on", {**CT, "brightness": 255})
    await push(hass, BAD_W + "1", "multi_press_1")  # learned: button 1 = on, not toggle
    assert sent(calls)[-1][0] == "turn_on"
    await push(hass, BAD_W + "2", "long_press")
    n = len(sent(calls))
    assert sent(calls)[-1] == ("turn_on", {"entity_id": ["light.bad"], "brightness_pct": 90})
    await later(hass, freezer, 0.6)
    assert len(sent(calls)) == n + 1  # holding keeps stepping
    await push(hass, BAD_W + "2", "long_release")
    await later(hass, freezer, 2)
    assert len(sent(calls)) == n + 1
    await push(hass, BAD_W + "2", "multi_press_1")
    assert sent(calls)[-1] == ("turn_off", {"entity_id": ["light.bad"]})


async def test_owner_automation_still_on_wins(hass, gp):
    _, calls = gp
    await switch(hass, "switch.glow_pilot_badevaerelse_buttons")
    hass.states.async_set("automation.badevaerelse_knap", "on", {"id": "1783244171413",
                                                                   "friendly_name": "Badeværelse knap tænd/sluk"})
    await push(hass, BAD_W + "1", "multi_press_1")
    assert calls["on"] == []
    assert "still handles it" in hass.states.get("sensor.glow_pilot_badevaerelse_last_decision").attributes["reason"]


async def test_zha_hue_and_z2m_sources(hass, gp):
    entry, calls = gp
    engine = entry_engine(hass)
    await switch(hass, "switch.glow_pilot_kokken")
    zha = device(hass, "Køkken dimmer", "Køkken", "TRADFRI remote control", platform="zha")
    hass.bus.async_fire("zha_event", {"device_id": zha.id, "command": "on"})
    await hass.async_block_till_done()
    assert sent(calls)[-1][1]["entity_id"] == ["light.kitchen"]
    hue = device(hass, "Køkken Hue dimmer", "Køkken", "Hue dimmer switch", platform="hue")
    await setstate(hass, "light.kitchen", "on", {**CT, "brightness": 200})
    hass.bus.async_fire("hue_event", {"device_id": hue.id, "type": "short_release", "subtype": 1})
    await hass.async_block_till_done()
    assert sent(calls)[-1] == ("turn_off", {"entity_id": ["light.kitchen"]})
    # Zigbee2MQTT: the RODRET from the owner's blueprint, by its friendly name on the action topic.
    rodret = device(hass, "Kontakt stue", "Stue", "RODRET wireless dimmer", platform="mqtt")
    engine.buttons.refresh()
    await switch(hass, "switch.glow_pilot_stue")
    assert engine.buttons.z2m_names["Kontakt stue"] == rodret.id
    engine.buttons.z2m_action("Kontakt stue", "on")
    await hass.async_block_till_done()
    assert calls["on"][-1].data == {"entity_id": ["light.loft"]}  # an on/off light: just on
    engine.buttons.z2m_action("Kontakt stue", "off")
    await hass.async_block_till_done()
    assert calls["off"][-1].data == {"entity_id": ["light.loft"]}


# ---------- TV ----------

async def test_tv_film_with_owner_levels_and_back(hass, gp, freezer):
    _, calls = gp
    await switch(hass, "switch.glow_pilot_stue")
    await setstate(hass, "light.sofa_1", "on", {**COL, "brightness": 200, "color_temp_kelvin": 3000})
    await setstate(hass, "media_player.hisense_television", "on")
    engine = entry_engine(hass)
    assert engine.active_mood["stue"] == "film"
    on = {d["entity_id"][0]: d for s, d in sent(calls) if s == "turn_on"}
    # colour bulbs get the film colours (the owner's evening was made before they could do colour): the table lamp a
    # low warm glow, the spots deep blue/purple
    assert on["light.bordlampe"]["brightness_pct"] == 15 and "rgb_color" not in on["light.bordlampe"]
    assert on["light.sofa_1"]["brightness_pct"] == 8 and on["light.sofa_1"]["hs_color"] in (moods.BLUE, moods.PURPLE)
    assert "light.loft" not in on  # not in the owner's TV evening: left alone
    imp = hass.states.get("sensor.glow_pilot_import").attributes
    assert imp["covered_by_tv"] == ["Tv aften Samlet"]
    calls["on"].clear()
    await setstate(hass, "media_player.hisense_television", "off")
    await later(hass, freezer, 60)
    assert engine.active_mood["stue"] == "film"
    await later(hass, freezer, 61)
    assert "stue" not in engine.active_mood
    back = {c.data["entity_id"][0]: c.data for c in calls["on"]}
    assert back["light.sofa_1"]["brightness"] == 200 and back["light.sofa_1"]["color_temp_kelvin"] == 3000
    assert ("turn_off", {"entity_id": ["light.bordlampe"]}) in sent(calls)


async def test_tv_leaves_a_fresh_mood_and_shadow_logs(hass, gp, freezer):
    _, calls = gp
    await hass.services.async_call("glow_pilot", "set_mood", {"area_id": "stue", "mood": "dinner"}, blocking=True)
    await setstate(hass, "media_player.hisense_television", "on")
    assert entry_engine(hass).active_mood["stue"] == "dinner"
    await setstate(hass, "media_player.hisense_television", "off")
    await later(hass, freezer, 31 * 60)
    n = len(calls["on"])
    await setstate(hass, "media_player.hisense_television", "on")  # shadow mode: only logged
    assert len(calls["on"]) == n
    assert "would" in hass.states.get("sensor.glow_pilot_stue_last_decision").attributes["reason"]


# ---------- routines ----------

async def test_bedtime_fade_learned_and_run(hass, gp, freezer):
    _, calls = gp
    attrs = hass.states.get("switch.glow_pilot_oscar_vaerelse").attributes
    assert attrs["bedtime"] == {"start": "22:30", "fade_min": 60, "off": "23:30", "pct": 10,
                                "from": "Oscar - Godnat rutine (Dæmp og sluk)"}
    await switch(hass, "switch.glow_pilot_oscar_vaerelse")
    await setstate(hass, "light.oscar", "on", {**CT, "brightness": 255})
    freezer.move_to("2026-12-13 22:30:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    await later(hass, freezer, 30 * 60)
    mid = [c.data["brightness_pct"] for c in calls["on"] if c.data["entity_id"] == ["light.oscar"]]
    assert 50 <= mid[-1] <= 60  # half way from 100 % to 10 %
    await later(hass, freezer, 30 * 60)
    assert ("turn_off", {"entity_id": ["light.oscar"]}) in sent(calls)
    imp = hass.states.get("sensor.glow_pilot_import").attributes
    assert imp["covered_by_bedtime"] == {"Oscar - Godnat rutine (Dæmp og sluk)": "oscar værelse"}


async def test_bedtime_skipped_when_nobody_home(hass, gp, freezer):
    _, calls = gp
    await switch(hass, "switch.glow_pilot_oscar_vaerelse")
    await setstate(hass, "light.oscar", "on", {**CT, "brightness": 255})
    hass.states.async_set("zone.home", "0")
    freezer.move_to("2026-12-13 22:30:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    await later(hass, freezer, 120)
    assert calls["on"] == []


def test_wake_and_fade_levels():
    assert routines.wake_level(0, 100, 4000) == (1, 2200)
    pct, k = routines.wake_level(10, 100, 4000)
    assert 20 < pct < 30 and k == 3100  # slow at first
    assert routines.wake_level(20, 100, 4000) == (100, 4000)
    assert routines.fade_level(1800, 3600, 100, 10) == 55


async def test_wakeup_sunrise(hass, gp, freezer, hass_storage):
    _, calls = gp
    await switch(hass, "switch.glow_pilot_anders_vaerelse")
    await hass.services.async_call("glow_pilot", "set_wakeup",
                                   {"area_id": "anders_vaerelse", "time": "06:30", "days": ["mon", "tue"]},
                                   blocking=True)
    assert hass_storage[STORE_KEY]["data"]["wakeup"] == {"anders_vaerelse": {"time": "06:30", "days": ["mon", "tue"]}}
    assert hass.states.get("switch.glow_pilot_anders_vaerelse").attributes["wakeup"]["time"] == "06:30"
    freezer.move_to("2026-12-14 06:10:00+00:00")  # a Monday
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    first = [c.data for c in calls["on"] if c.data["entity_id"] == ["light.anders"]]
    assert first[0]["brightness_pct"] == 1 and first[0]["color_temp_kelvin"] == 2200
    await later(hass, freezer, 20 * 60)
    last = [c.data for c in calls["on"] if c.data["entity_id"] == ["light.anders"]][-1]
    assert last["brightness_pct"] == 100 and last["color_temp_kelvin"] == 4000
    calls["on"].clear()
    freezer.move_to("2026-12-16 06:10:00+00:00")  # Wednesday: not chosen
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert calls["on"] == []


async def test_away_lights(hass, gp, freezer):
    entry, calls = gp
    engine = entry.runtime_data
    engine.routines.rng.seed(1)
    await switch(hass, "switch.glow_pilot_kokken")
    hass.states.async_set("zone.home", "0")
    await hass.async_block_till_done()
    for _ in range(12):
        await later(hass, freezer, 60)
    assert engine.routines.away["light"] == "light.kitchen"
    assert [c.data["entity_id"] for c in calls["on"]] == [["light.kitchen"]]  # only control-mode rooms
    await setstate(hass, "light.kitchen", "on", {**CT, "brightness": 150})
    hass.states.async_set("zone.home", "1")
    await hass.async_block_till_done()
    assert engine.routines.away == {}  # someone home: stops at once
    assert "came home" in hass.states.get("sensor.glow_pilot_kokken_last_decision").attributes["reason"]


async def test_away_light_goes_off_and_never_after_2330(hass, gp, freezer):
    entry, calls = gp
    engine = entry.runtime_data
    await switch(hass, "switch.glow_pilot_kokken")
    hass.states.async_set("zone.home", "0")
    freezer.move_to("2026-12-13 23:20:00+00:00")
    for _ in range(15):
        await later(hass, freezer, 60)
        if engine.routines.away:
            await setstate(hass, "light.kitchen", "on", {**CT, "brightness": 150})
    assert engine.routines.away == {}
    n = len(calls["on"])
    for _ in range(5):
        await later(hass, freezer, 60)
    assert len(calls["on"]) == n


async def test_smoke_alarm_all_modes_blinks_then_stays(hass, gp, freezer):
    entry, calls = gp
    engine = entry.runtime_data
    assert hass.states.get("switch.glow_pilot_smoke_alarm_light").state == "on"
    await setstate(hass, "light.bad", "on", {**CT, "brightness": 30})
    engine.lights["light.bad"].hold_until = dt_util.utcnow() + timedelta(minutes=30)  # held by hand: overridden
    await setstate(hass, "binary_sensor.rogalarm_gang", "on")
    await later(hass, freezer, 7)
    offs = [c for c in calls["off"]]
    assert len(offs) == routines.SMOKE_BLINKS  # learned: the owner blinks
    last = {c.data["entity_id"][0]: c.data for c in calls["on"]}
    assert last["light.bad"] == {"entity_id": ["light.bad"], "brightness_pct": 100, "color_temp_kelvin": 4000}
    assert last["light.sofa_1"]["color_temp_kelvin"] == 6500 and last["light.sofa_2"]["brightness_pct"] == 100
    assert last["light.loft"] == {"entity_id": ["light.loft"]}
    assert hass.states.get("sensor.glow_pilot_stue_last_decision").state == "alarm"
    # Nothing switches them off while the alarm lasts, not even an empty room.
    await setstate(hass, "binary_sensor.bad_motion", "on")
    await setstate(hass, "binary_sensor.bad_motion", "off")
    await later(hass, freezer, 30 * 60)
    assert len(calls["off"]) == routines.SMOKE_BLINKS
    imp = hass.states.get("sensor.glow_pilot_import").attributes
    assert imp["covered_by_smoke_alarm"] == ["Blink alt lys røgalarm"]


async def test_smoke_switch_off_does_nothing(hass, gp):
    _, calls = gp
    await switch(hass, "switch.glow_pilot_smoke_alarm_light", False)
    await setstate(hass, "binary_sensor.rogalarm_gang", "on")
    assert calls["on"] == []


# ---------- scenes, Assist and mood persistence ----------

async def test_mood_scenes(hass, gp):
    _, calls = gp
    st = hass.states.get("scene.glow_pilot_stue_cosy")
    assert st.name == "Cosy"
    assert er.async_get(hass).async_get("scene.glow_pilot_stue_cosy").area_id == "stue"
    await hass.services.async_call("scene", "turn_on", {"entity_id": "scene.glow_pilot_stue_cosy"}, blocking=True)
    await hass.async_block_till_done()
    assert entry_engine(hass).active_mood["stue"] == "cosy"
    from homeassistant.components.homeassistant.exposed_entities import DEFAULT_EXPOSED_DOMAINS

    assert "scene" in DEFAULT_EXPOSED_DOMAINS


async def test_scene_names_follow_language(hass, tmp_path, freezer):
    await hass.config.async_update(language="da")
    house(hass)
    await setup(hass, tmp_path)
    assert hass.states.get("scene.glow_pilot_stue_cosy").name == "Hygge"
    assert hass.states.get("scene.glow_pilot_stue_bright").name == "Klar"


async def test_mood_survives_restart(hass, gp, hass_storage):
    entry, _ = gp
    await hass.services.async_call("glow_pilot", "set_mood", {"area_id": "stue", "mood": "hygge"}, blocking=True)
    await hass.async_block_till_done()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass_storage[STORE_KEY]["data"]["active_mood"] == {"stue": "cosy"}
    assert entry_engine(hass).active_mood == {"stue": "cosy"}
    assert hass.states.get("select.glow_pilot_stue_mood").state == "cosy"


def test_assist_sentences_match():
    from hassil import Intents, recognize

    intents = Intents.from_dict({"language": "da", "intents": {"GP": {"data": [{"sentences": assist.sentences()}]}},
                                 "lists": {"area": {"wildcard": True}}})
    for text, area in [("hygge i stuen", "stuen"), ("aktivér film i stuen", "stuen"), ("sæt stuen på middag", "stuen"),
                       ("cosy in the living room", "living room"), ("hyggestemning i køkkenet", "køkkenet")]:
        result = recognize(text, intents)
        assert result is not None, text
        assert result.entities["area"].value.strip() == area
    assert recognize("tænd lyset i stuen", intents) is None
    assert assist.find_mood("sæt stuen på middag") == "dinner"
    assert assist.find_mood("hyggestemning i køkkenet") == "cosy"


async def test_assist_handles_sentence(hass, gp):
    engine = entry_engine(hass)
    assert assist.handle(engine, "hygge i stuen", "stuen") == "Hygge i Stue"
    assert engine.active_mood["stue"] == "cosy"
    assert assist.handle(engine, "film i køkkenet", "køkkenet", "en") == "Film in Køkken"
    assert assist.handle(engine, "film i garagen", "garagen").startswith("Jeg kender ikke")
