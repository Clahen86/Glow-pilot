"""0.4.0: signal lights – price tint and finished machines on one colour lamp per room."""

from datetime import timedelta

import pytest
import yaml
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import signals
from custom_components.glow_pilot.const import STORE_KEY
from custom_components.glow_pilot.discovery import Area

from .common import CT, DIM, add, setup

COL = {"supported_color_modes": ["color_temp", "hs", "xy"], "color_mode": "color_temp",
       "min_color_temp_kelvin": 1801, "max_color_temp_kelvin": 6535, "supported_features": 32}
LAMP_ON = {**COL, "friendly_name": "Bordlampe", "brightness": 63, "color_temp_kelvin": 2202}
LAMP = "light.bordlampe"
MOTION = "binary_sensor.stue_motion"
PRICE = "sensor.energipilot_prisniveau"
WASHER, DRYER = "sensor.vaskemaskine_status", "sensor.torretumbler_status"
SIGNALS = "switch.glow_pilot_stue_signals"
DECISION = "sensor.glow_pilot_stue_last_decision"
OPTIONS = ["off", "running", "finishing", "finished", "alert"]

OWNER_AUTOMATION = [{
    "id": "vaskemaskine_faerdig_device_id_final",
    "alias": "Vaskemaskine og Tørretumbler - Optimeret Fuld Automatisering",
    "triggers": [
        {"trigger": "numeric_state", "entity_id": "sensor.torretumbler_power", "below": 6, "id": "dryer_finished"},
        {"trigger": "state", "entity_id": "sensor.vaskestatus_strategisk", "id": "price_change"},
    ],
    "actions": [{"choose": [{"conditions": [{"condition": "trigger", "id": "price_change"}], "sequence": [
        {"action": "light.turn_on", "target": {"entity_id": LAMP}, "data": {"color_name": "blue"}}]}],
        "default": [{"action": "light.turn_on", "target": {"entity_id": LAMP},
                     "data": {"color_name": "purple", "brightness_pct": 60}}]}],
}]


def add_platform(hass, entity_id, platform, unique_id, state, **attrs):
    domain, obj = entity_id.split(".")
    er.async_get(hass).async_get_or_create(domain, platform, unique_id, suggested_object_id=obj,
                                           original_device_class="enum")
    hass.states.async_set(entity_id, state, attrs)


def living(hass):
    add(hass, LAMP, "Stue", "on", **LAMP_ON)
    add(hass, "light.aaa_spot", "Stue", "on", **COL)  # alphabetically first, but a ceiling spot
    add(hass, "light.sofalys_1", "Stue", "on", **COL)  # a member of the ceiling group below
    add(hass, "light.loft_group", "Stue", "on", **COL)
    hass.states.async_set("light.loft_group", "on", {**COL, "entity_id": ["light.sofalys_1"]})
    add(hass, "light.sofa_dim", "Stue", **DIM)
    add(hass, MOTION, "Stue", device_class="motion")
    add(hass, "light.kitchen_ct", "Kitchen", **CT)  # no colour light: no signals
    add(hass, "binary_sensor.kitchen_motion", "Kitchen", device_class="motion")
    add_platform(hass, PRICE, "energy_pilot", "energy_pilot_price_level", "mid", options=["cheap", "mid", "dear"])
    add_platform(hass, WASHER, "appliance_watch", "w_status", "off", options=OPTIONS, name="Vaskemaskine",
                 kind="washer")
    add_platform(hass, DRYER, "appliance_watch", "d_status", "off", options=OPTIONS, name="Tørretumbler")
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -20})


@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-12-13 18:00:00+00:00")
    living(hass)
    entry = await setup(hass, tmp_path)
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    return entry, calls


async def later(hass, freezer, seconds):
    freezer.tick(timedelta(seconds=seconds))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()


async def setstate(hass, eid, state, attrs=None, context=None):
    hass.states.async_set(eid, state, attrs if attrs is not None else hass.states.get(eid).attributes, context=context)
    await hass.async_block_till_done()


