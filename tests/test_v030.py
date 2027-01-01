"""0.3.0: moods (built-in and own), the mood select, the cards' websocket commands and the card file."""

import shutil
import subprocess
from datetime import timedelta
from pathlib import Path

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import moods
from custom_components.glow_pilot.const import DOMAIN, STORE_KEY

from .common import CT, DIM, add, home, setup

COL = {"supported_color_modes": ["color_temp", "hs"], "color_mode": "color_temp",
       "min_color_temp_kelvin": 2000, "max_color_temp_kelvin": 6500, "supported_features": 32}
HS_ONLY = {"supported_color_modes": ["hs"], "color_mode": "hs"}
ONOFF = {"supported_color_modes": ["onoff"], "color_mode": "onoff"}
CARD = Path(__file__).parent.parent / "custom_components" / "glow_pilot" / "frontend" / "glow-pilot-card.js"
SELECT = "select.glow_pilot_living_room_mood"


# ---------- adapting a mood to each light ----------

def test_cosy_adapts_to_each_capability():
    out = moods.builtin_payloads(moods.BUILTIN["cosy"], {
        "light.a_plug": ONOFF, "light.b_dim": DIM, "light.c_ct": CT, "light.d_col": COL})
    assert out["light.a_plug"] == {}  # on/off only
    assert out["light.b_dim"] == {"brightness_pct": 30}
    assert out["light.c_ct"] == {"brightness_pct": 35, "color_temp_kelvin": 2400}
    assert out["light.d_col"] == {"brightness_pct": 40, "color_temp_kelvin": 2500, "transition": 2}
    for data in out.values():  # warm and low, spread over the lights
        assert 2200 <= data.get("color_temp_kelvin", 2200) <= 2500 and 25 <= data.get("brightness_pct", 25) <= 40


def test_kelvin_is_clamped_and_hs_only_lights_get_white_as_colour():
    out = moods.builtin_payloads(moods.BUILTIN["bright"], {"light.ct": CT, "light.hs": HS_ONLY})
    assert out["light.ct"]["color_temp_kelvin"] == 4000 and out["light.ct"]["brightness_pct"] == 100
    out = moods.builtin_payloads(moods.BUILTIN["night"], {"light.ct": {**CT, "min_color_temp_kelvin": 2700}})
    assert out["light.ct"]["color_temp_kelvin"] == 2700  # warmest the bulb can
    hs = moods.builtin_payloads(moods.BUILTIN["dinner"], {"light.hs": HS_ONLY})["light.hs"]
    assert "hs_color" in hs and "color_temp_kelvin" not in hs and hs["brightness_pct"] == 55


def test_christmas_alternates_red_green_warm_over_colour_lights():
    lights = {f"light.c{i}": COL for i in range(1, 5)} | {"light.white": CT, "light.plug": ONOFF}
    out = moods.builtin_payloads(moods.BUILTIN["christmas"], lights)
    assert out["light.c1"]["hs_color"] == moods.RED
    assert out["light.c2"]["hs_color"] == moods.GREEN
    assert out["light.c3"]["color_temp_kelvin"] == 2400 and "hs_color" not in out["light.c3"]
    assert out["light.c4"]["hs_color"] == moods.RED
    assert out["light.white"] == {"brightness_pct": 45, "color_temp_kelvin": 2400}
    assert out["light.plug"] == {}


def test_film_blue_purple_accents_and_warm_low_elsewhere():
    out = moods.builtin_payloads(moods.BUILTIN["film"], {"light.a": COL, "light.b": COL, "light.c": CT})
    assert out["light.a"]["hs_color"] == moods.BLUE and out["light.b"]["hs_color"] == moods.PURPLE
    assert out["light.a"]["brightness_pct"] == 8
    assert out["light.c"] == {"brightness_pct": 8, "color_temp_kelvin": 2200}


def test_find_and_clash():
    assert moods.find("Hygge", {}) == ("cosy", True)
    assert moods.find("JUL", {}) == ("christmas", True)
    assert moods.find("lørdag", {"Lørdag": {}}) == ("Lørdag", False)
    assert moods.clash("Middag") and moods.clash("none") and not moods.clash("Lørdag")


def test_snapshot_and_playback():
    snap = moods.snapshot({
        "light.ct": ("on", {**CT, "brightness": 100, "color_temp_kelvin": 2600}),
        "light.col": ("on", {**COL, "color_mode": "hs", "brightness": 50, "hs_color": (240.0, 80.0)}),
        "light.off": ("off", DIM), "light.gone": ("unavailable", {})})
    assert snap == {"light.ct": {"on": True, "brightness": 100, "kelvin": 2600},
                    "light.col": {"on": True, "brightness": 50, "hs": [240.0, 80.0]}, "light.off": {"on": False}}
    out = moods.own_payloads(snap, {"light.ct": CT, "light.col": COL, "light.off": DIM})
    assert out == {"light.ct": {"brightness": 100, "color_temp_kelvin": 2600},
                   "light.col": {"brightness": 50, "hs_color": (240.0, 80.0), "transition": 2}, "light.off": None}


