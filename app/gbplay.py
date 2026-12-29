# SPDX-License-Identifier: GPL-2.0-or-later
"""Game Boy games with an accessory: the printer, infrared, card readers and so on.

Batocera's Game Boy emulators know hardly any of them. gameboy.so is GBE+'s Game Boy, which knows most (see engine/gameboy). It
runs in a process of its own, one for each Game Boy, and shares a piece of memory with the app: the picture, the buttons and what
the accessory does. The game uses its normal save.
"""
import contextlib
import ctypes
import glob
import mmap
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import time
import zipfile
import zlib
from pathlib import Path

import tpak

LIB, DATA = Path(os.environ.get("TPAK_GAMEBOY", tpak.HERE / "gameboy.so")), tpak.HERE / "gameboy.zip"
RUN = Path(os.environ.get("TPAK_RUN", "/tmp/tpak2game") + "-gameboy")
KEEP = tpak.HOME / "gameboy"                                    # the Turbo File's memory
MAX_DOTS = 288 * 240
A, B, SELECT, START, RIGHT, LEFT, UP, DOWN = (1 << n for n in range(8))


class Shared(ctypes.Structure):
    """The same list as in engine/gameboy/gameboy.cpp."""
    _fields_ = [(n, ctypes.c_uint32) for n in ("version", "state", "frame", "width", "height", "rumble", "prints", "swipes", "buttons", "use", "stop", "pause")] + [
        ("tilt_x", ctypes.c_int32), ("tilt_y", ctypes.c_int32), ("keys_in", ctypes.c_uint32), ("keys", ctypes.c_uint32 * 32), ("move", ctypes.c_uint32), ("reload", ctypes.c_uint32)] + [
        (n, ctypes.c_uint32) for n in ("camera", "linked", "photo_ready", "device", "infrared", "item", "huc", "players", "player", "port_mine", "port_theirs",
                                       "finger_pad", "sonar", "volume", "rom_ok")] + [
        ("rom", ctypes.c_char * 512), ("save", ctypes.c_char * 512), ("folder", ctypes.c_char * 512), ("card", ctypes.c_char * 512),
        ("picture", ctypes.c_char * 512), ("webcam", ctypes.c_char * 64), ("message", ctypes.c_char * 64),
        ("photo", ctypes.c_uint8 * (128 * 112)), ("pixels", ctypes.c_uint32 * MAX_DOTS)]


# What GBE+ calls them
CABLE, PRINTER, BARDIGUN, BARCODE_BOY, FOUR, SEWING, TURBO_FILE, WORKBOY = 1, 2, 4, 5, 6, 14, 16, 22
IR_PORT, FULL_CHANGER, PIKACHU, SAKURA, TV_REMOTE, LIGHT = 1, 2, 3, 4, 5, 6

