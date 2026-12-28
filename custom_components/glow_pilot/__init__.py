"""Glow Pilot: zero-setup lighting per Home Assistant area."""

from __future__ import annotations

import json
from pathlib import Path

import voluptuous as vol

from homeassistant.components import frontend
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import websocket
from .const import CARD_URL, DOMAIN, PANEL_URL, PANEL_PATH
from .engine import Engine

PLATFORMS = [Platform.SCENE, Platform.SELECT, Platform.SENSOR, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type GlowConfigEntry = ConfigEntry[Engine]

SET_SCHEMA = vol.Schema({vol.Required("area_id"): cv.string, vol.Required("mood"): cv.string})
LAMP_SCHEMA = vol.Schema({vol.Required("area_id"): cv.string, vol.Optional("entity_id"): vol.Any(None, cv.entity_id)})
SAVE_SCHEMA = vol.Schema({vol.Required("area_id"): cv.string, vol.Required("name"): cv.string})
ROOM_TYPE_SCHEMA = vol.Schema({vol.Required("area_id"): cv.string, vol.Required("type"): cv.string})
NIGHT_SCHEMA = vol.Schema({vol.Optional("area_id"): vol.Any(None, cv.string), vol.Optional("start"): vol.Any(None, cv.string),
                           vol.Optional("end"): vol.Any(None, cv.string),
                           vol.Optional("weekend_start"): vol.Any(None, cv.string),
                           vol.Optional("weekend_end"): vol.Any(None, cv.string)})
BEDTIME_SCHEMA = vol.Schema({vol.Required("area_id"): cv.string, vol.Optional("enabled"): cv.boolean,
                             vol.Optional("start"): vol.Any(None, cv.string),
                             vol.Optional("weekend_start"): vol.Any(None, cv.string)})
EVENING_SCHEMA = vol.Schema({
    vol.Required("area_id"): cv.string, vol.Optional("enabled"): vol.Any(None, cv.boolean),
    vol.Optional("start"): vol.Any(None, cv.string), vol.Optional("weekend_start"): vol.Any(None, cv.string),
    vol.Optional("colour"): vol.Any(None, vol.In(["amber", "red", "warm"])),
    vol.Optional("pct"): vol.Any(None, vol.All(vol.Coerce(int), vol.Range(min=1, max=100))),
    vol.Optional("off"): vol.Any(None, cv.string), vol.Optional("weekend_off"): vol.Any(None, cv.string),
    vol.Optional("reset"): cv.boolean,
})
RENAME_SCHEMA = vol.Schema({vol.Required("area_id"): cv.string, vol.Required("mood"): cv.string,
                            vol.Required("name"): cv.string})


def _off_or_pct(value):
    """A humidity threshold in %, or off (false, "off" or 0)."""
    if value is False or (isinstance(value, str) and value.strip().casefold() in ("off", "false", "fra")):
        return False
    pct = vol.All(vol.Coerce(float), vol.Range(min=0, max=100))(value)
    return False if pct == 0 else pct


def _pct(value):
    return vol.All(vol.Coerce(int), vol.Range(min=1, max=100))(value)


VALUES_SCHEMA = vol.Schema({
    vol.Required("area_id"): cv.string,
    vol.Optional("timeout_min"): vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=0.5, max=240))),
    vol.Optional("max_pct"): vol.Any(None, _pct),
    vol.Optional("day_pct"): vol.Any(None, _pct),
    vol.Optional("night_pct"): vol.Any(None, _pct),
    vol.Optional("min_pct"): vol.Any(None, _pct),
    vol.Optional("lux_below"): vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=1, max=5000))),
    vol.Optional("warn"): vol.Any(None, cv.boolean),
    vol.Optional("humidity_hold_above"): vol.Any(None, _off_or_pct),
    vol.Optional("auto_on_lights"): vol.Any(None, vol.All(cv.ensure_list, [cv.entity_id])),
    vol.Optional("light_timeouts"): vol.Any(None, {cv.entity_id: vol.All(vol.Coerce(float), vol.Range(min=0, max=240))}),
    # Glow Pilot's own ways switched on in the room: follow_day, daylight, night_light ([] = the owner's way)
    vol.Optional("smart"): vol.Any(None, vol.All(cv.ensure_list, [vol.In(("follow_day", "daylight", "night_light"))])),
    # what motion does: on_off (switch on and off), off_only (only off), nothing
    vol.Optional("motion_mode"): vol.Any(None, vol.In(("on_off", "off_only", "nothing"))),
    # the TV room: minutes after the TV is off before its lights go off, and lights kept on while the TV is on
    vol.Optional("tv_off_min"): vol.Any(None, vol.All(vol.Coerce(float), vol.Range(min=0, max=240))),
    vol.Optional("tv_hold"): vol.Any(None, cv.boolean),
    # hours motion switches nothing on: [[start, end], …] as hours (20.5) or "HH:MM"; [] = none
    vol.Optional("no_on"): vol.Any(None, vol.All(cv.ensure_list, [vol.All(cv.ensure_list, vol.Length(min=2, max=2))])),
})
AREA_SCHEMA = vol.Schema({vol.Required("area_id"): cv.string})
WAKEUP_SCHEMA = vol.Schema({vol.Required("area_id"): cv.string, vol.Optional("time"): vol.Any(None, cv.string),
                            vol.Optional("days"): vol.All(cv.ensure_list, [cv.string])})


