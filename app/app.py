#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TPak2Game: the window. Works with a gamepad, keyboard or mouse."""
import contextlib
import ctypes
import math
import os
import random
import re
import signal
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402
import pygame.gfxdraw  # noqa: E402

import camera  # noqa: E402
import gbplay  # noqa: E402
import guide  # noqa: E402
import helping  # noqa: E402
import pokesave  # noqa: E402
import realpak  # noqa: E402
import report  # noqa: E402
import tpak  # noqa: E402

INK, MUTED, DARK, EDGE = (255, 255, 255), (188, 200, 240), (26, 20, 56), (12, 10, 38)
SKY, DUSK = (44, 74, 190), (62, 22, 104)          # background, top to bottom
PLATE, PANEL, WELL = (70, 92, 200), (38, 36, 108), (24, 22, 74)
RED, GREEN, BLUE, YELLOW = (226, 48, 52), (24, 168, 84), (44, 98, 232), (255, 200, 28)   # the four button colors
MINT, ORANGE = (128, 255, 160), (255, 186, 92)    # good and bad news, readable on blue
POKEMON_SHELLS = (   # words in the name, plastic, label, see-through
    (r"\bred\b|\baka\b", (206, 34, 40), (120, 18, 26), False), (r"\bblue\b|\bao\b", (38, 80, 196), (18, 40, 120), False),
    (r"yellow|pikachu", (240, 196, 32), (178, 112, 10), False), (r"green|midori", (40, 140, 74), (16, 80, 44), False),
    (r"gold|gld|\bkin\b", (198, 160, 72), (124, 88, 24), False), (r"silver|slv|\bgin\b", (178, 182, 192), (92, 100, 122), False),
    (r"crystal", (120, 176, 214), (40, 96, 160), True),
)
REAL = {"real": True, "path": "", "name": "Real cartridge", "system": ""}      # first row of every cartridge list
NONE = {"none": True, "path": "", "name": "No cartridge", "system": ""}        # first row of a player's list
LIT = {"e": BLUE, "s": GREEN, "n": YELLOW, "w": YELLOW}
LETTERS = ("1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm,.?")       # the on-screen keyboard; Space, Delete and Done below it
TITLE_FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "title.ttf")
FONT_DIRS = ("/usr/share/fonts/dejavu", "/usr/share/fonts/truetype/dejavu")


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


def shade(c, k):
    """k above 1 lightens, below 1 darkens."""
    return mix(c, (255, 255, 255), k - 1) if k > 1 else tuple(int(v * k) for v in c)


