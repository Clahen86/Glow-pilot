"""Build a small home in the registries and set up Glow Pilot."""

from __future__ import annotations

from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, entity_registry as er

from custom_components.glow_pilot.const import DOMAIN

CT = {"supported_color_modes": ["color_temp"], "color_mode": "color_temp",
      "min_color_temp_kelvin": 2200, "max_color_temp_kelvin": 4000}
DIM = {"supported_color_modes": ["brightness"], "color_mode": "brightness"}


def add(hass: HomeAssistant, entity_id: str, area: str | None, state: str = "off",
        device_class: str | None = None, **attrs) -> None:
    domain, obj = entity_id.split(".")
    ent = er.async_get(hass).async_get_or_create(
        domain, "test", obj, suggested_object_id=obj, original_device_class=device_class
    )
    if area:
        area_id = ar.async_get(hass).async_get_or_create(area).id
        er.async_get(hass).async_update_entity(ent.entity_id, area_id=area_id)
    hass.states.async_set(entity_id, state, attrs)


def home(hass: HomeAssistant) -> None:
    add(hass, "light.hall_1", "Hallway", **CT)
    add(hass, "light.hall_2", "Hallway", **DIM)
    add(hass, "binary_sensor.hall_motion", "Hallway", device_class="occupancy")
    add(hass, "sensor.hall_lux", "Hallway", "5", device_class="illuminance")
    add(hass, "light.bath", "Bathroom", **CT)
    add(hass, "binary_sensor.bath_motion", "Bathroom", device_class="motion")
    add(hass, "binary_sensor.bath_motion_2", "Bathroom", device_class="motion")
    add(hass, "light.bedroom", "Bedroom", **CT)
    add(hass, "binary_sensor.bedroom_motion", "Bedroom", device_class="motion")
    add(hass, "media_player.tv", "Living room", "off")
    add(hass, "light.sofa", "Living room", **DIM)
    add(hass, "light.loose", None, **DIM)
    hass.states.async_set("sun.sun", "above_horizon", {"elevation": 40})


async def setup(hass: HomeAssistant, tmp_path) -> MockConfigEntry:
    hass.config.config_dir = str(tmp_path)  # empty: no automations to import
    entry = MockConfigEntry(domain=DOMAIN, data={}, title="Glow Pilot", unique_id=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
