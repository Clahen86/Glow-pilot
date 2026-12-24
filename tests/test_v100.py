"""0.10.0: week and weekend nights, the evening light, an off time per lamp, hand-set lights go off in an empty room,
and the smoke alarm puts every light back as it was."""

from datetime import datetime, timedelta, timezone

import pytest
import yaml
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import circadian, importer, learn
from custom_components.glow_pilot.const import STORE_KEY

from .common import CT, DIM, add, setup

COLOUR = {"supported_color_modes": ["color_temp", "hs"], "color_mode": "color_temp",
          "min_color_temp_kelvin": 2200, "max_color_temp_kelvin": 4000}
NOT_NIGHT = {"condition": "not", "conditions": [{"condition": "or", "conditions": [
    {"condition": "template",
     "value_template": "{{ now().weekday() < 5 and (now().hour >= 22 or now() < today_at(\"06:51\")) }}"},
    {"condition": "template", "value_template": "{{ now().weekday() >= 5 and (now().hour >= 22 or now().hour < 8) }}"},
]}]}


def _branch(tid, kind, seq):
    return {"conditions": [{"condition": "trigger", "id": tid},
                           {"condition": "template", "value_template": f"{{{{ now().weekday() {kind} 5 }}}}"}],
            "sequence": seq}


OWNER = [
    {"id": "pige_lys", "alias": "Pigerne - Lys ved bevægelse",
     "triggers": [{"trigger": "state", "entity_id": "binary_sensor.pige_presence", "to": "on", "id": "on"},
                  {"trigger": "state", "entity_id": "binary_sensor.pige_presence", "to": "off", "id": "off"},
                  {"trigger": "time", "at": "19:00:00", "id": "rod_hverdag"},
                  {"trigger": "time", "at": "19:30:00", "id": "rod_weekend"},
                  {"trigger": "time", "at": "21:00:00", "id": "sluk_hverdag"},
                  {"trigger": "time", "at": "22:00:00", "id": "sluk_weekend"}],
     "actions": [{"choose": [
         {"conditions": [{"condition": "trigger", "id": "on"}, NOT_NIGHT],
          "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.pige"},
                        "data": {"brightness_pct": 1, "rgb_color": [255, 255, 255]}}]},
         {"conditions": [{"condition": "trigger", "id": "off"}],
          "sequence": [{"action": "light.turn_off", "target": {"entity_id": "light.pige"}}]},
         _branch("rod_hverdag", "<", [{"action": "light.turn_on", "target": {"entity_id": "light.pige"},
                                       "data": {"brightness_pct": 1, "rgb_color": [255, 0, 0]}}]),
         _branch("rod_weekend", ">=", [{"action": "light.turn_on", "target": {"entity_id": "light.pige"},
                                        "data": {"brightness_pct": 1, "rgb_color": [255, 0, 0]}}]),
         _branch("sluk_hverdag", "<", [{"action": "light.turn_off", "target": {"entity_id": "light.pige"}}]),
         _branch("sluk_weekend", ">=", [{"action": "light.turn_off", "target": {"entity_id": "light.pige"}}]),
     ]}]},
    {"id": "bordlampe", "alias": "Stue - Bordlampe ved bevægelse",
     "triggers": [{"trigger": "state", "entity_id": "binary_sensor.stue_presence", "to": "on", "id": "on"},
                  {"trigger": "state", "entity_id": "binary_sensor.stue_presence", "to": "off", "id": "off"}],
     "actions": [{"choose": [
         {"conditions": [{"condition": "trigger", "id": "on"}],
          "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"}}]},
         {"conditions": [{"condition": "trigger", "id": "off"}],
          "sequence": [{"action": "light.turn_off", "target": {"entity_id": "light.bordlampe"}}]}]}]},
    {"id": "sofa", "alias": "Stue - Sofalys sluk efter 30 min",
     "triggers": [{"trigger": "state", "entity_id": "binary_sensor.stue_presence", "to": "off",
                   "for": {"minutes": 30}}],
     "actions": [{"action": "light.turn_off", "target": {"entity_id": "light.sofa_1"}}]},
]


