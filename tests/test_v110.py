"""0.11.0: Glow Pilot does exactly what the owner's automations did (their levels, colours, times, buttons, lamps on
plugs, signals from their own sources); taking a room over, deleting the old automations after 14 days on a tap
(restorable), and Glow Pilot's own ways as one-tap suggestions."""

from datetime import timedelta

import pytest
import yaml
from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.glow_pilot import importer, learn, signals, takeover
from custom_components.glow_pilot.const import STORE_KEY

from .common import CT, DIM, add, setup

COLOUR = {"supported_color_modes": ["color_temp", "hs"], "color_mode": "color_temp",
          "min_color_temp_kelvin": 2200, "max_color_temp_kelvin": 4000}
NOT_23_06 = {"condition": "not", "conditions": [{"condition": "time", "after": "23:00:00", "before": "06:00:00"}]}
NOT_KIDS_NIGHT = {"condition": "not", "conditions": [{"condition": "or", "conditions": [
    {"condition": "template", "value_template": "{{ now().weekday() < 5 and (now().hour >= 21 or now().hour < 6) }}"},
    {"condition": "template", "value_template": "{{ now().weekday() >= 5 and (now().hour >= 22 or now().hour < 8) }}"},
]}]}

OWNER = [
    # The table lamp: 30 % on motion, never between 23 and 06 (the sofa lights are never switched on)
    {"id": "bord", "alias": "Stue - Bordlampe ved bevægelse",
     "triggers": [{"trigger": "state", "entity_id": "binary_sensor.stue_presence", "to": "on", "id": "on"},
                  {"trigger": "state", "entity_id": "binary_sensor.stue_presence", "to": "off", "id": "off"}],
     "actions": [{"choose": [
         {"conditions": [{"condition": "trigger", "id": "on"}, NOT_23_06],
          "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
                        "data": {"brightness_pct": 30}}]},
         {"conditions": [{"condition": "trigger", "id": "off"}],
          "sequence": [{"action": "light.turn_off", "target": {"entity_id": "light.bordlampe"}}]}]}]},
    # The children: 1 % white by day only (their night is week 21–06, weekend 22–08), the LED strip too
    {"id": "kids", "alias": "Ida&Freja - Lys ved bevægelse",
     "triggers": [{"trigger": "state", "entity_id": "binary_sensor.kids_presence", "to": "on", "id": "on"},
                  {"trigger": "time", "at": "19:00:00", "id": "rod"}],
     "actions": [{"choose": [
         {"conditions": [{"condition": "trigger", "id": "on"}, NOT_KIDS_NIGHT],
          "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.wiz"},
                        "data": {"brightness_pct": 1, "rgb_color": [255, 255, 255]}}]},
         {"conditions": [{"condition": "trigger", "id": "rod"}],
          "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.wiz"},
                        "data": {"brightness_pct": 1, "rgb_color": [255, 0, 0]}}]}]}]},
    # The hallway: the brightness from a template, capped at 65 % by the name
    {"id": "gang", "alias": "Ganglys - Dynamisk (Max 65% Loft)",
     "triggers": [{"trigger": "state", "entity_id": "binary_sensor.gang_motion", "to": "on"}],
     "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.gang"},
                  "data": {"brightness_pct": "{{ states('sensor.lysniveau') | int(65) }}"}}]},
    # The TV evening: TV on -> red table lamp; TV off or 02:59 -> off
    {"id": "tv", "alias": "Tv aften Samlet",
     "triggers": [{"trigger": "state", "entity_id": ["media_player.tv"], "to": "on", "id": "tv_on"},
                  {"trigger": "time", "at": "18:00:00", "id": "klokken_18"},
                  {"trigger": "state", "entity_id": ["media_player.tv"], "to": "off", "id": "tv_off"},
                  {"trigger": "time", "at": "02:59:00", "id": "klokken_0259"}],
     "actions": [{"choose": [
         {"conditions": [{"condition": "or", "conditions": [
             {"condition": "state", "entity_id": "media_player.tv", "state": "on"},
             {"condition": "trigger", "id": "klokken_18"}]}],
          "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
                        "data": {"brightness_pct": 100, "rgb_color": [255, 0, 0]}}]},
         {"conditions": [{"condition": "or", "conditions": [
             {"condition": "state", "entity_id": "media_player.tv", "state": "off"},
             {"condition": "trigger", "id": "klokken_0259"}]}],
          "sequence": [{"action": "light.turn_off", "target": {"entity_id": "light.bordlampe"}}]}]}]},
    # A button: a random colour on a long press, the LED strip (a switch) on a short press
    {"id": "ida_led", "alias": "Ida LED",
     "triggers": [{"trigger": "device", "domain": "mqtt", "device_id": "dev_ida", "type": "action",
                   "subtype": "1_short_release", "id": "ON"},
                  {"trigger": "device", "domain": "mqtt", "device_id": "dev_ida", "type": "action",
                   "subtype": "1_long_press", "id": "FARVE"}],
     "actions": [{"choose": [
         {"conditions": [{"condition": "trigger", "id": "ON"}],
          "sequence": [{"action": "switch.turn_on", "target": {"entity_id": "switch.led"}}]},
         {"conditions": [{"condition": "trigger", "id": "FARVE"}],
          "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.wiz"},
                        "data": {"hs_color": ["{{ range(0, 360) | random }}", 100]}}]}]}]},
    # The washer, told done by its power (no Appliance Watch): a colour on the table lamp
    {"id": "vask", "alias": "Vaskemaskine og Tørretumbler",
     "triggers": [{"trigger": "numeric_state", "entity_id": "sensor.vaskemaskine_power", "below": 4,
                   "for": {"minutes": 5}, "id": "washer_finished"},
                  {"trigger": "numeric_state", "entity_id": "sensor.vaskemaskine_power", "above": 10,
                   "id": "washer_started"}],
     "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.bordlampe"},
                  "data": {"rgb_color": [0, 255, 0]}}]},
]


