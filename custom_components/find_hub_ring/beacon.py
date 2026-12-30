"""Reads the battery level in a tag's Find Hub broadcast. No Home Assistant in here.

A broadcast is the frame type, a 20-byte identifier and a flags byte. Identifier and flags
are scrambled with r, a number made from the tag's identity key and its clock, which steps
every 1024 seconds. The clock isn't known exactly (it stops while a tag has no battery), so
the right step is found by comparing identifiers.
"""

from __future__ import annotations

from collections.abc import Iterable
import hashlib

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

STEP = 1024
CLOCK_STEPS = 2**32 // STEP
_BATCH = 64

# The secp160r1 curve
_P = 2**160 - 2**31 - 1
_A = _P - 3
_N = 0x0100000000000000000001F4C8F927AED3CA752257
_G = (0x4A96B5688EF573284664698968C38BB913CBFC82, 0x23A628553168947D59DCC912042351377AC5FB32)

BATTERY = {1: "normal", 2: "low", 3: "critical"}  # 0: the tag doesn't say

type _Jacobian = tuple[int, int, int]


def _double(p: _Jacobian) -> _Jacobian:
    x, y, z = p
    if not z:
        return p
    yy = y * y % _P
    s = 4 * x * yy % _P
    zz = z * z % _P
    m = 3 * (x - zz) * (x + zz) % _P
    x3 = (m * m - 2 * s) % _P
    return x3, (m * (s - x3) - 8 * yy * yy) % _P, 2 * y * z % _P


def _add(p: _Jacobian, q: tuple[int, int]) -> _Jacobian:
    """Add a point in plain coordinates."""
    x1, y1, z1 = p
    if not z1:
        return q[0], q[1], 1
    zz = z1 * z1 % _P
    h = (q[0] * zz - x1) % _P
    r = (q[1] * zz * z1 - y1) % _P
    if not h:
        return _double(p) if not r else (1, 1, 0)
    hh = h * h % _P
    hhh = h * hh % _P
    v = x1 * hh % _P
    x3 = (r * r - hhh - 2 * v) % _P
    return x3, (r * (v - x3) - y1 * hhh) % _P, z1 * h % _P


def _plain(points: list[_Jacobian]) -> list[tuple[int, int]]:
    """Convert many points at the cost of one division."""
    acc, products = 1, []
    for _, _, z in points:
        products.append(acc)
        acc = acc * z % _P
    inverse = pow(acc, -1, _P)
    out = []
    for (x, y, z), product in zip(reversed(points), reversed(products), strict=True):
        zi = inverse * product % _P
        inverse = inverse * z % _P
        zi2 = zi * zi % _P
        out.append((x * zi2 % _P, y * zi2 * zi % _P))
    return out[::-1]


_table: list[list[tuple[int, int]]] = []


def _multiples() -> list[list[tuple[int, int]]]:
    """Return i * 256^w * G for each byte value i and byte position w (once: about 20 ms)."""
    if not _table:
        rows, base = [], _G
        for _ in range(21):
            row = [(base[0], base[1], 1)]
            for _ in range(254):
                row.append(_add(row[-1], base))
            plain = _plain(row)
            rows.append(plain)
            base = _plain([_add(row[-1], base)])[0]
        _table.extend(rows)
    return _table


class Beacon:
    """The broadcasts of one tag."""

    def __init__(self, identity_key: bytes) -> None:
        self._cipher = Cipher(algorithms.AES(identity_key), modes.ECB())  # noqa: S305 - the spec's choice

    def _numbers(self, steps: list[int]) -> list[int]:
        blocks = b"".join(
            b"\xff" * 11 + b"\x0a" + (t := (step % CLOCK_STEPS * STEP).to_bytes(4, "big")) + bytes(11) + b"\x0a" + t
            for step in steps
        )
        data = self._cipher.encryptor().update(blocks)
        return [int.from_bytes(data[i : i + 32], "big") % _N for i in range(0, len(data), 32)]

    def _identifiers(self, steps: list[int]) -> list[bytes]:
        table, points = _multiples(), []
        for r in self._numbers(steps):
            point: _Jacobian = (1, 1, 0)
            for w, digit in enumerate(r.to_bytes(21, "little")):
                if digit:
                    point = _add(point, table[w][digit - 1])
            points.append(point)
        return [x.to_bytes(20, "big") for x, _ in _plain(points)]

    def find(self, frame: bytes, steps: Iterable[int]) -> int | None:
        """Return the clock step at which the tag sends this frame."""
        wanted, batch = frame[1:21], []
        for step in steps:
            batch.append(step)
            if len(batch) == _BATCH:
                if (found := self._match(wanted, batch)) is not None:
                    return found
                batch = []
        return self._match(wanted, batch) if batch else None

    def _match(self, wanted: bytes, batch: list[int]) -> int | None:
        identifiers = self._identifiers(batch)
        return batch[identifiers.index(wanted)] if wanted in identifiers else None

    def battery(self, frame: bytes, step: int) -> str | None:
        """Return the battery level in a frame sent at this step."""
        r = self._numbers([step])[0].to_bytes(21, "big")[-20:]
        flags = frame[21] ^ hashlib.sha256(r).digest()[-1]
        # The upper five bits are always zero; anything else was misread
        return None if flags >> 3 else BATTERY.get(flags >> 1 & 3)


def is_frame(data: bytes) -> bool:
    """Tell whether service data is a Find Hub frame with a flags byte."""
    return len(data) == 22 and data[0] in (0x40, 0x41)


def nearby(step: int, reach: int) -> Iterable[int]:
    """Steps around one, closest first."""
    yield step
    for i in range(1, reach + 1):
        yield step - i
        yield step + i
