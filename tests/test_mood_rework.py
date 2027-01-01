"""The card's moods made simple (a lamp picked first, "save as it is now" on a built-in mood), and Automatic that really
follows the day: in shadow too, never the level copied from the owner's automation, not ended by a bulb's late report."""
from datetime import timedelta

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_mock_service

from homeassistant.core import Context
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot.websocket import rooms

from .common import CT, DIM, add, home, setup

LIV = "living_room"


@pytest.fixture
async def room(hass, tmp_path, freezer):
    freezer.move_to("2026-12-13 12:00:00+00:00")
    home(hass)
    add(hass, "light.ceiling", "Living room", **CT)
    e = (await setup(hass, tmp_path)).runtime_data
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off")}
    return e, calls


async def put(hass, eid, state="on", context=None, **attrs):
    hass.states.async_set(eid, state, {**(CT if eid == "light.ceiling" else DIM), **attrs}, context=context)
    await hass.async_block_till_done()


async def drift(hass, e):
    e._drift(dt_util.utcnow())
    await hass.async_block_till_done()


# ---------- a bulb's late report ----------

async def test_a_late_report_on_the_way_to_the_mood_does_not_end_it(hass, room):
    e, _ = room
    await put(hass, "light.sofa", brightness=250)
    e.apply_mood(LIV, "cosy")
    await hass.async_block_till_done()
    e.lights["light.sofa"].sent_at -= 6.2  # as Sofalys 4, 6.2 s after the tap
    await put(hass, "light.sofa", brightness=150)
    await put(hass, "light.sofa", brightness=80)
    assert e.active_mood[LIV] == "cosy" and e.lights["light.sofa"].hold_until is None


@pytest.mark.parametrize("how", ["away from it", "a person", "long after"])
async def test_a_real_change_still_ends_it(hass, room, how):
    e, _ = room
    await put(hass, "light.sofa", brightness=90)
    e.apply_mood(LIV, "cosy")
    await hass.async_block_till_done()
    e.lights["light.sofa"].sent_at -= 60 if how == "long after" else 6
    await put(hass, "light.sofa", brightness=250 if how != "a person" else 76,
              context=Context(user_id="me") if how == "a person" else None)
    assert LIV not in e.active_mood


# ---------- Automatic ----------

async def test_automatic_follows_the_day_in_shadow_too(hass, room, freezer):
    e, calls = room
    assert not e.is_control(LIV)
    e.apply_mood(LIV, "auto")
    await hass.async_block_till_done()
    noon = calls["on"][-1].data["brightness_pct"]
    for x in ("light.sofa", "light.ceiling"):
        await put(hass, x, brightness=round(noon * 2.55))
    calls["on"].clear()
    freezer.move_to("2026-12-13 18:00:00+00:00")
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -15})
    e.lights["light.sofa"].sent_at -= 100
    await drift(hass, e)
    sent = {c.data["entity_id"][0]: c.data["brightness_pct"] for c in calls["on"]}
    assert set(sent) == {"light.sofa", "light.ceiling"} and all(v < noon for v in sent.values())


async def test_automatic_is_not_the_level_copied_from_an_automation(hass, room):
    e, _ = room
    area = e.light_areas[LIV]
    e.copied = lambda a: True
    learned = e.learned(area)
    learned.day_pct = learned.max_pct = 30
    e.learned = lambda a: learned
    assert e.room_target(area).brightness_pct == 30  # motion: as their automation
    assert e.auto_target(area).brightness_pct > 60
    e.room_values[LIV] = {"max_pct": 50}  # their own choice in the panel counts
    assert e.auto_target(area).brightness_pct == 50


async def _lux_room(hass, tmp_path, freezer, *more):
    freezer.move_to("2026-12-13 12:00:00+00:00")
    home(hass)
    for x in more:
        add(hass, x, "Living room", **DIM)
    add(hass, "sensor.living_lux", "Living room", "0", device_class="illuminance")
    e = (await setup(hass, tmp_path)).runtime_data
    return e, e.light_areas[LIV]


def _reads(hass, freezer, lux):
    """The sensor reports (after the lamps last changed)."""
    freezer.tick(timedelta(seconds=30))
    hass.states.async_set("sensor.living_lux", str(lux), force_update=True)


async def test_automatic_takes_off_what_was_learned_at_this_brightness(hass, tmp_path, freezer):
    """A curve that isn't a straight line: 40 lx at 50 %, 50 lx at full. The reading is the same 60 lx."""
    e, area = await _lux_room(hass, tmp_path, freezer)
    e.lamp_points[LIV] = {"dark": 0.0, "points": {"50": 40.0, "100": 50.0}}
    for level, outside in ((128, 20), (255, 10)):
        await put(hass, "light.sofa", brightness=level)
        _reads(hass, freezer, 60)
        e._auto_lux.clear()
        e.auto_target(area)
        assert e._auto_lux[LIV] == pytest.approx(outside, abs=0.5)
    # more daylight in the room, less from the lamp
    seen = []
    for lux in (50, 70, 95):
        _reads(hass, freezer, lux)
        e._auto_lux.clear()
        seen.append(e.auto_target(area).brightness_pct)
    assert seen[0] > seen[1] > seen[2]


