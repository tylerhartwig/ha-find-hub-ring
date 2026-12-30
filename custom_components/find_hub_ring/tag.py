"""Finds a tag by its identity key and rings it through the nearest Bluetooth proxy."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import re

from bleak.backends.device import BLEDevice
from bleak.exc import BleakError
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from bluetooth_data_tools import get_cipher_for_irk, resolve_private_address

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError

from .const import DEFAULT_SECONDS, DEFAULT_VOLUME, DOMAIN
from .layout import Layout, forget, prepare, read_layout
from .protocol import BEACON_ACTIONS, CHALLENGE_LENGTH, FAILED, ring_request, ring_state

_LOGGER = logging.getLogger(__name__)

REPLY_TIMEOUT = 5
EXCHANGE_TIMEOUT = 8  # normally under a second; a dropped link takes 20 to notice
TOTAL_TIMEOUT = 45

# The tag's "unauthenticated" error, as worded by ESPHome proxies, BlueZ and macOS
_REFUSED = re.compile(r"\berror=128\b|\b0x80\b|\bCode=128\b", re.IGNORECASE)


class StaleLayout(Exception):
    """The ring control isn't where it was expected."""


class Tag:
    """One Find Hub tag."""

    def __init__(
        self,
        hass: HomeAssistant,
        name: str,
        irk: str,
        ring_key: str,
        layout: Layout | None = None,
        save_layout: Callable[[Layout], None] = lambda _: None,
    ) -> None:
        self.hass = hass
        self.name = name
        self.seconds: float = DEFAULT_SECONDS
        self.volume = DEFAULT_VOLUME
        self._cipher = get_cipher_for_irk(bytes.fromhex(irk))
        self._key = bytes.fromhex(ring_key)
        self._lock = asyncio.Lock()
        self._layout = layout
        self._save_layout = save_layout

    @callback
    def owns(self, address: str) -> bool:
        """Tell whether an address is one of this tag's."""
        return resolve_private_address(self._cipher, address)

    @callback
    def find(self) -> BLEDevice | None:
        """Return the tag at its current address. Old addresses linger, so take the newest."""
        newest = max(
            (
                info
                for info in bluetooth.async_discovered_service_info(self.hass, connectable=True)
                if self.owns(info.address)
            ),
            key=lambda info: info.time,
            default=None,
        )
        if newest is None:
            return None
        return (
            bluetooth.async_ble_device_from_address(self.hass, newest.address, connectable=True)
            or newest.device
        )

    async def ring(self) -> None:
        """Ring for the chosen time."""
        await self._send(self.seconds, self.volume)

    async def stop(self) -> None:
        """Stop ringing."""
        await self._send(0, 0)

    async def _send(self, seconds: float, volume: int) -> None:
        async with self._lock:
            try:
                async with asyncio.timeout(TOTAL_TIMEOUT):
                    state = await self._connect_and_talk(seconds, volume)
            except (BleakError, TimeoutError) as err:
                _LOGGER.debug("%s: %s", self.name, err, exc_info=True)
                raise self._error("refused" if _REFUSED.search(str(err)) else "no_connection") from err
        if seconds and state == FAILED:
            raise self._error("ring_failed")

    async def _connect_and_talk(self, seconds: float, volume: int) -> int | None:
        """Try the remembered layout first. If that goes wrong, ask the tag for it again."""
        if (device := self.find()) is None:
            raise self._error("not_found")
        if self._layout and prepare(self.hass, device.address, self._layout):
            try:
                return await self._talk(device, seconds, volume, attempts=1)
            except (BleakError, TimeoutError, StaleLayout) as err:
                if _REFUSED.search(str(err)):
                    raise
                _LOGGER.debug("%s: remembered layout didn't work: %r", self.name, err)
                forget(self.hass, device.address)
                device = self.find() or device
                forget(self.hass, device.address)
        try:
            try:
                return await self._talk(device, seconds, volume, attempts=3)
            except (BleakError, TimeoutError) as err:
                if _REFUSED.search(str(err)):
                    raise
                _LOGGER.debug("%s: trying once more: %r", self.name, err)
                device = self.find() or device
                return await self._talk(device, seconds, volume, attempts=2)
        except StaleLayout as err:
            forget(self.hass, device.address)
            raise self._error("not_supported") from err

    async def _talk(self, device: BLEDevice, seconds: float, volume: int, attempts: int) -> int | None:
        client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            self.name,
            max_attempts=attempts,
            # With one attempt, stay on the address the layout was prepared for
            ble_device_callback=(lambda: self.find() or device) if attempts > 1 else (lambda: device),
        )
        try:
            if client.services.get_characteristic(BEACON_ACTIONS) is None:
                raise StaleLayout("no ring control")

            answer: asyncio.Future[int] = self.hass.loop.create_future()
            challenge = b""

            def notified(_sender: object, data: bytearray) -> None:
                state = ring_state(self._key, challenge, bytes(data))
                if state is not None and not answer.done():
                    answer.set_result(state)

            async with asyncio.timeout(EXCHANGE_TIMEOUT):
                # Read before writing anything: it shows whether the handles are right
                challenge = bytes(await client.read_gatt_char(BEACON_ACTIONS))
                if len(challenge) != CHALLENGE_LENGTH:
                    raise StaleLayout(f"unexpected challenge of {len(challenge)} bytes")
                await client.start_notify(BEACON_ACTIONS, notified)
                await client.write_gatt_char(
                    BEACON_ACTIONS, ring_request(self._key, challenge, seconds, volume), response=True
                )
            self._remember(client)
            try:
                async with asyncio.timeout(REPLY_TIMEOUT):
                    return await answer
            except TimeoutError:
                return None  # accepted, but it didn't report back
        finally:
            # The tag keeps ringing by itself, and it is free for the phone again
            try:
                await client.disconnect()
            except (BleakError, TimeoutError) as err:
                _LOGGER.debug("%s: disconnecting: %s", self.name, err)

    @callback
    def _remember(self, client: BleakClientWithServiceCache) -> None:
        layout = read_layout(client.services)
        if layout and layout != self._layout:
            self._layout = layout
            self._save_layout(layout)

    def _error(self, key: str) -> HomeAssistantError:
        return HomeAssistantError(
            translation_domain=DOMAIN, translation_key=key, translation_placeholders={"name": self.name}
        )
