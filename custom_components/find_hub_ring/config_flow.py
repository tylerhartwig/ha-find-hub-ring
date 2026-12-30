"""Config flow: pick a Private BLE Device and give its ring key."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_NAME
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_IDENTITY_KEY, CONF_IRK, CONF_PAIRED, CONF_RING_KEY, DOMAIN

_KEY = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _read_keys(user_input: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Return the entry data for the keys given, and the errors."""
    ring = user_input.get(CONF_RING_KEY, "").strip().lower()
    identity = user_input.get(CONF_IDENTITY_KEY, "").strip().lower()
    if identity:
        if not re.fullmatch(r"[0-9a-f]{64}", identity):
            return {}, {CONF_IDENTITY_KEY: "invalid_identity_key"}
        made = hashlib.sha256(bytes.fromhex(identity) + b"\x02").digest()[:8].hex()
        if ring and ring != made:
            return {}, {"base": "keys_differ"}
        return {
            CONF_RING_KEY: made,
            CONF_IDENTITY_KEY: identity,
            CONF_PAIRED: int(user_input.get(CONF_PAIRED, 0)),
        }, {}
    if not re.fullmatch(r"[0-9a-f]{16}", ring):
        return {}, {CONF_RING_KEY: "invalid_ring_key"}
    return {CONF_RING_KEY: ring}, {}


_KEYS = {
    vol.Optional(CONF_RING_KEY): _KEY,
    vol.Optional(CONF_IDENTITY_KEY): _KEY,
    vol.Optional(CONF_PAIRED): NumberSelector(NumberSelectorConfig(mode=NumberSelectorMode.BOX)),
}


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
            keys, errors = _read_keys(user_input)
            if keys:
                irk = user_input[CONF_IRK]
                self._async_abort_entries_match({CONF_IRK: irk})
                return self.async_create_entry(
                    title=user_input.get(CONF_NAME) or tags[irk], data={CONF_IRK: irk, **keys}
                )

        schema = vol.Schema(
            {
                vol.Required(CONF_IRK): SelectSelector(
                    SelectSelectorConfig(
                        options=[SelectOptionDict(value=irk, label=title) for irk, title in tags.items()],
                        mode=SelectSelectorMode.DROPDOWN,
                    )
                ),
                **_KEYS,
                vol.Optional(CONF_NAME): str,
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(schema, user_input), errors=errors
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Add the identity key, or change keys after the tag was paired again."""
        errors = {}
        if user_input is not None:
            keys, errors = _read_keys(user_input)
            if keys:
                return self.async_update_reload_and_abort(
                    self._get_reconfigure_entry(), data_updates=keys
                )
        return self.async_show_form(
            step_id="reconfigure", data_schema=vol.Schema(_KEYS), errors=errors
        )
