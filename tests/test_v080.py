"""0.8.0: the owner picks what each button does in the panel (press, double, hold, turn and which room)."""

import pytest

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from custom_components.glow_pilot.buttons import EVENT_PRESSED, button_key

from .test_v050 import BAD_W, COL, W, entry_engine, gp, push, sent, setstate, switch  # noqa: F401 - the fixture

KITCHEN = "event.koekken_knap_button_1"


async def set_button(hass, key, kind, value):
    await hass.services.async_call("glow_pilot", "set_button", {"key": key, "kind": kind, "value": value},
                                   blocking=True)
    await hass.async_block_till_done()


async def test_a_press_shows_up_in_the_panel(hass, gp):
    seen = []
    hass.bus.async_listen(EVENT_PRESSED, lambda ev: seen.append(dict(ev.data)))
    b = entry_engine(hass).buttons
    rid = b.by_entity[KITCHEN]
    await push(hass, KITCHEN, "multi_press_2")
    assert seen == [{"key": button_key(rid, None), "kind": "double"}]
    p = b.panel()
    assert p["last"]["key"] == button_key(rid, None)
    kitchen = next(r for r in p["remotes"] if r["id"] == rid)
    assert kitchen["buttons"][0]["kinds"] == ["press", "double", "hold"]
    assert kitchen["buttons"][0]["auto"]["double"] == "moods"
    assert all(r["name"] != "Stue termostat" for r in p["remotes"])  # not a remote: not offered


async def test_chosen_actions_win_and_survive(hass, gp):
    _, calls = gp
    b = entry_engine(hass).buttons
    key = button_key(b.by_entity[KITCHEN], None)
    await switch(hass, "switch.glow_pilot_kokken_buttons")
    await set_button(hass, key, "press", "on")
    await setstate(hass, "light.kitchen", "on")
    await push(hass, KITCHEN, "multi_press_1")
    assert sent(calls)[-1][0] == "turn_on"  # "on", not toggle
    await set_button(hass, key, "double", "mood:film")
    await push(hass, KITCHEN, "multi_press_2")
    assert entry_engine(hass).active_mood["kokken"] == "film"
    await set_button(hass, key, "press", "nothing")
    n = len(sent(calls))
    await push(hass, KITCHEN, "multi_press_1")
    assert len(sent(calls)) == n
    assert b.store_data()["button_actions"][key] == {"double": "mood:film", "press": "nothing"}
    await set_button(hass, key, "press", "auto")
    assert b.custom[key] == {"double": "mood:film"}


async def test_another_room_and_all_off(hass, gp):
    _, calls = gp
    b = entry_engine(hass).buttons
    key = button_key(b.by_entity[KITCHEN], None)
    await switch(hass, "switch.glow_pilot_stue")  # the living room in control mode
    await set_button(hass, key, "area", "stue")
    await set_button(hass, key, "press", "on")
    await push(hass, KITCHEN, "multi_press_1")
    assert {x for s, d in sent(calls) if s == "turn_on" for x in d["entity_id"]} >= {"light.sofa_1"}
    await set_button(hass, key, "hold", "all_off")
    await setstate(hass, "light.sofa_1", "on", {**COL, "brightness": 128})
    await push(hass, KITCHEN, "long_press")
    assert any(s == "turn_off" and "light.sofa_1" in d["entity_id"] for s, d in sent(calls))
    assert all("light.kitchen" not in d["entity_id"] for s, d in sent(calls) if s == "turn_off")  # shadow: logged


async def test_wheel_can_turn_colour_temperature(hass, gp):
    _, calls = gp
    b = entry_engine(hass).buttons
    rid = b.by_entity[W + "7"]
    channel = b.remotes[rid].entities[W + "7"][0]
    await switch(hass, "switch.glow_pilot_stue")
    await set_button(hass, button_key(rid, channel), "rotate", "kelvin")
    await setstate(hass, "light.sofa_1", "on", {**COL, "brightness": 128, "color_temp_kelvin": 2700})
    await push(hass, W + "7", "multi_press_2")  # up, 2 clicks: cooler
    assert sent(calls)[-1] == ("turn_on", {"entity_id": ["light.sofa_1"], "color_temp_kelvin": 3200})
    wheel = next(r for r in b.panel()["remotes"] if r["id"] == rid)
    row = next(x for x in wheel["buttons"] if x["channel"] == channel)
    assert "rotate" in row["kinds"] and row["chosen"] == {"rotate": "kelvin"}


async def test_bad_choices_are_refused(hass, gp):
    b = entry_engine(hass).buttons
    key = button_key(b.by_entity[KITCHEN], None)
    with pytest.raises(ServiceValidationError):
        await set_button(hass, key, "rotate", "all_off")
    with pytest.raises(ServiceValidationError):
        await set_button(hass, key, "area", "nowhere")
    thermostat = button_key(b.by_entity["event.stue_termostat_button_4"], None)
    with pytest.raises(ServiceValidationError):
        await set_button(hass, thermostat, "press", "toggle")
    assert BAD_W


