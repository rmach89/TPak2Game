"""A pretend raphnet adapter, N64 controller, Transfer Pak and Game Boy cartridge for the tests."""
import random


class Cart:
    def __init__(self, rom, save):
        self.rom, self.ram = bytes(rom), bytearray(save)
        kind = rom[0x147]
        self.chip = ("none" if kind in (0, 8, 9) else "mbc1" if kind < 4 else "mbc2" if kind < 7 else "mbc3" if kind < 0x14
                     else "camera" if kind == 0xFC else "mbc5")
        self.reset()

    def reset(self):
        self.on, self.bank, self.high, self.ram_bank, self.mode = False, 1, 0, 0, 0

    def read(self, a):
        banks = len(self.rom) >> 14
        if a < 0x4000:
            b = self.ram_bank << 5 if self.chip == "mbc1" and self.mode else 0
            return self.rom[(b % banks) << 14 | a]
        if a < 0x8000:
            b = self.bank | (self.high << 8 if self.chip == "mbc5" else self.ram_bank << 5 if self.chip == "mbc1" else 0)
            return self.rom[(b % banks) << 14 | a & 0x3FFF]
        if 0xA000 <= a < 0xC000 and self.ram and (self.on or self.chip == "none"):
            if self.chip == "mbc2":
                return self.ram[a & 0x1FF] & 15 | random.randrange(16) << 4      # only half of it is wired up
            return self.ram[self.at(a)]
        return 0xFF

    def at(self, a):
        b = 0 if self.chip == "none" or self.chip == "mbc1" and not self.mode else self.ram_bank
        return (b << 13 | a & 0x1FFF) % len(self.ram)

    def write(self, a, v):
        if a >= 0xA000:
            if a < 0xC000 and self.ram and (self.on or self.chip == "none"):
                self.ram[a & 0x1FF if self.chip == "mbc2" else self.at(a)] = v
        elif self.chip == "none" or a >= 0x8000:
            pass
        elif self.chip == "mbc2":
            if a < 0x4000:
                if a & 0x100:
                    self.bank = v & 15 or 1
                else:
                    self.on = v & 15 == 10
        elif a < 0x2000:
            self.on = v & 15 == 10
        elif a < 0x4000:
            if self.chip == "mbc5" and a >= 0x3000:
                self.high = v & 1
            else:
                self.bank = v if self.chip in ("mbc5", "camera") else (v & (31 if self.chip == "mbc1" else 127)) or 1
        elif a < 0x6000:
            self.ram_bank = v & (3 if self.chip == "mbc1" else 15)
        else:
            self.mode = v & 1


def crc(data):                                           # the way the N64 emulator works it out, bit by bit
    c = 0
    for i in range(len(data) + 1):
        for m in range(7, -1, -1):
            x = 0x85 if c & 0x80 else 0
            c = c << 1 & 0xFF
            if i < len(data) and data[i] >> m & 1:
                c |= 1
            c ^= x
    return c


class Pak:
    def __init__(self, cart):
        self.cart, self.power, self.bank, self.access = cart, False, 0, False

    def read(self, a):
        if a >> 12 == 8:
            return bytes([0x84 if self.power else 0]) * 32
        if a >> 12 == 0xB:
            return bytes([(0x80 if self.power else 0) | (0x40 if not self.cart else 0) | 8 | self.access]) * 32
        if a >= 0xC000 and self.power and self.access and self.cart:
            return bytes(self.cart.read(self.bank << 14 | (a + i) & 0x3FFF) for i in range(32))
        return bytes(32)

    def write(self, a, data):
        if a >> 12 == 8:
            self.power = data[-1] == 0x84 or self.power and data[-1] != 0xFE
            if self.cart and not self.power:
                self.cart.reset()
        elif a >> 12 == 0xA:
            self.bank = data[-1] & 3
        elif a >> 12 == 0xB:
            self.access = bool(data[-1] & 1)
        elif a >= 0xC000 and self.power and self.access and self.cart:
            for i, v in enumerate(data):
                self.cart.write(self.bank << 14 | (a + i) & 0x3FFF, v)


class Bench:
    """What's plugged in. pads: one per port, None or ("n64" | "gc", accessory)."""

    def __init__(self, *pads):
        self.pads, self.suspended, self.answer, self.open = list(pads), False, b"", 0
        self.noise = 0           # chance that a block arrives garbled
        self.unplug_after = None   # save blocks that get through before the pak comes loose
        self.back = False        # whether it's pushed in again right away
        self.save_writes = 0
        self.dead = False

    def command(self, d):
        if d[0] == 3:
            self.suspended = bool(d[1])
            return d
        if d[0] == 4:
            return b"\x043.6.1\0"
        if d[0] == 2:
            return bytes([2, d[1], 5])
        assert d[0] == 0x80 and self.suspended, "talked to the controller without pausing it"
        port, tx = d[1], d[3:3 + d[2]]
        got = b"" if port >= len(self.pads) or not self.pads[port] else self.controller(*self.pads[port], tx)
        if got and random.random() < self.noise:
            got = bytes([got[0] ^ 4]) + got[1:]
        return bytes([0x80, port, len(got)]) + got

    def controller(self, kind, slot, tx):
        if tx[0] == 0:
            return b"\x09\0\0" if kind == "gc" else bytes([5, 0, 1 if slot else 2])
        if kind == "gc":
            return b""
        a = tx[1] << 8 | tx[2] & 0xE0
        assert tx[2] & 31 == ACRC[a], "bad address check"
        if tx[0] == 2:
            data = slot.read(a) if slot and not self.dead else bytes(32)
            return data + bytes([crc(data) ^ (0 if slot and not self.dead else 0xFF)])
        data = tx[3:]
        assert len(data) == 32
        if isinstance(slot, Pak) and a >= 0xC000 and slot.bank == 2 and self.unplug_after is not None:
            self.save_writes += 1
            if self.save_writes > self.unplug_after:
                self.dead, self.unplug_after = not self.back, None
                slot.power = False
                return b""
        if slot and not self.dead:
            slot.write(a, data)
        return bytes([crc(data) ^ (0 if slot and not self.dead else 0xFF)])


def address_crc(a):                                      # x^5+x^4+x^2+1 over the upper 11 bits
    r = a >> 5 << 5
    for i in range(15, 4, -1):
        if r >> i & 1:
            r ^= 0x35 << i - 5
    return r & 31


ACRC = {a: address_crc(a) for a in range(0, 0x10000, 32)}


def plug_in(realpak, bench, monkeypatch):
    realpak.chosen = None
    class Fake(realpak.Adapter):
        def __init__(self, device, name, size):
            self.name, self.size = name, size
            bench.open += 1

        def close(self):
            bench.open -= 1

        def feature(self, number, data):
            if number == 6:
                bench.answer = bench.command(bytes(data[1:]))
                return len(data)
            answer, bench.answer = bench.answer[:self.size], b""
            data[1:1 + len(answer)] = answer
            return len(answer) + 1 if answer else 0

    monkeypatch.setattr(realpak, "Adapter", Fake)
    monkeypatch.setattr(realpak, "adapters", lambda: ([("x", "N64 to USB v3.6", 63)], False))
    monkeypatch.setattr(realpak.time, "sleep", lambda s: None)
