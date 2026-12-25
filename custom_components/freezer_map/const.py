"""Constants for Freezer Map."""

from typing import Final

DOMAIN: Final = "freezer_map"
SIGNAL_UPDATED: Final = f"{DOMAIN}_updated"

STORAGE_KEY: Final = DOMAIN
STORAGE_VERSION: Final = 1
SAVE_DELAY: Final = 1

# How many "small portions" one portion of each size takes up.
SIZE_POINTS: Final[dict[str, int]] = {"small": 1, "medium": 2, "large": 4}
DEFAULT_SIZE: Final = "medium"

DEFAULT_COMPARTMENTS: Final[tuple[dict[str, str | int], ...]] = (
    {"id": "freezer_1", "name": "Vak 1", "kind": "freezer", "capacity": 16},
    {"id": "freezer_2", "name": "Vak 2", "kind": "freezer", "capacity": 16},
    {"id": "freezer_3", "name": "Vak 3", "kind": "freezer", "capacity": 16},
    {"id": "fridge", "name": "Koelkastvakje", "kind": "fridge", "capacity": 6},
)

MAX_TITLE: Final = 120
MAX_QUANTITY: Final = 999
MAX_CAPACITY: Final = 500
MAX_ITEMS: Final = 1000
MAX_PRODUCTS: Final = 2000
MAX_RECENT: Final = 100
MAX_TRASH: Final = 20

HIT_TTL: Final = 90 * 86400
MISS_TTL: Final = 7 * 86400
