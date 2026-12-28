#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Writes app/pokewhere.py: one good place to get each Pokemon, per game.

    python3 tools/make_where.py FOLDER     # with clones of pret's pokered, pokeyellow, pokegold and pokecrystal in it
"""
import re
import sys
from pathlib import Path

SRC, ROOT = Path(sys.argv[1]), Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
from pokedata import NAMES  # noqa: E402

key = lambda s: re.sub(r"[^A-Z0-9]", "", s.upper().replace("♀", "F").replace("♂", "M"))
NUMBER = {key(n): i for i, n in enumerate(NAMES) if n}
GAMES = {"Red": ("pokered", "_RED", 1), "Blue": ("pokered", "_BLUE", 1), "Yellow": ("pokeyellow", "_YELLOW", 1),
         "Gold": ("pokegold", "_GOLD", 2), "Silver": ("pokegold", "_SILVER", 2), "Crystal": ("pokecrystal", "_CRYSTAL", 2)}
PLACES = {"Digletts Cave": "Diglett's Cave", "Mount Mortar": "Mt. Mortar", "Mount Moon": "Mt. Moon", "Mt Moon": "Mt. Moon", "Dragons Den": "Dragon's Den",
          "Silver Cave": "Mt. Silver", "Pokemon Mansion": "Pokémon Mansion", "Pokemon Tower": "Pokémon Tower", "Whirl Island": "Whirl Islands", "Olivine": "Olivine City",
          "Vermilion": "Vermilion City", "Cerulean": "Cerulean City"}


def lines(path, flag):
    """A source file's lines for one game: comments gone, IF DEF blocks followed."""
    on, out = [True], []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split(";")[0].strip()
        if m := re.match(r"IF (!?)DEF\((\w+)\)", line, re.I):
            on.append((m[2] == flag) != bool(m[1]))
        elif re.match(r"ELIF DEF", line, re.I):
            on[-1] = f"({flag})" in line
        elif line.upper() == "ELSE":
            on[-1] = not on[-1]
        elif line.upper() == "ENDC":
            on.pop()
        elif line and all(on):
            out.append(line)
    assert on == [True], path
    return out


def place(name):
    """ROCK_TUNNEL_B1F or RockTunnelB1F as people write it."""
    name = re.sub(r"(?<=[a-z])(?=[A-Z0-9])|(?<=[0-9])(?=[A-Z][a-z])|(?<=[a-z])(?=B\d)", "_", name).upper()
    if m := re.match(r"RUINS_OF_ALPH|WHIRL_ISLAND|DARK_CAVE", name):
        name = m[0]
    if m := re.match(r"ROUTE_(\d+)", name):
        return f"Route {m[1]}"
    name = re.split(r"_(?:B?_?\d+_?F|[NS][EW]|CENTER|NORTH|SOUTH|EAST|WEST|INSIDE|OUTSIDE|ROOM|ITEM|MOUNTAINSIDE|INNER|[A-Z_-]*CHAMBER|(?:VIOLET|BLACKTHORN)_ENTRANCE|(?:MAHOGANY|BLACKTHORN)_SIDE|PORT|DOCK|GYM)(?:_|$)", name)[0]
    name = name.replace("_", " ").title().replace(" Of ", " of ")
    return PLACES.get(name, name)


