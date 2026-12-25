"""Constants for Freezer Map."""

from typing import Final, NamedTuple

DOMAIN: Final = "freezer_map"
SIGNAL_UPDATED: Final = f"{DOMAIN}_updated"

STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1
SAVE_DELAY: Final = 1

# How many "small portions" one portion of each size takes up.
SIZE_POINTS: Final[dict[str, int]] = {"small": 1, "medium": 2, "large": 4}


class Unit(NamedTuple):
    """How a quantity is counted."""

    step: float  # what one tap on -1/+1 changes
    maximum: int
    decimals: int
    grams: int | None  # grams or millilitres in one unit; None: count by size


UNITS: Final[dict[str, Unit]] = {
    "portion": Unit(1, 999, 0, None),
    "piece": Unit(1, 999, 0, None),
    "g": Unit(100, 99999, 0, 1),
    "kg": Unit(0.5, 999, 3, 1000),
    "ml": Unit(100, 99999, 0, 1),
    "l": Unit(0.5, 999, 3, 1000),
}
DEFAULT_UNIT: Final = "portion"
# This many grams or millilitres take up as much room as one small portion.
GRAMS_PER_POINT: Final = 250

DEFAULT_COMPARTMENTS: Final[tuple[dict[str, str | int], ...]] = (
    {"id": "freezer_1", "name": "Vak 1", "kind": "freezer", "capacity": 16},
    {"id": "freezer_2", "name": "Vak 2", "kind": "freezer", "capacity": 16},
    {"id": "freezer_3", "name": "Vak 3", "kind": "freezer", "capacity": 16},
    {"id": "fridge", "name": "Koelkastvakje", "kind": "fridge", "capacity": 6},
)

MAX_TITLE: Final = 120
MAX_CAPACITY: Final = 500
MAX_ITEMS: Final = 1000
MAX_PRODUCTS: Final = 2000
MAX_RECENT: Final = 100
MAX_TRASH: Final = 20

HIT_TTL: Final = 90 * 86400
MISS_TTL: Final = 7 * 86400
