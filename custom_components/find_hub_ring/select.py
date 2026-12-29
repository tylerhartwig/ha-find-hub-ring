"""How loud to ring."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import RingConfigEntry
from .const import VOLUMES
from .entity import TagEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: RingConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the setting."""
    async_add_entities([RingVolume(entry, "volume")])


class RingVolume(TagEntity, SelectEntity, RestoreEntity):
    """Ring volume. Tags may ignore it."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(VOLUMES)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) and last.state in VOLUMES:
            self.tag.volume = VOLUMES[last.state]

    @property
    def current_option(self) -> str:
        return next(name for name, level in VOLUMES.items() if level == self.tag.volume)

    async def async_select_option(self, option: str) -> None:
        self.tag.volume = VOLUMES[option]
        self.async_write_ha_state()