def house(hass):
    add(hass, "light.pige", "Pigerne", **COLOUR)
    add(hass, "binary_sensor.pige_presence", "Pigerne", device_class="presence")
    add(hass, "light.bordlampe", "Stue", **DIM)
    add(hass, "light.sofa_1", "Stue", **CT)
    add(hass, "binary_sensor.stue_presence", "Stue", device_class="presence")
    add(hass, "binary_sensor.rog", "Gang", device_class="smoke")
    hass.states.async_set("person.x", "home")
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -20})


@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-12-14 18:00:00+00:00")  # a Monday
    house(hass)
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump(OWNER, allow_unicode=True))
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    entry = await setup(hass, tmp_path)
    return entry, calls


async def at(hass, freezer, when):
    freezer.move_to(when)
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def later(hass, freezer, minutes):
    freezer.tick(timedelta(minutes=minutes))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def setstate(hass, eid, state, attrs=None):
    hass.states.async_set(eid, state, attrs if attrs is not None else hass.states.get(eid).attributes)
    await hass.async_block_till_done()


async def control(hass, room):
    await hass.services.async_call("switch", "turn_on", {"entity_id": f"switch.glow_pilot_{room}"}, blocking=True)
    await hass.async_block_till_done()


def ons(calls, light):
    return [c.data for c in calls["on"] if light in c.data["entity_id"]]


def offs(calls, light):
    return [c.data for c in calls["off"] if light in c.data["entity_id"]]


# ---------- 1. week and weekend nights ----------

def _t(day, hm):  # December 2026: 14 Monday … 18 Friday, 19 Saturday, 20 Sunday
    h, m = hm.split(":")
    return datetime(2026, 12, day, int(h), int(m), tzinfo=timezone.utc)


@pytest.mark.parametrize(("day", "hm", "night"), [
    (14, "22:30", True), (15, "06:30", True), (15, "07:00", False),  # the week: 22–06:51
    (18, "22:30", False), (18, "23:30", True),  # Friday evening: the weekend's start
    (19, "07:30", True), (19, "08:30", False),  # Saturday morning: the weekend's end
    (20, "22:30", True),  # Sunday evening: the week's start again (school tomorrow)
    (21, "07:30", False),  # Monday morning: the week's end
])
def test_weekend_night(day, hm, night):
    n = (22.0, 6.85, 23.0, 8.0)
    assert circadian.is_night(_t(day, hm), n) is night
    assert circadian.is_night(_t(day, hm), (22.0, 6.85)) is (hm in ("22:30", "23:30", "06:30"))


def test_learns_template_nights_evening_and_lamp_times():
    area_of = {"light.pige": "pige", "light.bordlampe": "stue", "light.sofa_1": "stue"}.get
    res = importer.analyse(OWNER, area_of, str, importer.name_is_motion, importer.name_is_lux)
    pige = res.areas["pige"]
    assert (pige.night_start, round(pige.night_end, 2)) == (22.0, 6.85)
    assert (pige.night_we_start, pige.night_we_end) == (22.0, 8.0)
    assert res.areas["pige"].as_dict()["night_weekend"] == "22:00–08:00"
    stue = res.areas["stue"]
    assert stue.timeout_min == 30 and stue.light_timeout == {"light.bordlampe": 0, "light.sofa_1": 30}
    ev = learn.learn(OWNER).evening
    assert ev == [{"alias": "Pigerne - Lys ved bevægelse", "lights": ["light.pige"], "start": 19.0, "colour": "red",
                   "pct": 1, "we_start": 19.5, "off": 21.0, "we_off": 22.0}]


async def test_night_service_with_weekend(hass, gp, hass_storage):
    entry, _ = gp
    engine = entry.runtime_data
    area = engine.disc.areas["pigerne"]
    assert engine.night_of(area)[2:] == (22.0, 8.0)  # learned
    await hass.services.async_call("glow_pilot", "set_night", {"area_id": "pigerne", "start": "21:00", "end": "06:30",
                                                               "weekend_start": "22:30", "weekend_end": "09:00"},
                                   blocking=True)
    assert hass_storage[STORE_KEY]["data"]["nights"]["pigerne"] == [21.0, 6.5, 22.5, 9.0]
    assert engine.settings(area)["night_weekend"] == ["22:30", "09:00"]
    # The weekend the same as the week: no weekend of its own.
    await hass.services.async_call("glow_pilot", "set_night", {"area_id": "pigerne", "start": "21:00", "end": "06:30",
                                                               "weekend_start": "", "weekend_end": ""}, blocking=True)
    assert engine.nights["pigerne"] == [21.0, 6.5] and engine.settings(area)["night_weekend"] is None


