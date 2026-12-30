# SPDX-License-Identifier: GPL-2.0-or-later
"""The "Game Boy cartridge" choice in EmulationStation's Advanced Game Options.

EmulationStation can't tie an option to one game, only to an emulator core. So each N64 game
with cartridges gets a core entry of its own that starts the same Mupen64Plus-Next with the same
options, plus this one. Two add-on files say so; Batocera's own files are only read.
"""
import copy
import hashlib
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import hippos

SHARE = Path(os.environ.get("TPAK_ES_SHARE", "/usr/share/emulationstation"))
USER = Path(os.environ.get("TPAK_USERDATA", "/userdata")) / "system/configs/emulationstation"
SYSTEMS, FEATURES = USER / "es_systems_tpak2game.cfg", USER / "es_features_tpak2game.cfg"
EMULATOR, BASE = ("retroarch", "mupen64plus_next") if hippos.ON else ("libretro", "mupen64plus-next")
OPTION = "tpak_cartridge"
TOWER = "tpak_tower"            # which emulator plays Pokemon Stadium
OFF, ON = "off", "on"
ACCESSORY = "tpak_accessory"     # what a Game Boy game has plugged in: see gbplay.py
NOTHING = "none"                # the choice that takes player 2, 3 or 4's cartridge out


def core_name(n64):
    """Shown in the emulator list as "libretro: tpak pokemon stadium usa"."""
    path = Path(n64)
    text = unicodedata.normalize("NFKD", path.stem).encode("ascii", "ignore").decode().lower()
    slug = re.sub(r"[^a-z0-9]+", "_", text).strip("_") or hashlib.sha1(os.fsencode(path.name)).hexdigest()[:8]
    return "tpak_" + slug + ("" if path.suffix.lower() == ".z64" else "_" + path.suffix.lower().strip("."))


def cart_id(gb):
    return hashlib.sha1(os.fsencode(str(gb))).hexdigest()[:8]


def _parse(name):
    for folder in (USER, SHARE):
        if (folder / name).exists():
            return ET.parse(folder / name).getroot()
    return None


def _n64():
    """Batocera's own N64 system entry, or None when this can't be done here."""
    try:
        for other in USER.glob("es_systems_*.cfg"):  # someone else's N64 emulator list would clash with ours
            if other != SYSTEMS:
                for system in ET.parse(other).getroot().iter("system"):
                    if (system.findtext("name") or "").strip() == "n64" and system.find("emulators") is not None:
                        return None
        root = _parse("es_systems.cfg")
        systems = root.iter("system") if root is not None else ()
        n64 = next((s for s in systems if (s.findtext("name") or "").strip() == "n64"), None)
        if n64 is None or not n64.findtext("command") or _core_list(n64) is None:
            return None
        return n64
    except (OSError, ET.ParseError):
        return None


def _core_list(n64):
    for emulator in n64.iter("emulator"):
        if emulator.get("name") == EMULATOR:
            cores = emulator.find("cores")
            cores = emulator if cores is None else cores
            if any((c.text or "").strip() == BASE for c in cores.findall("core")):
                return cores
    return None


def usual_emulator():
    """The emulator that Batocera starts N64 games in when nobody picked one."""
    try:
        root = _parse("es_systems.cfg")
    except (OSError, ET.ParseError):
        root = None
    for system in root.iter("system") if root is not None else ():
        if (system.findtext("name") or "").strip() == "n64":
            for emulator in system.iter("emulator"):
                if any(c.get("default") == "true" for c in emulator.iter("core")):
                    return emulator.get("name")
    return None


def available():
    return _n64() is not None


def _base_features():
    try:
        root = _parse("es_features.cfg")
    except (OSError, ET.ParseError):
        root = None
    for emulator in root.findall("emulator") if root is not None else ():
        if EMULATOR in [n.strip() for n in emulator.get("name", "").split(",")]:
            for core in emulator.iter("core"):
                if BASE in [n.strip() for n in core.get("name", "").split(",")]:
                    return core
    return ET.Element("core")