def _area_of(e):
    return {"light.bordlampe": "stue", "light.sofa": "stue", "light.wiz": "kids", "light.gang": "gang"}.get(e)


def _analyse():
    return importer.analyse(OWNER, _area_of, lambda a: a, importer.name_is_motion, importer.name_is_lux)


# ---------- 1. the owner's way, copied ----------

def test_levels_colours_and_quiet_hours_are_copied():
    res = _analyse()
    stue, kids, gang = res.areas["stue"], res.areas["kids"], res.areas["gang"]
    assert stue.light_pct == {"light.bordlampe": 30} and stue.no_on == [(23.0, 6.0, None)]
    assert stue.auto_on_lights == {"light.bordlampe"}
    # 1 % white by day (white is no colour); the evening red of the time branch isn't the motion level
    assert kids.light_pct == {"light.wiz": 1} and "light.wiz" not in kids.light_colour
    assert sorted(kids.no_on) == [(21.0, 6.0, "week"), (22.0, 8.0, "weekend")]
    assert gang.pct_template == {"light.gang": "{{ states('sensor.lysniveau') | int(65) }}"}
    assert gang.max_pct == 65 and gang.max_from_alias


@pytest.mark.parametrize(("hour", "weekday", "inside"), [
    (21.5, 0, True), (5.0, 1, True), (7.0, 1, False), (21.5, 4, True), (21.5, 5, False), (23.0, 5, True),
    (7.5, 6, True), (8.5, 6, False)])
def test_window_by_todays_weekday(hour, weekday, inside):
    res = _analyse()
    assert any(importer.in_window(hour, w, weekday) for w in res.areas["kids"].no_on) is inside


def house(hass):
    add(hass, "light.bordlampe", "Stue", **COLOUR)
    add(hass, "light.sofa", "Stue", **CT)
    add(hass, "binary_sensor.stue_presence", "Stue", device_class="presence")
    add(hass, "light.wiz", "Kids", **COLOUR)
    add(hass, "binary_sensor.kids_presence", "Kids", device_class="presence")
    add(hass, "light.gang", "Gang", **DIM)
    add(hass, "binary_sensor.gang_motion", "Gang", device_class="motion")
    add(hass, "light.loft", "Loft", **DIM)  # a room with no automation of the owner's
    add(hass, "binary_sensor.loft_motion", "Loft", device_class="motion")
    add(hass, "media_player.tv", "Stue", "off", device_class="tv")
    add(hass, "switch.led", "Kids")
    hass.states.async_set("sensor.lysniveau", "42")
    hass.states.async_set("person.x", "home")
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -20})


