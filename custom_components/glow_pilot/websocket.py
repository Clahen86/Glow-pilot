"""What the dashboard cards need: the rooms, and the person's explicit actions on them."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from . import panel
from .const import DOMAIN
from .engine import Engine


def _engine(hass: HomeAssistant) -> Engine | None:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    return None


def _entity_ids(hass: HomeAssistant, engine: Engine) -> dict[str, str]:
    prefix = f"{engine.entry.entry_id}_"
    return {e.unique_id[len(prefix):]: e.entity_id
            for e in er.async_entries_for_config_entry(er.async_get(hass), engine.entry.entry_id)
            if e.unique_id.startswith(prefix)}


def rooms(hass: HomeAssistant, engine: Engine, area_id: str | None = None) -> list[dict[str, Any]]:
    ids = _entity_ids(hass, engine)
    lang = hass.config.language or "en"
    areas = engine.light_areas
    picked = [areas[area_id]] if area_id in areas else [] if area_id else sorted(areas.values(), key=lambda a: a.name)
    return [engine.room_payload(a, lang, ids) for a in picked]


@callback
def async_setup(hass: HomeAssistant) -> None:
    for cmd in (ws_rooms, ws_set_mood, ws_save_mood, ws_delete_mood, ws_room, ws_panel, ws_switch_over, ws_mood_lamps,
                ws_takeover):
        websocket_api.async_register_command(hass, cmd)


def _run(hass, connection, msg, action) -> None:
    if not (engine := _engine(hass)):
        connection.send_error(msg["id"], "not_loaded", "Glow Pilot is not loaded")
        return
    try:
        action(engine)
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    room = rooms(hass, engine, msg.get("area_id"))
    connection.send_result(msg["id"], {"room": room[0] if room else None})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/rooms", vol.Optional("area_id"): str})
@callback
def ws_rooms(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if not (engine := _engine(hass)):
        connection.send_result(msg["id"], {"rooms": [], "loaded": False})
        return
    connection.send_result(msg["id"], {"rooms": rooms(hass, engine, msg.get("area_id")), "loaded": True})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/set_mood", vol.Required("area_id"): str, vol.Required("mood"): str})
@callback
def ws_set_mood(hass, connection, msg) -> None:
    _run(hass, connection, msg, lambda e: e.apply_mood(msg["area_id"], msg["mood"]))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/save_mood", vol.Required("area_id"): str, vol.Required("name"): str})
@websocket_api.async_response
async def ws_save_mood(hass, connection, msg) -> None:
    if not (engine := _engine(hass)):
        connection.send_error(msg["id"], "not_loaded", "Glow Pilot is not loaded")
        return
    try:
        await engine.async_save_mood(msg["area_id"], msg["name"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], {"room": rooms(hass, engine, msg["area_id"])[0]})


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/delete_mood", vol.Required("area_id"): str, vol.Required("mood"): str})
@websocket_api.async_response
async def ws_delete_mood(hass, connection, msg) -> None:
    if not (engine := _engine(hass)):
        connection.send_error(msg["id"], "not_loaded", "Glow Pilot is not loaded")
        return
    try:
        await engine.async_delete_mood(msg["area_id"], msg["mood"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], {"room": rooms(hass, engine, msg["area_id"])[0]})


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/room", vol.Required("area_id"): str, vol.Optional("on"): bool,
    vol.Optional("brightness_pct"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    vol.Optional("kelvin"): vol.All(vol.Coerce(int), vol.Range(min=1000, max=10000)),
})
@callback
def ws_room(hass, connection, msg) -> None:
    _run(hass, connection, msg, lambda e: e.set_room(
        msg["area_id"], on=msg.get("on"), brightness_pct=msg.get("brightness_pct"), kelvin=msg.get("kelvin")))


# ---------- the sidebar panel (admins only) ----------

@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/panel"})
@callback
def ws_panel(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if not (engine := _engine(hass)):
        connection.send_result(msg["id"], {"loaded": False})
        return
    connection.send_result(msg["id"], panel.payload(hass, engine, _entity_ids(hass, engine)))


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/switch_over", vol.Required("area_id"): str})
@websocket_api.async_response
async def ws_switch_over(hass, connection, msg) -> None:
    """Control mode for the room and the owner's automations it now covers switched off (never deleted)."""
    if not (engine := _engine(hass)):
        connection.send_error(msg["id"], "not_loaded", "Glow Pilot is not loaded")
        return
    try:
        turned_off = await panel.async_switch_over(engine, msg["area_id"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], {"turned_off": turned_off,
                                       "panel": panel.payload(hass, engine, _entity_ids(hass, engine))})


@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/mood_lamps", vol.Required("area_id"): str, vol.Required("mood"): str,
    vol.Optional("lights"): vol.Any(None, [str])})
@websocket_api.async_response
async def ws_mood_lamps(hass, connection, msg) -> None:
    """The lamps a mood sets in a room (none or all: every lamp)."""
    if not (engine := _engine(hass)):
        connection.send_error(msg["id"], "not_loaded", "Glow Pilot is not loaded")
        return
    try:
        await engine.async_set_mood_lamps(msg["area_id"], msg["mood"], msg.get("lights"))
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], {"room": rooms(hass, engine, msg["area_id"])[0]})


# ---------- taking over: back to shadow, deleting the old automations later, suggestions ----------

TAKEOVER_ACTIONS = ("take_back", "delete", "snooze", "restore", "apply", "undo", "dismiss")


@websocket_api.require_admin
@websocket_api.websocket_command({
    vol.Required("type"): f"{DOMAIN}/takeover", vol.Required("area_id"): str,
    vol.Required("action"): vol.In(TAKEOVER_ACTIONS), vol.Optional("key"): str, vol.Optional("automation_id"): str})
@websocket_api.async_response
async def ws_takeover(hass, connection, msg) -> None:
    """take_back: shadow again and the paused automations on; delete ("Slet") / snooze ("Vent") / restore
    ("Gendan") the old automations; apply / undo / dismiss a suggestion (key)."""
    if not (engine := _engine(hass)):
        connection.send_error(msg["id"], "not_loaded", "Glow Pilot is not loaded")
        return
    t, a_id, action = engine.takeover, msg["area_id"], msg["action"]
    try:
        result: object = None
        if action == "take_back":
            result = await t.async_take_back(a_id)
        elif action == "delete":
            result = await t.async_delete(a_id)
        elif action == "snooze":
            await t.async_snooze(a_id)
        elif action == "restore":
            result = await t.async_restore(a_id, msg.get("automation_id"))
        elif action in ("apply", "undo", "dismiss"):
            if not msg.get("key"):
                raise HomeAssistantError("key is needed")
            await getattr(t, f"async_{action}")(a_id, msg["key"])
    except HomeAssistantError as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return
    connection.send_result(msg["id"], {"result": result, "panel": panel.payload(hass, engine, _entity_ids(hass, engine))})