async def test_weekend_morning_no_light_in_bedroom(hass, gp, freezer):
    _, calls = gp
    await control(hass, "pigerne")
    await at(hass, freezer, "2026-12-19 07:30:00+00:00")  # Saturday 07:30: still the weekend's night
    await setstate(hass, "binary_sensor.pige_presence", "on")
    assert not ons(calls, "light.pige")
    await setstate(hass, "binary_sensor.pige_presence", "off")
    await at(hass, freezer, "2026-12-21 07:30:00+00:00")  # Monday 07:30: day
    await setstate(hass, "binary_sensor.pige_presence", "on")
    assert ons(calls, "light.pige")


# ---------- 2. the evening light ----------

async def test_evening_light_colour_and_dark_time(hass, gp, freezer):
    _, calls = gp
    await control(hass, "pigerne")
    await at(hass, freezer, "2026-12-14 19:10:00+00:00")  # Monday after 19:00
    await setstate(hass, "binary_sensor.pige_presence", "on")
    data = ons(calls, "light.pige")[-1]
    assert data["brightness_pct"] == 1 and data["hs_color"] == circadian.NIGHT_COLOURS["red"]
    await setstate(hass, "light.pige", "on", {**COLOUR, "brightness": 3, "color_mode": "hs", "hs_color": [4, 100]})
    # 21:00 on a weekday: the room goes dark, though someone is there.
    await at(hass, freezer, "2026-12-14 21:00:00+00:00")
    assert offs(calls, "light.pige")


async def test_evening_light_weekend_later(hass, gp, freezer):
    _, calls = gp
    await control(hass, "pigerne")
    await at(hass, freezer, "2026-12-18 19:10:00+00:00")  # Friday 19:10: the weekend's evening light starts 19:30
    await setstate(hass, "binary_sensor.pige_presence", "on")
    assert "hs_color" not in ons(calls, "light.pige")[-1] or ons(calls, "light.pige")[-1]["brightness_pct"] > 1
    await setstate(hass, "light.pige", "on", {**COLOUR, "brightness": 150, "color_temp_kelvin": 2500})
    await at(hass, freezer, "2026-12-18 19:30:00+00:00")  # it starts: the lit lamp turns red
    data = ons(calls, "light.pige")[-1]
    assert data["brightness_pct"] == 1 and data["hs_color"] == circadian.NIGHT_COLOURS["red"]
    await at(hass, freezer, "2026-12-18 21:00:00+00:00")  # the weekend goes dark at 22, not 21
    assert not offs(calls, "light.pige")


async def test_set_evening(hass, gp, hass_storage):
    entry, _ = gp
    rt = entry.runtime_data.routines
    await hass.services.async_call("glow_pilot", "set_evening", {"area_id": "pigerne", "colour": "amber", "pct": 5,
                                                                 "weekend_start": "", "off": "20:30"}, blocking=True)
    info = rt.evening_info(rt.evening["pigerne"])
    assert info == {"enabled": True, "start": "19:00", "weekend": None, "off": "20:30", "weekend_off": "22:00",
                    "colour": "amber", "pct": 5, "from": "Pigerne - Lys ved bevægelse"}
    assert hass_storage[STORE_KEY]["data"]["evening"]["pigerne"] == {"colour": "amber", "pct": 5, "we_start": "",
                                                                     "off": "20:30"}
    await hass.services.async_call("glow_pilot", "set_evening", {"area_id": "pigerne", "reset": True}, blocking=True)
    assert rt.evening_info(rt.evening["pigerne"])["weekend"] == "19:30"
    # A room with nothing learned: the owner switches one on.
    await hass.services.async_call("glow_pilot", "set_evening", {"area_id": "stue", "enabled": True, "start": "20:00"},
                                   blocking=True)
    assert rt.evening_info(rt.evening["stue"])["start"] == "20:00" and rt.evening["stue"]["enabled"]


