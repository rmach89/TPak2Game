# SPDX-License-Identifier: GPL-2.0-or-later
"""Moves single Pokemon between Game Boy saves: Red, Blue, Yellow, Gold, Silver and Crystal.

Works on the bytes of two saves in memory and knows nothing about files. Everything is checked
before a byte changes. Japanese and Korean games keep their saves differently and are refused.
"""
import math

from pokedata import GEN1, GEN1_ORDER, GEN2, NAMES

NAME = 11                       # bytes in a trainer's or Pokemon's name
END, EGG = 0x50, 0xFD
STRUGGLE = 165                  # the last move that Red, Blue and Yellow know
MAIL = {0x9E, *range(0xB5, 0xBE)}
EVERSTONE = 0x70
TRADE_EVOLUTIONS = {64: 65, 67: 68, 75: 76, 93: 94}
ITEM_EVOLUTIONS = {(61, 0x52): 186, (79, 0x52): 199, (95, 0x8F): 208, (117, 0x97): 230, (123, 0x8F): 212, (137, 0xAC): 233}
# In Gold, Silver and Crystal the old catch rate turns into a held item. These would be no real item.
CATCH_RATE_ITEMS = {0x19: 0x92, 0x2D: 0x53, 0x32: 0xAE, **dict.fromkeys((0x5A, 0x64, 0x78, 0x87, 0xBE, 0xC3, 0xDC, 0xFA, 0xFF), 0xAD)}
LETTERS = {0x7F: " ", 0x9A: "(", 0x9B: ")", 0x9C: ":", 0x9D: ";", 0x9E: "[", 0x9F: "]", 0xC0: "Ä", 0xC1: "Ö", 0xC2: "Ü", 0xC3: "ä",
           0xC4: "ö", 0xC5: "ü", 0xE0: "'", 0xE1: "PK", 0xE2: "MN", 0xE3: "-", 0xE6: "?", 0xE7: "!", 0xE8: ".", 0xEF: "♂", 0xF1: "×",
           0xF2: ".", 0xF3: "/", 0xF4: ",", 0xF5: "♀",
           **{0x80 + i: chr(65 + i) for i in range(26)}, **{0xA0 + i: chr(97 + i) for i in range(26)}, **{0xF6 + i: str(i) for i in range(10)}}
CODES = {c: b for b, c in LETTERS.items() if len(c) == 1}

# where things are, per game
RBY = {"gen": 1, "sum": (0x2598, 0x3523, 0x3523), "trainer": 0x2598, "party": 0x2F2C, "current": 0x284C, "open_box": 0x30C0,
       "boxes": [0x4000 + i * 0x462 for i in range(6)] + [0x6000 + i * 0x462 for i in range(6)], "caught": 0x25A3, "seen": 0x25B6, "badges": (0x2602, 1), "hours": (0x2CED, 1), "minutes": 0x2CEF}
GS = {"gen": 2, "sum": (0x2009, 0x2D69, 0x2D69), "trainer": 0x200B, "party": 0x288A, "current": 0x2724, "open_box": 0x2D6C,
      "boxes": [0x4000 + i * 0x450 for i in range(7)] + [0x6000 + i * 0x450 for i in range(7)], "caught": 0x2A4C, "seen": 0x2A6C, "badges": (0x23E4, 2), "hours": (0x2053, 2), "minutes": 0x2055,
      # the game's second copy of the save, which it renews itself each time it loads: (from, to, bytes)
      "copies": ((0x2000, 0x7E30, 9), (0x2009, 0x15C7, 0x226), (0x222F, 0x3D96, 0x1AA), (0x23D9, 0x0C6B, 0x47D), (0x2856, 0x7E39, 0x34),
                 (0x288A, 0x10E8, 0x4DF), (0x2D69, 0x7E6D, 3))}
CRYSTAL = {**GS, "sum": (0x2009, 0x2B83, 0x2D0D), "party": 0x2865, "current": 0x2700, "open_box": 0x2D10, "caught": 0x2A27, "seen": 0x2A47,
           "badges": (0x23E5, 2), "hours": (0x2052, 2), "minutes": 0x2054,
           "copies": ((0x2000, 0x1200, 0xB83), (0x2D0D, 0x1F0D, 3))}
