#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TPak2Game for Batocera: links, save syncing, backups and settings.

How it works
  Mupen64Plus-Next loads "<n64 rom>.gb" and "<n64 rom>.sav" as the cartridge in
  player 1's Transfer Pak. This makes those two names symlinks: one to the Game
  Boy ROM, one to the save that the Game Boy emulator itself uses. Both consoles
  then read and write the same file. On a drive without symlinks (exFAT, NTFS)
  it keeps a copy instead and syncs it before and after every game.

Players 2 to 4
  That core has one cartridge for all four paks, so a game with more than one goes to
  Batocera's standalone Mupen64Plus. See "up to four players" below.
"""
import configparser
import contextlib
import fcntl
import functools
import glob
import hashlib
import io
import json
import math
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

import camera
import esmenu
import hippos
import mempak
import pokesave
import pokewhere
import realpak
from guide import EXCLUSIVE_RULES, REGIONS
from n64db import N64_CRC
from realpak import PakError

USERDATA = Path(os.environ.get("TPAK_USERDATA", "/userdata"))
LIBRETRO = Path(os.environ.get("TPAK_LIBRETRO", "/usr/lib/libretro"))
OS = hippos.NAME
HERE = Path(__file__).resolve().parent
HOME = USERDATA / "system" / "add-ons" / "tpak2game"
SERVICE = USERDATA / "system" / "services" / "tpak2game"
OLD_HOME = USERDATA / "system" / "transfer-pak"          # where versions before the move lived
ROMS, SAVES = USERDATA / "roms", USERDATA / "saves"
CONF = USERDATA / "system" / ("hippos.conf" if hippos.ON else "batocera.conf")
STATE, CARTS, BACKUPS = HOME / "state.json", HOME / "carts", HOME / "backups"
PICTURES = HOME / "cartridges"
LOG = USERDATA / "system" / "logs" / "tpak2game.log"
REAL = HOME / "real-cartridges"
PAKS = HOME / "memory-paks"
FILM = HOME / "camera"
PHOTOS = USERDATA / "screenshots"
KEEP_BACKUPS = 20
ARCHIVES = (".zip", ".7z")
SETTINGS = {
    "emulator": esmenu.EMULATOR,
    "core": esmenu.BASE,
    "mupen64plus-pak1": "transfer",
}
RAM_SIZES = {1: 0x800, 2: 0x2000, 3: 0x8000, 4: 0x20000, 5: 0x10000}
BATTERY_TYPES = {0x03, 0x06, 0x09, 0x0D, 0x0F, 0x10, 0x13, 0x1B, 0x1E, 0x22, 0xFC, 0xFE, 0xFF}

# Which Game Boy games go with which N64 game (matched on ROM title + file name)
_GEN1 = r"pokemon.*(red|blue|green|yellow)|pocket monsters.*(aka|ao|midori|pikachu|red|blue|green|yellow)"
_GEN2 = r"pokemon.*(gold|silver|crystal|gld|slv)|pm crystal|pocket monsters.*(kin|gin|crystal|gold|silver)"
GB_RULES = {
    "gen1": _GEN1,
    "stadium0": _GEN1,
    "gen12": _GEN1 + "|" + _GEN2,
    "pd": r"perfect dark",
    "golf": r"mario ?golf",
    "tennis": r"mario ?tennis",
    "mickey": r"mickey.*speedway",
    "choro": r"choro ?q",
    "pawa1": r"power pro kun|pawapuro|powerpro",
    "pawa2": r"power pro kun|pawapuro|powerpro",
    "nushi2": r"nushi tsuri",
    "nushi4": r"nushi tsuri",
    "puyo": r"puyo puyo",
    "robopon": r"robopon|robot ponko",
    "bdaman": r"b daman",
    "srt": r"super robot|link battler",
    "beast": r"beast wars",
    "camera": r"camera",
    "densha": r"densha",
    "any": r"",
}
# Same games by file name, to explain a ROM version that the core doesn't know
N64_NAMES = re.compile(
    r"(pokemon|pocket monsters) stadium|perfect dark|mario (golf|tennis)|mickey.*speedway"
    r"|robot ponko|nushi tsuri|b daman|super robot taisen|puyo puyo.*party|beast wars|choro ?q|ultraman battle"
)


# Which pairing a file name points to, for an N64 game that can't be read yet (.7z). First match wins.
NAME_RULES = (
    (r"(pokemon|pocket monsters) stadium (2|gold|kin|gin|g s|gs)", "gen12"), (r"(pokemon|pocket monsters) stadium", "gen1"),
    (r"perfect dark", "pd"), (r"mario golf", "golf"), (r"mario tennis", "tennis"), (r"mickey.*speedway", "mickey"),
    (r"robot ponko", "robopon"), (r"nushi tsuri.*shiokaze", "nushi4"), (r"nushi tsuri", "nushi2"), (r"b daman", "bdaman"),
    (r"super robot taisen", "srt"), (r"puyo puyo.*party", "puyo"), (r"beast wars", "beast"), (r"choro ?q", "choro"),
    (r"ultraman battle", "any"),
)


def guess_rule(path, region):
    """The pairing by name. Japan's own Stadium 2 is the game that the rest of the world got as Stadium 1."""
    name = norm(Path(path).stem)
    if region == "Japan" and re.search(r"(pokemon|pocket monsters) stadium 2", name):
        return "gen1"
    return next((rule for pattern, rule in NAME_RULES if re.search(pattern, name)), None)


def kid_mode():
    """Whether the game menu is in its Kid mode. It writes that down as soon as it changes."""
    try:
        text = (USERDATA / "system/configs/emulationstation/es_settings.cfg").read_text("utf-8", "replace")
    except OSError:
        return False
    return re.search(r'<string\s+name="UIMode"\s+value="Kid"', text) is not None


def log(msg):
    with contextlib.suppress(OSError):
        LOG.parent.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 200_000:
            LOG.replace(LOG.with_suffix(".old"))
        with LOG.open("a", encoding="utf-8", errors="replace") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


# ---------------------------------------------------------------- small helpers
def norm(text):
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def nice(path):
    """File name without extension or dump tags."""
    stem = Path(path).stem
    return re.sub(r"\s*[\(\[][^\)\]]*[\)\]]", "", stem).strip() or stem


# Words between brackets that say which dump it is. Anything else, such as "(Rick)", tells copies apart.
DUMP_TAGS = re.compile(
    r"usa|us|u|europe|e|eu|japan|j|jp|world|w|ue|ju|jue|uk|france|f|germany|g|spain|s|italy|i|australia|a|korea|k|asia|"
    r"(en|fr|de|es|it|nl|pt|sv|no|da|fi|ja|zh|ko)([-+][a-z-]+)?|m\d+|rev ?\w+|v[\d.]+|sgb.*|gbc?.*|cgb.*|rumble.*|beta.*|proto.*|"
    r"unl|c|np|virtual console.*|alt.*|\W*", re.I)


def copy_name(path):
    """What a person added to tell copies apart: "Rick" in "Pokemon Blue (USA) (Rick)"."""
    tags = re.findall(r"\(([^()]*)\)", Path(path).stem)
    return " ".join(tag.strip() for tag in tags if not all(DUMP_TAGS.fullmatch(w.strip()) for w in tag.split(",")))


def label(path):
    """The name to show for a cartridge: without dump tags, but with a person's own."""
    who = copy_name(path)
    return f"{nice(path)} ({who})" if who else nice(path)


