# SPDX-License-Identifier: GPL-2.0-or-later
"""Every Transfer Pak pairing, for the Game Guide screen and the region filter."""

REGIONS = ("USA", "Europe", "Japan")
_RBY = (("Pokémon Red", r"\bred\b"), ("Pokémon Blue", r"\bblue\b"), ("Pokémon Yellow", r"yellow"))
_GSC = (("Pokémon Gold", r"gold|gld"), ("Pokémon Silver", r"silver|slv"), ("Pokémon Crystal", r"crystal"))
_JP1 = (("Pocket Monsters Red", r"\baka\b|\bred\b"), ("Pocket Monsters Green", r"midori|green"),
        ("Pocket Monsters Blue", r"\bao\b|\bblue\b"), ("Pocket Monsters Yellow", r"pikachu|yellow"))
_JP2 = (("Pocket Monsters Gold", r"\bkin\b|gold|gld"), ("Pocket Monsters Silver", r"\bgin\b|silver|slv"),
        ("Pocket Monsters Crystal", r"crystal"))

# (rule in tpak.GB_RULES, N64 game, Game Boy games as (name, pattern), what plugging it in does)
WEST = (
    ("gen1", "Pokémon Stadium", _RBY, "Battle with your own team, store and trade Pokémon, and win prize Pokémon to send back."),
    ("gen12", "Pokémon Stadium 2", _RBY + _GSC, "Battle and play minigames with your own team, move items, and get Mystery Gifts in Gold, Silver and Crystal."),
    ("golf", "Mario Golf", (("Mario Golf", r""),), "Play as your Game Boy story characters. The experience they earn goes back with them."),
    ("tennis", "Mario Tennis", (("Mario Tennis", r""),), "Play as your Game Boy characters and take the experience back. Also unlocks characters and courts."),
    ("pd", "Perfect Dark", (("Perfect Dark", r""),), "Unlocks four cheats straight away."),
    ("mickey", "Mickey's Speedway USA", (("Mickey's Speedway USA", r""),), "Unlocks Huey as a playable racer."),
)
# Japanese versions of games that also came out elsewhere
JAPAN = (
    ("gen1", "Pocket Monsters Stadium 2", _JP1, "Battle with your own team, and store and trade Pokémon."),
    ("gen12", "Pocket Monsters Stadium Kin Gin", _JP1 + _JP2, "Battle and play minigames with your own team, and move items."),
    ("golf", "Mario Golf 64", (("Mario Golf GB", r""),), WEST[2][3]),
    ("tennis", "Mario Tennis 64", (("Mario Tennis GB", r""),), WEST[3][3]),
)
EXCLUSIVE = (
    ("stadium0", "Pocket Monsters Stadium", _JP1, "The first Stadium, never released outside Japan. Battle with your own team."),
    ("pawa1", "Powerful Pro Yakyuu 6", (("Power Pro Kun Pocket", r""),), "Brings your Game Boy baseball players over."),
    ("pawa2", "Powerful Pro Yakyuu 2000", (("Power Pro Kun Pocket 2", r"pocket 2|2"),), "Brings your Game Boy baseball players over."),
    ("choro", "Choro Q 64 2", (("Choro Q Hyper Customable GB", r""),), "Raises your car's top speed."),
    ("nushi2", "Nushi Tsuri 64", (("Umi no Nushi Tsuri 2", r"umi"),), "Brings your fishing notebook over and adds sea fish."),
    ("nushi4", "Nushi Tsuri 64: Shiokaze ni Notte", (("Kawa no Nushi Tsuri 4", r"kawa"),), "Brings your fishing notebook over."),
    ("puyo", "Puyo Puyo~n Party", (("Pocket Puyo Puyo Sun", r""),), "Unlocks gallery pictures."),
    ("robopon", "Robot Ponkottsu 64", (("Robot Ponkottsu, any version", r""),), "Trade and battle with your Robopon, and get food items."),
    ("bdaman", "Super B-Daman: Battle Phoenix 64", (("Super B-Daman: Fighting Phoenix", r""),), "Brings items over."),
    ("srt", "Super Robot Taisen 64", (("Super Robot Taisen: Link Battler", r""),), "Shares character experience and unlocks units in both games."),
    ("beast", "Beast Wars Metals 64", (("Kettou Transformers Beast Wars", r""),), "Changes your starting health and energy, and can unlock Megatron X."),
    ("any", "PD Ultraman Battle Collection 64", (("Any Game Boy game", r""),), "Each cartridge unlocks different characters."),
)
EXCLUSIVE_RULES = {row[0] for row in EXCLUSIVE} | {"camera", "densha"}


def entries(region, japan_extras):
    """[(row, region the cartridges must be from, exclusive)]"""
    if region == "Japan":
        return [(r, "Japan", False) for r in JAPAN] + [(r, "Japan", True) for r in EXCLUSIVE]
    return [(r, region, False) for r in WEST] + ([(r, "Japan", True) for r in EXCLUSIVE] if japan_extras else [])
