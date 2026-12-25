"""Inventory state, persisted with Home Assistant's Store."""

from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
import time
from typing import Any
from uuid import uuid4

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store

from .barcode import product_key
from .const import (
    DEFAULT_COMPARTMENTS,
    DEFAULT_UNIT,
    GRAMS_PER_POINT,
    MAX_ITEMS,
    MAX_PRODUCTS,
    MAX_RECENT,
    MAX_TRASH,
    SAVE_DELAY,
    SIGNAL_UPDATED,
    SIZE_POINTS,
    STORAGE_KEY,
    STORAGE_VERSION,
    UNITS,
)

# Two additions that agree on all of these are the same row.
MERGE_FIELDS = ("title", "compartment", "size", "unit", "expiry", "barcode")

type Quantity = int | float


class InventoryError(Exception):
    """A request that cannot be carried out."""

    def __init__(self, code: str, message: str) -> None:
        """Initialize with a machine-readable code."""
        super().__init__(message)
        self.code = code


def _quantity(value: Quantity, unit: str) -> Quantity:
    """Return a clean quantity, or raise when it does not suit the unit."""
    spec = UNITS[unit]
    rounded = round(value, spec.decimals)
    if abs(rounded - value) > 1e-6 or rounded <= 0:
        raise InventoryError("invalid_quantity", "Quantity does not suit the unit")
    if rounded > spec.maximum:
        raise InventoryError("limit_reached", "Quantity is too high")
    return int(rounded) if rounded == int(rounded) else rounded


def _points(item: dict[str, Any]) -> float:
    """Return the room an item takes, in small portions."""
    if (grams := UNITS[item["unit"]].grams) is not None:
        return item["quantity"] * grams / GRAMS_PER_POINT
    return item["quantity"] * SIZE_POINTS[item["size"]]