# ---------- 4. an off time per lamp ----------

async def test_lamp_off_times(hass, gp, freezer):
    entry, calls = gp
    engine = entry.runtime_data
    area = engine.disc.areas["stue"]
    assert engine.values_payload(area)["light_timeouts"]["learned"] == {"light.bordlampe": 0}
    await control(hass, "stue")
    await setstate(hass, "light.sofa_1", "on", {**CT, "brightness": 200})  # by hand
    await setstate(hass, "binary_sensor.stue_presence", "on")
    await setstate(hass, "light.bordlampe", "on", {**DIM, "brightness": 100})
    engine.lights["light.bordlampe"].ours = True
    await setstate(hass, "binary_sensor.stue_presence", "off")
    await later(hass, freezer, 0.1)
    assert offs(calls, "light.bordlampe") and not offs(calls, "light.sofa_1")
    await later(hass, freezer, 29)
    assert not offs(calls, "light.sofa_1")
    await later(hass, freezer, 1)
    assert offs(calls, "light.sofa_1")


async def test_set_lamp_off_times(hass, gp):
    entry, _ = gp
    engine = entry.runtime_data
    area = engine.disc.areas["stue"]
    await hass.services.async_call("glow_pilot", "set_room_values",
                                   {"area_id": "stue", "light_timeouts": {"light.sofa_1": 45}}, blocking=True)
    assert engine.light_timeout(area, "light.sofa_1") == 45
    assert engine.light_timeout(area, "light.bordlampe") == 30  # the room's (own lamp times replace learned ones)
    await hass.services.async_call("glow_pilot", "set_room_values", {"area_id": "stue", "light_timeouts": {}},
                                   blocking=True)
    assert engine.light_timeout(area, "light.bordlampe") == 0


# ---------- 3. a hand-set light still goes off in an empty room ----------

async def test_hand_set_light_goes_off(hass, gp, freezer):
    _, calls = gp
    await control(hass, "pigerne")
    await at(hass, freezer, "2026-12-14 15:00:00+00:00")
    await setstate(hass, "binary_sensor.pige_presence", "on")
    await setstate(hass, "light.pige", "on", {**COLOUR, "brightness": 255})  # someone turns it up in the app
    await setstate(hass, "binary_sensor.pige_presence", "off")
    await later(hass, freezer, 0.1)
    assert offs(calls, "light.pige")


# ---------- 5. the smoke alarm puts the lights back ----------

async def test_smoke_alarm_restores(hass, gp, freezer):
    _, calls = gp
    await setstate(hass, "light.sofa_1", "on", {**CT, "brightness": 90, "color_temp_kelvin": 2700})
    await setstate(hass, "binary_sensor.rog", "on")
    await later(hass, freezer, 0.2)
    assert {c.data["entity_id"][0] for c in calls["on"]} >= {"light.sofa_1", "light.bordlampe", "light.pige"}
    for light in ("light.sofa_1", "light.bordlampe", "light.pige"):
        hass.states.async_set(light, "on", {**hass.states.get(light).attributes, "brightness": 255})
    calls["on"].clear()
    calls["off"].clear()
    await setstate(hass, "binary_sensor.rog", "off")
    back = ons(calls, "light.sofa_1")
    assert back and back[-1]["brightness"] == 90 and back[-1]["color_temp_kelvin"] == 2700
    assert sorted(calls["off"][0].data["entity_id"]) == ["light.bordlampe", "light.pige"]


def test_restore_data():
    from custom_components.glow_pilot.routines import restore_data
    assert restore_data({"brightness": 40, "color_mode": "hs", "hs_color": (30, 80), "effect": "none"}) == {
        "brightness": 40, "hs_color": [30, 80]}
    assert restore_data({"brightness": 200, "color_mode": "brightness", "effect": "Molten Rainbow",
                         "effect_list": ["Molten Rainbow"]}) == {"brightness": 200, "effect": "Molten Rainbow"}
