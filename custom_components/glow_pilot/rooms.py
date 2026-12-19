"""Room type from an area name, in English, Danish, German, Swedish, Norwegian and Dutch.

A kids room is only ever recognised from words that mean kids room, never from a person's name.
"""

from __future__ import annotations

import re
import unicodedata

from .const import BATHROOM, BEDROOM, HALLWAY, KIDS, KITCHEN, LIVING, OTHER

_FOLD = str.maketrans({"æ": "ae", "ø": "oe", "å": "aa", "ß": "ss", "œ": "oe"})

# (room type, whole words, word parts). Checked in this order, so the more specific types win
# ("Stueetagen Badeværelse" is a bathroom, "Gang stue" is a hallway).
_RULES: list[tuple[str, set[str], tuple[str, ...]]] = [
    (KIDS, {"kids", "kid", "nursery", "playroom", "children"}, (
        "boernevaerelse", "boernerum", "barnevaerelse", "barnerom", "barnrum", "barnkammare",
        "kinderzimmer", "kinderkamer", "babykamer", "babyvaerelse", "babyrum", "speelkamer",
        "legevaerelse", "legerum", "lekerom", "lekrum", "childrensroom", "kidsroom",
    )),
    (BATHROOM, {"bath", "bad", "badet", "wc", "toilet", "toilette", "shower", "loo", "dusch", "douche"}, (
        "bathroom", "badevaerelse", "badezimmer", "badrum", "baderom", "badkamer", "toilet", "toalett",
        "washroom", "restroom", "lavatory", "gaestebad",
    )),
    (BEDROOM, {"bedroom"}, (
        "bedroom", "sovevaerelse", "soverom", "sovrum", "schlafzimmer", "slaapkamer", "gaestevaerelse",
        "guestroom", "gaestezimmer", "gastezimmer", "gaesterom", "gaestrum", "gastrum", "sovekammer",
    )),
    (KITCHEN, {"kok", "kitchen"}, ("kitchen", "koekken", "kjoekken", "kuche", "kueche", "keuken", "koket")),
    (HALLWAY, {"hall", "hal", "gang", "entry", "entre", "entree", "foyer", "landing", "stairs", "hallen"}, (
        "hallway", "corridor", "korridor", "entrance", "staircase", "trappe", "treppe", "trappa", "trapp",
        "flur", "diele", "overloop", "vindfang", "gangen", "indgang", "farstu",
    )),
    (LIVING, {"living", "lounge", "den", "tv", "dining", "stua"}, (
        "livingroom", "living", "stue", "wohnzimmer", "stube", "vardagsrum", "woonkamer", "dining",
        "esszimmer", "matsal", "eetkamer", "allrum", "alrum", "familyroom", "spisestue",
    )),
]


def normalise(name: str) -> str:
    """Lowercase, fold Nordic letters, strip accents, keep letters and digits separated by spaces."""
    text = unicodedata.normalize("NFKD", name.lower().translate(_FOLD))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.findall(r"[a-z0-9]+", text))


# "<something> værelse/rum": a bedroom, unless the word before says what kind of room it is.
_ROOM_WORDS = {"vaerelse", "verelse", "rum", "rom"}
_NOT_A_BEDROOM = {
    "bade", "vaske", "hobby", "kontor", "arbejds", "spise", "opholds", "traenings", "fitness", "krea", "kreativ",
    "sy", "musik", "tv", "pulter", "fyr", "teknik", "depot", "computer", "gaming", "spil", "leg", "lege", "hjemme",
    "bryggers", "gaeste", "sove", "boerne", "barne", "baby", "dagligt", "familie", "alle", "trappe", "kaelder",
    "loft", "vinter", "bad", "omklaednings", "garderobe", "walk", "in", "lager", "studie", "lese", "laese",
}


def room_type(name: str) -> str:
    """Best guess of the room type from the area name; OTHER when unsure."""
    norm = normalise(name)
    words = set(norm.split())
    joined = norm.replace(" ", "")
    for kind, whole, parts in _RULES:
        if words & whole or any(p in joined for p in parts):
            return kind
    seq = norm.split()
    for i, word in enumerate(seq):
        if word in _ROOM_WORDS and i > 0 and seq[i - 1] not in _NOT_A_BEDROOM:
            return BEDROOM  # "Anders værelse": someone's room. A bedroom, never a kids room from a name.
    return OTHER
