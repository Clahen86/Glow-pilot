"""The read-only importer on YAML shaped like real light automations."""

import shutil
from pathlib import Path

from homeassistant.core import HomeAssistant

from custom_components.glow_pilot import importer

from .common import CT, DIM, add, setup

FIXTURES = Path(__file__).parent / "fixtures" / "config"


def _analyse():
    configs = importer.load_yaml_automations(str(FIXTURES))
    area_of = {"light.hall_1": "hall", "light.hall_2": "hall", "light.bath": "bath", "light.stairs": "stairs",
               "light.dining_1": "living", "light.bedroom_bulb": "bed", "light.sofa": "living",
               "light.ground_bath": "ground_bath"}.get
    return configs, importer.analyse(configs, area_of, lambda a: a.title(), importer.name_is_motion,
                                     importer.name_is_lux)


def test_yaml_loader_reads_packages_and_ignores_tags():
    configs, _ = _analyse()
    assert len(configs) == 11


def test_learned_per_area():
    _, res = _analyse()
    assert res.automations["Hallway light - dynamic (Max 65% ceiling)"] == {"Hall": {
        "motion_sensors": ["binary_sensor.hall_motion"], "lux_sensors": ["sensor.hall_illuminance"],
        "timeout_min": 2.0, "max_pct": 65, "lux_below": 10.0, "auto_on": True,
        "auto_on_lights": ["light.hall_1", "light.hall_2"]}}
    bath = res.automations["Basement bathroom - adaptive"]["Bath"]
    assert bath["timeout_min"] == 10.5 and bath["max_pct"] == 80 and bath["lux_below"] == 20.0
    stairs = res.automations["Basement stairs - smart"]["Stairs"]
    assert stairs["motion_sensors"] == ["binary_sensor.hall_motion", "binary_sensor.stairs_motion"]
    assert stairs["timeout_min"] == 3.0
    bed = res.automations["Bedroom - light on motion"]["Bed"]
    assert bed == {"motion_sensors": ["binary_sensor.bedroom_presence"],
                   "lux_sensors": ["sensor.bedroom_motion_sensor_illuminans"],
                   "timeout_min": 0.0, "max_pct": 30, "lux_below": 30.0, "auto_on": True,
                   "auto_on_lights": ["light.bedroom_bulb"]}
    assert res.automations["Living - sofa light off after 30 min"]["Living"]["timeout_min"] == 30.0
    assert res.areas["hall"].max_pct == 65


def test_what_it_cannot_cover():
    _, res = _analyse()
    assert res.not_covered == {
        "Dining table toggle (click)": "no motion trigger (button, time, TV or alarm)",
        "Flash all lights on smoke": "no motion trigger (button, time, TV or alarm)",
        "Garage light": "lights without an area",
        "Motion light from blueprint": "blueprint",
    }
    assert "Heating thing" not in res.automations


async def test_import_overrides_defaults_in_hass(hass: HomeAssistant, tmp_path):
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    add(hass, "light.hall_1", "Hallway", **CT)
    add(hass, "light.hall_2", "Hallway", **DIM)
    add(hass, "binary_sensor.hall_motion", "Hallway", device_class="occupancy")
    add(hass, "light.stairs", "Basement stairs", **DIM)
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 40})
    entry = await setup(hass, tmp_path)
    hass.config.config_dir = str(tmp_path)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    imp = hass.states.get("sensor.glow_pilot_import")
    assert imp.attributes["source"] == "yaml"
    assert imp.attributes["areas"]["Hallway"]["max_pct"] == 65
    hall = hass.states.get("switch.glow_pilot_hallway").attributes
    # The owner's way is the start: their cap ("Max 65%") is copied too
    assert hall["timeout_min"] == 2.0 and hall["max_pct"] == 65 and hall["lux_below"] == 10.0
    assert hall["copied"] and hall["smart"] == []
    stairs = hass.states.get("switch.glow_pilot_basement_stairs").attributes
    # The stairs light also follows the hallway sensor, as the old automation did.
    assert stairs["motion_sensors"] == ["binary_sensor.hall_motion", "binary_sensor.stairs_motion"]
    assert stairs["room_type"] == "hallway"


async def test_foreign_sensor_only_drives_linked_light(hass: HomeAssistant, tmp_path, freezer):
    from datetime import timedelta

    from pytest_homeassistant_custom_component.common import async_fire_time_changed, async_mock_service

    from homeassistant.util import dt as dt_util

    freezer.move_to("2026-06-01 12:00:00+00:00")
    shutil.copytree(FIXTURES, tmp_path, dirs_exist_ok=True)
    add(hass, "light.hall_1", "Hallway", **CT)
    add(hass, "binary_sensor.hall_motion", "Hallway", device_class="occupancy")
    add(hass, "light.stairs", "Basement", **DIM)
    add(hass, "light.basement_1", "Basement", **DIM)
    add(hass, "binary_sensor.stairs_motion", "Basement", device_class="motion")
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 40})
    hass.config.config_dir = str(tmp_path)
    from custom_components.glow_pilot.const import DOMAIN
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain=DOMAIN, data={}, unique_id=DOMAIN)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    on = async_mock_service(hass, "light", "turn_on")
    off = async_mock_service(hass, "light", "turn_off")
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.glow_pilot_basement"}, blocking=True)
    # Motion in the hallway upstairs lights only the stair bulb downstairs.
    hass.states.async_set("binary_sensor.hall_motion", "on")
    await hass.async_block_till_done()
    assert [c.data["entity_id"] for c in on] == [["light.stairs"]]
    hass.states.async_set("light.stairs", "on", DIM, context=on[0].context)
    hass.states.async_set("binary_sensor.hall_motion", "off")
    await hass.async_block_till_done()
    freezer.tick(timedelta(minutes=3.5))
    async_fire_time_changed(hass, dt_util.utcnow())
    await hass.async_block_till_done()
    assert off[0].data["entity_id"] == ["light.stairs"]