# The accessories, in the order they're listed. games: the ones that use it, by their name in lower case without accents
ACCESSORIES = {
    "printer": {
        "name": "Game Boy Printer", "line": "What you print becomes a picture in your Screenshots", "device": PRINTER,
        "how": "Choose Print in the game. Each printout is saved as a picture in your Screenshots.",
        "games": r"pokemon.*(yellow|pikachu|gold|silver|crystal|pinball|card)|pocket monsters.*(pikachu|yellow|kin|gin|gold|silver|crystal)"
                 r"|zelda|links awakening|mario bros.*(dx|deluxe)|donkey kong country|perfect dark|mickey.*(racing|speedway)|(gameboy|game boy|pocket) camera"
                 r"|harvest moon|tony hawk|asteroids|alice in wonderland|austin powers|klax|1942|tarzan|dinosaur|mission.*impossible|little mermaid|quest for camelot"
                 r"|vs lemmings|card hero|hamster|sylvanian|nakayoshi|cross hunter|doraemon|purikura|sakura|evangelion|love hina|kanji ?boy|roadsters"
                 r"|nfl blitz|little nicky|e t digital|logical|puzzled|magical drop|rescue heroes|pocket planner|hello kitty|tsukuru|golf ou|densha de go"},
    "camera": {
        "name": "Game Boy Camera", "line": "Take photos with a webcam, or with a picture you have. It prints too", "device": PRINTER,
        "how": "Take photos as usual. The Printer is plugged in as well.", "games": r"(gameboy|game boy|pocket) ?camera"},
    "mystery": {
        "name": "Infrared, two players", "line": "Mystery Gift and trades between two Game Boy Colors", "infrared": IR_PORT, "players": (2, 2),
        "how": "The two Game Boys are pointed at each other. In Pokémon, both choose Mystery Gift and press A at the same time.",
        "games": r"pokemon.*(gold|silver|crystal|card)|pocket monsters.*(kin|gin|gold|silver|crystal)|mario bros.*(dx|deluxe)|perfect dark|donkey kong country"
                 r"|hamtaro|wendy|bomberman max|robopon|super black bass|kaijin zona|dr rin|mission.*impossible|sakura taisen|sakura wars|pocket family"},
    "pikachu": {
        "name": "Pokémon Pikachu 2", "line": "Pick a gift for Pokémon Crystal", "infrared": PIKACHU, "color": True,
        "how": "In the game's Mystery Gift, press A first. Then press the accessory button to send the gift.",
        "games": r"pokemon.*crystal|pm crystal|pocket monsters.*crystal"},
    "tilt": {
        "name": "Tilt", "line": "Lean with the stick in Kirby Tilt 'n' Tumble", "device": 0,
        "how": "The left stick tilts the Game Boy. Let go of it when the game asks you to lay it flat.",
        "games": r"kirby.*tilt|tilt n tumble|korokoro kirby|command master"},
    "four": {
        "name": "4-player adapter", "line": "One game on up to four Game Boys", "device": FOUR, "players": (2, 4),
        "how": "Everyone plays the same game. Choose its mode for more players.",
        "games": r"f ?1 (race|pole|hero)|faceball|wave race|top rank(ing)? tennis|yoshi s cookie|yossy no cookie|super r ?c pro am|trax|totsugeki|uno small world"
                 r"|ultra quiz|chachamaru|janshiro|jantaku|jinsei game|nekketsu|momotarou dentetsu|trump boy ii|world circuit|micro ?machines"},
    "pad": {
        "name": "Dance pad", "line": "Dance Dance Revolution with its finger pad", "finger": True,
        "how": "The direction buttons and the four round buttons are the arrows, so you can press two at once.",
        "games": r"dance dance revolution"},
    "bardigun": {
        "name": "Barcode Taisen reader", "line": "Swipe a barcode. Any product's 13 numbers will do", "device": BARDIGUN, "barcode": True,
        "how": "When the game waits for a card, press the accessory button to swipe it.", "games": r"bardigun|barcode taisen"},
    "barcodeboy": {
        "name": "Barcode Boy", "line": "Swipe a card in the five Japanese games for it", "device": BARCODE_BOY, "barcode": True,
        "how": "When the game waits for a card, press the accessory button to swipe it.",
        "games": r"battle space|monster maker.*barcode|kattobi road|family jockey 2|famista 3"},
    "turbo": {
        "name": "Turbo File GB", "line": "The memory for RPG Tsukuru GB and GB2", "device": TURBO_FILE,
        "how": "Choose the Turbo File in the game. Its memory is kept for next time, and both games share it.", "games": r"tsukuru|tkool"},
    "full": {
        "name": "Full Changer", "line": "Draw a Cosmic Character for Zok Zok Heroes", "infrared": FULL_CHANGER, "color": True,
        "how": "When the game asks you to transform, press the accessory button.", "games": r"zok ?zok"},
    "sakura": {
        "name": "Pocket Sakura", "line": "Send points to Sakura Taisen GB", "infrared": SAKURA, "color": True,
        "how": "When the game waits for the Pocket Sakura, press the accessory button.", "games": r"sakura (taisen|wars)"},
    "remote": {
        "name": "TV remote", "line": "For Mission: Impossible and other games that react to a remote", "infrared": TV_REMOTE, "color": True,
        "how": "When the game waits for a signal, press the accessory button.", "games": r"mission.*impossible|kaijin zona"},
    "light": {
        "name": "Bright light", "line": "For Chee-Chai Alien, which catches them with light", "infrared": LIGHT, "color": True,
        "how": "There's always a lamp near the Game Boy's infrared window.", "games": r"chee ?chai"},
    "sonar": {
        "name": "Pocket Sonar", "line": "Bandai's fish finder, looking at a picture", "sonar": True, "picture": True,
        "how": "The sonar sees a picture instead of a lake.", "games": r"pocket sonar|gyogun"},
    "sewing": {
        "name": "Sewing machine", "line": "See the stitches of the Singer Izek and Jaguar machines", "device": SEWING,
        "how": "What the machine would sew is drawn on the screen.", "games": r"izek|raku x ?raku|jaguar|sewing|mishin|mario family"},
    "workboy": {
        "name": "WorkBoy", "line": "Its little keyboard, with a USB one", "device": WORKBOY,
        "how": "Type on a normal keyboard. F1 to F8 are the WorkBoy's own keys.", "games": r"work ?boy"},
}
CHOICES = {
    "pikachu": ("Eon Mail", "Berry", "Bitter Berry", "Great Ball", "Max Repel", "Ether"),
    "sakura": ("1 point", "5 points", "10 points", "25 points"),
    "full": tuple(x.strip() for x in """Alkaline Powered, In Water, Ultra Runner, Aero Power, Ochaapa, Kaizer Edge, King Batter, Crash Car, Cellphone Tiger, Cup Ace,
        Sakanard, Thin Delta, Skateboard Rider, Celery Star, Cleaning Killer, Takoyaki Kid, Chinkoman, Tsukai Stater, Teppangar, Tongararin, Nagashiman, Ninja,
        Plushy-chan, Screw Razor, Nobel Brain, Hard Hammer, Heat Man, Flame Gourmet, Hercules Army, Hot Card, Mr. Muscle, Mist Water, Mushimushi Man, Megaaten,
        Mobile Robot X, Yaki Bird, Utron, Yo-Yo Mask, Radial Road, Remote-Control Man, Ruby Hook, Retro Sounder, Rocket, Wild Sword, Guts Lago, Giniun, Great Fire,
        Gamemark, Gorilla Killa, The Climber, G Shark, Zoom Laser, Zenmai, Elephant Shower, Diamond Mall, Digronyan, Ziza One, Danger Red, Dohatsuten, Balloon,
        Videoja, Boo Boo, Belt Jain, Boat Ron, Perfect Sun, Pinspawn, Press Arm, Pegasus Boy, Pop Thunder, Ndjamenas""".split(",")),
}
# The numbers under the bars of the cards, as GBE+'s author wrote them down: (card, number)
CARDS = {
    "battle space": (("Berserker", "4907981000301"), ("Valkyrie", "4908052808369"), ("Grizzly Bear", "4916911302309"), ("Magic Soldier", "4902776809367"),
                     ("Knight", "4905672306367"), ("Wraith", "4912713004366"), ("Shaman", "4913508504399"), ("Thief", "4918156001351")),
    "famista": (("Home-Run Batter", "8357933639923"), ("Senior Batter", "7814374127798"), ("Swift Batter", "9880692151263"), ("Pitcher", "1414213562177")),
    "kattobi": (("Truck", "4902105002063"), ("Sedan", "4901121110004"), ("Racecar", "4903301160625"), ("Japanese Street Car", "4902888119101"),
                ("4x4 Jeep", "4901780161157")),
    "monster maker": (("Archer Lorian", "9998017308336"), ("Archer Elysice", "9447410810323"), ("Knight Lauren", "9052091324955"),
                      ("Dragon Knight Haagun", "9322158686716"), ("Warrior Diane", "9752412234900"), ("Warrior Tamron", "9362462085911")),
    "bardigun": (("Chakanan", "4580245316402"), ("Chibisshii, Sword", "4900287167419"), ("Chibisshii, Eye Beam", "4901330547479"), ("Chip", "4983164730678"),
                 ("Noise", "4900753335663"), ("Nyaari", "4900363432103"), ("Ralph", "4900758340136"), ("Takora", "4902370501445"), ("Tamappi", "4900269429252")),
}


