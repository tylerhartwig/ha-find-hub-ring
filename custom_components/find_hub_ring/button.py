"""Ring and stop buttons."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RingConfigEntry
from .entity import TagEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: RingConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the buttons."""
    async_add_entities([RingButton(entry, "ring"), StopButton(entry, "stop")])


class RingButton(TagEntity, ButtonEntity):
    """Rings the tag."""

    async def async_press(self) -> None:
        await self.tag.ring()


class StopButton(TagEntity, ButtonEntity):
    """Silences the tag."""

    async def async_press(self) -> None:
        await self.tag.stop()