async def signals_on(hass):
    await hass.services.async_call("switch", "turn_on", {"entity_id": SIGNALS}, blocking=True)
    await hass.async_block_till_done()


def lamp_calls(calls):
    return [c.data for c in calls["on"] + calls["off"] if LAMP in c.data["entity_id"]]


# ---------- discovery ----------

async def test_sources_found_by_platform(hass, gp):
    entry, _ = gp
    sig = entry.runtime_data.signals
    assert sig.price == PRICE
    assert sig.appliances == {WASHER: {"name": "Vaskemaskine", "colour": signals.GREEN},
                              DRYER: {"name": "Tørretumbler", "colour": signals.PURPLE}}
    status = hass.states.get("sensor.glow_pilot_status").attributes["signals"]
    assert status["price_level"] == PRICE and status["appliances"] == [DRYER, WASHER]


def test_machine_colour():
    assert signals.machine_colour("Tørretumbler") == signals.PURPLE
    assert signals.machine_colour("Dryer") == signals.PURPLE
    assert signals.machine_colour("Maskine", "dryer") == signals.PURPLE
    assert signals.machine_colour("Opvaskemaskine") == signals.GREEN
    assert signals.machine_colour("Vaskemaskine") == signals.GREEN


# ---------- the signal lamp ----------

def test_pick_lamp_prefers_table_lamp_not_group_or_ceiling():
    caps = {"light.a_spot": ["color"], "light.b": ["color"], "light.bordlampe": ["color"], "light.dim": ["brightness"]}
    area = Area("stue", "Stue", "living", lights=sorted(caps), caps=caps)
    assert signals.pick_lamp(area, {}, set()) == "light.bordlampe"
    assert signals.pick_lamp(area, {}, {"light.bordlampe"}) == "light.b"  # a group member only as last resort
    assert signals.pick_lamp(Area("k", "Køkken", "kitchen", ["light.dim"], caps={"light.dim": ["brightness"]}),
                             {}, set()) is None
    other = Area("x", "Kontor", "other", ["light.a", "light.b"], caps={"light.a": ["color"], "light.b": ["color"]})
    assert signals.pick_lamp(other, {"light.b": "Gulvlampe"}, set()) == "light.b"


async def test_lamp_choice_shown_and_overridable(hass, gp, hass_storage):
    entry, _ = gp
    assert entry.runtime_data.signals.lamps == {"stue": LAMP}
    assert hass.states.get("switch.glow_pilot_stue").attributes["signal_lamp"] == LAMP
    assert hass.states.get("switch.glow_pilot_kitchen").attributes["signal_lamp"] is None
    assert hass.states.get(SIGNALS).state == "off"
    assert hass.states.get("switch.glow_pilot_kitchen_signals") is None
    await hass.services.async_call("glow_pilot", "set_signal_lamp", {"area_id": "stue", "entity_id": "light.aaa_spot"},
                                   blocking=True)
    await hass.async_block_till_done()
    assert hass.states.get("switch.glow_pilot_stue").attributes["signal_lamp"] == "light.aaa_spot"
    assert hass_storage[STORE_KEY]["data"]["signal_lamps"] == {"stue": "light.aaa_spot"}
    await hass.services.async_call("glow_pilot", "set_signal_lamp", {"area_id": "stue"}, blocking=True)
    assert entry.runtime_data.signals.lamps["stue"] == LAMP


# ---------- price tint ----------

async def test_price_tint_follows_level_and_restores(hass, gp, freezer):
    _, calls = gp
    await signals_on(hass)
    await setstate(hass, PRICE, "cheap")
    assert lamp_calls(calls) == []  # nobody in the room
    await setstate(hass, MOTION, "on")
    assert lamp_calls(calls)[-1] == {"entity_id": [LAMP], "hs_color": signals.TINT["cheap"]}
    await setstate(hass, PRICE, "dear")
    assert lamp_calls(calls)[-1]["hs_color"] == signals.TINT["dear"]
    await setstate(hass, PRICE, "mid")
    assert lamp_calls(calls)[-1] == {"entity_id": [LAMP], "brightness": 63, "color_temp_kelvin": 2202}
    assert len(lamp_calls(calls)) == 3
    assert hass.states.get(DECISION).state == "signal"


