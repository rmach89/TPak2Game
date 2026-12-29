# SPDX-License-Identifier: GPL-2.0-or-later
"""Photos in a Game Boy Camera's save: up to 30, each 128 by 112 dots in four shades."""
import struct
import zlib

SIZE, WIDE, HIGH = 0x20000, 128, 112
ORDER, FIRST, STEP = 0x11B2, 0x2000, 0x1000
SHADES = (255, 170, 85, 0)


def is_save(data):
    return len(data) >= SIZE


def _photo(tiles):
    """One byte of grey per dot."""
    out = bytearray(WIDE * HIGH)
    for t in range(16 * 14):
        left, top = t % 16 * 8, t // 16 * 8
        for y in range(8):
            low, high = tiles[t * 16 + y * 2], tiles[t * 16 + y * 2 + 1]
            for x in range(8):
                out[(top + y) * WIDE + left + x] = SHADES[(low >> 7 - x & 1) | (high >> 7 - x & 1) << 1]
    return bytes(out)


def photos(data):
    """[(number, grey dots)] in the order the camera shows them. Deleted ones are left out."""
    if not is_save(data):
        return []
    order = data[ORDER:ORDER + 30]
    used = sorted((n, i) for i, n in enumerate(order) if n < 30)
    if len({n for n, _ in used}) != len(used):            # not a list the camera could have made
        used = [(i, i) for i in range(30)]
    found = []
    for n, i in used:
        tiles = data[FIRST + i * STEP:FIRST + i * STEP + WIDE * HIGH // 4]
        if len(set(tiles)) > 1:
            found.append((n + 1, _photo(tiles)))
    return found


def png(dots, scale=4):
    """A PNG picture, enlarged without blurring."""
    rows = b"".join((b"\0" + b"".join(bytes([v]) * scale for v in dots[y * WIDE:(y + 1) * WIDE])) * scale for y in range(HIGH))
    chunk = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", WIDE * scale, HIGH * scale, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))