def wild(folder, flag, gen):
    """{number: [(how likely, order, words)]}"""
    out, n = {}, [0]

    def add(species, chance, words):
        n[0] += 1
        out.setdefault(NUMBER[key(species)], []).append((-round(chance, 3), n[0], words))

    def tally(slots, chances):
        got = {}
        for s, c in zip(slots, chances):
            got[s] = got.get(s, 0) + c
        return got.items()

    if gen == 1:
        odds = (.2, .2, .15, .1, .1, .1, .05, .05, .04, .01)
        used = "".join(lines(folder / "data/wild/grass_water.asm", flag))
        for file in sorted((folder / "data/wild/maps").glob("*.asm"), key=lambda p: (p.stem[:5] != "Route", int(re.sub(r"\D", "", p.stem) or 0), p.stem)):
            if file.stem + "WildMons" not in used:
                continue
            slots, water = [], False
            for line in lines(file, flag) + ["def_end"]:
                if line.startswith(("def_water", "def_end")):
                    for s, c in tally(slots, odds):
                        add(s, c * (.5 if water else 1), place(file.stem) + (", in the water" if water else ""))
                    slots, water = [], True
                elif line.startswith("def_grass"):
                    if water:
                        for s, c in tally(slots, odds):
                            add(s, c * .5, place(file.stem) + ", in the water")
                    slots, water = [], False
                elif m := re.match(r"db\s+\d+, (\w+)", line):
                    slots.append(m[1])
        groups, group, where = {}, None, {}
        for line in lines(folder / "data/wild/super_rod.asm", flag):
            if m := re.match(r"dbw (\w+),\s*(\.\w+)", line):
                where.setdefault(m[2], place(m[1]))
            elif m := re.match(r"(\.\w+):", line):
                group = m[1]
            elif group and (m := re.match(r"db\s+\d+, ([A-Z]\w+)", line)):
                groups.setdefault(group, []).append(m[1])
            elif m := re.match(r"db (\w+)((?:, *\w+, *\d+)+)", line):                # Yellow: map, then four of them
                groups[m[1]] = re.findall(r", *([A-Z]\w+), *\d+", m[2])
                where[m[1]] = place(m[1])
        assert groups
        for g, mons in groups.items():
            for s, c in tally(mons, [1 / len(mons)] * len(mons)):
                add(s, c * .4, f"{where[g]}, with a Super Rod")
        add("MAGIKARP", .45, "Any water, with an Old Rod")
        for s in ("GOLDEEN", "POLIWAG"):
            add(s, .45, "Any water, with a Good Rod")
        return out

    wet = {place(m[1]) for file in (folder / "data/wild").glob("*_water.asm") for line in lines(file, flag) if (m := re.match(r"def_\w+_wildmons (\w+)", line))}
    odds = {"grass": (.3, .3, .2, .1, .05, .04, .01), "water": (.6, .3, .1)}
    for swarm in (False, True):
        for file in sorted((folder / "data/wild").glob("swarm_*.asm" if swarm else "*_*.asm")):
            m = re.fullmatch(r"(johto|kanto|swarm)_(grass|water)", file.stem)
            if not m or (m[1] == "swarm") != swarm:
                continue
            kind, slots, where = m[2], [], None
            for line in lines(file, flag):
                if d := re.match(r"def_\w+_wildmons (\w+)", line):
                    where, slots = place(d[1]), []
                elif line.startswith("end_"):
                    size = len(odds[kind])
                    times = [slots[i:i + size] for i in range(0, len(slots), size)]
                    each = [dict(tally(t, odds[kind])) for t in times]
                    for s in dict.fromkeys(slots):
                        c = [t.get(s, 0) for t in each]
                        words, best = where, max(c)
                        if kind == "water":
                            words, best = where + ", in the water", best * .5
                        elif not c[1]:                                       # morning, day, night
                            words += " at night" if not c[0] else " in the morning" if not c[2] else ", not by day"
                            best *= .8
                        elif not c[0] and not c[2]:
                            words, best = words + " by day", best * .8
                        elif not c[2]:
                            words, best = words + " by day", best * .9
                        if swarm:
                            words, best = words + ", when there are swarms", .02
                        add(s, best * (.7 if m[1] == "kanto" else 1), words)
                elif d := re.match(r"db\s+\d+, (\w+)", line):
                    slots.append(d[1])
    # fishing: which map has which group
    of = {}
    johto = lambda line: not re.match(r"map Route(29|3\d|4\d),", line)          # reached first
    for line in sorted(lines(folder / "data/maps/maps.asm", flag), key=johto):
        if m := re.match(r"map (\w+),.*FISHGROUP_(\w+)$", line):
            if place(m[1]) not in wet or ", INDOOR," in line or ", GATE," in line:
                continue
            if m[1].startswith("Route") and m[2] not in of:
                of[m[2]] = place(m[1])
            else:
                of.setdefault(m[2] + "+", place(m[1]))
    times, block, body = [], None, {}
    for line in lines(folder / "data/wild/fish.asm", flag):
        if m := re.match(r"\.(\w+?)_(Old|Good|Super):", line):
            block = (block or []) if block and not body.get(block[-1]) else []
            block.append((m[1], m[2]))
        elif re.match(r"TimeFishGroups", line):
            block = None
        elif m := re.match(r"db +(\w+), +\d+, +(\w+), +\d+$", line):
            times.append((m[1], m[2]))
        elif block and (m := re.match(r"db +(\d+) percent.*?, +(?:time_group (\d+)|(\w+), +\d+)$", line)):
            for b in block:
                body.setdefault(b, []).append((int(m[1]), int(m[2]) if m[2] else m[3]))
    for (group, rod), rows in body.items():
        where = of.get(group.upper()) or of.get(group.upper() + "+")
        if not where:
            continue
        got, last = {}, 0
        for upto, s in rows:
            for x in dict.fromkeys(times[s] if isinstance(s, int) else (s,)):
                got[x] = got.get(x, 0) + (upto - last) / 100
            last = upto
        for s, c in got.items():
            words = f"{where}, with {'an' if rod == 'Old' else 'a'} {rod} Rod"
            if "SWARM" in group.upper() and "NOSWARM" not in group.upper():
                words += ", when there are swarms"
            add(s, c * {"Old": .3, "Good": .28, "Super": .2}[rod], words)
    add("MAGIKARP", .7, "Any water, with an Old Rod")
    # trees and rocks
    sets, now = {}, None
    for line in lines(folder / "data/wild/treemons.asm", flag):
        if m := re.match(r"TreeMonSet_(\w+):", line):
            now = m[1].upper()
        elif now and (m := re.match(r"db +(\d+), (\w+),", line)):
            sets.setdefault(now, {}).setdefault(m[2], []).append(int(m[1]) / 200)
    done = set()
    for line in lines(folder / "data/wild/treemon_maps.asm", flag):
        if m := re.match(r"treemon_map (\w+), +TREEMON_SET_(\w+)", line):
            if m[2] in sets and (m[2] not in done):
                done.add(m[2])
                for s, c in sets[m[2]].items():
                    add(s, sum(c) * .3, f"{place(m[1])}, {'breaking rocks' if m[2] == 'ROCK' else 'headbutting trees'}")
    for line in lines(folder / "data/wild/bug_contest_mons.asm", flag):
        if m := re.match(r"db +(\d+), (\w+),", line):
            add(m[2], int(m[1]) / 100 * .3, "Bug-Catching Contest")
    return out


