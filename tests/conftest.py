"""A pretend tag that follows the spec, and Home Assistant set up around it."""

from functools import partial
import hashlib
import hmac
from types import SimpleNamespace
from unittest.mock import patch

from bleak.backends.service import BleakGATTServiceCollection
from bleak.exc import BleakError
from bluetooth_data_tools import mac_to_int
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.find_hub_ring.const import CONF_IRK, CONF_RING_KEY, DOMAIN
from custom_components.find_hub_ring.layout import build_services
from custom_components.find_hub_ring.protocol import BEACON_ACTIONS

IRK = "ec0234a357c8ad05341010a60a397d9b"  # with ADDRESS: the Bluetooth spec's sample data
ADDRESS = "70:81:94:0D:FB:AA"
KEY = "0001020304050607"


class FakeTag:
    """The tag's side of the protocol."""

    def __init__(self):
        self.key = bytes.fromhex(KEY)
        self.nonce = 0
        self.rang = []
        self.reply_state = 0
        self.genuine = True
        self.connects = self.disconnects = 0
        self.connect_error = None
        self.layout = {"service": [40, "0000fe2c-0000-1000-8000-00805f9b34fb"], "ring": 59, "notify": 60}
        self.has_ring = True
        self.drops = 0  # connections that break off
        self.asked = 0  # times the tag was asked for its services
        self.cache = {}
        self.attempts = []

    async def connect(self, _cls, device, name, **kwargs):
        assert kwargs["ble_device_callback"]() is device
        if self.connect_error:
            raise self.connect_error
        self.connects += 1
        self.attempts.append(kwargs["max_attempts"])
        number = mac_to_int(device.address)
        if number not in self.cache:
            self.asked += 1
            self.cache[number] = build_services(self.layout) if self.has_ring else BleakGATTServiceCollection()
        self.services = self.cache[number]
        return self

    async def disconnect(self):
        self.disconnects += 1

    # What the proxy library's cache offers
    def set_gatt_services_cache(self, number, services):
        self.cache[number] = services

    def clear_gatt_services_cache(self, number):
        self.cache.pop(number, None)

    async def start_notify(self, _, callback):
        self.notify = callback

    async def read_gatt_char(self, _):
        if self.services.get_characteristic(BEACON_ACTIONS).handle != self.layout["ring"]:
            return bytearray(b"5.10.0")  # some other value
        if self.drops:
            self.drops -= 1
            raise BleakError("Bluetooth GATT Error handle=59 error=133 description=Error")
        self.nonce += 1
        self.challenge = b"\x01" + self.nonce.to_bytes(8, "big")
        return bytearray(self.challenge)

    async def write_gatt_char(self, _, message, response):
        assert response and message[0] == 5 and message[1] == len(message) - 2 == 12
        good = hmac.new(self.key, self.challenge + message[:2] + message[10:], hashlib.sha256).digest()[:8]
        if message[2:10] != good:
            raise BleakError("Bluetooth GATT Error address=70:81 handle=59 error=128 description=Unknown")
        self.rang.append(message[10:])
        head, data = b"\x05\x0c", bytes([self.reply_state, 1]) + message[11:13]
        key = self.key if self.genuine else b"x"
        self.notify(None, bytearray(head + hmac.new(key, self.challenge + head + data + b"\x01", hashlib.sha256).digest()[:8] + data))


def heard(address, time):
    return SimpleNamespace(address=address, time=time, device=SimpleNamespace(address=address), service_data={})


@pytest.fixture(autouse=True)
def _custom(enable_custom_integrations):
    pass


@pytest.fixture
def nearby():
    return [heard("11:22:33:44:55:66", 99), heard(ADDRESS, 5)]


@pytest.fixture
def tag(nearby):
    fake = FakeTag()
    base = "custom_components.find_hub_ring.tag."
    devices = {}
    # As bleak_esphome builds it
    data = SimpleNamespace(bluetooth_device=SimpleNamespace(cache=fake))
    proxy = SimpleNamespace(scanner=SimpleNamespace(connector=SimpleNamespace(client=partial(object, client_data=data))))
    with (
        patch(base + "bluetooth.async_discovered_service_info", lambda hass, connectable: nearby),
        patch(base + "bluetooth.async_ble_device_from_address",
              lambda hass, a, connectable: devices.setdefault(a, SimpleNamespace(address=a))),
        patch(base + "establish_connection", fake.connect),
        patch("custom_components.find_hub_ring.layout.bluetooth.async_scanner_devices_by_address",
              lambda hass, address, connectable: [proxy]),
        patch(base + "REPLY_TIMEOUT", 0.05),
    ):
        yield fake


@pytest.fixture
async def entry(hass, enable_bluetooth, tag):
    entry = MockConfigEntry(domain=DOMAIN, title="Wallet", data={CONF_IRK: IRK, CONF_RING_KEY: KEY})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