def build(games, several=(), app=None, towers=(), gadgets=None, conf=""):
    """The two files' contents for {n64 path: [(name, gb path)]}. gadgets is {"gb" or "gbc": [(name, key)]}, the accessories that the
    menu offers for Game Boy games; conf is the file it keeps the choice in. The games in several take a cartridge
    for each player, and those in towers have a GB Tower; app is the script that starts both (see launch in tpak.py)."""
    n64 = _n64()
    command = re.sub(r"\s-(emulator|core)\s+\S+", "", " ".join(n64.findtext("command").split()))
    command += f" -emulator {EMULATOR} -core {BASE}"
    # Should the app be deleted by hand, the first part comes out empty and the game still starts
    first = f"$(ls '{app}' >/dev/null 2>&1 && echo python3 '{app}' launch) "
    through_app = first + command
    emulators = copy.deepcopy(n64.find("emulators"))
    holder = ET.Element("system")
    holder.append(emulators)
    cores = _core_list(holder)
    base = _base_features()
    options = ET.Element("cores")
    for path, carts in sorted(games.items()):
        name = core_name(path)
        ET.SubElement(cores, "core", command=through_app if path in several or path in towers or hippos.ON else command).text = name
        core = copy.deepcopy(base)
        core.set("name", name)
        parent = core.find("features")
        parent = core if parent is None else parent
        for node in list(parent):  # turning the pak off would only break the cartridge
            if node.get("value") == "mupen64plus-pak1":
                parent.remove(node)
        option = ET.Element("feature", name="GAME BOY CARTRIDGE", value=OPTION, order="-100", group="TRANSFER PAK",
                            description="The cartridge in player 1's Transfer Pak. Auto keeps the last one used.")
        for label, gb in carts:
            ET.SubElement(option, "choice", name=label, value=cart_id(gb))
        parent.insert(0, option)
        for player in (2, 3, 4) if path in several else ():
            other = ET.Element("feature", name=f"PLAYER {player} CARTRIDGE", value=f"{OPTION}{player}", order=str(player - 100),
                               group="TRANSFER PAK", description="Everyone needs a copy of their own. Auto keeps the last one used.")
            ET.SubElement(other, "choice", name="NONE", value=NOTHING)
            for label, gb in carts:
                ET.SubElement(other, "choice", name=label, value=cart_id(gb))
            parent.insert(player - 1, other)
        if path in towers:
            tower = ET.Element("feature", name="GB TOWER", value=TOWER, order="-95", group="TRANSFER PAK",
                               description="Off: one player uses RetroArch, for a slow PC. Auto: off while hardcore achievements are on.")
            ET.SubElement(tower, "choice", name="ON", value=ON)
            ET.SubElement(tower, "choice", name="OFF", value=OFF)
            parent.insert(4 if path in several else 1, tower)
        options.append(core)
    systems = ET.Element("systemList")
    system = ET.SubElement(systems, "system")
    ET.SubElement(system, "name").text = "n64"
    gadgets = {k: v for k, v in (gadgets or {}).items() if v}
    # Every N64 game goes through the app: on HippOS always (see hippos.py), on Batocera so that a linked game works however the menu
    # was restarted, even while it still has the emulator's normal entry (see own_entry in tpak.py)
    if games or hippos.ON:
        ET.SubElement(system, "command").text = first + " ".join(n64.findtext("command").split())
    if games or hippos.ON:
        system.append(emulators)
    else:
        systems.remove(system)
    features = ET.Element("features")
    if games:
        ET.SubElement(features, "emulator", name=EMULATOR).append(options)
    # Without an accessory, Batocera starts Game Boy games itself, as always
    some = first if hippos.ON else f"$(grep -q '{ACCESSORY}' '{conf}' 2>/dev/null && ls '{app}' >/dev/null 2>&1 && echo python3 '{app}' launch) "
    for other in _parse("es_systems.cfg").iter("system"):
        name = (other.findtext("name") or "").strip()
        if other.findtext("command") and (name in gadgets or hippos.ON and name in ("gb", "gbc", "gb2players")):
            node = ET.SubElement(systems, "system")
            ET.SubElement(node, "name").text = name
            ET.SubElement(node, "command").text = some + " ".join(other.findtext("command").split())
        for emulator in other.iter("emulator") if name in gadgets else ():
            holder = ET.SubElement(ET.SubElement(features, "emulator", name=emulator.get("name", "")), "systems")
            option = ET.SubElement(ET.SubElement(holder, "system", name=name), "feature", name="ACCESSORY", value=ACCESSORY, order="-100",
                                   group="GAME BOY ACCESSORIES", description="What's plugged into the Game Boy. Auto is nothing, as usual.")
            for label, key in gadgets[name]:
                ET.SubElement(option, "choice", name=label, value=key)
    out = []
    for root in (systems, features):
        ET.indent(root)
        out.append(b'<?xml version="1.0" encoding="UTF-8"?>\n<!-- Written by TPak2Game: changes here are lost -->\n'
                   + ET.tostring(root, encoding="utf-8") + b"\n")
    return out
