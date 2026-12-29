"""Adding a tag and changing its key."""

from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.find_hub_ring.const import CONF_IRK, CONF_RING_KEY, DOMAIN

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