class Inventory:
    """All mutations run synchronously in the event loop, so they are atomic."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize an empty inventory."""
        self._hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, STORAGE_KEY)
        self._trash: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self.compartments: list[dict[str, Any]] = []
        self.items: dict[str, dict[str, Any]] = {}
        self.products: dict[str, dict[str, Any]] = {}
        self.recent: list[dict[str, Any]] = []

    async def async_load(self) -> None:
        """Load stored data, or start with the default compartments."""
        data = await self._store.async_load() or {}
        self.compartments = data.get("compartments") or deepcopy(
            list(DEFAULT_COMPARTMENTS)
        )
        self.items = data.get("items", {})
        for item in self.items.values():
            item.setdefault("unit", DEFAULT_UNIT)  # saved before 0.2.0
        self.products = data.get("products", {})
        self.recent = data.get("recent", [])

    async def async_flush(self) -> None:
        """Write pending changes now."""
        await self._store.async_save(self._data())

    @callback
    def _data(self) -> dict[str, Any]:
        return {
            "compartments": self.compartments,
            "items": self.items,
            "products": self.products,
            "recent": self.recent,
        }

    @callback
    def _changed(self) -> None:
        self._store.async_delay_save(self._data, SAVE_DELAY)
        async_dispatcher_send(self._hass, SIGNAL_UPDATED)

    @callback
    def snapshot(self) -> dict[str, Any]:
        """Return everything the card shows."""
        used = dict.fromkeys((comp["id"] for comp in self.compartments), 0.0)
        for item in self.items.values():
            used[item["compartment"]] += _points(item)
        return {
            "compartments": [
                {
                    **comp,
                    "used": round(used[comp["id"]], 3),
                    "percent": round(used[comp["id"]] * 100 / comp["capacity"]),
                }
                for comp in self.compartments
            ],
            "items": [
                {**item, "points": _points(item)} for item in self.items.values()
            ],
            "recent": [dict(entry) for entry in self.recent],
        }

    def _item(self, item_id: str) -> dict[str, Any]:
        if (item := self.items.get(item_id)) is None:
            raise InventoryError("not_found", "Item not found")
        return item

    def _compartment(self, compartment_id: str) -> dict[str, Any]:
        for comp in self.compartments:
            if comp["id"] == compartment_id:
                return comp
        raise InventoryError("not_found", "Compartment not found")

    @callback
    def add(self, fields: dict[str, Any]) -> dict[str, Any]:
        """Add portions, joining an identical row when there is one."""
        self._compartment(fields["compartment"])
        unit = fields["unit"]
        fields = {**fields, "quantity": _quantity(fields["quantity"], unit)}
        now = time.time()
        for item in self.items.values():
            if all(item[key] == fields[key] for key in MERGE_FIELDS):
                item["quantity"] = _quantity(
                    item["quantity"] + fields["quantity"], unit
                )
                item["updated"] = now
                break
        else:
            if len(self.items) >= MAX_ITEMS:
                raise InventoryError("limit_reached", "Too many items")
            item = {**fields, "id": uuid4().hex, "created": now, "updated": now}
            self.items[item["id"]] = item
        self._remember(item)
        self._changed()
        return dict(item)

    @callback
    def update(self, item_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Change the given fields of an item."""
        item = self._item(item_id)
        if "compartment" in changes:
            self._compartment(changes["compartment"])
        if changes.keys() & {"quantity", "unit"}:
            merged = {**item, **changes}
            changes = {
                **changes,
                "quantity": _quantity(merged["quantity"], merged["unit"]),
            }
        item.update(changes, updated=time.time())
        if changes.keys() & {"title", "size", "unit", "barcode"}:
            self._remember(item)
        self._changed()
        return dict(item)

    @callback
    def step(self, item_id: str, delta: int) -> dict[str, Any]:
        """Change the quantity by one step of its unit."""
        return self.adjust(item_id, delta * UNITS[self._item(item_id)["unit"]].step)

    @callback
    def adjust(self, item_id: str, amount: Quantity) -> dict[str, Any]:
        """Change the quantity; an item that reaches zero is removed."""
        item = self._item(item_id)
        _quantity(abs(amount), item["unit"])
        # Rounding keeps repeated decimal steps exact.
        quantity = round(item["quantity"] + amount, 3)
        if quantity <= 0:
            return self.remove(item_id)
        item.update(quantity=_quantity(quantity, item["unit"]), updated=time.time())
        self._changed()
        return {"item": dict(item), "removed": False}

    @callback
    def remove(self, item_id: str) -> dict[str, Any]:
        """Remove an item, keeping it in memory so it can be restored."""
        item = self._item(item_id)
        del self.items[item_id]
        self._trash[item_id] = item
        while len(self._trash) > MAX_TRASH:
            self._trash.popitem(last=False)
        self._changed()
        return {"item": dict(item), "removed": True}

    @callback
    def restore(self, item_id: str) -> dict[str, Any]:
        """Undo a recent removal."""
        if item_id not in self._trash:
            raise InventoryError("not_found", "Item can no longer be restored")
        if len(self.items) >= MAX_ITEMS:
            raise InventoryError("limit_reached", "Too many items")
        item = self._trash.pop(item_id)
        self.items[item_id] = item
        self._changed()
        return dict(item)

    @callback
    def take_out(self, barcode: str) -> dict[str, Any]:
        """Take one with this barcode, earliest expiry date first.

        By weight or volume "one" means nothing, so the caller has to ask how
        much was taken and send that as an adjustment.
        """
        matches = [item for item in self.items.values() if item["barcode"] == barcode]
        if not matches:
            return {"item": None, "removed": False, "ask_amount": False}
        first = min(
            matches, key=lambda item: (item["expiry"] or "9999-12-31", item["created"])
        )
        if UNITS[first["unit"]].grams is not None:
            return {"item": dict(first), "removed": False, "ask_amount": True}
        return {**self.adjust(first["id"], -1), "ask_amount": False}

    @callback
    def update_compartment(self, compartment_id: str, changes: dict[str, Any]) -> None:
        """Rename a compartment or change its capacity."""
        self._compartment(compartment_id).update(changes)
        self._changed()

    @callback
    def _remember(self, item: dict[str, Any]) -> None:
        """Remember what the user called this, for the next time."""
        if item["barcode"]:
            self.set_product(
                product_key(item["barcode"]),
                {
                    "source": "user",
                    "title": item["title"],
                    "size": item["size"],
                    "unit": item["unit"],
                },
            )
            return
        name = item["title"].casefold()
        self.recent = [
            {"title": item["title"], "size": item["size"], "unit": item["unit"]},
            *(entry for entry in self.recent if entry["title"].casefold() != name),
        ][:MAX_RECENT]

    @callback
    def set_product(self, key: str, product: dict[str, Any]) -> None:
        """Cache a product, dropping the oldest looked-up ones first."""
        self.products[key] = {**product, "fetched": time.time()}
        if len(self.products) > MAX_PRODUCTS:
            oldest = min(
                (other for other in self.products if other != key),
                key=lambda other: (
                    self.products[other]["source"] == "user",
                    self.products[other]["fetched"],
                ),
            )
            del self.products[oldest]
        self._store.async_delay_save(self._data, SAVE_DELAY)
