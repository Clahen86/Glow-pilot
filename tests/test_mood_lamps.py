"""A mood for the whole room or only the lamp picked now, and a lamp running an effect (Twinkly) keeps
it - a mood or the light of the day only sets how bright it is. A lamp that is away (a tree packed up) is skipped."""

from pytest_homeassistant_custom_component.common import async_mock_service

from custom_components.glow_pilot.engine import effect_on

from .common import CT, DIM, add, home, setup

TWINKLY = {"supported_color_modes": ["rgb"], "color_mode": "rgb", "effect_list": ["off", "0 Cotton Candy", "1 Molten Rainbow"],
           "effect": "1 Molten Rainbow", "brightness": 76, "rgb_color": [255, 151, 50]}


def _area(engine, name):
    return next(a.area_id for a in engine.light_areas.values() if a.name == name)


async def _engine(hass, tmp_path):
    home(hass)
    add(hass, "light.ceiling", "Living room", **CT)
    add(hass, "light.tree", "Living room", "on", **TWINKLY)
    entry = await setup(hass, tmp_path)
    return entry.runtime_data


def test_effect_on():
    assert effect_on(TWINKLY)
    assert not effect_on({**TWINKLY, "effect": "off"}) and not effect_on({"effect": "x"}) and not effect_on(DIM)


async def test_a_mood_is_the_whole_room_and_a_picked_lamp_only_now(hass, tmp_path, freezer):
    """A mood on one lamp used to change the mood for ever: the next tap on Cosy left the rest of the room out."""
    freezer.move_to("2026-12-13 19:00:00+00:00")
    e = await _engine(hass, tmp_path)
    living = _area(e, "Living room")
    on = async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    e.apply_mood(living, "dinner")
    await hass.async_block_till_done()
    on.clear()
    e.apply_mood(living, "cosy", lights=["light.ceiling"])
    await hass.async_block_till_done()
    assert {c.data["entity_id"][0] for c in on} == {"light.ceiling"}
    assert e.active_mood[living] == "dinner" and e.lamp_mood == {"light.ceiling": "cosy"}
    on.clear()
    e.apply_mood(living, "cosy")
    await hass.async_block_till_done()
    assert {c.data["entity_id"][0] for c in on} == {"light.ceiling", "light.sofa", "light.tree"}
    assert e.active_mood[living] == "cosy" and not e.lamp_mood
    room = next(r for r in __import__("custom_components.glow_pilot.websocket", fromlist=["rooms"]).rooms(hass, e, living))
    tree = next(x for x in room["lights"] if x["entity_id"] == "light.tree")
    assert tree["effects"] == ["0 Cotton Candy", "1 Molten Rainbow"] and tree["away"] is False


async def test_the_tree_keeps_its_effect(hass, tmp_path, freezer):
    freezer.move_to("2026-12-13 19:00:00+00:00")
    e = await _engine(hass, tmp_path)
    living = _area(e, "Living room")
    on = async_mock_service(hass, "light", "turn_on")
    async_mock_service(hass, "light", "turn_off")
    e.apply_mood(living, "christmas")
    await hass.async_block_till_done()
    tree = [c.data for c in on if "light.tree" in c.data["entity_id"]]
    assert tree and not any(k in tree[0] for k in ("rgb_color", "hs_color", "xy_color", "color_temp_kelvin", "effect"))
    assert "brightness_pct" in tree[0] or "brightness" in tree[0]
    # packed up: unavailable - left out of the mood, its pick kept for next year
    hass.states.async_set("light.tree", "unavailable", {})
    on.clear()
    e.apply_mood(living, "cosy")
    await hass.async_block_till_done()
    assert not any("light.tree" in c.data["entity_id"] for c in on)


async def test_lamps_as_their_groups(hass, tmp_path, freezer):
    """The ceiling's bulbs as one lamp: its light group - picking it for a mood picks its bulbs."""
    freezer.move_to("2026-12-13 19:00:00+00:00")
    home(hass)
    add(hass, "light.bulb_1", "Living room", **CT)
    add(hass, "light.bulb_2", "Living room", **CT)
    add(hass, "light.ceiling_group", "Living room", "on", **CT)
    hass.states.async_set("light.ceiling_group", "on", {**CT, "entity_id": ["light.bulb_1", "light.bulb_2"]})
    entry = await setup(hass, tmp_path)
    e = entry.runtime_data
    living = _area(e, "Living room")
    from custom_components.glow_pilot.websocket import rooms
    room = rooms(hass, e, living)[0]
    names = {x["entity_id"]: x["members"] for x in room["lamps"]}
    assert names["light.ceiling_group"] == ["light.bulb_1", "light.bulb_2"]
    assert "light.bulb_1" not in names and names["light.sofa"] == ["light.sofa"]


def test_identify_blinks_are_no_effect():
    """Zigbee bulbs list blink/okay/breathe as effects: not a light show - not kept, not offered."""
    z = {"effect_list": ["blink", "breathe", "okay", "channel_change", "finish_effect", "stop_effect"], "effect": "breathe"}
    assert not effect_on(z)
