"""Constants for Glow Pilot."""

from __future__ import annotations

DOMAIN = "glow_pilot"
NAME = "Glow Pilot"

CARD_URL = "/glow_pilot/glow-pilot-card.js"
PANEL_URL = "/glow_pilot/glow-pilot-panel.js"
PANEL_PATH = "glow-pilot"

SIGNAL_UPDATE = f"{DOMAIN}_update"
SIGNAL_NEW_AREAS = f"{DOMAIN}_new_areas"

STORE_VERSION = 1
STORE_KEY = f"{DOMAIN}.state"

# Room types and how long a room stays lit after all motion sensors clear (minutes).
HALLWAY, BATHROOM, LIVING, KITCHEN, BEDROOM, KIDS, OTHER = (
    "hallway", "bathroom", "living", "kitchen", "bedroom", "kids", "other",
)
TIMEOUT_MIN = {HALLWAY: 2, BATHROOM: 10, LIVING: 20, KITCHEN: 10, BEDROOM: 5, KIDS: 5, OTHER: 10}

MANUAL_HOLD_MIN = 30
LUX_ON_BELOW = 25  # default lux threshold when the area has a lux sensor
OWN_ECHO_SECONDS = 5  # a state report this soon after our own command (matching it) is ours
NIGHT_START_HOUR = 23
NIGHT_END_HOUR = 6
EVENING_HOUR = 17  # "evening" in reasons from here until the night

LUX_SAMPLE_MAX_AGE_MIN = 30  # a lux reading taken with the lights off stays usable this long
LAMP_LUX_DELAY_S = 30  # lux is read again this long after the lights come on
LAMP_LUX_MIN_SAMPLES = 3  # lamp lux is only trusted for daylight-off after this many readings
DAYLIGHT_OFF_MIN = 10  # daylight alone must be enough this long before lights we switched on go off
WARN_SECONDS = 10  # a learned warning dim lasts this long before the lights go off
WARN_PCT = 5  # the warning dim when the owner switches it on in a room where none was learned
HUMIDITY_HOLD_PCT = 70  # the humidity hold when the owner switches it on in a room where none was learned
DRIFT_MIN = 5  # how often colour temperature follows the clock while lights are on
DRIFT_STEP_K = 150  # at most this much per step
HUMIDITY_RECHECK_MIN = 1

MOTION_CLASSES = {"motion", "occupancy", "presence"}
COMPARE_SECONDS = 5  # shadow mode: what really happened to the lights is read this long after motion
COMPARE_HISTORY = 20  # shadow comparisons kept per area
# A room where motion only switches the lights off: the turn-off is compared instead - Glow Pilot's (its timeout)
# and the owner's automation's agree when they are at most this far apart (minutes).
OFF_AGREE_MIN = 2
# Comparisons from before Glow Pilot copied the owner's automations (0.11.0, 25 December 2026) were made with its own
# levels: they don't tell whether today's copy agrees, so readiness leaves them out.
COPY_SINCE = "2026-12-25T00:00:00"

# What motion does in a room: switch on and off, only off (the lights are switched on by hand), or nothing.
MOTION_MODES = ("on_off", "off_only", "nothing")
TV_OFF_MIN = 2  # the TV must be off this long before its lights go off / the room goes back (minutes)
