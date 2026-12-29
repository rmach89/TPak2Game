# SPDX-License-Identifier: GPL-2.0-or-later
"""Real cartridges: reads and writes a Game Boy cartridge in a real Transfer Pak.

Needs an N64 controller on a third-generation raphnet adapter. Those take raw controller
commands as 63-byte USB feature reports, which Linux offers as /dev/hidraw*. Nothing here
knows about the rest of the app.
"""
import contextlib
import fcntl
import glob
import hashlib
import os
import re
import time

ADAPTERS = ("Dual N64 controller to USB adapter", "N64 to USB adapter V3", "N64/GameCube to USB adapter V3")
SHOP = "www.raphnet-tech.com"

VENDOR = "289B"
# USB product number: which of its interfaces takes commands
PRODUCTS = {
    **dict.fromkeys((0x17, 0x1D, *range(0x20, 0x23), *range(0x30, 0x3B), *range(0x60, 0x63), 0x66, 0x67,
                     *range(0x90, 0x93), 0x96, 0x97, 0x99), 1),
    **dict.fromkeys((*range(0x3B, 0x3E), 0x63, 0x64, 0x65, 0x68, 0x93, 0x94, 0x95, 0x98), 2),
}
DUAL = {0x22, 0x30, 0x31, 0x35, 0x36, 0x37, 0x3B, 0x3C, 0x3D, 0x63, 0x64, 0x65, 0x68, 0x93, 0x94, 0x95, 0x98}   # two controllers
OLD_PRODUCTS = {0x01, 0x04, 0x0B, 0x0C, 0x0D, 0x0F}      # first and second generation: no raw commands
writing = False                                          # a save is being written: don't stop now
SYS, DEV = "/sys/class/hidraw", "/dev"

RAW, SUSPEND, VERSION, SET, GET = 0x80, 0x03, 0x04, 0x01, 0x02     # adapter requests
INTERVAL = 0x10                                          # setting: milliseconds between two looks at the controller
chosen = None                                            # the controller to use, 1 to 4, when more than one could be meant
POWER, BANK, ACCESS, WINDOW = 0x8000, 0xA000, 0xB000, 0xC000   # Transfer Pak addresses
RAM_SIZES = {1: 0x800, 2: 0x2000, 3: 0x8000, 4: 0x20000, 5: 0x10000}
BATTERY = {0x03, 0x06, 0x09, 0x0F, 0x10, 0x13, 0x1B, 0x1E, 0xFC}
CHIPS = {
    **dict.fromkeys((0x00, 0x08, 0x09), "none"), **dict.fromkeys((0x01, 0x02, 0x03), "mbc1"), **dict.fromkeys((0x05, 0x06), "mbc2"),
    **dict.fromkeys(range(0x0F, 0x14), "mbc3"), **dict.fromkeys(range(0x19, 0x1F), "mbc5"), 0xFC: "camera",
}


class PakError(Exception):
    """A problem to show to the player, in plain words."""


class NotReady(PakError):
    """Nothing to talk to: the adapter, controller, pak or cartridge isn't there."""


class Changed(PakError):
    """The cartridge holds a save that this computer hasn't seen."""


class Damaged(PakError):
    """Writing failed and the old save couldn't be put back either."""


# ---------------------------------------------------------------- the adapter
def adapters():
    """([(device, name, report length, how many controllers)], whether an old raphnet adapter is plugged in)"""
    found, old = [], False
    for node in sorted(glob.glob(SYS + "/hidraw*"), key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)) or 0)):
        try:
            info = open(node + "/device/uevent", encoding="utf-8", errors="replace").read()
            hid = re.search(r"HID_ID=\w+:0*([0-9A-F]+):0*([0-9A-F]+)", info, re.I)
            if not hid or hid[1].upper() != VENDOR:
                continue
            product = int(hid[2], 16)
            old |= product in OLD_PRODUCTS
            interface = int(open(os.path.realpath(node + "/device") + "/../bInterfaceNumber").read(), 16)
            if PRODUCTS.get(product) != interface:
                continue
            name = re.search(r"HID_NAME=(.*)", info)
            size = report_size(open(node + "/device/report_descriptor", "rb").read())
        except (OSError, ValueError):
            continue
        if size:
            found.append((f"{DEV}/{os.path.basename(node)}", name[1].strip() if name else "raphnet adapter", size, 2 if product in DUAL else 1))
    return found, old


