"""Remembers where a tag keeps its ring control, so connecting doesn't have to ask.

Asking a tag for its list of services takes 5 to 12 seconds through an ESPHome proxy. The
proxy library keeps the answer, but per proxy and per address, and a tag's address changes
every few minutes. The list itself only changes with the tag's firmware. So the three
handles that matter are saved per tag and put in the cache for its current address.

The cache isn't a public interface. If it changes, nothing is prepared and connecting is
merely as slow as before.
"""

from __future__ import annotations

from functools import partial
import logging
from typing import Any

from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.backends.descriptor import BleakGATTDescriptor
from bleak.backends.service import BleakGATTService, BleakGATTServiceCollection
from bluetooth_data_tools import mac_to_int

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback

from .protocol import BEACON_ACTIONS

_LOGGER = logging.getLogger(__name__)

CCCD = "00002902-0000-1000-8000-00805f9b34fb"
MAX_WRITE = 20

type Layout = dict[str, Any]


def read_layout(services: BleakGATTServiceCollection) -> Layout | None:
    """Return the handles of the ring control, or None if something is missing."""
    char = services.get_characteristic(BEACON_ACTIONS)
    if char is None or (cccd := char.get_descriptor(CCCD)) is None:
        return None
    return {
        "service": [char.service_handle, char.service_uuid],
        "ring": char.handle,
        "notify": cccd.handle,
    }


def build_services(layout: Layout) -> BleakGATTServiceCollection:
    """Build a service list holding just the ring control."""
    services = BleakGATTServiceCollection()
    service = BleakGATTService(None, *layout["service"])
    services.add_service(service)
    char = BleakGATTCharacteristic(
        None, layout["ring"], BEACON_ACTIONS, ["read", "write", "notify"], lambda: MAX_WRITE, service
    )
    services.add_characteristic(char)
    services.add_descriptor(BleakGATTDescriptor(None, layout["notify"], CCCD, char))
    return services


def _caches(hass: HomeAssistant, address: str) -> list[Any]:
    """Return the service cache of every ESPHome proxy that hears the address."""
    caches = []
    for found in bluetooth.async_scanner_devices_by_address(hass, address, connectable=True):
        client = getattr(getattr(found.scanner, "connector", None), "client", None)
        if isinstance(client, partial) and (data := client.keywords.get("client_data")):
            caches.append(data.bluetooth_device.cache)
    return caches


@callback
def prepare(hass: HomeAssistant, address: str, layout: Layout) -> bool:
    """Tell the proxies the tag's layout. Return whether any took it."""
    try:
        number, services = mac_to_int(address), build_services(layout)
        caches = _caches(hass, address)
        for cache in caches:
            cache.set_gatt_services_cache(number, services)
    except Exception:  # noqa: BLE001 - only a shortcut; connecting works without it
        _LOGGER.debug("Could not prepare %s", address, exc_info=True)
        return False
    return bool(caches)


@callback
def forget(hass: HomeAssistant, address: str) -> None:
    """Make the proxies ask the tag again."""
    try:
        for cache in _caches(hass, address):
            cache.clear_gatt_services_cache(mac_to_int(address))
    except Exception:  # noqa: BLE001
        _LOGGER.debug("Could not forget %s", address, exc_info=True)
