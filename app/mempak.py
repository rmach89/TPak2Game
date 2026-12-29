# SPDX-License-Identifier: GPL-2.0-or-later
"""What's on an N64 Memory Pak (Nintendo's name: Controller Pak): 32 KB with up to 16 saves, which it calls notes."""
import os

SIZE = 0x8000
PAGE = 256
DEXDRIVE, DEXDRIVE_SKIP = b"123-456-STD", 0x1040          # the start of a .n64 file, and where the pak begins in it
ENDINGS = (".mpk", ".n64", ".pak")
_SIGNS = dict(zip(range(0x34, 0x42), "!\"#'*+,-./:=?@"))


def _letter(c):
    return (" " if c == 0x0F else chr(c - 0x10 + 48) if 0x10 <= c <= 0x19 else chr(c - 0x1A + 65) if 0x1A <= c <= 0x33
            else _SIGNS.get(c, "" if c == 0 else "?"))    # "?" for Japanese letters, which the app's font doesn't have


def _index(data):
    """The list of which page follows which. It's on the pak twice, each with a checksum."""
    for page in (1, 2):
        t = data[page * PAGE:(page + 1) * PAGE]
        if t[1] in (sum(t[10:]) & 0xFF, sum(t[11::2]) & 0xFF) and any(t[10:]):
            return t
    return None


def formatted(data):
    return len(data) == SIZE and _index(data) is not None


def notes(data):
    """The saves on it: [{"code": the game's 4-letter code, "name", "pages"}]"""
    index, found = _index(data) if len(data) == SIZE else None, []
    for at in range(0x300, 0x500, 32) if index else ():
        n = data[at:at + 32]
        page, pages = int.from_bytes(n[6:8], "big"), 0
        if not any(n[:4]) or not 5 <= page < 128:
            continue
        seen = set()
        while 5 <= page < 128 and page not in seen:
            seen.add(page)
            page = int.from_bytes(index[page * 2:page * 2 + 2], "big")
        pages = len(seen)
        name, ending = ("".join(map(_letter, part)).strip() for part in (n[16:32], n[12:16]))
        found.append({"code": n[:4].decode("latin-1"), "name": f"{name}.{ending}" if ending else name, "pages": pages})
    return found


def read_file(data):
    """The pak in a file's content, or None. Emulators keep four paks in one file: the first with saves counts."""
    if data.startswith(DEXDRIVE):
        data = data[DEXDRIVE_SKIP:]
    paks = [bytes(data[i:i + SIZE]) for i in range(0, len(data) - SIZE + 1, SIZE)] if len(data) in (SIZE, SIZE * 4) else []
    good = [p for p in paks if formatted(p)]
    return next((p for p in good if notes(p)), good[0] if good else None)


def blank():
    """An empty, formatted pak, the way the emulator makes one."""
    data = bytearray(SIZE)
    id_block = bytearray(b"\xff" * 4 + os.urandom(20) + b"\0\1\1\0" + bytes(4))
    total = sum(int.from_bytes(id_block[i:i + 2], "big") for i in range(0, 28, 2)) & 0xFFFF
    id_block[28:32] = total.to_bytes(2, "big") + (0xFFF2 - total & 0xFFFF).to_bytes(2, "big")
    for at in (0x20, 0x60, 0x80, 0xC0):
        data[at:at + 32] = id_block
    index = bytearray(10) + b"\0\3" * 123
    index[1] = sum(index[10:]) & 0xFF
    data[PAGE:PAGE * 3] = index * 2
    return bytes(data)
