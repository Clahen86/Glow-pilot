"""Find lights, motion and lux sensors and media players per Home Assistant area."""

from __future__ import annotations

from dataclasses import dataclass, field

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er

from .circadian import capabilities
from .const import DOMAIN, MOTION_CLASSES
from .rooms import room_type


@dataclass
class Area:
    area_id: str
    name: str
    room: str
    lights: list[str] = field(default_factory=list)
    motion: list[str] = field(default_factory=list)
    lux: list[str] = field(default_factory=list)
    media: list[str] = field(default_factory=list)
    humidity: list[str] = field(default_factory=list)
    caps: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Discovery:
    areas: dict[str, Area]
    unassigned_lights: list[str]
    area_of: dict[str, str]  # entity_id -> area_id for every entity we looked at
    groups: dict[str, list[str]] = field(default_factory=dict)  # light group -> member lights


def entity_area(entry: er.RegistryEntry, devices: dr.DeviceRegistry) -> str | None:
    """Entity area first, then the device's area."""
    if entry.area_id:
        return entry.area_id
    if entry.device_id and (device := devices.async_get(entry.device_id)):
        return device.area_id
    return None


def _device_class(hass: HomeAssistant, entry: er.RegistryEntry) -> str | None:
    if entry.device_class or entry.original_device_class:
        return entry.device_class or entry.original_device_class
    state = hass.states.get(entry.entity_id)
    return state.attributes.get("device_class") if state else None


def discover(hass: HomeAssistant) -> Discovery:
    areas_reg, devices, entities = ar.async_get(hass), dr.async_get(hass), er.async_get(hass)
    areas: dict[str, Area] = {}
    unassigned: list[str] = []
    area_of: dict[str, str] = {}
    groups: dict[str, list[str]] = {}

    for entry in entities.entities.values():
        if entry.disabled_by or entry.platform == DOMAIN:
            continue
        domain = entry.domain
        if domain not in (Platform.LIGHT, Platform.BINARY_SENSOR, Platform.SENSOR, Platform.MEDIA_PLAYER):
            continue
        state = hass.states.get(entry.entity_id)
        area_id = entity_area(entry, devices)
        if area_id:
            area_of[entry.entity_id] = area_id  # groups too, so the importer can place them
        if domain == Platform.LIGHT and state and state.attributes.get("entity_id"):
            groups[entry.entity_id] = list(state.attributes["entity_id"])
            continue  # a light group: we drive its members, one command path per bulb
        if domain == Platform.LIGHT and not area_id:
            unassigned.append(entry.entity_id)
            continue
        if not area_id or not (area_entry := areas_reg.async_get_area(area_id)):
            continue
        area = areas.get(area_id) or Area(area_id, area_entry.name, room_type(area_entry.name))
        dc = _device_class(hass, entry)
        if domain == Platform.LIGHT:
            area.lights.append(entry.entity_id)
            attrs = dict(state.attributes) if state else dict(entry.capabilities or {})
            area.caps[entry.entity_id] = sorted(capabilities(attrs))
        elif domain == Platform.BINARY_SENSOR and dc in MOTION_CLASSES:
            area.motion.append(entry.entity_id)
        elif domain == Platform.SENSOR and dc == "illuminance":
            area.lux.append(entry.entity_id)
        elif domain == Platform.SENSOR and dc == "humidity":
            area.humidity.append(entry.entity_id)
        elif domain == Platform.MEDIA_PLAYER:
            area.media.append(entry.entity_id)
        else:
            continue
        areas[area_id] = area

    for group, members in groups.items():
        # A group without its own area belongs where all its members are.
        if group not in area_of and len(found := {area_of.get(m) for m in members}) == 1 and None not in found:
            area_of[group] = found.pop()
    for area in areas.values():
        for lst in (area.lights, area.motion, area.lux, area.media, area.humidity):
            lst.sort()
    return Discovery(areas, sorted(unassigned), area_of, groups)
