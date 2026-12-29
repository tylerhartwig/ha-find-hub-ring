"""Config flow: pick a Private BLE Device and give its ring key."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_NAME
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_IRK, CONF_RING_KEY, DOMAIN

_KEY = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _ring_key(text: str) -> str | None:
    text = text.strip().lower()
    return text if re.fullmatch(r"[0-9a-f]{16}", text) else None


class RingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a tag, or give it a new ring key."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add a tag."""
        used = {e.data[CONF_IRK] for e in self._async_current_entries()}
        tags = {
            e.data["irk"]: e.title
            for e in self.hass.config_entries.async_entries("private_ble_device")
            if e.data.get("irk") and e.data["irk"] not in used
        }
        if not tags:
            return self.async_abort(reason="no_private_ble_device")

        errors = {}
        if user_input is not None:
            if key := _ring_key(user_input[CONF_RING_KEY]):
                irk = user_input[CONF_IRK]
                self._async_abort_entries_match({CONF_IRK: irk})
                return self.async_create_entry(
                    title=user_input.get(CONF_NAME) or tags[irk], data={CONF_IRK: irk, CONF_RING_KEY: key}
                )
            errors[CONF_RING_KEY] = "invalid_ring_key"

        schema = vol.Schema(
            {
                vol.Required(CONF_IRK): SelectSelector(
                    SelectSelectorConfig(
                        options=[SelectOptionDict(value=irk, label=title) for irk, title in tags.items()],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(CONF_RING_KEY): _KEY,
                vol.Optional(CONF_NAME): str,
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input), errors=errors
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the ring key after the tag was paired again."""
        errors = {}
        if user_input is not None:
            if key := _ring_key(user_input[CONF_RING_KEY]):
                return self.async_update_reload_and_abort(
                    self._get_reconfigure_entry(), data_updates={CONF_RING_KEY: key}
                )
            errors[CONF_RING_KEY] = "invalid_ring_key"
        return self.async_show_form(
            step_id="reconfigure", data_schema=vol.Schema({vol.Required(CONF_RING_KEY): _KEY}), errors=errors
        )