class App:
    def __init__(self, screen, only=None):
        self.screen = screen
        self.only = only        # (accessory, system, ROM) when the menu only wants that game played
        self.fonts, self.plates, self.buttons = {}, {}, []
        self.stage, self.still, self.born = None, None, time.time()
        self.sel, self.top = 0, 0
        self.picker = None      # {"game", "items", "sel", "top", "all"}
        self.dialog = None      # {"title", "text", "options": [(label, fn)], "sel"}
        self.busy = "Reading your games..."
        self.toast, self.toast_until = None, 0
        self.n64, self.library, self.gb = [], [], []   # n64 is the part of the library that is on screen
        self.art, self.cancel = {}, None
        self.guide = None       # {"items", "sel", "top"}
        self.mover = None       # {"games", "sides": [{"game", "place", "sel", "top"}] * 2, "side"}
        self.real = None        # {"game", "info" or "problem", "items": [(label, line, fn)], "sel", "top"}
        self.report = None      # {"step": "pick", "write" or "check", "items", "sel", "top", "text", "key", "found", "lines", "at"}
        self.photo = None       # the Camera photo that's showing, ready to draw
        self.pak_games = []     # the N64 games that use a Memory Pak
        self.pages = []         # screens on top of the others, last one showing: {"title", "note", "items": [(label, line, fn)], "sel", "top", "side"}
        self.game_on = None     # {"session", "since", "surface", "paper", "menu"}: a Game Boy game with an accessory
        self.naming = None      # {"title", "ask", "empty", "text", "key", "max", "done", "back"}: the on-screen keyboard for a name
        self.state = tpak.load_state()
        self.kid = tpak.kid_mode()      # swapping cartridges, the Pokédex, Move Pokémon and lineups; everything else stays as it was set
        self.region, self.extras = self.state.get("region"), bool(self.state.get("japan_extras"))
        self.restart = False
        self.running, self.dirty, self.result, self.worker = True, True, None, None
        self.newer, self.again = None, False                  # a newer release; whether to open again after closing
        self.resize()
        if only:
            self.job(self.load_one, self.play_one, "Starting the game...")
            return
        threading.Thread(target=lambda: setattr(self, "newer", tpak.newer_version()), daemon=True).start()
        self.job(self.load, self.offer_pictures)

    def resize(self):
        w, h = self.screen.get_size()
        self.s = min(w / 960, h / 600) if h > 600 else min(w / 720, h / 520)  # bigger text on small screens
        self.W, self.H = w / self.s, h / self.s
        self.fonts.clear()
        self.plates.clear()
        self.backdrop = self.make_backdrop(w, h)

    @staticmethod
    def make_backdrop(w, h):
        """A tiny noise texture stretched until it blurs, the way the N64 filtered everything."""
        rnd = random.Random(64)
        tiny = pygame.Surface((22, 13))
        for y in range(13):
            for x in range(22):
                c = mix(SKY, DUSK, y / 12)
                tiny.set_at((x, y), shade(c, rnd.uniform(.72, 1.12)))
        for _ in range(3):
            tiny = pygame.transform.smoothscale(tiny, (tiny.get_width() * 2, tiny.get_height() * 2))
        return pygame.transform.smoothscale(tiny, (w, h)).convert()

    # ------------------------------------------------------------- background work
    def load(self):
        self.library, self.gb = tpak.scan_n64(), tpak.scan_gb()
        self.art = tpak.scan_art()
        for system in ("n64", "gb", "gbc"):
            (tpak.PICTURES / system).mkdir(parents=True, exist_ok=True)
        if self.region not in guide.REGIONS:
            self.region = tpak.guess_region(self.library)
        tpak.load_new({g["path"]: self.matches(g) for g in self.library})
        tpak.offer_gadgets(self.gb)

    def load_one(self):
        """The game that the menu asked for. The others are only read when there's one to pick for player 2."""
        key, system, rom = self.only
        game = tpak.gb_game(rom, system)
        self.gb = [game] + ([x for x in tpak.scan_gb() if x["path"] != rom] if gbplay.ACCESSORIES[key].get("players") == (2, 2) else [])

    def play_one(self):
        self.set_gadget(self.only[0], self.gb[0])

    def matches(self, g):
        """Game Boy games to load for an N64 game without being asked."""
        if not g["rule"] or g["rule"] == "any":
            return []
        return [x["path"] for x in self.gb if tpak.fits(g["rule"], x) and tpak.same_region(g["region"], x)]

    def job(self, fn, done, busy=None):
        self.busy = busy or self.busy

        def run():
            error = None
            try:
                fn()
            except tpak.PakError as e:
                error = str(e)
            except OSError as e:
                tpak.log(f"gui: {e!r}")
                error = f"The drive refused that: {e.strerror or e}."
            except Exception as e:
                tpak.log(f"gui: {e!r}")
                error = f"Something unexpected went wrong. Details are in {tpak.LOG}."
            self.result = (error, done)

        self.worker = threading.Thread(target=run)
        self.worker.start()

    def finish_job(self):
        error, done = self.result
        self.result, self.busy = None, None
        self.refresh()
        for page in self.pages:                                # lists that a job may have changed
            if "fresh" in page:
                page["items"] = page["fresh"]()
                page["sel"] = min(page["sel"], len(page["items"]) - 1)
        if error:
            self.dialog = {"title": "That didn't work", "text": error, "options": [("OK", None)], "sel": 0}
        elif done:
            done()
        self.dirty = True

    def refresh(self):
        self.state, self.kid = tpak.load_state(), tpak.kid_mode()
        self.restart = tpak.needs_restart(self.state) and not self.kid
        known = {g["path"] for g in self.library}
        self.library += [tpak.n64_game(p) for p in self.state["links"] if p not in known and Path(p).exists()]
        # hide an archive once its unpacked copy is there
        plain = {str(Path(g["path"]).with_suffix("")) for g in self.library if not g["archive"]}
        self.library = [g for g in self.library if not (g["archive"] and str(Path(g["path"]).with_suffix("")) in plain)]
        self.library.sort(key=lambda g: (g["rule"] is None and g["readable"], g["exclusive"], tpak.norm(g["name"])))
        self.apply_region()

    def apply_region(self):
        """Show this region's games. One with a cartridge in it always stays in view."""
        current = self.game()
        self.n64 = [g for g in self.library
                    if g["path"] in self.state["links"] or tpak.in_region(g, self.region, self.extras)]
        self.sel = next((i for i, g in enumerate(self.n64) if current and g["path"] == current["path"]), 0)
        if self.guide:
            self.open_guide()

    def set_region(self, step):
        self.region = guide.REGIONS[(guide.REGIONS.index(self.region) + step) % len(guide.REGIONS)]
        self.apply_region()
        tpak.set_options(region=self.region)

    def toggle_extras(self):
        if self.region != "Japan":
            self.extras = not self.extras
            self.apply_region()
            tpak.set_options(japan_extras=self.extras)

    def open_guide(self):
        """Every pairing for this region, and which halves of it are in the library."""
        items = []
        for (rule, name, carts, does), region, exclusive in guide.entries(self.region, self.extras):
            own = next((g for g in self.library if g["rule"] == rule and g["region"] in (region, None)
                        and (rule != "pd" or "perfect" in tpak.norm(g["name"]))), None)
            have = [any(tpak.fits(rule, b) and tpak.same_region(region, b) and re.search(pattern, b["key"])
                        for b in self.gb) for _, pattern in carts]
            items.append({"name": name, "carts": list(zip([c[0] for c in carts], have)), "does": does,
                          "own": own, "ready": bool(own) and any(have), "exclusive": exclusive})
        old = self.guide or {"sel": 0, "top": 0}
        self.guide = {"items": items, "sel": min(old["sel"], len(items) - 1), "top": old["top"]}

    def from_guide(self):
        item = self.guide["items"][self.guide["sel"]]
        if item["own"]:
            self.guide = None
            self.sel = next((i for i, g in enumerate(self.n64) if g["path"] == item["own"]["path"]), self.sel)

    def say(self, text):
        self.toast, self.toast_until = text, time.time() + 4

    # ------------------------------------------------------------- actions
    def game(self):
        return self.n64[self.sel] if self.n64 else None

    def several(self, g):
        """Whether this game has a cartridge in it and can take one for each player."""
        return g["path"] in self.state["links"] and tpak.several_players(g["path"])

    def choose(self, player=1):
        g = self.game()
        if not g:
            return
        if g["readable"] and not g["rule"]:
            self.dialog = {
                "title": "This version won't work", "options": [("OK", None)], "sel": 0,
                "text": "The N64 emulator only switches its Transfer Pak on for ROMs it recognises, and it doesn't "
                        "know this one. It may be a translation, a hack or a bad dump. Try an unmodified copy."}
            return
        fitting = [x for x in self.gb if tpak.fits(g["pairs"], x)]
        items = [x for x in fitting if tpak.same_region(g["region"], x)]
        note = ("Games that work with it" if items else "You only have this from another region" if fitting else
                "None of your Game Boy games work with this one")
        items = sorted(items or fitting, key=lambda x: not tpak.save_file(x["path"], x["system"]).exists())
        self.picker = {"game": g, "right": items, "top": 0, "all": False, "note": note, "why": note, "several": self.several(g)}
        self.show_player(player)

    def show_player(self, player):
        """The cartridge list for one player, on the cartridge that player has."""
        p = self.picker
        p["player"], p["top"] = player, 0
        self.fill_picker()
        now = self.cart_of(player)
        p["sel"] = next((i for i, x in enumerate(p["items"]) if now and x["path"] == now["gb"]), p["sel"])

    def fill_picker(self):
        p = self.picker
        first = ([NONE] if p["several"] else []) + ([REAL] if p["player"] == 1 else [])     # a real one goes in player 1's pak
        p["items"] = first + (self.gb if p["all"] else p["right"])
        p["sel"] = min(len(first), max(0, len(p["items"]) - 1))

    def cart_of(self, player):
        link = self.state["links"].get(self.picker["game"]["path"])
        return tpak.carts_in(link).get(player) if link else None

    def show_all(self, on=True):
        """Every Game Boy game, for a hack that goes by another name. Back returns to the ones that fit."""
        p, self.pages = self.picker, []
        p["all"] = on
        p["note"] = "All your Game Boy games. Most won't do anything here" if on else p["why"]
        p["top"] = 0
        self.fill_picker()

    def pick(self):
        p = self.picker
        if not p["items"]:
            return
        g, x = p["game"], p["items"][p["sel"]]
        if x is REAL:
            self.open_real(g)
            return
        if x is NONE:
            if self.cart_of(p["player"]):
                self.take_out(g, p["player"])
            return
        if p["player"] > 1:
            n = p["player"]
            self.job(lambda: tpak.set_player(g["path"], n, x["path"], x["system"]),
                     lambda: self.say(f'Player {n} has {x["name"]}'), "Inserting the cartridge...")
            return

        def go():
            self.picker = None
            self.job(lambda: tpak.insert(g["path"], x["path"], x["system"], self.matches(g)),
                     lambda: self.inserted(g, x), "Inserting the cartridge...")

        if g["archive"] and self.kid:
            self.tell("Ask a grown-up", "This N64 game has to be unpacked first. That can't be done in Kid mode.")
        elif g["archive"]:
            self.dialog = {
                "title": "Unpack this N64 game?", "sel": 0, "options": [("Unpack and insert", go), ("Cancel", None)],
                "text": "The Transfer Pak needs an unzipped N64 ROM. This puts an unpacked copy beside the original "
                        "(up to 64 MB). Play the unpacked one: it shows up after you update the game list."}
        else:
            go()

    def toggle_cart(self):
        """Load or unload the highlighted cartridge for swapping in the game's own menu."""
        p = self.picker
        g, x = p["game"], p["items"][p["sel"]] if p["items"] else None
        if x is None or x in (REAL, NONE) or g["path"] not in self.state["links"]:
            return
        self.job(lambda: tpak.toggle_loaded(g["path"], x["path"]), lambda: None, "One moment...")

    def inserted(self, g, x):
        for i, y in enumerate(self.n64):
            if Path(y["path"]).with_suffix("") == Path(g["path"]).with_suffix("") and y["path"] in self.state["links"]:
                self.sel = i
        self.say(f'{x["name"]} is in the pak')

    # ------------------------------------------------------------- the real cartridge
    def open_real(self, g):
        self.picker = None
        self.real = {"game": g, "items": [], "sel": 0, "top": 0, "info": None, "problem": None}
        self.with_controller("Transfer Pak", self.look)

    def look(self, then=None):
        """Find the adapter, the pak and the cartridge, and offer what can be done with them."""
        real, found = self.real, {}

        def work():
            found["info"] = found["problem"] = None
            try:
                found["info"] = tpak.look_at_cart()
                if found["info"]["rom"] and not any(x["path"] == found["info"]["rom"][0] for x in self.gb):
                    self.gb = tpak.scan_gb()
            except realpak.PakError as e:
                found["problem"] = str(e)

        def done():
            real.update(found)
            self.real_items()
            if then:
                then()

        self.job(work, done, "Looking for a cartridge...")

    def live(self):
        return bool(self.state["links"].get(self.real["game"]["path"], {}).get("live"))

    def real_items(self):
        real, items = self.real, []
        info = real["info"]
        if info:
            if info["ram"] and not self.kid:
                items.append(("Copy save to computer", "Reads the cartridge. Doesn't change it.", self.ask_dump))
            if info["ram"] and info["rom"] and not self.kid:
                items.append(("Put save on cartridge", "Replaces the cartridge's save", lambda: self.ask_put()))
            if not info["rom"] and not self.kid:
                items.append(("Copy game to computer", "Takes a few minutes", self.ask_copy_game))
            if 0 < info["ram"] <= tpak.LIVE_MAX and info["rom"] and not self.live():
                items.append(("Play live: off", "Use the real cartridge's save every time", self.toggle_live))
        if self.live():
            items.append(("Play live: on", "Used every time it's connected", self.toggle_live))
        items.append(("Look again", "After plugging something in or swapping", lambda: self.with_controller("Transfer Pak", self.look)))
        real["items"], real["sel"] = items, min(real["sel"], len(items) - 1)

    def with_cart(self, busy, fn, done):
        """Run something on the cartridge while showing how far it is."""
        def progress(percent):
            self.busy, self.dirty = f"{busy} {percent}%", True

        self.job(lambda: fn(progress), done, f"{busy}...")

    def tell(self, title, text):
        self.dialog = {"title": title, "text": text, "options": [("OK", None)], "sel": 0}

    def dump(self):
        info, got = self.real["info"], {}

        def done():
            copy, used = got["result"]
            if used:
                self.say("The cartridge's save is on this computer")
            else:
                self.tell("Save copied", f"This computer doesn't have the game, so the save was only stored: {copy}")

        self.with_cart("Reading the save", lambda p: got.update(result=tpak.dump_save(info["id"], p)), done)

    def ask_dump(self):
        info = self.real["info"]
        if not info["rom"]:
            self.dump()
            return
        self.dialog = {
            "title": "Copy the save to this computer?", "sel": 0, "options": [("Copy it", self.dump), ("Cancel", None)],
            "text": f"{tpak.nice(info['rom'][0])} on this computer will continue from the real cartridge's save. "
                    "The save that's here now is kept in backups."}

    def ask_put(self):
        info = self.real["info"]
        self.dialog = {
            "title": "Replace the save on the cartridge?", "sel": 1, "options": [("Replace it", lambda: self.put(False)), ("Cancel", None)],
            "text": "Experimental: writing hasn't been tried on a real cartridge yet, so its save could be lost. "
                    "The cartridge's own save is copied to this computer first. "
                    f"Don't touch the controller, pak or cable until it's done. Cartridge: {info['title']}."}

    def put(self, force):
        info, got = self.real["info"], {}

        def work(progress):
            try:
                got["new"] = tpak.put_save(info["id"], force, progress)
            except realpak.Changed as e:
                got["changed"] = str(e)

        def done():
            if "changed" in got:
                self.dialog = {"title": "The cartridge has a different save", "text": got["changed"], "sel": 1,
                               "options": [("Replace anyway", lambda: self.put(True)), ("Keep it", None)]}
            else:
                self.say("Your save is on the cartridge" if got["new"] else "The cartridge already has this save")

        self.with_cart("Writing. Don't unplug", work, done)

    def ask_copy_game(self):
        info = self.real["info"]

        def go():
            self.with_cart("Copying the game", lambda p: tpak.copy_rom(info["id"], p),
                           lambda: self.job(self.load, lambda: self.look(copied), "Reading your games..."))

        def copied():
            now = self.real["info"]
            if now and now["rom"] and now["ram"] and now["id"] == info["id"]:
                self.dialog = {"title": "The game is copied. Copy its save too?", "sel": 0,
                               "options": [("Copy save", self.dump), ("Not now", None)],
                               "text": "The save is separate from the game. With it, you carry on here from where the cartridge is. "
                                       "This only reads the cartridge."}
            else:
                self.say("The game is on this computer")

        self.dialog = {
            "title": "Copy the game to this computer?", "sel": 0, "options": [("Copy it", go), ("Cancel", None)],
            "text": f"The emulator needs the game itself, and this computer doesn't have {info['title']}. "
                    "This only reads the cartridge. The controller doesn't work while it's copying. "
                    "Only copy games you own, for your own use."}

    def toggle_live(self):
        g, info, on = self.real["game"], self.real["info"], not self.live()
        if not on:
            self.job(lambda: tpak.set_live(g["path"], False), self.real_items, "One moment...")
            return
        if g["archive"]:
            self.tell("Ask a grown-up", "This N64 game has to be unpacked first. That can't be done in Kid mode.") if self.kid else \
                self.tell("Unpack this N64 game first", "Go back and plug any cartridge into it. The app then makes an unpacked copy to use.")
            return

        def go():
            def work():
                x, system = info["rom"]
                link = self.state["links"].get(g["path"], {})
                if link.get("gb") != x or link.get("out"):
                    tpak.insert(g["path"], x, system, self.matches(g))
                tpak.set_live(g["path"], True)
            self.job(work, lambda: (self.real_items(), self.say("Live is on. Start the N64 game as usual.")), "One moment...")

        fits = any(x["path"] == info["rom"][0] and tpak.fits(g["pairs"], x) and tpak.same_region(g["region"], x) for x in self.gb)
        self.dialog = {
            "title": "Play live from the cartridge?", "sel": 0, "options": [("Turn on", go), ("Cancel", None)],
            "text": "Experimental: not tried with a real cartridge yet. " + ("" if fits else f"{info['title']} probably won't work with this N64 game. ") +
                    f"Each time {g['name']} starts, it uses the save on the real cartridge. When you quit, your progress is written back, "
                    "so leave everything plugged in until you're back in the menu. If nothing is connected, it uses the save on this computer."}

    def eject(self):
        g = self.game()
        if not g or g["path"] not in self.state["links"]:
            return
        players = list(tpak.carts_in(self.state["links"][g["path"]]))
        everyone = lambda: self.job(lambda: tpak.eject(g["path"]), lambda: self.say(
            "Cartridges removed. Your saves are untouched." if len(players) > 1 else "Cartridge removed. Your save is untouched."), "Ejecting...")
        if len(players) == 1:
            everyone()
        else:
            self.dialog = {"title": "Whose cartridge comes out?", "sel": 0, "text": "Saves aren't touched. Esc or the bottom button leaves them all in.",
                           "options": [(f"Player {n}", lambda n=n: self.take_out(g, n)) for n in players] + [("All", everyone)]}

    def take_out(self, g, player):
        many = self.several(g)

        def done():
            p = self.picker
            if p and not self.several(g):                      # that was the last one
                self.picker = None
            elif p:
                self.show_player(p["player"])
            self.say(f"Player {player}'s cartridge is out. The save is untouched." if many else "Cartridge removed. Your save is untouched.")

        self.job(lambda: tpak.eject_player(g["path"], player), done, "Ejecting...")

    # ------------------------------------------------------------- report a problem
    def writing(self):
        """What the keyboard is typing into, or None."""
        return self.naming or (self.report if self.report and self.report["step"] == "write" and not self.pages else None)

    def type_letter(self, letter):
        """One letter, or None to delete the last."""
        p = self.writing()
        text = p["text"]
        if letter is None:
            p["text"] = text[:-1]
        elif len(text) < p["max"]:
            start = (not text or text[-1] == " ") if self.naming else not text.strip() or text.rstrip()[-1] in ".?" and text[-1] == " "
            p["text"] += letter.upper() if start else letter
        self.dirty = True

    def typed(self, e):
        """A key on a real keyboard while writing."""
        if e.key == pygame.K_ESCAPE:
            self.act("back")
        elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.writing()["done"]()
        elif e.key in (pygame.K_BACKSPACE, pygame.K_DELETE):
            self.type_letter(None)
        elif e.unicode and e.unicode.isprintable():
            self.type_letter(e.unicode)

    def press_key(self, row, col):
        self.writing()["key"] = [row, col]
        if row < len(LETTERS):
            self.type_letter(LETTERS[row][col])
        else:
            (lambda: self.type_letter(" "), lambda: self.type_letter(None), self.writing()["done"])[col]()

    def write_act(self, a):
        p = self.writing()
        row, col = p["key"]
        if a in ("up", "down"):
            new = (row + (1 if a == "down" else -1)) % (len(LETTERS) + 1)
            if new == len(LETTERS):                            # ten letters above three wide keys
                col = 0 if col < 4 else 1 if col < 7 else 2
            elif row == len(LETTERS):
                col = (1, 5, 8)[col]
            p["key"] = [new, col]
        elif a in ("left", "right"):
            n = 3 if row == len(LETTERS) else len(LETTERS[row])
            p["key"][1] = (col + (1 if a == "right" else -1)) % n
        elif a == "ok":
            self.press_key(row, col)
        elif a == "alt":
            self.type_letter(" ")
        elif a == "eject":
            self.type_letter(None)
        elif a == "guide":
            p["done"]()
        elif a == "back":
            p["back"]()

    def report_act(self, a):
        p = self.report
        if a in ("up", "down", "pgup", "pgdn"):
            p["at"] = max(0, min(max(0, len(p["lines"]) - p["fits"]), p["at"] + {"up": -3, "down": 3, "pgup": -p["fits"], "pgdn": p["fits"]}[a]))
        elif a == "ok":
            self.send_report()
        elif a == "back":
            p["step"] = "write"

    def toggle_test(self):
        """The tick box: a test of something that nobody has confirmed, instead of a problem."""
        test = not self.report["test"]
        self.report.update(test=test, items=report.UNTESTED if test else report.PROBLEMS, sel=0, top=0, worked=None)

    def write_report(self):
        p = self.report
        p["worked"] = None
        if not p["test"]:
            p["step"] = "write"
            return

        def went(worked):
            p.update(worked=worked, step="write")
        self.dialog = {"title": p["items"][p["sel"]][0], "sel": 0, "options": [("It works", lambda: went(True)), ("Not right", lambda: went(False)), ("Cancel", None)],
                       "text": "How did it go? Both answers help: once someone confirms that it works, it comes off the untested list."}

    def check_report(self):
        """Show all that will be sent, before anything is."""
        p, got = self.report, {}

        def done():
            details = report.hide_private(p["text"].strip(), report.private_values())
            p.update(step="check", found=got["found"], at=0, fits=1, wrapped=None,
                     whole=report.preview(report.title(p["items"][p["sel"]][0], p["worked"]), details, got["found"]))
            p["lines"] = p["whole"].splitlines()
        self.job(lambda: got.update(found=report.collect()), done, "Collecting the logs...")

    def send_report(self):
        p, got = self.report, {}

        def done():
            self.report = None
            number, _ = got["issue"]
            self.tell("Thank you", f"Your report is number {number}. Follow it, or add to it, at {report.ISSUES}/{number}")
        self.job(lambda: got.update(issue=report.send(report.title(p["items"][p["sel"]][0], p["worked"]), p["text"].strip(), p["found"])), done, "Sending...")

    def draw_report(self):
        p = self.report
        self.logo("Report a Test" if p["test"] else "Report a Problem", 22, 10, 38 if self.W > 800 else 32)
        name = p["items"][p["sel"]][0]
        if p["step"] == "pick":
            self.text("What did you test? You see everything before it's sent." if p["test"] else "What's wrong? You see everything before it's sent.", 28, 62, 15, INK, w=self.W - 56)
            self.plate(PLATE if p["test"] else PANEL, 24, 90, self.W - 48, 42, 14, edge=YELLOW if p["test"] else None, border=3)
            self.tick(38, 101, p["test"])
            self.text("I'm testing something nobody has confirmed yet", 68, 102, 15, INK, True, w=self.W - 190)
            self.keycap("SELECT", self.W - 104, 111)
            self.buttons.append((self.box(24, 90, self.W - 48, 42), self.toggle_test))

            def row(item, x, y, w):
                self.text(item[0], x, y + 7, 17, INK, True, w=w)
                self.text(item[1], x, y + 29, 12, MUTED, w=w)

            def click(i):
                if i == p["sel"]:
                    self.act("ok")
                p["sel"] = i
            p["top"] = self.rows(p["items"], p["sel"], p["top"], 24, 140, self.W - 64, self.H - 198, row, click)
            self.hints([("e", "Enter", "Next", "ok"), ("SELECT", "J", "Untick" if p["test"] else "I'm testing", "japan"), ("s", "Esc", "Back", "back")])
        elif p["step"] == "write":
            self.draw_writer(f"{name}. {'Which game, and what did you try?' if p['worked'] else 'What happened, and in which game?'}", "You can leave this empty.")
        else:
            self.para("This becomes public on GitHub, where anyone can read it. Logins and addresses are hidden, but names in your "
                      "game files aren't.", 28, 58, self.W - 56, 14, ORANGE)
            y = 104
            self.plate(WELL, 24, y, self.W - 48, self.H - y - 62, 14, raised=False)
            if p["wrapped"] != self.s:                         # long lines go on below, at this window's size
                n = max(20, int((self.W - 90) / self.width("n", 11)))
                p["lines"] = [line[i:i + n] for line in p["whole"].splitlines() for i in range(0, max(1, len(line)), n)]
                p["wrapped"] = self.s
            p["fits"] = max(1, int((self.H - y - 82) / 16))
            for i, line in enumerate(p["lines"][p["at"]:p["at"] + p["fits"]]):
                self.text(line.replace("\t", "  "), 42, y + 9 + i * 16, 11, INK, shadow=False, w=self.W - 84)
            self.hints([("e", "Enter", "Send", "ok"), ("L1", "PgUp", "", "pgup"), ("R1", "PgDn", "Read on", "pgdn"), ("s", "Esc", "Back", "back")])

    def draw_writer(self, ask, empty):
        """The text so far above an on-screen keyboard."""
        p = self.writing()
        self.text(ask, 28, 62, 15, INK, w=self.W - 56)
        keys = min(250, self.H - 260)
        self.plate(WELL, 24, 90, self.W - 48, self.H - keys - 160, 14, raised=False)
        n = max(1, int((self.H - keys - 180) / 23))
        lines = self.wrap(p["text"] + "|", 16, self.W - 90)[-n:] if p["text"] else [empty]
        for i, line in enumerate(lines):
            self.text(line, 44, 100 + i * 23, 16, INK if p["text"] else MUTED, w=self.W - 88)
        w, h, y = (self.W - 48) / 10, keys / 5, self.H - keys - 62
        for row, letters in enumerate(LETTERS):
            for col, letter in enumerate(letters):
                self.key(letter, 24 + col * w, y + row * h, w, h, row, col)
        for col, word in enumerate(("Space", "Delete", "Done")):
            self.key(word, 24 + col * w * 10 / 3, y + 4 * h, w * 10 / 3, h, 4, col)
        self.hints([("e", "", "Press", "ok"), ("w", "", "Space", "alt"), ("n", "", "Delete", "eject"), ("START", "Enter", "Done", "guide"),
                    ("s", "Esc", "Back", "back")])

    def key(self, label, x, y, w, h, row, col):
        on = self.writing()["key"] == [row, col]
        rc = self.plate(BLUE if on else GREEN if label == "Done" else PANEL, x + 2, y + 2, w - 4, h - 4, 9, edge=YELLOW if on else None, border=3)
        self.text(label, x + w / 2, y + h / 2 - 12, 17, INK, True, align="center")
        self.buttons.append((rc, lambda: self.press_key(row, col)))

    def open_report(self):
        self.report = {"step": "pick", "items": report.PROBLEMS, "test": False, "worked": None, "sel": 0, "top": 0, "text": "", "key": [1, 0], "max": report.MAX_DETAILS,
                       "done": self.check_report, "back": lambda: self.report.update(step="pick")}

    # ------------------------------------------------------------- tools: saves, copies, lineups and the Pokedex
    def open_page(self, title, note, items, side=None, **more):
        self.pages.append({"title": title, "note": note, "items": items, "sel": 0, "top": 0, "side": side, **more})

    def ask_name(self, title, ask, empty, done):
        """done gets the name, once there is one."""
        def go():
            name = re.sub(r"\s+", " ", self.naming["text"]).strip()
            if name:
                self.naming = None
                done(name)
            else:
                self.tell("Type a name first", "Go to a letter and press it, or use a keyboard.")
        self.naming = {"title": title, "ask": ask, "empty": empty, "text": "", "key": [1, 0], "max": 14, "done": go,
                       "back": lambda: setattr(self, "naming", None)}

    def open_tools(self):
        def leave(fn):
            self.pages = []
            fn()
        g, items = self.game(), []
        if self.kid:
            items = [("Pokédex", "What you're still missing, and where to get it", self.open_dex),
                     ("Move Pokémon", "From one Game Boy save to another", lambda: leave(self.open_mover))]
            if g and not g["archive"] and tpak.several_players(g["path"]):
                items.append(("Lineups", f"Who has which cartridge in {g['name']}", lambda: self.open_lineups(g)))
            self.open_page("Tools", "Kid mode", items)
            return
        if self.restart:
            items.append(("Restart the game menu", "Puts the cartridge option in the N64 game's Advanced Game Options", self.ask_restart))
        items.append(("Game Boy saves", "See what's in them, make a copy for someone, or put back an older save", self.open_saves))
        items.append(("Pokédex", "What you're still missing, and where to get it", self.open_dex))
        items.append(("Move Pokémon", "From one Game Boy save to another. L1 or M opens it too", lambda: leave(self.open_mover)))
        items.append(("Link cable", "Trade and battle between two Game Boy games on one screen", self.open_link))
        if g and not g["archive"] and tpak.several_players(g["path"]):
            items.append(("Lineups", f"Remember who has which cartridge in {g['name']}", lambda: self.open_lineups(g)))
        items.append(("Accessories", "Memory Paks, real N64 controllers, the Game Boy Camera and more", self.open_accessories))
        items.append(("Cartridge pictures", "On: they go in the game list too" if self.state.get("menu_pictures") else "Put them in the game list too", self.ask_menu_pictures))
        items.append(("Help", "How to do things, step by step", self.open_help))
        items.append(("Report a problem", "Something went wrong, or you tested something. R1 or B opens it too", lambda: leave(self.open_report)))
        self.open_page("Tools", "", items)

    def open_accessories(self):
        """Everything that plugs in. Those for one game only show up when it's here."""
        items = [("Game Boy accessories", "The Printer, a webcam for the Camera, infrared, 4 players and more", self.open_gadgets),
                 ("Memory Paks", "Move N64 saves between Memory Paks and games", self.open_paks),
                 ("Camera photos", "Turn Game Boy Camera photos into pictures", self.open_camera),
                 ("Real controllers", "Check the raphnet adapter, use N64 controllers directly, and lag", self.open_adapter)]
        voice, bio = tpak.voice_game(), tpak.bio_game()
        if voice:
            items.append(("Hey You, Pikachu!", lambda: "Its microphone is on" if tpak.has_voice(self.state, voice) else "Talk to Pikachu with this computer's microphone",
                          lambda: self.open_voice(voice)))
        if bio:
            items.append(("Bio Sensor", lambda: "On for Tetris 64" if tpak.has_bio(self.state, bio) else "Off. For Tetris 64's Bio Tetris mode",
                          lambda: self.ask_bio(bio)))
        if tpak.dd_disks():
            items.append(("64DD disks", "Put a disk with a cartridge that takes one, such as F-Zero X", self.open_disks))
        self.open_page("Accessories", "", items)

    def open_help(self):
        """Short steps for everything the app does."""
        def side(p, x, y, w, h):
            self.plate(PANEL, x, y, w, h, 20)
            steps = helping.TOPICS[p["sel"]][2]
            size = next((n for n in (16, 15, 14, 13, 12) if sum(len(self.wrap(t, n, w - 76)) * n * 1.45 + 9 for t in steps) < h - 26), 11)
            ty = y + 16
            for n, step in enumerate(steps, 1):
                last = n == len(steps) and step.startswith("Tip:")
                if not last:
                    self.plate(BLUE, x + 16, ty - 1, 26, 24, 12, border=2)
                    self.text(str(n), x + 29, ty + 1, 13, INK, True, align="center", shadow=False)
                ty = self.para(step, x + 54, ty, w - 76, size, YELLOW if last else INK) + 9
        self.open_page("Help", "Pick what you want to do", [(name, line, lambda: None) for name, line, _ in helping.TOPICS], side)

    # ---- Game Boy accessories: see gbplay.py
    def open_gadgets(self):
        if not gbplay.loads():
            self.tell("Not on this device", "The Game Boy that knows these accessories needs a PC (x86_64).")
            return

        def line(key):
            mine = [x["name"] for x in self.gb if gbplay.fits(key, x)]
            return lambda: gbplay.ACCESSORIES[key]["line"] + (f". You have {mine[0]}" + (f" and {len(mine) - 1} more" if len(mine) > 1 else "") if mine else "")
        have = [k for k in gbplay.ACCESSORIES if any(gbplay.fits(k, x) for x in self.gb)]
        order = have + [k for k in gbplay.ACCESSORIES if k not in have]
        self.open_page("Game Boy Accessories", "Pick one, then a game. It uses the game's normal save", [
            (gbplay.ACCESSORIES[k]["name"], line(k), lambda k=k: self.pick_gadget(k)) for k in order])

    def gadget_games(self, title, note, games, pick):
        self.open_page(title, note, [(x["name"], lambda x=x: tpak.save_line(x["path"], x["system"]) or "Game Boy" + (" Color" if x["system"] == "gbc" else ""),
                                      lambda x=x: pick(x)) for x in games])

    def pick_gadget(self, key, everything=False):
        """Which game to play with it."""
        what, known = gbplay.ACCESSORIES[key], [x for x in self.gb if gbplay.fits(key, x)]
        games = self.gb if everything else known
        if not self.gb:
            self.tell("No Game Boy games", "Add your Game Boy games to the roms/gb and roms/gbc folders first.")
        elif not games:
            self.dialog = {"title": what["name"], "sel": 1, "options": [("Pick from all", lambda: self.pick_gadget(key, True)), ("Close", None)],
                           "text": "You don't seem to have a game for this. If you do, and it has another name, pick it from all your games."}
        else:
            self.gadget_games(what["name"], what["line"], games, lambda x: self.set_gadget(key, x))
            if not everything:
                self.pages[-1]["items"].append(("My game isn't listed", "Pick from all your Game Boy games", lambda: self.pick_gadget(key, True)))

    def set_gadget(self, key, x):
        """Whatever else an accessory needs to know, and then the game."""
        what, first = gbplay.ACCESSORIES[key], (x["path"], x["system"])
        play = lambda **more: self.start_gadget(key, more.pop("games", [first]), **more)
        if what.get("players") == (2, 2):
            others = [y for y in self.gb if y["path"] != x["path"] and (gbplay.fits(key, y) or y["key"][:12] == x["key"][:12])]
            if others:
                self.gadget_games("Player 2's Game", f"With {x['name']}", others, lambda y: play(games=[first, (y["path"], y["system"])]))
            else:
                self.tell("One more game", "Player 2 needs a game with infrared too, with a save of its own. A copy of the same game works: make one with New copy, under Game Boy saves.")
        elif what.get("players"):
            self.open_page("How Many Players?", x["name"], [(f"{n} players", "Everyone needs a controller. Only player 1's progress is saved",
                           lambda n=n: play(games=[first] + [(x["path"], None)] * (n - 1))) for n in range(2, what["players"][1] + 1)])
        elif key == "camera":
            self.pick_view(lambda **more: play(**more))
        elif key == "sonar":
            self.pick_picture("What the Sonar Sees", (160, 96), lambda dots: play(picture=dots))
        else:
            self.pick_extra(key, x, lambda **more: play(**more))

    def pick_extra(self, key, x, then):
        """A gift, a character or a card. Straight on when there's nothing to choose."""
        what = gbplay.ACCESSORIES[key]
        if what.get("barcode"):
            def typed(text):
                try:
                    then(number=gbplay.full_number(text))
                except tpak.PakError as e:
                    self.tell("That's not a barcode", str(e))
            cards = gbplay.cards_for(key, x)
            self.open_page("Which Card?", "The numbers under the bars", [
                ("Type a number", "13 numbers. Products from your kitchen work too" if key == "bardigun" else "The 13 numbers of a card",
                 lambda: self.ask_name("Barcode", "The 13 numbers under the bars", "4901234567894", typed))] + [
                (name, number, lambda n=number: then(number=n)) for name, number in cards])
        elif key in gbplay.CHOICES:
            title = {"pikachu": "Which Gift?", "sakura": "How Many Points?", "full": "Which Character?"}[key]
            self.open_page(title, "You can pick another one while you play", [
                (name, "", lambda n=n: then(item=n)) for n, name in enumerate(gbplay.CHOICES[key])])
        else:
            then()

    def pick_view(self, then):
        """What the Game Boy Camera sees."""
        self.open_page("What the Camera Sees", "You can change this while you play", [
            (name, "Webcam", lambda d=device: then(webcam=d)) for device, name in gbplay.webcams()] + [
            ("One of your pictures", "From your Screenshots folder", lambda: self.pick_picture("Pick a Picture", (128, 112), lambda dots: then(picture=dots)))])

    def pick_picture(self, title, size, then):
        files = sorted((f for f in tpak.PHOTOS.rglob("*") if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".bmp")), key=lambda f: -f.stat().st_mtime)[:300] if tpak.PHOTOS.is_dir() else []
        if not files:
            self.tell("No pictures", "Put a picture in the screenshots folder first, as a .png or .jpg file.")
            return

        def use(f):
            try:
                then(self.grey(pygame.image.load(str(f)), size))
            except (pygame.error, OSError) as e:
                tpak.log(f"picture {f}: {e}")
                self.tell("Can't read this picture", f"{f.name} couldn't be opened. Try another one.")

        def side(p, x, y, w, h):
            f = files[min(p["sel"], len(files) - 1)]
            if p.get("shown") != (f, self.s):
                p["shown"] = (f, self.s)
                try:
                    img = pygame.image.load(str(f))
                    k = min(w * self.s / img.get_width(), h * self.s / img.get_height())
                    p["img"] = pygame.transform.scale(img, (max(1, round(img.get_width() * k)), max(1, round(img.get_height() * k))))
                except (pygame.error, OSError):
                    p["img"] = None
            if p["img"]:
                self.screen.blit(p["img"], (round(x * self.s + (w * self.s - p["img"].get_width()) / 2), round(y * self.s)))
        self.open_page(title, "", [(f.stem, f.parent.name if f.parent != tpak.PHOTOS else "Screenshots", lambda f=f: use(f)) for f in files], side)

    @staticmethod
    def grey(img, size):
        """The middle of a picture, as one byte of grey per dot."""
        w, h = img.get_size()
        k = min(w / size[0], h / size[1])
        cw, ch = max(1, round(size[0] * k)), max(1, round(size[1] * k))
        cut = pygame.Surface((cw, ch), 0, 32)
        cut.blit(img, (-(w - cw) // 2, -(h - ch) // 2))
        data = pygame.image.tostring(pygame.transform.smoothscale(cut, size), "RGB")
        return bytes((data[i] * 77 + data[i + 1] * 151 + data[i + 2] * 28) >> 8 for i in range(0, len(data), 3))

    def start_gadget(self, key, games, **more):
        got = {}

        def done():
            self.game_on = {"session": got["session"], "key": key, "since": time.time(), "surface": [None] * len(games), "paper": [], "saved": 0, "shake": 0, "looked": 0,
                            "game": next((x for x in self.gb if x["path"] == games[0][0]), None)}
        self.job(lambda: got.update(session=gbplay.Session(key, games, **more)), done, "Starting the game...")

    def game_menu(self):
        """Over the game. It waits, unless other Game Boys are linked to it."""
        g = self.game_on
        g["session"].wait(True)
        g["menu"] = len(self.pages)

        def another():
            def then(**new):
                del self.pages[g["menu"]:]
                g["session"].swap(**{k: v for k, v in new.items() if k in ("item", "number", "picture")})
            if g["key"] == "camera":
                self.pick_picture("Pick a Picture", (128, 112), lambda dots: then(picture=dots))
            else:
                self.pick_extra(g["key"], g["game"] or {"key": ""}, then)
        options = [("Keep playing", None), ("Quit", self.end_game)]
        if g["key"] in ("pikachu", "sakura", "full", "camera", "bardigun", "barcodeboy"):
            options.insert(1, ({"camera": "Picture", "bardigun": "Next card", "barcodeboy": "Next card"}.get(g["key"], "Another"), another))
        self.dialog = {"title": gbplay.ACCESSORIES[g["key"]]["name"], "sel": 0, "options": options,
                       "text": gbplay.ACCESSORIES[g["key"]]["how"] + " Save inside the game before you quit."}

    def end_game(self):
        g, self.game_on = self.game_on, None
        got = {}

        def done():
            n = len(g["session"].pictures)
            if self.only:
                self.pages = []
            else:
                self.refresh()
            if got["wrong"]:
                self.tell("The game stopped", got["wrong"])
            elif n:
                self.say(f"{n} printout{'' if n == 1 else 's'} in your Screenshots")
        self.job(lambda: got.update(wrong=g["session"].stop()), done, "Saving...")

    def playing(self):
        """Whether the game has the screen and the buttons, and not a menu."""
        return bool(self.game_on) and not self.dialog and not self.busy and not self.naming and len(self.pages) <= self.game_on.get("menu", len(self.pages))

    def play_frame(self, held):
        """Pass the buttons on and show the newest pictures. held: [(buttons, x, y, x2, y2, left shoulder, right shoulder)] for each player."""
        g = self.game_on
        session, now = g["session"], time.time()
        if g.pop("menu", None) is not None:
            session.wait(False)
        for n, boy in enumerate(session.boys):
            boy["s"].buttons, x, y, x2, y2, l1, r1 = held[n] if n < len(held) else (0, 0, 0, 0, 0, 0, 0)
            boy["s"].tilt_x, boy["s"].tilt_y = round(x * 1000), round(y * 1000)
            boy["s"].move = (x2 < -.5) | (x2 > .5) << 1 | (y2 < -.5) << 2 | (y2 > .5) << 3 | bool(r1) << 4 | bool(l1) << 5
        if now - g["looked"] > .2:
            g["looked"] = now
            if not session.tick():
                self.end_game()
                return
            for path, dots in session.pictures[g["saved"]:]:
                sheet = pygame.image.frombuffer(b"".join(bytes(gbplay.PAPER[v & 3]) for v in dots), (160, len(dots) // 160), "RGB").copy()
                g["paper"].append((now, sheet))
                g["saved"] += 1
        self.draw_game(now)
        pygame.display.flip()

    def draw_game(self, now):
        g, (W, H) = self.game_on, self.screen.get_size()
        session = g["session"]
        self.screen.blit(self.backdrop, (0, 0))
        n = len(session.boys)
        cols, rows = (1, 1) if n == 1 else (2, 1) if n == 2 and W > H else (2, 2) if n > 2 else (1, 2)
        for i, boy in enumerate(session.boys):
            s = boy["s"]
            w, h = s.width or 160, s.height or 144
            if not g["surface"][i] or g["surface"][i].get_size() != (w, h):
                g["surface"][i] = pygame.Surface((w, h), 0, 32, (0xFF0000, 0xFF00, 0xFF, 0))
            if s.frame:
                g["surface"][i].get_buffer().write(ctypes.string_at(s.pixels, w * h * 4))
            room = (W / cols - 16 * self.s * (cols > 1), H / rows - 16 * self.s * (rows > 1))
            k = min(room[0] / w, room[1] / h)
            k = int(k) if k >= 4 else k                         # whole dots when the screen is big enough
            size = (round(w * k), round(h * k))
            at = (round((i % cols + .5) * W / cols - size[0] / 2), round((i // cols + .5) * H / rows - size[1] / 2))
            pygame.draw.rect(self.screen, EDGE, (at[0] - 3, at[1] - 3, size[0] + 6, size[1] + 6))
            self.screen.blit(pygame.transform.scale(g["surface"][i], size), at)
            if n > 1:
                self.text(f"P{i + 1}", at[0] / self.s + 8, at[1] / self.s + 4, 13, YELLOW, True)
        g["paper"] = [p for p in g["paper"] if now - p[0] < 9]
        if g["paper"]:                                          # the printout comes up at the side, as from the printer
            since, sheet = g["paper"][-1]
            wide = max(round(W * .17), 100)
            tall = round(sheet.get_height() * wide / sheet.get_width())
            paper = pygame.transform.smoothscale(sheet, (wide, tall))
            out = min(1, (now - since) / 2.5) * min(tall + 16 * self.s, H * .8)
            top = H - out
            pygame.draw.rect(self.screen, EDGE, (W - wide - 22 * self.s, top - 7 * self.s, wide + 14 * self.s, H))
            pygame.draw.rect(self.screen, gbplay.PAPER[0], (W - wide - 20 * self.s, top - 5 * self.s, wide + 10 * self.s, H))
            self.screen.blit(paper, (W - wide - 15 * self.s, top))
        if session.boys[0]["s"].camera == 3 and now - g["since"] < 20:
            self.plate(PANEL, 16, 16, self.W - 32, 44, 14, edge=ORANGE)
            self.text("This webcam can't be used. Select + Start, then Picture, lets you pick one instead.", 32, 28, 14, INK, w=self.W - 64)
        if now - g["since"] < 7:
            self.plate((58, 56, 82), 16, self.H - 76, self.W - 32, 66, 14)
            what = gbplay.ACCESSORIES[g["key"]]
            self.text(what["how"], 32, self.H - 69, 14, INK, w=self.W - 64)
            self.text(("L1 or R1 (Tab) is the accessory button.  " if "accessory button" in what["how"] else "") + "Select + Start (Esc) is the menu.", 32, self.H - 43, 14, YELLOW, w=self.W - 64)

    # ---- the link cable
    def open_link(self):
        if not tpak.link_possible():
            self.tell("No link cable here", f"This {tpak.OS} doesn't have TGB Dual, the emulator with the link cable.")
            return

        def items():
            return [("New pair", "Pick two games", lambda: self.pick_link(None))] + [
                (p["name"], "Start it from Game Boy (2 Players) in the main menu", lambda p=p: self.ask_unlink(p)) for p in tpak.linked_pairs()]
        self.open_page("Link Cable", "Two Game Boys side by side, with a controller each", items(), fresh=items)

    def pick_link(self, first):
        games = sorted((x for x in self.gb if not first or x["path"] != first["path"]), key=lambda x: not tpak.save_file(x["path"], x["system"]).exists())
        if not games:
            self.tell("No Game Boy games", "Add your Game Boy games to the roms/gb and roms/gbc folders first.")
            return

        def pick(x):
            if not first:
                self.pick_link(x)
                return
            got = {}

            def done():
                self.pages = self.pages[:-2]
                self.job(tpak.reload_menu, lambda: self.tell("The pair is ready", f"In the main menu, open Game Boy (2 Players) and start {got['name']}. Controller 1 plays "
                         f"{first['name']} on the left, and controller 2 plays {x['name']} on the right. Save in both games before you quit. To trade between the "
                         "older games and Gold, Silver or Crystal, use the Time Capsule in the Pokémon Center."), "Updating the game list...")
            self.job(lambda: got.update(name=Path(tpak.link_up((first["path"], first["system"]), (x["path"], x["system"]))).stem), done, "One moment...")
        self.open_page("Player 2's Game" if first else "Player 1's Game", f"With {first['name']}" if first else "Everyone needs a game with a save of its own", [
            (x["name"], lambda x=x: tpak.save_line(x["path"], x["system"]) or "Game Boy" + (" Color" if x["system"] == "gbc" else ""), lambda x=x: pick(x)) for x in games])

    def ask_unlink(self, p):
        self.dialog = {"title": p["name"], "sel": 1, "options": [
            ("Remove the pair", lambda: self.job(lambda: tpak.unlink_pair(p["path"]), lambda: self.job(tpak.reload_menu, lambda: self.say("Removed"), "Updating the game list..."), "One moment...")),
            ("Close", None)],
            "text": "Start it from Game Boy (2 Players) in the main menu. Removing it only takes it off that list. The games and their saves stay."}

    # ---- 64DD disks
    def open_disks(self):
        def items():
            return [(g["name"], lambda g=g: f"With {tpak.dd_disk_of(g['path'])}" if tpak.dd_disk_of(g["path"]) else "No disk", lambda g=g: self.pick_disk(g)) for g in tpak.dd_carts()]
        if not items():
            self.tell("No cartridge for a disk", "You have 64DD disks, but no cartridge that takes one, such as the Japanese F-Zero X. Disks that are whole games don't need this: start them from Nintendo 64DD.")
            return
        self.open_page("64DD Disks", "" if tpak.dd_bios() else "The 64DD's own ROM is missing: put yours in the bios folder as 64DD_IPL.bin", items(), fresh=items)

    def pick_disk(self, g):
        def choose(disk):
            def done():
                self.pages.pop()
                self.job(tpak.reload_menu, lambda: self.say(f"Start {g['name']} from Nintendo 64DD" if disk else "The disk is out"), "Updating the game list...")
            self.job(lambda: tpak.dd_join(g["path"], disk), done, "One moment...")
        self.open_page(g["name"], "Pick a disk. The game with its disk is in the Nintendo 64DD list", ([("No disk", "Take it out", lambda: choose(None))] if tpak.dd_disk_of(g["path"]) else []) + [
            (d["name"], "", lambda d=d: choose(d["path"])) for d in tpak.dd_disks()])

    # ---- Hey You, Pikachu!
    def open_voice(self, rom):
        def change():
            on = tpak.has_voice(self.state, rom)
            self.job(lambda: tpak.set_voice(rom, not on), lambda: self.say(f"The microphone is {'off' if on else 'on'} for Hey You, Pikachu!"), "One moment...")

        def test():
            got = {}

            def done():
                word, loud = got["heard"]
                self.tell("Microphone", f"It heard: {word}! The microphone works." if word else
                          "It heard nothing. Check that the microphone isn't muted, and that it's the input in the sound settings." if loud < 120 else
                          "It heard something, but not one of the three words. Try again, a little closer to the microphone.")
            self.job(lambda: got.update(heard=tpak.try_microphone()), done, "Say Pikachu, Hello or Thunderbolt now...")

        def items():
            return [("The microphone: " + ("on" if tpak.has_voice(self.state, rom) else "off"), "Experimental. Opens the game in Mupen64Plus with a microphone", change),
                    ("Try the microphone", "Say one of three words", test)]
        self.open_page("Hey You, Pikachu!", "What you say is understood on this computer. Nothing is stored or sent", items(), fresh=items)

    def ask_bio(self, rom):
        on = tpak.has_bio(self.state, rom)
        change = lambda: self.job(lambda: tpak.set_bio(rom, not on), lambda: self.say(f"The Bio Sensor is {'off' if on else 'on'}"), "One moment...")
        self.dialog = {"title": "Bio Sensor", "sel": 0, "options": [("Turn it off" if on else "Turn it on", change), ("Cancel", None)],
                       "text": "Tetris 64 came with a clip that felt your pulse. The emulator has a pretend one with a steady pulse of 64, so you can "
                               "play Bio Tetris without it. While it's on, Tetris 64 has no Memory Pak."}

    # ---- the raphnet adapter and what's on it
    def with_controller(self, pak, fn):
        """Do something with a real pak. Asks which controller when more than one has such a pak."""
        got = {}
        realpak.chosen = None

        def work():
            with contextlib.suppress(realpak.PakError):          # what's wrong is said by the job itself
                got["found"] = [x for x in tpak.realpak.look() if x["pak"] == pak] if len(realpak.places()) > 1 else []

        def pick(x):
            realpak.chosen = x["player"]
            self.pages.pop()
            fn()

        def done():
            found = got.get("found", [])
            if len(found) > 1:
                self.open_page("Which Controller?", f"More than one has a {pak}", [
                    (f"Controller {x['player']}", x["title"] or pak, lambda x=x: pick(x)) for x in found])
            else:
                realpak.chosen = found[0]["player"] if found else None
                fn()
        self.job(work, done, "Looking at the controllers...")

    def open_adapter(self):
        got = {}

        def items():
            found = page["found"]
            rows = [(f"Controller {x['player']}: {x['pad'] or 'nothing'}", (x["pak"] or "Nothing in its slot") + (f" with {x['title']}" if x["title"] else "")
                     if x["pad"] == "N64 controller" else x["adapter"], lambda x=x: self.open_controller(x)) for x in found]
            on = self.state.get("direct")
            rows.append((f"Direct controllers: {'on' if on else 'off'}", "Experimental. Games talk to the real controllers themselves", self.ask_direct))
            if found:
                rows.append((f"Lag: {found[0]['interval']} ms" if found[0]["interval"] else "Lag", "How often the adapter looks at the controllers", self.open_lag))
            return [*rows, ("Look again", "After plugging something in", self.look_adapter)]

        def side(p, x, y, w, h):
            self.plate(PANEL, x, y, w, h, 20)
            ty = y + 18
            if p["problem"]:
                ty = self.para(p["problem"], x + 22, ty, w - 44, 15, ORANGE) + 8
                self.para("This needs a third-generation raphnet adapter, with N64 controllers. Two dual adapters give you all four.", x + 22, ty, w - 44, 14, MUTED)
                return
            for name in dict.fromkeys((f["adapter"], f["version"]) for f in p["found"]):
                self.text(name[0], x + 22, ty, 15, INK, True, w=w - 44)
                self.text(f"Firmware {name[1]}", x + 22, ty + 21, 13, MUTED, w=w - 44)
                ty += 50
            self.para("Pick a controller to test its stick, buttons and Rumble Pak.", x + 22, ty + 4, w - 44, 14, INK)

        page = {"title": "Real Controllers", "note": "", "sel": 0, "top": 0, "side": side, "found": [], "problem": None, "fresh": items, "adapter": True}

        def work():
            try:
                got.update(found=realpak.look(), problem=None)
            except realpak.PakError as e:
                got.update(found=[], problem=str(e))

        def done():
            page.update(got)
            page["items"] = items()
            if page not in self.pages:
                self.pages.append(page)
            page["sel"] = min(page["sel"], len(page["items"]) - 1)
        self.look_adapter = lambda: self.job(work, done, "Looking at the controllers...")
        page["items"] = []
        self.look_adapter()

    def open_controller(self, x):
        if x["pad"] != "N64 controller":
            self.tell(f"Controller {x['player']}", "Nothing is plugged in here." if not x["pad"] else f"This is a {x['pad']}. The app only works with N64 controllers.")
            return
        n = x["player"]

        def test():
            got = {}

            def progress(seconds):
                self.busy, self.dirty = f"Turn the stick all the way round and press every button. {seconds} s", True

            def done():
                g = got["seen"]
                far = min(g[k] for k in ("left", "right", "up", "down"))
                verdict = "That's a good stick." if far >= 75 else "That's normal for a used stick." if far >= 60 else "The stick doesn't reach far. It may be worn."
                missing = [b for names in realpak.BUTTONS for b in names if b and b not in g["buttons"]]
                self.tell(f"Controller {n}", f"The stick went {g['left']} left, {g['right']} right, {g['up']} up and {g['down']} down. A new one reaches about 80. {verdict} "
                          + ("Every button works." if not missing else "Not pressed: " + ", ".join(missing) + "."))
            self.job(lambda: got.update(seen=realpak.try_controller(n, progress=progress)), done, "Get ready...")

        items = [("Test stick and buttons", "Takes 10 seconds", test)]
        if x["pak"] == "Rumble Pak":
            items.append(("Shake", "Tests the Rumble Pak", lambda: self.job(lambda: realpak.buzz(n), lambda: self.say("Did it shake?"), "Shaking...")))
        if x["pak"] == "Memory Pak":
            items.append(("See its saves", "Reads the Memory Pak", lambda: self.see_pak(("real", n), f"Controller {n}")))
        self.open_page(f"Controller {n}", x["pak"] + (f" with {x['title']}" if x["title"] else ""), items)

    def ask_direct(self):
        on = self.state.get("direct")
        change = lambda: self.job(lambda: tpak.set_direct(not on), lambda: self.say(f"Direct controllers are {'off' if on else 'on'}"), "One moment...")
        self.dialog = {"title": "Direct controllers", "sel": 0, "options": [("Turn off" if on else "Turn on", change), ("Cancel", None)],
                       "text": "Experimental. N64 games get your real controllers, up to 4, with the Rumble, Memory or Transfer Paks in them. Other gamepads don't work then. "
                               "To quit, hold L, Z and Start for 3 seconds. It works in Mupen64Plus, while an adapter is plugged in, and not in "
                               "games that have a cartridge from this app."}

    def open_lag(self):
        now = next((p["found"][0]["interval"] for p in self.pages if p.get("adapter") and p["found"]), 0)

        def ask(ms):
            self.job(lambda: realpak.set_interval(ms), lambda: (self.pages.pop(), self.look_adapter()), "Setting the adapter...")
        self.open_page("Lag", "How often the adapter looks at the controllers. It remembers this itself", [
            (f"Every {ms} ms" + (" (now)" if ms == now else ""), text, lambda ms=ms: ask(ms)) for ms, text in
            ((1, "The least lag. If a controller acts up, pick a slower one"), (2, "Very quick"), (3, "Quick"), (5, "What raphnet sets"), (8, "Slower. For controllers that have trouble"))])

    # ---- Game Boy Camera photos
    def open_camera(self):
        def dump():
            self.with_percent(tpak.dump_camera, lambda: self.say("The photos are copied"), "Copying the photos")

        def items():
            page["films"] = tpak.films(self.gb)
            return [("Copy a real Camera", "Experimental. Needs a raphnet adapter", lambda: self.with_controller("Transfer Pak", dump))] + [
                (f["name"], f"{len(f['photos'])} photo{'' if len(f['photos']) == 1 else 's'}", lambda f=f: self.open_film(f)) for f in page["films"]]

        def side(p, x, y, w, h):
            if p["sel"]:
                self.draw_photo(p["films"][p["sel"] - 1]["photos"][0][1], x, y, w, h)
            else:
                self.plate(PANEL, x, y, w, h, 20)
                self.para("Put the Game Boy Camera in a real Transfer Pak, in an N64 controller on a raphnet adapter. This only reads it.", x + 22, y + 18, w - 44, 15, INK)
        page = {"title": "Camera Photos", "note": "", "sel": 0, "top": 0, "side": side, "fresh": items}
        page["items"] = items()
        self.pages.append(page)

    def open_film(self, film):
        def save(photos):
            got = {}
            self.job(lambda: got.update(n=tpak.save_photos(film, photos)), lambda: self.say(f"{got['n']} picture{'' if got['n'] == 1 else 's'} saved in Screenshots"), "Saving pictures...")
        photos = film["photos"]
        self.open_page("Camera Photos", film["name"], [("Save them all", f"As pictures, in {tpak.OS}'s Screenshots", lambda: save(photos))] + [
            (f"Photo {n}", "Save this one", lambda one=(n, dots): save([one])) for n, dots in photos],
            lambda p, *box: self.draw_photo(photos[max(0, p["sel"] - 1)][1], *box))

    def draw_photo(self, dots, x, y, w, h):
        self.plate(PANEL, x, y, w, h, 20)
        scale = min((w - 36) / camera.WIDE, (h - 36) / camera.HIGH)
        pw, ph = scale * camera.WIDE, scale * camera.HIGH
        if self.photo is None or self.photo[0] is not dots:
            self.photo = dots, pygame.image.frombuffer(b"".join(bytes([v]) * 3 for v in dots), (camera.WIDE, camera.HIGH), "RGB").copy()
        rc = self.box(x + (w - pw) / 2, y + (h - ph) / 2, pw, ph)
        self.screen.blit(pygame.transform.scale(self.photo[1], rc.size), rc)

    # ---- Memory Paks
    def pak_places(self, then, title, note, skip=None):
        """A list of every Memory Pak there is: in the controllers, in games and in files. then gets the place and its name."""
        got = {"real": []}

        def work():
            with contextlib.suppress(realpak.PakError):
                got["real"] = [x["player"] for x in realpak.look() if x["pak"] == "Memory Pak"]

        def done():
            places = [(("real", n), f"Controller {n}", "A real Memory Pak") for n in got["real"]]
            count = lambda data: f"{len(tpak.mempak.notes(data))} saves, {tpak.mempak.left(data)} pages free"
            places += [(("file", f["path"]), f["name"], f"File. {len(f['notes'])} save{'' if len(f['notes']) == 1 else 's'}") for f in tpak.scan_paks() if f["notes"] is not None]
            for g in self.pak_games:
                for n in (1, 2, 3, 4):
                    data = tpak.game_pak(g["path"], n)
                    if n == 1 or data and tpak.mempak.notes(data) or skip:              # an empty one is only good for putting something in
                        places.append((("game", g["path"], n), g["name"] + (f", player {n}" if n > 1 else ""), "In the emulator. " + (count(data) if data else "Empty")))
            self.open_page(title, note, [(name, line, lambda p=place, name=name: then(p, name)) for place, name, line in places if place != skip])
            self.pages[-1]["empty"] = "No Memory Paks found."
        self.job(work, done, "Looking for Memory Paks...")

    def see_pak(self, place, name):
        """The saves on one pak, to copy or move one."""
        got = {}

        def done():
            notes = tpak.mempak.notes(got["data"])
            if not notes:
                self.tell(name, "There are no saves on this Memory Pak.")
                return
            self.open_page("Pick a Save", name, [(n["name"] or "No name", f"{n['pages']} page{'' if n['pages'] == 1 else 's'}", lambda n=n: self.pak_places(
                lambda to, to_name: self.ask_move_note(place, name, n, to, to_name), "Where To?", f"{n['name']} from {name}", place)) for n in notes],
                lambda p, *box: self.draw_notes(notes, *box))
        self.with_percent(lambda progress: got.update(data=tpak.pak_at(place, progress)), done, "Reading the Memory Pak")

    def ask_move_note(self, place, name, note, to, to_name):
        def go(remove):
            def done():
                self.pages = [p for p in self.pages if p["title"] not in ("Pick a Save", "Where To?", "Move From")]
                self.say(f"{note['name']} is {'moved' if remove else 'copied'}")
            self.with_percent(lambda progress: tpak.move_note(place, note["slot"], to, remove, progress), done, "Moving the save" if remove else "Copying the save")
        real = "real" in (place[0], to[0])
        self.dialog = {"title": f"{note['name']} to {to_name}?", "sel": 0, "options": [("Copy", lambda: go(False)), ("Move", lambda: go(True)), ("Cancel", None)],
                       "text": f"Copy leaves it on {name} too. If {to_name} has a save by this name for the same game, it's replaced. Both paks are backed up first."
                               + (" Experimental with real paks: don't touch them until it's done. Some games don't accept a copied save." if real else " Some games don't accept a copied save.")}

    def open_paks(self):
        self.pak_games = tpak.pak_games()

        def items():
            page["files"] = tpak.scan_paks()
            return [("Copy a real Memory Pak", "Experimental. Needs a raphnet adapter", lambda: self.with_controller("Memory Pak", dump)),
                    ("Take one out of a game", "Copies a game's own Memory Pak", self.pak_from_game),
                    ("Move one save", "Between any two Memory Paks", lambda: self.pak_places(self.see_pak, "Move From", "Which Memory Pak is the save on?"))] + [
                (f["name"], "This file can't be read" if f["notes"] is None else f"{len(f['notes'])} save{'' if len(f['notes']) == 1 else 's'}", lambda f=f: self.open_pak(f))
                for f in page["files"]]

        def dump():
            self.with_percent(tpak.dump_pak, lambda: self.say("The Memory Pak is copied"), "Copying the Memory Pak")

        def side(p, x, y, w, h):
            if p["sel"] < 3:
                self.plate(PANEL, x, y, w, h, 20)
                self.para(("Put the Memory Pak in a real N64 controller, on a raphnet adapter. This only reads it: nothing on it changes.",
                           "Every N64 game here has a Memory Pak of its own. This copies one to a file, so you can put it in another game or on a real pak.",
                           "Copy or move a single save. Real Memory Paks in any controller, the ones in games, and files all work.")[p["sel"]],
                          x + 22, y + 18, w - 44, 15, INK)
                self.para("You can also add .mpk files yourself, in the memory-paks folder inside system/add-ons/tpak2game.", x + 22, y + 150, w - 44, 13)
            else:
                self.draw_notes(p["files"][p["sel"] - 3]["notes"], x, y, w, h)

        page = {"title": "Memory Paks", "note": "", "sel": 0, "top": 0, "side": side, "fresh": items}
        page["items"] = items()
        self.pages.append(page)

    def with_percent(self, fn, done, busy):
        def progress(percent):
            self.busy, self.dirty = f"{busy}... {percent}%", True
        self.job(lambda: fn(progress), done, f"{busy}...")

    def draw_notes(self, notes, x, y, w, h):
        self.plate(PANEL, x, y, w, h, 20)
        if not notes:
            self.para("This Memory Pak is empty." if notes == [] else "This isn't a Memory Pak, or it's damaged.", x + 22, y + 18, w - 44, 15, MUTED)
            return
        names = {g["code"][:3]: g["name"] for g in self.pak_games}
        rh = min(48, (h - 40) / len(notes))
        for i, n in enumerate(notes):
            ty = y + 16 + i * rh
            self.text(n["name"] or "No name", x + 22, ty, 16, INK, True, w=w - 124)
            self.text(f"{n['pages']} page{'' if n['pages'] == 1 else 's'}", x + w - 22, ty + 2, 13, YELLOW, True, align="right")
            if rh >= 38 and n["code"][:3] in names:
                self.text(names[n["code"][:3]], x + 22, ty + 21, 12, MUTED, w=w - 44)

    def pak_from_game(self):
        found = [(g, n, tpak.mempak.notes(tpak.game_pak(g["path"], n) or b"")) for g in self.pak_games for n in (1, 2, 3, 4)]
        found = [x for x in found if x[2]]
        if not found:
            self.tell("No saves on Memory Paks yet", "Many N64 games save on their own cartridge instead. Those saves aren't on a Memory Pak.")
            return
        take = lambda g, player: self.job(lambda: tpak.take_pak(g["path"], player), lambda: (self.pages.pop(), self.say("Copied to a file")), "One moment...")
        self.open_page("From a Game", "Pick a game", [(g["name"], f"Player {player}. {len(n)} save{'' if len(n) == 1 else 's'}", lambda g=g, player=player: take(g, player))
                                                         for g, player, n in found], lambda p, *box: self.draw_notes(found[p["sel"]][2], *box))

    def open_pak(self, f):
        if f["notes"] is None:
            self.tell("This file can't be read", "It isn't a Memory Pak, or it's damaged.")
            return

        def write():
            def go():
                self.with_percent(lambda progress: tpak.write_pak(f["path"], progress), lambda: self.say("It's on the real Memory Pak"), "Writing the Memory Pak")
            self.dialog = {"title": "Write on a real Memory Pak?", "sel": 1, "options": [("Write it", lambda: self.with_controller("Memory Pak", go)), ("Cancel", None)],
                           "text": "This replaces everything on the real pak. What's on it now is kept here as a file first. "
                                   "Experimental: not tried with a real pak yet, so use one you can afford to lose."}

        def delete():
            gone = lambda: self.job(lambda: tpak.delete_pak(f["path"]), lambda: self.pages.pop(), "One moment...")
            self.dialog = {"title": "Delete this file?", "sel": 1, "options": [("Delete", gone), ("Cancel", None)], "text": "Games that already use it keep their saves."}
        self.open_page(f["name"], "", [("Move one save", "To another Memory Pak", lambda: self.see_pak(("file", f["path"]), f["name"])), ("Put it in a game", "For any player, in the emulator", lambda: self.pak_to_game(f)),
                                       ("Write on a real pak", "Experimental. Needs a raphnet adapter", write), ("Delete", "Only this file", delete)],
                       lambda p, *box: self.draw_notes(f["notes"], *box))

    def pak_to_game(self, f):
        codes = {n["code"][:3] for n in f["notes"]}
        games = sorted(self.pak_games, key=lambda g: g["code"][:3] not in codes)
        if not games:
            self.tell("No N64 games for this", "None of the games in roms/n64 use a Memory Pak.")
            return

        def ask(g):
            def go(player):
                got = {}

                def done():
                    self.pages = self.pages[:-2]
                    self.say(f"It's in {g['name']}" + (". The old one is kept as a file" if got["kept"] else ""))
                self.job(lambda: got.update(kept=tpak.put_pak(f["path"], g["path"], player)), done, "One moment...")
            self.dialog = {"title": f"{g['name']}: for which player?", "sel": 0, "options": [(f"Player {n}", lambda n=n: go(n)) for n in (1, 2, 3, 4)],
                           "text": ("" if g["code"][:3] in codes else "There is no save for this game on it. ") +
                                   "It replaces that player's Memory Pak in this game. To add a single save instead, use Move one save. If there are saves on the old one, it's kept as a file. "
                                   "Afterwards, start the game fresh, not from a save state."}
        self.open_page("Put It in a Game", f["name"], [(g["name"], "Has a save on this pak" if g["code"][:3] in codes else "No save on this pak", lambda g=g: ask(g)) for g in games])

    def open_saves(self):
        games = [x for x in self.gb if tpak.save_file(x["path"], x["system"]).exists()]
        if not games:
            self.tell("No saves yet", "Play one of your Game Boy games and save in it first.")
            return
        self.open_page("Game Boy Saves", "Pick a game", [
            (x["name"], lambda x=x: tpak.save_line(x["path"], x["system"]) or "Has a save", lambda x=x: self.open_cart(x)) for x in games],
            lambda p, *box: self.draw_save(tpak.about_save(games[p["sel"]]["path"], tpak.save_file(games[p["sel"]]["path"], games[p["sel"]]["system"])), *box))

    def unlisted(self):
        """Whether there are Game Boy games that the cartridge list leaves out."""
        return not self.picker["all"] and len(self.gb) > len(self.picker["right"])

    def open_more(self):
        p = self.picker
        x = p["items"][p["sel"]] if p["items"] else None
        self.open_cart(None if x is REAL or x is NONE else x)

    def open_cart(self, x):
        """Everything that can be done with one Game Boy game's save. x is None on a row without a game."""
        items, g = [], self.picker and self.picker["game"]
        save = x and tpak.save_file(x["path"], x["system"])
        if x:
            items.append(("New copy", "For someone else, with a save of its own", lambda: self.ask_copy(x)))
            if save.exists() or (tpak.BACKUPS / x["system"] / save.stem).is_dir():
                items.append(("Put back an older save", "This can be undone", lambda: self.open_older(x)))
            if save.exists() and pokesave.version(x["title"], x["japan"]):
                if tpak.has_clock(x):
                    items.append(("Set the clock", "The game asks for the time again", lambda: self.ask_clock(x)))
                if pokesave.version(x["title"], x["japan"]) == "Crystal":
                    items.append(("Celebi event", lambda: "On. Visit the Pokémon Center in Goldenrod City" if tpak.celebi_event(x["path"], x["system"]) else "The one that was only in Japan", lambda: self.ask_celebi(x)))
                items.append(("Pokédex", "What's missing, and where to get it", lambda: self.open_dex(x["path"])))
        if g and self.picker["several"]:
            items.append(("Lineups", "Remember who has which cartridge", lambda: self.open_lineups(g)))
        if g and self.unlisted():
            items.append(("My game isn't listed", "For ROM hacks: shows all your Game Boy games", self.show_all))
        if items:
            self.open_page(x["name"] if x else "More", "", items, x and (lambda p, *box: self.draw_save(tpak.about_save(x["path"], save), *box, there=save.exists())))

    def ask_celebi(self, x):
        how = ("Go to the Pokémon Center in Goldenrod City and walk out again: you get the GS Ball at the door. Bring it to Kurt in Azalea Town, come back a day later, "
               "and take it to the shrine in Ilex Forest.")
        if tpak.celebi_event(x["path"], x["system"]):
            self.tell("The Celebi event is on", how)
            return
        go = lambda: self.job(lambda: tpak.give_celebi(x["path"], x["system"]), lambda: self.tell("The Celebi event is on", how), "One moment...")
        self.dialog = {"title": "Switch on the Celebi event?", "sel": 0, "options": [("Yes", go), ("Cancel", None)],
                       "text": "Pokémon Crystal has an event for catching Celebi that was only ever switched on in Japan. Nintendo's own 3DS version switched it on for everyone who beat the "
                               "Elite Four. This does the same in your save. The save is backed up first. Start the game fresh afterwards, not from a save state."}

    def ask_clock(self, x):
        go = lambda: self.job(lambda: tpak.reset_clock(x["path"], x["system"]), lambda: self.say("Continue the game to set its clock"), "One moment...")
        self.dialog = {"title": "Set the clock?", "sel": 0, "options": [("Yes", go), ("Cancel", None)],
                       "text": f"For when {x['name']} thinks it's another day or time, such as after moving a save. The next time you choose Continue, the game asks for "
                               "the day and time itself. Start it fresh, not from a save state. The save is backed up first."}

    def ask_copy(self, x):
        def named(who):
            who = tpak.person(who)
            if not who:
                self.tell("Type a name first", "Use letters or numbers.")
                return

            def make(with_save):
                got = {}

                def work():
                    got["path"] = tpak.new_copy(x["path"], x["system"], who, with_save)
                    self.gb = tpak.scan_gb()

                def done():
                    self.pages = []
                    if self.picker:
                        every = self.picker["all"]
                        self.choose(self.picker["player"])
                        if every:
                            self.show_all()
                        at = next((i for i, y in enumerate(self.picker["items"]) if y["path"] == got["path"]), None)
                        if at is not None:
                            self.picker["sel"] = at
                            if self.picker["several"]:                                      # straight into this player's pak
                                self.pick()
                                return
                    self.say(f"Made {tpak.label(got['path'])}")
                self.job(work, done, "Making the copy...")

            has = tpak.save_file(x["path"], x["system"]).exists()
            new = tpak.short_name(x["path"]).split(" (")[0]
            self.dialog = {"title": f"Make {new} ({who})?", "sel": 0,
                           "options": [("Start a new game", lambda: make(False))] + ([("Copy the save too", lambda: make(True))] if has else []) + [("Cancel", None)],
                           "text": "It gets a save of its own. To see it in the Game Boy list as well, choose Update Gamelists in Game Settings afterwards."}
        self.ask_name("New Copy", f"Who is this {tpak.nice(x['path'])} for?", "Type a name, such as Page", named)

    def open_older(self, x):
        found = tpak.older_saves(x["path"], x["system"])
        if not found:
            self.tell("No older saves yet", "The app keeps a copy each time a linked save is about to change. Up to 20 for each game.")
            return

        def ask(path, when):
            def go():
                self.job(lambda: tpak.put_back(x["path"], x["system"], path), lambda: (self.pages.pop(), self.say("The older save is back")), "One moment...")
            self.dialog = {"title": "Put this save back?", "sel": 1, "options": [("Put it back", go), ("Cancel", None)],
                           "text": f"{x['name']} goes back to {self.when(when).replace('Today', 'today').replace('Yesterday', 'yesterday')}. The save from now is kept here too, so you can undo this. "
                                   "Afterwards, choose Continue in the game. Don't load a save state: it would bring the other save back."}
        self.open_page("Older Saves", x["name"], [(self.when(when), f"{about['trainer']}, {about['badges']} badge{'' if about['badges'] == 1 else 's'}, {about['played']}" if about else "A save from then",
                                                   lambda path=path, when=when: ask(path, when)) for path, when, about in found],
                       lambda p, *box: self.draw_save(found[p["sel"]][2], *box))

    @staticmethod
    def when(at):
        days = (time.mktime(time.localtime()[:3] + (12, 0, 0, 0, 0, -1)) - time.mktime(time.localtime(at)[:3] + (12, 0, 0, 0, 0, -1))) / 86400
        day = {0: "Today", 1: "Yesterday"}.get(round(days)) or time.strftime("%d %b %Y", time.localtime(at)).lstrip("0")
        return f"{day}, {time.strftime('%I:%M %p', time.localtime(at)).lstrip('0')}"

    def open_lineups(self, g):
        def items():
            now, by = tpak.lineup_now(g["path"]), {x["path"]: x for x in self.gb}
            rows = [("Keep this lineup", ", ".join(tpak.copy_name(c[0]) or tpak.short_name(c[0]) for c in now.values()), keep)] if now else []
            page["who"] = [now] if now else []
            for one in self.state.get("lineups", []):
                carts = one["carts"]
                if all(c[0] not in by or tpak.fits(g["pairs"], by[c[0]]) for c in carts.values()):      # a missing file is explained when it's used
                    rows.append((one["name"], "In now" if carts == now else f"{len(carts)} cartridge{'' if len(carts) == 1 else 's'}", lambda one=one: ask(one)))
                    page["who"].append(carts)
            return rows

        def again():
            page["items"] = items()
            page["sel"] = min(page["sel"], max(0, len(page["items"]) - 1))

        def keep():
            def named(name):
                now = tpak.lineup_now(g["path"])
                store = lambda: self.job(lambda: tpak.save_lineup(name, now), lambda: (again(), self.say(f"{name} is kept")), "One moment...")
                taken = any(x["name"] == name for x in self.state.get("lineups", []))
                if taken and self.kid:
                    self.tell("Pick another name", f"There already is a lineup called {name}.")
                elif taken:
                    self.dialog = {"title": f"Replace {name}?", "sel": 1, "options": [("Replace it", store), ("Cancel", None)], "text": "There already is a lineup with this name."}
                else:
                    store()
            self.ask_name("New Lineup", "What should it be called?", "Type a name, such as Family Night", named)

        def ask(one):
            def use():
                def done():
                    if self.picker:
                        self.choose(self.picker["player"])
                    self.pages = []
                    self.say(f"{one['name']} is plugged in")
                self.job(lambda: tpak.use_lineup(g["path"], one["carts"], self.matches(g)), done, "Inserting the cartridges...")
            drop = lambda: self.job(lambda: tpak.delete_lineup(one["name"]), again, "One moment...")
            self.dialog = {"title": one["name"], "sel": 0, "options": [("Plug them in", use)] + ([] if self.kid else [("Delete", drop)]) + [("Cancel", None)],
                           "text": f"This changes who has which cartridge in {g['name']}. Saves aren't touched."}

        def side(p, x, y, w, h):
            self.plate(PANEL, x, y, w, h, 20)
            if not p["items"]:
                return
            who = p["who"][p["sel"]]
            for i, n in enumerate("1234"):
                cart = who.get(n)
                self.text(f"Player {n}", x + 22, y + 18 + i * 58, 13, YELLOW, True)
                self.text(tpak.label(cart[0]) if cart else "Empty", x + 22, y + 37 + i * 58, 17, INK if cart else MUTED, True, w=w - 44)
                if cart and not Path(cart[0]).exists():
                    self.text("This game was moved or deleted", x + 22, y + 58 + i * 58, 11, ORANGE, w=w - 44)

        page = {"title": "Lineups", "note": g["name"], "sel": 0, "top": 0, "side": side,
                "empty": "Plug in a cartridge for each player first. Then you can keep who has what here, and plug them all in at once next time."}
        page["items"] = items()
        self.pages.append(page)

    def open_dex(self, path=None):
        got = {}

        def done():
            dex = got["dex"]
            if not dex["saves"]:
                self.tell("Pokédex", "This needs a save from Red, Blue, Yellow, Gold, Silver or Crystal, but not the Japanese ones. Play and save first.")
                return
            views = ([None] if len(dex["saves"]) > 1 else []) + list(range(len(dex["saves"])))
            at = next((i for i, s in enumerate(dex["saves"]) if s["path"] == path), views[0])
            self.pages.append({"title": "Pokédex", "dex": dex, "views": views, "at": at, "everything": False, "sel": 0, "top": 0})
            self.fill_dex()
        self.job(lambda: got.update(dex=tpak.pokedex(self.gb)), done, "Reading your saves...")

    def fill_dex(self):
        p = self.pages[-1]
        rows = tpak.dex_rows(p["dex"], p["at"])
        p["count"] = sum(r[2] for r in rows), len(rows)
        p["items"], p["sel"], p["top"] = [r for r in rows if p["everything"] or not r[2]], 0, 0

    def dex_view(self, step):
        p = self.pages[-1]
        p["at"] = p["views"][(p["views"].index(p["at"]) + step) % len(p["views"])]
        self.fill_dex()

    def dex_everything(self):
        self.pages[-1]["everything"] = not self.pages[-1]["everything"]
        self.fill_dex()

    def page_act(self, a):
        p = self.pages[-1]
        step = {"up": -1, "down": 1, "pgup": -8, "pgdn": 8}.get(a)
        if step and p["items"]:
            i, n = p["sel"] + step, len(p["items"])
            p["sel"] = i % n if abs(step) == 1 else max(0, min(n - 1, i))
        elif a == "back":
            self.pages.pop()
        elif "dex" in p:
            if a in ("left", "right"):
                self.dex_view(-1 if a == "left" else 1)
            elif a == "alt":
                self.dex_everything()
        elif a == "ok" and p["items"]:
            p["items"][p["sel"]][2]()

    def draw_page(self):
        p = self.pages[-1]
        if "dex" in p:
            self.draw_dex(p)
            return
        self.logo(p["title"], 22, 10, 38 if self.W > 800 else 32, self.W - 60)
        y = 72
        if p["note"]:
            self.text(p["note"], 28, 62, 15, INK, w=self.W - 56)
            y = 92

        def row(item, x, y, w):
            self.text(item[0], x, y + 7, 17, INK, True, w=w)
            self.text(item[1]() if callable(item[1]) else item[1], x, y + 29, 12, MUTED, w=w)

        def click(i):
            if i == p["sel"]:
                p["items"][i][2]()
            else:
                p["sel"] = i

        w = (self.W - 48) * .5 if p["side"] else self.W - 64
        p["top"] = self.rows(p["items"], p["sel"], p["top"], 24, y, w, self.H - y - 58, row, click)
        if not p["items"]:
            self.para(p["empty"], 28, y + 6, w - 8, 16, INK)
        if p["side"]:
            p["side"](p, 24 + w + 22, y, self.W - w - 70, self.H - y - 63)
        self.hints(([("e", "Enter", "Choose", "ok")] if p["items"] else []) + [("s", "Esc", "Back", "back")])

    def draw_save(self, about, x, y, w, h, there=True):
        """What's in a save, beside a list."""
        self.plate(PANEL, x, y, w, h, 20)
        tx, tw = x + 22, w - 44
        if not about:
            self.para("The app can only look inside saves from Pokémon Red, Blue, Yellow, Gold, Silver and Crystal, and not the Japanese ones."
                      if there else "No save yet.", tx, y + 18, tw, 15, MUTED)
            return
        self.text(about["trainer"], tx, y + 14, 24, YELLOW, True, w=tw)
        self.text(f"{about['badges']} badge{'' if about['badges'] == 1 else 's'}, played {about['played']}", tx, y + 47, 14, INK, w=tw)
        self.text(f"{about['caught']} of {about['of']} Pokémon caught", tx, y + 68, 14, INK, w=tw)
        rh = min(48, (h - 104) / 6)
        for i, (name, kind, level) in enumerate(about["team"]):
            ty = y + 98 + i * rh
            self.text(name, tx, ty, 17, INK, True, w=tw - 62)
            self.text(f"Lv {level}" if kind else "", tx + tw, ty + 2, 14, YELLOW, True, align="right")
            if rh >= 38 and kind and kind.upper() != name.upper():
                self.text(kind, tx, ty + 21, 12, MUTED, w=tw)

    def draw_dex(self, p):
        self.logo("Pokédex", 22, 10, 38 if self.W > 800 else 32)
        w, h, y = min(330, self.W * .42), 38, 20
        x = self.W - 24 - w
        self.plate(PLATE, x, y, w, h, h / 2)
        name = "All saves together" if p["at"] is None else p["dex"]["saves"][p["at"]]["name"]
        self.text(self.fit(name, 17, w - 72, True), x + w / 2, y + 8, 17, INK, True, align="center")
        for side in (-1, 1) if len(p["views"]) > 1 else ():
            cx, cy = x + w / 2 + side * (w / 2 - 20), y + h / 2
            self.poly([((cx + side * 7) * self.s, cy * self.s), ((cx - side * 5) * self.s, (cy - 8) * self.s), ((cx - side * 5) * self.s, (cy + 8) * self.s)], YELLOW)
            self.buttons.append((self.box(x if side < 0 else x + w / 2, y, w / 2, h), lambda side=side: self.dex_view(side)))
        got, last = p["count"]
        self.text(f"{got} of {last} caught, {last - got} to go", 28, 64, 16, MINT if got == last else INK, True, w=self.W - 56)

        def row(r, x, y, w):
            n, name, have, words = r
            self.text(f"{n:03}", x, y + 9, 14, YELLOW, True)
            self.tick(x + w - 22, y + 14, have, 21)
            self.text(name, x + 48, y + 7, 17, INK, True, w=w - 80)
            self.text("Caught" if have else words, x + 48, y + 29, 12, MINT if have else ORANGE if words.startswith(("Not in your", "Only")) else INK, w=w - 80)

        p["top"] = self.rows(p["items"], p["sel"], p["top"], 24, 96, self.W - 64, self.H - 154, row, lambda i: p.update(sel=i))
        if not p["items"]:
            self.text("Complete!", self.W / 2, self.H / 2 - 20, 34, YELLOW, True, align="center")
        hints = [("w", "A", "Only missing" if p["everything"] else "Show all", "alt"), ("L1", "PgUp", "", "pgup"), ("R1", "PgDn", "Jump", "pgdn")]
        self.hints(hints + [("s", "Esc", "Back", "back")])

    # ------------------------------------------------------------- moving Pokemon
    def open_mover(self):
        found = {}

        def done():
            if len(found["games"]) < 2:
                self.tell("Move Pokémon", "This needs two Pokémon games with a save on this computer: Red, Blue, Yellow, Gold, Silver or "
                          "Crystal, but not the Japanese ones. Play and save in each of them first.")
                return
            if self.state.get("hide_move_warning"):
                self.start_mover(found["games"])
                return
            start = lambda: self.start_mover(found["games"])
            self.dialog = {
                "title": "Before you move Pokémon", "sel": 0,
                "options": [("Continue", start)] + ([] if self.kid else [("Don't show again", lambda: (tpak.set_options(hide_move_warning=True), start()))]) + [("Cancel", None)],
                "text": "Save inside both games and close them first. Afterwards, start each game and choose Continue. "
                        "Don't load an old save state: it brings back the old save, and the moved Pokémon can be lost or doubled."}

        self.job(lambda: found.update(games=tpak.pokemon_games(self.gb)), done, "Reading your saves...")

    def start_mover(self, games):
        self.mover = {"games": games, "side": 0, "told": False,
                      "sides": [{"game": i, "place": "Party", "sel": 0, "top": 0} for i in (0, 1)]}

    def mover_side(self, i):
        """(side, its game, the Pokemon on show)"""
        side = self.mover["sides"][i]
        game = self.mover["games"][side["game"]]
        mons = game["save"].places[side["place"]]
        side["sel"] = max(0, min(side["sel"], len(mons) - 1))
        return side, game, mons

    def mover_act(self, a):
        m = self.mover
        side, game, mons = self.mover_side(m["side"])
        if a == "back":
            self.mover = None
        elif a in ("left", "right"):
            m["side"] = 0 if a == "left" else 1
        elif a in ("up", "down") and mons:
            side["sel"] = (side["sel"] + (1 if a == "down" else -1)) % len(mons)
        elif a in ("pgup", "pgdn"):
            places = list(game["save"].places)
            side.update(place=places[(places.index(side["place"]) + (1 if a == "pgdn" else -1)) % len(places)], sel=0, top=0)
        elif a == "eject":
            other = m["sides"][1 - m["side"]]["game"]
            free = [i for i in range(len(m["games"])) if i != other]
            side.update(game=free[(free.index(side["game"]) + 1) % len(free)], place="Party", sel=0, top=0)
        elif a == "ok" and mons:
            self.ask_move()

    def ask_move(self):
        m = self.mover
        side, a, mons = self.mover_side(m["side"])
        other, b, _ = self.mover_side(1 - m["side"])
        mon, there = mons[side["sel"]], other["place"]
        try:
            pokesave.check(a["save"], side["place"], side["sel"], b["save"], there)
        except pokesave.CantMove as e:
            self.tell(f"{mon.name} can't go there", str(e))
            return
        text = f"{mon.name} leaves {a['name']} and joins {b['name']}, in {'the party' if there == 'Party' else there}. Both saves are backed up first."
        if mon.gen == 2 and b["save"].gen == 1 and mon.item:
            text += " It can't take its held item along."
        species = mon.evolves_to(b["save"].gen)
        go = lambda evolve: lambda: self.move_now(evolve)
        options = [("Move it", go(False)), ("Cancel", None)]
        if species:
            name = pokesave.NAMES[species].title()
            text += f" Trading makes it evolve into {name}, if you want."
            options = [("Evolve it", go(True)), (f"Keep {mon.kind}", go(False)), ("Cancel", None)]
        self.dialog = {"title": f"Move {mon.name}?", "text": text, "options": options, "sel": 0}

    def move_now(self, evolve):
        m = self.mover
        side, a, mons = self.mover_side(m["side"])
        other, b, _ = self.mover_side(1 - m["side"])
        name, got = mons[side["sel"]].name, {}

        def done():
            m["games"][side["game"]], m["games"][other["game"]] = got["now"]
            other["sel"] = 99                                  # show where it went
            if not m["told"] and (a["real"] or b["real"]):
                m["told"] = True
                self.tell(f"{name} moved", "At least one of these games came from a real cartridge. When you're done, use Put save on cartridge "
                          "for every game you changed. Until then the cartridges still hold the old saves.")
            else:
                self.say(f"{name} is now in {b['name']}")

        self.job(lambda: got.update(now=tpak.move_pokemon(a, side["place"], side["sel"], b, other["place"], evolve)), done, "Moving...")

    def ask_restart(self):
        self.dialog = {
            "title": "Restart the game menu?", "sel": 0,
            "options": [("Restart when I close this", self.do_restart), ("Later", None)],
            "text": "This closes the app. If you opened it with F1, close the file manager window too: the menu only restarts once that's gone. "
                    "Then the N64 game's Advanced Game Options has Game Boy Cartridge in it."}

    @staticmethod
    def after_closing(command):
        """Run something once this app and the file manager are closed."""
        script = ("sleep 2; while pidof pcmanfm pcmanfm-qt >/dev/null || pgrep -f '[e]mulatorlauncher|[b]atocera-launch' >/dev/null; "
                  "do sleep 1; done; sleep 2; " + command)
        subprocess.Popen(["sh", "-c", script], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def do_restart(self):
        self.after_closing(f"python3 '{tpak.__file__}' menu-on now; {'hippos' if tpak.hippos.ON else 'batocera-es'}-swissknife --restart")
        self.running = False

    def inside(self):
        """Whether a screen other than the main one is open."""
        return bool(self.pages or self.naming or self.picker or self.real or self.guide or self.mover or self.report)

    def offer_update(self):
        """When a newer release was found, ask as soon as nothing else is on screen."""
        if not self.newer or self.kid or self.busy or self.dialog or self.inside():
            return
        new, self.newer = self.newer, None
        if self.state.get("skip_update") == new:
            return

        def done():
            self.again, self.running = True, False

        self.dialog = {
            "title": "Update TPak2Game?", "sel": 0,
            "options": [("Update", lambda: self.job(tpak.update, done, "Updating...")), ("Later", None),
                        ("Skip this one", lambda: tpak.set_options(skip_update=new))],
            "text": f"Version {new} is out. You have {tpak.version()}. The app closes and opens again when it's done. "
                    "Your links, saves and backups stay."}
        self.dirty = True

    def offer_pictures(self):
        """Once, the first time some are missing."""
        if self.kid or self.state.get("asked_pictures") or not tpak.missing_pictures(self.library, self.gb, self.art):
            return
        tpak.set_options(asked_pictures=True)
        self.ask_pictures()

    def ask_pictures(self):
        n = len(tpak.missing_pictures(self.library, self.gb, self.art))
        if not n:
            self.say("Every cartridge has its picture")
            return
        self.dialog = {
            "title": "Get cartridge pictures?", "sel": 0, "options": [("Get them", self.get_pictures), ("Not now", None)],
            "text": f"{n} of your Transfer Pak games {'has' if n == 1 else 'have'} no cartridge picture. This app's own artwork or ScreenScraper may have them. "
                    "ScreenScraper is sent each game's file name and fingerprint. Pictures go in this app's own folder; your game lists aren't changed. "
                    "You can do this later from the guide."}

    def all_games(self):
        return [g["path"] for g in self.library] + [x["path"] for x in self.gb]

    def ask_menu_pictures(self):
        """Whether the app's cartridge pictures also go in the menu's own game list."""
        on = bool(self.state.get("menu_pictures"))

        def change():
            got = {}

            def work():
                if not on:
                    got["count"] = tpak.pictures_to_menu(self.all_games())
                tpak.set_options(menu_pictures=not on)

            def done():
                self.refresh()
                if on:
                    self.say("No more pictures are added")
                else:
                    n = got["count"]
                    self.tell("Cartridge pictures", f"The game list got {n} picture{'' if n == 1 else 's'}. Pictures you get later are added by themselves. "
                              "Whether you see them depends on your theme.")
            self.job(work, done, "Adding them to the game list..." if not on else "One moment...")
        self.dialog = {"title": "Cartridge pictures", "sel": 0, "options": [("Turn off" if on else "Turn on", change), ("Cancel", None)],
                       "text": "The pictures that are in your game list already stay there." if on else
                               f"Puts the cartridge pictures that this app got in {tpak.OS}'s own game list (gamelist.xml), so that themes and other apps can use them. "
                               "Only games without a cartridge picture get one, and nothing else in the list changes."}

    def get_pictures(self):
        todo = tpak.missing_pictures(self.library, self.gb, self.art)
        self.cancel = threading.Event()
        count, missing = [0], []

        def work():
            own = tpak.own_artwork()
            for i, (path, region) in enumerate(todo):
                if self.cancel.is_set():
                    break
                self.busy, self.dirty = f"Getting picture {i + 1} of {len(todo)}...", True
                got = tpak.fetch_picture(path, region, own)
                count[0] += got
                if not got:
                    missing.append(tpak.nice(path))
            if self.state.get("menu_pictures"):
                self.busy, self.dirty = "Adding them to the game list...", True
                tpak.pictures_to_menu(self.all_games(), self.cancel.is_set)

        def done():
            self.cancel = None
            self.say(f"Got {count[0]} picture{'' if count[0] == 1 else 's'}" + (f", {len(missing)} not found" if missing else ""))
            if missing:
                tpak.log("no cartridge picture found: " + ", ".join(missing))
                self.open_page("No picture found", f"Got {count[0]}. Nobody has a cartridge picture of these yet", [(name, "The app draws a plain cartridge", lambda: None) for name in missing])

        self.job(work, done, "Getting pictures...")

    # ------------------------------------------------------------- input
    def act(self, a):
        """a: up down left right pgup pgdn l1 ok back eject alt guide japan move"""
        self.dirty = True
        if self.busy:
            if a == "back" and self.busy.startswith("Reading"):
                self.running = False
            elif a == "back" and self.cancel:
                self.cancel.set()
                self.busy = "Stopping..."
            return
        if self.dialog:
            d = self.dialog
            if a in ("left", "up", "right", "down"):
                step = -1 if a in ("left", "up") else 1
                d["sel"] = (d["sel"] + step) % len(d["options"])
            elif a in ("ok", "back"):
                self.dialog = None
                fn = d["options"][d["sel"]][1] if a == "ok" else None
                if fn:
                    fn()
            return
        if a in ("l1", "r1"):                                  # a pad's shoulder buttons
            a = ("pgup" if a == "l1" else "pgdn") if self.inside() else "move" if a == "l1" else "report"
        if self.kid and (a in ("guide", "report", "restart", "japan") or a in ("left", "right") and not self.inside()):
            if not self.writing():                             # not for kids: regions, the guide, reports, loading and what a cartridge's page does
                return
        if a == "restart":                                     # the R key
            a = "alt" if self.inside() or not self.restart else a
        if self.writing():
            self.write_act(a)
            return
        if self.pages:
            self.page_act(a)
            return
        if self.report and self.report["step"] != "pick":
            self.report_act(a)
            return
        if self.mover:
            self.mover_act(a)
            return
        view = self.picker or self.real or self.guide or self.report
        items = view["items"] if view else self.n64
        step = {"up": -1, "down": 1, "pgup": -8, "pgdn": 8}.get(a)
        if step and items:
            i = view["sel"] if view else self.sel
            i = (i + step) % len(items) if abs(step) == 1 else max(0, min(len(items) - 1, i + step))
            if view:
                view["sel"] = i
            else:
                self.sel = i
        elif self.picker:
            if a == "ok":
                self.pick()
            elif a == "back" and self.picker["all"]:
                self.show_all(False)
            elif a == "back":
                self.picker = None
            elif a in ("left", "right") and self.picker["several"]:
                self.show_player((self.picker["player"] - 1 + (1 if a == "right" else -1)) % 4 + 1)
            elif a == "eject":
                if self.cart_of(self.picker["player"]):
                    self.take_out(self.picker["game"], self.picker["player"])
            elif a == "japan":
                self.toggle_cart()
            elif a == "guide":
                self.open_more()
        elif self.real:
            if a == "ok" and items:
                items[view["sel"]][2]()
            elif a == "back":
                self.real = None
        elif self.report:
            if a == "ok":
                self.write_report()
            elif a == "japan":
                self.toggle_test()
            elif a == "back":
                self.report = None
        elif a in ("left", "right"):
            self.set_region(-1 if a == "left" else 1)
        elif a == "japan":
            self.toggle_extras()
        elif self.guide:
            if a == "ok":
                self.from_guide()
            elif a == "eject":
                self.ask_pictures()
            elif a in ("back", "guide"):
                self.guide = None
        elif a == "guide":
            self.open_guide()
        elif a == "move":
            self.open_mover()
        elif a == "report":
            self.open_report()
        elif a == "ok":
            self.choose()
        elif a == "eject":
            self.eject()
        elif a == "alt":
            self.open_tools()
        elif a == "restart":
            self.ask_restart()
        elif a == "back":
            self.running = False

    # ------------------------------------------------------------- drawing
    def font(self, size, bold=False):
        """bold is the chunky title face."""
        px = max(9, round(size * self.s))
        if (px, bold) not in self.fonts:
            path = next((f"{d}/DejaVuSans-Bold.ttf" for d in FONT_DIRS if os.path.exists(f"{d}/DejaVuSans-Bold.ttf")), None)
            if bold and os.path.exists(TITLE_FONT):
                path = TITLE_FONT
            self.fonts[px, bold] = pygame.font.Font(path, px)
        return self.fonts[px, bold]

    def box(self, x, y, w, h):
        s = self.s
        return pygame.Rect(round(x * s), round(y * s), round(w * s), round(h * s))

    def plate(self, color, x, y, w, h, r=12, raised=True, edge=None, border=3):
        """A bevelled, shaded plate. Sunken when raised is False."""
        rc = self.box(x, y, w, h)
        key = (color, rc.size, r, raised, edge, border)
        if key not in self.plates:
            if len(self.plates) > 160:
                self.plates.clear()
            W, H = rc.size
            b, rad = max(1, round(border * self.s)), round(r * self.s)
            ramp = pygame.Surface((1, 4))
            for i, k in enumerate((1.32, 1.06, .9, .7) if raised else (.62, .8, .95, 1.02)):
                ramp.set_at((0, i), shade(color, k))
            face = pygame.transform.smoothscale(ramp, (W, H)).convert_alpha()
            hole = pygame.Surface((W, H), pygame.SRCALPHA)
            pygame.draw.rect(hole, (255, 255, 255, 255), (b, b, W - 2 * b, H - 2 * b), border_radius=max(0, rad - b))
            face.blit(hole, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            out = pygame.Surface((W, H), pygame.SRCALPHA)
            pygame.draw.rect(out, edge or EDGE, (0, 0, W, H), border_radius=rad)
            out.blit(face, (0, 0))
            if raised:  # light catches the top edge
                line = max(1, round(1.6 * self.s))
                pygame.draw.rect(out, shade(color, 1.62), (rad, b, W - 2 * rad, line))
            self.plates[key] = out
        self.screen.blit(self.plates[key], rc)
        return rc

    def width(self, text, size, bold=False):
        return self.font(size, bold).size(text)[0] / self.s

    def fit(self, text, size, w, bold=False):
        if self.width(text, size, bold) <= w:
            return text
        who = re.search(r" \([^()]*\)$", text)                     # a copy's own name tells it apart, so cut before that
        if who and self.width("…" + who[0], size, bold) <= w * .6:
            return self.fit(text[:who.start()] + "…", size, w - self.width(who[0], size, bold), bold) + who[0]
        while text and self.width(text + "…", size, bold) > w:
            text = text[:-1]
        return text.rstrip() + "…"

    def text(self, text, x, y, size=17, color=INK, bold=False, w=None, align="left", shadow=True):
        if w and align == "left":
            text = self.fit(text, size, w, bold)
        font = self.font(size, bold)
        img = font.render(text, True, color)
        px = x * self.s - (img.get_width() / 2 if align == "center" else img.get_width() if align == "right" else 0)
        pos = (round(px), round(y * self.s))
        if shadow:
            d = max(1, round(size * self.s / 13))
            self.screen.blit(font.render(text, True, EDGE), (pos[0] + d, pos[1] + d))
        self.screen.blit(img, pos)
        return img.get_width() / self.s

    def logo(self, text, x, y, size, w=None):
        """Fat outlined lettering with a gradient face, standing on a thick edge."""
        if w:
            text = self.fit(text, size, w, True)
        key = ("logo", text, size)
        if key not in self.plates:
            font = self.font(size, True)
            tw, th = font.size(text)
            o, deep = max(2, round(size * self.s * .085)), max(2, round(size * self.s * .13))
            out = pygame.Surface((tw + 2 * o, th + 2 * o + deep), pygame.SRCALPHA)
            dark, side = font.render(text, True, EDGE), font.render(text, True, (188, 40, 30))
            for a in range(16):
                ox, oy = o + o * math.cos(a * math.pi / 8), o + o * math.sin(a * math.pi / 8)
                for d in (0, deep):
                    out.blit(dark, (round(ox), round(oy) + d))
            for d in range(deep, 0, -1):
                out.blit(side, (o, o + d))
            ramp = pygame.Surface((1, 3))
            for i, c in enumerate(((255, 246, 150), (255, 206, 40), (255, 128, 20))):
                ramp.set_at((0, i), c)
            face = font.render(text, True, INK).convert_alpha()
            face.blit(pygame.transform.smoothscale(ramp, (tw, th)), (0, 0), special_flags=pygame.BLEND_RGB_MIN)
            out.blit(face, (o, o))
            self.plates[key] = out
        self.screen.blit(self.plates[key], (round(x * self.s), round(y * self.s)))

    def wrap(self, text, size, w, bold=False):
        lines, line = [], ""
        for word in text.split():
            trial = f"{line} {word}".strip()
            if line and self.width(trial, size, bold) > w:
                lines.append(line)
                line = word
            else:
                line = trial
        return lines + [line]

    def para(self, text, x, y, w, size=15, color=MUTED, align="left", bold=False):
        for line in self.wrap(text, size, w, bold):
            line = self.fit(line, size, w, bold)
            self.text(line, x + (w / 2 if align == "center" else 0), y, size, color, bold, align=align)
            y += size * (1.28 if bold else 1.45)
        return y

    def button(self, label, x, y, w, h, action, color=BLUE, focus=False):
        rc = self.plate(color, x, y, w, h, h / 2, edge=INK if focus else None, border=4 if focus else 3)
        size = next((n for n in (17, 15, 13) if self.width(label, n, True) <= w - 20), 13)
        self.text(self.fit(label, size, w - 20, True), x + w / 2, y + h / 2 - size * .65, size, INK, True, align="center")
        self.buttons.append((rc, action))

    def face(self, x, y, which):
        """The four face buttons with one lit, so it holds for any pad's letters."""
        for name, dx, dy in (("n", 0, -8), ("s", 0, 8), ("w", -8, 0), ("e", 8, 0)):
            c = (round((x + dx) * self.s), round((y + dy) * self.s))
            on = name == which
            pygame.draw.circle(self.screen, EDGE, c, max(3, round((6.4 if on else 4.4) * self.s)))
            pygame.draw.circle(self.screen, LIT[name] if on else (96, 96, 128), c, max(2, round((5 if on else 3.2) * self.s)))
            if on:
                pygame.draw.circle(self.screen, shade(LIT[name], 1.6), (c[0] - round(1.4 * self.s), c[1] - round(1.6 * self.s)), max(1, round(1.4 * self.s)))

    def hints(self, items):
        self.plate((58, 56, 82), 16, self.H - 52, self.W - 32, 42, 14)
        x, y = 32, self.H - 31
        need = sum((self.width(w, 11, True) + 24 if len(w) > 1 else 30) + self.width(k, 12) + self.width(n, 16, True) + 31 for w, k, n, _ in items)
        if need > self.W - 40:                                 # short of room: leave out the keyboard's names
            items = [(w, "", n, a) for w, _, n, a in items if n]
        room = sum((self.width(w, 11, True) + 24 if len(w) > 1 else 30) + self.width(n, 16, True) + 7 for w, k, n, _ in items if not k)
        gap = max(4, min(24, (self.W - 60 - room) / len(items))) if need > self.W - 40 else 24
        for which, key, label, action in items:
            start = x
            if len(which) > 1:
                x += self.keycap(which, x, y) + 8
            else:
                self.face(x + 10, y, which)
                x += 30
            x += self.text(key, x, y - 8, 12, MUTED) + 7 if key else 0
            x += self.text(label, x, y - 11, 16, INK, True) + gap
            self.buttons.append((self.box(start, y - 20, x - start - 10, 40), lambda a=action: self.act(a)))

    def keycap(self, name, x, y):
        w = self.width(name, 11, True) + 16
        self.plate(RED if name == "START" else (96, 96, 128), x, y - 10, w, 20, 10, border=2)
        self.text(name, x + w / 2, y - 7, 11, INK, True, align="center", shadow=False)
        return w

    def tick(self, x, y, on, size=20):
        """A tick box, or a plain mark when on is None."""
        self.plate(GREEN if on else WELL, x, y, size, size, 5, raised=on, border=2)
        if on:
            p = [((x + size * a) * self.s, (y + size * b) * self.s) for a, b in ((.24, .52), (.43, .72), (.78, .28))]
            pygame.draw.lines(self.screen, INK, False, p, max(2, round(size * .15 * self.s)))

    def region_bar(self):
        """Left and right change the region; the tick adds Japan-only games to the other two."""
        w, h, y = 168, 38, 20
        x = self.W - 24 - w
        self.plate(PLATE, x, y, w, h, h / 2)
        self.text(self.region or "", x + w / 2, y + 8, 17, INK, True, align="center")
        for side, step in ((-1, -1), (1, 1)):
            cx, cy = x + w / 2 + side * (w / 2 - 20), y + h / 2
            self.poly([((cx + side * 7) * self.s, cy * self.s), ((cx - side * 5) * self.s, (cy - 8) * self.s),
                       ((cx - side * 5) * self.s, (cy + 8) * self.s)], YELLOW)
            half = self.box(x if side < 0 else x + w / 2, y, w / 2, h)
            self.buttons.append((half, lambda step=step: self.set_region(step)))
        if self.region != "Japan":
            label = "Japan exclusives"
            tw = self.width(label, 14, True)
            cap = self.width("SELECT", 11, True) + 16
            x -= tw + cap + 52
            self.keycap("SELECT", x, y + h / 2)
            self.tick(x + cap + 8, y + 9, self.extras)
            self.text(label, x + cap + 34, y + 10, 14, INK, True)
            self.buttons.append((self.box(x, y, tw + cap + 40, h), self.toggle_extras))

    # ---- cartridges
    def picture(self, file, w, h):
        """One of the player's own cartridge pictures, scaled to fit w x h. None if unreadable."""
        key = ("picture", file, round(w), round(h))
        if key not in self.plates:
            try:
                img = pygame.image.load(file).convert_alpha()
            except (pygame.error, OSError) as e:
                tpak.log(f"picture {file}: {e}")
                self.plates[key] = None
                return None
            iw, ih = img.get_size()
            corners = [img.get_at(p) for p in ((0, 0), (iw - 1, 0), (0, ih - 1), (iw - 1, ih - 1))]
            solid = all(c.a > 250 for c in corners)
            if solid and all(min(c[:3]) > 235 for c in corners):   # a white backdrop: cut it away
                pale = pygame.mask.from_threshold(img, (255, 255, 255), (26, 26, 26, 255))
                for p in ((0, 0), (iw - 1, 0), (0, ih - 1), (iw - 1, ih - 1)):
                    if pale.get_at(p):
                        back = pale.connected_component(p)
                        back.to_surface(img, setcolor=(0, 0, 0, 0), unsetcolor=None)
                        pale.erase(back, (0, 0))
            box = img.get_bounding_rect()
            if box.w and box.h:
                img = img.subsurface(box)
                iw, ih = box.size
            bw, bh = max(1, round(w * self.s)), max(1, round(h * self.s))
            k = min(bw / iw, bh / ih)
            img = pygame.transform.smoothscale(img, (max(1, round(iw * k)), max(1, round(ih * k))))
            self.plates[key] = img
        return self.plates[key]

    def photo_cart(self, img, cx, cy, angle):
        """A flat cartridge picture with thickness: darkened copies stacked behind the turning front."""
        cos, sin = math.cos(angle), math.sin(angle)
        thin = pygame.transform.smoothscale(img, (max(1, round(img.get_width() * cos)), img.get_height()))
        side = thin.copy()
        side.fill((74, 74, 84, 255), special_flags=pygame.BLEND_RGBA_MULT)
        depth = img.get_height() * .17
        spot = lambda z: thin.get_rect(center=(round(cx * self.s + z * sin), round(cy * self.s + z * .1)))
        steps = max(2, round(abs(depth * sin) / 2))
        for i in range(steps):
            self.screen.blit(side, spot(depth * (i / steps - .5)))
        self.screen.blit(thin, spot(depth / 2))

    # ---- stand-ins for games without a picture: blank plastic, the game's name and nothing else
    def shell_color(self, kind, gb):
        """(plastic, label, see-through). Pokemon cartridges get the color in their name."""
        if kind == "n64":
            return (134, 134, 142), (52, 84, 190), False
        key = gb["key"] if gb else ""
        if "pokemon" in key or key.startswith("pm ") or "pocket monsters" in key:
            for words, plastic, label, clear in POKEMON_SHELLS:
                if re.search(words, key):
                    return plastic, label, clear
        if gb and gb["color_only"]:
            return (150, 176, 172), (36, 130, 116), True
        if gb and gb["color"]:
            return (52, 52, 58), (120, 66, 170), False      # works on both machines
        return (158, 158, 160), (70, 110, 90), False

    def blank_cart(self, kind, name, w, h, gb=None):
        """Drawn once at three times the size, then shrunk so every edge is smooth."""
        key = ("blank", kind, name, round(w), round(h), gb["path"] if gb else "")
        if key in self.plates:
            return self.plates[key]
        plastic, label, clear = self.shell_color(kind, gb)
        W, H = round(w * self.s) * 3, round(h * self.s) * 3
        u = H / 100
        out = pygame.Surface((W, H), pygame.SRCALPHA)

        def slab(x, y, sw, sh, r, color, lift=1.0, alpha=255):
            """A moulded shape: light on the upper edge, dark on the lower. A negative lift is a recess."""
            up, down = (1.5, .55) if lift > 0 else (.5, 1.35)
            d = abs(lift) * u
            for dx, dy, c in ((-.5, -.7, shade(color, up)), (.5, .7, shade(color, down)), (0, 0, None)):
                rc = pygame.Rect(round(x + dx * d), round(y + dy * d), round(sw), round(sh))
                if c and alpha == 255:
                    pygame.draw.rect(out, c, rc, border_radius=round(r))
                    continue
                if c:                                          # see-through layers have to be blended on
                    layer = pygame.Surface(rc.size, pygame.SRCALPHA)
                    pygame.draw.rect(layer, (*c, alpha // 2), layer.get_rect(), border_radius=round(r))
                    out.blit(layer, rc)
                    continue
                ramp = pygame.Surface((3, 3))                  # soft light from the upper left
                for i in range(9):
                    ramp.set_at((i % 3, i // 3), shade(color, 1.13 - .05 * (i % 3) - .07 * (i // 3)))
                face = pygame.transform.smoothscale(ramp, rc.size).convert_alpha()
                hole = pygame.Surface(rc.size, pygame.SRCALPHA)
                pygame.draw.rect(hole, (255, 255, 255, alpha), hole.get_rect(), border_radius=round(r))
                face.blit(hole, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
                out.blit(face, rc)

        def arch(x0, x1, y0, y1, rise, r, color, lift):
            """A moulded shape with a gently arched top and rounded corners."""
            pts = []
            for n in range(41):
                t = n / 20 - 1                                 # -1 at the left end, 1 at the right
                drop = r * (1 - math.sqrt(max(0, 1 - max(0, (abs(t) * (x1 - x0) / 2 - (x1 - x0) / 2 + r) / r) ** 2)))
                pts.append(((x0 + x1) / 2 + t * (x1 - x0) / 2, y0 + rise * t * t + drop))
            q = r * .45
            pts += [(x1, y1 - q), (x1 - q * .3, y1 - q * .3), (x1 - q, y1), (x0 + q, y1), (x0 + q * .3, y1 - q * .3), (x0, y1 - q)]
            d = lift * u
            for dx, dy, c in ((-.5, -.8, shade(color, 1.5)), (.5, .8, shade(color, .52))):
                pygame.draw.polygon(out, c, [(x + dx * d, y + dy * d) for x, y in pts])
            ramp = pygame.Surface((3, 4))
            for k in range(12):
                ramp.set_at((k % 3, k // 3), shade(color, (1.2, 1.06, 1, .9)[k // 3] - .04 * (k % 3)))
            face = pygame.transform.smoothscale(ramp, (W, H)).convert_alpha()
            hole = pygame.Surface((W, H), pygame.SRCALPHA)
            pygame.draw.polygon(hole, (255, 255, 255, 255), pts)
            face.blit(hole, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
            out.blit(face, (0, 0))

        m = 1.4 * u
        if kind == "n64":
            arch(13 * u, W - 13 * u, 50 * u, 98 * u, 0, 5 * u, shade(plastic, .82), 1.2)         # the foot that goes in the console
            arch(m, W - m, 3 * u, 87 * u, 13 * u, 9 * u, plastic, 1.6)                            # one wide shell
            for side in (0, 1):
                slab(27 * u if not side else W - 28.4 * u, 13 * u, 1.4 * u, 70 * u, .7 * u, shade(plastic, .8), -.7)   # seam
                for k in range(4):                                                                # finger grips
                    slab(8 * u if not side else W - 20 * u, (44 + k * 8) * u, 12 * u, 2.4 * u, 1.2 * u, shade(plastic, .86), -.6)
            rc = pygame.Rect(round(37 * u), round(13 * u), round(W - 74 * u), round(68 * u))
        else:
            slab(m, m, W - 2 * m, H - 2 * m, 4.5 * u, plastic, 1.6, 226 if clear else 255)
            if clear:                                                                          # the board shows through
                slab(9 * u, 22 * u, W - 18 * u, 70 * u, 2 * u, (58, 112, 92), .3, 70)
                for i in range(7):
                    slab(W * .2 + i * W * .09, 88 * u, W * .05, 6 * u, .5 * u, (214, 178, 90), .3, 120)
            slab(12 * u, 6.5 * u, W - 24 * u, 14 * u, 7 * u, shade(plastic, 1.05), -1)        # smooth blank plate
            for side in (0, 1):
                for i in range(4):
                    slab(3.4 * u if not side else W - 7 * u, (30 + i * 4) * u, 3.6 * u, 1.6 * u, .7 * u, shade(plastic, .8), -.4)
            rc = pygame.Rect(round(11 * u), round(27 * u), round(W - 22 * u), round(63 * u))
        slab(rc.x - 1.8 * u, rc.y - 1.8 * u, rc.w + 3.6 * u, rc.h + 3.6 * u, 4 * u, shade(plastic, .86), -1)   # label well
        slab(rc.x, rc.y, rc.w, rc.h, 2.6 * u, label, .25)
        band = pygame.Surface(rc.size, pygame.SRCALPHA)                                       # two soft diagonal bands
        for x, k in ((.1, 26), (.5, 18)):
            pygame.draw.polygon(band, (255, 255, 255, k), [(rc.w * x, 0), (rc.w * (x + .3), 0), (rc.w * (x + .05), rc.h), (rc.w * (x - .25), rc.h)])
        out.blit(band, rc)
        # the name, as large as it fits
        path = TITLE_FONT if os.path.exists(TITLE_FONT) else None
        words = name.replace(" - ", " ").split()
        for px in range(round(24 * u), round(5 * u), -max(1, round(u))):
            font = pygame.font.Font(path, px)
            lines, line = [], ""
            for word in words:
                trial = f"{line} {word}".strip()
                if line and font.size(trial)[0] > rc.w * .88:
                    lines.append(line)
                    line = word
                else:
                    line = trial
            lines.append(line)
            if max(font.size(x)[0] for x in lines) <= rc.w * .88 and len(lines) * px * 1.12 <= rc.h * .84:
                break
        y = rc.centery - len(lines) * px * 1.12 / 2
        for line in lines:
            x = rc.centerx - font.size(line)[0] / 2
            out.blit(font.render(line, True, shade(label, .3)), (x + px * .07, y + px * .08))
            out.blit(font.render(line, True, INK), (x, y))
            y += px * 1.12
        self.plates[key] = pygame.transform.smoothscale(out, (W // 3, H // 3))
        return self.plates[key]

    def poly(self, pts, color):
        pts = [(round(x), round(y)) for x, y in pts]
        pygame.gfxdraw.filled_polygon(self.screen, pts, color)
        pygame.gfxdraw.aapolygon(self.screen, pts, color)

    def cart(self, kind, name, x, y, w, h, angle, art=None, gb=None):
        """The player's own picture of the cartridge, or a blank stand-in, turning slowly."""
        img = self.picture(art, w, h) if art else None
        if not img:
            ratio = 1.5 if kind == "n64" else .88
            img = self.blank_cart(kind, name, min(w, h * ratio), min(h, w / ratio), gb)
        self.photo_cart(img, x + w / 2, y + h / 2, angle)

    def spark(self, x, y, r, turn, color):
        """A spinning gem: progress travelling between the two cartridges."""
        s, c = self.s, math.cos(turn)
        top, bottom, left, right, mid = (x * s, (y - r) * s), (x * s, (y + r) * s), ((x - r) * s, y * s), ((x + r) * s, y * s), ((x + r * c * .8) * s, y * s)
        for a, b, k in ((top, left, 1.4), (top, right, 1.1), (bottom, left, .9), (bottom, right, .62)):
            self.poly([a, b, mid], shade(color, k))

    def draw_stage(self):
        """The moving part of the main screen."""
        x, y, w, h, n64, gb, gb_info, n64_art, gb_art = self.stage
        t = time.time() - self.born
        ch = min(h - 26, (w - 78) / 2.38)       # both keep their proportions on a narrow screen
        gw, nw = ch * .88, ch * 1.5
        gap = max(34, min(110, w - nw - gw - 44))
        nx = x + (w - nw - gw - gap) / 2
        gx, mid = nx + nw + gap, y + h / 2
        top = mid - ch / 2
        bob = math.sin(t * 1.7) * 3
        if gb:
            for i in range(3):
                p = (t * .35 + i / 3) % 1
                self.spark(nx + nw - 6 + (gap + 12) * p, mid - 11, 7, t * 5 + i, YELLOW)
                self.spark(gx + 6 - (gap + 12) * p, mid + 11, 7, t * 5 + i, MINT)
        self.cart("n64", n64, nx, top + bob, nw, ch, math.sin(t * .9) * .42, n64_art)
        if gb:
            self.cart("gb", gb, gx, top - bob, gw, ch, math.sin(t * .9 + 1) * .42, gb_art, gb_info)
        else:
            self.plate(WELL, gx, top, gw, ch, 10, raised=False)
            self.text("Empty", gx + gw / 2, mid - 12, 19, MUTED, True, align="center")

    def animate(self):
        """Repaint only the cartridges, so this stays light on small boards."""
        if self.still and self.stage and not (self.busy or self.dialog or self.inside()):
            rc = self.still[1]
            self.screen.blit(self.still[0], rc)
            self.screen.set_clip(rc)
            self.draw_stage()
            self.screen.set_clip(None)
            pygame.display.update(rc)

    def rows(self, items, sel, top, x, y, w, h, draw, on_click):
        rh = 56
        n = max(1, int(h // rh))
        top = max(0, min(top, sel if sel >= 0 else top, max(0, len(items) - n)))
        if sel >= top + n:
            top = sel - n + 1
        for row, i in enumerate(range(top, min(len(items), top + n))):
            ry = y + row * rh
            if i == sel:
                rc = self.plate(BLUE, x, ry, w, rh - 5, 13, edge=YELLOW, border=4)
            else:
                rc = self.plate(PANEL, x, ry, w, rh - 5, 13)
            draw(items[i], x + 18, ry, w - 34)
            self.buttons.append((rc, lambda i=i: on_click(i)))
        if len(items) > n:
            bar = n * rh - 5
            self.plate(WELL, x + w + 4, y, 10, bar, 5, raised=False, border=2)
            size = max(26, bar * n / len(items))
            self.plate(YELLOW, x + w + 4, y + (bar - size) * top / max(1, len(items) - n), 10, size, 5, border=2)
        return top

    def draw(self):
        self.buttons, self.stage, self.still = [], None, None
        self.screen.blit(self.backdrop, (0, 0))
        if self.naming:
            self.logo(self.naming["title"], 22, 10, 38 if self.W > 800 else 32)
            self.draw_writer(self.naming["ask"], self.naming["empty"])
        elif self.game_on and len(self.pages) <= self.game_on.get("menu", len(self.pages)):
            self.draw_game(time.time())
        elif self.pages:
            self.draw_page()
        elif self.only:
            pass
        elif self.mover:
            self.draw_mover()
        elif self.picker:
            self.draw_picker()
        elif self.real:
            self.draw_real()
        elif self.guide:
            self.draw_guide()
        elif self.report:
            self.draw_report()
        else:
            self.draw_home()
        if self.toast:  # takes the place of the hints for a moment
            self.plate(GREEN, 16, self.H - 52, self.W - 32, 42, 14, edge=INK)
            self.text(self.fit(self.toast, 17, self.W - 70, True), self.W / 2, self.H - 42, 17, INK, True, align="center")
        if self.busy or self.dialog:
            veil = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
            veil.fill((10, 6, 34, 176))
            self.screen.blit(veil, (0, 0))
            self.buttons = []
        if self.busy:
            w = self.width(self.busy, 24, True) + 70
            self.plate(PLATE, (self.W - w) / 2, self.H / 2 - 38, w, 76, 20, edge=YELLOW, border=4)
            self.text(self.busy, self.W / 2, self.H / 2 - 17, 24, INK, True, align="center")
            if self.cancel:
                self.face(self.W / 2 - 52, self.H / 2 + 62, "s")
                self.text("Esc  Stop", self.W / 2 - 32, self.H / 2 + 52, 15, INK)
        elif self.dialog:
            self.draw_dialog()
        pygame.display.flip()

    def draw_home(self):
        self.logo("TPak2Game", 22, 10, 38 if self.W > 800 else 32)
        if self.kid:
            self.plate(PLATE, self.W - 148, 20, 124, 38, 19)
            self.text("Kid mode", self.W - 86, 28, 17, INK, True, align="center")
        elif self.region:
            self.region_bar()
        y = 76
        if self.restart:
            rc = self.plate(PLATE, 24, y, self.W - 48, 42, 14)
            self.text("Game Boy Cartridge isn't in Advanced Game Options yet. Press here or open Tools." if self.W > 900 else
                      "Open Tools to get the cartridge option in the game menu.", 44, y + 10, 17, INK, True, w=self.W - 90)
            self.buttons.append((rc, self.ask_restart))
            y += 50
        if not self.n64:
            if not self.busy:
                self.plate(PANEL, self.W / 2 - 310, y + 70, 620, 190, 20)
                title, text = "No Transfer Pak games found", ("Add a game such as Pokémon Stadium, Mario Golf, Mario Tennis or Perfect Dark "
                                                              "to roms/n64, then open this again. The guide lists them all.")
                if self.library:
                    title = f"No games from {self.region}"
                    text = "You have Transfer Pak games from another region. " + ("Ask a grown-up to change the region." if self.kid else "Press left or right to change the region.")
                self.text(title, self.W / 2, y + 98, 25, YELLOW, True, align="center")
                self.para(text, self.W / 2 - 260, y + 148, 520, 16, INK, "center")
            self.hints(([] if self.kid else [("START", "G", "Guide", "guide")]) + [("w", "A", "Tools", "alt"), ("s", "Esc", "Close", "back")])
            return
        lw = (self.W - 48) * .4
        links = self.state["links"]

        def row(g, x, y, w):
            link = links.get(g["path"])
            self.text(g["name"], x, y + 7, 17, INK, True, w=w)
            if link:
                carts = list(tpak.carts_in(link).values())
                more = len(carts) - 1
                sub, color = tpak.label(carts[0]["gb"]) + (f" + {more} more" if more else ""), MINT
            elif g["readable"] and not g["rule"]:
                sub, color = "Version not supported", ORANGE
            else:
                sub, color = ("Empty, zipped" if g["archive"] else "Empty"), MUTED
            self.text(sub, x, y + 29, 12, color, w=w)

        self.top = self.rows(self.n64, self.sel, self.top, 24, y, lw, self.H - y - 58, row, self.click_game)
        self.draw_detail(24 + lw + 22, y, self.W - lw - 70, self.H - y - 63)
        g = self.game()
        hints = [("e", "Enter", "Choose", "ok")]
        if g["path"] in links:
            hints.append(("n", "Del", "Eject", "eject"))
        hints += [("w", "A", "Tools", "alt")] + ([] if self.kid else [("START", "G", "Guide", "guide")])
        self.hints(hints + [("s", "Esc", "Close", "back")])

    def draw_mover(self):
        m = self.mover
        self.logo("Move Pokémon", 22, 10, 38 if self.W > 800 else 32)
        w = (self.W - 48 - 40) / 2
        for i in (0, 1):
            x, on = 24 + i * (w + 26), i == m["side"]
            side, game, mons = self.mover_side(i)
            rc = self.plate(PLATE if on else PANEL, x, 72, w, 62, 16, edge=YELLOW if on else None, border=4 if on else 3)
            self.buttons.append((rc, lambda i=i: m.update(side=i)))
            self.text(game["name"], x + 18, 79, 18, INK, True, w=w - 36)
            room = 6 if side["place"] == "Party" else 20
            self.text(f"{side['place']}: {len(mons)} of {room}", x + 18, 106, 14, YELLOW, w=w - 36)
            if not mons:
                self.text("Empty", x + w / 2, 170, 19, MUTED, True, align="center")

            def row(mon, x, y, w):
                self.text(mon.name, x, y + 7, 17, INK, True, w=w - 60)
                self.text(f"Lv {mon.level}" if not mon.egg else "", x + w, y + 9, 14, YELLOW, True, align="right")
                self.text("" if mon.egg else f"{mon.kind}, from {pokesave.decode(mon.trainer)}", x, y + 29, 12, MUTED, w=w)

            def click(n, i=i, side=side):
                if m["side"] == i and side["sel"] == n:
                    self.ask_move()
                else:
                    m["side"] = i
                    side["sel"] = n

            side["top"] = self.rows(mons, side["sel"] if on else -1, side["top"], x, 142, w - 12, self.H - 200, row, click)
        self.hints([("e", "Enter", "Move", "ok"), ("n", "P", "Other game", "eject"), ("L1", "PgUp", "", "pgup"), ("R1", "PgDn", "Next box", "pgdn"),
                    ("s", "Esc", "Back", "back")])

    def draw_detail(self, x, y, w, h):
        g = self.game()
        link = self.state["links"].get(g["path"])
        self.plate(PANEL, x, y, w, h, 20)
        sh = max(110, min(214, h - 212, (w - 80) / 1.98 + 26))
        shown = next(iter(tpak.carts_in(link).values()))["gb"] if link else None
        gb = next((b for b in self.gb if b["path"] == shown), None)
        self.stage = (x + 10, y + 12, w - 20, sh, g["name"], tpak.label(shown) if link else None, gb,
                      tpak.find_art(self.art, g["path"]), tpak.find_art(self.art, shown) if link else None)
        rc = self.box(x + 10, y + 12, w - 20, sh)
        self.still = (self.screen.subsurface(rc).copy(), rc)
        self.draw_stage()
        tx, tw, ty = x + 24, w - 48, y + sh + 20
        if link:
            try:
                ok, line = tpak.status(g["path"], link)
            except OSError:
                ok, line = False, "The save could not be read."
            if self.kid:                                       # restarting isn't theirs to do
                line = re.sub(r"(?<=[.]) [^.]*[Rr]estart the (?:game )?menu[^.]*[.]", "", line)
            ty = self.para(line, tx, ty, tw, 19, MINT if ok else ORANGE, bold=True) + 5
            save = Path(link["save"])
            if link["ram"] and save.exists() and not link.get("players"):
                when = self.when(save.stat().st_mtime).replace("Today", "today").replace("Yesterday", "yesterday")
                about = tpak.save_line(link["gb"], link["system"], save)
                ty = self.para(f"{about}. Saved {when}" if about else f"Last changed {when}", tx, ty, tw, 13)
            several = self.several(g)
            if link.get("players") and h < 420:                # a small screen: all on one line
                ty = self.para("Players: " + ", ".join(tpak.copy_name(c["gb"]) or tpak.short_name(c["gb"]) for c in tpak.carts_in(link).values()), tx, ty, tw, 14, INK, bold=True)
            for player, cart in tpak.carts_in(link).items() if link.get("players") and h >= 420 else ():
                ty = self.para(f"Player {player}: {tpak.label(cart['gb'])}", tx, ty, tw, 14, INK, bold=True)
            tower = g["rule"] in ("gen1", "gen12")             # both Stadiums have it, except Japan's very first one
            if tower and ty < y + h - 92:
                how = tpak.tower(g["path"])
                ty = self.para({"on": "GB Tower works too: choose it inside Stadium.",
                                "restart": "GB Tower works too, once you've closed this app.",
                                "off": "GB Tower is turned off in Advanced Game Options.",
                                "hardcore": "Off while hardcore achievements are on, because those need RetroArch.",
                                "no": "Don't use GB Tower: this device can't run it. Play from the Game Boy menu."}[how], tx, ty, tw, 13,
                               INK if how in ("on", "restart") else ORANGE)
            n = len(tpak.loaded_carts(link))
            if n > 1 and not self.kid and ty < y + h - 92:
                ty = self.para(f"{n} cartridges loaded. " + ("To swap them in Advanced Game Options, restart the game menu first."
                               if self.restart else "Swap them in this game's Advanced Game Options."), tx, ty, tw, 13, INK)
            if several and not link.get("players") and ty < y + h - 92:
                ty = self.para("Up to 4 players: open Change cartridge, then press left or right.", tx, ty, tw, 13, INK)
            if not tower and not link.get("players") and ty < y + h - 112:
                self.para("Play either game from its usual menu. The cartridge is in player 1's controller.", tx, ty + 2, tw, 13)
        elif g["readable"] and not g["rule"]:
            self.para("The N64 emulator doesn't recognise this version, so its Transfer Pak won't switch on.", tx, ty, tw, 15, ORANGE)
        else:
            self.para("Choose a Game Boy game to put in this game's Transfer Pak. Both will use the same save.", tx, ty, tw, 15, INK)
        by, bw = y + h - 60, (tw - 12) / 2
        if link:
            self.button("Change cartridge" if bw > 180 else "Change", tx, by, bw, 46, self.choose)
            self.button("Eject", tx + 12 + bw, by, bw, 46, self.eject, RED)
        else:
            self.button("Choose cartridge", tx, by, tw, 46, self.choose)

    def draw_picker(self):
        p = self.picker
        g = p["game"]
        self.logo(f'Cartridge for {g["name"]}', 22, 8, 31, self.W - 60)
        sub = p["note"] if self.gb else "No games found in roms/gb or roms/gbc"
        self.text(sub, 28, 60, 15, INK, w=self.W - 56)

        link = self.state["links"].get(g["path"])

        def row(x, px, y, w):
            if x is REAL:
                self.text("Real cartridge", px, y + 7, 17, YELLOW, True, w=w)
                self.text("Experimental. Play from your own cartridge. Needs a raphnet adapter." if self.kid else
                          "Experimental. Read it, write to it or play live. Needs a raphnet adapter.", px, y + 29, 12, INK, w=w)
                return
            if x is NONE:
                now = tpak.carts_in(link).get(p["player"])
                self.text("No cartridge", px, y + 7, 17, YELLOW, True, w=w)
                self.text(f"Take out {tpak.label(now['gb'])}" if now else "Empty now", px, y + 29, 12, INK if now else MUTED, w=w)
                return
            if link:
                self.tick(px, y + 14, x["path"] in link.get("loaded", ()), 23)
                px, w = px + 38, w - 38
            tag = "Game Boy Color" if x["system"] == "gbc" else "Game Boy"
            tw = self.width(tag, 13, True) + 24
            self.plate((112, 62, 190) if x["system"] == "gbc" else (120, 122, 134), px + w - tw, y + 12, tw, 27, 13, border=2)
            self.text(tag, px + w - tw / 2, y + 17, 13, INK, True, align="center")
            self.text(x["name"], px, y + 7, 17, INK, True, w=w - tw - 20)
            owner = next((n for n, c in tpak.carts_in(link).items() if c["gb"] == x["path"]), None) if link else None
            if owner:
                about = tpak.save_line(x["path"], x["system"])
                sub, color = ("In the pak now" if owner == p["player"] and not p["several"] else f"In player {owner}'s pak") + (f". {about}" if about else ""), YELLOW
            elif not tpak.fits(g["pairs"], x):
                sub, color = "Not made for this N64 game", ORANGE
            elif not tpak.same_region(g["region"], x):
                sub, color = "Different region: probably won't be accepted", ORANGE
            elif x["ram"] == 0:
                sub, color = "No save on this cartridge", MUTED
            elif tpak.save_file(x["path"], x["system"]).exists():
                sub, color = tpak.save_line(x["path"], x["system"]) or "Has a save", MINT
            else:
                sub, color = "No save yet", MUTED
            self.text(sub, px, y + 29, 12, color, w=w - tw - 20)

        y = 90
        if p["several"]:
            y, w = 146, (self.W - 48 - 24) / 4
            for n in (1, 2, 3, 4):
                on, cart, x = n == p["player"], tpak.carts_in(link).get(n), 24 + (n - 1) * (w + 8)
                rc = self.plate(PLATE if on else PANEL, x, 86, w, 52, 14, edge=YELLOW if on else None, border=4 if on else 3)
                self.text(f"Player {n}", x + w / 2, 92, 16, INK, True, align="center")
                self.text(self.fit((tpak.copy_name(cart["gb"]) or tpak.short_name(cart["gb"])) if cart and self.W < 900 else tpak.short_name(cart["gb"]) if cart else "Empty", 12, w - 20), x + w / 2, 115, 12, MINT if cart else MUTED, align="center")
                self.buttons.append((rc, lambda n=n: self.show_player(n)))
        p["top"] = self.rows(p["items"], p["sel"], p["top"], 24, y, self.W - 64, self.H - y - 58, row, self.click_pick)
        x = p["items"][p["sel"]] if p["items"] else None
        real, none = x is REAL, x is NONE
        hints = [("e", "Enter", "Open" if real else "Take out" if none else "Plug in", "ok")]
        now = self.cart_of(p["player"])
        if now and not none:
            hints.append(("n", "Del", f"Take out player {p['player']}'s" if p["several"] and self.W > 900 else "Take out", "eject"))
        if not self.kid and link and x and not real and not none and x["path"] not in [c["gb"] for c in tpak.carts_in(link).values()]:
            hints.append(("SELECT", "J", "Unload" if x["path"] in link.get("loaded", ()) else "Load", "japan"))
        if not self.kid and (x and not (real or none) or p["several"] or self.unlisted()):
            hints.append(("START", "G", "More", "guide"))
        if not [i for i in p["items"] if i not in (REAL, NONE)]:                               # nothing fits: say what would
            works = self.works_with(g)
            self.plate(PANEL, 24, 160, self.W - 48, 150, 18)
            self.text("You don't have a Game Boy game for this one", 46, 176, 21, YELLOW, True, w=self.W - 92)
            self.para(f"It works with: {', '.join(works)}." if works else "The guide lists which games go together.", 46, 212, self.W - 92, 16, INK)
            self.text("Add it to roms/gb or roms/gbc, then open this app again.", 46, 276, 13, MUTED, w=self.W - 92)
        self.hints(hints + [("s", "Esc", "Back", "back")])

    def works_with(self, g):
        """Names of the Game Boy games that go with an N64 game."""
        rows = guide.JAPAN + guide.EXCLUSIVE + guide.WEST if g["region"] == "Japan" else guide.WEST + guide.EXCLUSIVE
        return next(([name for name, _ in carts] for rule, _, carts, _ in rows if rule == g["pairs"]), [])

    def draw_real(self):
        p, info = self.real, self.real["info"]
        self.logo("Real Cartridge", 22, 10, 38 if self.W > 800 else 32)
        y, lw = 76, (self.W - 48) * .4

        def row(item, x, y, w):
            self.text(item[0], x, y + 7, 17, INK, True, w=w)
            self.text(item[1], x, y + 29, 12, MUTED, w=w)

        def click(i):
            if i == p["sel"]:
                p["items"][i][2]()
            else:
                p["sel"] = i

        p["top"] = self.rows(p["items"], p["sel"], p["top"], 24, y, lw, self.H - y - 58, row, click)
        x, w, h = 24 + lw + 22, self.W - lw - 70, self.H - y - 63
        self.plate(PANEL, x, y, w, h, 20)
        tx, tw = x + 22, w - 44
        if info:
            rom = info["rom"]
            ty = self.para(info["title"], tx, y + 18, tw, 25, YELLOW, bold=True) + 4
            ty = self.para(f"This is your {tpak.nice(rom[0])}." if rom else "This computer doesn't have this game yet." + (" Ask a grown-up to copy it first." if self.kid else ""), tx, ty, tw, 17,
                           MINT if rom else ORANGE, bold=True) + 8
            if not info["ram"]:
                ty = self.para("This cartridge doesn't keep a save, so there is nothing to copy.", tx, ty, tw, 15, INK) + 8
            ty = self.para("The controller stops working while the cartridge is being read or written. That's normal.", tx, ty, tw, 14, INK) + 8
            if info["ram"]:
                ty = self.para("Experimental: this hasn't been tried with a real cartridge yet. Start with one whose save you can afford to lose.", tx, ty, tw, 14, ORANGE) + 8
            firmware = f", firmware {info['firmware']}" if info["firmware"] else ""
            self.para(info["adapter"] + firmware, tx, ty, tw, 12)
        elif p["problem"]:
            ty = self.para(p["problem"], tx, y + 18, tw, 19, ORANGE, bold=True) + 8
            ty = self.para("You need one of these adapters, an N64 controller and a Transfer Pak:", tx, ty, tw, 14, INK) + 6
            for name in realpak.ADAPTERS:
                self.plate(YELLOW, tx + 2, ty + 5, 9, 9, 4, border=1)
                ty = self.para(name, tx + 22, ty, tw - 22, 15, INK, bold=True) + 5
            ty = self.para(realpak.SHOP, tx, ty + 7, tw, 22, YELLOW, bold=True) + 4
            self.para("Older raphnet models and other brands can't reach the pak.", tx, ty, tw, 13)
        self.hints([("e", "Enter", "Choose", "ok"), ("s", "Esc", "Back", "back")])

    def draw_guide(self):
        p = self.guide
        self.logo("Game Guide", 22, 10, 38 if self.W > 800 else 32)
        self.region_bar()
        y, lw = 76, (self.W - 48) * .44

        def row(g, x, y, w):
            self.text(g["name"], x, y + 7, 17, INK, True, w=w - 26)
            self.tick(x + w - 16, y + 15, g["ready"])
            if g["ready"]:
                sub, color = "You have both games", MINT
            elif g["own"]:
                sub, color = "You need a Game Boy game", ORANGE
            elif any(have for _, have in g["carts"]):
                sub, color = "You need the N64 game", ORANGE
            else:
                sub, color = "Japan only" if g["exclusive"] and self.region != "Japan" else "Not in your library", MUTED
            self.text(sub, x, y + 29, 12, color, w=w - 26)

        p["top"] = self.rows(p["items"], p["sel"], p["top"], 24, y, lw, self.H - y - 58, row, lambda i: p.update(sel=i))
        g = p["items"][p["sel"]]
        x, w, h = 24 + lw + 26, self.W - lw - 74, self.H - y - 63
        self.plate(PANEL, x, y, w, h, 20)
        tx, tw = x + 22, w - 44
        ty = self.para(g["name"], tx, y + 16, tw, 21, YELLOW, bold=True) + 4
        ty = self.para(g["does"], tx, ty, tw, 13.5, INK) + 10
        self.text("Works with", tx, ty, 15, INK, True)
        ty += 25
        two = len(g["carts"]) > 4
        for i, (name, have) in enumerate(g["carts"]):
            col = i % 2 if two else 0
            cw = tw / 2 if two else tw
            cx, cy = tx + col * cw, ty + (i // 2 if two else i) * 28
            self.tick(cx, cy, have, 19)
            self.text(name.replace("Pocket Monsters ", "PM ").replace("Pokémon ", "") if two else name, cx + 28, cy + 1, 13.5, INK if have else MUTED, w=cw - 34)
        hints = [("e", "Enter", "Go to game", "ok")] if g["own"] else []
        hints.append(("n", "P", "Get pictures", "eject"))
        self.hints(hints + [("s", "Esc", "Back", "back")])

    def draw_dialog(self):
        d = self.dialog
        w = min(620, self.W - 50)
        body = self.wrap(d["text"], 15, w - 64)
        h = 84 + len(body) * 21.8 + 84
        x, y = (self.W - w) / 2, (self.H - h) / 2
        self.plate(PLATE, x, y, w, h, 22, edge=YELLOW, border=4)
        self.text(d["title"], x + 32, y + 24, 25, YELLOW, True, w=w - 64)
        self.para(d["text"], x + 32, y + 66, w - 64, 15, INK)
        n = len(d["options"])
        bw = (w - 64 - 14 * (n - 1)) / n

        def press(i):
            d["sel"] = i
            self.act("ok")
        for i, (label, _) in enumerate(d["options"]):
            self.button(label, x + 32 + i * (bw + 14), y + h - 70, bw, 46, lambda i=i: press(i),
                        GREEN if i == 0 else (108, 108, 128), i == d["sel"])

    # ------------------------------------------------------------- mouse helpers
    def click_game(self, i):
        self.choose() if i == self.sel else setattr(self, "sel", i)

    def click_pick(self, i):
        if i == self.picker["sel"]:
            self.pick()
        else:
            self.picker["sel"] = i

    def click(self, pos):
        self.dirty = True
        for rc, action in reversed(self.buttons):
            if rc.collidepoint(pos):
                action()
                return


class Pads:
    """Gamepads through SDL's mapping database, by position rather than letter."""
    BUTTONS = {0: "back", 1: "ok", 2: "alt", 3: "eject", 9: "l1", 10: "r1", 11: "up", 12: "down", 13: "left", 14: "right",
               4: "japan", 6: "guide"}
    PLAIN = {0: "back", 1: "ok", 2: "alt", 3: "eject", 4: "l1", 5: "r1", 6: "japan", 7: "guide"}

    def __init__(self):
        from pygame._sdl2 import controller
        self.lib, self.open = controller, {}
        controller.init()
        pygame.joystick.init()
        self.held, self.next = None, 0
        self.axes, self.maps, self.noted = {}, {}, set()

    # What Batocera calls the buttons when someone sets a pad up: by position, "b" is the bottom one
    NAMES = {"b": "back", "a": "ok", "y": "alt", "x": "eject", "pageup": "l1", "pagedown": "r1", "select": "japan", "start": "guide",
             "up": "up", "down": "down", "left": "left", "right": "right"}
    FILES = ("/tmp/es_input_players.cfg", str(tpak.USERDATA / "system/configs/emulationstation/es_input.cfg"),
             "/usr/share/emulationstation/es_input.cfg")

    @classmethod
    def batocera_map(cls, guid):
        """{("button", number) or ("hat", value): action} as this pad is set up in Batocera, or None."""
        plain = lambda text: text[:4] + "0000" + text[8:]      # newer SDL puts a checksum of the name in there
        for file in cls.FILES:
            try:
                configs = list(ET.parse(file).getroot().iter("inputConfig"))
            except (OSError, ET.ParseError):
                continue
            for config in configs:
                if plain(config.get("deviceGUID", "")) != plain(guid):
                    continue
                found = {}
                for item in config.iter("input"):
                    action, kind = cls.NAMES.get(item.get("name")), item.get("type")
                    if action and kind in ("button", "hat"):
                        found[kind, int(item.get("id" if kind == "button" else "value", -1))] = action
                if {"ok", "back"} <= set(found.values()):
                    return found
        return None

    def add(self, index):
        try:
            js = pygame.joystick.Joystick(index)
            own = self.batocera_map(js.get_guid())
            mapped = not own and self.lib.is_controller(index)
            pad = self.lib.Controller(index) if mapped else js
            self.open[js.get_instance_id()] = (pad, mapped)
            self.maps[js.get_instance_id()] = own
            if js.get_guid() not in self.noted:
                self.noted.add(js.get_guid())
                tpak.log(f"pad: {js.get_name()} {js.get_guid()}, buttons from {'Batocera' if own else 'SDL' if mapped else 'a guess'}")
        except (pygame.error, ValueError, AttributeError) as e:
            tpak.log(f"pad {index}: {e}")

    def mapped(self, e):
        return self.open.get(e.instance_id, (None, False))[1]

    def own(self, e):
        return self.maps.get(e.instance_id)

    def handle(self, e):
        if e.type == pygame.JOYDEVICEADDED:
            self.add(e.device_index)
        elif e.type == pygame.JOYDEVICEREMOVED:
            self.open.pop(e.instance_id, None)
            self.held = None
        elif e.type == pygame.JOYBUTTONDOWN and self.own(e):
            return self.press(self.own(e).get(("button", e.button)))
        elif e.type == pygame.JOYBUTTONUP and self.own(e):
            self.held = None
        elif e.type == pygame.JOYHATMOTION and self.own(e):
            x, y = e.value
            return self.press(self.own(e).get(("hat", {(0, 1): 1, (1, 0): 2, (0, -1): 4, (-1, 0): 8}.get((x, y)))))
        elif e.type == pygame.CONTROLLERBUTTONDOWN:
            return self.press(self.BUTTONS.get(e.button))
        elif e.type == pygame.CONTROLLERBUTTONUP:
            self.held = None
        elif e.type == pygame.JOYBUTTONDOWN and not self.mapped(e):
            return self.PLAIN.get(e.button)
        elif e.type == pygame.JOYHATMOTION and not self.mapped(e):
            return self.press({(0, 1): "up", (0, -1): "down", (-1, 0): "left", (1, 0): "right"}.get(e.value))
        elif e.type == pygame.JOYAXISMOTION and e.axis in (0, 1):
            old = self.axes.get((e.instance_id, e.axis), 0)
            new = 0 if abs(e.value) < .4 else old if abs(e.value) < .6 else (1 if e.value > 0 else -1)
            self.axes[e.instance_id, e.axis] = new
            if new != old:
                return self.press({(0, -1): "left", (0, 1): "right", (1, -1): "up", (1, 1): "down"}.get((e.axis, new)))
        return None

    def press(self, action):
        self.held = action if action in ("up", "down", "pgdn") else None
        self.next = time.time() + .4
        return action

    def hold(self):
        """What every pad is doing right now, in the order they were plugged in: [(actions, [x, y, x2, y2], pad)]"""
        found = []
        for number, (pad, mapped) in self.open.items():
            own, actions, axes = self.maps.get(number), set(), [0, 0, 0, 0]
            with contextlib.suppress(pygame.error):
                if mapped:
                    actions = {a for n, a in self.BUTTONS.items() if pad.get_button(n)}
                    axes = [pad.get_axis(n) / 32768 for n in range(4)]
                else:
                    buttons = {n: a for (kind, n), a in own.items() if kind == "button"} if own else self.PLAIN
                    actions = {a for n, a in buttons.items() if 0 <= n < pad.get_numbuttons() and pad.get_button(n)}
                    if pad.get_numhats():
                        x, y = pad.get_hat(0)
                        actions |= {a for a, on in (("up", y > 0), ("down", y < 0), ("left", x < 0), ("right", x > 0)) if on}
                    axes[:2] = [pad.get_axis(n) if n < pad.get_numaxes() else 0 for n in range(2)]
            found.append((actions, axes, pad))
        return found

    def repeat(self):
        if self.held and time.time() >= self.next:
            self.next = time.time() + .09
            return self.held
        return None


KEYS = {
    pygame.K_UP: "up", pygame.K_DOWN: "down", pygame.K_LEFT: "left", pygame.K_RIGHT: "right",
    pygame.K_PAGEUP: "pgup", pygame.K_PAGEDOWN: "pgdn", pygame.K_RETURN: "ok", pygame.K_KP_ENTER: "ok",
    pygame.K_SPACE: "ok", pygame.K_ESCAPE: "back", pygame.K_BACKSPACE: "back", pygame.K_DELETE: "eject",
    pygame.K_a: "alt", pygame.K_r: "restart", pygame.K_g: "guide", pygame.K_p: "eject", pygame.K_j: "japan", pygame.K_m: "move", pygame.K_b: "report",
}


GAME_KEYS = {pygame.K_UP: "up", pygame.K_DOWN: "down", pygame.K_LEFT: "left", pygame.K_RIGHT: "right", pygame.K_x: "ok", pygame.K_z: "back",
             pygame.K_RETURN: "guide", pygame.K_KP_ENTER: "guide", pygame.K_RSHIFT: "japan", pygame.K_BACKSPACE: "japan", pygame.K_TAB: "l1"}
GAME_BUTTONS = {"ok": gbplay.A, "back": gbplay.B, "japan": gbplay.SELECT, "guide": gbplay.START, "right": gbplay.RIGHT, "left": gbplay.LEFT, "up": gbplay.UP, "down": gbplay.DOWN}
DANCE = {"ok": "right", "back": "down", "alt": "left", "eject": "up"}           # the four round buttons are arrows too


def play(app, pads, events):
    """One frame of a Game Boy game with an accessory: the controllers and the keyboard to it, its picture to the screen."""
    g = app.game_on
    key, session = g["key"], g["session"]
    for e in events:
        if e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
            app.game_menu()
            return
        if key == "workboy" and e.type in (pygame.KEYDOWN, pygame.KEYUP):
            s = session.boys[0]["s"]
            s.keys[s.keys_in % 32] = e.key & 0x7FFFFFFF | (0x80000000 if e.type == pygame.KEYUP else 0)
            s.keys_in += 1
    players = pads.hold() if pads else []
    if key != "workboy":
        pressed = pygame.key.get_pressed()
        keys = {a for k, a in GAME_KEYS.items() if pressed[k]}
        players = [(players[0][0] | keys, *players[0][1:]), *players[1:]] if players else [(keys, [0, 0, 0, 0], None)]
    held, now = [], time.time()
    before, g["before"] = g.get("before", [set()] * 4), [p[0] for p in players]
    if not g.get("ready"):                                     # the button that started the game isn't for the game
        g["ready"] = not any(p[0] for p in players)
        players = [(set(), [0, 0, 0, 0], p[2]) for p in players]
    for n, (actions, (x, y, x2, y2), pad) in enumerate(players[:len(session.boys)]):
        if {"japan", "guide"} <= actions:
            app.game_menu()
            return
        if actions & {"l1", "r1"} and not (n < len(before) and before[n] & {"l1", "r1"}):
            session.boys[n]["s"].use += 1
        if key == "tilt" and not pad:                          # without a stick, the arrow keys tilt it
            x, y = ("right" in actions) - ("left" in actions), ("down" in actions) - ("up" in actions)
        elif key != "tilt":
            actions = actions | {a for a, on in (("left", x < -.5), ("right", x > .5), ("up", y < -.5), ("down", y > .5)) if on}
        if key == "pad":
            actions = {DANCE.get(a, a) for a in actions}
        held.append((sum({GAME_BUTTONS[a] for a in actions if a in GAME_BUTTONS}), x, y, x2, y2, "l1" in actions, "r1" in actions))
        if session.boys[n]["s"].rumble and pad and now - g["shake"] > .1:
            g["shake"] = now
            with contextlib.suppress(pygame.error, AttributeError):
                pad.rumble(.7, .7, 160)
    app.play_frame(held)


def main():
    only = tuple(sys.argv[2:5]) if len(sys.argv) == 5 and sys.argv[1] == "--play" else None
    pygame.display.init()
    pygame.font.init()
    pygame.display.set_caption("TPak2Game")
    size = re.fullmatch(r"(\d+)x(\d+)", os.environ.get("TPAK_WINDOW", ""))
    screen = pygame.display.set_mode(tuple(map(int, size.groups())) if size else (0, 0), 0 if size else pygame.FULLSCREEN)
    try:
        pygame.display.set_icon(pygame.image.load(os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.png")))
    except (pygame.error, OSError) as e:
        tpak.log(f"icon: {e}")
    pygame.mouse.set_visible(True)
    pygame.key.set_repeat(400, 90)
    try:
        pads = Pads()
    except (ImportError, pygame.error) as e:
        tpak.log(f"no gamepad support: {e}")
        pads = None
    app, clock = App(screen, only), pygame.time.Clock()
    signal.signal(signal.SIGTERM, lambda *_: setattr(app, "running", False))      # so that a game's save is kept
    while app.running:
        events = pygame.event.get()
        if pygame.mouse.get_visible() == app.playing():
            pygame.mouse.set_visible(not app.playing())
        if app.playing():
            for e in events:
                if e.type == pygame.QUIT:
                    app.running = False
                elif pads and e.type in (pygame.JOYDEVICEADDED, pygame.JOYDEVICEREMOVED):
                    pads.handle(e)
            play(app, pads, events)
            app.dirty = True
            clock.tick(60)
            continue
        if app.game_on:
            app.game_on["session"].tick()
        for e in events:
            if e.type == pygame.QUIT:
                app.running = False
            elif e.type == pygame.KEYDOWN and app.writing() and not app.dialog and not app.busy \
                    and e.key not in (pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT):
                app.typed(e)
            elif e.type == pygame.KEYDOWN and e.key in KEYS and (e.key != pygame.K_p or app.guide or app.mover):
                app.act(KEYS[e.key])
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                app.click(e.pos)
            elif e.type == pygame.MOUSEWHEEL:
                app.act("up" if e.y > 0 else "down")
            elif e.type in (pygame.WINDOWEXPOSED, pygame.WINDOWFOCUSGAINED):
                app.dirty = True
            elif pads and (a := pads.handle(e)):
                app.act(a)
        if pads and (a := pads.repeat()):
            app.act(a)
        if app.result:
            app.finish_job()
        if app.only:
            if not (app.busy or app.dialog or app.pages or app.naming or app.game_on):
                break                                          # back to the menu
        else:
            app.offer_update()
        if app.toast and time.time() > app.toast_until:
            app.toast, app.dirty = None, True
        if app.dirty:
            app.dirty = False
            app.draw()
        else:
            app.animate()
        clock.tick(30)
    if app.cancel:
        app.cancel.set()
    if app.game_on:
        app.game_on["session"].stop()
    if app.worker and app.worker.is_alive():                   # closed from outside: let a save finish first
        app.busy = "Finishing..."
        app.draw()
        app.worker.join()
    pygame.quit()
    if app.again:
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)])
    if not only and tpak.load_state().get("reload"):
        App.after_closing(f"python3 '{tpak.__file__}' reload")


if __name__ == "__main__":
    main()
