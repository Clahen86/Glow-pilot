"""Per area: on = Glow Pilot controls the lights, off = shadow (decides and logs only)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SIGNAL_NEW_AREAS, SIGNAL_UPDATE
from .entity import GlowAreaEntity, GlowEntity


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    engine = entry.runtime_data
    button_areas: set[str] = set()

    @callback
    def add_buttons() -> None:
        new = sorted(a for a in engine.buttons.areas() - button_areas if a in engine.light_areas)
        button_areas.update(new)
        if new:
            async_add_entities(ButtonSwitch(engine, a) for a in new)

    @callback
    def add(area_ids: list[str]) -> None:
        async_add_entities([*(ControlSwitch(engine, a) for a in area_ids),
                            *(SignalSwitch(engine, a) for a in area_ids if engine.signals.has_switch(a))])
        add_buttons()

    async_add_entities([SmokeSwitch(engine, "smoke_light"), AwaySwitch(engine, "away_lights")])
    add(sorted(engine.light_areas))
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_NEW_AREAS, add))
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_UPDATE, add_buttons))


class ControlSwitch(GlowAreaEntity, SwitchEntity):
    _attr_translation_key = "control"

    def __init__(self, engine, area_id: str) -> None:
        super().__init__(engine, area_id, "control")

    @property
    def is_on(self) -> bool:
        return self.engine.is_control(self.area_id)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        area = self.engine.disc.areas.get(self.area_id)
        if not area:
            return {}
        return {**self.engine.settings(area), "lights": area.lights, "media_players": area.media,
                "signal_lamp": self.engine.signals.lamps.get(self.area_id),
                **self.engine.routines.area_info(self.area_id)}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.engine.async_set_control(self.area_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.engine.async_set_control(self.area_id, False)


class SignalSwitch(GlowAreaEntity, SwitchEntity):
    """On: the room's signal lamp shows Glow Pilot's own price and machine signals (off: none, also in control)."""

    _attr_translation_key = "signals"
    _attr_icon = "mdi:lightbulb-alert"

    def __init__(self, engine, area_id: str) -> None:
        super().__init__(engine, area_id, "signals")

    @property
    def is_on(self) -> bool:
        return self.area_id in self.engine.signals.enabled

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        sig = self.engine.signals
        return {"signal_lamp": sig.lamps.get(self.area_id), "acts": sig.acts(self.area_id), **sig.sources()}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.engine.signals.async_set_enabled(self.area_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.engine.signals.async_set_enabled(self.area_id, False)


class ButtonSwitch(GlowAreaEntity, SwitchEntity):
    """On: the room's buttons and remotes work through Glow Pilot even while the room is in shadow mode."""

    _attr_translation_key = "buttons"
    _attr_icon = "mdi:gesture-tap-button"

    def __init__(self, engine, area_id: str) -> None:
        super().__init__(engine, area_id, "buttons")

    @property
    def is_on(self) -> bool:
        return self.area_id in self.engine.buttons.enabled

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        b = self.engine.buttons
        mine = {k: v for k, v in b.summary()["remotes"].items() if v["area"] == self.engine.disc.areas[self.area_id].name}
        return {"remotes": mine, "acts": b.acts(self.area_id)}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.engine.buttons.async_set_enabled(self.area_id, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.engine.buttons.async_set_enabled(self.area_id, False)


class SmokeSwitch(GlowEntity, SwitchEntity):
    """On (default): a smoke alarm turns every light 100 % cold white, in every mode, also shadow mode."""

    _attr_translation_key = "smoke_light"
    _attr_icon = "mdi:smoke-detector-variant-alert"

    @property
    def is_on(self) -> bool:
        return self.engine.routines.smoke_light

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        r = self.engine.routines
        return {"smoke_sensors": r.smoke, "blinks_first": self.engine.extra.smoke_blink, "alarm": r.alarm,
                "acts_in_shadow_mode": True}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.engine.routines.async_set_smoke_light(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.engine.routines.async_set_smoke_light(False)


class AwaySwitch(GlowEntity, SwitchEntity):
    """On (default): when nobody is home after sunset, a light in a living room or kitchen in control mode
    comes on now and then so the house looks lived in."""

    _attr_translation_key = "away_lights"
    _attr_icon = "mdi:home-export-outline"

    @property
    def is_on(self) -> bool:
        return self.engine.routines.away_lights

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        r = self.engine.routines
        return {"rooms": sorted(a.name for a in r._away_rooms()), "light_on_now": r.away.get("light")}

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.engine.routines.async_set_away_lights(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.engine.routines.async_set_away_lights(False)
