"""Battery level, from the tag's broadcasts. Never connects to the tag."""

from __future__ import annotations

import asyncio
import logging
import time

from homeassistant.components import bluetooth
from homeassistant.components.sensor import RestoreSensor, SensorDeviceClass
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import ExtraStoredData, RestoredExtraData

from . import RingConfigEntry
from .beacon import BATTERY, STEP, Beacon, is_frame, nearby
from .const import CONF_IDENTITY_KEY, CONF_PAIRED
from .entity import TagEntity

_LOGGER = logging.getLogger(__name__)

SERVICE = "0000feaa-0000-1000-8000-00805f9b34fb"
NEAR = 3  # steps of ordinary clock drift
FAR = 2 * 365 * 86400 // STEP  # a clock can lag by the time spent without a battery
SEARCH_EVERY = 6 * 3600


async def async_setup_entry(
    hass: HomeAssistant, entry: RingConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the sensor if the identity key is known."""
    if key := entry.data.get(CONF_IDENTITY_KEY):
        async_add_entities([BatterySensor(entry, Beacon(bytes.fromhex(key)))])


class BatterySensor(TagEntity, RestoreSensor):
    """Battery level: normal, low or critical."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_options = list(BATTERY.values())

    def __init__(self, entry: RingConfigEntry, beacon: Beacon) -> None:
        super().__init__(entry, "battery")
        self._entry = entry
        self._beacon = beacon
        self._paired = entry.data.get(CONF_PAIRED, 0)
        self._lag = 0  # steps the tag's clock is behind
        self._last = b""
        self._next_search = 0.0
        self._busy = asyncio.Lock()

    async def async_added_to_hass(self) -> None:
        """Restore the last level and listen."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_sensor_data()) and last.native_value in self._attr_options:
            self._attr_native_value = last.native_value
        if extra := await self.async_get_last_extra_data():
            self._lag = extra.as_dict().get("lag", 0)
        self.async_on_remove(
            bluetooth.async_register_callback(
                self.hass,
                self._heard,
                bluetooth.BluetoothCallbackMatcher(service_data_uuid=SERVICE, connectable=False),
                bluetooth.BluetoothScanningMode.PASSIVE,
            )
        )
        for info in bluetooth.async_discovered_service_info(self.hass, connectable=False):
            self._heard(info, None)

    @property
    def extra_restore_state_data(self) -> ExtraStoredData:
        """Keep the clock's lag, so a restart doesn't need a search."""
        return RestoredExtraData({**super().extra_restore_state_data.as_dict(), "lag": self._lag})

    @callback
    def _heard(self, info: bluetooth.BluetoothServiceInfoBleak, _change: object) -> None:
        frame = info.service_data.get(SERVICE, b"")
        if is_frame(frame) and frame != self._last and not self._busy.locked() and self.tag.owns(info.address):
            # Lingering addresses report old frames
            sent = time.time() - (time.monotonic() - info.time)
            self._entry.async_create_background_task(
                self.hass, self._read(bytes(frame), sent), f"{self.tag.name} battery"
            )

    async def _read(self, frame: bytes, sent: float) -> None:
        async with self._busy:
            expected = int(sent - self._paired) % 2**32 // STEP
            step = await self.hass.async_add_executor_job(
                self._beacon.find, frame, nearby(expected - self._lag, NEAR)
            )
            if step is None:
                if time.monotonic() < self._next_search:
                    return
                self._next_search = time.monotonic() + SEARCH_EVERY
                step = await self._search(frame, expected)
                if step is None:
                    _LOGGER.warning(
                        "Can't read the battery of %s. If it was paired again, it needs new keys", self.tag.name
                    )
                    return
            self._next_search = 0
            self._lag = expected - step
            self._last = frame
            if (level := self._beacon.battery(frame, step)) and level != self._attr_native_value:
                self._attr_native_value = level
            self.async_write_ha_state()

    async def _search(self, frame: bytes, expected: int) -> int | None:
        """Look for the clock further back, in short pieces so Home Assistant isn't held up."""
        for start in range(-NEAR, FAR, 256):
            steps = range(expected - start, expected - start - 256, -1)
            step = await self.hass.async_add_executor_job(self._beacon.find, frame, steps)
            if step is not None:
                return step
            await asyncio.sleep(0.05)
        return None