KANTO = {"ARTICUNO": "Seafoam Islands", "ZAPDOS": "Power Plant", "MOLTRES": "Victory Road", "MEWTWO": "Cerulean Cave", "SNORLAX": "Asleep on Routes 12 and 16",
         "LAPRAS": "Gift in Silph Co.", "EEVEE": "Gift in Celadon Mansion", "HITMONLEE": "Fighting Dojo, one of two", "HITMONCHAN": "Fighting Dojo, one of two",
         "OMANYTE": "Fossil from Mt. Moon, one of two", "KABUTO": "Fossil from Mt. Moon, one of two", "AERODACTYL": "Fossil from the Pewter Museum",
         "BULBASAUR": "Starter, one of three", "CHARMANDER": "Starter, one of three", "SQUIRTLE": "Starter, one of three"}
JOHTO = {"CHIKORITA": "Starter, one of three", "CYNDAQUIL": "Starter, one of three", "TOTODILE": "Starter, one of three", "TOGEPI": "Egg from Elm's aide in Violet City",
         "EEVEE": "Gift from Bill in Goldenrod City", "TYROGUE": "Gift in Mt. Mortar", "SUDOWOODO": "Blocks Route 36", "SNORLAX": "Asleep in Vermilion City",
         "LAPRAS": "Union Cave on Fridays", "HO_OH": "Tin Tower", "LUGIA": "Whirl Islands", "RAIKOU": "Roams Johto", "ENTEI": "Roams Johto", "SUICUNE": "Roams Johto",
         "UNOWN": "Ruins of Alph", "SHUCKLE": "Lent in Cianwood City"}
GIFTS = {"Red": KANTO, "Blue": KANTO,
         "Yellow": {**KANTO, "PIKACHU": "Your first Pokémon", "BULBASAUR": "Gift in Cerulean City", "CHARMANDER": "Gift on Route 24", "SQUIRTLE": "Gift in Vermilion City"},
         "Gold": JOHTO, "Silver": JOHTO, "Crystal": {**JOHTO, "SUICUNE": "Tin Tower", "DRATINI": "Gift in the Dragon's Den"}}
PRIZES = "Prize at the {} Game Corner"


def prizes(folder, flag, gen):
    if gen == 1:
        text = lines(folder / "data/events/prizes.asm", flag)
        got, inside = [], False
        for line in text:
            if line.endswith(":"):
                inside = re.match(r"PrizeMenuMon\dEntries", line)
            elif inside and (m := re.match(r"db ([A-Z]\w+)$", line)):
                got.append((m[1], PRIZES.format("Celadon")))
        return got
    return [(m[1], PRIZES.format(city)) for city, file in (("Goldenrod", "GoldenrodGameCorner"), ("Celadon", "CeladonGameCornerPrizeRoom"))
            for line in lines(folder / f"maps/{file}.asm", flag) if (m := re.match(r"givepoke (\w+)", line))]