def report_size(descriptor):
    """Bytes in the feature report, from the HID report descriptor (63, or 40 on early firmware)."""
    i = count = 0
    while i < len(descriptor):
        tag, size = descriptor[i] & 0xFC, (0, 1, 2, 4)[descriptor[i] & 3]
        if tag == 0x94:
            count = int.from_bytes(descriptor[i + 1:i + 1 + size], "little")
        elif tag == 0xB0:
            return count
        i += 1 + size
    return 0


class Adapter:
    """One command goes out as a feature report; the answer is fetched until it's there."""

    def __init__(self, device, name, size):
        self.name, self.size = name, size
        self.fd = os.open(device, os.O_RDWR | os.O_CLOEXEC)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(self.fd)
            raise PakError("The adapter is already busy with a cartridge. Wait a moment and try again.") from None

    def close(self):
        os.close(self.fd)

    def feature(self, number, data):
        return fcntl.ioctl(self.fd, 3 << 30 | len(data) << 16 | ord("H") << 8 | number, data, True)

    def ask(self, command):
        try:
            return self._ask(command)
        except OSError as e:
            raise PakError("The adapter stopped answering. Unplug it, plug it in again, and try once more.") from e

    def _ask(self, command):
        for last in (False, True):
            try:
                self.feature(6, bytearray(b"\0" + bytes(command).ljust(self.size, b"\0")))
                break
            except OSError:
                if last:
                    raise
        end = time.monotonic() + 1
        while time.monotonic() < end:
            answer = bytearray(self.size + 1)
            n = self.feature(7, answer)
            if n > 1 and answer[1] == command[0]:
                return bytes(answer[1:n])
        raise OSError("the adapter didn't answer")

    def version(self):
        return self.ask([VERSION])[1:].split(b"\0")[0].decode("ascii", "replace")

    def interval(self):
        answer = self.ask([GET, INTERVAL])
        return answer[2] if len(answer) > 2 and answer[1] == INTERVAL else 0

    def set_interval(self, ms):
        self.ask([SET, INTERVAL, ms])
        if self.interval() != ms:
            raise PakError("The adapter didn't keep that setting.")

    def raw(self, port, data):
        """Send bytes to a controller. Returns its answer, empty when there is none."""
        answer = self.ask(bytes([RAW, port, len(data)]) + bytes(data))
        return answer[3:3 + answer[2]] if len(answer) > 3 and answer[1] == port else b""


# ---------------------------------------------------------------- the Transfer Pak
def _crc_table():
    table = []
    for c in range(256):
        for _ in range(8):
            c = (c << 1 ^ (0x85 if c & 0x80 else 0)) & 0xFF
        table.append(c)
    return table


CRC = _crc_table()
ADDRESS_BITS = {15: 0x01, 14: 0x1A, 13: 0x0D, 12: 0x1C, 11: 0x0E, 10: 0x07, 9: 0x19, 8: 0x16, 7: 0x0B, 6: 0x1F, 5: 0x15}


def data_crc(data):
    c = 0
    for b in data:
        c = CRC[c ^ b]
    return c


def with_crc(address):
    c = 0
    for bit, value in ADDRESS_BITS.items():
        if address >> bit & 1:
            c ^= value
    return address & 0xFFE0 | c


GONE = "The cartridge stopped answering. Check that the Transfer Pak and the cartridge are pushed in all the way."


