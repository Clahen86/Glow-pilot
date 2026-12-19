"""One scene per room and built-in mood ("Hygge" in Stue, …), so Assist can set a mood without any AI.

The scene's name is the mood's name in Home Assistant's language and the scene sits in the room's area, so
"aktivér hygge i stuen" works with Assist's built-in sentences. Activating it is like picking the mood yourself.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.scene import Scene
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import moods
from .const import DOMAIN, SIGNAL_NEW_AREAS
from .entity import GlowAreaEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    engine = entry.runtime_data

    @callback
    def add(area_ids: list[str]) -> None:
        async_add_entities(MoodScene(engine, a, key) for a in area_ids for key in moods.BUILTIN)

    add(sorted(engine.light_areas))
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_NEW_AREAS, add))


class MoodScene(GlowAreaEntity, Scene):
    _attr_has_entity_name = False  # just "Hygge": the area says which room

    def __init__(self, engine, area_id: str, key: str) -> None:
        super().__init__(engine, area_id, f"scene_{key}")
        self.key = key
        self._attr_name = moods.name_of(key, engine.hass.config.language or "en")
        self._attr_icon = moods.BUILTIN[key].icon
        self.entity_id = f"scene.glow_pilot_{area_id}_{key}"
        # No device: a device name would be put in front ("Glow Pilot Hygge"), and Assist needs just "Hygge".
        self._attr_device_info = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        reg = er.async_get(self.hass)
        entry = reg.async_get(self.entity_id)
        # Put the scene in its room once; after that the owner may move or rename it as they like.
        if entry and not (entry.options.get(DOMAIN) or {}).get("placed"):
            if entry.area_id is None:
                reg.async_update_entity(self.entity_id, area_id=self.area_id)
            reg.async_update_entity_options(self.entity_id, DOMAIN, {"placed": True})

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"area_id": self.area_id, "mood": self.key,
                "active": self.engine.active_mood.get(self.area_id) == self.key}

    async def async_activate(self, **kwargs: Any) -> None:
        self.engine.apply_mood(self.area_id, self.key)
