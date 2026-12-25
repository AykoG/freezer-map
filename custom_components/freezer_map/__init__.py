"""Freezer Map: a local freezer inventory with its own Lovelace card."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from . import websocket_api
from .const import DOMAIN, SIGNAL_UPDATED
from .lookup import ProductLookup
from .store import Inventory

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

CARD_PATH = Path(__file__).parent / "frontend" / "freezer-map-card.js"
CARD_URL = f"/{DOMAIN}/freezer-map-card.js"


@dataclass
class FreezerMapData:
    """Runtime data of the config entry."""

    inventory: Inventory
    lookup: ProductLookup
    card_url: str


type FreezerMapConfigEntry = ConfigEntry[FreezerMapData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register what lives as long as Home Assistant runs."""
    websocket_api.async_register(hass)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(CARD_PATH), cache_headers=True)]
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FreezerMapConfigEntry) -> bool:
    """Load the inventory and add the card to the frontend."""
    inventory = Inventory(hass)
    await inventory.async_load()

    # The file is served with long cache headers; the hash busts that cache.
    content = await hass.async_add_executor_job(CARD_PATH.read_bytes)
    card_url = f"{CARD_URL}?v={hashlib.sha256(content).hexdigest()[:12]}"

    entry.runtime_data = FreezerMapData(
        inventory, ProductLookup(hass, inventory), card_url
    )
    add_extra_js_url(hass, card_url)
    # Cards that stayed open during a reload get the fresh state.
    entry.async_on_state_change(
        lambda: async_dispatcher_send(hass, SIGNAL_UPDATED)
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: FreezerMapConfigEntry) -> bool:
    """Save and remove the card from the frontend."""
    await entry.runtime_data.inventory.async_flush()
    remove_extra_js_url(hass, entry.runtime_data.card_url)
    return True