class Cartridge:
    """The Game Boy cartridge in one controller's Transfer Pak. Every 32-byte block is checksummed."""

    def __init__(self, adapter, port):
        self.adapter, self.port, self.bank = adapter, port, None
        self.header = None

    def read_block(self, address):
        a = with_crc(address)
        for _ in range(4):
            answer = self.adapter.raw(self.port, (2, a >> 8, a & 0xFF))
            if len(answer) == 33 and data_crc(answer[:32]) == answer[32]:
                return answer[:32]
        raise PakError(GONE)

    def write_block(self, address, data):
        a, crc = with_crc(address), data_crc(data)
        for _ in range(4):
            if self.adapter.raw(self.port, bytes((3, a >> 8, a & 0xFF)) + data) == bytes([crc]):
                return
        raise PakError(GONE)

    def power(self):
        """Switch the pak on. False when the accessory in the controller isn't a Transfer Pak."""
        self.write_block(POWER, b"\xFE" * 32)
        if self.read_block(POWER)[0]:
            return False
        self.write_block(POWER, b"\x84" * 32)
        if self.read_block(POWER) != b"\x84" * 32:
            return False
        self.write_block(ACCESS, b"\1" * 32)
        for _ in range(40):                              # the cartridge comes out of reset
            state = self.read_block(ACCESS)[0]
            if state & 0x40:
                raise NotReady("The Transfer Pak is there, but it has no cartridge in it.")
            if state & 1 and not state & 4:
                break
            time.sleep(.02)
        return True

    def off(self):
        for address, value in ((ACCESS, 0), (POWER, 0xFE)):
            with contextlib.suppress(PakError):
                self.write_block(address, bytes([value]) * 32)

    # ---- the Game Boy side
    def _select(self, address):
        if self.bank != address >> 14:
            self.bank = None
            self.write_block(BANK, bytes([address >> 14]) * 32)
            self.bank = address >> 14
        return WINDOW + (address & 0x3FFF)

    def read(self, address, size, step=None):
        out = bytearray()
        for a in range(address, address + size, 32):
            out += self.read_block(self._select(a))
            if step:
                step(32)
        return bytes(out)

    def write(self, address, data):
        self.write_block(self._select(address), data)

    def set(self, address, value):
        """Write to one of the cartridge chip's own switches."""
        self.write(address, bytes([value]) * 32)

    def identify(self):
        """Read the header, twice, and make sure it's a cartridge this can handle."""
        first, again = self.read(0x100, 0x60), self.read(0x100, 0x60)
        h = first[0x34:0x50]
        if first != again or (-sum(h[:0x19]) - 25) & 0xFF != h[0x19]:
            raise NotReady("The cartridge can't be read cleanly. Take it out, clean its contacts, and push it in all the way.")
        self.header = h
        self.id = hashlib.sha1(h).hexdigest()[:12]
        self.title = h[:15].split(b"\0")[0].decode("ascii", "replace").strip()
        self.color, self.japan = h[0x0F] in (0x80, 0xC0), h[0x16] == 0
        if self.color and len(self.title) == 15:         # newer cartridges end the title with a product code
            self.title = self.title[:11].strip()
        kind = h[0x13]
        self.chip = CHIPS.get(kind)
        self.rom_size = 0x8000 << h[0x14] if h[0x14] <= 8 else 0
        self.ram = 0 if kind not in BATTERY else 0x200 if self.chip == "mbc2" else 0x20000 if self.chip == "camera" else RAM_SIZES.get(h[0x15], 0)
        return self

    def supported(self):
        if not self.chip or not self.rom_size:
            raise PakError("This cartridge has a special chip that the app can't handle.")

    @contextlib.contextmanager
    def save_memory(self):
        """Unlock the save memory, and always lock it again."""
        self.supported()
        if not self.ram:
            raise PakError("This cartridge doesn't keep a save.")
        try:
            self.set(0x0000, 0x0A)
            if self.chip == "mbc1":
                self.set(0x6000, 1)
            yield
        finally:
            with contextlib.suppress(PakError):
                if self.chip == "mbc1":
                    self.set(0x6000, 0)
            with contextlib.suppress(PakError):
                self.set(0x0000, 0)

    def tidy(self, data):
        """An MBC2 keeps only half of each byte; the rest is noise."""
        return bytes(b | 0xF0 for b in data) if self.chip == "mbc2" else data

    def _banks(self):
        for start in range(0, self.ram, 0x2000):
            if self.chip not in ("none", "mbc2"):
                self.set(0x4000, start >> 13)
            yield start, min(0x2000, self.ram - start)

    def _read_save(self, step=None):
        return self.tidy(b"".join(self.read(0xA000, size, step) for _, size in self._banks()))

    def read_save(self, expected=None, step=None):
        """The save. Read again until two readings agree, unless the first is what was expected."""
        with self.save_memory():
            data = self._read_save(step)
            for _ in range(3):
                if data == expected:
                    return data
                expected, data = data, self._read_save(step)
            if data == expected:
                return data
        raise PakError("The cartridge gives a different answer each time. Clean its contacts and try again.")

    def _write_save(self, new, old, step=None):
        with self.save_memory():
            for start, size in self._banks():
                for at in range(start, start + size, 32):
                    block = new[at:at + 32]
                    if old is None or block != old[at:at + 32]:
                        for _ in range(3):
                            self.write(0xA000 + at - start, block)
                            if self.tidy(self.read(0xA000 + at - start, 32)) == block:
                                break
                        else:
                            raise PakError("The cartridge didn't keep what was written.")
                    if step:
                        step(32)
            if self._read_save() != new:
                raise PakError("The cartridge didn't keep what was written.")

    def write_save(self, new, current, step=None):
        """Replace the save, given what the cartridge holds now. On any trouble the old one goes back."""
        global writing
        writing = True
        try:
            self._replace_save(new, current, step)
        finally:
            writing = False

    def _replace_save(self, new, current, step):
        new = self.tidy(new)
        if len(new) != self.ram or len(current) != self.ram:
            raise PakError("This save is the wrong size for the cartridge.")
        self.same_cartridge()
        try:
            self._write_save(new, current, step)
        except PakError as e:
            try:
                self.revive()
                self._write_save(current, None)
            except PakError:
                raise Damaged("The cartridge came loose while its save was being written, so the save on it is probably damaged. "
                              "Both saves are safe on this computer. Push it back in and choose Put save on cartridge again.") from e
            raise PakError("The new save didn't stick, so the cartridge's old save was put back. Clean its contacts and try again.") from e

    def revive(self):
        """Start the pak again after a hiccup, and make sure nobody swapped the cartridge."""
        self.bank = None
        if not self.power():
            raise PakError(GONE)
        self.same_cartridge()

    def same_cartridge(self):
        if self.read(0x100, 0x60)[0x34:0x50] != self.header:
            raise PakError("The cartridge was swapped for another one.")

    def read_rom(self, step=None):
        """The game itself, checked against the sum in its header."""
        self.supported()
        data = self._read_rom(step)
        if (sum(data) - data[0x14E] - data[0x14F]) & 0xFFFF != int.from_bytes(data[0x14E:0x150], "big"):
            if self._read_rom(step) != data:             # a few real games carry a wrong sum, so ask twice
                raise PakError("The game didn't copy cleanly. Clean the cartridge's contacts and try again.")
        return data

    def _read_rom(self, step):
        out = bytearray()
        for bank in range(self.rom_size >> 14):
            at = 0x4000 if bank else 0
            if bank and self.chip == "mbc1":
                low = bank & 0x1F
                self.set(0x6000, 0 if low else 1)        # banks 32, 64 and 96 only show up in the lower half
                self.set(0x4000, bank >> 5)
                self.set(0x2000, low or 1)
                at = 0x4000 if low else 0
            elif bank and self.chip == "mbc2":
                self.set(0x2100, bank)
            elif bank and self.chip != "none":
                self.set(0x2000, bank & 0xFF)
                if self.chip == "mbc5":
                    self.set(0x3000, bank >> 8)
            out += self.read(at, 0x4000, step)
        if self.chip == "mbc1":
            self.set(0x6000, 0)
            self.set(0x4000, 0)
        return bytes(out)


