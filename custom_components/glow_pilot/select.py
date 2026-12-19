"""Per area: the room's mood. Picking one applies it; '–' (none) when something else changed the lights."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SIGNAL_NEW_AREAS
from .entity import GlowAreaEntity
from .moods import NONE


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    engine = entry.runtime_data

    @callback
    def add(area_ids: list[str]) -> None:
        async_add_entities(MoodSelect(engine, a) for a in area_ids)

    add(sorted(engine.light_areas))
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_NEW_AREAS, add))


class MoodSelect(GlowAreaEntity, SelectEntity):
    _attr_translation_key = "mood"
    _attr_icon = "mdi:palette"

    def __init__(self, engine, area_id: str) -> None:
        super().__init__(engine, area_id, "mood")

    @property
    def options(self) -> list[str]:
        return self.engine.mood_options(self.area_id)

    @property
    def current_option(self) -> str:
        return self.engine.active_mood.get(self.area_id, NONE)

    async def async_select_option(self, option: str) -> None:
        # Picking a mood is an explicit user action: applied in shadow mode too.
        self.engine.apply_mood(self.area_id, option)