GAMES = {"POKEMON RED": RBY, "POKEMON BLUE": RBY, "POKEMON YEL": RBY, "POKEMON_GLD": GS, "POKEMON_SLV": GS, "PM_CRYSTAL": CRYSTAL}
VERSIONS = {"POKEMON RED": "Red", "POKEMON BLUE": "Blue", "POKEMON YEL": "Yellow", "POKEMON_GLD": "Gold", "POKEMON_SLV": "Silver", "PM_CRYSTAL": "Crystal"}
SIZES = {(1, "party"): 44, (1, "box"): 33, (2, "party"): 48, (2, "box"): 32}


class CantMove(Exception):
    """Why this move isn't possible, in plain words."""


def layout(title, japan):
    """Where a game keeps things, from the title in its ROM. None for a game this can't handle."""
    if japan or title.endswith("K") and title.startswith(("POKEMON_", "PM_")) and len(title) == 15:   # the last letter is the language
        return None
    return next((where for name, where in GAMES.items() if title.startswith(name)), None)


def version(title, japan):
    """Which game it is, such as "Red". None for one this can't handle."""
    return next((v for name, v in VERSIONS.items() if title.startswith(name)), None) if layout(title, japan) else None


def kind(species):
    return NAMES[species].title().replace("'D", "'d").replace("♀", " F").replace("♂", " M").replace("Mr.M", "Mr. M").replace("Ho-oh", "Ho-Oh")


def decode(raw):
    out = ""
    for b in raw:
        if b == END:
            break
        out += LETTERS.get(b, "?")
    return out