# ---------------------------------------------------------------- the Memory Pak
class MemoryPak(Cartridge):
    """A Memory Pak in one controller. It's plain memory, reached with the same checksummed blocks."""
    SIZE = 0x8000

    def read_block(self, address):
        try:
            return super().read_block(address)
        except PakError:
            raise PakError(LOOSE) from None

    def write_block(self, address, data):
        try:
            super().write_block(address, data)
        except PakError:
            raise PakError(LOOSE) from None

    def check(self):
        """Whether it really is a Memory Pak: the others answer at this address, which it doesn't use."""
        self.write_block(POWER, b"\xFE" * 32)
        first = self.read_block(POWER)[0]
        self.write_block(POWER, b"\x84" * 32)
        transfer = self.read_block(POWER)[0] == 0x84
        self.write_block(POWER, b"\x80" * 32)
        rumble = self.read_block(POWER)[0] == 0x80
        self.off()
        return first == 0xFE or not (transfer or rumble)             # one odd brand repeats whatever it's told

    def off(self):
        with contextlib.suppress(PakError):                          # big paks of other brands choose their first part with this
            self.write_block(POWER, bytes(32))

    def _read_all(self, step=None):
        out = bytearray()
        for at in range(0, self.SIZE, 32):
            out += self.read_block(at)
            if step:
                step(32)
        return bytes(out)

    def read_all(self, step=None):
        """Everything on it, once two readings agree."""
        last = self._read_all(step)
        for _ in range(3):
            data = self._read_all(step)
            if data == last:
                return data
            last = data
        raise PakError("The Memory Pak gives a different answer each time. Clean its contacts and try again.")

    def _write_all(self, new, old, step=None):
        for at in range(0, self.SIZE, 32):
            if old is None or new[at:at + 32] != old[at:at + 32]:
                self.write_block(at, new[at:at + 32])
            if step:
                step(32)
        if self._read_all(step) != new:
            raise PakError("The Memory Pak didn't keep what was written.")

    def write_all(self, new, current, step=None):
        """Replace everything on it, given what it holds now. On any trouble the old content goes back."""
        global writing
        if len(new) != self.SIZE or len(current) != self.SIZE:
            raise PakError("This isn't the size of a Memory Pak.")
        writing = True
        try:
            self._write_all(new, current, step)
        except PakError as e:
            try:
                self._write_all(current, None)
            except PakError:
                raise Damaged("The Memory Pak came loose while it was being written, so what's on it is probably damaged. "
                              "Both versions are safe on this computer. Push it back in and write it again.") from e
            raise PakError("The Memory Pak didn't keep it, so its old content was put back. Clean its contacts and try again.") from e
        finally:
            writing = False


