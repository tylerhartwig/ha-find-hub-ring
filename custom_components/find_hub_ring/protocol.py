"""The ring command of Google's Find Hub Network accessory spec. No Home Assistant in here.

https://developers.google.com/nearby/fast-pair/specifications/extensions/fmdn
"""

from __future__ import annotations

import hashlib
import hmac

BEACON_ACTIONS = "fe2c1238-8366-4814-8eb0-01de32100bea"
CHALLENGE_LENGTH = 9  # protocol version, then an 8-byte number that works once

_RING = 0x05
_RING_ALL = 0xFF

STARTED = 0
FAILED = 1


def _sign(key: bytes, challenge: bytes, body: bytes) -> bytes:
    return hmac.new(key, challenge[:CHALLENGE_LENGTH] + body, hashlib.sha256).digest()[:8]


def ring_request(key: bytes, challenge: bytes, seconds: float, volume: int = 0) -> bytes:
    """Build the message that rings the tag, or silences it when seconds is 0."""
    data = (
        bytes([_RING_ALL if seconds else 0])
        + round(seconds * 10).to_bytes(2, "big")
        + bytes([volume])
    )
    head = bytes([_RING, 8 + len(data)])
    return head + _sign(key, challenge, head + data) + data


def ring_state(key: bytes, challenge: bytes, reply: bytes) -> int | None:
    """Return the state in the tag's answer, or None if it isn't a genuine ring answer."""
    if len(reply) < 11 or reply[0] != _RING:
        return None
    head, auth, data = reply[:2], reply[2:10], reply[10:]
    if not hmac.compare_digest(auth, _sign(key, challenge, head + data + b"\x01")):
        return None
    return data[0]