# ---------- in Home Assistant ----------

@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-12-13 20:00:00+00:00")
    home(hass)
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -20})
    add(hass, "binary_sensor.living_motion", "Living room", device_class="motion")
    add(hass, "light.strip_1", "Living room", **COL)
    add(hass, "light.strip_2", "Living room", **COL)
    entry = await setup(hass, tmp_path)
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    return entry, calls


async def later(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def setstate(hass, eid, state, attrs=None, context=None):
    hass.states.async_set(eid, state, attrs or {}, context=context)
    await hass.async_block_till_done()


async def test_select_applies_mood_in_shadow_one_call_per_light(hass, gp, freezer):
    entry, calls = gp
    st = hass.states.get(SELECT)
    assert st.state == "none"
    assert st.attributes["options"] == ["none", "cosy", "film", "dinner", "christmas", "bright", "night", "auto"]
    assert not entry.runtime_data.is_control("living_room")  # shadow: still applied, the user asked
    await hass.services.async_call("select", "select_option", {"entity_id": SELECT, "option": "christmas"},
                                   blocking=True)
    await hass.async_block_till_done()
    sent = {c.data["entity_id"][0]: c.data for c in calls["on"]}
    assert all(len(c.data["entity_id"]) == 1 for c in calls["on"])
    assert set(sent) == {"light.sofa", "light.strip_1", "light.strip_2"}
    assert sent["light.strip_1"]["hs_color"] == moods.RED and sent["light.strip_2"]["hs_color"] == moods.GREEN
    assert sent["light.strip_1"]["transition"] == 2 and "transition" not in sent["light.sofa"]
    assert hass.states.get(SELECT).state == "christmas"
    # Our own echo doesn't break the mood; a change by hand does.
    await setstate(hass, "light.sofa", "on", {**DIM, "brightness": 115}, context=calls["on"][0].context)
    assert hass.states.get(SELECT).state == "christmas"
    await later(hass, freezer, 10)
    await setstate(hass, "light.sofa", "on", {**DIM, "brightness": 250})
    assert hass.states.get(SELECT).state == "none"


async def test_set_mood_action_accepts_names(hass, gp):
    _, calls = gp
    await hass.services.async_call(DOMAIN, "set_mood", {"area_id": "living_room", "mood": "Hygge"}, blocking=True)
    assert hass.states.get(SELECT).state == "cosy"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "set_mood", {"area_id": "living_room", "mood": "disco"},
                                       blocking=True)


async def test_own_mood_save_apply_delete_persists(hass, gp, hass_storage):
    entry, calls = gp
    hass.states.async_set("light.sofa", "on", {**DIM, "brightness": 90})
    hass.states.async_set("light.strip_1", "on", {**COL, "color_mode": "hs", "brightness": 40, "hs_color": (300, 70)})
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "save_mood", {"area_id": "living_room", "name": "Lørdag"}, blocking=True)
    saved = hass_storage[STORE_KEY]["data"]["own_moods"]["living_room"]["Lørdag"]
    assert saved == {"light.sofa": {"on": True, "brightness": 90},
                     "light.strip_1": {"on": True, "brightness": 40, "hs": [300.0, 70.0]},
                     "light.strip_2": {"on": False}}
    st = hass.states.get(SELECT)
    assert st.attributes["options"][-1] == "Lørdag" and st.state == "Lørdag"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "save_mood", {"area_id": "living_room", "name": "Automatisk"}, blocking=True)

    # Survives a reload, and plays back as saved.
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    calls["on"].clear()
    await hass.services.async_call("select", "select_option", {"entity_id": SELECT, "option": "Lørdag"},
                                   blocking=True)
    await hass.async_block_till_done()
    sent = {c.data["entity_id"][0]: c.data for c in calls["on"]}
    assert sent["light.sofa"] == {"entity_id": ["light.sofa"], "brightness": 90}
    assert sent["light.strip_1"]["hs_color"] == (300.0, 70.0)
    assert calls["off"][-1].data["entity_id"] == ["light.strip_2"]

    await hass.services.async_call(DOMAIN, "delete_mood", {"area_id": "living_room", "mood": "lørdag"}, blocking=True)
    await hass.async_block_till_done()
    assert "living_room" not in hass_storage[STORE_KEY]["data"]["own_moods"]
    st = hass.states.get(SELECT)
    assert "Lørdag" not in st.attributes["options"] and st.state == "none"