@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer):
    freezer.move_to("2026-12-14 18:00:00+00:00")  # a Monday evening
    house(hass)
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump(OWNER, allow_unicode=True))
    calls = {"on": async_mock_service(hass, "light", "turn_on"), "off": async_mock_service(hass, "light", "turn_off"),
             "sw_on": async_mock_service(hass, "switch", "turn_on")}
    entry = await setup(hass, tmp_path)
    return entry, calls


async def at(hass, freezer, when):
    freezer.move_to(when)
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


async def test_rooms_start_as_the_owner_had_them(hass, gp, freezer):
    entry, calls = gp
    engine = entry.runtime_data
    assert engine.smart(engine.disc.areas["stue"]) == [] and engine.copied(engine.disc.areas["stue"])
    assert engine.smart(engine.disc.areas["loft"]) == ["follow_day", "daylight", "night_light"]
    await control(hass, "stue")
    await setstate(hass, "binary_sensor.stue_presence", "on")
    data = ons(calls, "light.bordlampe")[-1]
    # 30 %, and no colour: the owner's automation set none (the lamp keeps its own)
    assert data == {"entity_id": ["light.bordlampe"], "brightness_pct": 30}
    assert not ons(calls, "light.sofa")
    await setstate(hass, "binary_sensor.stue_presence", "off")
    hass.states.async_set("light.bordlampe", "off", COLOUR)
    await at(hass, freezer, "2026-12-14 23:30:00+00:00")
    n = len(calls["on"])
    await setstate(hass, "binary_sensor.stue_presence", "on")
    assert len(calls["on"]) == n  # never between 23 and 06, as before
    assert "doesn't switch it on" in hass.states.get("sensor.glow_pilot_stue_seneste_beslutning").attributes["reason"] \
        if hass.states.get("sensor.glow_pilot_stue_seneste_beslutning") else True


async def test_template_brightness_rendered_and_capped(hass, gp, freezer):
    _, calls = gp
    await control(hass, "gang")
    await setstate(hass, "binary_sensor.gang_motion", "on")
    assert ons(calls, "light.gang")[-1]["brightness_pct"] == 42
    hass.states.async_set("sensor.lysniveau", "90")
    await setstate(hass, "binary_sensor.gang_motion", "off")
    hass.states.async_set("light.gang", "off", DIM)
    await setstate(hass, "binary_sensor.gang_motion", "on")
    assert ons(calls, "light.gang")[-1]["brightness_pct"] == 65  # "Max 65%"


async def test_kids_daytime_level_and_no_light_in_their_night(hass, gp, freezer):
    _, calls = gp
    await control(hass, "kids")
    await at(hass, freezer, "2026-12-14 15:00:00+00:00")
    await setstate(hass, "binary_sensor.kids_presence", "on")
    assert ons(calls, "light.wiz")[-1] == {"entity_id": ["light.wiz"], "brightness_pct": 1}
    await setstate(hass, "binary_sensor.kids_presence", "off")
    hass.states.async_set("light.wiz", "off", COLOUR)
    await at(hass, freezer, "2026-12-14 21:30:00+00:00")
    n = len(calls["on"])
    await setstate(hass, "binary_sensor.kids_presence", "on")
    assert len(calls["on"]) == n


async def test_running_rooms_keep_their_ways_after_the_update(hass, tmp_path, hass_storage):
    house(hass)
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump(OWNER, allow_unicode=True))
    hass_storage[STORE_KEY] = {"version": 1, "key": STORE_KEY, "data": {"control": ["stue"]}}
    entry = await setup(hass, tmp_path)
    engine = entry.runtime_data
    stue = engine.disc.areas["stue"]
    assert engine.smart(stue) == ["follow_day", "daylight", "night_light"]
    assert engine.value(stue, "max_pct") == 100
    assert engine.smart(engine.disc.areas["kids"]) == []  # not running yet: the owner's way


