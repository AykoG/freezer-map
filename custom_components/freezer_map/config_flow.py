"""Config flow for Freezer Map."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN


class FreezerMapConfigFlow(ConfigFlow, domain=DOMAIN):
    """Only asks for confirmation; everything else is set in the card."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the only step."""
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title="Freezer Map", data={})
