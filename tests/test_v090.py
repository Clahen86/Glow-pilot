"""0.9.0: brightness follows the sun (never copied from automations), and the room's light test."""

import pytest

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError

from custom_components.glow_pilot import circadian
from custom_components.glow_pilot.engine import Engine

from .common import home, setup


@pytest.fixture
async def gp(hass: HomeAssistant, tmp_path, freezer, monkeypatch):
    freezer.move_to("2026-12-21 19:00:00+00:00")
    monkeypatch.setattr(Engine, "TEST_SETTLE_S", 0)
    monkeypatch.setattr(Engine, "TEST_WAIT_S", 0)

    async def fresh(self, s, sent):
        return self._lux(s), True

    monkeypatch.setattr(Engine, "_fresh_lux", fresh)
    home(hass)
    hass.states.async_set("sun.sun", "below_horizon", {"elevation": -20})
    hass.states.async_set("light.hall_1", "on", {"supported_color_modes": ["color_temp"], "color_mode": "color_temp",
                                                 "brightness": 128, "color_temp_kelvin": 2700})
    sent: list[tuple[str, dict]] = []

    def lamp(pct: float) -> None:
        # A sensor in a corner: 1 lx in the dark, the lamps add only 7 lx at full
        hass.states.async_set("sensor.hall_lux", str(round(1 + 0.07 * pct, 2)), {"device_class": "illuminance"})

    async def turn_on(call: ServiceCall) -> None:
        sent.append(("on", dict(call.data)))
        pct = call.data.get("brightness_pct", round(call.data.get("brightness", 255) / 2.55))
        for e in call.data["entity_id"]:
            old = hass.states.get(e)
            b = call.data.get("brightness", round(pct * 2.55))
            hass.states.async_set(e, "on", {**old.attributes, "brightness": b}, context=call.context)
        lamp(pct)

    async def turn_off(call: ServiceCall) -> None:
        sent.append(("off", dict(call.data)))
        for e in call.data["entity_id"]:
            hass.states.async_set(e, "off", hass.states.get(e).attributes, context=call.context)
        lamp(0)

    hass.services.async_register("light", "turn_on", turn_on)
    hass.services.async_register("light", "turn_off", turn_off)
    entry = await setup(hass, tmp_path)
    return entry, sent


async def run_test(hass, area="hallway"):
    await hass.services.async_call("glow_pilot", "light_test", {"area_id": area}, blocking=True)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_light_test_measures_and_puts_back(hass, gp):
    entry, sent = gp
    engine = entry.runtime_data
    await run_test(hass)
    pts = engine.light_tests["hallway"]["points"]
    assert pts == {"0": 1.0, "50": 4.5, "100": 8.0}
    assert engine.lamp_points["hallway"]["points"] == {"50": 3.5, "100": 7.0}
    # Back as it was: hall_1 on at half, hall_2 off
    assert hass.states.get("light.hall_1").state == "on"
    assert hass.states.get("light.hall_1").attributes["brightness"] == 128
    assert hass.states.get("light.hall_2").state == "off"
    assert not engine.testing and "hallway" not in engine.test_errors
    # The sensor's own scale: a dark reading of 1 lx is no daylight, the lamps add 7 lx at full
    hall = engine.light_areas["hallway"]
    curve, dark = engine.lamp_curve(hall)
    assert dark == 1.0 and curve[-1] == (100.0, 7.0)
    t = engine.room_target(hall, lux=1.0)  # dark room, sun down: the hallway's evening level
    assert (t.brightness_pct, t.basis) == (40, "lux")
    # Some daylight left in the room (on this sensor's scale): the lamps only add the rest
    t = engine.room_target(hall, lux=2.0)
    assert t.brightness_pct < 40
    room = next(r for r in (await _payload(hass, engine))["rooms"] if r["area_id"] == "hallway")
    assert room["light_test"]["seen"] is True and room["light_test"]["measured"]["dark"] == 1.0