def trades(folder, flag, gen):
    raw = (folder / f"data/events/{'trades' if gen == 1 else 'npc_trades'}.asm").read_text(encoding="utf-8")
    for line in raw.splitlines():
        if (m := re.search(r"npctrade (?:TRADE_DIALOG\w+, +)?(\w+), +(\w+),", line)) and "unused" not in line:
            yield m[2], f"Someone trades it for {NAMES[NUMBER[key(m[1])]].title()}".replace("♀", " F").replace("♂", " M")


def evolutions(folder, flag, gen):
    """{number: (from, how)}"""
    out, now = {}, None
    order = {re.sub(r"\W", "", n.replace("♀", "F").replace("♂", "M")).upper(): i for i, n in enumerate(NAMES) if n}
    item = lambda s: s.replace("_", " ").title().replace("Kings Rock", "King's Rock").replace("Up Grade", "Up-Grade")
    for line in lines(folder / f"data/pokemon/evos_{'moves' if gen == 1 else 'attacks'}.asm", flag):
        if m := re.match(r"(\w+?)Evos(?:Moves|Attacks):", line):
            now = order.get(m[1].upper().replace("NIDORANM", "NIDORANM"))
        elif now and (m := re.match(r"db EVOLVE_(\w+), +(.*), +(\w+)$", line)):
            a = m[2].split(",")[0].strip()
            how = {"LEVEL": f"at level {a}", "ITEM": f"with a {item(a)}", "TRADE": "by trading" + (f" with {'an' if a[0] in 'AEIOU' else 'a'} {item(a)}" if gen == 2 and a != "-1" else ""),
                   "HAPPINESS": "when happy" + {"TR_MORNDAY": " by day", "TR_NITE": " at night"}.get(a, ""), "STAT": f"at level {a}, by its stats"}[m[1]]
            out[NUMBER[key(m[3])]] = (now, how)
    return out


table = {}
for game, (repo, flag, gen) in GAMES.items():
    folder, last = SRC / repo, 151 if gen == 1 else 251
    found, evo = wild(folder, flag, gen), evolutions(folder, flag, gen)
    best = {s: min(v) for s, v in found.items()}
    out = {s: words for s, (_, _, words) in best.items()}
    rare = {s for s, (c, _, _) in best.items() if -c < .03}
    for more in (GIFTS[game].items(), prizes(folder, flag, gen), trades(folder, flag, gen)):
        for s, words in more:
            s = NUMBER[key(s)]
            if s not in out or s in rare:
                out[s] = words
                rare.discard(s)
    if game == "Yellow":
        evo.pop(26)                                                # its only Pikachu refuses the stone
    name = lambda s: NAMES[s].title().replace("♀", " F").replace("♂", " M").replace("'D", "'d")
    for s in range(1, last + 1):                                   # evolved from something this game has
        chain, x = [], s
        while x not in out and x in evo:
            chain.append(x)
            x = evo[x][0]
        if x in out:
            for y in reversed(chain):
                out[y] = f"Evolve {name(evo[y][0])} {evo[y][1]}"
        if s in rare and s in evo and evo[s][0] in out and "swarms" not in out[evo[s][0]]:
            out[s] = f"Evolve {name(evo[s][0])} {evo[s][1]}"
    if gen == 2:
        for baby, (a, how) in {evo[p][0]: (p, evo[p][1]) for p in evo}.items():   # eggs
            family = [p for p in evo if evo[p][0] == baby and p in out]
            if baby not in out and family:
                out[baby] = f"Breed {name(family[0])}"
    table[game] = [out.get(s, "") for s in range(1, last + 1)]
    print(game, "not in it:", ", ".join(name(s) for s in range(1, last + 1) if s not in out))

words = sorted({w for row in table.values() for w in row})
at = {w: i for i, w in enumerate(words)}
with open(ROOT / "app/pokewhere.py", "w", encoding="utf-8") as f:
    f.write('# SPDX-License-Identifier: GPL-2.0-or-later\n"""One good place to get each Pokemon, per game. Made by tools/make_where.py from facts in the pret research projects."""\n\n')
    f.write("PLACES = (\n" + "".join(f"    {w!r},\n" for w in words) + ")\n")
    f.write("# which of those it is for Pokemon 1, 2, 3 and so on\nWHERE = {\n")
    for game, row in table.items():
        f.write(f"    {game!r}: (\n")
        for i in range(0, len(row), 25):
            f.write("        " + " ".join(f"{at[w]}," for w in row[i:i + 25]) + "\n")
        f.write("    ),\n")
    f.write("}\n\n\ndef where(game, species):\n    \"\"\"Words for the way to get it in that game. Empty when it can't be had there.\"\"\"\n"
            "    row = WHERE[game]\n    return PLACES[row[species - 1]] if species <= len(row) else \"\"\n")