LOOSE = "The Memory Pak stopped answering. Check that it's pushed into the controller all the way."


def find_memory(adapter, ports=(0, 1)):
    """The Memory Pak on one adapter, or a NotReady that says how far it got."""
    problem = NotReady("The adapter is there, but no N64 controller answers. Plug the controller in.")
    for port in ports:
        answer = who(adapter, port)
        if answer[:2] != b"\5\0":
            continue
        if not answer[2] & 1:
            problem = NotReady("The controller is there, but nothing is in its slot. Put the Memory Pak in.")
            continue
        pak = MemoryPak(adapter, port)
        try:
            if pak.check():
                return pak
            problem = NotReady("The controller has something in its slot, but it isn't a Memory Pak.")
        except PakError as e:
            problem = e
    raise problem


# ---------------------------------------------------------------- finding it all
def who(adapter, port):
    """The answer to "who are you, and is there something in your slot?": 3 bytes, or none."""
    return next((a for a in (adapter.raw(port, [0]) for _ in range(3)) if len(a) == 3), b"")


def find(adapter, ports=(0, 1)):
    """The cartridge on one adapter, or a NotReady that says how far it got."""
    problem = NotReady("The adapter is there, but no N64 controller answers. Plug the controller in. "
                       "GameCube controllers have no Transfer Pak.")
    for port in ports:
        answer = who(adapter, port)
        if answer[:2] != b"\5\0":
            continue
        cart = Cartridge(adapter, port)
        if not answer[2] & 1:
            problem = NotReady("The controller is there, but nothing is in its slot. Put the Transfer Pak in, with the cartridge in the pak.")
            continue
        try:
            if cart.power():
                return cart.identify()
            problem = NotReady("The controller has something in its slot, but it isn't a Transfer Pak.")
        except PakError as e:
            problem = e
        cart.off()
    raise problem


