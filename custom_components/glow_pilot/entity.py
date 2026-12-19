"""Shared base for Glow Pilot entities: one service device, updated by the engine's signal."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAME, SIGNAL_UPDATE
from .engine import Engine


class GlowEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, engine: Engine, key: str) -> None:
        self.engine = engine
        self._attr_unique_id = f"{engine.entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, engine.entry.entry_id)}, name=NAME, entry_type=DeviceEntryType.SERVICE
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self.async_write_ha_state))


class GlowAreaEntity(GlowEntity):
    """Belongs to one area; unavailable if the area loses its lights."""

    def __init__(self, engine: Engine, area_id: str, key: str) -> None:
        super().__init__(engine, f"{area_id}_{key}")
        self.area_id = area_id
        self._attr_translation_placeholders = {"area": engine.disc.areas[area_id].name}

    @property
    def available(self) -> bool:
        return self.area_id in self.engine.light_areas