async def _payload(hass, engine):
    from custom_components.glow_pilot import panel

    return panel.payload(hass, engine, {})


async def test_light_test_needs_the_dark(hass, gp):
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 10})
    with pytest.raises(ServiceValidationError, match="too_bright"):
        await run_test(hass)


async def test_blind_sensor_falls_back_to_the_sun(hass, gp):
    entry, _ = gp
    engine = entry.runtime_data
    hall = engine.light_areas["hallway"]
    engine.lamp_points["hallway"] = {"dark": 1.0, "points": {"10": 0.2}}
    assert engine.sensor_blind(hall) is None  # only seen at the night light: not judged yet
    engine.lamp_points["hallway"] = {"dark": 1.0, "points": {"50": 0.2, "100": 0.5}}
    assert engine.sensor_blind(hall) is True
    assert engine.daylight_scale(hall, 1.0) == (None, None)
    assert engine.room_target(hall, lux=1.0).basis == "sun"


async def test_someone_changes_the_light_mid_test(hass, gp, monkeypatch):
    entry, _ = gp
    engine = entry.runtime_data
    monkeypatch.setattr(engine, "_test_kept", lambda lights, pct: pct < 50)
    await run_test(hass)
    assert engine.test_errors["hallway"] == "changed" and "hallway" not in engine.light_tests
    assert hass.states.get("light.hall_1").attributes["brightness"] == 128  # still put back


async def test_brightness_not_copied_from_automations():
    # The evening levels per room type, a little lower in the two hours before the night
    assert circadian.low_pct("living") == 70 and circadian.low_pct("bedroom") == 60
    assert circadian.low_pct("hallway") == 40 and circadian.low_pct("other") == 60


async def test_a_step_the_sensor_never_reported_is_left_out(hass, gp, monkeypatch):
    entry, _ = gp
    engine = entry.runtime_data
    calls = {"n": 0}

    async def fresh(s, sent):
        calls["n"] += 1
        return engine._lux(s), calls["n"] != 2  # no report at 50 %

    monkeypatch.setattr(engine, "_fresh_lux", fresh)
    await run_test(hass)
    assert engine.light_tests["hallway"]["points"] == {"0": 1.0, "100": 8.0}


async def test_no_report_at_all_saves_nothing(hass, gp, monkeypatch):
    entry, _ = gp
    engine = entry.runtime_data

    async def stale(s, sent):
        return engine._lux(s), False

    monkeypatch.setattr(engine, "_fresh_lux", stale)
    await run_test(hass)
    assert "hallway" not in engine.light_tests and engine.test_errors["hallway"] == "no_reading"


async def test_everyday_readings_fill_the_scale(hass, gp, freezer):
    """After dark the sensor reports when it notices someone: readings with the lamps burning are measurements."""
    entry, _ = gp
    engine = entry.runtime_data
    hass.states.async_set("light.hall_1", "off", hass.states.get("light.hall_1").attributes)
    hass.states.async_set("sensor.hall_lux", "1.0", {"device_class": "illuminance"})  # dark reading, lights off
    await hass.async_block_till_done()
    attrs = {**hass.states.get("light.hall_1").attributes, "brightness": 153}  # 60 %
    hass.states.async_set("light.hall_1", "on", attrs)
    hass.states.async_set("light.hall_2", "on", {**hass.states.get("light.hall_2").attributes, "brightness": 153})
    await hass.async_block_till_done()
    freezer.tick(60)
    hass.states.async_set("sensor.hall_lux", "5.2", {"device_class": "illuminance"})
    await hass.async_block_till_done()
    lp = engine.lamp_points["hallway"]
    assert lp["points"] == {"60": 4.2} and lp["dark"] == 1.0
    # Daytime readings don't count (daylight comes and goes)
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 10})
    freezer.tick(60)
    hass.states.async_set("sensor.hall_lux", "30", {"device_class": "illuminance"})
    await hass.async_block_till_done()
    assert lp["points"] == {"60": 4.2}