def places():
    """Every controller port there is, counted the way the players are: [(player, device, port)]. Adapters go in Linux's order."""
    found = [(device, port) for device in adapters()[0] for port in range(device[3] if len(device) > 3 else 2)]
    return [(n, device, port) for n, (device, port) in enumerate(found, 1) if n <= 4]


@contextlib.contextmanager
def paused(device):
    """One adapter, taken over. While this is open, its controllers don't work as usual."""
    try:
        adapter = Adapter(*device[:3])
    except OSError:
        raise NotReady("The adapter is there, but it can't be opened. Unplug it and plug it in again.") from None
    try:
        time.sleep(.25)                                  # let the button that started this come up again
        adapter.ask([SUSPEND, 1])
        yield adapter
    finally:
        with contextlib.suppress(PakError):
            adapter.ask([SUSPEND, 0])
        adapter.close()


@contextlib.contextmanager
def connected(find=find, needs="a Transfer Pak", player=None):
    """The first real cartridge found, or whatever else find looks for. Only in one controller, when a player is given or chosen."""
    devices, old = adapters()
    if not devices:
        raise NotReady("The raphnet adapter that's plugged in is an older model, which can't reach " + needs + "." if old else
                       "No adapter found.")
    player, ports = player or chosen, {}
    for n, device, port in places():
        if player in (None, n):
            ports.setdefault(device, []).append(port)
    problem = NotReady(f"Controller {player} isn't there any more. Choose Look again.")
    for device, there in ports.items():
        try:
            with paused(device) as adapter:
                try:
                    cart = find(adapter, there)
                except PakError as e:
                    problem = e
                    continue
                try:
                    yield cart
                finally:
                    cart.off()
                return
        except NotReady as e:
            problem = e
    raise problem


# ---------------------------------------------------------------- the adapter check
PADS = {b"\5\0": "N64 controller", b"\2\0": "N64 mouse", b"\0\2": "N64 keyboard", b"\0\1": "N64 microphone"}


def accessory(adapter, port):
    """What's in an N64 controller's slot, and the cartridge if there is one: (name, Cartridge or None)"""
    pak = Cartridge(adapter, port)
    said = []
    for value in (0xFE, 0x84, 0x80, 0x81):                # each kind repeats only its own number
        pak.write_block(POWER, bytes([value]) * 32)
        said.append(pak.read_block(POWER)[0])
        if value == 0x84:
            if said[0] != 0xFE and said[1] == 0x84:
                pak.write_block(POWER, b"\xFE" * 32)
                try:
                    return "Transfer Pak", pak.identify() if pak.power() else None
                except PakError:
                    return "Transfer Pak", None
                finally:
                    pak.off()
    pak.write_block(POWER, bytes(32))
    if said[0] == 0xFE:
        return "Memory Pak", None
    return ("Rumble Pak" if said[2] == 0x80 else "Bio Sensor" if said[3] == 0x81 else "Memory Pak"), None


