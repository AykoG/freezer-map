"""Product lookup: own names, then the cache, then Open Food Facts."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .barcode import is_store_code, product_key
from .const import HIT_TTL, MAX_TITLE, MISS_TTL
from .store import Inventory

_LOGGER = logging.getLogger(__name__)

URL = "https://world.openfoodfacts.org/api/v2/product/{}.json"
FIELDS = (
    "product_name_nl,product_name,product_name_fr,product_name_en,"
    "brands,product_quantity"
)
HEADERS = {"User-Agent": "HomeAssistant-FreezerMap/0.1"}
TIMEOUT = aiohttp.ClientTimeout(total=8)
MAX_BYTES = 256 * 1024


class ProductLookup:
    """Look up products, asking the network only when nothing local is known."""

    def __init__(self, hass: HomeAssistant, inventory: Inventory) -> None:
        """Initialize the lookup."""
        self._session = async_get_clientsession(hass)
        self._inventory = inventory
        self._lock = asyncio.Lock()

    async def async_lookup(self, code: str) -> dict[str, Any]:
        """Return a status with, when known, a title and a size."""
        # The lock makes a second scan of the same product use the cache.
        async with self._lock:
            key = product_key(code)
            known = self._inventory.products.get(key)
            if known and self._is_fresh(known):
                return _result(known)
            if is_store_code(code):
                return {"status": "store_code"}
            try:
                product = await self._async_fetch(code)
            except (aiohttp.ClientError, TimeoutError, ValueError) as err:
                _LOGGER.debug("Open Food Facts lookup failed: %s", err)
                if known and known["source"] == "off":
                    return _result(known)
                return {"status": "unavailable"}
            # The user may have named this product while we were waiting.
            current = self._inventory.products.get(key)
            if current and current["source"] == "user":
                return _result(current)
            self._inventory.set_product(key, product)
            return _result(product)

    @staticmethod
    def _is_fresh(product: dict[str, Any]) -> bool:
        if product["source"] == "user":
            return True
        ttl = HIT_TTL if product["source"] == "off" else MISS_TTL
        return time.time() - product["fetched"] < ttl

    async def _async_fetch(self, code: str) -> dict[str, Any]:
        async with self._session.get(
            URL.format(code),
            params={"fields": FIELDS},
            headers=HEADERS,
            timeout=TIMEOUT,
        ) as response:
            if response.status == 404:
                return {"source": "miss"}
            response.raise_for_status()
            body = bytearray()
            async for chunk in response.content.iter_chunked(16384):
                body += chunk
                if len(body) > MAX_BYTES:
                    raise ValueError("response too large")
        return parse_product(json.loads(body))


def parse_product(data: Any) -> dict[str, Any]:
    """Reduce an Open Food Facts response to what we store."""
    if not isinstance(data, dict):
        raise ValueError("unexpected response")
    product = data.get("product")
    if not isinstance(product, dict):
        return {"source": "miss"}
    title = next(
        (
            text
            for field in (
                "product_name_nl",
                "product_name",
                "product_name_fr",
                "product_name_en",
            )
            if (text := _text(product.get(field)))
        ),
        "",
    )
    if not title:
        return {"source": "miss"}
    brand = _text(product.get("brands")).split(",")[0].strip()
    if brand and brand.casefold() not in title.casefold():
        title = f"{title} ({brand})"
    return {
        "source": "off",
        "title": title[:MAX_TITLE].strip(),
        "size": _guess_size(product.get("product_quantity")),
    }


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _guess_size(quantity: Any) -> str | None:
    """Suggest a size from the net weight in grams or millilitres."""
    try:
        amount = float(quantity)
    except (TypeError, ValueError):
        return None
    if not amount > 0:
        return None
    if amount <= 300:
        return "small"
    return "medium" if amount <= 750 else "large"


def _result(product: dict[str, Any]) -> dict[str, Any]:
    if product["source"] == "miss":
        return {"status": "unknown"}
    return {
        "status": "found",
        "source": product["source"],
        "title": product["title"],
        "size": product["size"],
        "unit": product.get("unit"),
    }