def loads():
    """Whether this computer can use gameboy.so. Asked in another process, which can't hurt this one."""
    global _loads
    if _loads is None:
        ran = None
        if os.uname().machine == "x86_64" and LIB.is_file():
            ran = subprocess.run([sys.executable, "-c", "import ctypes, sys; ctypes.CDLL(sys.argv[1]).play", str(LIB)], capture_output=True, text=True, check=False)
            if ran.returncode:
                tpak.log("gameboy: " + ran.stderr.strip().rsplit("\n", 1)[-1])
        _loads = bool(ran) and not ran.returncode
    return _loads


_loads = None


def fits(key, game):
    """Whether a game is known to use this accessory. game is one of tpak.scan_gb()."""
    return bool(ACCESSORIES[key]["games"]) and bool(re.search(ACCESSORIES[key]["games"], game["key"]))


def cards_for(key, game):
    """The cards known for a game: [(name, number)]"""
    name = "bardigun" if key == "bardigun" else next((k for k in CARDS if k in game["key"]), "")
    return list(CARDS.get(name, ()))


# ---- barcodes
_LEFT = ("0001101", "0011001", "0010011", "0111101", "0100011", "0110001", "0101111", "0111011", "0110111", "0001011")
_PARITY = ("LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG", "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL")


def full_number(text):
    """The 13 digits of a barcode, or a PakError. 8 and 12 digit ones are the same barcode with zeros in front."""
    digits = re.sub(r"[\s-]", "", text)
    if not re.fullmatch(r"\d{8}|\d{12,13}", digits):
        raise tpak.PakError("Type the numbers under the barcode: 13 of them, or 12 on American products.")
    return digits.zfill(13)