def look():
    """What's on every adapter: [{"player", "adapter", "version", "interval", "pad", "pak", "title", "id", "header", "chip"}]"""
    if not adapters()[0]:
        with connected():                                # raises what's wrong
            pass
    found, by = [], {}
    for n, device, port in places():
        by.setdefault(device, []).append((n, port))
    for device, ports in by.items():
        with paused(device) as adapter:
            version = adapter.version()
            try:
                interval = adapter.interval()
            except PakError:
                interval = 0
            for n, port in ports:
                answer = who(adapter, port)
                pad = "" if not answer else PADS.get(answer[:2], "GameCube controller" if answer[0] & 0x08 else "Another controller")
                one = {"player": n, "adapter": device[1], "version": version, "interval": interval, "pad": pad, "pak": "", "title": "", "id": "",
                       "header": b"", "chip": ""}
                if pad == "N64 controller" and answer[2] & 1:
                    try:
                        one["pak"], cart = accessory(adapter, port)
                        if cart:
                            one.update(title=cart.title, id=cart.id, header=cart.header, chip=cart.chip or "")
                    except PakError:
                        one["pak"] = "Something that doesn't answer clearly"
                found.append(one)
    return found


@contextlib.contextmanager
def controller(player):
    """(adapter, port) of one player's controller."""
    for n, device, port in places():
        if n == player:
            with paused(device) as adapter:
                yield adapter, port
            return
    raise NotReady(f"Controller {player} isn't there any more.")


def buzz(player, seconds=.6):
    """Shake a real Rumble Pak."""
    with controller(player) as (adapter, port):
        pak = Cartridge(adapter, port)
        pak.write_block(POWER, b"\x80" * 32)
        if pak.read_block(POWER)[0] != 0x80:
            raise NotReady("There's no Rumble Pak in that controller.")
        try:
            pak.write_block(WINDOW, b"\1" * 32)
            time.sleep(seconds)
        finally:
            for _ in range(3):
                with contextlib.suppress(PakError):
                    pak.write_block(WINDOW, bytes(32))
                    break


BUTTONS = (("A", "B", "Z", "Start", "Up", "Down", "Left", "Right"), (None, None, "L", "R", "C up", "C down", "C left", "C right"))


def try_controller(player, seconds=10, progress=None):
    """Watch a controller for a while: {"left", "right", "up", "down": how far the stick went, "buttons": the ones that were pressed}"""
    far, pressed, end = {"left": 0, "right": 0, "up": 0, "down": 0}, [], time.monotonic() + seconds
    with controller(player) as (adapter, port):
        misses = 0
        while time.monotonic() < end:
            state = adapter.raw(port, [1])
            if len(state) != 4:
                misses += 1
                if misses > 50:
                    raise NotReady("The controller stopped answering.")
                continue
            misses = 0
            x, y = (v - 256 if v > 127 else v for v in state[2:])
            far = {"left": max(far["left"], -x), "right": max(far["right"], x), "up": max(far["up"], y), "down": max(far["down"], -y)}
            for byte, names in zip(state, BUTTONS):
                pressed += [name for i, name in enumerate(names) if name and byte >> (7 - i) & 1 and name not in pressed]
            if progress:
                progress(max(0, int(end - time.monotonic()) + 1))
            time.sleep(.004)
    return {**far, "buttons": pressed}


def set_interval(ms):
    """How often every adapter looks at its controllers. They keep it by themselves."""
    devices = adapters()[0]
    if not devices:
        raise NotReady("No adapter found.")
    for device in devices:
        with paused(device) as adapter:
            adapter.set_interval(ms)


def wake():
    """After a game: make sure every adapter looks at its controllers again, also when the game was cut off."""
    for device in adapters()[0]:
        with contextlib.suppress(PakError, OSError):
            adapter = Adapter(*device[:3])
            try:
                adapter.ask([SUSPEND, 0])
            finally:
                adapter.close()