async def test_price_tint_ends_when_room_empty(hass, gp, freezer):
    _, calls = gp
    await signals_on(hass)
    await setstate(hass, MOTION, "on")
    await setstate(hass, PRICE, "dear")
    await setstate(hass, MOTION, "off")
    await later(hass, freezer, 10 * 60)
    assert len(lamp_calls(calls)) == 1  # 10 min after the last motion: still someone there
    await later(hass, freezer, 6 * 60)
    assert lamp_calls(calls)[-1] == {"entity_id": [LAMP], "brightness": 63, "color_temp_kelvin": 2202}
    assert "nobody in the room" in hass.states.get(DECISION).attributes["reason"]


async def test_price_never_switches_lamp_on(hass, gp):
    _, calls = gp
    await signals_on(hass)
    await setstate(hass, LAMP, "off", COL)
    await setstate(hass, MOTION, "on")
    await setstate(hass, PRICE, "cheap")
    assert lamp_calls(calls) == []
    # Switched on by hand while the price is cheap: the lamp shows it.
    await setstate(hass, LAMP, "on", LAMP_ON)
    assert lamp_calls(calls)[-1]["hs_color"] == signals.TINT["cheap"]


async def test_no_price_tint_in_film_or_at_night(hass, gp, freezer):
    entry, calls = gp
    await signals_on(hass)
    await setstate(hass, MOTION, "on")
    await hass.services.async_call("glow_pilot", "set_mood", {"area_id": "stue", "mood": "film"}, blocking=True)
    n = len(lamp_calls(calls))
    await setstate(hass, PRICE, "dear")
    assert len(lamp_calls(calls)) == n
    await hass.services.async_call("glow_pilot", "set_mood", {"area_id": "stue", "mood": "none"}, blocking=True)
    freezer.move_to("2026-12-13 23:30:00+00:00")
    await setstate(hass, MOTION, "off")
    await setstate(hass, MOTION, "on")
    await setstate(hass, PRICE, "cheap")
    assert len(lamp_calls(calls)) == n
    assert "stue" not in entry.runtime_data.signals.tint


async def test_hand_change_wins_over_tint(hass, gp, freezer):
    entry, calls = gp
    await signals_on(hass)
    await setstate(hass, MOTION, "on")
    await setstate(hass, PRICE, "cheap")
    await later(hass, freezer, 10)
    await setstate(hass, LAMP, "on", {**LAMP_ON, "brightness": 200}, Context())
    assert "stue" not in entry.runtime_data.signals.tint
    n = len(lamp_calls(calls))
    await setstate(hass, PRICE, "mid")
    assert len(lamp_calls(calls)) == n  # nothing to restore: the owner's change stays


# ---------- finished machines ----------

async def test_pulse_three_times_then_restore(hass, gp, freezer):
    _, calls = gp
    await signals_on(hass)
    await setstate(hass, MOTION, "on")
    await setstate(hass, WASHER, "running")
    await setstate(hass, WASHER, "finished")
    for _ in range(6):
        await later(hass, freezer, 1)
    sent = lamp_calls(calls)
    assert [c["brightness_pct"] for c in sent[:6]] == [100, 15, 100, 15, 100, 15]
    assert all(c["hs_color"] == signals.GREEN for c in sent[:6])
    assert sent[6] == {"entity_id": [LAMP], "brightness": 63, "color_temp_kelvin": 2202}
    assert len(sent) == 7


async def test_dryer_purple_and_off_lamp_goes_off_again(hass, gp, freezer):
    _, calls = gp
    await signals_on(hass)
    await setstate(hass, LAMP, "off", COL)
    await setstate(hass, MOTION, "on")
    await setstate(hass, DRYER, "running")
    await setstate(hass, DRYER, "finished")
    await later(hass, freezer, 7)
    sent = lamp_calls(calls)
    assert sent[0]["hs_color"] == signals.PURPLE
    assert sent[-1] == {"entity_id": [LAMP]} and calls["off"]


