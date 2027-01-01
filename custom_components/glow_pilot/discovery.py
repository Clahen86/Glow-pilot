"""Find lights, motion and lux sensors and media players per Home Assistant area."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, State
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
    plugs: dict[str, list[str]] = field(default_factory=dict)  # area id -> switches that look like a lamp on a plug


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


# A switch whose name says it is a lamp (a LED strip or a lamp on a smart plug).
_LAMP_WORDS = re.compile(r"(?:^|[^a-zæøå])(led|leds|lys|lyset|lampe|lamper|lamp|lamps|light|lights|licht|lampa|strip|"
                         r"lyskæde|lyskaede|julelys|julestjerne|juletræ|juletrae|stjerne|lysslynge|loftlampe|"
                         r"standerlampe|bordlampe|gulvlampe|natlampe|uplight|downlight)(?:$|[^a-zæøå])")
_NOT_LAMP = re.compile(r"glow.?pilot|kontakt.?lys|lys.?sensor|child|lock|lås|led.?indicator|indicator|status.?led|"
                       r"do.?not.?disturb|backlight|baggrundslys|motion|bevægelse|automation|nightlight.?mode")


def _looks_like_lamp(name: str) -> bool:
    n = name.casefold().replace("_", " ")
    return bool(_LAMP_WORDS.search(n)) and not _NOT_LAMP.search(n)


def group_members(hass: HomeAssistant, entry: er.RegistryEntry, state: State | None) -> list[str]:
    """The lights in a light group. Home Assistant leaves the members out while none of them answers (the wall switch
    off when it started), so a group made in its settings is read there - else it looked like a lamp of its own."""
    if state and state.attributes.get("entity_id"):
        return list(state.attributes["entity_id"])
    if entry.platform != "group" or not entry.config_entry_id:
        return []
    conf = hass.config_entries.async_get_entry(entry.config_entry_id)
    reg = er.async_get(hass)
    found = (er.async_resolve_entity_id(reg, str(x)) for x in (conf.options.get("entities") or [])) if conf else ()
    return [x for x in found if x]


def discover(hass: HomeAssistant) -> Discovery:
    areas_reg, devices, entities = ar.async_get(hass), dr.async_get(hass), er.async_get(hass)
    areas: dict[str, Area] = {}
    unassigned: list[str] = []
    area_of: dict[str, str] = {}
    groups: dict[str, list[str]] = {}
    plugs: dict[str, list[str]] = {}
    wrapped = {str(e.options.get("entity_id")) for e in hass.config_entries.async_entries("switch_as_x")}

    for entry in entities.entities.values():
        if entry.disabled_by or entry.platform == DOMAIN:
            continue
        domain = entry.domain
        if domain == Platform.SWITCH:
            if entry.entity_id not in wrapped and (sw_area := entity_area(entry, devices)):
                area_of[entry.entity_id] = sw_area  # so the importer can place a lamp switch an automation uses
            # Only switches of real devices (no helpers, no config switches) that aren't already a light.
            if (entry.entity_id not in wrapped and entry.hidden_by is None and entry.entity_category is None
                    and entry.platform not in ("template", "group", "switch_as_x", "input_boolean")
                    and (area_id := entity_area(entry, devices))):
                state = hass.states.get(entry.entity_id)
                device = devices.async_get(entry.device_id) if entry.device_id else None
                name = " ".join(filter(None, (entry.name, entry.original_name, entry.entity_id.split(".")[1],
                                               state.attributes.get("friendly_name") if state else None,
                                               (device.name_by_user or device.name) if device else None)))
                if _looks_like_lamp(name):
                    plugs.setdefault(area_id, []).append(entry.entity_id)
            continue
        if domain not in (Platform.LIGHT, Platform.BINARY_SENSOR, Platform.SENSOR, Platform.MEDIA_PLAYER):
            continue
        state = hass.states.get(entry.entity_id)
        area_id = entity_area(entry, devices)
        if area_id:
            area_of[entry.entity_id] = area_id  # groups too, so the importer can place them
        if domain == Platform.LIGHT and (members := group_members(hass, entry, state)):
            groups[entry.entity_id] = members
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
    return Discovery(areas, sorted(unassigned), area_of, groups, {a: sorted(x) for a, x in plugs.items()})