def stat(base, dv, exp, level, hp=False):
    root = min(255, math.isqrt(exp - 1) + 1 if exp else 0)          # rounded up, like the games do
    return ((base + dv) * 2 + root // 4) * level // 100 + (level + 10 if hp else 5)


class Mon:
    """One Pokemon: its box data, the names stored beside it, and what only the party keeps."""

    def __init__(self, gen, listed, data, trainer, nick, party):
        self.gen, self.listed, self.data, self.trainer, self.nick, self.party = gen, listed, data, trainer, nick, party
        size = SIZES[gen, "box"]
        self.box, self.extra = bytearray(data[:size]), bytes(data[size:])
        first = data[0]
        self.egg = gen == 2 and listed == EGG
        self.species = first if gen == 2 else GEN1_ORDER[first - 1] if 1 <= first <= len(GEN1_ORDER) else 0
        if self.species not in range(1, 252) or not self.egg and listed != first:
            self.species = 0                                          # a glitch Pokemon: shown, never touched
        self.level = data[0x1F] if gen == 2 else data[33] if party else data[3]
        if not 1 <= self.level <= 100:
            self.species = 0

    @property
    def name(self):
        return "Egg" if self.egg else decode(self.nick).replace("♀", " F").replace("♂", " M") or "?"

    @property
    def kind(self):
        return kind(self.species) if self.species else "Unknown"

    @property
    def item(self):
        return self.box[1] if self.gen == 2 else 0

    @property
    def awake(self):
        """Fit to be the last one in a party."""
        at = 0x22 - 32 if self.gen == 2 else None
        hp = self.extra[at:at + 2] if self.gen == 2 else self.box[1:3]
        return not self.egg and any(hp)

    def stats(self, base):
        exp = 0x0B if self.gen == 2 else 0x11
        dv = 0x15 if self.gen == 2 else 0x1B
        a, d, s, c = self.box[dv] >> 4, self.box[dv] & 15, self.box[dv + 1] >> 4, self.box[dv + 1] & 15
        h = (a & 1) << 3 | (d & 1) << 2 | (s & 1) << 1 | c & 1
        dvs = (h, a, d, s, c, c)
        return [stat(b, dvs[i], int.from_bytes(self.box[exp + 2 * min(i, 4):][:2], "big"), self.level, i == 0) for i, b in enumerate(base)]

    def evolves_to(self, gen):
        """What a trade would turn it into in a game of that generation. None for no change."""
        if not self.species or self.egg:
            return None
        if gen == 2 and self.gen == 2:
            if self.item == EVERSTONE:
                return None
            return TRADE_EVOLUTIONS.get(self.species) or ITEM_EVOLUTIONS.get((self.species, self.item))
        return TRADE_EVOLUTIONS.get(self.species)

    def convert(self, gen, evolve=False):
        """This Pokemon as a game of that generation stores it: (listed, box data, party extra)."""
        species = self.evolves_to(gen) if evolve else None
        used_item = bool(species) and (self.species, self.item) in ITEM_EVOLUTIONS and gen == self.gen == 2
        species = species or self.species
        nick = self.nick
        if species != self.species and decode(nick) == NAMES[self.species]:
            nick = bytes(CODES[c] for c in NAMES[species]).ljust(NAME, bytes([END]))
        b = self.box
        if gen == 2:
            if self.gen == 2:
                new = bytearray(b)
                new[0], new[1] = species, 0 if used_item else b[1]
            else:                                                     # what the Time Capsule does
                new = bytearray([species, CATCH_RATE_ITEMS.get(b[7], b[7])]) + b[8:33] + bytes([70, 0, 0, 0, self.level])
            listed = EGG if self.egg else species
            mon = Mon(2, listed, new, self.trainer, nick, False)
            hp, *rest = mon.stats(GEN2[species])
            mon.extra = b"\0\0" + b"".join(v.to_bytes(2, "big") for v in (0 if self.egg else hp, hp, *rest))
        else:
            if self.gen == 1:
                new = bytearray(b)
                if species != self.species:
                    new[5:7] = GEN1[species][5:7]                      # the catch rate stays, as in a trade
            else:
                new = bytearray(8) + b[2:0x1B]
                new[5:7], new[7] = GEN1[species][5:7], b[1]
            listed = new[0] = GEN1_ORDER.index(species) + 1
            new[3], new[4] = self.level, 0
            mon = Mon(1, listed, new + bytes([self.level]) + bytes(10), self.trainer, nick, True)
            hp, *rest = mon.stats(GEN1[species][:5])
            mon.box[1:3] = hp.to_bytes(2, "big")
            mon.extra = bytes([self.level]) + b"".join(v.to_bytes(2, "big") for v in (hp, *rest))
        return mon


class Save:
    """One save, taken apart into a party and boxes."""

    def __init__(self, data, where):
        self.data, self.w, self.gen = bytearray(data), where, where["gen"]
        if len(data) < 0x8000 or not self.sum_ok() or decode(data[where["trainer"]:][:NAME]) == "":
            raise CantMove("This save is empty or damaged.")
        if self.gen == 2 and (data[0x2008], data[where["sum"][2] + 2]) != (99, 127):
            raise CantMove("This save is empty or damaged.")
        self.trainer = decode(data[where["trainer"]:][:NAME])
        now = data[where["current"]]
        self.current = now & 0x7F if self.gen == 1 else now & 0x0F
        if self.current >= len(where["boxes"]):
            raise CantMove("This save's boxes can't be read.")
        # Red, Blue and Yellow only set up the other boxes the first time you change box
        self.all_boxes = self.gen == 2 or bool(now & 0x80)
        self.places = {"Party": self._read("party", where["party"], 6)}
        for i, at in enumerate(where["boxes"]):
            if self.gen == 1 and i == self.current:
                at = where["open_box"]
            elif not self.all_boxes:
                continue
            self.places[f"Box {i + 1}"] = self._read("box", at, 20)

    @property
    def badges(self):
        at, n = self.w["badges"]
        return sum(b.bit_count() for b in self.data[at:at + n])

    @property
    def played(self):
        at, n = self.w["hours"]
        return f"{int.from_bytes(self.data[at:at + n], 'big')}:{self.data[self.w['minutes']]:02}"

    def dex(self, which="caught"):
        """The numbers of the Pokemon this save has caught, or "seen"."""
        return {i + 1 for i in range(151 if self.gen == 1 else 251) if self.data[self.w[which] + (i >> 3)] >> (i & 7) & 1}

    def _inverse(self, start, end):
        return ~sum(self.data[start:end]) & 0xFF

    def sum_ok(self):
        start, end, at = self.w["sum"]
        if self.gen == 1:
            return self.data[at] == self._inverse(start, end)
        return int.from_bytes(self.data[at:at + 2], "little") == sum(self.data[start:end]) & 0xFFFF

    def _read(self, kind, at, room):
        d, size, count = self.data, SIZES[self.gen, kind], self.data[at]
        if count > room or d[at + 1 + count] != 0xFF:
            raise CantMove("This save's party or boxes can't be read.")
        mons = at + 2 + room
        trainers = mons + size * room
        nicks = trainers + NAME * room
        return [Mon(self.gen, d[at + 1 + i], bytes(d[mons + i * size:][:size]), bytes(d[trainers + i * NAME:][:NAME]),
                    bytes(d[nicks + i * NAME:][:NAME]), kind == "party") for i in range(count)]

    def _write(self, kind, at, room, mons):
        d, size = self.data, SIZES[self.gen, kind]
        d[at:at + 2 + len(mons)] = bytes([len(mons), *(m.listed for m in mons), 0xFF])
        start = at + 2 + room
        for i, m in enumerate(mons):
            raw = bytes(m.box) + (bytes(m.extra) if kind == "party" else b"")
            assert len(raw) == size and len(m.trainer) == len(m.nick) == NAME
            d[start + i * size:start + (i + 1) * size] = raw
            t = start + room * size + i * NAME
            d[t:t + NAME] = m.trainer
            n = start + room * (size + NAME) + i * NAME
            d[n:n + NAME] = m.nick

    def store(self, place):
        """Put one party or box back into the bytes, with every checksum that covers it."""
        mons, w = self.places[place], self.w
        if place == "Party":
            self._write("party", w["party"], 6, mons)
        else:
            i = int(place.split()[1]) - 1
            if self.gen == 2:                                       # the game reloads the open box from its numbered copy
                self._write("box", w["boxes"][i], 20, mons)
            if i == self.current:
                self._write("box", w["open_box"], 20, mons)
            elif self.gen == 1:
                self._write("box", w["boxes"][i], 20, mons)
                bank = w["boxes"][i // 6 * 6]
                self.data[bank + 0x1A4C] = self._inverse(bank, bank + 0x1A4C)
                for k in range(6):
                    self.data[bank + 0x1A4D + k] = self._inverse(bank + k * 0x462, bank + (k + 1) * 0x462)

    def finish(self):
        start, end, at = self.w["sum"]
        if self.gen == 1:
            self.data[at] = self._inverse(start, end)
        else:
            self.data[at:at + 2] = (sum(self.data[start:end]) & 0xFFFF).to_bytes(2, "little")
        for a, b, n in self.w.get("copies", ()):
            self.data[b:b + n] = self.data[a:a + n]
        return bytes(self.data)

    def register(self, species):
        """Seen and caught in the Pokedex."""
        for at in (self.w["seen"], self.w["caught"]):
            self.data[at + (species - 1 >> 3)] |= 1 << (species - 1 & 7)


def check(source, place, index, target, there):
    """Raise CantMove when the games themselves wouldn't allow it."""
    mon, party = source.places[place][index], source.places["Party"]
    if not mon.species:
        raise CantMove("This is a glitch Pokémon. Moving it could damage the save.")
    if len(target.places[there]) >= (6 if there == "Party" else 20):
        raise CantMove(f"There is no room: {there} is full.")
    if place == "Party":
        if not any(m.awake for i, m in enumerate(party) if i != index):
            raise CantMove("A party needs at least one other Pokémon that can battle.")
        if any(m.item in MAIL for m in party):
            raise CantMove("Someone in this party is holding mail. Take the mail off in the game first.")
    if mon.item in MAIL:
        raise CantMove("It's holding mail. Take the mail off in the game first.")
    if there == "Party" and any(m.item in MAIL for m in target.places["Party"]):
        raise CantMove("Someone in the other party is holding mail. Send it to a box instead.")
    if target.gen == 1 and mon.gen == 2:
        if mon.egg:
            raise CantMove("Eggs can't go to Red, Blue or Yellow.")
        if mon.species > 151:
            raise CantMove(f"{mon.kind} doesn't exist in Red, Blue and Yellow.")
        if any(move > STRUGGLE for move in mon.box[2:6]):
            raise CantMove("It knows a move that doesn't exist in Red, Blue and Yellow. Have it forget that move first.")


def move(source_data, source_where, place, index, target_data, target_where, there, evolve=False):
    """Returns (source save, target save, the Pokemon as it arrived)."""
    source, target = Save(source_data, source_where), Save(target_data, target_where)
    check(source, place, index, target, there)
    mon = source.places[place].pop(index)
    new = mon.convert(target.gen, evolve)
    target.places[there].append(new)
    source.store(place)
    target.store(there)
    if not new.egg:
        target.register(new.species)
    out = source.finish(), target.finish()
    # read both back, and make sure that everything else is exactly where it was
    left, arrived = Save(out[0], source_where), Save(out[1], target_where)
    want = [(p, [_key(m) for m in ms]) for s in (source, target) for p, ms in s.places.items()]
    got = [(p, [_key(m) for m in ms]) for s in (left, arrived) for p, ms in s.places.items()]
    if want != got:
        raise CantMove("Something didn't add up, so nothing was changed.")
    return *out, new


def _key(m):
    return m.listed, bytes(m.box), m.trainer, m.nick