async def test_smart_ways_one_tap_and_back(hass, gp):
    entry, _ = gp
    t = entry.runtime_data.takeover
    area = entry.runtime_data.disc.areas["stue"]
    keys = [s["key"] for s in t.suggestions(area)]
    assert "follow_day" in keys and "night_light" in keys and "daylight" not in keys  # no light sensor here
    await t.async_apply("stue", "follow_day")
    assert entry.runtime_data.smart(area) == ["follow_day"]
    assert {"key": "follow_day", "kind": "undo", "undoable": True} in t.suggestions(area)
    await t.async_undo("stue", "follow_day")
    assert entry.runtime_data.smart(area) == [] and "smart" not in entry.runtime_data.room_values.get("stue", {})
    await t.async_dismiss("stue", "night_light")
    assert "night_light" not in [s["key"] for s in t.suggestions(area)]


async def test_hand_corrections_suggest_a_level(hass, gp, freezer):
    entry, calls = gp
    engine = entry.runtime_data
    t = engine.takeover
    area = engine.disc.areas["stue"]
    for _ in range(3):
        t.correction(area, "light.bordlampe", 60)
    sug = next(s for s in t.suggestions(area) if s["kind"] == "level")
    assert sug["value"] == 60 and sug["direction"] == "up" and sug["phase"] == "day"
    await t.async_apply("stue", sug["key"])
    assert engine.value(area, "day_pct") == 60
    await control(hass, "stue")
    await setstate(hass, "binary_sensor.stue_presence", "on")
    assert ons(calls, "light.bordlampe")[-1]["brightness_pct"] == 60
    await t.async_undo("stue", sug["key"])
    assert engine.value(area, "day_pct") is None


# ---------- TV evening times, buttons ----------

def test_tv_times_and_button_colour_learned():
    res = learn.learn(OWNER)
    assert res.tv_times == {"lights": ["light.bordlampe"], "off_at": 2.9833333333333334, "on_at": 18.0, "off": True}
    b = res.buttons[("dev_ida", 1)]
    assert b.lights == {"switch.led", "light.wiz"}
    assert b.roles == {"press": "on", "hold": "colour"} and b.colours == {"hold": "random"}
    assert res.machines == {"sensor.vaskemaskine_power": {"alias": "Vaskemaskine og Tørretumbler", "below": 4.0,
                                                           "for_min": 5.0, "above": 10.0}}


async def test_tv_off_switches_the_lights_off(hass, gp, freezer):
    entry, calls = gp
    await control(hass, "stue")
    await at(hass, freezer, "2026-12-14 20:00:00+00:00")
    await setstate(hass, "media_player.tv", "on")
    assert entry.runtime_data.active_mood.get("stue") == "film"
    hass.states.async_set("light.bordlampe", "on", COLOUR)
    await setstate(hass, "media_player.tv", "off")
    freezer.tick(timedelta(seconds=130))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert any("light.bordlampe" in c.data["entity_id"] for c in calls["off"])


async def test_tv_evening_ends_at_its_time(hass, gp, freezer):
    entry, calls = gp
    await control(hass, "stue")
    await at(hass, freezer, "2026-12-14 22:00:00+00:00")
    await setstate(hass, "media_player.tv", "on")
    hass.states.async_set("light.bordlampe", "on", COLOUR)
    await at(hass, freezer, "2026-12-15 02:59:00+00:00")
    assert any("light.bordlampe" in c.data["entity_id"] for c in calls["off"])


# ---------- 2. signals without Appliance Watch or Energy Pilot ----------

def test_price_level_from_the_days_prices():
    day = [float(x) for x in range(24)]
    assert signals.level_of(2.0, day) == "cheap" and signals.level_of(12.0, day) == "mid"
    assert signals.level_of(20.0, day) == "dear"
    assert signals.today_prices({"raw_today": [{"start": "x", "value": v} for v in day]}) == day
    assert signals.today_prices({"prices": [{"price": v} for v in day]}) == day
    assert signals.today_prices({"today": day}) == day


async def test_machine_done_by_its_power(hass, gp, freezer):
    entry, calls = gp
    sig = entry.runtime_data.signals
    hass.states.async_set("sensor.vaskemaskine_power", "0")
    await entry.runtime_data.async_refresh()
    assert "sensor.vaskemaskine_power" in sig.power_machines
    delivered = []
    sig._deliver = lambda ev, only=None: delivered.append(ev) or True
    await setstate(hass, "sensor.vaskemaskine_power", "800")
    await setstate(hass, "sensor.vaskemaskine_power", "2")
    freezer.tick(timedelta(minutes=4))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert not delivered
    freezer.tick(timedelta(minutes=1.1))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert delivered and delivered[0]["entity"] == "sensor.vaskemaskine_power"