def swipe(number):
    """What the Barcode Taisen reader sends for a barcode: a 1 for every moment on white and a 0 on black."""
    left = _LEFT
    right = ["".join("10"[int(c)] for c in x) for x in left]
    even = [x[::-1] for x in right]
    d = [int(c) for c in number]
    bars = "101" + "".join((left if p == "L" else even)[x] for p, x in zip(_PARITY[d[0]], d[1:7])) + "01010" + "".join(right[x] for x in d[7:]) + "101"
    bits = "1" * 4261 + "".join(("0" if b == "1" else "1") * 15 for b in bars) + "0" * 55 + "1" * 4099
    return int(bits, 2).to_bytes(len(bits) // 8, "big")


# ---- the clock
# Pokemon Gold and others have one. RetroArch's gambatte keeps it in a .rtc file: the moment when the cartridge's clock was zero.
# Others keep 48 bytes at the end of the save, as GBE+ does. So the clock is handed over both ways.
def clock_of(save):
    """The .rtc file next to a save."""
    return Path(save).with_suffix(".rtc")


def with_clock(data, size, rtc, now):
    """The save for GBE+: data with the clock behind it. rtc is what's in the .rtc file."""
    if len(data) >= size + 44:
        return data
    data = data[:size].ljust(size, b"\xff")
    if len(rtc) not in (4, 8):
        return data
    base = int.from_bytes(rtc, "little")
    if not 0 < base <= now + 86400 * 512:
        return data
    since = max(0, now - base)
    days = since // 86400
    regs = struct.pack("<5I", since % 60, since // 60 % 60, since // 3600 % 24, days & 255, (days >> 8 & 1) | (0x80 if days > 511 else 0))
    return data + regs + regs + struct.pack("<Q", now)


def split_clock(new, size, old, rtc):
    """What to write after playing: (save, .rtc or None), both in the form they had before."""
    if len(new) < size + 48 or len(old) >= size + 44:
        return new, None
    seconds, minutes, hours, low, high = struct.unpack("<5I", new[size:size + 20])
    at = struct.unpack("<Q", new[size + 40:size + 48])[0]
    base = at - (seconds + minutes * 60 + hours * 3600 + ((high & 1) << 8 | low) * 86400)
    return new[:size] + old[size:], base.to_bytes(len(rtc) if len(rtc) in (4, 8) else 8, "little")


# ---- printouts
PAPER = ((255, 253, 246), (188, 184, 178), (110, 106, 104), (40, 37, 40))


def printout(files):
    """The rows of dots of prints that belong together: [(rows, before, after)]"""
    out = []
    for data in files:
        if data[:4] == b"TPRT" and len(data) == 8 + data[7] * 16 * 160:
            out.append((data[8:], data[4], data[5]))
    return out


def png(dots, wide=160, scale=4):
    """A picture of dots in the printer's four shades."""
    rows = b"".join((b"\0" + b"".join(bytes(PAPER[v & 3]) * scale for v in dots[y:y + wide])) * scale for y in range(0, len(dots), wide))
    chunk = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", wide * scale, len(dots) // wide * scale, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def sonar_picture(data):
    """A 24-bit BMP of 160 by 96 from grey dots, in the four shades that the sonar knows."""
    shades = (0x00, 0x60, 0xC0, 0xFF)
    rows = b"".join(b"".join(bytes([shades[v >> 6]] * 3) for v in data[y * 160:y * 160 + 160]) for y in reversed(range(96)))
    return b"BM" + struct.pack("<IHHI", 54 + len(rows), 0, 0, 54) + struct.pack("<IiiHHIIiiII", 40, 160, 96, 1, 24, 0, len(rows), 2835, 2835, 0, 0) + rows


def webcams():
    """[(device, name)] of the cameras here."""
    found = []
    for path in sorted(glob.glob("/sys/class/video4linux/video*"), key=lambda p: int(re.sub(r"\D", "", Path(p).name) or 0)):
        with contextlib.suppress(OSError):
            if (Path(path) / "index").read_text().strip() == "0" and os.access("/dev/" + Path(path).name, os.R_OK | os.W_OK):
                found.append(("/dev/" + Path(path).name, (Path(path) / "name").read_text().strip()))
    return found


def free_ports():
    """Two numbers for the linked Game Boys to talk through, with 32 free ones after each. The first is the lower one."""
    for base in range(21000 + os.getpid() % 200 * 100, 60000, 100):
        try:
            for port in range(base, base + 64):
                with socket.socket() as s:
                    s.bind(("127.0.0.1", port))
            return base, base + 32
        except OSError:
            continue
    raise tpak.PakError("The Game Boys couldn't be linked.")


class Session:
    """A game being played, on one to four Game Boys. games: [(rom, system)]; two Game Boys need a save each, so the 4-player
    adapter's extra players may have None as their system: they play without one."""

    def __init__(self, key, games, item=0, number="", picture=None, webcam="", sound=True):
        self.key, self.what, self.games = key, ACCESSORIES[key], list(games)
        self.boys, self.saves, self.paper, self.pictures, self.ended = [], [], {}, [], False
        tpak.not_playing("start this one")
        if not loads():
            raise tpak.PakError(f"This {tpak.OS} can't run the Game Boy for accessories. It needs a PC (x86_64).")
        shutil.rmtree(RUN, ignore_errors=True)
        RUN.mkdir(parents=True)
        KEEP.mkdir(parents=True, exist_ok=True)
        carts = [tpak.ready_cart(rom) for rom, _ in self.games]
        if len(self.games) > 1:
            mine, theirs = free_ports()
        huc = self.what.get("infrared") == IR_PORT and any(info["kind"] in (0xFE, 0xFF) for _, info in carts)
        if self.what.get("infrared") == IR_PORT and not huc and not all(info["color"] for _, info in carts):
            raise tpak.PakError("Infrared needs a Game Boy Color game. The first Game Boy didn't have it.")
        if huc and not all(info["kind"] in (0xFE, 0xFF) for _, info in carts):
            raise tpak.PakError("These two games use different kinds of infrared, so they can't see each other.")
        self.at_start = []
        for n, ((rom, system), (cart, info)) in enumerate(zip(self.games, carts)):
            folder = RUN / str(n)
            folder.mkdir()
            with zipfile.ZipFile(DATA) as z:
                z.extractall(folder)
            save = tpak.save_file(rom, system) if system else None
            work, size = folder / "game.sav", 0x100 if info["kind"] == 0x22 else info["ram"]
            if save and save.exists():
                tpak.backup(save, f"{system}/{save.stem}")
                old = save.read_bytes()
                rtc = clock_of(save).read_bytes() if clock_of(save).is_file() else b""
                work.write_bytes(with_clock(old, size, rtc, int(time.time())) if info["kind"] in (0x0F, 0x10) else old)
            self.at_start.append(tpak.digest(save) if save else None)
            self.saves.append({"save": save, "work": work, "size": size, "clock": info["kind"] in (0x0F, 0x10), "seen": work.stat().st_mtime_ns if work.exists() else 0})
            if key == "turbo" and (KEEP / "turbo_file_gb.sav").exists():
                shutil.copy(KEEP / "turbo_file_gb.sav", folder / "turbo_file_gb.sav")
            shared = open(folder / "shared", "w+b")
            shared.truncate(ctypes.sizeof(Shared))
            memory = mmap.mmap(shared.fileno(), ctypes.sizeof(Shared))
            shared.close()
            s = Shared.from_buffer(memory)
            s.version, s.player, s.players, s.volume = 1, n, len(self.games), 128 if sound and not n else 0
            s.device, s.infrared, s.item = self.what.get("device", 0), self.what.get("infrared", 0), item
            s.huc, s.finger_pad, s.sonar = huc, bool(self.what.get("finger")), bool(self.what.get("sonar"))
            if len(self.games) > 1:
                s.port_mine, s.port_theirs = (mine, theirs) if not n else (theirs, mine)
                if huc:
                    s.port_mine = s.port_theirs = mine
            s.rom, s.save, s.folder = os.fsencode(str(self.short(cart, folder))), os.fsencode(str(work)), os.fsencode(f"{folder}/")
            if self.what.get("barcode"):
                number = full_number(number)
                (folder / "card.bin").write_bytes(swipe(number) if key == "bardigun" else number.encode())
                s.card = os.fsencode(str(folder / "card.bin"))
            if picture and key == "sonar":                      # 160 x 96 grey dots
                (folder / "picture.bmp").write_bytes(sonar_picture(picture))
                s.picture = os.fsencode(str(folder / "picture.bmp"))
            s.webcam = os.fsencode(webcam)
            if picture and key == "camera":                     # 128 x 112 grey dots
                s.photo[:] = picture
                s.photo_ready = 1
            code = "import ctypes, sys; sys.exit(ctypes.CDLL(sys.argv[1]).play(sys.argv[2].encode()))"
            env = {**os.environ, "SDL_VIDEODRIVER": "dummy"}
            out = open(folder / "log", "wb")
            process = subprocess.Popen([sys.executable, "-c", code, str(LIB), str(folder / "shared")], env=env, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            out.close()
            self.boys.append({"s": s, "process": process, "prints": 0, "folder": folder})
        self.checked = time.monotonic()
        tpak.log(f"accessory {key}: " + ", ".join(str(rom) for rom, _ in self.games))

    @staticmethod
    def short(cart, folder):
        """GBE+ goes by the end of the name, and a long path wouldn't fit."""
        link = folder / ("game.gbc" if tpak.gb_header(cart)["color"] else "game.gb")
        try:
            os.symlink(Path(cart).resolve(), link)
        except OSError:
            shutil.copy(cart, link)
        return link

    def wait(self, on):
        """Pause. Linked Game Boys go on, because each would think that the others were gone."""
        if len(self.boys) == 1:
            self.boys[0]["s"].pause = on

    def swap(self, item=None, number=None, picture=None):
        """Another gift, card or picture, while the game goes on."""
        for boy in self.boys:
            if item is not None:
                boy["s"].item = item
            if number is not None:
                number = full_number(number)
                (boy["folder"] / "card.bin").write_bytes(swipe(number) if self.key == "bardigun" else number.encode())
                boy["s"].reload += 1
            if picture is not None and self.key == "camera":
                boy["s"].photo[:] = picture
                boy["s"].photo_ready = 1

    def tick(self):
        """Look after everything that isn't the picture. Call it a few times a second. False when it's over."""
        for n, boy in enumerate(self.boys):
            while boy["prints"] < boy["s"].prints:
                boy["prints"] += 1
                with contextlib.suppress(OSError):
                    self.printed(n, (boy["folder"] / f"print{n}-{boy['prints']}.dots").read_bytes())
        if time.monotonic() - self.checked > 2:
            self.checked = time.monotonic()
            self.keep_saves()
        return all(boy["process"].poll() is None for boy in self.boys)

    def printed(self, n, data):
        """Prints without paper feed after them belong together."""
        for dots, before, after in printout([data]):
            if before or n not in self.paper:
                self.paper[n] = b""
            self.paper[n] += dots
            if after:
                self.finish_paper(n)

    def finish_paper(self, n):
        dots = self.paper.pop(n, b"")
        if dots:
            name = re.sub(r"[^\w ().-]", "", tpak.nice(self.games[n][0])).strip()
            path = tpak.PHOTOS / f"{name} print {time.strftime('%Y-%m-%d %H.%M.%S')}.png"
            more = 2
            while path.exists():
                path = path.with_name(re.sub(r"( \(\d+\))?\.png$", f" ({more}).png", path.name))
                more += 1
            tpak.write_atomic(path, png(dots))
            self.pictures.append((str(path), dots))

    def keep_saves(self):
        """Put what the game saved in its normal save."""
        for (rom, system), x in zip(self.games, self.saves):
            if not x["save"] or not x["work"].exists() or x["work"].stat().st_mtime_ns == x["seen"]:
                continue
            seen, new = x["work"].stat().st_mtime_ns, x["work"].read_bytes()
            if len(new) < x["size"]:
                continue
            old = x["save"].read_bytes() if x["save"].exists() else b""
            rtc = clock_of(x["save"]).read_bytes() if clock_of(x["save"]).is_file() else b""
            data, clock = split_clock(new, x["size"], old, rtc) if x["clock"] else (new[:x["size"]] + old[x["size"]:], None)
            x["save"].parent.mkdir(parents=True, exist_ok=True)
            if data != old:
                tpak.write_atomic(x["save"], data)
            if clock and clock != rtc:
                tpak.write_atomic(clock_of(x["save"]), clock)
            x["seen"] = seen

    def stop(self):
        """Quit, with everything saved. Returns what went wrong, or None."""
        if self.ended:
            return None
        self.ended, wrong = True, None
        for boy in self.boys:
            boy["s"].stop = 1
        for n, boy in enumerate(self.boys):
            try:
                boy["process"].wait(20)
            except subprocess.TimeoutExpired:
                boy["process"].kill()
                boy["process"].wait()
            if boy["process"].returncode or boy["s"].state == 4:
                with contextlib.suppress(OSError):
                    tpak.log(f"accessory game {n + 1} ended with {boy['process'].returncode}: " + (boy["folder"] / "log").read_text(errors="replace")[-1500:])
                wrong = "The Game Boys couldn't be linked. Try again." if boy["s"].message == b"link" else wrong or "The game stopped by itself. Your save is as it was a few seconds before."
        self.tick()
        for n in list(self.paper):
            self.finish_paper(n)
        self.keep_saves()
        tpak.log(f"accessory {self.key} ended: " + "; ".join("%d frames, linked %d, prints %d, swipes %d, camera %d" % (
            b["s"].frame, b["s"].linked, b["s"].prints, b["s"].swipes, b["s"].camera) for b in self.boys))
        if self.key == "turbo" and (RUN / "0/turbo_file_gb.sav").exists():
            tpak.write_atomic(KEEP / "turbo_file_gb.sav", (RUN / "0/turbo_file_gb.sav").read_bytes())
        self.old_states()
        return wrong

    def old_states(self):
        """No old save state may undo what happened here, on either console."""
        with tpak.locked():
            state = tpak.load_state()
            for (rom, system), before in zip(self.games, self.at_start):
                save = tpak.save_file(rom, system) if system else None
                if not save or tpak.digest(save) == before:
                    continue
                tpak.park_auto_state(system, rom, "save changed with an accessory")
                for n64, link in state["links"].items():
                    if any(os.path.realpath(c["gb"]) == os.path.realpath(rom) for c in tpak.carts_in(link).values()):
                        tpak.park_auto_state("n64", n64, "save changed with an accessory")
                        if link["mode"] == "copy":
                            tpak.sync_save(n64, link)
            tpak.save_state(state)