def _engine(hass: HomeAssistant) -> Engine:
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        return entry.runtime_data
    raise ServiceValidationError("Glow Pilot is not loaded")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Actions, the cards' websocket commands and the cards themselves."""

    async def set_mood(call: ServiceCall) -> None:
        # Asked for by a person (or their automation): applied in shadow mode too.
        _engine(hass).apply_mood(call.data["area_id"], call.data["mood"])

    async def save_mood(call: ServiceCall) -> None:
        await _engine(hass).async_save_mood(call.data["area_id"], call.data["name"])

    async def delete_mood(call: ServiceCall) -> None:
        await _engine(hass).async_delete_mood(call.data["area_id"], call.data["mood"])

    async def set_signal_lamp(call: ServiceCall) -> None:
        await _engine(hass).signals.async_set_lamp(call.data["area_id"], call.data.get("entity_id"))

    async def light_test(call: ServiceCall) -> None:
        _engine(hass).start_light_test(call.data["area_id"])

    async def set_mood_shown(call: ServiceCall) -> None:
        await _engine(hass).async_set_mood_shown(call.data["area_id"], call.data["mood"], call.data.get("shown"))

    async def set_room_type(call: ServiceCall) -> None:
        await _engine(hass).async_set_room_type(call.data["area_id"], call.data["type"])

    async def set_night_colour(call: ServiceCall) -> None:
        await _engine(hass).async_set_night_colour(call.data["colour"])

    async def set_night(call: ServiceCall) -> None:
        await _engine(hass).async_set_night(call.data.get("area_id"), call.data.get("start"), call.data.get("end"),
                                            call.data.get("weekend_start"), call.data.get("weekend_end"))

    async def set_wakeup(call: ServiceCall) -> None:
        await _engine(hass).routines.async_set_wakeup(call.data["area_id"], call.data.get("time"),
                                                       call.data.get("days"))

    async def set_bedtime(call: ServiceCall) -> None:
        await _engine(hass).routines.async_set_bedtime(call.data["area_id"], call.data.get("enabled"),
                                                        call.data.get("start"), call.data.get("weekend_start"))

    async def set_evening(call: ServiceCall) -> None:
        await _engine(hass).routines.async_set_evening(
            call.data["area_id"], {k: v for k, v in call.data.items() if k != "area_id"})

    async def rename_mood(call: ServiceCall) -> None:
        await _engine(hass).async_rename_mood(call.data["area_id"], call.data["mood"], call.data["name"])

    async def set_room_values(call: ServiceCall) -> None:
        values = {k: v for k, v in call.data.items() if k != "area_id"}
        await _engine(hass).async_set_room_values(call.data["area_id"], values)

    async def take_plug(call: ServiceCall) -> None:
        await _engine(hass).async_take_plug(call.data["entity_id"])

    async def ignore_plug(call: ServiceCall) -> None:
        await _engine(hass).async_ignore_plug(call.data["entity_id"])

    async def set_button(call: ServiceCall) -> None:
        await _engine(hass).buttons.async_set_action(call.data["key"], call.data["kind"], call.data.get("value"))

    async def reset_room_values(call: ServiceCall) -> None:
        await _engine(hass).async_reset_room_values(call.data["area_id"])

    hass.services.async_register(DOMAIN, "set_room_values", set_room_values, schema=VALUES_SCHEMA)
    hass.services.async_register(DOMAIN, "reset_room_values", reset_room_values, schema=AREA_SCHEMA)
    hass.services.async_register(DOMAIN, "set_bedtime", set_bedtime, schema=BEDTIME_SCHEMA)
    hass.services.async_register(DOMAIN, "set_evening", set_evening, schema=EVENING_SCHEMA)
    hass.services.async_register(DOMAIN, "rename_mood", rename_mood, schema=RENAME_SCHEMA)
    hass.services.async_register(DOMAIN, "set_room_type", set_room_type, schema=ROOM_TYPE_SCHEMA)
    hass.services.async_register(DOMAIN, "set_mood_shown", set_mood_shown, schema=vol.Schema({
        vol.Required("area_id"): cv.string, vol.Required("mood"): cv.string, vol.Optional("shown"): vol.Any(None, cv.boolean)}))
    hass.services.async_register(DOMAIN, "light_test", light_test, schema=AREA_SCHEMA)
    hass.services.async_register(DOMAIN, "set_night", set_night, schema=NIGHT_SCHEMA)
    hass.services.async_register(DOMAIN, "set_night_colour", set_night_colour,
                                 schema=vol.Schema({vol.Required("colour"): vol.In(["amber", "red", "warm"])}))
    hass.services.async_register(DOMAIN, "take_plug", take_plug, schema=vol.Schema({vol.Required("entity_id"): cv.entity_id}))
    hass.services.async_register(DOMAIN, "ignore_plug", ignore_plug,
                                 schema=vol.Schema({vol.Required("entity_id"): cv.entity_id}))
    hass.services.async_register(DOMAIN, "set_button", set_button, schema=vol.Schema({
        vol.Required("key"): cv.string, vol.Required("kind"): vol.In(["press", "double", "hold", "rotate", "area"]),
        vol.Optional("value"): vol.Any(None, cv.string)}))
    hass.services.async_register(DOMAIN, "set_wakeup", set_wakeup, schema=WAKEUP_SCHEMA)
    hass.services.async_register(DOMAIN, "set_signal_lamp", set_signal_lamp, schema=LAMP_SCHEMA)
    hass.services.async_register(DOMAIN, "set_mood", set_mood, schema=SET_SCHEMA)
    hass.services.async_register(DOMAIN, "save_mood", save_mood, schema=SAVE_SCHEMA)
    hass.services.async_register(DOMAIN, "delete_mood", delete_mood, schema=SET_SCHEMA)
    websocket.async_setup(hass)
    await _register_cards(hass)
    return True


