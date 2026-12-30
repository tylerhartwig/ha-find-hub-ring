"""Battery level, against an independent implementation of the curve."""

import hashlib
import time
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
import ecdsa
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.find_hub_ring.beacon import CLOCK_STEPS, Beacon, nearby
from custom_components.find_hub_ring.const import CONF_IDENTITY_KEY, CONF_IRK, CONF_PAIRED, CONF_RING_KEY, DOMAIN
from custom_components.find_hub_ring.sensor import SERVICE

from .conftest import ADDRESS, IRK

IDENTITY = bytes(range(32))
RING = hashlib.sha256(IDENTITY + b"\x02").digest()[:8].hex()
SENSOR = "sensor.wallet_battery"


def frame(clock, level, key=IDENTITY):
    """What a tag sends, written from the spec with the ecdsa package."""
    t = (clock & ~1023 & 0xFFFFFFFF).to_bytes(4, "big")
    block = b"\xff" * 11 + b"\x0a" + t + bytes(11) + b"\x0a" + t
    r = int.from_bytes(Cipher(algorithms.AES(key), modes.ECB()).encryptor().update(block), "big") % ecdsa.SECP160r1.order
    x = (ecdsa.SECP160r1.generator * r).x().to_bytes(20, "big")
    return b"\x40" + x + bytes([level << 1 ^ hashlib.sha256(r.to_bytes(21, "big")[-20:]).digest()[-1]])


def test_every_level_and_clock():
    beacon = Beacon(IDENTITY)
    for clock in (0, 1023, 5_000_000, 2_449_000_000, 2**32 - 1):
        for level, name in {0: None, 1: "normal", 2: "low", 3: "critical"}.items():
            data = frame(clock, level)
            step = beacon.find(data, nearby(clock // 1024 + 2, 3))
            assert step % CLOCK_STEPS == clock // 1024
            assert beacon.battery(data, step) == name


def test_other_tags_do_not_match():
    assert Beacon(IDENTITY).find(frame(5000, 1, bytes(32)), nearby(4, 100)) is None


def test_search_is_fast_enough():
    start = time.perf_counter()
    assert Beacon(IDENTITY).find(bytes(22), range(2000)) is None
    assert time.perf_counter() - start < 5


@pytest.fixture
async def listening(hass, enable_bluetooth, tag, nearby):
    nearby.clear()
    paired = int(time.time()) - 10_000_000
    callbacks = []
    base = "custom_components.find_hub_ring.sensor.bluetooth."
    with patch(base + "async_register_callback", lambda h, cb, *_: callbacks.append(cb) or (lambda: None)):
        entry = MockConfigEntry(domain=DOMAIN, title="Wallet", data={
            CONF_IRK: IRK, CONF_RING_KEY: RING, CONF_IDENTITY_KEY: IDENTITY.hex(), CONF_PAIRED: paired})
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        async def hear(data, address=ADDRESS):
            info = SimpleNamespace(address=address, service_data={SERVICE: data}, time=time.monotonic())
            callbacks[0](info, None)
            await hass.async_block_till_done(wait_background_tasks=True)
            return hass.states.get(SENSOR).state

        yield hear


async def test_sensor(hass, listening):
    assert hass.states.get(SENSOR).state == "unknown"
    assert await listening(frame(10_000_000, 1)) == "normal"
    assert await listening(frame(10_001_024, 2), address="11:22:33:44:55:66") == "normal"  # not ours
    assert await listening(frame(10_001_024, 2)) == "low"
    assert await listening(b"\x40" + bytes(21)) == "low"  # unreadable: keep the last level


async def test_clock_stopped_without_battery(hass, listening):
    assert await listening(frame(10_000_000 - 30 * 86400, 1)) == "normal"
    # The lag is remembered: no second search
    with patch("custom_components.find_hub_ring.sensor.BatterySensor._search", side_effect=AssertionError):
        assert await listening(frame(10_001_024 - 30 * 86400, 3)) == "critical"


async def test_no_sensor_without_identity_key(hass, entry):
    assert hass.states.get(SENSOR) is None
