"""What all entities of a tag share."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity

from . import RingConfigEntry
from .const import DOMAIN


class TagEntity(Entity):
    """An entity of one tag."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: RingConfigEntry, key: str) -> None:
        self.tag = entry.runtime_data
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name=entry.title, model="Find Hub tag"
        )
