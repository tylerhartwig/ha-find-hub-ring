"""Constants for Find Hub Ring."""

DOMAIN = "find_hub_ring"

CONF_IRK = "irk"
CONF_LAYOUT = "layout"  # saved by itself, see layout.py
CONF_RING_KEY = "ring_key"
CONF_IDENTITY_KEY = "identity_key"  # only for the battery level
CONF_PAIRED = "paired"

# What the Find Hub app asks for. Chipolo tags play a different, broken-up sound for
# short or quieter rings.
DEFAULT_SECONDS = 60
DEFAULT_VOLUME = 3
VOLUMES = {"default": 0, "low": 1, "medium": 2, "high": 3}
