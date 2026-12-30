# Find Hub Ring

Home Assistant integration that rings Google Find Hub tags (tested with Chipolo) over Bluetooth, through
your ESPHome proxies. No Google login in Home Assistant, nothing leaves the house.

Each tag gets **Ring** and **Stop ringing** buttons, and settings for ring time and volume.
The defaults, 60 seconds and high, are what the Find Hub app sends. Chipolo tags play a different, broken-up
sound for shorter or quieter rings.

## What you need
- A Bluetooth proxy in reach that allows active connections.
- The tag set up as a [Private BLE Device](https://www.home-assistant.io/integrations/private_ble_device/) (its IRK).
- The tag's **ring key**: the first 8 bytes of `SHA256(identity key + 0x02)`. The identity key can be read once
  with [GoogleFindMyTools](https://github.com/leonboe1/GoogleFindMyTools).

**Battery:** give the tag's identity key too, and you get a sensor saying normal, low or critical. Tags broadcast
this, so it costs them nothing. The identity key can also recognize the tag and decrypt its location reports, so
keep it private; ringing works without it.

Resetting a tag or pairing it again gives it a new ring key: use **Reconfigure** on the tag.

A ring key can only ring its tag. Still, don't publish it.

## How it works
Addresses rotate, so the integration uses the IRK to find the tag's newest one. It connects, reads a one-time number,
and sends a ring command signed with the ring key, as described in Google's
[accessory spec](https://developers.google.com/nearby/fast-pair/specifications/extensions/fmdn). It then disconnects;
the tag keeps ringing by itself.

The first ring of a new tag takes 5 to 12 seconds, because the proxy has to ask it for its list of services. The
integration remembers the answer, so later rings skip that. After a firmware update it asks again by itself.

## Tests
    uv venv .venv --python 3.14 && uv pip install -p .venv -r requirements_test.txt
    .venv/bin/python -m pytest

Not affiliated with Google or Chipolo.