def test_deconz_zwave_and_shelly_words():
    from custom_components.glow_pilot.buttons import Press, from_deconz, from_shelly, from_zwave

    assert from_deconz({"event": 1002}) == Press("press", channel=1)
    assert from_deconz({"event": 2004}) == Press("double", channel=2)
    assert from_deconz({"event": 3001}) == Press("hold", channel=3)
    assert from_deconz({"event": 3003}) == Press("release", channel=3)
    assert from_deconz({"event": 1000}) is None
    zw = {"command_class": 91, "property_key": "002"}
    assert from_zwave({**zw, "value": "KeyPressed"}) == Press("press", channel=2)
    assert from_zwave({**zw, "value": "KeyHeldDown"}) == Press("hold", channel=2)
    assert from_zwave({**zw, "value": "KeyReleased"}) == Press("release", channel=2)
    assert from_zwave({"command_class": 38, "value": "KeyPressed"}) is None
    assert from_shelly({"click_type": "single", "channel": 1}) == Press("press")
    assert from_shelly({"click_type": "double", "channel": 2}) == Press("double", channel=2)
    assert from_shelly({"click_type": "long", "channel": 1}) == Press("hold")


async def test_a_shelly_long_press_steps_once(hass, gp, freezer):
    from homeassistant.helpers import device_registry as dr

    from .test_v050 import later

    _, calls = gp
    entry = hass.config_entries.async_entries("glow_pilot")[0]
    dev = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("shelly", "i3")},
                                                 name="Shelly i3")
    b = entry_engine(hass).buttons
    key = button_key(dev.id, None)
    b.remotes.pop(dev.id, None)
    await switch(hass, "switch.glow_pilot_kokken_buttons")
    hass.bus.async_fire("shelly.click", {"device_id": dev.id, "channel": 1, "click_type": "single"})
    await hass.async_block_till_done()
    assert b.last["key"] == key  # shows up in the panel at the first press
    await set_button(hass, key, "area", "kokken")
    await setstate(hass, "light.kitchen", "on", {"supported_color_modes": ["brightness"], "color_mode": "brightness",
                                                 "brightness": 255})
    hass.bus.async_fire("shelly.click", {"device_id": dev.id, "channel": 1, "click_type": "long"})
    await hass.async_block_till_done()
    n = len(sent(calls))
    await later(hass, freezer, 3)
    assert len(sent(calls)) == n  # no running dim after Shelly's single "long"


# ---------- lamps on a smart plug ----------

@pytest.mark.parametrize(("name", "lamp"), [
    ("Holly LED", True), ("switch.holly_led", True), ("Julelys stue", True), ("Bordlampe", True),
    ("LED strip køkken", True), ("Kaffemaskine", False), ("Vaskemaskine", False), ("Child lock", False),
    ("Status LED", False), ("Glow Pilot Stue", False), ("Ledning", False), ("Elysee", False),
])
def test_what_looks_like_a_lamp(name, lamp):
    from custom_components.glow_pilot.discovery import _looks_like_lamp

    assert _looks_like_lamp(name) is lamp


async def test_a_lamp_on_a_plug_is_offered_and_taken(hass, tmp_path):
    from .common import CT, add, setup

    add(hass, "light.hall", "Hallway", **CT)
    add(hass, "switch.holly_led", "Holly", "off")
    add(hass, "switch.coffee", "Kitchen", "off")
    entry = await setup(hass, tmp_path)
    e = entry.runtime_data
    offers = e.plug_offers()
    assert [o["entity_id"] for o in offers] == ["switch.holly_led"] and offers[0]["area"] == "Holly"
    await hass.services.async_call("glow_pilot", "take_plug", {"entity_id": "switch.holly_led"}, blocking=True)
    await hass.async_block_till_done()
    light = next((x for x in er.async_get(hass).entities.values() if x.platform == "switch_as_x"), None)
    assert light and light.platform == "switch_as_x" and light.area_id  # in the switch's own room
    await e.async_refresh()
    assert e.plug_offers() == []
    assert any(light.entity_id in a.lights for a in e.light_areas.values())
    assert er.async_get(hass).async_get("switch.holly_led").hidden_by  # still there for the owner's automations


async def test_not_a_lamp_is_not_offered_again(hass, tmp_path):
    from .common import CT, add, setup

    add(hass, "light.hall", "Hallway", **CT)
    add(hass, "switch.julelys", "Hallway", "off")
    entry = await setup(hass, tmp_path)
    await hass.services.async_call("glow_pilot", "ignore_plug", {"entity_id": "switch.julelys"}, blocking=True)
    assert entry.runtime_data.plug_offers() == []
    assert entry.runtime_data._store_data()["plug_ignored"] == ["switch.julelys"]
