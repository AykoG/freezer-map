"""WebSocket API used by the card."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from functools import wraps
import math
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.websocket_api import ActiveConnection
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .barcode import normalize
from .const import (
    DEFAULT_UNIT,
    DOMAIN,
    MAX_CAPACITY,
    MAX_TITLE,
    SIGNAL_UPDATED,
    SIZE_POINTS,
    UNITS,
)
from .store import InventoryError

if TYPE_CHECKING:
    from . import FreezerMapData


def _whole_number(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise vol.Invalid("expected a whole number")
    return value


def _number(value: Any) -> int | float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise vol.Invalid("expected a number")
    if not math.isfinite(value):
        raise vol.Invalid("expected a finite number")
    return value


def _title(value: Any) -> str:
    if not isinstance(value, str):
        raise vol.Invalid("expected text")
    return " ".join(value.split())


def _expiry(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 10:
        raise vol.Invalid("expected a date as YYYY-MM-DD")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as err:
        raise vol.Invalid("expected a date as YYYY-MM-DD") from err


def _barcode(value: Any) -> str:
    if not isinstance(value, str):
        raise vol.Invalid("expected text")
    try:
        return normalize(value)
    except ValueError as err:
        raise vol.Invalid(str(err)) from err


ID = vol.All(str, vol.Length(min=1, max=64))
TITLE = vol.All(_title, vol.Length(min=1, max=MAX_TITLE))
# Rough bounds; the inventory checks what the unit allows.
QUANTITY = vol.All(_number, vol.Range(min=0, min_included=False, max=99999))
AMOUNT = vol.All(_number, vol.Range(min=-99999, max=99999))
UNIT = vol.In(list(UNITS))
SIZE = vol.In(list(SIZE_POINTS))
EXPIRY = vol.Any(None, _expiry)
BARCODE = vol.Any(None, _barcode)

ITEM_FIELDS = (
    "title",
    "compartment",
    "quantity",
    "size",
    "unit",
    "expiry",
    "barcode",
)


@callback
def async_register(hass: HomeAssistant) -> None:
    """Register all commands."""
    for command in (
        ws_subscribe,
        ws_add,
        ws_update,
        ws_adjust,
        ws_remove,
        ws_restore,
        ws_take_out,
        ws_lookup,
        ws_update_compartment,
    ):
        websocket_api.async_register_command(hass, command)


def _data(hass: HomeAssistant) -> FreezerMapData:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    raise InventoryError("not_loaded", "Freezer Map is not loaded")


def _replies(func: Callable[..., Any]) -> Callable[..., None]:
    """Send the return value as the result, and inventory errors as errors."""

    @wraps(func)
    def wrapper(
        hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
    ) -> None:
        try:
            result = func(_data(hass).inventory, msg)
        except InventoryError as err:
            connection.send_error(msg["id"], err.code, str(err))
        else:
            connection.send_result(msg["id"], result)

    return wrapper


def _fields(msg: dict[str, Any], *names: str) -> dict[str, Any]:
    return {name: msg[name] for name in names if name in msg}


@websocket_api.websocket_command({vol.Required("type"): "freezer_map/subscribe"})
@callback
def ws_subscribe(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Send the inventory now and after every change."""

    @callback
    def send() -> None:
        try:
            snapshot = _data(hass).inventory.snapshot()
        except InventoryError:
            return
        connection.send_event(msg["id"], snapshot)

    try:
        _data(hass)
    except InventoryError as err:
        connection.send_error(msg["id"], err.code, str(err))
        return
    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_UPDATED, send
    )
    connection.send_result(msg["id"])
    send()


@websocket_api.websocket_command(
    {
        vol.Required("type"): "freezer_map/item/add",
        vol.Required("title"): TITLE,
        vol.Required("compartment"): ID,
        vol.Required("quantity"): QUANTITY,
        vol.Required("size"): SIZE,
        vol.Optional("unit", default=DEFAULT_UNIT): UNIT,
        vol.Optional("expiry", default=None): EXPIRY,
        vol.Optional("barcode", default=None): BARCODE,
    }
)
@callback
@_replies
def ws_add(inventory: Any, msg: dict[str, Any]) -> Any:
    """Add an item."""
    return inventory.add(_fields(msg, *ITEM_FIELDS))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "freezer_map/item/update",
        vol.Required("item_id"): ID,
        vol.Optional("title"): TITLE,
        vol.Optional("compartment"): ID,
        vol.Optional("quantity"): QUANTITY,
        vol.Optional("size"): SIZE,
        vol.Optional("unit"): UNIT,
        vol.Optional("expiry"): EXPIRY,
        vol.Optional("barcode"): BARCODE,
    }
)
@callback
@_replies
def ws_update(inventory: Any, msg: dict[str, Any]) -> Any:
    """Edit an item."""
    return inventory.update(msg["item_id"], _fields(msg, *ITEM_FIELDS))


@websocket_api.websocket_command(
    {
        vol.Required("type"): "freezer_map/item/adjust",
        vol.Required("item_id"): ID,
        vol.Exclusive("delta", "change"): vol.All(_whole_number, vol.In([-1, 1])),
        vol.Exclusive("amount", "change"): AMOUNT,
    }
)
@callback
@_replies
def ws_adjust(inventory: Any, msg: dict[str, Any]) -> Any:
    """Change by one step (delta) or by an amount in the item's unit."""
    if "amount" in msg:
        return inventory.adjust(msg["item_id"], msg["amount"])
    if "delta" in msg:
        return inventory.step(msg["item_id"], msg["delta"])
    raise InventoryError("invalid_quantity", "delta or amount is required")


@websocket_api.websocket_command(
    {
        vol.Required("type"): "freezer_map/item/remove",
        vol.Required("item_id"): ID,
    }
)
@callback
@_replies
def ws_remove(inventory: Any, msg: dict[str, Any]) -> Any:
    """Remove an item."""
    return inventory.remove(msg["item_id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "freezer_map/item/restore",
        vol.Required("item_id"): ID,
    }
)
@callback
@_replies
def ws_restore(inventory: Any, msg: dict[str, Any]) -> Any:
    """Undo a removal."""
    return inventory.restore(msg["item_id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "freezer_map/take_out",
        vol.Required("barcode"): _barcode,
    }
)
@callback
@_replies
def ws_take_out(inventory: Any, msg: dict[str, Any]) -> Any:
    """Take out one portion by barcode."""
    return inventory.take_out(msg["barcode"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): "freezer_map/lookup",
        vol.Required("barcode"): _barcode,
    }
)
@websocket_api.async_response
async def ws_lookup(
    hass: HomeAssistant, connection: ActiveConnection, msg: dict[str, Any]
) -> None:
    """Look up a product by barcode."""
    try:
        lookup = _data(hass).lookup
    except InventoryError as err:
        connection.send_error(msg["id"], err.code, str(err))
        return
    result = await lookup.async_lookup(msg["barcode"])
    connection.send_result(msg["id"], {"barcode": msg["barcode"], **result})


@websocket_api.websocket_command(
    {
        vol.Required("type"): "freezer_map/compartment/update",
        vol.Required("compartment_id"): ID,
        vol.Optional("name"): vol.All(_title, vol.Length(min=1, max=40)),
        vol.Optional("capacity"): vol.All(
            _whole_number, vol.Range(min=1, max=MAX_CAPACITY)
        ),
    }
)
@websocket_api.require_admin
@callback
@_replies
def ws_update_compartment(inventory: Any, msg: dict[str, Any]) -> Any:
    """Change a compartment (administrators only)."""
    inventory.update_compartment(
        msg["compartment_id"], _fields(msg, "name", "capacity")
    )
