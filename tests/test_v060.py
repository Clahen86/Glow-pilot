"""0.6.0: the sidebar panel – its payload, renaming moods, the good-night fade, away lights, switching a room over."""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import panel
from custom_components.glow_pilot.const import STORE_KEY

from .common import CT, add, setup
from .test_v050 import OWNER, house, later, setstate, switch

PANEL_JS = Path(__file__).parents[1] / "custom_components" / "glow_pilot" / "frontend" / "glow-pilot-panel.js"

MOTION = [
    {"id": "bad_motion", "alias": "Bad lys bevægelse",
     "triggers": [{"trigger": "state", "entity_id": "binary_sensor.bad_motion", "to": "on"}],
     "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.bad"}, "data": {"brightness_pct": 80}}]},
    {"id": "stue_og_bad", "alias": "Stue og bad",
     "triggers": [{"trigger": "state", "entity_id": ["binary_sensor.stue_motion", "binary_sensor.bad_motion"],
                   "to": "on"}],
     "actions": [{"action": "light.turn_on", "target": {"entity_id": ["light.sofa_1", "light.bad"]}}]},
]
AUTOMATIONS = {
    "automation.bad_lys": ("Bad lys bevægelse", "bad_motion", "on"),
    "automation.stue_og_bad": ("Stue og bad", "stue_og_bad", "on"),
    "automation.bad_knap": ("Badeværelse knap tænd/sluk", "1783244171413", "on"),
    "automation.godnat": ("Oscar - Godnat rutine (Dæmp og sluk)", "1768901728266", "on"),
    "automation.rog": ("Blink alt lys røgalarm", "1757797322002", "on"),
}


@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-12-13 19:00:00+00:00")
    house(hass)
    add(hass, "light.loose", None, friendly_name="Løs lampe")
    for eid, (alias, aid, state) in AUTOMATIONS.items():
        hass.states.async_set(eid, state, {"friendly_name": alias, "id": aid})
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump(OWNER + MOTION, allow_unicode=True))
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off"),
             "auto_off": async_mock_service(hass, "automation", "turn_off")}
    entry = await setup(hass, tmp_path)
    return entry, calls


async def ws_panel(hass, hass_ws_client):
    ws = await hass_ws_client(hass)
    await ws.send_json({"id": 1, "type": "glow_pilot/panel"})
    res = await ws.receive_json()
    assert res["success"], res
    return ws, res["result"]


# ---------- agreement ----------

@pytest.mark.parametrize(("c", "same"), [
    ({"proposed": "turn_on", "pct": 60, "k": 2700, "actual_pct": 68, "actual_k": 3000}, True),
    ({"proposed": "turn_on", "pct": 60, "k": 2700, "actual_pct": 71, "actual_k": 2700}, False),  # 11 % apart
    ({"proposed": "turn_on", "pct": 60, "k": 2700, "actual_pct": 60, "actual_k": 3101}, False),  # 401 K apart
    ({"proposed": "turn_on", "pct": 60, "k": 2700, "actual_pct": 50, "actual_k": None}, True),  # no kelvin: % only
    ({"proposed": "skip", "pct": None, "k": None, "actual_pct": None, "actual_k": None}, True),  # both off
    ({"proposed": "skip", "pct": None, "k": None, "actual_pct": 100, "actual_k": None}, False),
    ({"proposed": "turn_on", "pct": 40, "k": 2500, "actual_pct": None, "actual_k": None}, False),
])
def test_agrees(c, same):
    assert panel.agrees(c) is same


def test_agreement_summary():
    on = {"proposed": "turn_on", "pct": 50, "k": 3000, "actual_pct": 55, "actual_k": 3200}
    off = {"proposed": "turn_on", "pct": 50, "k": 3000, "actual_pct": None, "actual_k": None}
    assert panel.agreement([on, on, on, off]) == {"n": 4, "agree": 3, "pct": 75}
    assert panel.agreement([]) == {"n": 0, "agree": 0, "pct": None}


# ---------- rename_mood ----------