async def test_mood_hold_against_motion_and_timeout(hass, gp, freezer):
    entry, calls = gp
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.glow_pilot_living_room"}, blocking=True)
    await hass.services.async_call(DOMAIN, "set_mood", {"area_id": "living_room", "mood": "dinner"}, blocking=True)
    for c in list(calls["on"]):
        light = c.data["entity_id"][0]
        hass.states.async_set(light, "on", {**hass.states.get(light).attributes, "brightness": 140}, context=c.context)
    await hass.async_block_till_done()
    calls["on"].clear()
    await setstate(hass, "binary_sensor.living_motion", "on")
    assert not calls["on"]  # no motion/circadian adaptation in a mood
    dec = hass.states.get("sensor.glow_pilot_living_room_last_decision")
    assert dec.state == "hold" and "mood dinner" in dec.attributes["reason"]
    await later(hass, freezer, 6 * 60)  # drift doesn't touch a mood either
    assert not calls["on"]
    await setstate(hass, "binary_sensor.living_motion", "off")
    await later(hass, freezer, 21 * 60)  # the timeout still applies
    assert sorted(calls["off"][-1].data["entity_id"]) == ["light.sofa", "light.strip_1", "light.strip_2"]
    assert hass.states.get(SELECT).state == "none"


async def test_film_stays_on_while_tv_plays(hass, gp, freezer):
    _, calls = gp
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.glow_pilot_living_room"}, blocking=True)
    await setstate(hass, "binary_sensor.living_motion", "on")
    await hass.services.async_call(DOMAIN, "set_mood", {"area_id": "living_room", "mood": "film"}, blocking=True)
    for c in list(calls["on"]):
        light = c.data["entity_id"][0]
        hass.states.async_set(light, "on", {**hass.states.get(light).attributes, "brightness": 20}, context=c.context)
    await setstate(hass, "media_player.tv", "playing")
    await setstate(hass, "binary_sensor.living_motion", "off")
    await later(hass, freezer, 21 * 60)
    assert not calls["off"]
    dec = hass.states.get("sensor.glow_pilot_living_room_last_decision")
    assert dec.state == "hold" and "media_player.tv plays" in dec.attributes["reason"]
    await setstate(hass, "media_player.tv", "paused")
    await later(hass, freezer, 21 * 60)
    assert calls["off"] and hass.states.get(SELECT).state == "none"


async def test_websocket_rooms_and_room_controls(hass, gp, hass_ws_client):
    entry, calls = gp
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "glow_pilot/rooms"})
    res = await ws.receive_json()
    assert res["success"]
    rooms = {r["area_id"]: r for r in res["result"]["rooms"]}
    assert set(rooms) == {"hallway", "bathroom", "bedroom", "living_room"}
    living = rooms["living_room"]
    assert living["mode"] == "shadow" and living["has_kelvin"] and living["has_brightness"]
    assert living["mood_entity"] == SELECT and living["control_entity"] == "switch.glow_pilot_living_room"
    assert [m["key"] for m in living["moods"]][:7] == list(moods.BUILTIN)
    assert all(m["icon"].startswith("mdi:") for m in living["moods"])
    caps = {x["entity_id"]: x["caps"] for x in living["lights"]}
    assert caps["light.strip_1"] == ["brightness", "color", "color_temp", "onoff"]

    # Room brightness from the card: allowed in shadow mode, and holds the lights by hand.
    await ws.send_json({"id": 2, "type": "glow_pilot/room", "area_id": "living_room", "brightness_pct": 40})
    res = await ws.receive_json()
    assert res["success"] and res["result"]["room"]["area_id"] == "living_room"
    await hass.async_block_till_done()
    assert {c.data["entity_id"][0] for c in calls["on"]} == {"light.sofa", "light.strip_1", "light.strip_2"}
    assert all(c.data["brightness_pct"] == 40 for c in calls["on"])
    assert entry.runtime_data.lights["light.sofa"].hold_until is not None

    await ws.send_json({"id": 3, "type": "glow_pilot/save_mood", "area_id": "living_room", "name": "Læse"})
    res = await ws.receive_json()
    assert res["success"] and res["result"]["room"]["moods"][-1] == {
        "key": "Læse", "name": "Læse", "icon": moods.OWN_ICON, "accent": moods.OWN_ACCENT, "own": True}
    await ws.send_json({"id": 4, "type": "glow_pilot/set_mood", "area_id": "living_room", "mood": "nope"})
    assert (await ws.receive_json())["success"] is False
    await ws.send_json({"id": 5, "type": "glow_pilot/room", "area_id": "living_room", "on": False})
    assert (await ws.receive_json())["success"]
    await hass.async_block_till_done()
    assert sorted(calls["off"][-1].data["entity_id"]) == ["light.sofa", "light.strip_1", "light.strip_2"]


def test_card_js_syntax():
    assert CARD.exists()
    node = shutil.which("node") or "/usr/bin/node"
    if not Path(node).exists():
        pytest.skip("node not installed")
    subprocess.run([node, "--check", str(CARD)], check=True, capture_output=True)
    text = CARD.read_text(encoding="utf-8")
    for name in ("glow-pilot-card", "glow-pilot-overview-card", "window.customCards"):
        assert name in text
