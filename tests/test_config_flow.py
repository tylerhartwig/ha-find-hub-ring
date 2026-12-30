"""Adding a tag and changing its key."""

import hashlib

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.find_hub_ring.const import CONF_IDENTITY_KEY, CONF_IRK, CONF_PAIRED, CONF_RING_KEY, DOMAIN

from .conftest import IRK, KEY


async def start(hass):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})


async def test_add(hass, enable_bluetooth, tag):
    MockConfigEntry(domain="private_ble_device", title="Wallet", data={"irk": IRK}).add_to_hass(hass)
    flow = await start(hass)
    assert flow["type"] == "form"
    bad = await hass.config_entries.flow.async_configure(flow["flow_id"], {CONF_IRK: IRK, CONF_RING_KEY: "nope"})
    assert bad["errors"] == {CONF_RING_KEY: "invalid_ring_key"}
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {CONF_IRK: IRK, CONF_RING_KEY: f" {KEY.upper()} "})
    await hass.async_block_till_done()
    assert done["type"] == "create_entry" and done["title"] == "Wallet"
    assert done["data"] == {CONF_IRK: IRK, CONF_RING_KEY: KEY}
    assert (await start(hass))["reason"] == "no_private_ble_device"


async def test_new_ring_key(hass, entry):
    flow = await entry.start_reconfigure_flow(hass)
    done = await hass.config_entries.flow.async_configure(flow["flow_id"], {CONF_RING_KEY: "ff" * 8})
    await hass.async_block_till_done()
    assert done["reason"] == "reconfigure_successful"
    assert entry.data == {CONF_IRK: IRK, CONF_RING_KEY: "ff" * 8}


async def test_add_identity_key(hass, entry):
    async def give(**keys):
        flow = await entry.start_reconfigure_flow(hass)
        done = await hass.config_entries.flow.async_configure(flow["flow_id"], keys)
        await hass.async_block_till_done()
        return done

    identity = bytes(range(32)).hex()
    assert (await give(identity_key="nope"))["errors"] == {CONF_IDENTITY_KEY: "invalid_identity_key"}
    assert (await give(identity_key=identity, ring_key=KEY))["errors"] == {"base": "keys_differ"}
    assert (await give(identity_key=identity, paired=-5))["reason"] == "reconfigure_successful"
    assert entry.data[CONF_IDENTITY_KEY] == identity and entry.data[CONF_PAIRED] == -5
    assert entry.data[CONF_RING_KEY] == hashlib.sha256(bytes.fromhex(identity) + b"\x02").digest()[:8].hex()
    assert hass.states.get("sensor.wallet_battery")