async def test_rename_mood(hass, gp, hass_storage):
    entry, _ = gp
    engine = entry.runtime_data
    await setstate(hass, "light.kitchen", "on", {**CT, "brightness": 128, "color_temp_kelvin": 2700})
    await hass.services.async_call("glow_pilot", "save_mood", {"area_id": "kokken", "name": "Lørdag"}, blocking=True)
    await hass.services.async_call("glow_pilot", "save_mood", {"area_id": "kokken", "name": "Morgen"}, blocking=True)
    engine.active_mood["kokken"] = "Lørdag"
    await hass.services.async_call("glow_pilot", "rename_mood",
                                   {"area_id": "kokken", "mood": "lørdag", "name": "  Lørdagshygge "}, blocking=True)
    assert set(engine.own_moods["kokken"]) == {"Lørdagshygge", "Morgen"}
    assert engine.active_mood["kokken"] == "Lørdagshygge"
    assert set(hass_storage[STORE_KEY]["data"]["own_moods"]["kokken"]) == {"Lørdagshygge", "Morgen"}
    assert "Lørdagshygge" in hass.states.get("select.glow_pilot_kokken_mood").attributes["options"]
    for bad in ({"mood": "Morgen", "name": "Hygge"},  # a built-in name
                {"mood": "Morgen", "name": "lørdagshygge"},  # another own mood's name
                {"mood": "cosy", "name": "Min hygge"},  # built-in moods can't be renamed
                {"mood": "Findes ikke", "name": "X"}):
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call("glow_pilot", "rename_mood", {"area_id": "kokken", **bad}, blocking=True)
    # Same name in another case is fine.
    await hass.services.async_call("glow_pilot", "rename_mood",
                                   {"area_id": "kokken", "mood": "Morgen", "name": "MORGEN"}, blocking=True)
    assert set(engine.own_moods["kokken"]) == {"Lørdagshygge", "MORGEN"}


# ---------- set_bedtime ----------

