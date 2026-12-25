"""0.6.1: the owner's own per-room values – own > learned > default – in decisions, the store and the panel."""

import pytest
import yaml
from pytest_homeassistant_custom_component.common import async_mock_service

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from custom_components.glow_pilot.const import STORE_KEY
from custom_components.glow_pilot.engine import VALUE_KEYS

from .common import CT, add, home, setup
from .test_engine import control, decision, later, motion

HALL_AUTOS = [
    {"id": "hall_on", "alias": "Gang lys", "triggers": [
        {"trigger": "state", "entity_id": "binary_sensor.hall_motion", "to": "on"}],
     "conditions": [{"condition": "numeric_state", "entity_id": "sensor.hall_lux", "below": 50}],
     "actions": [{"action": "light.turn_on", "target": {"entity_id": ["light.hall_1", "light.hall_2"]},
                  "data": {"brightness_pct": 80}}]},
    {"id": "hall_off", "alias": "Gang sluk", "triggers": [
        {"trigger": "state", "entity_id": "binary_sensor.hall_motion", "to": "off", "for": {"minutes": 5}}],
     "actions": [{"action": "light.turn_off", "target": {"entity_id": ["light.hall_1", "light.hall_2"]}}]},
]


@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-06-01 12:00:00+00:00")
    home(hass)
    add(hass, "sensor.bath_humidity", "Bathroom", "80", device_class="humidity")
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump(HALL_AUTOS, allow_unicode=True))
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    entry = await setup(hass, tmp_path)
    return entry, calls


async def values(hass, area="hallway", **data):
    await hass.services.async_call("glow_pilot", "set_room_values", {"area_id": area, **data}, blocking=True)
    await hass.async_block_till_done()


async def again(hass, eid="binary_sensor.hall_motion"):
    await motion(hass, eid, "off")
    await motion(hass, eid, "on")


async def test_lux_below_own_over_learned_over_default(hass, gp):
    entry, _ = gp
    engine = entry.runtime_data
    hall = engine.light_areas["hallway"]
    assert engine.value(hall, "lux_below") == 50  # learned from the owner's automation (default 25)
    hass.states.async_set("sensor.hall_lux", "45")
    await motion(hass)
    assert decision(hass).state == "turn_on"  # 45 lx under the learned 50
    await values(hass, lux_below=30)
    await again(hass)
    d = decision(hass)
    assert d.state == "skip" and d.attributes["reason"].startswith("bright enough")
    await values(hass, lux_below=None)  # back to the learned value
    await again(hass)
    assert decision(hass).state == "turn_on"


async def test_own_timeout_changes_off_timing(hass, gp, freezer):
    _, calls = gp
    await control(hass)
    await motion(hass)
    assert calls["on"]
    hass.states.async_set("light.hall_1", "on", CT, context=calls["on"][-1].context)
    await hass.async_block_till_done()
    await values(hass, timeout_min=1)
    assert hass.states.get("switch.glow_pilot_hallway").attributes["timeout_min"] == 1
    await motion(hass, state="off")
    later(hass, freezer, 1.5)  # learned would be 5 min
    await hass.async_block_till_done()
    assert calls["off"] and calls["off"][-1].data["entity_id"] == ["light.hall_1"]
    assert decision(hass).attributes["reason"] == "no motion for 1 min"


async def test_own_brightness_values(hass, gp, freezer):
    entry, _ = gp
    engine = entry.runtime_data
    hass.states.async_set("sensor.hall_lux", "60")
    await values(hass, lux_below=100, max_pct=70, min_pct=20, smart=["follow_day", "daylight", "night_light"])
    await motion(hass)
    d = decision(hass)
    # Day: full by the sun, 60 of 100 lx of daylight takes 30 % off, and the own cap (70) is the top.
    assert d.state == "turn_on" and d.attributes["basis"] == "lux" and d.attributes["brightness_pct"] == 70
    freezer.move_to("2026-06-01 23:30:00+00:00")
    await values(hass, night_pct=4)
    await again(hass)
    assert decision(hass).attributes["brightness_pct"] == 4


