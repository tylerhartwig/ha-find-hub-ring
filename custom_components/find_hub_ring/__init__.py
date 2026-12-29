"""Find Hub Ring: ring Google Find Hub tags over Bluetooth, without Google."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_IRK, CONF_RING_KEY
from .tag import Tag

PLATFORMS = [Platform.BUTTON, Platform.NUMBER, Platform.SELECT]

type RingConfigEntry = ConfigEntry[Tag]


async def async_setup_entry(hass: HomeAssistant, entry: RingConfigEntry) -> bool:
    """Set up one tag."""
    entry.runtime_data = Tag(hass, entry.title, entry.data[CONF_IRK], entry.data[CONF_RING_KEY])
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: RingConfigEntry) -> bool:
    """Unload one tag."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
