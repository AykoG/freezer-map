"""Setup, card, WebSocket API and lookup."""

import aiohttp
import pytest

from custom_components.freezer_map.const import DOMAIN, MISS_TTL, STORAGE_KEY
from custom_components.freezer_map.store import Inventory
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.config_entries import SOURCE_USER

EAN = "3017620422003"
OFF = f"https://world.openfoodfacts.org/api/v2/product/{EAN}.json"
ITEM = {"title": "Soep", "compartment": "freezer_1", "quantity": 2, "size": "medium"}


async def snapshot(hass, entry):
    return entry.runtime_data.inventory.snapshot()


async def test_config_flow(hass):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"


async def test_card_is_served_and_removed(hass, entry, hass_client_no_auth):
    url = entry.runtime_data.card_url
    assert url in hass.data[DATA_EXTRA_MODULE_URL].urls
    client = await hass_client_no_auth()
    response = await client.get(url)
    assert response.status == 200
    assert "freezer-map-card" in await response.text()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert url not in hass.data[DATA_EXTRA_MODULE_URL].urls


async def test_occupancy_counts_every_portion(hass, entry, call):
    await call("item/add", **{**ITEM, "quantity": 3, "size": "small"})
    await call("item/add", **{**ITEM, "size": "large"})
    comp = (await snapshot(hass, entry))["compartments"][0]
    assert (comp["used"], comp["capacity"], comp["percent"]) == (11, 16, 69)


async def test_rows_split_by_date_and_merge_when_equal(hass, entry, call):
    await call("item/add", **ITEM, expiry="2027-01-01")
    await call("item/add", **ITEM, expiry="2027-01-01")
    await call("item/add", **ITEM, expiry="2027-02-01")
    items = (await snapshot(hass, entry))["items"]
    assert sorted(item["quantity"] for item in items) == [2, 4]


async def test_zero_removes_and_undo_restores(hass, entry, call):
    item = (await call("item/add", **{**ITEM, "quantity": 1}))["result"]
    reply = await call("item/adjust", item_id=item["id"], delta=1)
    assert reply["result"]["item"]["quantity"] == 2
    await call("item/adjust", item_id=item["id"], delta=-1)
    reply = await call("item/adjust", item_id=item["id"], delta=-1)
    assert reply["result"]["removed"] is True
    assert (await snapshot(hass, entry))["items"] == []
    reply = await call("item/restore", item_id=item["id"])
    assert reply["result"]["quantity"] == 1
    reply = await call("item/restore", item_id=item["id"])
    assert reply["error"]["code"] == "not_found"


async def test_take_out_uses_earliest_date(call):
    for expiry in (None, "2027-05-01", "2027-03-01"):
        await call("item/add", **ITEM, barcode=EAN, expiry=expiry)
    reply = await call("take_out", barcode=EAN)
    assert reply["result"]["item"]["expiry"] == "2027-03-01"
    reply = await call("take_out", barcode="96385074")
    assert reply["result"]["item"] is None


async def test_update(call):
    item = (await call("item/add", **ITEM, expiry="2027-01-01"))["result"]
    reply = await call("item/update", item_id=item["id"], expiry=None, compartment="fridge")
    assert reply["result"]["expiry"] is None
    assert reply["result"]["compartment"] == "fridge"
    reply = await call("item/update", item_id=item["id"], compartment="nope")
    assert reply["error"]["code"] == "not_found"


@pytest.mark.parametrize(
    "bad",
    [
        {"title": "   "},
        {"title": "x" * 121},
        {"quantity": 0},
        {"quantity": True},
        {"size": "huge"},
        {"expiry": "2027-02-30"},
        {"expiry": "20270201"},
        {"barcode": "3017620422004"},
        {"extra": 1},
    ],
)
async def test_validation(hass, entry, call, bad):
    reply = await call("item/add", **{**ITEM, **bad})
    assert reply["error"]["code"] == "invalid_format"
    assert (await snapshot(hass, entry))["items"] == []


async def test_subscription_survives_reload(hass, entry, hass_ws_client):
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "freezer_map/subscribe"})
    assert (await client.receive_json())["success"]
    assert (await client.receive_json())["event"]["items"] == []
    entry.runtime_data.inventory.add(
        {**ITEM, "unit": "portion", "expiry": None, "barcode": None}
    )
    assert len((await client.receive_json())["event"]["items"]) == 1
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert len((await client.receive_json())["event"]["items"]) == 1


async def test_saved(hass, entry, call, hass_storage):
    await call("item/add", **ITEM)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert len(hass_storage[STORAGE_KEY]["data"]["items"]) == 1
    assert (await call("item/add", **ITEM))["error"]["code"] == "not_loaded"


async def test_settings_need_admin(hass, entry, call, hass_ws_client, hass_read_only_access_token):
    change = {"compartment_id": "fridge", "name": "Boven", "capacity": 9}
    assert (await call("compartment/update", **change))["success"]
    assert (await snapshot(hass, entry))["compartments"][3]["capacity"] == 9
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": "freezer_map/compartment/update", **change})
    assert (await client.receive_json())["error"]["code"] == "unauthorized"


