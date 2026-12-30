"""Ringing, end to end from the buttons."""

import json
from pathlib import Path

from bleak.exc import BleakError
from bluetooth_data_tools import get_cipher_for_irk
import pytest

from custom_components.find_hub_ring import protocol
from custom_components.find_hub_ring.tag import Tag
from homeassistant.exceptions import HomeAssistantError

from .conftest import ADDRESS, IRK, KEY, heard


async def press(hass, entity="button.wallet_ring"):
    await hass.services.async_call("button", "press", {"entity_id": entity}, blocking=True)


async def fails(hass, reason):
    with pytest.raises(HomeAssistantError) as err:
        await press(hass)
    assert err.value.translation_key == reason


async def test_ring_and_stop(hass, entry, tag):
    await press(hass)
    await press(hass, "button.wallet_stop_ringing")
    assert tag.rang == [b"\xff\x02\x58\x03", b"\x00\x00\x00\x00"]  # as recorded from the Find Hub app
    assert tag.connects == tag.disconnects == 2


async def test_settings(hass, entry, tag):
    await hass.services.async_call("number", "set_value", {"entity_id": "number.wallet_ring_time", "value": 30}, blocking=True)
    await hass.services.async_call("select", "select_option", {"entity_id": "select.wallet_ring_volume", "option": "low"}, blocking=True)
    assert hass.states.get("number.wallet_ring_time").state == "30"
    await press(hass)
    assert tag.rang == [b"\xff" + (300).to_bytes(2, "big") + b"\x01"]


async def test_newest_address_wins(hass, tag, nearby):
    # Two addresses of the same tag: build a second one from the same key
    prand = bytes.fromhex("400001")
    block = get_cipher_for_irk(bytes.fromhex(IRK)).encryptor().update(bytes(13) + prand)
    newer = ":".join(f"{b:02X}" for b in prand + block[13:16])
    nearby.append(heard(newer, 50))
    ring = Tag(hass, "Wallet", IRK, KEY)
    assert ring.find().address == newer
    nearby.append(heard(ADDRESS, 60))
    assert ring.find().address == ADDRESS


async def test_out_of_range(hass, entry, tag, nearby):
    nearby.clear()
    await fails(hass, "not_found")


async def test_wrong_key(hass, entry, tag):
    tag.key = b"something"
    await fails(hass, "refused")
    assert tag.disconnects == 1


@pytest.mark.parametrize("error", [BleakError("no slots, handle 0x8012"), TimeoutError()])
async def test_no_connection(hass, entry, tag, error):
    tag.connect_error = error
    await fails(hass, "no_connection")


async def test_no_ring_support(hass, entry, tag):
    tag.has_ring = False
    await fails(hass, "not_supported")
    assert not tag.cache and tag.disconnects == 1  # asks again next time


def rotate(nearby, prand):
    """The tag moves to a new address."""
    block = get_cipher_for_irk(bytes.fromhex(IRK)).encryptor().update(bytes(13) + bytes.fromhex(prand))
    nearby.append(heard(":".join(f"{b:02X}" for b in bytes.fromhex(prand) + block[13:16]), 1000 + int(prand, 16)))


async def test_asks_for_services_only_once(hass, entry, tag, nearby):
    for prand in ("400001", "400002", "400003"):
        rotate(nearby, prand)
        await press(hass)
    assert tag.asked == 1 and tag.connects == len(tag.rang) == 3
    assert entry.data["layout"] == tag.layout  # kept over a restart


async def test_firmware_update_moves_the_control(hass, entry, tag, nearby):
    await press(hass)
    tag.layout = {**tag.layout, "ring": 71, "notify": 72}
    rotate(nearby, "400001")
    await press(hass)
    assert tag.asked == 2 and len(tag.rang) == 2 and entry.data["layout"]["ring"] == 71
    assert tag.connects == tag.disconnects == 3
    rotate(nearby, "400002")
    await press(hass)
    assert tag.asked == 2


async def test_wrong_key_is_not_retried(hass, entry, tag, nearby):
    await press(hass)
    tag.key = b"something"
    await fails(hass, "refused")
    assert tag.connects == 2


async def test_dropped_link_is_retried(hass, entry, tag):
    tag.drops = 1
    await press(hass)
    assert len(tag.rang) == 1 and tag.connects == tag.disconnects == 2
    tag.drops = 9
    await fails(hass, "no_connection")


async def test_works_if_the_cache_changes(hass, entry, tag, nearby, monkeypatch):
    await press(hass)
    monkeypatch.setattr("custom_components.find_hub_ring.layout._caches", lambda *_: [object()])
    rotate(nearby, "400001")
    await press(hass)
    assert tag.asked == len(tag.rang) == 2


async def test_tag_cannot_ring(hass, entry, tag):
    tag.reply_state = protocol.FAILED
    await fails(hass, "ring_failed")


async def test_forged_answer_is_ignored(hass, entry, tag):
    tag.genuine, tag.reply_state = False, protocol.FAILED
    await press(hass)  # the write was accepted, so no error
    assert tag.rang


async def test_unload(hass, entry):
    assert await hass.config_entries.async_unload(entry.entry_id)


def test_texts_match():
    base = Path(__file__).parent.parent / "custom_components/find_hub_ring"
    assert json.loads((base / "strings.json").read_text()) == json.loads((base / "translations/en.json").read_text())


async def test_settings_survive_a_restart(hass, enable_bluetooth, tag):
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import MockConfigEntry, mock_restore_cache_with_extra_data

    mock_restore_cache_with_extra_data(hass, [
        (State("number.wallet_ring_time", "42"), {"native_value": 42, "native_min_value": 1, "native_max_value": 120,
                                                  "native_step": 1, "native_unit_of_measurement": "s"}),
        (State("select.wallet_ring_volume", "low"), {}),
    ])
    entry = MockConfigEntry(domain="find_hub_ring", title="Wallet", data={"irk": IRK, "ring_key": KEY})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await press(hass)
    assert tag.rang == [b"\xff" + (420).to_bytes(2, "big") + b"\x01"]