async def test_any_price_sensor_without_energy_pilot(hass, gp):
    entry, _ = gp
    day = [float(x) for x in range(24)]
    add(hass, "sensor.nordpool_kwh_dk2", None, "20.0", raw_today=[{"value": v} for v in day])
    await entry.runtime_data.async_refresh()
    sig = entry.runtime_data.signals
    assert sig.price == "sensor.nordpool_kwh_dk2" and sig.price_kind == "prices"
    assert sig._price_level() == "dear"


# ---------- 3. taking over, and deleting the old automations after 14 days ----------

def _cmp(by="automation", agree=True):
    return {"proposed": "turn_on", "pct": 30, "k": None, "actual_by": by,
            "actual_pct": 30 if agree else 90, "actual_k": None}


def test_readiness_leaves_out_lights_already_on():
    assert takeover.ready_agreement([_cmp()] * 9)["ready"] is False
    assert takeover.ready_agreement([_cmp()] * 10 + [_cmp("already on", False)] * 5)["ready"] is True
    r = takeover.ready_agreement([_cmp()] * 9 + [_cmp(agree=False)] * 2)
    assert r["pct"] == 82 and not r["ready"]


@pytest.fixture
async def autos(hass, gp, monkeypatch):
    """The owner's table-lamp automation as an entity (made in the UI: its id is in automations.yaml)."""
    entry, _ = gp
    hass.states.async_set("automation.bord", "on", {"friendly_name": "Stue - Bordlampe ved bevægelse", "id": "bord"})
    hass.states.async_set("automation.pkg", "on", {"friendly_name": "Pakke lys", "id": "pkg"})
    cfgs = {"automation.bord": {"id": "bord", "alias": "Stue - Bordlampe ved bevægelse"},
            "automation.pkg": {"id": "pkg", "alias": "Pakke lys"}}
    monkeypatch.setattr(takeover, "_configs_by_entity", lambda _h: cfgs)
    calls = {k: async_mock_service(hass, "automation", k) for k in ("turn_off", "turn_on", "reload")}
    return entry, calls


async def test_take_over_pauses_and_take_back_turns_on(hass, autos, monkeypatch):
    entry, calls = autos
    t = entry.runtime_data.takeover
    from custom_components.glow_pilot import panel

    monkeypatch.setattr(panel, "switch_over_list", lambda e, a: [
        {"alias": "Stue - Bordlampe ved bevægelse", "entity_id": "automation.bord"}])
    ids = await t.async_take_over("stue")
    assert ids == ["automation.bord"] and entry.runtime_data.is_control("stue")
    assert calls["turn_off"][0].data["entity_id"] == ["automation.bord"]
    assert t.rooms["stue"]["paused"] == [{"alias": "Stue - Bordlampe ved bevægelse", "entity_id": "automation.bord",
                                          "id": "bord"}]
    await t.async_take_back("stue")
    assert not entry.runtime_data.is_control("stue") and calls["turn_on"][0].data["entity_id"] == ["automation.bord"]
    assert "stue" not in t.rooms