async def test_lookup_caches_and_prefers_own_name(call, aioclient_mock):
    aioclient_mock.get(
        OFF,
        json={
            "product": {
                "product_name_nl": "Hazelnootpasta",
                "brands": "Nutella, Ferrero",
                "product_quantity": "400",
            }
        },
    )
    for _ in range(2):
        result = (await call("lookup", barcode=EAN))["result"]
        assert result["title"] == "Hazelnootpasta (Nutella)"
        assert result["size"] == "medium"
    assert aioclient_mock.call_count == 1
    await call("item/add", **{**ITEM, "title": "Choco", "size": "small"}, barcode=EAN)
    result = (await call("lookup", barcode=EAN))["result"]
    assert (result["source"], result["title"], result["size"]) == ("user", "Choco", "small")


async def test_lookup_miss_is_cached_for_a_while(hass, entry, call, aioclient_mock):
    aioclient_mock.get(OFF, status=404)
    for _ in range(2):
        assert (await call("lookup", barcode=EAN))["result"]["status"] == "unknown"
    assert aioclient_mock.call_count == 1
    entry.runtime_data.inventory.products[EAN]["fetched"] -= MISS_TTL + 1
    await call("lookup", barcode=EAN)
    assert aioclient_mock.call_count == 2


@pytest.mark.parametrize(
    "reply",
    [
        {"exc": aiohttp.ClientError},
        {"exc": TimeoutError},
        {"status": 429},
        {"text": "<html>"},
        {"json": []},
    ],
)
async def test_lookup_failure_is_not_cached(hass, entry, call, aioclient_mock, reply):
    aioclient_mock.get(OFF, **reply)
    assert (await call("lookup", barcode=EAN))["result"]["status"] == "unavailable"
    assert entry.runtime_data.inventory.products == {}


async def test_store_code_never_leaves_the_house(call, aioclient_mock):
    reply = await call("lookup", barcode="2123456001235")
    assert reply["result"]["status"] == "store_code"
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize(
    ("quantity", "unit", "used"), [(500, "g", 2), (1.5, "kg", 6), (250, "ml", 1), (0.5, "l", 2)]
)
async def test_occupancy_by_weight_ignores_size(hass, entry, call, quantity, unit, used):
    await call("item/add", **{**ITEM, "quantity": quantity, "size": "large"}, unit=unit)
    assert (await snapshot(hass, entry))["compartments"][0]["used"] == used


@pytest.mark.parametrize(
    ("quantity", "unit", "left"),
    [(3, "piece", 2), (500, "g", 400), (1.2, "kg", 0.7), (100, "ml", None), (0.3, "l", None)],
)
async def test_step_depends_on_unit(call, quantity, unit, left):
    item = (await call("item/add", **{**ITEM, "quantity": quantity}, unit=unit))["result"]
    result = (await call("item/adjust", item_id=item["id"], delta=-1))["result"]
    assert result["removed"] is (left is None)
    assert result["item"]["quantity"] == (quantity if left is None else left)


@pytest.mark.parametrize(
    ("quantity", "unit", "code"),
    [
        (1.5, "portion", "invalid_quantity"),
        (0.5, "g", "invalid_quantity"),
        (0.0001, "kg", "invalid_quantity"),
        (1000, "portion", "limit_reached"),
        (1, "cup", "invalid_format"),
    ],
)
async def test_quantity_has_to_suit_unit(call, quantity, unit, code):
    reply = await call("item/add", **{**ITEM, "quantity": quantity}, unit=unit)
    assert reply["error"]["code"] == code


async def test_changing_unit_checks_quantity(call):
    item = (await call("item/add", **{**ITEM, "quantity": 1.5}, unit="kg"))["result"]
    reply = await call("item/update", item_id=item["id"], unit="portion")
    assert reply["error"]["code"] == "invalid_quantity"
    reply = await call("item/update", item_id=item["id"], unit="g", quantity=1500)
    assert (reply["result"]["unit"], reply["result"]["quantity"]) == ("g", 1500)


async def test_take_out_by_weight_asks_the_amount(call):
    await call("item/add", **{**ITEM, "quantity": 400}, unit="g", barcode=EAN)
    result = (await call("take_out", barcode=EAN))["result"]
    assert result["ask_amount"] is True
    assert result["item"]["quantity"] == 400
    item_id = result["item"]["id"]
    result = (await call("item/adjust", item_id=item_id, amount=-150))["result"]
    assert result["item"]["quantity"] == 250
    result = (await call("item/adjust", item_id=item_id, amount=-250))["result"]
    assert result["removed"] is True
    assert (await call("lookup", barcode=EAN))["result"]["unit"] == "g"


async def test_items_from_before_units_become_portions(hass, hass_storage):
    old = {**ITEM, "id": "a", "expiry": None, "barcode": None, "created": 1, "updated": 1}
    hass_storage[STORAGE_KEY] = {
        "version": 1,
        "minor_version": 1,
        "key": STORAGE_KEY,
        "data": {"items": {"a": old}},
    }
    inventory = Inventory(hass)
    await inventory.async_load()
    state = inventory.snapshot()
    assert state["items"][0]["unit"] == "portion"
    assert state["compartments"][0]["used"] == 4