async def test_finished_waits_for_presence_once(hass, gp, freezer):
    _, calls = gp
    await signals_on(hass)
    await setstate(hass, WASHER, "running")
    await setstate(hass, WASHER, "finished")
    assert lamp_calls(calls) == []
    assert hass.states.get("sensor.glow_pilot_status").attributes["signals"]["pending"] == ["Vaskemaskine"]
    await later(hass, freezer, 30 * 60)
    await setstate(hass, MOTION, "on")
    await later(hass, freezer, 7)
    assert len(lamp_calls(calls)) == 7
    await setstate(hass, MOTION, "off")
    await later(hass, freezer, 20 * 60)
    await setstate(hass, MOTION, "on")
    await later(hass, freezer, 7)
    assert len(lamp_calls(calls)) == 7  # shown once


async def test_finished_expires_after_two_hours(hass, gp, freezer):
    _, calls = gp
    await signals_on(hass)
    await setstate(hass, WASHER, "running")
    await setstate(hass, WASHER, "finished")
    await later(hass, freezer, 2 * 3600 + 60)
    await setstate(hass, MOTION, "on")
    await later(hass, freezer, 7)
    assert lamp_calls(calls) == []


async def test_no_pulse_during_film_or_after_restart(hass, gp, freezer):
    _, calls = gp
    await signals_on(hass)
    await setstate(hass, MOTION, "on")
    await hass.services.async_call("glow_pilot", "set_mood", {"area_id": "stue", "mood": "film"}, blocking=True)
    n = len(lamp_calls(calls))
    await setstate(hass, WASHER, "unavailable")
    await setstate(hass, WASHER, "finished")  # back after a restart: not a new finish
    await setstate(hass, DRYER, "running")
    await setstate(hass, DRYER, "finished")
    await later(hass, freezer, 7)
    assert len(lamp_calls(calls)) == n


# ---------- shadow mode ----------

async def test_shadow_only_logs_until_signals_switch_on(hass, gp, freezer):
    entry, calls = gp
    assert not entry.runtime_data.is_control("stue")
    await setstate(hass, MOTION, "on")
    await setstate(hass, PRICE, "cheap")
    await setstate(hass, WASHER, "running")
    await setstate(hass, WASHER, "finished")
    await later(hass, freezer, 7)
    assert lamp_calls(calls) == []
    dec = hass.states.get(DECISION)
    assert dec.state == "signal" and dec.attributes["reason"].startswith("would signal")
    assert dec.attributes["signals_act"] is False
    await signals_on(hass)  # the rest of the room stays in shadow, signals act
    assert lamp_calls(calls)[-1]["hs_color"] == signals.TINT["cheap"]
    assert hass.states.get("switch.glow_pilot_stue").state == "off"
    await hass.services.async_call("switch", "turn_off", {"entity_id": SIGNALS}, blocking=True)
    await hass.async_block_till_done()
    assert lamp_calls(calls)[-1] == {"entity_id": [LAMP], "brightness": 63, "color_temp_kelvin": 2202}


# ---------- importer ----------

async def test_owner_signal_automation_covered_when_signals_on(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-12-13 18:00:00+00:00")
    living(hass)
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump(OWNER_AUTOMATION, allow_unicode=True))
    hass.config.config_dir = str(tmp_path)
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain="glow_pilot", data={}, title="Glow Pilot", unique_id="glow_pilot")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    alias = OWNER_AUTOMATION[0]["alias"]
    imp = hass.states.get("sensor.glow_pilot_import").attributes
    assert alias in imp["not_covered"] and imp["covered_by_signals"] == {}
    assert ar.async_get(hass).async_get_area("stue")
    await signals_on(hass)
    imp = hass.states.get("sensor.glow_pilot_import").attributes
    assert imp["covered_by_signals"] == {alias: ["Stue"]} and alias not in imp["not_covered"]