async def test_delete_after_14_days_wait_and_restore(hass, autos, monkeypatch, tmp_path):
    entry, calls = autos
    t = entry.runtime_data.takeover
    from custom_components.glow_pilot import panel

    (tmp_path / "packages").mkdir()
    (tmp_path / "packages" / "lys.yaml").write_text("automation:\n  - id: pkg\n    alias: Pakke lys\n")
    monkeypatch.setattr(panel, "switch_over_list", lambda e, a: [
        {"alias": "Stue - Bordlampe ved bevægelse", "entity_id": "automation.bord"},
        {"alias": "Pakke lys", "entity_id": "automation.pkg"}])
    now = dt_util.utcnow()
    await t.async_take_over("stue", now=now)
    hass.states.async_set("automation.bord", "off", {"id": "bord"})
    hass.states.async_set("automation.pkg", "off", {"id": "pkg"})
    assert not t.delete_due("stue", now + timedelta(days=13))
    assert t.delete_due("stue", now + timedelta(days=14))
    await t.async_snooze("stue", now=now + timedelta(days=14))  # "Vent"
    assert not t.delete_due("stue", now + timedelta(days=20))
    assert t.delete_due("stue", now + timedelta(days=28))
    items = {x["alias"]: x for x in t.delete_list("stue")}
    assert items["Stue - Bordlampe ved bevægelse"]["ui"]
    assert not items["Pakke lys"]["ui"] and items["Pakke lys"]["file"] == "packages/lys.yaml"
    res = await t.async_delete("stue")  # "Slet"
    assert res == {"deleted": ["Stue - Bordlampe ved bevægelse"], "yaml": ["Pakke lys"]}
    left = yaml.safe_load((tmp_path / "automations.yaml").read_text())
    assert "bord" not in {a["id"] for a in left} and calls["reload"]
    assert (tmp_path / "packages" / "lys.yaml").read_text().count("Pakke lys") == 1  # never edited
    assert t.rooms["stue"]["deleted"][0]["config"]["alias"] == "Stue - Bordlampe ved bevægelse"
    await t.async_restore("stue", "bord")  # "Gendan": back exactly as it was
    back = yaml.safe_load((tmp_path / "automations.yaml").read_text())
    restored = next(a for a in back if a["id"] == "bord")
    assert restored == next(a for a in OWNER if a["id"] == "bord")
    assert not t.rooms["stue"]["deleted"]


async def test_turned_on_again_is_never_suggested_for_deletion(hass, autos, monkeypatch):
    entry, _ = autos
    t = entry.runtime_data.takeover
    from custom_components.glow_pilot import panel

    monkeypatch.setattr(panel, "switch_over_list", lambda e, a: [
        {"alias": "Stue - Bordlampe ved bevægelse", "entity_id": "automation.bord"}])
    now = dt_util.utcnow()
    await t.async_take_over("stue", now=now)
    hass.states.async_set("automation.bord", "on", {"id": "bord"})  # the owner wants it back
    assert not t.delete_due("stue", now + timedelta(days=30))
    hass.states.async_set("automation.bord", "off", {"id": "bord"})
    assert not t.delete_due("stue", now + timedelta(days=30))  # kept for good
    assert t.rooms["stue"]["kept"] == ["automation.bord"]


async def test_panel_room_has_takeover_and_kept(hass, gp):
    entry, _ = gp
    from custom_components.glow_pilot import panel

    data = panel.payload(hass, entry.runtime_data, {})
    stue = next(r for r in data["rooms"] if r["area_id"] == "stue")
    assert stue["takeover"]["copied"] and stue["takeover"]["smart"] == []
    assert stue["takeover"]["readiness"] == {"n": 0, "agree": 0, "pct": None, "ready": False}
    assert isinstance(stue["kept"], list)


# ---------- the laundry's motion light isn't a signal ----------

def test_motion_light_in_the_laundry_is_not_a_signal():
    auto = {"id": "vr", "alias": "Vaskerum - Lysstyring ved bevægelse",
            "triggers": [{"trigger": "state", "entity_id": "binary_sensor.vaskerum_bevaegelssensor_pir_detection",
                          "to": "on"}],
            "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.vaskerum"},
                         "data": {"color_temp_kelvin": 2700, "brightness_pct": 100}},
                        {"if": [{"condition": "template", "value_template": "{{ states('sensor.vaskemaskine_power') | float(999) < 3 }}"}],
                         "then": [{"action": "light.turn_on", "target": {"entity_id": "light.vaskerum"},
                                   "data": {"rgb_color": [0, 255, 0]}}]}]}
    res = importer.analyse([auto, OWNER[-1]], lambda e: "vaskerum" if "vaskerum" in e else "stue", lambda a: a,
                           importer.name_is_motion, importer.name_is_lux)
    assert "Vaskerum - Lysstyring ved bevægelse" not in res.signals
    assert res.signals == {"Vaskemaskine og Tørretumbler": ["stue"]}  # the washer's own trigger: a signal
    assert res.areas["vaskerum"].light_pct == {"light.vaskerum": 100} and res.areas["vaskerum"].light_k == {
        "light.vaskerum": 2700}