async def test_set_bedtime_off_on_and_moved(hass, gp, freezer, hass_storage):
    entry, calls = gp
    engine = entry.runtime_data
    room = "oscar_vaerelse"
    await switch(hass, f"switch.glow_pilot_{room}")
    await hass.services.async_call("glow_pilot", "set_bedtime", {"area_id": room, "enabled": False}, blocking=True)
    assert hass_storage[STORE_KEY]["data"]["bedtime"] == {room: {"on": False}}
    assert hass.states.get(f"switch.glow_pilot_{room}").attributes["bedtime"]["enabled"] is False
    assert "Oscar - Godnat rutine (Dæmp og sluk)" not in hass.states.get(
        "sensor.glow_pilot_import").attributes["covered_by_bedtime"]
    await setstate(hass, "light.oscar", "on", {**CT, "brightness": 255})
    freezer.move_to("2026-12-13 22:30:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    await later(hass, freezer, 10 * 60)
    assert not [c for c in calls["on"] if c.data["entity_id"] == ["light.oscar"]]

    # On again, one hour earlier: the off time moves with it.
    await hass.services.async_call("glow_pilot", "set_bedtime", {"area_id": room, "enabled": True, "start": "21:30"},
                                   blocking=True)
    assert hass_storage[STORE_KEY]["data"]["bedtime"] == {room: {"start": "21:30"}}
    info = hass.states.get(f"switch.glow_pilot_{room}").attributes["bedtime"]
    assert info["start"] == "21:30" and info["off"] == "22:30" and info["fade_min"] == 60 and "enabled" not in info
    freezer.move_to("2026-12-14 21:30:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    await later(hass, freezer, 30 * 60)
    assert [c for c in calls["on"] if c.data["entity_id"] == ["light.oscar"]]
    await later(hass, freezer, 30 * 60)
    assert any(c.data["entity_id"] == ["light.oscar"] for c in calls["off"])

    # An empty start goes back to the learned time.
    await hass.services.async_call("glow_pilot", "set_bedtime", {"area_id": room, "start": ""}, blocking=True)
    assert room not in hass_storage[STORE_KEY]["data"]["bedtime"]
    assert engine.routines.bedtime[room]["start"] == 22.5
    with pytest.raises(ServiceValidationError):  # no good-night routine learned there
        await hass.services.async_call("glow_pilot", "set_bedtime", {"area_id": "kokken", "enabled": False},
                                       blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("glow_pilot", "set_bedtime", {"area_id": room, "start": "25:00"},
                                       blocking=True)


# ---------- away lights switch ----------

async def test_away_lights_switch(hass, gp, freezer, hass_storage):
    entry, calls = gp
    engine = entry.runtime_data
    engine.routines.rng.seed(1)
    await switch(hass, "switch.glow_pilot_kokken")
    await switch(hass, "switch.glow_pilot_away_lights", False)
    assert hass_storage[STORE_KEY]["data"]["away_lights"] is False
    hass.states.async_set("zone.home", "0")
    await hass.async_block_till_done()
    for _ in range(12):
        await later(hass, freezer, 60)
    assert engine.routines.away == {} and not calls["on"]
    await switch(hass, "switch.glow_pilot_away_lights")
    for _ in range(12):
        await later(hass, freezer, 60)
    assert engine.routines.away["light"] == "light.kitchen"


# ---------- the panel payload ----------

async def test_panel_payload(hass, gp, hass_ws_client, freezer):
    entry, _ = gp
    engine = entry.runtime_data
    await setstate(hass, "light.bordlampe", "on", {**CT, "supported_color_modes": ["color_temp", "hs"],
                                                   "color_mode": "hs", "hs_color": [228.0, 88.0], "brightness": 51})
    await hass.services.async_call("glow_pilot", "save_mood", {"area_id": "stue", "name": "Lørdag"}, blocking=True)
    _, data = await ws_panel(hass, hass_ws_client)
    assert data["loaded"] and data["house"]["night"] == {"start": "23:00", "end": "06:00", "set": False}
    assert data["house"]["smoke"]["on"] and data["house"]["smoke"]["entity"] == "switch.glow_pilot_smoke_alarm_light"
    assert data["house"]["away"]["entity"] == "switch.glow_pilot_away_lights"
    rooms = {r["area_id"]: r for r in data["rooms"]}
    assert [r["name"] for r in data["rooms"]] == sorted((r["name"] for r in data["rooms"]), key=str.casefold)
    stue = rooms["stue"]
    assert stue["mode"] == "shadow" and stue["room_type"] == "living" and not stue["room_type_set"]
    assert stue["signals"]["available"] and stue["signals"]["entity"] == "switch.glow_pilot_stue_signals"
    assert stue["buttons"]["available"] and stue["buttons"]["entity"] == "switch.glow_pilot_stue_buttons"
    assert stue["tv"] == ["media_player.hisense_television"]
    assert stue["own_moods"] == [{"key": "Lørdag", "name": "Lørdag", "swatches": [
        {"hs": [228.0, 88.0], "pct": 20}, {"off": True}, {"off": True}, {"off": True}]}]
    film = next(m for m in data["builtin_moods"] if m["key"] == "film")
    assert film["icon"] == "mdi:movie-open" and {"hs": [228.0, 88.0], "pct": 8} in film["swatches"]
    caps = {x["entity_id"]: x for x in stue["lights"]}
    assert caps["light.loft"]["caps"] == ["onoff"] and caps["light.bordlampe"]["signal_lamp"]
    bad = rooms["badevaerelse"]
    assert bad["learned"]["max_pct"] == 80 and bad["learned"]["timeout_min"] == 10  # copied from the automation
    oscar = rooms["oscar_vaerelse"]
    assert oscar["bedtime"]["start"] == "22:30" and oscar["bedtime"]["enabled"]
    assert oscar["bedtime"]["from_entity"] == "automation.godnat"
    assert data["unassigned"] == [{"entity_id": "light.loose", "name": "Løs lampe"}]
    # The move from the owner's automations.
    rows = {r["alias"]: r for r in data["migration"]}
    assert rows["Bad lys bevægelse"]["kinds"] == ["motion"] and rows["Bad lys bevægelse"]["state"] == "on"
    assert rows["Bad lys bevægelse"]["entity_id"] == "automation.bad_lys" and not rows["Bad lys bevægelse"]["covered"]
    assert rows["Bad lys bevægelse"]["learned"]["badevaerelse"]["max_pct"] == 80
    assert [a["area_id"] for a in rows["Stue og bad"]["areas"]] == ["badevaerelse", "stue"]
    assert rows["Badeværelse knap tænd/sluk"]["kinds"] == ["buttons"]
    assert rows["Blink alt lys røgalarm"]["covered"]  # the smoke alarm light is on by default
    assert rows["Tv aften Samlet"]["kinds"] == ["tv"]
    assert "Stue termostat knap 3" not in rows  # no lights: not listed
    assert rows["Freja LED"]["kinds"] == ["buttons"]  # a LED strip on a plug counts as a lamp
    assert {x["alias"] for x in bad["switch_over"]} == {"Bad lys bevægelse", "Badeværelse knap tænd/sluk"}
    # The shadow log: comparisons with agreement, kept over a restart.
    engine.comparisons["badevaerelse"] = __import__("collections").deque([
        {"time": "2026-12-13T18:00:00+00:00", "trigger": "binary_sensor.bad_motion", "proposed": "turn_on",
         "pct": 80, "k": 2500, "actual_by": "automation", "actual_pct": 78, "actual_k": 2600},
        {"time": "2026-12-13T18:30:00+00:00", "trigger": "binary_sensor.bad_motion", "proposed": "turn_on",
         "pct": 80, "k": 2500, "actual_by": "automation", "actual_pct": 40, "actual_k": 2600}], maxlen=20)
    _, data = await ws_panel(hass, hass_ws_client)
    bad = next(r for r in data["rooms"] if r["area_id"] == "badevaerelse")
    assert bad["agreement"] == {"n": 2, "agree": 1, "pct": 50}
    assert [c["agree"] for c in bad["comparisons"]] == [False, True]  # newest first


async def test_comparisons_stored(hass, gp, freezer, hass_storage):
    await setstate(hass, "binary_sensor.bad_motion", "on")
    await later(hass, freezer, 5)
    await later(hass, freezer, 31)
    stored = hass_storage[STORE_KEY]["data"]["comparisons"]["badevaerelse"]
    assert stored[-1]["trigger"] == "binary_sensor.bad_motion" and stored[-1]["proposed"] == "turn_on"


# ---------- switch a room over ----------

async def test_switch_room_over(hass, gp, hass_ws_client):
    entry, calls = gp
    engine = entry.runtime_data
    hass.states.async_set("automation.bad_knap", "off", {"friendly_name": "Badeværelse knap tænd/sluk",
                                                         "id": "1783244171413"})
    ws, _ = await ws_panel(hass, hass_ws_client)
    await ws.send_json({"id": 2, "type": "glow_pilot/switch_over", "area_id": "badevaerelse"})
    res = await ws.receive_json()
    assert res["success"], res
    # Only what is on and fully covered once the bathroom is in control mode; the two-room one stays on.
    assert res["result"]["turned_off"] == ["automation.bad_lys"]
    assert engine.is_control("badevaerelse")
    assert [c.data["entity_id"] for c in calls["auto_off"]] == [["automation.bad_lys"]]
    rows = {r["alias"]: r for r in res["result"]["panel"]["migration"]}
    assert rows["Bad lys bevægelse"]["covered"] and not rows["Stue og bad"]["covered"]
    assert hass.states.get("switch.glow_pilot_badevaerelse").state == "on"
    await ws.send_json({"id": 3, "type": "glow_pilot/switch_over", "area_id": "nowhere"})
    assert (await ws.receive_json())["success"] is False


def test_panel_js_syntax():
    assert PANEL_JS.exists()
    node = shutil.which("node") or "/usr/bin/node"
    if not Path(node).exists():
        pytest.skip("node not installed")
    subprocess.run([node, "--check", str(PANEL_JS)], check=True, capture_output=True)
    text = PANEL_JS.read_text(encoding="utf-8")
    for name in ("glow-pilot-panel", "glow_pilot/panel", "glow_pilot/switch_over", "automation"):
        assert name in text