async def _register_cards(hass: HomeAssistant) -> None:
    """Make custom:glow-pilot-card and custom:glow-pilot-overview-card available with no resource to add."""
    if hass.http is None or "frontend" not in hass.config.components:
        return
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    folder = Path(__file__).parent
    card = folder / "frontend" / "glow-pilot-card.js"

    def version() -> str:
        # The file's time too, so browsers fetch the card again after a fix without a new version.
        # (the panel's time too: a new panel with the card unchanged was kept by the browser)
        newest = max(card.stat().st_mtime, (folder / "frontend" / "glow-pilot-panel.js").stat().st_mtime)
        return f"{json.loads((folder / 'manifest.json').read_text())['version']}-{int(newest)}"

    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(card), True)])
    add_extra_js_url(hass, f"{CARD_URL}?v={await hass.async_add_executor_job(version)}")
    panel = folder / "frontend" / "glow-pilot-panel.js"
    await hass.http.async_register_static_paths([StaticPathConfig(PANEL_URL, str(panel), True)])


async def _register_panel(hass: HomeAssistant) -> None:
    """The sidebar panel (admins only): rooms, moods, routines, the move from your automations and the log."""
    if hass.http is None or "frontend" not in hass.config.components:
        return
    from homeassistant.components import panel_custom

    folder = Path(__file__).parent

    def version() -> str:
        panel = folder / "frontend" / "glow-pilot-panel.js"
        return f"{json.loads((folder / 'manifest.json').read_text())['version']}-{int(panel.stat().st_mtime)}"

    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name="glow-pilot-panel",
        sidebar_title="Glow Pilot",
        sidebar_icon="mdi:lightbulb-auto",
        module_url=f"{PANEL_URL}?v={await hass.async_add_executor_job(version)}",
        require_admin=True,
    )


async def async_setup_entry(hass: HomeAssistant, entry: GlowConfigEntry) -> bool:
    engine = Engine(hass, entry)
    await engine.async_start()
    entry.runtime_data = engine
    entry.async_on_unload(engine.async_stop)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await _register_panel(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GlowConfigEntry) -> bool:
    if hass.http is not None and "frontend" in hass.config.components:
        frontend.async_remove_panel(hass, PANEL_PATH, warn_if_unknown=False)
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