# ---------- BILRESA: three wheels, each a click and a turn, copied as the owner's buttons ----------

WHEEL = [f"multi_press_{i}" for i in range(1, 9)]
CLICK = ["multi_press_1", "multi_press_2", "multi_press_3", "long_press", "long_release"]
BW = "event.stue_stue_bilresa_scroll_wheel_button_"


def _bilresa(alias, click, up, down, lights):
    base = {"not_to": ["unknown", "unavailable"], "trigger": "state"}
    tpl = ("{% set cur = state_attr('" + lights[0] + "', 'brightness') | int(128) %}{% if trigger.id == 'scroll_up' %}"
           "{{ ([cur + 32, 255] | min) / 255 * 100 | round(0) }}{% else %}{{ ([cur - 32, 0] | max) / 255 * 100 }}{% endif %}")
    return [{"id": f"{alias}_t", "alias": f"BILRESA - {alias} toggle (klik)", "triggers": [{**base, "entity_id": BW + str(click)}],
             "actions": [{"action": "light.toggle", "data": {}, "target": {"entity_id": lights}}]},
            {"id": f"{alias}_d", "alias": f"BILRESA - {alias} lysstyrke (drej)",
             "triggers": [{**base, "entity_id": BW + str(up), "id": "scroll_up"},
                          {**base, "entity_id": BW + str(down), "id": "scroll_down"}],
             "actions": [{"action": "light.turn_on", "data": {"brightness_pct": tpl}, "target": {"entity_id": lights}}]}]


BILRESA = (_bilresa("Spisebord", 3, 1, 2, ["light.spisebord_1", "light.spisebord_2"])
           + _bilresa("Billede", 6, 4, 5, ["light.billede_1"]) + _bilresa("Sofa", 9, 7, 8, ["light.sofa"]))


async def test_bilresa_wheels_are_the_owners_buttons(hass, tmp_path, freezer):
    from custom_components.glow_pilot import panel

    from .test_v050 import device, event_entity

    freezer.move_to("2026-12-14 18:00:00+00:00")
    for e in ("light.spisebord_1", "light.spisebord_2", "light.billede_1", "light.sofa"):
        add(hass, e, "Stue", "on", **{**DIM, "brightness": 128})
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -20})
    wheel = device(hass, "Stue BILRESA scroll wheel", "Stue", "BILRESA scroll wheel")
    for i in range(1, 10):
        event_entity(hass, f"{BW}{i}", wheel, CLICK if i % 3 == 0 else WHEEL)
    (tmp_path / "automations.yaml").write_text(yaml.safe_dump(BILRESA, allow_unicode=True))
    on = async_mock_service(hass, "light", "turn_on")
    off = async_mock_service(hass, "light", "turn_off")
    entry = await setup(hass, tmp_path)
    engine = entry.runtime_data
    maps = {ch: sorted(m.lights) for (_rid, ch), m in engine.buttons.mappings.items()}
    assert maps == {1: ["light.spisebord_1", "light.spisebord_2"], 2: ["light.billede_1"], 3: ["light.sofa"]}
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.glow_pilot_stue"}, blocking=True)
    await hass.async_block_till_done()
    # wheel 1 turned up two clicks: the dining table brighter; its click: off (it was on)
    hass.states.async_set(BW + "1", "2026-12-14T18:00:01", {"event_types": WHEEL, "event_type": "multi_press_2"})
    await hass.async_block_till_done()
    assert on[-1].data == {"entity_id": ["light.spisebord_1", "light.spisebord_2"], "brightness_step_pct": 24}
    hass.states.async_set(BW + "3", "2026-12-14T18:00:02", {"event_types": CLICK, "event_type": "multi_press_1"})
    await hass.async_block_till_done()
    assert off[-1].data["entity_id"] == ["light.spisebord_1", "light.spisebord_2"]
    # covered once the room is in control: none of them stays the owner's own automation
    stue = next(r for r in panel.payload(hass, engine, {})["rooms"] if r["area_id"] == "stue")
    assert not [k for k in stue["kept"] if k["alias"].startswith("BILRESA")]