async def test_the_lamp_beside_the_sensor_counts_for_itself(hass, tmp_path, freezer):
    """Learned with only the table lamp lit - also while the ceiling has no power."""
    e, area = await _lux_room(hass, tmp_path, freezer, "light.far")
    e.lamp_points[LIV] = {"dark": 0.0, "points": {"100": 74.0}}
    assert e.lit_curve(area, ["light.sofa"])[-1] == (100.0, 37.0)  # not measured alone: its share of the room's
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -20})
    await put(hass, "light.far", "unavailable")
    e.lux_sample[LIV] = (0.0, dt_util.utcnow())
    await put(hass, "light.sofa", brightness=255)
    _reads(hass, freezer, 60)
    await hass.async_block_till_done()
    assert e.lamp_sets[LIV] == {"light.sofa": {"100": 60.0}}
    assert e.lamp_points[LIV]["points"] == {"100": 74.0}  # the whole room's scale isn't touched
    assert e.lit_curve(area, ["light.sofa"])[-1] == (100.0, 60.0)
    assert e._lamps_add(area) == 60.0 and e._store_data()["lamp_sets"][LIV]


async def test_a_reading_from_before_the_lamps_changed_is_not_used(hass, tmp_path, freezer):
    e, area = await _lux_room(hass, tmp_path, freezer)
    e.lamp_points[LIV] = {"dark": 0.0, "points": {"100": 50.0}}
    await put(hass, "light.sofa", brightness=255)
    _reads(hass, freezer, 60)
    e.auto_target(area)
    assert e._auto_lux[LIV] == 10
    freezer.tick(timedelta(seconds=30))
    await put(hass, "light.sofa", brightness=50)  # dimmed; the sensor still says 60: not 50 lx more daylight
    e.auto_target(area)
    assert e._auto_lux[LIV] == 10


async def test_a_passing_cloud_only_moves_it_part_of_the_way(hass, tmp_path, freezer):
    e, area = await _lux_room(hass, tmp_path, freezer)
    e.lamp_points[LIV] = {"dark": 0.0, "points": {"100": 50.0}}
    await put(hass, "light.sofa", brightness=255)
    _reads(hass, freezer, 60)
    e._auto_lux[LIV] = 40.0
    e.auto_target(area)
    assert 10 < e._auto_lux[LIV] < 40


async def test_a_lamp_changed_by_hand_rests_while_the_others_follow(hass, room):
    e, calls = room
    for x in ("light.sofa", "light.ceiling"):
        await put(hass, x, brightness=20)
    e.apply_mood(LIV, "auto")
    await hass.async_block_till_done()
    await put(hass, "light.sofa", context=Context(user_id="me"), brightness=60)
    # (within 5 s of our own command a report counts as ours)
    e.lights["light.sofa"].sent_at -= 60
    await put(hass, "light.sofa", context=Context(user_id="me"), brightness=30)
    assert e.active_mood[LIV] == "auto"
    calls["on"].clear()
    await drift(hass, e)
    assert {c.data["entity_id"][0] for c in calls["on"]} == {"light.ceiling"}
    # every lamp off by hand: Automatic is over
    for x in ("light.sofa", "light.ceiling"):
        e.lights[x].sent_at -= 60
        await put(hass, x, "off", context=Context(user_id="me"))
    assert LIV not in e.active_mood


async def test_automatic_on_one_lamp_and_another_mood_on_one(hass, room):
    e, calls = room
    for x in ("light.sofa", "light.ceiling"):
        await put(hass, x, brightness=20)
    e.apply_mood(LIV, "auto", lights=["light.sofa"])
    await hass.async_block_till_done()
    calls["on"].clear()
    await drift(hass, e)
    assert {c.data["entity_id"][0] for c in calls["on"]} == {"light.sofa"}
    e.apply_mood(LIV, "auto")
    e.apply_mood(LIV, "night", lights=["light.ceiling"])
    await hass.async_block_till_done()
    calls["on"].clear()
    await drift(hass, e)
    assert {c.data["entity_id"][0] for c in calls["on"]} == {"light.sofa"}


# ---------- a lamp picked, and the owner's own version of a mood ----------

async def test_slider_for_one_lamp_leaves_automatic_on(hass, room):
    e, calls = room
    e.apply_mood(LIV, "auto")
    await hass.async_block_till_done()
    calls["on"].clear()
    e.set_room(LIV, brightness_pct=20, lights=["light.sofa"])
    await hass.async_block_till_done()
    assert [c.data["entity_id"] for c in calls["on"]] == [["light.sofa"]] and e.active_mood[LIV] == "auto"
    e.set_room(LIV, brightness_pct=20)
    assert LIV not in e.active_mood
    with pytest.raises(ServiceValidationError):
        e.set_room(LIV, on=True, lights=["light.bath"])


