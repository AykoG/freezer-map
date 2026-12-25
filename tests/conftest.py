"""Fixtures."""

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.freezer_map.const import DOMAIN
from homeassistant.setup import async_setup_component


@pytest.fixture(autouse=True)
def _enable(enable_custom_integrations):
    """Load integrations from custom_components."""


@pytest.fixture
async def entry(hass, aioclient_mock):
    """Set up the integration, after the network mock."""
    assert await async_setup_component(hass, "frontend", {})
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
async def call(hass, entry, hass_ws_client):
    """Return a function that sends one command and returns the reply."""
    client = await hass_ws_client(hass)

    async def _call(command, **data):
        await client.send_json_auto_id({"type": f"freezer_map/{command}", **data})
        return await client.receive_json()

    return _call