async def test_auto_on_lights_warn_and_humidity(hass, gp, freezer):
    entry, calls = gp
    engine = entry.runtime_data
    await values(hass, auto_on_lights=["light.hall_2"])
    await motion(hass)
    assert decision(hass).attributes["targets"] == ["light.hall_2"]
    await values(hass, auto_on_lights=[])
    await again(hass)
    assert decision(hass).state == "skip"
    with pytest.raises(ServiceValidationError):
        await values(hass, auto_on_lights=["light.bath"])
    # Bathroom: a humidity sensor, nothing learned. Own threshold holds the light on; own warn dims first.
    bath = engine.light_areas["bathroom"]
    assert engine.value(bath, "humidity_hold_above") is False and engine.value(bath, "warn") is False
    await control(hass, "switch.glow_pilot_bathroom")
    await values(hass, "bathroom", humidity_hold_above=75, warn=True)
    assert engine.humidity_gates(bath) == {"sensor.bath_humidity": 75.0}
    await motion(hass, "binary_sensor.bath_motion")
    hass.states.async_set("light.bath", "on", {**CT, "brightness": 200}, context=calls["on"][-1].context)
    await hass.async_block_till_done()
    await motion(hass, "binary_sensor.bath_motion", "off")
    later(hass, freezer, 11)
    await hass.async_block_till_done()
    assert decision(hass, "bathroom").state == "hold"
    await values(hass, "bathroom", humidity_hold_above="off")
    assert engine.humidity_gates(bath) == {}
    later(hass, freezer, 1.1)
    await hass.async_block_till_done()
    d = decision(hass, "bathroom")
    assert d.state == "turn_off" and "dims to 5 %" in d.attributes["reason"]
    assert calls["on"][-1].data["brightness_pct"] == 5


async def test_payload_reset_and_store(hass, gp, hass_ws_client, hass_storage):
    entry, _ = gp
    engine = entry.runtime_data
    await values(hass, timeout_min=7, warn=True)

    async def room():
        ws = await hass_ws_client(hass)
        await ws.send_json({"id": 1, "type": "glow_pilot/panel"})
        res = await ws.receive_json()
        assert res["success"], res
        return next(r for r in res["result"]["rooms"] if r["area_id"] == "hallway")

    v = (await room())["values"]
    assert set(v) == set(VALUE_KEYS)
    assert all(set(x) == {"value", "learned", "default", "source"} for x in v.values())
    assert v["timeout_min"] == {"value": 7, "learned": 5, "default": 2, "source": "own"}
    assert v["lux_below"] == {"value": 50, "learned": 50, "default": 25, "source": "learned"}
    assert v["night_pct"] == {"value": 10, "learned": None, "default": 10, "source": "default"}
    assert v["warn"]["source"] == "own" and v["warn"]["value"] is True
    assert v["auto_on_lights"]["value"] == ["light.hall_1", "light.hall_2"]
    assert hass_storage[STORE_KEY]["data"]["room_values"] == {"hallway": {"timeout_min": 7, "warn": True}}
    await hass.services.async_call("glow_pilot", "reset_room_values", {"area_id": "hallway"}, blocking=True)
    v = (await room())["values"]
    assert v["timeout_min"]["source"] == "learned" and v["warn"]["source"] == "default"
    assert "hallway" not in engine.room_values
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("glow_pilot", "reset_room_values", {"area_id": "nowhere"}, blocking=True)


async def test_own_values_survive_restart(hass, gp, hass_storage):
    entry, _ = gp
    await values(hass, max_pct=60, humidity_hold_above=0)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    engine = entry.runtime_data
    hall = engine.light_areas["hallway"]
    assert engine.value(hall, "max_pct") == 60 and engine.value(hall, "humidity_hold_above") is False


def test_panel_js_edits_values():
    from .test_v060 import PANEL_JS, test_panel_js_syntax
    test_panel_js_syntax()
    text = PANEL_JS.read_text(encoding="utf-8")
    for name in ("set_room_values", "reset_room_values", "data-vrange", "data-vstep", "_dragging"):
        assert name in text
