"""Sensors: last decision per area, an overall status and what the importer learned."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import SIGNAL_NEW_AREAS
from .entity import GlowAreaEntity, GlowEntity

ACTIONS = ["turn_on", "turn_off", "skip", "hold", "signal", "button", "alarm"]


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback) -> None:
    engine = entry.runtime_data

    @callback
    def add(area_ids: list[str]) -> None:
        async_add_entities(DecisionSensor(engine, a) for a in area_ids)

    async_add_entities([StatusSensor(engine, "status"), ImportSensor(engine, "import")])
    add(sorted(engine.light_areas))
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_NEW_AREAS, add))


class DecisionSensor(GlowAreaEntity, SensorEntity):
    _attr_translation_key = "decision"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = ACTIONS
    _unrecorded_attributes = frozenset({"comparisons"})

    def __init__(self, engine, area_id: str) -> None:
        super().__init__(engine, area_id, "decision")

    @property
    def native_value(self) -> str | None:
        return (self.engine.decisions.get(self.area_id) or {}).get("action")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        out = dict(self.engine.decisions.get(self.area_id) or {})
        if history := self.engine.comparisons.get(self.area_id):
            out["comparisons"] = list(history)
        return out


class StatusSensor(GlowEntity, SensorEntity):
    _attr_translation_key = "status"

    @property
    def native_value(self) -> int:
        return len(self.engine.light_areas)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self.engine.summary()


class ImportSensor(GlowEntity, SensorEntity):
    """State = automations Glow Pilot can take over; attributes show what it learned and what it can't cover."""

    _attr_translation_key = "import"

    @property
    def native_value(self) -> int:
        return len(self.engine.imported.automations)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        imp = self.engine.imported
        areas = self.engine.disc.areas
        sig = self.engine.signals
        covered = {alias: sorted(areas[a].name if a in areas else a for a in a_ids)
                   for alias, a_ids in imp.signals.items()
                   if any(a in sig.lamps and sig.acts(a) for a in a_ids)}
        extra = self.engine.extra
        by_buttons = self.engine.buttons.covered()
        rt = self.engine.routines
        tv_on = any(self.engine.is_control(a) for a in rt.tvs.values())
        by_tv = list(extra.tv_autos) if tv_on else []
        by_smoke = list(extra.smoke_autos) if rt.smoke_light and rt.smoke else []
        by_bedtime = {b["alias"]: areas[a].name for a, b in rt.bedtime.items()
                      if self.engine.is_control(a) and b["enabled"]}
        done = set(covered) | set(by_buttons) | set(by_tv) | set(by_smoke) | set(by_bedtime)
        not_covered = {k: v for k, v in imp.not_covered.items() if k not in done}
        for alias in extra.button_autos:
            if alias not in done and alias not in imp.automations:
                not_covered.setdefault(alias, "buttons (Glow Pilot can take over: turn on the room's buttons switch)")
        return {
            "source": imp.source,
            "automations": imp.automations,
            "not_covered": not_covered,
            "covered_by_signals": covered,
            "covered_by_buttons": by_buttons,
            "covered_by_tv": by_tv,
            "covered_by_bedtime": by_bedtime,
            "covered_by_smoke_alarm": by_smoke,
            "areas": {(areas[a].name if a in areas else a): v.as_dict() for a, v in sorted(imp.areas.items())},
        }
