"""Assist without AI: "hygge i stuen", "aktivér film i stuen", "sæt stuen på middag", "cosy in the living room".

Registered as conversation trigger sentences (the same mechanism as an automation's sentence trigger), so the
built-in Assist agent matches them before its own sentences. Only sentences that name a mood are taken, so
"tænd lyset i stuen" still goes to Home Assistant itself. The scenes ("Hygge" in Stue) are a second way in.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from . import moods
from .rooms import normalise

if TYPE_CHECKING:
    from .engine import Engine

_LOGGER = logging.getLogger(__name__)


def mood_words() -> dict[str, str]:
    """Every spoken mood name (all languages, lowercase) -> mood key."""
    out: dict[str, str] = {}
    for key, mood in moods.BUILTIN.items():
        out[key] = key
        for name in mood.names.values():
            out[name.casefold()] = key
    return out


def sentences() -> list[str]:
    words = "(" + "|".join(sorted(mood_words())) + ")"
    return [
        # Danish
        f"[aktivér|aktiver|start|sæt|tænd] {words} [stemning] i {{area}}",
        f"[aktivér|aktiver|start|sæt|tænd] {words}stemning i {{area}}",
        f"sæt {{area}} på {words}",
        # English
        f"[activate|set|start|turn on] {words} [mood] in [the] {{area}}",
        f"set [the] {{area}} to {words} [mood]",
    ]


def _forms(text: str) -> set[str]:
    """'stuen' -> {'stuen', 'stue'}; 'køkkenet' -> {'koekkenet', 'koekken'}: Danish definite endings."""
    w = normalise(text)
    out = {w}
    for end in ("erne", "ene", "en", "et", "n", "t"):
        if w.endswith(end) and len(w) - len(end) >= 3:
            out.add(w[: -len(end)])
    return out


def find_area(engine: Engine, spoken: str) -> str | None:
    wanted = _forms(spoken)
    best = None
    for area_id, area in engine.light_areas.items():
        names = {area.name, area_id.replace("_", " ")}
        for name in names:
            if normalise(name) in wanted:
                return area_id
            if best is None and any(normalise(name).startswith(w) for w in wanted if len(w) >= 4):
                best = area_id
    return best


def find_mood(text: str) -> str | None:
    norm = f" {normalise(text)} "
    for word, key in sorted(mood_words().items(), key=lambda kv: -len(kv[0])):
        w = normalise(word)
        if f" {w} " in norm or f" {w}stemning " in norm:
            return key
    return None


def handle(engine: Engine, text: str, area_text: str, language: str = "da") -> str:
    """What Assist answers."""
    da = language.startswith("da")
    key = find_mood(text)
    area_id = find_area(engine, area_text)
    if not key or not area_id:
        return f"Jeg kender ikke rummet {area_text}" if da else f"I don't know the room {area_text}"
    try:
        engine.apply_mood(area_id, key)
    except ServiceValidationError as err:
        return str(err)
    name = moods.name_of(key, "da" if da else "en")
    area = engine.light_areas[area_id].name
    return f"{name} i {area}" if da else f"{name} in {area}"


def async_register(hass: HomeAssistant, engine: Engine) -> Callable[[], None] | None:
    """Register the sentences with Assist; None when this Home Assistant has no sentence triggers."""
    if "conversation" not in hass.config.components:
        return None
    try:
        from homeassistant.components.conversation.agent_manager import get_agent_manager  # noqa: PLC0415
    except ImportError:  # pragma: no cover - older or newer Home Assistant
        return None

    async def on_sentence(user_input: Any, result: Any) -> str | None:
        area = result.entities.get("area") if getattr(result, "entities", None) else None
        area_text = str(area.value if area is not None else "")
        return handle(engine, user_input.text, area_text, getattr(user_input, "language", None) or "da")

    try:
        return get_agent_manager(hass).register_trigger(sentences(), on_sentence)
    except Exception:  # noqa: BLE001 - Assist is a bonus: never fail setup over it
        _LOGGER.debug("Could not register Glow Pilot sentences with Assist", exc_info=True)
        return None