def digest(path):
    try:
        return hashlib.sha1(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def write_atomic(path, data):
    """Replace a file's content. Follows symlinks, so a link stays a link."""
    path = Path(os.path.realpath(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tpak-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        with contextlib.suppress(OSError):
            os.chmod(tmp, path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


@contextlib.contextmanager
def locked():
    HOME.mkdir(parents=True, exist_ok=True)
    with open(HOME / ".lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def load_state():
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        state = {}
    except (OSError, ValueError):
        log("state.json was unreadable; kept a copy as state.bad.json")
        with contextlib.suppress(OSError):
            shutil.copy(STATE, HOME / "state.bad.json")
        state = {}
    links = state.get("links", {})
    state["links"] = {n64: link for n64, link in links.items() if link.get("mode") in ("symlink", "copy")}
    return state


def save_state(state):
    write_atomic(STATE, json.dumps(state, indent=2, ensure_ascii=False).encode("utf-8", "surrogateescape"))


def set_options(**options):
    with locked():
        state = load_state()
        state.update(options)
        save_state(state)


# ---------------------------------------------------------------- batocera.conf
def conf_edit(changes):
    """Set {key: value} in batocera.conf (None removes). Returns the old values."""
    with contextlib.ExitStack() as stack:
        with contextlib.suppress(OSError):  # the lock batocera-settings-set uses
            lock = stack.enter_context(open(CONF.with_name(f".{CONF.name}.lock") if hippos.ON else "/var/run/knulli-settings-set.lock", "a"))
            fcntl.flock(lock, fcntl.LOCK_EX)
        raw = CONF.read_bytes() if CONF.exists() else b""
        lines = raw.split(b"\n")
        if lines and lines[-1] == b"":
            lines.pop()
        old = {}
        for key, value in changes.items():
            prefix = os.fsencode(key) + b"="
            hits = [i for i, line in enumerate(lines) if line.startswith(prefix)]
            old[key] = os.fsdecode(lines[hits[-1]][len(prefix):].strip()) if hits else None
            for i in reversed(hits):
                del lines[i]
            if value is not None:
                lines.append(prefix + os.fsencode(value))
        new = b"\n".join(lines) + b"\n"
        if new != raw:
            write_atomic(CONF, new)
        return old


def conf_get(key):
    prefix = os.fsencode(key) + b"="
    try:
        hits = [line[len(prefix):] for line in CONF.read_bytes().splitlines() if line.startswith(prefix)]
    except OSError:
        return None
    return os.fsdecode(hits[-1].strip()) if hits else None


def cart_key(n64, player=1):
    return conf_keys(n64)["core"].removesuffix("core") + esmenu.OPTION + ("" if player == 1 else str(player))


def conf_keys(n64):
    name = Path(n64).name.replace("=", "").replace("#", "")
    return {opt: f'n64["{name}"].{opt}' for opt in SETTINGS}


# ---------------------------------------------------------------- reading ROMs
def seven_zip():
    return next((t for t in ("7zr", "7z", "7za") if shutil.which(t)), None)


def zip_member(archive, exts):
    with zipfile.ZipFile(archive) as z:
        found = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith(exts)]
        return max(found, key=lambda i: i.file_size) if found else None


def head(path, size, exts):
    """First bytes of a ROM, looking inside a .zip. None when it can't be read."""
    path = Path(path)
    try:
        if path.suffix.lower() == ".zip":
            member = zip_member(path, exts)
            if not member:
                return None
            with zipfile.ZipFile(path) as z, z.open(member) as f:
                return f.read(size)
        if path.suffix.lower() == ".7z":
            return None
        with path.open("rb") as f:
            return f.read(size)
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return None


N64_EXTS, GB_EXTS = (".z64", ".n64", ".v64"), (".gb", ".gbc")


N64_REGIONS = {"J": "Japan", "E": "USA", "N": "USA", **dict.fromkeys("PDFISUXYHLW", "Europe")}
REGION_TAGS = (
    ("Japan", r"japan|j|ja|jp"), ("USA", r"usa|u|us|ue|world|w|canada|australia, usa"),
    ("Europe", r"europe|e|eu|ue|world|w|germany|g|france|f|spain|s|italy|i|uk|australia|netherlands|sweden|scandinavia"),
)


def tagged_regions(path):
    """Regions named in the file name, such as "(USA, Europe)". Empty when it doesn't say."""
    words = {w.strip().lower() for tag in re.findall(r"[(]([^)]*)[)]", Path(path).stem) for w in tag.split(",")}
    return {region for region, names in REGION_TAGS if words & set(names.split("|"))}


def n64_header(path):
    data = head(path, 0x40, N64_EXTS)
    if not data or len(data) < 0x40:
        return None
    magic = data[:4]
    if magic == b"\x37\x80\x40\x12":
        data = b"".join(data[i:i + 2][::-1] for i in range(0, 0x40, 2))
    elif magic == b"\x40\x12\x37\x80":
        data = b"".join(data[i:i + 4][::-1] for i in range(0, 0x40, 4))
    elif magic != b"\x80\x37\x12\x40":
        return None
    return {"crc": data[0x10:0x18].hex().upper(), "region": N64_REGIONS.get(chr(data[0x3E])), "code": data[0x3B:0x3F].decode("latin-1")}


def gb_header(path):
    data = head(path, 0x150, GB_EXTS)
    if not data or len(data) < 0x150:
        return None
    cart = data[0x147]
    ram = 0x200 if cart in (0x05, 0x06) else RAM_SIZES.get(data[0x149], 0)
    if cart == 0xFC:
        ram = 0x20000
    return {
        "title": data[0x134:0x143].split(b"\0")[0].decode("ascii", "replace"),
        "ram": ram if cart in BATTERY_TYPES else 0,
        "kind": cart,
        "japan": data[0x14A] == 0,
        "color": data[0x143] in (0x80, 0xC0),
        "color_only": data[0x143] == 0xC0,
        # the check a real Game Boy does at power-on: a mismatch means a damaged or fake ROM
        "good": (-sum(data[0x134:0x14D]) - 25) & 0xFF == data[0x14D],
    }


def walk(folder, exts):
    for base, dirs, files in os.walk(folder, followlinks=True):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in ("images", "videos", "manuals", "media"))
        for name in files:
            if name.lower().endswith(exts) and not name.startswith("."):
                yield Path(base) / name


def n64_game(path):
    """What the screens need to know about one N64 ROM."""
    path = Path(path)
    info = n64_header(path)
    rule = N64_CRC.get(info["crc"]) if info else None
    region = info["region"] if info else None
    if not region:
        tags = tagged_regions(path)
        region = next(iter(tags)) if len(tags) == 1 else None
    return {
        "path": str(path), "name": nice(path), "rule": rule, "readable": info is not None,
        "pairs": rule or (guess_rule(path, region) if info is None else None),       # what to list cartridges by
        "region": region, "exclusive": rule in EXCLUSIVE_RULES, "archive": path.suffix.lower() in ARCHIVES,
    }


def scan_n64():
    games = []
    for path in walk(ROMS / "n64", N64_EXTS + ARCHIVES):
        game = n64_game(path)
        if game["rule"] or N64_NAMES.search(norm(path.stem)):
            games.append(game)
    return games


def in_region(game, region, japan_extras):
    """Whether an N64 game belongs on this region's list. One that doesn't say is always shown."""
    if game["region"] in (None, region):
        return True
    return region != "Japan" and japan_extras and game["region"] == "Japan" and game["exclusive"]


def guess_region(games):
    """The region most of the N64 games are from."""
    found = [g["region"] for g in games]
    return max(REGIONS, key=found.count)


def gb_game(path, system):
    path = Path(path)
    info = gb_header(path) or {}
    return {
        "path": str(path), "name": label(path), "system": system,
        "title": info.get("title", ""), "japan": info.get("japan"), "tags": tagged_regions(path),
        "color": info.get("color", system == "gbc"), "color_only": info.get("color_only", system == "gbc"), "ram": info.get("ram"),
        "key": norm(info.get("title", "") + " " + path.stem),
    }


def scan_gb():
    games = [gb_game(path, system) for system in ("gb", "gbc") for path in walk(ROMS / system, GB_EXTS + ARCHIVES)]
    return sorted(games, key=lambda g: norm(g["name"]))


# ScreenScraper, asked through the relay that holds the developer login. Nothing secret is in this file.
RELAY = os.environ.get("TPAK_RELAY", "https://ps5bato-log-relay.rmachnowski2000.workers.dev") + "/transferpak/screenscraper/"
SS_SYSTEMS = {"n64": 14, "gb": 9, "gbc": 10}
SS_REGIONS = {"USA": ("us", "ame", "wor", "eu", "uk"), "Europe": ("eu", "uk", "wor", "fr", "de", "sp", "it", "us"),
              "Japan": ("jp", "asi", "wor")}
MAX_PICTURE = 8_000_000


def ask_relay(url, limit, again=True):
    request = urllib.request.Request(url, headers={"X-Transfer-Pak": "screenscraper-1", "User-Agent": "transfer-pak-batocera/1"})
    try:
        with urllib.request.urlopen(request, timeout=40) as reply:
            data = reply.read(limit + 1)
    except urllib.error.HTTPError as e:
        if e.code == 429 and again:                            # too fast: wait, then once more
            time.sleep(float(os.environ.get("TPAK_WAIT", 8)))
            return ask_relay(url, limit, False)
        if e.code in (429, 430, 431):
            raise PakError("ScreenScraper's limit for today is used up. Try again tomorrow; the pictures you already have are kept.") from None
        if e.code == 404:
            return None                                        # the site doesn't know this game
        if e.code in (401, 423):
            raise PakError("ScreenScraper is closed or too busy at the moment. Try again later.") from None
        if e.code in (403, 426):
            raise PakError("ScreenScraper refused the relay's login or this app's name. The relay's settings need a look.") from None
        if e.code == 503:
            raise PakError("ScreenScraper isn't set up on the relay yet.") from None
        raise PakError(f"The picture site answered with error {e.code}. Try again later.") from None
    except (OSError, ValueError) as e:
        log(f"relay: {e!r}")
        raise PakError("The picture site can't be reached. Check that this computer is online.") from None
    return data if len(data) <= limit else None


def fingerprint(path):
    """(crc, md5, sha1, size) of the ROM itself: unpacked, and in the byte order that databases list."""
    exts = N64_EXTS if ROMS / "n64" in Path(path).parents else GB_EXTS
    if Path(path).suffix.lower() == ".7z":
        return None
    try:
        if Path(path).suffix.lower() == ".zip":
            member = zip_member(path, exts)
            if not member:
                return None
            with zipfile.ZipFile(path) as z:
                data = z.read(member)
        else:
            data = Path(path).read_bytes()
    except (OSError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return None
    if exts is N64_EXTS and data[:4] in (b"\x37\x80\x40\x12", b"\x40\x12\x37\x80"):
        import array
        words = array.array("H" if data[0] == 0x37 else "I", data[:len(data) & ~3])
        words.byteswap()
        data = words.tobytes()
    return f"{zlib.crc32(data):08X}", hashlib.md5(data).hexdigest().upper(), hashlib.sha1(data).hexdigest().upper(), len(data)


# Cartridge pictures that ScreenScraper lacks, from a private repository that the same relay reads
ART_MARK = {"X-Transfer-Pak": "artwork-1", "User-Agent": "transfer-pak-batocera/1"}
ART_FILE = re.compile(r"(n64|gb|gbc)/([^/]+)/cartridge(?:-(us|eu|jp))?\.(?:png|jpe?g)", re.I)
ART_REGIONS = {"USA": "us", "Europe": "eu", "Japan": "jp"}


def ask_artwork(page, limit):
    """One answer from the app's own artwork, or None. It's an extra, so a problem with it never stops ScreenScraper."""
    address = RELAY.replace("/screenscraper/", "/artwork/") + page
    try:
        with urllib.request.urlopen(urllib.request.Request(address, headers=ART_MARK), timeout=20) as reply:
            data = reply.read(limit + 1)
    except (OSError, ValueError) as e:
        log(f"own artwork: {e!r}")
        return None
    return data if len(data) <= limit else None


def own_artwork():
    """{(system, game's name, region or ""): file}: the app's own cartridge pictures."""
    try:
        files = json.loads(ask_artwork("list", 2_000_000) or b"{}")["files"]
        found = [(ART_FILE.fullmatch(name), name) for name in files]
    except (ValueError, KeyError, TypeError):
        return {}
    return {(m[1].lower(), norm(m[2]), (m[3] or "").lower()): name for m, name in found if m}


def own_picture(own, path, system, region):
    """The app's own picture of this game: of its region, or one for every region."""
    systems = (system,) if system == "n64" else (system, "gbc" if system == "gb" else "gb")      # people mix those two folders
    name = next((own[key] for s in systems for r in (ART_REGIONS.get(region, "us"), "") if (key := (s, norm(nice(path)), r)) in own), None)
    return ask_artwork("file/" + urllib.parse.quote(name), MAX_PICTURE) if name else None


def keep_picture(path, system, picture):
    """Put a picture in the app's own folder. False when it isn't one."""
    ext = next((e for magic, e in ((b"\x89PNG", ".png"), (b"\xff\xd8\xff", ".jpg")) if picture and picture.startswith(magic)), None)
    if ext:
        write_atomic(PICTURES / system / (path.stem + ext), picture)
    return bool(ext)


def fetch_picture(path, region, own=None):
    """Get one cartridge picture into the app's own folder. True when there was one. own: what own_artwork() gave."""
    path = Path(path)
    system = next(s for s in SS_SYSTEMS if ROMS / s in path.parents)
    if own and keep_picture(path, system, own_picture(own, path, system, region)):
        return True
    asked = {"output": "json", "systemeid": SS_SYSTEMS[system], "romtype": "rom", "romnom": path.name}
    found = fingerprint(path)
    if found:
        asked.update(crc=found[0], md5=found[1], sha1=found[2], romtaille=found[3])
    answer = ask_relay(RELAY + "jeuInfos.php?" + urllib.parse.urlencode(asked), 6_000_000)
    if answer is None:
        return False
    try:
        medias = json.loads(answer)["response"]["jeu"]["medias"]
    except (ValueError, KeyError, TypeError):
        if b"log relay" in answer[:200]:
            raise PakError("The relay needs its new code before it can hand out cartridge pictures.") from None
        return False
    order = SS_REGIONS.get(region) or SS_REGIONS["USA"]
    carts = [m for m in medias if isinstance(m, dict) and m.get("type") == "support-2D" and str(m.get("url", "")).startswith(RELAY)]
    carts.sort(key=lambda m: order.index(m.get("region")) if m.get("region") in order else len(order))
    if not carts:
        return False
    picture = ask_relay(carts[0]["url"] + "&maxwidth=640&maxheight=640", MAX_PICTURE)
    return keep_picture(path, system, picture)


def missing_pictures(n64, gb, art):
    """[(path, region)]: Transfer Pak games, and the cartridges that go with them, that have no picture."""
    rules = [r for r in GB_RULES if r != "any"]
    links = load_state()["links"].values()
    linked = {link["gb"] for link in links} | {cart["gb"] for link in links for cart in link.get("players", {}).values()}
    games = [(g["path"], g["region"]) for g in n64 if g["rule"]]
    for x in gb:
        if x["path"] in linked or any(fits(r, x) for r in rules):
            tags = [r for r in REGIONS if r in x["tags"]]
            games.append((x["path"], "Japan" if x["japan"] else tags[0] if tags else "USA"))
    return [(path, region) for path, region in games if not find_art(art, path)]


MENU = os.environ.get("TPAK_MENU", "http://127.0.0.1:1234")


def show_in_menu(rom):
    """Give the menu the app's cartridge picture for a game that has none there. The menu keeps the picture with its others and
    writes gamelist.xml itself, so this never touches that file. True when it took one; an OSError when the menu can't be reached."""
    rom = Path(rom)
    system = next(s for s in SS_SYSTEMS if ROMS / s in rom.parents)
    picture = next((PICTURES / system / (rom.stem + e) for e in (".png", ".jpg", ".jpeg") if (PICTURES / system / (rom.stem + e)).is_file()), None)
    if not picture:
        return False
    game = f"{MENU}/systems/{system}/games/{hashlib.md5(os.fsencode(str(rom))).hexdigest()}"
    try:
        with urllib.request.urlopen(game, timeout=10) as reply:
            if json.load(reply).get("cartridge"):              # the player's own stays
                return False
        kind = "image/png" if picture.suffix == ".png" else "image/jpeg"
        urllib.request.urlopen(urllib.request.Request(f"{game}/media/cartridge", picture.read_bytes(), {"Content-Type": kind}), timeout=20).close()
    except urllib.error.HTTPError as e:
        if e.code == 404:                                      # not in the menu's list
            return False
        raise
    except ValueError:
        return False
    return True


def pictures_to_menu(games, stopped=lambda: False):
    """Do that for all of these games. Returns how many the menu took."""
    count = 0
    try:
        for path in games:
            if stopped():
                break
            count += show_in_menu(path)
    except OSError as e:
        log(f"pictures to the menu: {e!r}")
        raise PakError("The game menu didn't answer, so the pictures aren't in its list yet. Try again after restarting it.") from None
    if count:
        log(f"{count} cartridge pictures given to the menu")
    return count


IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
CART_FOLDERS = {"cartridge", "cartridges", "cart", "carts", "support", "supports", "physicalmedia", "support-2d", "support2d"}


def scan_art():
    """The player's own cartridge pictures: {(system, file stem): path}. Only ever reads.

    First the <cartridge> pictures in gamelist.xml, then files in the ROM folders that are named
    like Batocera's ("Game-cartridge.png") or that sit in a folder of cartridge pictures."""
    art = {}
    for system in ("n64", "gb", "gbc"):
        folder = ROMS / system
        for base, dirs, files in os.walk(folder):
            in_carts = Path(base).name.lower() in CART_FOLDERS
            for name in files:
                stem, ext = os.path.splitext(name)
                named = re.fullmatch(r"(.+)[-_](?:cartridge|cart)", stem, re.I)
                if ext.lower() in IMAGE_EXTS and (named or in_carts):
                    art[system, named[1] if named else stem] = os.path.join(base, name)
        try:
            root = ET.parse(folder / "gamelist.xml").getroot()
        except (OSError, ET.ParseError):
            continue
        for game in root.iter("game"):
            name = (game.findtext("cartridge") or "").strip()
            file = folder / name.removeprefix("./").replace("~/", str(USERDATA / "system") + "/")
            if name and file.is_file():
                art[system, Path(game.findtext("path") or "").stem] = str(file)
    return art


def find_art(art, path):
    """The cartridge picture for one game, or None. One dropped in the app's own folder wins."""
    path = Path(path)
    system = next((s for s in ("n64", "gb", "gbc") if ROMS / s in path.parents), "")
    who = copy_name(path)
    original = re.sub(r"\s+", " ", path.stem.replace(f"({who})", "")).strip() if who else path.stem     # a copy looks like its original
    stems = list(dict.fromkeys((path.stem, original, nice(path))))
    for stem in stems:
        for folder in (PICTURES / system, PICTURES):
            for ext in IMAGE_EXTS:
                if (folder / (stem + ext)).is_file():
                    return str(folder / (stem + ext))
    return next((art[system, stem] for stem in stems if (system, stem) in art), None)


def fits(rule, gb):
    return bool(rule) and re.search(GB_RULES[rule], gb["key"]) is not None


def same_region(region, gb):
    """Whether a cartridge is from the N64 game's region. The ROM says Japan or not;
    USA and Europe are told apart by the file name, when it says."""
    if region is None:
        return True
    if gb["japan"] is not None and gb["japan"] != (region == "Japan"):
        return False
    return region in gb["tags"] or not gb["tags"] or (gb["japan"] is not None and region == "Japan")


def extract(archive, exts, dest):
    """Unpack the game inside an archive to dest."""
    archive, dest = Path(archive), Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=".tpak-")
    try:
        with os.fdopen(fd, "wb") as out:
            if archive.suffix.lower() == ".zip":
                member = zip_member(archive, exts)
                if not member:
                    raise PakError(f"There is no game inside {archive.name}.")
                with zipfile.ZipFile(archive) as z, z.open(member) as f:
                    shutil.copyfileobj(f, out)
            else:
                tool = seven_zip()
                if not tool:
                    raise PakError(f"This system can't open .7z files. Unpack {archive.name} yourself first.")
                run = subprocess.run(
                    [tool, "e", "-so", "-y", "--", str(archive)] + [f"*{e}" for e in exts],
                    stdout=out, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                )
                if run.returncode or out.tell() == 0:
                    raise PakError(f"{archive.name} could not be unpacked.")
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    except zipfile.BadZipFile:
        raise PakError(f"{archive.name} is damaged.") from None
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
    return dest


def unpack_n64(archive):
    """The core finds the cartridge by the ROM's file name, so it needs a plain ROM."""
    archive = Path(archive)
    for ext in N64_EXTS:
        if archive.with_suffix(ext).exists():
            return archive.with_suffix(ext)
    ext = ".z64"
    if archive.suffix.lower() == ".zip":
        try:
            member = zip_member(archive, N64_EXTS)
        except (OSError, zipfile.BadZipFile):
            member = None
        if member:
            ext = Path(member.filename).suffix.lower()
    return extract(archive, N64_EXTS, archive.with_suffix(ext))


# ---------------------------------------------------------------- saves
def save_file(gb, system, exts=None):
    """The .srm that the Game Boy cores use for this ROM."""
    gb = Path(gb)
    stems = [gb.stem]
    if gb.suffix.lower() == ".zip":
        with contextlib.suppress(OSError, zipfile.BadZipFile):
            member = zip_member(gb, exts or GB_EXTS)
            if member:
                stems.append(Path(member.filename).stem)
    files = [SAVES / system / f"{stem}.srm" for stem in stems]
    existing = [f for f in files if f.exists()]
    return max(existing, key=lambda f: f.stat().st_mtime) if existing else files[0]


def backup(path, folder, always_note=""):
    """Keep a dated copy unless the newest copy is already identical."""
    path = Path(path)
    if not path.is_file():
        return None
    folder = BACKUPS / folder
    folder.mkdir(parents=True, exist_ok=True)
    old = sorted(folder.glob("*" + path.suffix))
    if old and digest(old[-1]) == digest(path):
        return old[-1]
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest, n = folder / f"{stamp}-0{path.suffix}", 0
    while dest.exists():
        n += 1
        dest = folder / f"{stamp}-{n}{path.suffix}"
    shutil.copyfile(path, dest)
    for extra in old[:max(0, len(old) + 1 - KEEP_BACKUPS)]:
        with contextlib.suppress(OSError):
            extra.unlink()
    log(f"backup {path} -> {dest} {always_note}")
    return dest


def older_saves(rom, system):
    """The kept copies of a game's save, newest first: [(path, when, what's in it)]. Leaves out the ones that are the same as the save now."""
    save = save_file(rom, system)
    now, found, seen = digest(save), [], set()
    for path in sorted((BACKUPS / system / save.stem).glob("*"), reverse=True):
        when = re.match(r"\d{8}-\d{6}", path.name)
        same = digest(path)
        if not when or path.suffix not in (".srm", ".sav") or same == now or same in seen or blank(path.read_bytes()):
            continue
        seen.add(same)
        with contextlib.suppress(ValueError):
            found.append((str(path), time.mktime(time.strptime(when[0], "%Y%m%d-%H%M%S")), about_save(rom, path)))
    return found


def put_back(rom, system, path):
    """Use an older save again. The one from now goes to the backups, so this can be undone."""
    not_playing("put an older save back")
    data = Path(path).read_bytes()
    with locked():
        state = load_state()
        use_save(state, str(rom), system, data, "an older save was put back")
        save_state(state)
    log(f"put back {path} for {rom}")


def person(text):
    """What was typed, as it can go in a file name."""
    return re.sub(r"\s+", " ", re.sub(r"[^\w '-]", "", text)).strip()


def new_copy(rom, system, who, with_save=False):
    """A copy of a Game Boy game for someone else, such as "Pokemon Blue (USA) (Page).gb". Returns its path."""
    rom, who = Path(rom), person(who)
    if not who:
        raise PakError("Type a name first.")
    cart, info = ready_cart(rom)
    old = copy_name(rom)
    stem = rom.stem.replace(f"({old})", "").strip() if old and f"({old})" in rom.stem else rom.stem
    ext = rom.suffix if rom.suffix.lower() in GB_EXTS else f".{system}"
    new = rom.with_name(f"{re.sub(chr(32) + '{2,}', ' ', stem)} ({who}){ext}")
    if copy_name(new) != who:
        raise PakError(f'"{who}" already means something in file names. Pick another name.')
    if any(p.stem.lower() == new.stem.lower() for p in new.parent.iterdir()):
        raise PakError(f"There already is a {label(new)}. Pick another name.")
    save, mine = save_file(new, system), save_file(rom, system)
    if save.exists():
        raise PakError(f"There already is a save for {label(new)}, from a game that's gone. Pick another name.")
    not_playing("make a copy")
    write_atomic(new, Path(cart).read_bytes())
    if with_save and mine.is_file():
        write_atomic(save, mine.read_bytes())
    log(f"copied {rom} -> {new}{' with its save' if with_save else ''}")
    return str(new)


def about_save(rom, path):
    """What's in a Pokemon save, or None when that can't be told: a dict for the screens."""
    path = Path(path)
    try:
        at = path.stat()
    except OSError:
        return None
    key = (str(path), at.st_mtime_ns, at.st_size, str(rom))
    if key not in KNOWN_SAVES:
        KNOWN_SAVES[key], info = None, gb_header(rom)
        where = info and pokesave.layout(info["title"], info["japan"])
        if where:
            with contextlib.suppress(pokesave.CantMove, IndexError, OSError):
                s = pokesave.Save(path.read_bytes(), where)
                KNOWN_SAVES[key] = {"trainer": s.trainer, "badges": s.badges, "played": s.played, "caught": len(s.dex()), "of": 151 if s.gen == 1 else 251,
                                    "team": [(m.name, "" if m.egg else m.kind, m.level) for m in s.places["Party"]]}
    return KNOWN_SAVES[key]


KNOWN_SAVES = {}


def save_line(rom, system, path=None):
    """One line about a save, such as "RED, 3 badges, 14:05"."""
    about = about_save(rom, path or save_file(rom, system))
    return f"{about['trainer']}, {about['badges']} badge{'' if about['badges'] == 1 else 's'}, {about['played']}" if about else ""


def backup_folder(link):
    return f'{link["system"]}/{Path(link["save"]).stem}'


def side_files(n64):
    n64 = hippos.real_place(n64) if hippos.ON else n64
    return Path(str(n64) + ".gb"), Path(str(n64) + ".sav")


def place(side, target):
    """Point side at target. Returns 'symlink', or 'copy' where links don't work."""
    if side.is_symlink():
        if os.readlink(side) == str(target):
            return "symlink"
        side.unlink()
    elif side.exists():
        backup(side, f"replaced/{side.stem}", "(was already there)")
        side.unlink()
    try:
        os.symlink(target, side)
        return "symlink"
    except OSError:
        shutil.copyfile(target, side)
        return "copy"


def sync_save(n64, link):
    """Bring both sides of one link together. Never discards data without a backup."""
    if not link["ram"]:
        return
    save, side = Path(link["save"]), side_files(n64)[1]
    if not save.exists():
        if link["mode"] == "copy" and side.is_file():
            write_atomic(save, side.read_bytes())
        else:
            write_atomic(save, b"\xff" * link["ram"])  # an empty battery save
            log(f"created empty save {save}")
    size = save.stat().st_size
    if size < link["ram"]:  # the N64 core rejects a short file
        backup(save, backup_folder(link), "(before padding)")
        write_atomic(save, save.read_bytes() + b"\xff" * (link["ram"] - size))

    if link["mode"] == "symlink":
        if side.is_symlink() and os.readlink(side) == str(save):
            return
        # The link was replaced or removed. Keep any newer save found there.
        if side.is_file() and not side.is_symlink() and digest(side) != digest(save):
            backup(side, backup_folder(link), "(found beside the N64 game)")
            if side.stat().st_mtime > save.stat().st_mtime and side.stat().st_size >= link["ram"]:
                backup(save, backup_folder(link), "(older side)")
                write_atomic(save, side.read_bytes())
        link["mode"] = place(side, save)
        link["synced"] = digest(save)
        return

    a, b = digest(save), digest(side)
    if a != b:
        last = link.get("synced")
        if b is None or b == last:
            source, dest = save, side
        elif a == last:
            source, dest = side, save
        else:  # both changed: newest wins, the other is kept in backups
            newer_side = side.stat().st_mtime > save.stat().st_mtime
            source, dest = (side, save) if newer_side else (save, side)
        backup(dest, backup_folder(link), "(before sync)")
        write_atomic(dest, source.read_bytes())
        log(f"synced {source} -> {dest}")
    link["synced"] = digest(save)


def repair(n64, link):
    """Re-create anything missing for one link."""
    if not Path(n64).exists():
        raise PakError("The N64 game was moved or deleted.")
    if not Path(link["gb"]).exists():
        raise PakError("The Game Boy game was moved or deleted.")
    link["save"] = str(save_file(link["gb"], link["system"]))
    cart = Path(link["cart"])
    if not cart.exists():
        extract(link["gb"], GB_EXTS, cart)
    rom_side = side_files(n64)[0]
    ok = rom_side.is_symlink() and os.readlink(rom_side) == str(cart)
    if not ok and not (link.get("rom_mode") == "copy" and rom_side.is_file()):
        link["rom_mode"] = place(rom_side, cart)
    sync_save(n64, link)


# ---------------------------------------------------------------- insert / eject
def core_available():
    return bool(hippos.core_file(esmenu.BASE)) if hippos.ON else (LIBRETRO / "mupen64plus-next_libretro.so").exists()


def system_of(gb):
    return "gbc" if ROMS / "gbc" in Path(gb).parents else "gb"


def ready_cart(gb):
    """(unpacked ROM, header) of a Game Boy game, or a PakError that says what's wrong with it."""
    gb = Path(gb)
    if not gb.exists():
        raise PakError("The Game Boy game was moved or deleted.")
    cart = gb
    if gb.suffix.lower() in ARCHIVES:
        tag = hashlib.sha1(os.fsencode(gb)).hexdigest()[:8]
        cart = CARTS / f"{gb.stem}-{tag}.gb"
        if not cart.exists():
            extract(gb, GB_EXTS, cart)
    info = gb_header(cart)
    if not info:
        raise PakError(f"{gb.name} doesn't look like a Game Boy game.")
    if not info["good"]:
        raise PakError(f"{gb.name} is damaged: its built-in check fails, so a real Game Boy wouldn't start it either. Try another copy.")
    return cart, info


def plug(state, n64, gb, system):
    """Swap the cartridge itself. The caller holds the lock and saves the state."""
    cart, info = ready_cart(gb)
    old = state["links"].get(str(n64))
    if old:
        remove_sides(n64, old)
    save = save_file(gb, system)
    link = {
        "gb": str(gb), "cart": str(cart), "system": system, "save": str(save), "ram": info["ram"], "mode": "symlink",
        "loaded": list(old.get("loaded", [old["gb"]])) if old else [], "known": list(old.get("known", [])) if old else [],
    }
    if old:
        link["previous"] = old["previous"]
        link.update({k: old[k] for k in ("live", "before_live", "players", "players_note", "playing") if k in old})
    if str(gb) not in link["loaded"]:
        link["loaded"].append(str(gb))
    backup(save, backup_folder(link), "(before linking)")
    rom_side, save_side = side_files(n64)
    link["rom_mode"] = place(rom_side, cart)
    if info["ram"]:
        # A real .sav here is someone's hand-made setup: put it in backups first.
        if save_side.is_file() and not save_side.is_symlink():
            backup(save_side, f"replaced/{save_side.stem}", "(was already there)")
            save_side.unlink()
        sync_save(n64, link)
    state["links"][str(n64)] = link
    return link


def insert(n64, gb, system, matches=()):
    """Put a Game Boy game in an N64 game's Transfer Pak, and load the ones that match for swapping."""
    n64, gb = Path(n64), Path(gb)
    if not core_available():
        raise PakError(f"This {OS} build doesn't include the Mupen64Plus-Next N64 core, which the Transfer Pak needs.")
    if n64.suffix.lower() in ARCHIVES:
        had = {n64.with_suffix(e) for e in N64_EXTS if n64.with_suffix(e).exists()}
        n64 = unpack_n64(n64)
        if not n64_game(n64)["rule"]:                          # only now can its version be checked
            if n64 not in had:
                n64.unlink()
            raise PakError("The N64 emulator doesn't know this version of the game, so its Transfer Pak wouldn't work. "
                           "Try an unmodified copy.")
    ready_cart(gb)
    with locked():
        state = load_state()
        first = str(n64) not in state["links"]
        if not first:
            own_copy(state["links"][str(n64)], 1, gb, system)
        link = plug(state, n64, gb, system)
        link.pop("before_live", None)
        add_matches(link, matches)
        keys = conf_keys(n64)
        settings = dict(SETTINGS)
        if not first and conf_get(keys["core"]) == esmenu.core_name(n64):
            settings["core"] = esmenu.core_name(n64)
        previous = conf_edit({**{keys[opt]: value for opt, value in settings.items()}, cart_key(n64): esmenu.cart_id(gb)})
        if first:
            link["previous"] = {opt: previous[keys[opt]] for opt in SETTINGS}
        if previous[cart_key(n64)] not in (None, esmenu.cart_id(gb)):
            state["restart"] = time.time()          # the menu would still show the other cartridge
        write_menu(state)
        save_state(state)
    log(f"inserted {gb} into {n64} ({link['mode']})")
    return str(n64)


# ---------------------------------------------------------------- loaded cartridges
def add_matches(link, matches):
    """Load games that fit, once each: one that was unloaded stays unloaded."""
    new = [str(m) for m in matches if str(m) not in link["known"]]
    link["known"] += new
    link["loaded"] += [m for m in new if m not in link["loaded"]]
    return bool(new)


def load_new(matches):
    """After a scan: {n64 path: [matching Game Boy games]}. Loads the ones added since."""
    with locked():
        state = load_state()
        changed = False
        for n64, link in state["links"].items():
            link.setdefault("loaded", [link["gb"]])
            link.setdefault("known", [])
            changed |= add_matches(link, matches.get(n64, ()))
        if write_menu(state) or changed:
            save_state(state)


def toggle_loaded(n64, gb):
    """Load or unload one cartridge. Returns whether it is loaded now."""
    with locked():
        state = load_state()
        link = state["links"][str(n64)]
        gb = str(gb)
        if gb == link["gb"] or any(gb == cart["gb"] for cart in carts_in(link).values()):
            raise PakError("This cartridge is in a pak now. Plug in another one first, or take it out.")
        if gb in link["loaded"]:
            link["loaded"].remove(gb)
            if gb not in link["known"]:
                link["known"].append(gb)
        else:
            ready_cart(gb)
            link["loaded"].append(gb)
        write_menu(state)
        save_state(state)
        return gb in link["loaded"]


def short_name(path):
    """A name that fits beside an option in Batocera's menu, which can't scroll one and squeezes the title instead."""
    name, who = nice(path), copy_name(path)
    name = re.sub(r"^(Pok[eé]mon)\W+(\w+) Version\b.*", r"\1 \2", name, flags=re.I)
    room = 32 - (len(who) + 3 if who else 0)
    if len(name) > room:
        name = name.split(" - ")[0]                             # without the subtitle
    if len(name) > max(room, 12):
        name = name[:max(room, 12) - 3].rstrip() + "..."
    return f"{name} ({who})" if who else name


def loaded_carts(link):
    """[(name, path)] of the loaded cartridges that still exist, by name."""
    carts = [p for p in link.get("loaded", [link["gb"]]) if Path(p).exists()]
    names = {p: short_name(p) for p in carts}
    for longer in (label, lambda p: Path(p).stem):              # two that look the same get more of their name
        seen = list(names.values())
        names = {p: name if seen.count(name) == 1 else longer(p) for p, name in names.items()}
    return sorted(((name, p) for p, name in names.items()), key=lambda c: norm(c[0]))


def installed():
    """Whether the app is switched on, which on HippOS is what adds it to the menu's start command."""
    return SERVICE.exists()


def write_menu(state):
    """Keep EmulationStation's add-on files in step. True when they changed."""
    games = {n64: loaded_carts(link) for n64, link in state["links"].items() if Path(n64).exists()}
    several = {n64 for n64 in games if several_players(n64)}
    towers = {n64 for n64 in games if has_tower(n64)}
    changed = False
    try:
        gadgets = state.get("gadgets") or {}
        if (games or any(gadgets.values()) or hippos.ON and installed()) and esmenu.available():
            for path, data in zip((esmenu.SYSTEMS, esmenu.FEATURES), esmenu.build(games, several, Path(__file__), towers, gadgets, CONF)):
                if not path.exists() or path.read_bytes() != data:
                    write_atomic(path, data)
                    changed = True
        else:
            for n64 in games:                       # never leave a game on an entry that no longer exists
                key = conf_keys(n64)["core"]
                if conf_get(key) == esmenu.core_name(n64):
                    conf_edit({key: esmenu.BASE})
            for path in (esmenu.SYSTEMS, esmenu.FEATURES):
                if path.exists():
                    path.unlink()
                    changed = True
    except OSError as e:
        log(f"menu: {e!r}")
    if changed:
        state["reload"] = True
    return changed


def offer_gadgets(gb=None):
    """Have the menu offer the accessories that fit this library's Game Boy games. gb is what scan_gb() found, when that's known."""
    import gbplay
    if gb is None:
        gb = scan_gb() if gbplay.loads() else []
    fit = {s: [(a["name"].upper(), k) for k, a in gbplay.ACCESSORIES.items() if any(x["system"] == s and gbplay.fits(k, x) for x in gb)] if gbplay.loads() else []
           for s in ("gb", "gbc")}
    with locked():
        state = load_state()
        if {k: [tuple(x) for x in v] for k, v in (state.get("gadgets") or {}).items()} != fit:
            state["gadgets"] = fit
            write_menu(state)
            save_state(state)


def gadget_for(command):
    """(accessory, system, ROM) when the menu starts a Game Boy game with an accessory, else None."""
    word = lambda option: command[command.index(option) + 1] if option in command[:-1] else ""
    system, rom = word("-system"), word("-rom")
    if system not in ("gb", "gbc") or not rom:
        return None
    import gbplay
    rom = os.path.abspath(rom)
    name = Path(rom).name.replace("=", "").replace("#", "")
    key = conf_get(f'{system}["{name}"].{esmenu.ACCESSORY}')
    if key in (None, "", "auto"):                              # one for the whole system only goes to games that know it
        key = conf_get(f"{system}.{esmenu.ACCESSORY}")
        if key not in gbplay.ACCESSORIES or not gbplay.fits(key, gb_game(rom, system)):
            return None
    return (key, system, rom) if key in gbplay.ACCESSORIES and gbplay.loads() else None


def play_gadget(command):
    """Start that game in the app's own window. False when there's nothing plugged in, or when it couldn't be started."""
    try:
        found = gadget_for(command)
        if not found:
            return False
        code = subprocess.run([sys.executable, str(HERE / "app.py"), "--play", *found], check=False).returncode
        if code:
            log(f"accessory: the window ended with {code}, so the game opens as usual")
        return not code
    except Exception as e:                                      # whatever happens, the game starts
        log(f"accessory: {e!r}")
        return False


def menu_pending(state):
    """Whether a menu restart would add the cartridge choice to some game."""
    return esmenu.SYSTEMS.exists() and any(conf_get(conf_keys(n)["core"]) == esmenu.BASE for n in state["links"])


def menu_on(force=False):
    """Move linked games to their own menu entry. Only safe when EmulationStation is about to
    start: until it has read the new files, it couldn't start a game that uses one."""
    with locked():
        state = load_state()
        write_menu(state)
        if (force or es_started() is None) and esmenu.SYSTEMS.exists():
            conf_edit({conf_keys(n)["core"]: esmenu.core_name(n) for n in state["links"] if Path(n).exists()})
            state.pop("reload", None)
            state.pop("restart", None)
        save_state(state)


def reload_menu():
    """Ask EmulationStation to read its lists again, as its own "update game lists" does."""
    with locked():
        state = load_state()
        state.pop("reload", None)
        save_state(state)
    try:
        urllib.request.urlopen("http://127.0.0.1:1234/reloadgames", timeout=10).close()
    except (OSError, ValueError) as e:
        log(f"menu reload: {e!r}")


def remove_sides(n64, link):
    with contextlib.suppress(PakError, OSError):
        sync_save(n64, link)
    rom_side, save_side = side_files(n64)
    for side, mode in ((rom_side, link.get("rom_mode")), (save_side, link["mode"])):
        if side.is_symlink() or (mode == "copy" and side.is_file()):
            side.unlink()


# ---------------------------------------------------------------- the clock in Gold, Silver and Crystal
def has_clock(x):
    return pokesave.version(x["title"], x["japan"]) in ("Gold", "Silver", "Crystal")


def reset_clock(rom, system):
    """Make the game ask for the day and time the next time it's continued. It does that itself when its clock went wrong."""
    not_playing("fix its clock")
    data = bytearray(save_file(rom, system).read_bytes())
    if not about_save(rom, save_file(rom, system)):
        raise PakError("This save can't be read, so it was left alone.")
    data[0x0C60] = 0xFF                                        # sRTCStatusFlags, the way the game's own clock password sets it
    with locked():
        state = load_state()
        use_save(state, str(rom), system, bytes(data), "the clock is asked for again")
        save_state(state)
    log(f"clock of {rom} will be asked for")


def celebi_event(rom, system):
    """Whether a Crystal save has the Celebi event switched on."""
    try:
        return save_file(rom, system).read_bytes()[0x3E3C] == 0x0B
    except (OSError, IndexError):
        return False


def give_celebi(rom, system):
    """Switch on the GS Ball event in Pokemon Crystal, as Nintendo's own re-release did in the save."""
    not_playing("switch on the event")
    data = bytearray(save_file(rom, system).read_bytes())
    if not about_save(rom, save_file(rom, system)):
        raise PakError("This save can't be read, so it was left alone.")
    data[0x3E3C] = data[0x3E44] = 0x0B                         # sGSBallFlag and its backup: GS_BALL_AVAILABLE
    with locked():
        state = load_state()
        use_save(state, str(rom), system, bytes(data), "the Celebi event")
        save_state(state)
    log(f"Celebi event on in {rom}")


# ---------------------------------------------------------------- lineups: who has which cartridge
def lineup_now(n64):
    """The cartridges that are in now, the way a lineup keeps them."""
    link = load_state()["links"].get(str(n64))
    return {str(p): [c["gb"], c["system"]] for p, c in carts_in(link).items()} if link else {}


def save_lineup(name, carts):
    """Keep who has which cartridge under a name. One with the same name is replaced."""
    with locked():
        state = load_state()
        state["lineups"] = sorted([x for x in state.get("lineups", []) if x["name"] != name] + [{"name": name, "carts": carts}], key=lambda x: norm(x["name"]))
        save_state(state)


def delete_lineup(name):
    with locked():
        state = load_state()
        state["lineups"] = [x for x in state.get("lineups", []) if x["name"] != name]
        save_state(state)


def use_lineup(n64, carts, matches=()):
    """Plug in every cartridge of a lineup, and take out the ones that aren't in it."""
    for gb, _ in carts.values():                               # all or nothing: look at every one before anything changes
        if not Path(gb).exists():
            raise PakError(f"{label(gb)} was moved or deleted, so nothing was changed.")
        ready_cart(gb)
    link = load_state()["links"].get(str(n64))
    for player in OTHERS:                                      # out first: a cartridge may go from one player to another
        if link and str(player) in link.get("players", {}):
            set_player(n64, player, None, None)
    first = carts.get("1") or next(iter(carts.values()))
    n64 = insert(n64, *first, matches)
    if "1" not in carts:
        with locked():
            state = load_state()
            state["links"][n64]["out"] = True
            save_state(state)
    for player, (gb, system) in carts.items():
        if player != "1":
            set_player(n64, int(player), gb, system)


def eject(n64):
    """Take the cartridge out and put the game's old settings back."""
    with locked():
        state = load_state()
        link = state["links"].get(str(n64))
        if not link:
            return
        finish_several(n64, link)
        remove_sides(n64, link)
        keys = conf_keys(n64)
        conf_edit({**{keys[opt]: link["previous"].get(opt) for opt in SETTINGS}, **{cart_key(n64, p): None for p in (1, *OTHERS)}, tower_key(n64): None})
        del state["links"][str(n64)]
        write_menu(state)
        save_state(state)
    log(f"ejected from {n64}")


def eject_all():
    """Before uninstalling: undo everything that was done to the N64 games. Saves stay where they are."""
    for n64 in list(load_state()["links"]):
        try:
            eject(n64)
        except (PakError, OSError) as e:
            log(f"eject {n64}: {e!r}")
    for kind, off in (("bio", set_bio), ("voice", set_voice)):
        for rom in list(load_state().get(kind, {})):
            try:
                off(rom, False)
            except (PakError, OSError) as e:
                log(f"{kind} {rom}: {e!r}")
    with contextlib.suppress(OSError):
        lines = CONF.read_text("utf-8", "surrogateescape").splitlines()
        conf_edit(dict.fromkeys(k for k in (line.partition("=")[0].strip() for line in lines) if k.endswith("." + esmenu.ACCESSORY) and not k.startswith("#")))
    left = list(load_state()["links"])
    print(f"Took {'all' if not left else 'most'} Game Boy cartridges out of the N64 games.")
    return not left


def status(n64, link):
    """(ok, sentence) for the GUI."""
    if not Path(link["gb"]).exists():
        return False, "The Game Boy game was moved or deleted."
    rom_side, save_side = side_files(n64)
    if not rom_side.exists() or (link["ram"] and not save_side.exists()):
        return False, "The link is broken. It will be repaired next time you play."
    if link.get("wrong_core"):
        return False, f'Last time this opened in "{link["wrong_core"]}". Set its emulator to Auto in Advanced Game Options, then plug it in again here.'
    if link.get("swap_failed"):
        return False, link["swap_failed"]
    if link.get("players") and conf_get(conf_keys(n64)["core"]) != esmenu.core_name(n64):
        if conf_get(conf_keys(n64)["core"]) != esmenu.BASE:
            return False, "Another emulator is set for this game. Set it to Auto in Advanced Game Options, then plug it in again here."
        return True, "Everyone's cartridge is used once you've closed this app. Restart the game menu to swap them from there."
    if link.get("players_note"):
        return False, link["players_note"]
    if link.get("live_note") and not (link.get("rescued") and link["live_note"][0]):
        return link["live_note"][0], link["live_note"][1]
    if link.get("rescued"):
        return True, "Last time the N64 game closed in the middle of saving, so your last good save was put back."
    if link.get("players"):
        n = len(carts_in(link))
        return True, f"{n} cartridges, each with its own save." if n > 1 else "One save, shared by both games."
    if not link["ram"]:
        return True, "This cartridge has no save of its own."
    data = Path(link["save"]).read_bytes()
    if len(set(data)) <= 1:
        return True, "No save yet. Play and save on Game Boy first."
    return True, "One save, shared by both games." if link["mode"] == "symlink" else "Save copied both ways around every game."


# ---------------------------------------------------------------- save guard
# title in the ROM: (first byte, end, where the sum is stored) of the main save
SAVE_CHECKS = {
    "POKEMON RED": (0x2598, 0x3523, 0x3523), "POKEMON BLUE": (0x2598, 0x3523, 0x3523),
    "POKEMON YELLOW": (0x2598, 0x3523, 0x3523),
    "POKEMON_GLD": (0x2009, 0x2D69, 0x2D69), "POKEMON_SLV": (0x2009, 0x2D69, 0x2D69),
    "PM_CRYSTAL": (0x2009, 0x2B83, 0x2D0D),
}


def pokemon_save_ok(cart, data):
    """True or False as the Pokemon game itself would judge its save; None for any other cartridge."""
    info = gb_header(cart)
    # Gold and Silver carry a product code after the 11-letter title
    where = info and not info["japan"] and (SAVE_CHECKS.get(info["title"]) or SAVE_CHECKS.get(info["title"][:11]) or
                                            SAVE_CHECKS.get(info["title"][:10]))
    if not where:
        return None
    start, end, at = where
    if len(data) < 0x8000 or not any(data[start:end]):
        return False
    if start == 0x2598:
        return ~sum(data[start:end]) & 0xFF == data[at]
    return sum(data[start:end]) & 0xFFFF == int.from_bytes(data[at:at + 2], "little")


def guard_save(n64, link):
    """Closing the N64 game halfway through a write leaves a save the Game Boy game calls
    destroyed. If the save was good before this session and isn't now, put the good one back."""
    good = link.pop("good_copy", None)
    save = Path(link["save"])
    if not good or not Path(good).is_file() or pokemon_save_ok(link["cart"], save.read_bytes()):
        return
    kept = backup(save, f'damaged/{save.stem}', "(half-written by the N64 game)")
    write_atomic(save, Path(good).read_bytes())
    if link.get("mode") == "copy":
        sync_save(n64, link)
    link["rescued"] = time.time()
    log(f"restored {save} from {good}; the damaged one is {kept}")


# ---------------------------------------------------------------- up to four players
# Mupen64Plus-Next has one cartridge path for all four Transfer Paks. The standalone Mupen64Plus has
# one for each, but Batocera's launcher can't set them. So for a game with more than one cartridge:
#   launch()         stands in front of Batocera's launcher (see esmenu.py), picks the emulator, gets
#                    the saves ready, and puts a small helper in front of the emulator while it runs
#   start_several()  is that helper: it starts the emulator with a copy of the settings Batocera just
#                    wrote, plus the cartridges
#   finish_several() brings the N64 game's own save back and checks the Game Boy saves
# Pokemon Stadium 1 and 2 always go this way on a PC, with one player too: the newer Mupen64Plus that comes
# with the app (engine-*, see the folder engine in the repository) is the one that runs their GB Tower.
# Other one-player games stay in RetroArch.
OTHERS = (2, 3, 4)
SEVERAL_RULES = {"gen1", "stadium0", "gen12", "golf", "tennis"}      # games that read every player's pak
BIN = Path(os.environ.get("TPAK_BIN", hippos.MUPEN / "bin" if hippos.ON else "/usr/bin")) / "mupen64plus"
REAL_BIN = BIN.with_name("mupen64plus.batocera")
PLUGINS = Path(os.environ.get("TPAK_PLUGINS", hippos.MUPEN / "lib/mupen64plus" if hippos.ON else "/usr/lib/mupen64plus"))
VIDEO = PLUGINS / "mupen64plus-video-glide64mk2.so"
TOWER_RULES = {"gen1", "gen12"}                                       # the N64 games with a GB Tower
ENGINE, ENGINE_RSP, ENGINE_GAMES = (HERE / f"engine-{n}" for n in ("core.so", "rsp.so", "games.ini"))
ENGINE_VIDEO = VIDEO.with_name("mupen64plus-video-gliden64.so")
SHARE = hippos.MUPEN / "share/mupen64plus" if hippos.ON else Path("/usr/share/mupen64plus")
N64_SAVES = HOME / "n64-saves"
RUN = Path(os.environ.get("TPAK_RUN", "/tmp/tpak2game"))
# RetroArch keeps all of an N64 game's saves in one file; the standalone emulator keeps one of each
PARTS = ((".eep", 0, 0x800), (".mpk", 0x800, 0x20000), (".sra", 0x20800, 0x8000), (".fla", 0x28800, 0x20000))
SRM_SIZE = 0x48800


def several_players(n64):
    """Whether this game can have a cartridge for each player on this machine."""
    return (BIN.exists() or REAL_BIN.exists()) and VIDEO.exists() and n64_game(n64)["rule"] in SEVERAL_RULES and esmenu.available() \
        and (not hippos.ON or engine_loads())


@functools.lru_cache(None)
def engine_loads():
    """Whether this Batocera can use the emulator files that come with the app. Asked in another process, which can't hurt this one."""
    if os.environ.get("TPAK_ENGINE_LOADS"):
        return os.environ["TPAK_ENGINE_LOADS"] == "yes"
    if os.uname().machine != "x86_64" or not all(f.is_file() for f in (ENGINE, ENGINE_RSP, ENGINE_GAMES)):
        return False
    test = "import ctypes, sys; [ctypes.CDLL(f, mode=2) for f in sys.argv[1:]]"
    ran = subprocess.run([sys.executable, "-c", test, str(ENGINE), str(ENGINE_RSP)], capture_output=True, text=True, check=False)
    if ran.returncode:
        log("engine: " + ran.stderr.strip().rsplit("\n", 1)[-1])
    return ran.returncode == 0


def has_tower(n64):
    """Whether GB Tower can run in this N64 game on this machine."""
    return (BIN.exists() or REAL_BIN.exists()) and ENGINE_VIDEO.exists() and n64_game(n64)["rule"] in TOWER_RULES \
        and esmenu.available() and engine_loads()


def tower_key(n64):
    return conf_keys(n64)["core"].removesuffix("core") + esmenu.TOWER


def tower(n64):
    """"on", "off" (someone chose RetroArch), "hardcore", "restart" (after the game menu restarts) or "no"."""
    if not has_tower(n64):
        return "no"
    chosen = conf_get(tower_key(n64))
    if chosen == esmenu.OFF:
        return "off"
    if chosen != esmenu.ON and achievements_wanted(n64) and (setting(n64, "retroachievements.hardcore") or "0").lower() in ("1", "true", "on", "yes"):
        return "hardcore"                                       # which only counts in an emulator that the site has checked: RetroArch
    return "on" if conf_get(conf_keys(n64)["core"]) == esmenu.core_name(n64) else "restart"


def carts_in(link):
    """{player: cartridge}. Player 1's is the link itself, unless it was taken out while others play on."""
    return {**({} if link.get("out") else {1: link}), **{int(p): cart for p, cart in sorted(link.get("players", {}).items())}}


def own_copy(link, player, gb, system):
    """Two paks can't share one save: the players would overwrite each other's."""
    for other, cart in carts_in(link).items():
        if other != player and save_file(cart["gb"], cart["system"]) == save_file(gb, system):
            raise PakError(f"Player {other} has this cartridge. Everyone needs a copy of their own: copy the game's file and "
                           f'add a name, such as "{nice(gb)} (Rick){Path(gb).suffix}". Each copy has its own save.')


def set_player(n64, player, gb, system):
    """Put a cartridge in player 2, 3 or 4's Transfer Pak, or take it out when gb is None."""
    n64 = str(n64)
    with locked():
        state = load_state()
        link = state["links"].get(n64)
        if not link:
            raise PakError("Plug in player 1's cartridge first.")
        players = link.setdefault("players", {})
        link.pop("players_note", None)
        if gb is None:
            players.pop(str(player), None)
            wanted = None
        else:
            own_copy(link, player, gb, system)
            cart, info = ready_cart(gb)
            save = save_file(gb, system)
            players[str(player)] = {"gb": str(gb), "cart": str(cart), "system": system, "save": str(save), "ram": info["ram"]}
            backup(save, backup_folder(players[str(player)]), "(before linking)")
            if str(gb) not in link["loaded"]:
                link["loaded"].append(str(gb))
            wanted = esmenu.cart_id(gb)
        old = conf_edit({cart_key(n64, player): wanted})[cart_key(n64, player)]
        if old not in (None, wanted):
            state["restart"] = time.time()          # the menu would still show the other cartridge
        write_menu(state)
        save_state(state)
    log(f"player {player} of {n64}: {gb}")


def eject_player(n64, player):
    """Take out one player's cartridge. When it's the only one, the game goes back to how it was."""
    link = load_state()["links"].get(str(n64))
    if not link or player not in carts_in(link):
        return
    if len(carts_in(link)) == 1:
        eject(n64)
    elif player > 1:
        set_player(n64, player, None, None)
    else:
        with locked():
            state = load_state()
            link = state["links"][str(n64)]
            link["out"] = True
            link.pop("live", None)
            save_state(state)
        log(f"player 1 of {n64}: None")


def choose_players(n64, link):
    """What was picked in Advanced Game Options for players 2 to 4. Auto keeps what is there."""
    players = link.setdefault("players", {})
    for player in OTHERS:
        chosen = conf_get(cart_key(n64, player))
        if chosen == esmenu.NOTHING:
            players.pop(str(player), None)
            continue
        gb = next((p for p in link.get("loaded", ()) if esmenu.cart_id(p) == chosen), None)
        if gb and gb != players.get(str(player), {}).get("gb"):
            players[str(player)] = {"gb": gb, "cart": "", "system": system_of(gb), "save": "", "ram": 0}


def get_ready(link):
    """Make every player's cartridge and save ready. {player: cartridge} of the ones that can be used."""
    ready, saves, notes = {}, {}, []
    for player, cart in carts_in(link).items():
        try:
            rom, info = ready_cart(cart["gb"])
            save = save_file(cart["gb"], cart["system"])
            if save in saves:
                raise PakError(f"Player {saves[save]} has the same one. Everyone needs a copy of their own.")
            cart.update(cart=str(rom), save=str(save), ram=info["ram"])
            if info["ram"]:
                data = save.read_bytes() if save.exists() else b""
                kept = backup(save, backup_folder(cart))
                if len(data) < info["ram"]:                             # the emulator rejects a short file
                    write_atomic(save, data + b"\xff" * (info["ram"] - len(data)))
                    kept = kept or backup(save, backup_folder(cart))
                cart.pop("good_copy", None)
                if pokemon_save_ok(rom, data):
                    cart["good_copy"] = str(kept)
                cart["before"] = str(kept)
            saves[save] = player
            ready[player] = cart
        except (PakError, OSError) as e:
            if player == 1:
                raise
            notes.append(f"Player {player}'s cartridge wasn't used. {e if isinstance(e, PakError) else 'The drive refused something.'}")
            log(f"player {player}: {e!r}")
    link.pop("players_note", None)
    if notes:
        link["players_note"] = " ".join(notes)
    return ready


def n64_save(n64):
    return SAVES / "n64" / f"{Path(n64).stem}.srm"


def save_folder(n64):
    return N64_SAVES / Path(n64).name


def hand_over_save(n64):
    """The N64 game's own save, from RetroArch's file to the standalone emulator's. Returns its fingerprint."""
    srm, folder = n64_save(n64), save_folder(n64)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    if not srm.exists():
        return None
    data = srm.read_bytes()
    if len(data) != SRM_SIZE:
        raise PakError("This N64 game's own save is in a form that this emulator can't read.")
    backup(srm, f"n64/{srm.stem}")
    for ext, start, size in PARTS:
        write_atomic(folder / (Path(n64).name + ext), data[start:start + size])
    return digest(srm)


def take_back_save(n64, handed_over):
    srm, folder = n64_save(n64), save_folder(n64)
    old = srm.read_bytes() if srm.exists() else b""
    data, wrote = bytearray(old if len(old) == SRM_SIZE else bytes(0x28800) + b"\xff" * 0x20000), False
    for ext, start, size in PARTS:
        part = folder / (Path(n64).name + ext)
        if part.is_file() and part.stat().st_size == size:
            data[start:start + size] = part.read_bytes()
            wrote = True
    if not wrote or bytes(data) == old:
        return
    if digest(srm) != handed_over:                              # played on RetroArch since: that one is newer
        for part in folder.iterdir():
            backup(part, f"n64/{srm.stem}", "(from Mupen64Plus, but the other save is newer)")
        return
    backup(srm, f"n64/{srm.stem}")
    write_atomic(srm, bytes(data))
    park_auto_state("n64", n64, "played outside RetroArch")


def finish_several(n64, link):
    """After a game that ran in the standalone emulator. Does nothing the second time."""
    playing = link.pop("playing", None)
    if not playing:
        return
    helper_off()
    try:
        take_back_save(n64, playing["n64"])
    except OSError as e:
        log(f"N64 save of {n64}: {e!r}")
    for player, cart in carts_in(link).items():
        before = cart.pop("before", None)
        if player not in playing["players"] or not cart["ram"] or not before:
            cart.pop("good_copy", None)
            continue
        try:
            save, old = Path(cart["save"]), Path(before).read_bytes()
            now = save.read_bytes()
            if len(now) < len(old):                             # the emulator cuts off the clock that others keep after the save
                now += old[len(now):]
                write_atomic(save, now)
            if now != old:
                park_auto_state(cart["system"], cart["gb"], "save changed on N64")
                park_auto_state("n64", n64, "Game Boy save changed")
            guard_save(n64, cart)
        except OSError as e:
            log(f"player {player} after {n64}: {e!r}")


HELPER = f"""#!/bin/bash
# Put here by TPak2Game while an N64 game with Game Boy cartridges runs. The emulator itself is {REAL_BIN.name}.
[ -f "{HOME}/tpak.py" ] && exec python3 "{HOME}/tpak.py" several "$@"
exec "{REAL_BIN}" "$@"
"""


def helper_on():
    if hippos.ON:                                               # there the app starts the emulator itself
        return
    if not REAL_BIN.exists():
        BIN.rename(REAL_BIN)
    BIN.write_text(HELPER)
    BIN.chmod(0o755)


def helper_off():
    with contextlib.suppress(OSError):
        if REAL_BIN.exists():
            REAL_BIN.replace(BIN)


def with_emulator(command, emulator, core):
    """The launch command with another emulator, and without a save state that belongs to the first."""
    out, skip = [], False
    for word in command:
        if skip:
            skip = False
        elif word in ("-emulator", "-core", "-state_file", "-state_slot", "-autosave"):
            skip = True
        else:
            out.append(word)
    return [*out, "-emulator", emulator, "-core", core]


def own_entry(command):
    """(command, whether the app may step in). A linked game that still has the emulator's normal entry gets its own one here: that the
    menu came through the app proves that it has read the add-on files, so it knows the entry. The menu itself shows the
    cartridge option after its next start, whoever restarts it."""
    try:
        if "-core" in command or "-system" not in command or command[command.index("-system") + 1] != "n64":
            return command, True
        rom = os.path.abspath(command[command.index("-rom") + 1])
        with locked():
            state = load_state()
            n64, _ = next(links_for(state, "n64", rom), (None, None))
            if not n64:
                return command, True
            keys = conf_keys(n64)
            if conf_get(keys["emulator"]) != esmenu.EMULATOR or conf_get(keys["core"]) not in (esmenu.BASE, esmenu.core_name(n64)):
                return command, False                           # someone picked another emulator for it
            if esmenu.SYSTEMS.exists() and conf_get(keys["core"]) == esmenu.BASE:
                conf_edit({keys["core"]: esmenu.core_name(n64)})
                state["restart"] = time.time()
                save_state(state)
                log(f"{Path(n64).name} has its own menu entry now")
        return [*command, "-emulator", esmenu.EMULATOR, "-core", esmenu.BASE], True
    except Exception as e:                                      # whatever happens, the game starts
        log(f"menu entry: {e!r}")
        return command, True


def launch(command):
    """Start a game for EmulationStation: in RetroArch, in the standalone emulator, or with a Game Boy accessory."""
    if play_gadget(command):
        sys.exit(0)
    command, ours = own_entry(command)
    n64, several, engine = make_ready(command) if ours else (None, False, False)
    if hippos.ON:
        sys.exit(launch_on_hippos(command, several))
    if not several:
        os.execvp(command[0], command)
    code = 1
    try:
        code = subprocess.run(with_emulator(command, "mupen64plus", "gliden64" if engine else "glide64mk2"), check=False).returncode
    finally:
        with locked():                                          # the hook has done this already, unless this drive can't run hooks
            state = load_state()
            link = state["links"].get(n64)
            if link:
                finish_several(n64, link)
                save_state(state)
        helper_off()
    sys.exit(code if 0 <= code < 256 else 1)


def launch_on_hippos(command, several):
    """HippOS starts scripts without waiting for them, so everything around a game happens here. Returns the exit code."""
    word = lambda option: command[command.index(option) + 1] if option in command[:-1] else ""
    system, rom = word("-system"), os.path.abspath(word("-rom"))
    emulator = word("-emulator") or (setting(rom, "emulator") if system == "n64" else "") or esmenu.usual_emulator() or ""
    core = word("-core") or (setting(rom, "core") if system == "n64" else "") or esmenu.BASE

    def around(event):
        try:
            hook(event, system, emulator, core, rom)
        except Exception as e:                                  # whatever happens, the game starts
            log(f"{event}: {e!r}")

    around("gameStart")
    try:
        state, own = load_state(), False
        if system == "n64":
            own = several or Path(rom).suffix.lower() not in ARCHIVES and can_step_in() and (has_bio(state, rom) or has_voice(state, rom) or has_direct(state, rom))
        if own:
            env = {**os.environ, "TPAK_ROM": rom}
            code = subprocess.run([sys.executable, str(HERE / "hippos.py"), *with_emulator(command, "tpak2game", "tpak2game")[1:]], env=env, check=False).returncode
            realpak.wake()
            if code != hippos.NOT_POSSIBLE:
                return code if 0 <= code < 256 else 1
            log("HippOS's launcher works differently now, so this game opened without the app's changes")
        if system == LINKED:
            env = {**os.environ, "TPAK_LINK": "\n".join(str(hippos.real_place(g)) for g, _ in link_games(rom))}
            with hippos.core_options(hippos.LINK_OPTIONS, USERDATA / "system/configs"):
                code = subprocess.run([sys.executable, str(HERE / "hippos.py"), *command[1:]], env=env, check=False).returncode
            return code if 0 <= code < 256 else 1
        paks = {f"mupen64plus-pak{n}": setting(rom, f"mupen64plus-pak{n}") for n in range(1, 5)} if system == "n64" else {}
        with hippos.core_options({k: v for k, v in paks.items() if v}, USERDATA / "system/configs"):
            code = subprocess.run(command, check=False).returncode
        return code if 0 <= code < 256 else 1
    finally:
        around("gameStop")


def make_ready(command):
    """What to do for this game: (N64 game or None, whether the standalone emulator runs it, whether that's for GB Tower)."""
    n64, several, engine = None, False, False
    try:
        rom = os.path.abspath(command[command.index("-rom") + 1])
        state_file = command[command.index("-state_file") + 1] if "-state_file" in command else ""
        with locked():
            state = load_state()
            n64, link = next(links_for(state, "n64", rom), (None, None))
            if link:
                finish_several(n64, link)
                choose_players(n64, link)
                if not link["players"]:
                    link.pop("out", None)
                link.pop("players_note", None)
                engine = tower(n64) in ("on", "restart") and not link.get("live")     # a real cartridge is only tried in RetroArch
                # A save state that someone picks is from RetroArch, so it opens there
                if (engine or link["players"] and several_players(n64)) and (not state_file or ".state.auto" in state_file):
                    link = swap_chosen(state, n64, link)
                    ready = get_ready(link)
                    if engine or len(ready) > 1 or (ready and 1 not in ready):
                        try:
                            link["playing"] = {"n64": hand_over_save(n64), "players": list(ready), "engine": engine}
                            helper_on()
                            several = True
                        except (PakError, OSError) as e:
                            link.pop("playing", None)
                            what = "Only player 1's cartridge was used." if len(ready) > 1 else "This opened in RetroArch, without GB Tower."
                            link["players_note"] = f"{what} {e if isinstance(e, PakError) else 'The drive refused something.'}"
                            log(f"several players: {e!r}")
                write_menu(state)
                save_state(state)
    except Exception as e:                                      # whatever happens, the game starts
        log(f"launch: {e!r}")
        several = False
        helper_off()
    return n64, several, engine


def start_several(args):
    """Runs in the emulator's place, with the arguments that Batocera's launcher gives it."""
    os.execv(REAL_BIN, [str(BIN), *(several_args(args, args[-1]) if args else args)])


def several_args(args, rom):
    """The emulator's arguments for this game, with the app's changes."""
    try:
        state = load_state()
        n64, link = next(links_for(state, "n64", rom), (None, None))
        if has_bio(state, rom):
            args = with_bio(args)
        elif has_direct(state, rom):
            args = with_direct(args, rom)
        elif link and link.get("playing"):
            args = with_cartridges(args, n64, {p: c for p, c in carts_in(link).items() if p in link["playing"]["players"]},
                                   link["playing"].get("engine"))
        args = with_achievements(args, rom)
        if has_voice(state, rom):
            args = with_voice(args)
    except Exception as e:
        log(f"several players: {e!r}")
    return args


def with_engine(args, cfg, tower=True):
    """Let the app's own emulator core run it: the one that knows GB Tower. RUN exists and gets the settings after this.
    Without tower, graphics and sound stay as Batocera has them."""
    text = lambda path: '"' + os.fsencode(str(path)).decode("latin-1") + '"'
    data = args.index("--datadir") + 1
    for folder in (SHARE, Path(args[data])):                # the graphics' and controllers' own files
        for f in folder.glob("*") if folder.is_dir() else ():
            if f.is_file() and f.name != "mupen64plus.cfg":
                shutil.copy(f, RUN / f.name)
    shutil.copy(ENGINE_GAMES, RUN / "mupen64plus.ini")
    args[data] = str(RUN)
    args[args.index("--corelib") + 1] = str(ENGINE)
    cfg["Core"]["SharedDataPath"] = text(f"{RUN}/")
    if not tower:
        return args
    args[args.index("--gfx") + 1] = str(ENGINE_VIDEO)
    args = ["--rsp", str(ENGINE_RSP), *args]
    cfg["rsp-cxd4"] = {"Version": "1", "DisplayListToGraphicsPlugin": "True", "AudioListToAudioPlugin": "False",
                       "WaitForCPUHost": "False", "SupportCPUSemaphoreLock": "False"}
    return args


def with_cartridges(args, n64, carts, engine=False):
    """Batocera's settings for this game, copied and with the cartridges added. Its own file stays as it is."""
    at = args.index("--configdir") + 1
    cfg = read_settings(Path(args[at]))
    for section in ("Core", "Transferpak", *(f"Input-SDL-Control{p}" for p in (1, *OTHERS))):
        if not cfg.has_section(section):
            cfg.add_section(section)
    text = lambda path: '"' + os.fsencode(str(path)).decode("latin-1") + '"'
    cfg["Core"].update({
        "R4300Emulator": "1",                                   # Pokemon Stadium freezes at the N64 logo with the faster ones
        "SaveSRAMPath": text(f"{save_folder(n64)}/"),
    })
    for player in (1, *OTHERS):
        cart, pad = carts.get(player), cfg[f"Input-SDL-Control{player}"]
        cfg["Transferpak"][f"GB-rom-{player}"] = text(cart["cart"] if cart else "")
        cfg["Transferpak"][f"GB-ram-{player}"] = text(cart["save"] if cart and cart["ram"] else "")
        if cart:
            if pad.get("plugged", "False") != "True":           # nobody holds this one, but its cartridge still counts
                pad.update({"version": "2", "mode": "0", "device": "-1", "plugged": "True", "mouse": "False"})
            pad["plugin"] = "4"                                 # a Transfer Pak
        elif pad.get("plugin") == "4":
            pad["plugin"] = "2"
    shutil.rmtree(RUN, ignore_errors=True)
    RUN.mkdir(parents=True)
    args = [*args[:at], str(RUN), *args[at + 1:]]
    if engine:
        args = with_engine(args, cfg)
    with open(RUN / "mupen64plus.cfg", "w", encoding="latin-1") as f:
        cfg.write(f)
    return args


# ---------------------------------------------------------------- the link cable
# Batocera has a system for two linked Game Boys, which plays two different games when a small text file names them. The app
# writes that file. Batocera keeps separate saves for these; here they're links to the games' own, so there's still one save.
LINKED = "gb2players"


def link_name(a, b):
    return f"{label(a)} + {label(b)}"


def link_games(path):
    """[(rom, system)] that a pair's file names."""
    games = []
    with contextlib.suppress(OSError):
        for line in Path(path).read_text(encoding="utf-8", errors="surrogateescape").splitlines():
            system, _, name = line.strip().partition(":")
            if system.lower() in ("gb", "gbc") and name:
                games.append((str(ROMS / system.lower() / name), system.lower()))
    return games


def linked_pairs():
    """The pairs here: [{"path", "name", "games"}]"""
    folder = ROMS / LINKED
    pairs = [{"path": str(p), "name": p.stem, "games": link_games(p)} for p in (sorted(folder.glob("*.gb2")) if folder.is_dir() else ())]
    return [p for p in pairs if len(p["games"]) == 2]


def link_possible():
    if hippos.ON:
        return bool(hippos.core_file("tgbdual")) and esmenu.available()
    return (LIBRETRO / "tgbdual_libretro.so").exists()


def link_keys(path):
    name = Path(path).name.replace("=", "").replace("#", "")
    return {o: f'{LINKED}["{name}"].{o}' for o in ("autosave", "sync_saves")}


def link_up(a, b):
    """Make a pair of two (rom, system). Returns its file."""
    if not link_possible():
        raise PakError(f"This {OS} doesn't have TGB Dual, the emulator with the link cable.")
    if save_file(*a) == save_file(*b):
        raise PakError("Both players need a game of their own, because two games can't share one save. Make a copy first, with New copy.")
    for rom, _ in (a, b):
        ready_cart(rom)
    folder = ROMS / LINKED
    path = folder / (re.sub(r'[/\\:*?"<>|]', "", link_name(a[0], b[0])) + ".gb2")
    folder.mkdir(parents=True, exist_ok=True)
    write_atomic(path, "".join(f"{system}:{Path(rom).relative_to(ROMS / system)}\n" for rom, system in (a, b)).encode("utf-8", "surrogateescape"))
    one = share_saves((a, b))
    conf_edit({link_keys(path)["autosave"]: "0", link_keys(path)["sync_saves"]: None if one else "1"})
    log(f"link cable: {path} ({'one save' if one else 'copied saves'})")
    return str(path)


def share_saves(games):
    """Make the link cable use the games' own saves. False on a drive without symlinks, where Batocera copies them itself."""
    for rom, system in games:
        mine, side = save_file(rom, system), SAVES / LINKED / f"{Path(rom).stem}.srm"
        side.parent.mkdir(parents=True, exist_ok=True)
        if side.is_symlink() and os.readlink(side) == str(mine):
            continue
        if side.is_file() and not side.is_symlink():            # made by link play without this app
            backup(side, f"replaced/{side.stem}", "(from link play)")
        if side.is_symlink() or side.exists():
            side.unlink()
        try:
            os.symlink(mine, side)
        except OSError:
            return False
    return True


def unlink_pair(path):
    if Path(path).parent == ROMS / LINKED and Path(path).suffix == ".gb2":
        Path(path).unlink(missing_ok=True)
        conf_edit(dict.fromkeys(link_keys(path).values()))
        log(f"link cable: removed {path}")


def link_hook(event, state, rom):
    """Around link play: back both saves up first. Afterwards no old save state may undo what was traded."""
    for gb, system in link_games(rom):
        save = save_file(gb, system)
        now, key = digest(save), f"{system}/{Path(gb).name}"
        if event == "gameStart":
            backup(save, f"{system}/{save.stem}")
            state.setdefault("link_start", {})[key] = now
        elif state.get("link_start", {}).pop(key, now) != now:
            park_auto_state(system, gb, "save changed on the link cable")
            for n64, link in state["links"].items():
                if any(os.path.realpath(c["gb"]) == os.path.realpath(gb) for c in carts_in(link).values()):
                    park_auto_state("n64", n64, "save changed on the link cable")


# ---------------------------------------------------------------- 64DD disks for cartridges
# A cartridge such as F-Zero X takes a disk too. RetroArch loads both when the disk is named after the cartridge, and wants the
# drive's own ROM under another name than Batocera's other emulators do. The app arranges the names, with links where it can.
DD = "n64dd"
DD_BIOS = ("8d3d9f294b6e174bc7b1d2fd1c727530",)
DD_NAMES = ("64DD_IPL.bin", "Mupen64plus/IPL.n64")


def dd_bios():
    """The 64DD's own ROM, under either name, or None."""
    for name in DD_NAMES:
        path = USERDATA / "bios" / name
        if path.is_file() and hashlib.md5(path.read_bytes()).hexdigest() in DD_BIOS:
            return path
    return None


def dd_disks():
    """Disks that aren't in a cartridge's name: [{"path", "name"}]"""
    return [{"path": str(p), "name": p.stem} for p in walk(ROMS / DD, (".ndd",)) if Path(p.stem).suffix.lower() not in N64_EXTS]


def dd_carts():
    """Cartridges that say they can take a disk: the first letter of their code is a C."""
    found = {}
    for path in [*walk(ROMS / "n64", N64_EXTS), *walk(ROMS / DD, N64_EXTS)]:
        info = n64_header(path)
        if info and info["code"][:1] == "C":
            found.setdefault(Path(path).name, {"path": str(path), "name": nice(path)})
    return sorted(found.values(), key=lambda g: norm(g["name"]))


def dd_disk_of(cart):
    """The disk that's in a cartridge game now, or None."""
    side = ROMS / DD / f"{Path(cart).name}.ndd"
    return Path(os.readlink(side)).stem if side.is_symlink() else "A disk" if side.exists() else None


def dd_join(cart, disk):
    """Put a disk with a cartridge. disk None takes it out."""
    cart, folder = Path(cart), ROMS / DD
    game, side = folder / cart.name, folder / f"{cart.name}.ndd"
    keys = {o: f'{DD}["{cart.name.replace("=", "").replace("#", "")}"].{o}' for o in ("emulator", "core")}
    if disk is None:
        if side.is_symlink():
            side.unlink()
            if game.is_symlink():
                game.unlink()
        elif side.exists():
            raise PakError("This drive can't hold links, so the disk is a copy. Delete it in the roms/n64dd folder yourself.")
        conf_edit(dict.fromkeys(keys.values()))
        log(f"64DD: took the disk out of {cart}")
        return
    bios = dd_bios()
    if not bios:
        raise PakError("The 64DD's own ROM is missing. Put yours in the bios folder as 64DD_IPL.bin, then try again.")
    for name in DD_NAMES:
        there = USERDATA / "bios" / name
        if not there.exists():
            there.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(bios, there)
    if side.is_file() and not side.is_symlink():
        raise PakError("There already is a disk with this cartridge's name in roms/n64dd.")
    for link, target in ((game, cart), (side, Path(disk))):
        if link == target or link.is_symlink() and os.readlink(link) == str(target):
            continue
        if link.is_symlink():
            link.unlink()
        if not link.exists():
            try:
                os.symlink(target, link)
            except OSError:
                shutil.copy(target, link)
    conf_edit({keys["emulator"]: esmenu.EMULATOR, keys["core"]: esmenu.BASE})
    log(f"64DD: {disk} is in {cart}")


# ---------------------------------------------------------------- Hey You, Pikachu!
# The game needs its microphone, the Voice Recognition Unit. Batocera's emulators have none. The core has the unit's side of it,
# and listen.so has the hearing: see engine/listen.
VOICE_CRC = "D3F10E5D052EA579"
LISTEN, SPEECH = HERE / "listen.so", HERE / "speech.zip"
HEARD = Path(os.environ.get("TPAK_RUN", "/tmp/tpak2game") + "-heard.txt")
TRY_WORDS = (("Pikachu", "P IY K AH CH UW"), ("Hello", "HH AH L OW"), ("Thunderbolt", "TH AH N D ER B OW L T"))


def voice_game():
    """The path of Hey You, Pikachu!, if it's here."""
    return game_with(VOICE_CRC)


@functools.lru_cache(None)
def listen_loads():
    if os.environ.get("TPAK_ENGINE_LOADS"):
        return os.environ["TPAK_ENGINE_LOADS"] == "yes"
    if os.uname().machine != "x86_64" or not LISTEN.is_file() or not SPEECH.is_file():
        return False
    return subprocess.run([sys.executable, "-c", "import ctypes, sys; ctypes.CDLL(sys.argv[1], mode=2)", str(LISTEN)], capture_output=True, check=False).returncode == 0


def has_voice(state, rom):
    return any(os.path.realpath(rom) == os.path.realpath(x) for x in state.get("voice", {}))


def set_voice(rom, on):
    if on and not (listen_loads() and engine_loads()):
        raise PakError("The voice unit only works on a PC.")
    take_over("voice", rom, on, "Hey You, Pikachu!")
    log(f"voice unit {'on' if on else 'off'} for {rom}")


def unpack_speech(folder):
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(SPEECH) as z:
        z.extractall(folder)
    return folder


def with_voice(args):
    """The emulator's arguments with the voice unit in port 4."""
    args = own_core(args)
    pads, args = input_of(args)
    HEARD.unlink(missing_ok=True)
    settings = {"input": pads, "model": unpack_speech(RUN / "speech"), "log": HEARD}
    path = RUN / "listen.txt"
    path.write_bytes(b"".join(k.encode() + b"=" + os.fsencode(str(v)) + b"\n" for k, v in settings.items()))
    os.environ["TPAK_LISTEN"] = str(path)
    return ["--input", str(LISTEN), *args]


def try_microphone():
    """Listen once: (the word that was heard or None, how loud it got). Another process does it, with the sound system to itself."""
    if not listen_loads():
        raise PakError("The voice unit only works on a PC.")
    code = """if 1:
        import ctypes, sys
        sdl = ctypes.CDLL("libSDL2-2.0.so.0", mode=ctypes.RTLD_GLOBAL)
        sdl.SDL_Init(0)
        loud = ctypes.c_int()
        print(ctypes.CDLL(sys.argv[1]).TryMicrophone(*(a.encode() for a in sys.argv[2:5]), ctypes.byref(loud)), loud.value)"""
    with tempfile.TemporaryDirectory() as folder:
        heard = Path(folder) / "heard.txt"
        try:
            ran = subprocess.run([sys.executable, "-c", code, str(LISTEN), str(unpack_speech(Path(folder) / "speech")), str(heard), "\n".join(s for _, s in TRY_WORDS)],
                                 capture_output=True, text=True, timeout=20, check=False)
            word, loud = map(int, ran.stdout.split()[-2:])
        except (subprocess.TimeoutExpired, ValueError):
            raise PakError("The microphone couldn't be tried on this computer.") from None
        if word == -2:
            log("microphone: " + (heard.read_text().strip() if heard.exists() else "nothing"))
            raise PakError("No microphone was found. Plug one in, and pick it as the input in the sound settings.")
    return TRY_WORDS[word][0] if word >= 0 else None, loud


# ---------------------------------------------------------------- Memory Paks
# Batocera starts N64 games in Mupen64Plus or in RetroArch, and each keeps a game's Memory Paks in a file of its own:
# <ROM's full name>.mpk with four paks in it, and four paks inside <ROM's name>.srm. The app keeps a player's the same in both.
RZIP = b"#RZIPv"


def pak_support():
    """{CRC: whether that N64 game uses a Memory Pak}, from the emulator's own list."""
    if not PAK_GAMES:
        by_md5, crcs = {}, []
        for part in ENGINE_GAMES.read_text(encoding="latin-1").split("\n[")[1:] if ENGINE_GAMES.is_file() else ():
            row = dict(line.split("=", 1) for line in part.splitlines()[1:] if "=" in line)
            by_md5[part[:32]] = row
            crcs.append(row)
        for row in crcs:
            base = row if "RefMD5" not in row or "Mempak" in row else by_md5.get(row["RefMD5"], row)
            PAK_GAMES[row.get("CRC", "").replace(" ", "").upper()] = base.get("Mempak", "No") == "Yes"
    return PAK_GAMES


PAK_GAMES = {}


def pak_games():
    """The N64 games here that use a Memory Pak, or might: [{"path", "name", "code"}]"""
    games, support = [], pak_support()
    for path in walk(ROMS / "n64", N64_EXTS + ARCHIVES):
        info = n64_header(path)
        if not info or support.get(info["crc"], True):
            games.append({"path": str(path), "name": nice(path), "code": info["code"] if info else ""})
    return sorted(games, key=lambda g: norm(g["name"]))


def pak_files(rom):
    """Where the two emulators keep this game's Memory Paks: (Mupen64Plus's file, RetroArch's file)"""
    return SAVES / "n64" / f"{Path(rom).name}.mpk", save_file(rom, "n64", N64_EXTS)


def game_pak(rom, player=1):
    """A player's Memory Pak in a game: the one that was used last. None when there is none yet."""
    found, skip = [], (player - 1) * mempak.SIZE
    for path, at in zip(pak_files(rom), (skip, 0x800 + skip)):
        with contextlib.suppress(OSError):
            data = path.read_bytes()[at:at + mempak.SIZE]
            if mempak.formatted(data):
                found.append((bool(mempak.notes(data)), path.stat().st_mtime, data))
    return max(found)[2] if found else None


def scan_paks():
    """The Memory Pak files here, newest first: [{"path", "name", "notes" or None when it can't be read}]"""
    PAKS.mkdir(parents=True, exist_ok=True)
    found = []
    for path in sorted(PAKS.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if path.suffix.lower() in mempak.ENDINGS and path.is_file() and path.stat().st_size < 0x40000:
            data = mempak.read_file(path.read_bytes())
            found.append({"path": str(path), "name": path.stem, "notes": mempak.notes(data) if data else None})
    return found


def keep_pak(data, name):
    """Put a Memory Pak among the files, unless the same one is there already. Returns its path."""
    PAKS.mkdir(parents=True, exist_ok=True)
    for path in PAKS.glob("*.mpk"):
        if path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data:
            os.utime(path)
            return str(path)
    name = re.sub(r"[^\w ()',.-]", "", name).strip() or "Memory Pak"
    base = f"{name} {time.strftime('%Y-%m-%d %H.%M')}"
    path, n = PAKS / f"{base}.mpk", 1
    while path.exists():
        n += 1
        path = PAKS / f"{base} ({n}).mpk"
    write_atomic(path, data)
    log(f"kept Memory Pak {path}")
    return str(path)


def read_pak(path):
    data = mempak.read_file(Path(path).read_bytes())
    if not data:
        raise PakError("This file isn't a Memory Pak that the app can read. It may be damaged.")
    return data


def setting(rom, option):
    """What Batocera uses for this game: its own choice, else the one for all N64 games."""
    name = Path(rom).name.replace("=", "").replace("#", "")
    return next((v for v in (conf_get(k) for k in (f'n64["{name}"].{option}', f"n64.{option}", f"global.{option}")) if v not in (None, "", "auto")), None)


def put_pak(path, rom, player=1):
    """Put a Memory Pak file in a game, in a player's controller. The game's own pak is kept as a file. Returns that file, if any."""
    kept = put_in_game(read_pak(path), rom, player)
    log(f"put Memory Pak {path} in {rom} for player {player}")
    return kept


def put_in_game(data, rom, player=1):
    not_playing("change its Memory Pak")
    with locked():
        state = load_state()
        if player in carts_in(state["links"].get(str(rom), {"out": True})):
            raise PakError(f"Player {player}'s controller has a Transfer Pak in this game, and a controller holds one pak at a time. "
                           "Eject the cartridge first.")
        old, at = game_pak(rom, player), (player - 1) * mempak.SIZE
        kept = keep_pak(old, f"{nice(rom)}, before") if old and old != data and mempak.notes(old) else None
        standalone, srm = pak_files(rom)
        now = srm.read_bytes() if srm.exists() else b"\xff" * 0x800 + b"".join(mempak.blank() for _ in range(4)) + b"\xff" * 0x28000
        if now.startswith(RZIP) or len(now) < 0x20800:
            raise PakError("RetroArch keeps this game's save in a form that the app can't change. Turn off save compression in RetroArch.")
        if Path(rom).suffix.lower() not in ARCHIVES:               # Mupen64Plus doesn't open archives
            backup(standalone, f"n64/{srm.stem}")
            paks = standalone.read_bytes() if standalone.exists() else b""
            if len(paks) != mempak.SIZE * 4:
                paks = b"".join(mempak.blank() for _ in range(4))
            write_atomic(standalone, paks[:at] + data + paks[at + mempak.SIZE:])
        backup(srm, f"n64/{srm.stem}")
        write_atomic(srm, now[:0x800 + at] + data + now[0x800 + at + mempak.SIZE:])
        park_auto_state("n64", srm, "another Memory Pak was put in")
        name = Path(rom).name.replace("=", "").replace("#", "")
        for core in ("mupen64plus", "parallel-n64"):               # RetroArch may have another pak in that controller
            if (setting(rom, f"{core}-pak{player}") or ("memory" if player == 1 else "none")) != "memory":
                conf_edit({f'n64["{name}"].{core}-pak{player}': "memory"})
    return kept


def take_pak(rom, player=1):
    """Copy a game's Memory Pak to a file."""
    data = game_pak(rom, player)
    if not data or not mempak.notes(data):
        raise PakError("This game has no saves on its Memory Pak yet.")
    return keep_pak(data, nice(rom) + (f", player {player}" if player > 1 else ""))


def delete_pak(path):
    if Path(path).parent == PAKS:
        backup(path, "memory-paks", "(deleted in the app)")
        Path(path).unlink()


def real_pak():
    return realpak.connected(realpak.find_memory, "a Memory Pak")


def dump_pak(progress=None):
    """Copy a real Memory Pak to a file. Returns its path."""
    with real_pak() as pak:
        data = pak.read_all(step_counter(pak.SIZE * 2, progress))
    return keep_pak(data, "Real Memory Pak")


def write_pak(path, progress=None):
    """Put a file on a real Memory Pak. What was on it is kept as a file."""
    kept = put_on_real(read_pak(path), None, progress)
    log(f"wrote {path} to a real Memory Pak")
    return kept


# A place is where a pak is: ("file", path), ("game", ROM, player) or ("real", player)
def pak_at(place, progress=None):
    kind, where, *player = place
    if kind == "file":
        return read_pak(where)
    if kind == "game":
        return game_pak(where, *player) or mempak.blank()
    with realpak.connected(realpak.find_memory, "a Memory Pak", where) as pak:
        data = pak.read_all(step_counter(pak.SIZE * 2, progress))
    if not mempak.formatted(data):
        raise PakError("This Memory Pak is empty in a way that only an N64 can fix. Let a game format it first.")
    return data


def put_at(place, data, before, progress=None):
    """Replace the pak in a place, given what was read from it. That is kept in the backups."""
    kind, where, *player = place
    if kind == "file":
        if read_pak(where) != before:
            raise PakError("This file changed in the meantime. Try again.")
        backup(where, "memory-paks", "(before moving a save)")
        write_atomic(Path(where), data)
    elif kind == "game":
        put_in_game(data, where, *player)
    else:
        put_on_real(data, where, progress, before)


def move_note(source, slot, target, remove=False, progress=None):
    """Copy one save from a pak to another, wherever they are. The original only goes away once the copy is in place."""
    if source == target:
        raise PakError("Pick two different Memory Paks.")
    part = lambda n: progress and (lambda x: progress(min(99, (n * 100 + x) // 4)))
    one, other = pak_at(source, part(0)), pak_at(target, part(1))
    try:
        new = mempak.with_save(other, one, slot)
    except mempak.NoRoom as e:
        raise PakError(str(e)) from None
    put_at(target, new, other, part(2))
    if remove:
        put_at(source, mempak.without(one, slot), one, part(3))
    log(f"{'moved' if remove else 'copied'} a save from Memory Pak {source} to {target}")


def put_on_real(data, player=None, progress=None, expected=None):
    with realpak.connected(realpak.find_memory, "a Memory Pak", player) as pak:
        old = pak.read_all(step_counter(pak.SIZE * 4, progress))
        if expected is not None and old != expected:
            raise PakError("A different Memory Pak is in the controller now, so nothing was written.")
        kept = keep_pak(old, "Real Memory Pak, before") if any(old) else None
        pak.write_all(data, old, step_counter(pak.SIZE * 4, progress and (lambda n: progress(min(99, 50 + n)))))
    return kept


# ---------------------------------------------------------------- Game Boy Camera photos
def films(gb):
    """The Camera saves here that have photos: [{"path", "name", "photos": [(number, dots)]}]"""
    paths = [(save_file(x["path"], x["system"]), x["name"]) for x in gb if re.search(r"(GAMEBOY|POCKET) ?CAMERA", x["title"])]
    if FILM.is_dir():
        paths += [(p, p.stem) for p in sorted(FILM.glob("*.sav"), reverse=True)]
    found = []
    for path, name in paths:
        with contextlib.suppress(OSError):
            photos = camera.photos(Path(path).read_bytes())
            if photos:
                found.append({"path": str(path), "name": name, "photos": photos})
    return found


def dump_camera(progress=None):
    """Copy the save of a real Game Boy Camera, which has the photos in it. Returns its path."""
    with realpak.connected() as cart:
        if cart.chip != "camera":
            raise PakError(f"The cartridge in the Transfer Pak is {cart.title}, not a Game Boy Camera.")
        data = cart.read_save(None, step_counter(cart.ram * 2, progress))
    FILM.mkdir(parents=True, exist_ok=True)
    for path in FILM.glob("*.sav"):
        if path.read_bytes() == data:
            return str(path)
    path = FILM / f"Game Boy Camera {time.strftime('%Y-%m-%d %H.%M.%S')}.sav"
    write_atomic(path, data)
    log(f"copied a Game Boy Camera to {path}")
    return str(path)


def save_photos(film, photos):
    """Write photos as pictures, where Batocera keeps its screenshots. Returns how many there were."""
    name = re.sub(r"[^\w ().-]", "", film["name"]).strip()
    for number, dots in photos:
        write_atomic(PHOTOS / f"{name} photo {number:02}.png", camera.png(dots))
    return len(photos)


# ---------------------------------------------------------------- the Bio Sensor of Tetris 64
# Mupen64Plus has a pretend one with a steady pulse of 64. It takes the first pak that a game supports when a controller's
# setting names no pak at all, and that's the Bio Sensor in the only game that has one.
BIO_CRC = "963ADBA6F7D5C89B"
BIO_CORE = "glide64mk2"
CANT_STEP_IN = "The app can't step in when a game starts " + ("on this computer" if hippos.ON else "from this kind of drive") + ", so this can't be used here."


def game_with(crc):
    """The path of the N64 game with this checksum in its header, if it's here."""
    for path in walk(ROMS / "n64", N64_EXTS + ARCHIVES):
        info = n64_header(path)
        if info and info["crc"] == crc:
            return str(path)
    return None


def bio_game():
    """The path of Tetris 64, if it's here."""
    return game_with(BIO_CRC)


def set_bio(rom, on):
    """Switch the pretend Bio Sensor on or off."""
    take_over("bio", rom, on, "Tetris 64")
    log(f"Bio Sensor {'on' if on else 'off'} for {rom}")


def take_over(kind, rom, on, name):
    """Have the app start a game in Mupen64Plus itself, or stop doing that. state[kind] remembers which emulator it had."""
    not_playing("change this")
    if on and Path(rom).suffix.lower() in ARCHIVES:
        raise PakError(f"This only works when {name} isn't zipped. Unzip it in the roms/n64 folder, update the game list, and try again.")
    if on and not (BIN.exists() or REAL_BIN.exists()):
        raise PakError(f"This {OS} doesn't have Mupen64Plus, the emulator that can do this.")
    if on and not hooks_work():
        raise PakError(CANT_STEP_IN)
    conf_name = Path(rom).name.replace("=", "").replace("#", "")
    keys = [f'n64["{conf_name}"].{option}' for option in ("emulator", "core")]
    with locked():
        state = load_state()
        games = state.setdefault(kind, {})
        if on and str(rom) not in games:
            games[str(rom)] = {}
            if not hippos.ON and (setting(rom, "emulator") or esmenu.usual_emulator()) != "mupen64plus":
                games[str(rom)] = {"previous": list(conf_edit(dict(zip(keys, ("mupen64plus", BIO_CORE)))).values())}
                state["restart"] = time.time()
        elif not on and str(rom) in games:
            old = games.pop(str(rom)).get("previous")
            if old and conf_get(keys[0]) == "mupen64plus":
                conf_edit(dict(zip(keys, old)))
                state["restart"] = time.time()
            helper_off()
        save_state(state)


def can_step_in():
    """Whether the app can start games in Mupen64Plus itself, on HippOS."""
    return hippos.ON and BIN.exists() and VIDEO.exists() and engine_loads()


def hooks_work():
    """Batocera only calls scripts it may run, which some kinds of drive don't allow."""
    if hippos.ON:
        return can_step_in() and esmenu.available()
    return os.access(USERDATA / "system/scripts/tpak2game", os.X_OK)


# ---------------------------------------------------------------- RetroAchievements
# Mupen64Plus has none, so games that the app takes out of RetroArch, or steps into, get them from achieve.so. It uses the
# login and the switch from Batocera's own settings. The site counts casual unlocks only: hardcore is for emulators it has checked.
ACHIEVE = HERE / "achieve.so"
EARNED = Path(os.environ.get("TPAK_RUN", "/tmp/tpak2game") + "-achievements.txt")


def achievements_wanted(rom):
    """Whether Batocera's achievements are on for this game, with a login: (user, token) or None."""
    if (setting(rom, "retroachievements") or "0").lower() not in ("1", "true", "on", "yes"):
        return None
    login = conf_get("global.retroachievements.username"), conf_get("global.retroachievements.token")
    return login if all(login) else None


def chime(path):
    """Two short notes, as a sound file."""
    rate, notes = 22050, ((988, .09), (1319, .32))
    wave = b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * f * i / rate) * (1 - i / (rate * t)))) for f, t in notes for i in range(int(rate * t)))
    path.write_bytes(b"RIFF" + struct.pack("<I", 36 + len(wave)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16) + b"data" + struct.pack("<I", len(wave)) + wave)


def own_core(args):
    """The arguments with the app's own emulator core, and the rest as Batocera has it. RUN exists afterwards."""
    if str(ENGINE) not in args:
        at = args.index("--configdir") + 1
        cfg = read_settings(Path(args[at]))
        if not cfg.has_section("Core"):
            cfg.add_section("Core")
        if args[at] != str(RUN):
            shutil.rmtree(RUN, ignore_errors=True)
            RUN.mkdir(parents=True)
        args = with_engine([*args[:at], str(RUN), *args[at + 1:]], cfg, tower=False)
        with open(RUN / "mupen64plus.cfg", "w", encoding="latin-1") as f:
            cfg.write(f)
    RUN.mkdir(parents=True, exist_ok=True)
    return args


def input_of(args):
    """(the plugin that reads the controllers, the arguments without it)"""
    if "--input" not in args:
        return PLUGINS / "mupen64plus-input-sdl.so", args
    at = args.index("--input")
    return args[at + 1], [*args[:at], *args[at + 2:]]


def with_achievements(args, rom):
    """The emulator's arguments with achievements added, or as they were when that can't be done."""
    login = achievements_wanted(rom)
    if not login or not ACHIEVE.is_file() or not engine_loads():
        return args
    pads, args = input_of(own_core(args))                      # only the app's own core tells about every screen refresh
    chime(RUN / "achievement.wav")
    EARNED.unlink(missing_ok=True)
    settings = {"input": pads, "rom": rom, "user": login[0], "token": login[1], "agent": f"TPak2Game/{version() or '0.0.0'} (Linux) Mupen64Plus/2.6.0",
                "log": EARNED, "sound": RUN / "achievement.wav", "host": os.environ.get("TPAK_ACHIEVE_HOST", "")}
    path = RUN / "achieve.txt"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(b"".join(k.encode() + b"=" + os.fsencode(str(v)) + b"\n" for k, v in settings.items()))
    os.environ["TPAK_ACHIEVE"] = str(path)
    return ["--input", str(ACHIEVE), *args]


def tell_achievements():
    """After a game: what was earned, as a message in Batocera's menu."""
    try:
        lines = EARNED.read_text(encoding="utf-8", errors="replace").splitlines()
        EARNED.unlink()
    except OSError:
        return
    earned = [line.split(" ", 2)[2] for line in lines if line.startswith("EARNED ")]
    problems = [line[8:] for line in lines if line.startswith("PROBLEM ")]
    log("achievements: " + (" | ".join(lines) or "nothing heard"))
    text = f"Achievement{'' if len(earned) == 1 else 's'} earned: {', '.join(earned)}" if earned else f"Achievements didn't work this time. {problems[0]}" if problems else ""
    if text:
        with contextlib.suppress(OSError, ValueError):
            urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:1234/notify", text.encode(), {"Content-Type": "text/plain"}), timeout=3).close()


# ---------------------------------------------------------------- direct controllers
# raphnet's plugin lets the game talk to the real controllers, with whatever is in their slots. It replaces every other
# controller, so it's only used while an adapter is connected, and not for a game whose cartridges are pretend ones.
DIRECT = HERE / "direct.so"


def direct_loads():
    """Whether this Batocera can use the plugin that comes with the app."""
    if os.environ.get("TPAK_ENGINE_LOADS"):
        return os.environ["TPAK_ENGINE_LOADS"] == "yes"
    if os.uname().machine != "x86_64" or not DIRECT.is_file():
        return False
    ran = subprocess.run([sys.executable, "-c", "import ctypes, sys; ctypes.CDLL(sys.argv[1], mode=2)", str(DIRECT)], capture_output=True, check=False)
    return ran.returncode == 0


def set_direct(on):
    if on:
        if not (BIN.exists() or REAL_BIN.exists()):
            raise PakError(f"This {OS} doesn't have Mupen64Plus, the emulator that can do this.")
        if not direct_loads():
            raise PakError("Direct controllers only work on a PC, with Batocera 42 or later or HippOS.")
        if not hooks_work():
            raise PakError(CANT_STEP_IN)
    set_options(direct=bool(on))
    log(f"direct controllers {'on' if on else 'off'}")


def has_direct(state, rom):
    """Whether this game gets the real controllers now."""
    return bool(state.get("direct")) and not has_bio(state, rom) and next(links_for(state, "n64", rom), None) is None \
        and bool(realpak.adapters()[0]) and direct_loads()


TRAIN_CRCS = {"17C54A614A83F2E7", "CF1388792A6144CB", "68D128AE67D60F21"}     # Densha de Go! 64, whose train controller goes in port 3


def with_direct(args, rom):
    """The emulator's arguments with raphnet's plugin. Pokemon Stadium also gets the emulator core that can run it."""
    ports = sum(a[3] for a in realpak.adapters()[0])
    if (n64_header(rom) or {}).get("crc") in TRAIN_CRCS and ports == 2:
        os.environ["TPAK_PORTS"] = "13"                        # a dual adapter's second port is the N64's third
    args = ["--input", str(DIRECT), *args]
    if n64_game(rom)["rule"] in TOWER_RULES and engine_loads() and (not hippos.ON or ENGINE_VIDEO.exists()):
        at = args.index("--configdir") + 1
        cfg = read_settings(Path(args[at]))
        if not cfg.has_section("Core"):
            cfg.add_section("Core")
        cfg["Core"]["R4300Emulator"] = "1"
        shutil.rmtree(RUN, ignore_errors=True)
        RUN.mkdir(parents=True)
        args = with_engine([*args[:at], str(RUN), *args[at + 1:]], cfg)
        with open(RUN / "mupen64plus.cfg", "w", encoding="latin-1") as f:
            cfg.write(f)
    return args


def has_bio(state, rom):
    return any(os.path.realpath(rom) == os.path.realpath(x) for x in state.get("bio", {}))


def with_bio(args):
    """Batocera's settings for this game, copied, with no pak named for the first two controllers. See above."""
    at = args.index("--configdir") + 1
    cfg = read_settings(Path(args[at]))
    for player in (1, 2):
        section = f"Input-SDL-Control{player}"
        if cfg.has_section(section):
            cfg[section]["plugin"] = "0"
    shutil.rmtree(RUN, ignore_errors=True)
    RUN.mkdir(parents=True)
    with open(RUN / "mupen64plus.cfg", "w", encoding="latin-1") as f:
        cfg.write(f)
    return [*args[:at], str(RUN), *args[at + 1:]]


def read_settings(folder):
    cfg = configparser.ConfigParser(interpolation=None, strict=False)
    cfg.optionxform = str
    cfg.read(folder / "mupen64plus.cfg", encoding="latin-1")
    return cfg


# ---------------------------------------------------------------- game start / stop
def park_auto_state(system, rom, why):
    """An auto save state holds old save memory and would undo the other console's progress."""
    pattern = glob.escape(str(SAVES / system / Path(rom).stem)) + ".state.auto*"
    for path in glob.glob(pattern):
        dest = BACKUPS / "auto-states" / system / f"{time.strftime('%Y%m%d-%H%M%S')}-{Path(path).name}"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(path, dest)
        log(f"moved auto state {path} -> {dest} ({why})")


def links_for(state, system, rom):
    """Links that this launch uses."""
    rom = os.path.abspath(rom)
    for n64, link in state["links"].items():
        mine = n64 if system == "n64" else link["gb"]
        if system != "n64" and link["system"] != system:
            continue
        if rom == mine or os.path.realpath(rom) == os.path.realpath(mine):
            yield n64, link


def swap_chosen(state, n64, link):
    """Plug in the cartridge picked in Advanced Game Options, if it isn't the one in the pak."""
    link.pop("swap_failed", None)
    chosen = conf_get(cart_key(n64))
    gb = next((p for p in link.get("loaded", ()) if esmenu.cart_id(p) == chosen), None)
    if not gb or gb == link["gb"] or chosen == link.get("before_live"):    # playing live swapped it since
        return link
    link.pop("before_live", None)
    try:
        new = plug(state, n64, gb, system_of(gb))
        log(f"swapped to {gb} for {n64}")
        return new
    except PakError as e:
        link["swap_failed"] = f"{nice(gb)} couldn't be plugged in. {e}"
        log(f"swap {n64}: {e}")
        return link


def hook(event, system, emulator="", core="", rom=""):
    if system not in ("n64", "gb", "gbc", LINKED) or event not in ("gameStart", "gameStop"):
        return
    with locked():
        state = load_state()
        if system == LINKED:
            link_hook(event, state, rom)
            save_state(state)
            return
        if system == "n64" and (event == "gameStop" and state.pop("stepped_in", None) or
                                emulator == "mupen64plus" and event == "gameStart" and (has_bio(state, rom) or has_voice(state, rom) or has_direct(state, rom))):
            try:
                if event == "gameStop":
                    helper_off()
                    realpak.wake()
                else:
                    helper_on()
                    state["stepped_in"] = True
            except OSError as e:
                log(f"stepping in: {e!r}")
        if system == "n64" and event == "gameStop":
            tell_achievements()
            if HEARD.exists():
                log("voice unit: " + " | ".join(HEARD.read_text(errors="replace").splitlines()[-12:]))
                HEARD.unlink(missing_ok=True)
        if event == "gameStart" and system != "n64":
            for link in state["links"].values():
                for cart in link.get("players", {}).values():
                    if os.path.realpath(cart["gb"]) == os.path.realpath(rom):
                        backup(save_file(cart["gb"], cart["system"]), backup_folder(cart))
        for n64, link in list(links_for(state, system, rom)):
            try:
                if event == "gameStart" and system == "n64":
                    link = swap_chosen(state, n64, link)
                    if link.get("live"):
                        link = live_start(state, n64, link)
                repair(n64, link)
                if event == "gameStop" and system == "n64":
                    finish_several(n64, link)
                    guard_save(n64, link)
                    live_stop(link)
                now = digest(link["save"])
                if event == "gameStart":
                    copy = backup(link["save"], backup_folder(link))
                    link.pop("good_copy", None)
                    link.pop("rescued", None)
                    if system == "n64" and copy and pokemon_save_ok(link["cart"], copy.read_bytes()):
                        link["good_copy"] = str(copy)
                    link["at_start"] = now
                    if system == "n64":
                        link["wrong_core"] = "" if core == SETTINGS["core"] or link.get("playing") else (core or emulator)
                elif link.pop("at_start", now) != now:
                    if system == "n64":
                        park_auto_state(link["system"], link["gb"], "save changed on N64")
                    else:
                        park_auto_state("n64", n64, "save changed on Game Boy")
            except (PakError, OSError) as e:
                log(f"{event} {rom}: {e}")
        save_state(state)


# ---------------------------------------------------------------- real cartridges
def blank(data):
    return len(set(data)) <= 1


def header_of(rom):
    """The part of a ROM's header that tells one Game Boy game and version from another."""
    data = head(rom, 0x150, GB_EXTS)
    return data[0x134:0x150] if data and len(data) == 0x150 else None


def match_cart(header):
    """(ROM in the library, system) of the same game as a real cartridge, or None."""
    for system in ("gb", "gbc"):
        for path in walk(ROMS / system, GB_EXTS + ARCHIVES):
            if header_of(path) == header:
                return str(path), system
    return None


def last_seen(cart):
    """What this cartridge held when this app last read or wrote it. That's how a change made elsewhere shows."""
    try:
        return (REAL / f"{cart.id}.sav").read_bytes()
    except OSError:
        return None


def remember(cart, data):
    write_atomic(REAL / f"{cart.id}.sav", data)
    (REAL / f"{cart.id}.unfinished").unlink(missing_ok=True)


def dump_folder(cart):
    return f"real-cartridges/{re.sub(r'[^A-Za-z0-9]+', ' ', cart.title).strip() or 'Unknown'} {cart.id[:6]}"


def keep_dump(cart, data):
    """A dated copy of what's on the cartridge."""
    REAL.mkdir(parents=True, exist_ok=True)
    fresh = REAL / "reading.sav"
    write_atomic(fresh, data)
    try:
        return backup(fresh, dump_folder(cart), "(from the real cartridge)")
    finally:
        fresh.unlink(missing_ok=True)


def step_counter(total, progress):
    done = [0]

    def step(n):
        done[0] += n
        if progress and done[0] % 1024 == 0:
            progress(min(99, done[0] * 100 // total))
    return step


def real_player(wanted=None, fits=None):
    """Which controller has the right real cartridge, when there is more than one to choose from. None for the first there is."""
    if len(realpak.places()) < 2:
        return None
    with_pak = [x for x in realpak.look() if x["id"]]
    right = [x for x in with_pak if x["id"] == wanted or fits and fits(x["header"])]
    return right[0]["player"] if right and len(with_pak) > 1 else None


def look_at_cart():
    """What the screen shows about the cartridge that's connected now."""
    with realpak.connected() as cart:
        cart.supported()
        info = {"id": cart.id, "title": cart.title, "ram": cart.ram, "size": cart.rom_size, "adapter": cart.adapter.name,
                "header": cart.header, "color": cart.color, "japan": cart.japan, "firmware": ""}
        with contextlib.suppress(PakError):
            info["firmware"] = cart.adapter.version()
    info["rom"] = match_cart(info["header"])
    return info


def check_cart_save(rom, data):
    if blank(data):
        raise PakError("There is no save on this cartridge yet. If there used to be one, its battery may be empty.")
    if rom and pokemon_save_ok(ready_cart(rom)[0], data) is False:
        raise PakError("The save on this cartridge is damaged, so it wasn't used. A copy is in the backups folder.")


def same_game(cart, wanted):
    if cart.id != wanted:
        raise PakError("This is a different cartridge than before. Choose Look again first.")


def dump_save(wanted, progress=None):
    """Copy the real cartridge's save to this computer. Returns (dated copy, whether a game here uses it now)."""
    with realpak.connected() as cart:
        same_game(cart, wanted)
        data = cart.read_save(last_seen(cart), step_counter(cart.ram * 2, progress))
        copy = keep_dump(cart, data)
        rom = match_cart(cart.header)
        check_cart_save(rom and rom[0], data)
        if rom:
            with locked():
                state = load_state()
                use_save(state, *rom, data)
                save_state(state)
        remember(cart, data)
    log(f"read the save of {cart.title} ({cart.id})")
    return str(copy), bool(rom)


def use_save(state, rom, system, data, why="save came from the real cartridge"):
    """Make data the save of a Game Boy game here, and of every N64 game that has it plugged in."""
    save = save_file(rom, system)
    old = save.read_bytes() if save.exists() else b""
    if old[:len(data)] != data:
        backup(save, f"{system}/{save.stem}", f"(before: {why})")
        write_atomic(save, data + old[len(data):])       # some emulators keep the clock after the save
        park_auto_state(system, rom, why)
    for n64, link in state["links"].items():
        if any(cart["gb"] == str(rom) for cart in link.get("players", {}).values()):
            park_auto_state("n64", n64, why)
        if link["gb"] == str(rom):
            if link["mode"] == "copy":
                link["synced"] = digest(side_files(n64)[1])     # so that the new save wins
            sync_save(n64, link)
            park_auto_state("n64", n64, why)


def our_save(rom, system, size):
    """This computer's save, if it's fit for a real cartridge."""
    save = save_file(rom, system)
    data = save.read_bytes()[:size] if save.exists() else b""
    if len(data) < size or blank(data):
        raise PakError("There is no save for this game on this computer yet.")
    if pokemon_save_ok(ready_cart(rom)[0], data) is False:
        raise PakError("The save on this computer is damaged, so it wasn't put on the cartridge.")
    return data


def store_save(cart, data, force=False, progress=None):
    """Put a save on the real cartridge. Returns False when it was already there.

    The cartridge's own save is copied here first. Unless forced, it's only replaced when it's
    the one this app last saw, so progress made on a real Game Boy is never lost silently."""
    data, seen = cart.tidy(data), last_seen(cart)
    step = step_counter(cart.ram * 2, progress)
    now = cart.read_save(seen, step)
    if now == data:
        remember(cart, now)
        return False
    keep_dump(cart, now)
    mark = REAL / f"{cart.id}.unfinished"
    if now != seen and not blank(now) and not force and not mark.exists():
        raise realpak.Changed("The cartridge has a save that this computer hasn't seen, maybe from playing on a real Game Boy. "
                              "Replacing it can undo progress. A copy of it is in the backups folder either way.")
    write_atomic(mark, b"")
    try:
        cart.write_save(data, now, step)
    except realpak.Damaged:
        raise
    except PakError:
        mark.unlink(missing_ok=True)
        raise
    remember(cart, data)
    log(f"wrote the save of {cart.title} ({cart.id})")
    return True


def put_save(wanted, force=False, progress=None):
    """This computer's save goes on the real cartridge."""
    with realpak.connected() as cart:
        same_game(cart, wanted)
        rom = match_cart(cart.header)
        if not rom:
            raise PakError("This computer doesn't have this Game Boy game.")
        return store_save(cart, our_save(*rom, cart.ram), force, progress)


def copy_rom(wanted, progress=None):
    """Copy the game itself from the real cartridge into the library."""
    with realpak.connected() as cart:
        same_game(cart, wanted)
        data = cart.read_rom(step_counter(cart.rom_size, progress))
        system = "gbc" if cart.color else "gb"
        name = re.sub(r"[^A-Za-z0-9]+", " ", cart.title).strip().title() or "Game"
        name += (" (Japan)" if cart.japan else "") + " (cartridge)"
    dest, n = ROMS / system / f"{name}.{system}", 1
    while dest.exists():
        n += 1
        dest = ROMS / system / f"{name} {n}.{system}"
    write_atomic(dest, data)
    log(f"copied {dest} from the real cartridge")
    return str(dest)


LIVE_MAX = 0x10000       # the N64 emulator scrambles the few bigger saves, such as the Game Boy Camera's


def set_live(n64, on):
    if on and not os.access(USERDATA / "system" / "scripts" / "tpak2game", os.X_OK):
        raise PakError("Live play needs a drive that can run scripts, and this one can't (exFAT or NTFS). "
                       "Copying the save to and from the cartridge still works.")
    with locked():
        state = load_state()
        link = state["links"][str(n64)]
        link["live"] = bool(on)
        link.pop("live_note", None)
        save_state(state)


def live_start(state, n64, link):
    """Play live: bring in the real cartridge's save, and its game if another one is plugged in."""
    link.pop("live_note", None)
    link.pop("live_cart", None)
    try:
        mine = lambda header: (match_cart(header) or [None])[0] == link["gb"]
        with realpak.connected(player=real_player(fits=mine)) as cart:
            if cart.ram > LIVE_MAX:
                raise PakError("The N64 emulator can't handle a save as big as this cartridge's.")
            rom = match_cart(cart.header)
            if not rom:
                raise PakError("The real cartridge's game isn't on this computer yet, so it couldn't be used. Open Real cartridge to copy it.")
            rule = n64_game(n64)["rule"]
            if rom[0] != link["gb"] and not fits(rule, {"key": norm((gb_header(rom[0]) or {}).get("title", "") + " " + Path(rom[0]).stem)}):
                raise PakError("The real cartridge doesn't work with this N64 game, so the one on this computer was used.")
            seen = last_seen(cart)
            data = cart.read_save(seen)
            keep_dump(cart, data)
            save = save_file(*rom)
            ours = save.read_bytes()[:cart.ram] if save.exists() else b""
            ahead = data == seen and ours != data and len(ours) == cart.ram and not blank(ours)
            unfinished = (REAL / f"{cart.id}.unfinished").exists()
            if not ahead and not unfinished:             # otherwise this computer is further, and the cartridge catches up at the end
                check_cart_save(rom[0], data)
                remember(cart, data)
            if rom[0] != link["gb"]:
                link = plug(state, n64, *rom)
                link["before_live"] = conf_get(cart_key(n64))
            if not ahead and not unfinished:
                use_save(state, *rom, data)
            link["live_cart"] = cart.id
            log(f"live: {cart.title} for {n64}")
    except (PakError, OSError) as e:
        link["live_note"] = [False, "Last time wasn't live. " + (str(e) if isinstance(e, PakError) else "The drive refused something.")]
        log(f"live start {n64}: {e}")
    return link


def live_stop(link):
    """Play live: the save goes back on the real cartridge."""
    wanted = link.pop("live_cart", None)
    if not wanted:
        return
    try:
        data = our_save(link["gb"], link["system"], link["ram"])
        if (REAL / f"{wanted}.sav").read_bytes() == data and not (REAL / f"{wanted}.unfinished").exists():
            link["live_note"] = [True, "Played live. The real cartridge is up to date."]
            return
        with realpak.connected(player=real_player(wanted)) as cart:
            same_game(cart, wanted)
            store_save(cart, data)
        link["live_note"] = [True, "Played live. Your progress is on the real cartridge."]
    except (PakError, OSError) as e:
        link["live_note"] = [False, "Your progress is safe here, but not on the real cartridge yet. Open Real cartridge and choose Put save on cartridge."]
        log(f"live stop: {e}")


# ---------------------------------------------------------------- moving Pokemon
EMULATORS = {"retroarch", "mupen64plus", "mupen64plus.bat", "mgba", "mgba-qt", "sameboy", "gambatte"}


def game_running():
    for comm in glob.glob("/proc/[0-9]*/comm"):
        with contextlib.suppress(OSError):
            if Path(comm).read_text().strip().lower() in EMULATORS:
                return True
    return False


def not_playing(what):
    if game_running():
        raise PakError(f"A game is still running. Save in the game, quit it, and then {what}.")


def pokedex(gb):
    """What every Pokemon save here has: {"saves": [{"name", "version", "caught", "has": {number: place}}], "versions": [the games that are here]}"""
    saves, versions = [], []
    for x in gb:
        version = pokesave.version(x["title"], x["japan"])
        if version and version not in versions:
            versions.append(version)
        game = open_pokemon(x["path"], x["system"]) if version and Path(x["path"]).suffix.lower() != ".7z" else None
        if game:
            has = {}
            for place, mons in game["save"].places.items():
                for m in mons:
                    if not m.egg and m.species:
                        has.setdefault(m.species, place)
            saves.append({"path": x["path"], "name": short_name(x["path"]), "version": version, "gen": game["save"].gen, "caught": game["save"].dex(), "has": has})
    played = [s["version"] for s in saves]
    return {"saves": saves, "versions": sorted(versions, key=lambda v: v not in played)}


def dex_rows(dex, which=None):
    """[(number, name, whether it's there, where to get it)] for one save, or for all of them together."""
    mine = [dex["saves"][which]] if which is not None else dex["saves"]
    got = set().union(*(s["caught"] for s in mine))
    last = max((251 if s["gen"] == 2 else 151 for s in mine), default=0)
    first = list(dict.fromkeys(s["version"] for s in mine))
    rows = []
    for n in range(1, last + 1):
        words = ""
        if n not in got:
            # one that another save has can be moved here. Going by what's in its boxes, not by what it once caught
            holder = which is not None and next((s for s in dex["saves"] if s is not mine[0] and n in s["has"]), None)
            here = [v for v in first if pokewhere.where(v, n)]
            other = [v for v in dex["versions"] if v not in first and pokewhere.where(v, n)]
            if holder:
                words = f"In {holder['name']}, {holder['has'][n] if holder['has'][n] != 'Party' else 'party'}: use Move Pokémon"
            elif here:
                words = pokewhere.where(here[0], n) if which is not None else f"{here[0]}: {pokewhere.where(here[0], n)}"
            elif other:
                words = f"{other[0]}: {pokewhere.where(other[0], n)}"
            else:
                need = [v for v in pokewhere.WHERE if pokewhere.where(v, n)]
                words = f"Not in your games. It's in {need[0] if len(need) == 1 else ', '.join(need[:-1]) + ' and ' + need[-1]}" if need else "Only from events"
        rows.append((n, pokesave.kind(n), n in got, words))
    return rows


def open_pokemon(rom, system):
    """One Pokemon game and its save, ready for the Move screen. None when it isn't one or has no usable save."""
    info = gb_header(rom)
    where = info and pokesave.layout(info["title"], info["japan"])
    save = save_file(rom, system)
    if not where or not save.is_file():
        return None
    data = save.read_bytes()
    try:
        parts = pokesave.Save(data, where)
    except (pokesave.CantMove, IndexError) as e:
        log(f"move: {save}: {e!r}")
        return None
    header = header_of(rom)
    return {"path": str(rom), "system": system, "name": label(rom), "where": where, "data": data, "save": parts,
            "real": header is not None and (REAL / f"{hashlib.sha1(header).hexdigest()[:12]}.sav").exists()}


def pokemon_games(gb):
    games = [open_pokemon(x["path"], x["system"]) for x in gb if Path(x["path"]).suffix.lower() != ".7z"]
    return [g for g in games if g]


def move_pokemon(a, place, index, b, there, evolve=False):
    """Move one Pokemon from game a to game b. Returns (a, b) as they are now."""
    not_playing("move Pokémon")
    with locked():
        for g in (a, b):
            if save_file(g["path"], g["system"]).read_bytes() != g["data"]:
                raise PakError("One of the saves changed in the meantime. Open Move Pokémon again.")
        try:
            left, arrived, mon = pokesave.move(a["data"], a["where"], place, index, b["data"], b["where"], there, evolve)
        except pokesave.CantMove as e:
            raise PakError(str(e)) from None
        state = load_state()
        try:
            use_save(state, b["path"], b["system"], arrived, "a Pokemon was moved")      # if the power fails in between, there are two, not none
            use_save(state, a["path"], a["system"], left, "a Pokemon was moved")
        except OSError:
            for g in (b, a):
                with contextlib.suppress(OSError):
                    use_save(state, g["path"], g["system"], g["data"], "a move was undone")
            raise
        finally:
            save_state(state)
    log(f"moved {mon.kind} from {a['name']} {place} to {b['name']} {there}")
    return open_pokemon(a["path"], a["system"]), open_pokemon(b["path"], b["system"])


# ---------------------------------------------------------------- updates
RELEASES = os.environ.get("TPAK_RELEASES", "https://github.com/rmach89/TPak2Game/releases/latest/download") + "/"


def version():
    try:
        return (HERE / "version.txt").read_text().strip()
    except OSError:
        return "0"


def as_numbers(text):
    return tuple(int(n) for n in text.split(".")) if re.fullmatch(r"\d+(\.\d+){1,3}", text) else ()


def download(name, limit, timeout):
    request = urllib.request.Request(RELEASES + name, headers={"User-Agent": "tpak2game/" + version()})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        data = reply.read(limit + 1)
    if len(data) > limit:
        raise OSError("the download is too big")
    return data


def newer_version():
    """The latest release's number when it's newer than this. Only for a copy installed from GitHub:
    BUA and SBUA have their own Updater, and their add-ons must leave updating to it."""
    try:
        if (HERE / "installed-from").read_text().strip() != "github":
            return None
        latest = download("version.txt", 100, 8).decode("ascii").strip()
    except (OSError, ValueError):
        return None                                            # offline, or no release yet
    return latest if as_numbers(latest) > as_numbers(version()) else None


def update():
    """Install the latest release over this one, with that release's own installer."""
    try:
        data = download("tpak2game.tar.gz", 30_000_000, 60)
    except (OSError, ValueError) as e:
        log(f"update: {e!r}")
        raise PakError("The update couldn't be downloaded. Check that this computer is online.") from None
    with tempfile.TemporaryDirectory() as folder:
        try:
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                for item in archive:                           # plain files in our own folder, nothing else
                    if item.isfile() and re.fullmatch(r"tpak2game/(app/)?[\w.-]+", item.name):
                        dest = Path(folder) / item.name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(archive.extractfile(item).read())
            script = Path(folder) / "tpak2game" / "install.sh"
            if not script.is_file():
                raise tarfile.TarError("no installer in it")
        except (tarfile.TarError, OSError, EOFError) as e:
            log(f"update: {e!r}")
            raise PakError("The update is damaged, so nothing was changed. Try again later.") from None
        run = subprocess.run(["bash", str(script)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    log(f"update: {run.stdout.strip()[-500:]}")
    if run.returncode:
        raise PakError(f"The update couldn't be installed. Details are in {LOG}.")


def moved():
    """After the installer moved the app's folder here: fix the places that remember the old one."""
    with locked():
        state = load_state()
        old, new = str(OLD_HOME) + "/", str(HOME) + "/"
        for link in state["links"].values():
            for key in ("cart", "good_copy"):
                if str(link.get(key, "")).startswith(old):
                    link[key] = new + link[key][len(old):]
        save_state(state)
    sync_all()


def sync_all():
    with locked():
        state = load_state()
        before = json.dumps(state)
        for n64, link in state["links"].items():
            try:
                if link.get("playing") and not game_running():     # the power went during a game with several players
                    finish_several(n64, link)
                repair(n64, link)
            except (PakError, OSError) as e:
                log(f"sync {n64}: {e}")
        if json.dumps(state) != before:
            save_state(state)


def menus():
    """When each running EmulationStation started."""
    try:
        boot = next(int(line.split()[1]) for line in open("/proc/stat") if line.startswith("btime"))
        for comm in glob.glob("/proc/[0-9]*/comm"):
            with contextlib.suppress(OSError):
                if Path(comm).read_text().strip() == "emulationstatio":  # the kernel cuts names at 15
                    fields = Path(comm).with_name("stat").read_text().rsplit(")", 1)[1].split()
                    yield boot + int(fields[19]) / os.sysconf("SC_CLK_TCK")
    except (OSError, StopIteration, ValueError):
        pass


def es_started():
    """When the running EmulationStation started, or None when it isn't running. HippOS runs a second one during games."""
    return min(menus(), default=None)


def needs_restart(state):
    """EmulationStation reads a game's settings only when it starts."""
    changed, started = state.get("restart"), es_started()
    return bool(changed and started and started < changed) or menu_pending(state)


def watch():
    """For a userdata drive where Batocera can't run hook scripts."""
    while True:
        try:
            sync_all()
        except Exception as e:  # keep the service alive
            log(f"watch: {e!r}")
        time.sleep(3)


if __name__ == "__main__":
    cmd, args = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    try:
        if cmd == "hook":
            signal.signal(signal.SIGTERM, lambda *_: None if realpak.writing else sys.exit(1))   # never halfway through a cartridge
            hook(*args[:5])
        elif cmd == "launch":
            launch(args)
        elif cmd == "several":
            start_several(args)
        elif cmd == "sync":
            sync_all()
        elif cmd == "menu-on":
            if "gadgets" not in load_state():
                offer_gadgets()
            menu_on("now" in args)
        elif cmd == "reload":
            reload_menu()
        elif cmd == "eject-all":
            sys.exit(0 if eject_all() else 1)
        elif cmd == "moved":
            moved()
        elif cmd == "watch":
            watch()
        else:
            print("usage: tpak.py {hook EVENT SYSTEM EMULATOR CORE ROM | launch COMMAND | sync | menu-on [now] | reload | eject-all | moved | watch}")
    except Exception as e:  # a hook must never stop a game from starting
        log(f"{cmd}: {e!r}")
