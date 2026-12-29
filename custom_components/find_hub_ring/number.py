"""How long to ring."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberMode, RestoreNumber
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import RingConfigEntry
from .entity import TagEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: RingConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the setting."""
    async_add_entities([RingTime(entry, "ring_time")])


class RingTime(TagEntity, RestoreNumber):
    """Seconds to ring."""

    _attr_device_class = NumberDeviceClass.DURATION
    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = UnitOfTime.SECONDS
    _attr_native_min_value = 1
    _attr_native_max_value = 120
    _attr_native_step = 1

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_number_data()) and last.native_value:
            self.tag.seconds = last.native_value

    @property
    def native_value(self) -> int:
        return round(self.tag.seconds)

    async def async_set_native_value(self, value: float) -> None:
        self.tag.seconds = round(value)
        self.async_write_ha_state()