async def test_save_as_cosy_and_back_to_the_original(hass, room, hass_storage):
    e, calls = room
    await put(hass, "light.sofa", brightness=200)
    await put(hass, "light.ceiling", "off")
    assert await e.async_save_mood(LIV, "Hygge") == "cosy"
    assert rooms(hass, e, LIV)[0]["changed_moods"] == ["cosy"] and LIV not in e.own_moods
    assert hass_storage["glow_pilot.state"]["data"]["mood_looks"][LIV]["cosy"]["light.sofa"]["brightness"] == 200
    add(hass, "light.new", "Living room", **DIM)  # bought later: the built-in look
    await e.async_refresh()
    e.apply_mood(LIV, "cosy")
    await hass.async_block_till_done()
    sent = {c.data["entity_id"][0]: c.data for c in calls["on"]}
    assert sent["light.sofa"]["brightness"] == 200 and "brightness_pct" in sent["light.new"]
    assert calls["off"][-1].data["entity_id"] == ["light.ceiling"]
    await e.async_delete_mood(LIV, "cosy")
    calls["on"].clear()
    e.apply_mood(LIV, "cosy")
    await hass.async_block_till_done()
    assert all("brightness_pct" in c.data for c in calls["on"]) and len(calls["on"]) == 3
    with pytest.raises(ServiceValidationError):
        await e.async_delete_mood(LIV, "cosy")
    with pytest.raises(ServiceValidationError):
        await e.async_save_mood(LIV, "auto")


async def test_lamps_picked_the_old_way_are_forgotten(hass, tmp_path, hass_storage):
    hass_storage["glow_pilot.state"] = {"version": 1, "key": "glow_pilot.state", "data": {
        "smart_v1": True, "mood_lights": {LIV: {"cosy": ["light.sofa"]}}}}
    home(hass)
    add(hass, "light.ceiling", "Living room", **CT)
    e = (await setup(hass, tmp_path)).runtime_data
    on = async_mock_service(hass, "light", "turn_on")
    e.apply_mood(LIV, "cosy")
    await hass.async_block_till_done()
    assert len(on) == 2


# ---------- lamps that don't answer ----------

async def test_a_group_whose_bulbs_are_away_at_start_is_one_lamp(hass, tmp_path):
    home(hass)
    for x in ("light.b1", "light.b2"):
        add(hass, x, "Living room", "unavailable")
    conf = MockConfigEntry(domain="group", options={"entities": ["light.b1", "light.b2"], "group_type": "light"})
    conf.add_to_hass(hass)
    reg = er.async_get(hass)
    g = reg.async_get_or_create("light", "group", "g", suggested_object_id="loft", config_entry=conf)
    reg.async_update_entity(g.entity_id, area_id=ar.async_get(hass).async_get_or_create("Living room").id)
    hass.states.async_set("light.loft", "unavailable", CT)
    e = (await setup(hass, tmp_path)).runtime_data
    lamps = {x["entity_id"]: x for x in rooms(hass, e, LIV)[0]["lamps"]}
    assert lamps["light.loft"]["members"] == ["light.b1", "light.b2"] and lamps["light.loft"]["away"]
    assert "light.b1" not in lamps and "light.loft" not in e.light_areas[LIV].lights


async def test_another_group_is_seen_when_its_bulbs_answer(hass, room):
    e, _ = room
    add(hass, "light.b1", "Living room", "unavailable")
    add(hass, "light.zgroup", "Living room", "unavailable")
    await e.async_refresh()
    assert "light.zgroup" in e.light_areas[LIV].lights
    called = []
    e._schedule_refresh = lambda *_: called.append(1)
    hass.states.async_set("light.zgroup", "on", {**DIM, "entity_id": ["light.b1"]})
    await hass.async_block_till_done()
    assert called


async def test_away_is_shown_for_a_week_then_hidden(hass, room, freezer):
    e, _ = room
    await put(hass, "light.ceiling", "unavailable")
    await drift(hass, e)
    lamp = lambda: next(x for x in rooms(hass, e, LIV)[0]["lamps"] if x["entity_id"] == "light.ceiling")  # noqa: E731
    assert lamp()["away"] and not lamp()["gone"]
    freezer.tick(timedelta(days=8))
    await drift(hass, e)
    assert lamp()["gone"]
    await put(hass, "light.ceiling", brightness=100)
    await drift(hass, e)
    assert not lamp()["away"] and not lamp()["gone"]




async def test_a_refresh_that_ends_after_the_stop_listens_to_nothing(hass, tmp_path, freezer):
    e, _area = await _lux_room(hass, tmp_path, freezer)
    assert await hass.config_entries.async_unload(hass.config_entries.async_entries("glow_pilot")[0].entry_id)
    await e.async_refresh()
    assert e._unsub_states is None
