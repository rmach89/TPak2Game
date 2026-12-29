#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""What's different on HippOS (https://github.com/hippos-linux/hippos-linux).

HippOS has Batocera's game menu on a system of its own. Its emulators live in /opt/emulators, and it doesn't wait for scripts
before a game. So there the app adds itself to the menu's start command for N64 and Game Boy games (see launch in tpak.py).
Nothing of HippOS itself is changed. Run as a program, this is HippOS's own launcher with one emulator more: Mupen64Plus as
the app sets it up, for several players, the Bio Sensor and direct controllers.
"""
import configparser
import contextlib
import os
import re
import shutil
import sys
from pathlib import Path

LIB = Path(os.environ.get("TPAK_HIPPOS", "/usr/lib/hippos"))
ON = (LIB / "emulatorlauncher_impl.py").is_file()
NAME = "HippOS" if ON else "Batocera"
EMULATORS = Path(os.environ.get("TPAK_EMULATORS", "/opt/emulators"))
MUPEN = EMULATORS / "mupen64plus"
SETTINGS = Path(os.environ.get("TPAK_RUN", "/tmp/tpak2game") + "-hippos")
LINK_OPTIONS = {"tgbdual_gblink_enable": "enabled", "tgbdual_single_screen_mp": "both players", "tgbdual_screen_placement": "left-right",
                "tgbdual_audio_output": "Game Boy #1", "tgbdual_switch_screens": "normal"}
NOT_POSSIBLE = 97                                              # this program's exit code when HippOS's launcher can't be used


def core_file(name):
    """Where a RetroArch core is, or None."""
    for folder in (EMULATORS / "retroarch" / "cores", *sorted(EMULATORS.glob("*/cores")), *map(Path, (
            "/usr/lib/x86_64-linux-gnu/libretro", "/usr/lib/aarch64-linux-gnu/libretro", "/usr/lib/libretro"))):
        if (folder / f"{name}_libretro.so").exists():
            return folder / f"{name}_libretro.so"
    return None


def real_place(path, mounts="/proc/mounts"):
    """HippOS shows the games of all drives in one folder, but opens a game from the drive it's on. This is that path."""
    path = Path(path)
    with contextlib.suppress(OSError):
        for line in Path(mounts).read_text().splitlines():
            source, folder, kind = [re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), part) for part in line.split()[:3]]
            if kind == "fuse.mergerfs" and Path(folder) in path.parents:
                for drive in source.split(":"):
                    drive = "/" + re.sub(r"=\w+(,.*)?$", "", drive).strip("/")
                    if (Path(drive) / path.relative_to(folder)).exists():
                        return Path(drive) / path.relative_to(folder)
    return path


@contextlib.contextmanager
def core_options(changes, folder):
    """RetroArch's options for one game. HippOS keeps one list for all games, so they're put back afterwards."""
    path = Path(folder) / "retroarch/cores/retroarch-core-options.cfg"
    line = lambda key, value: f'{key} = "{value}"'

    def write(new):
        text = path.read_text(errors="surrogateescape") if path.exists() else ""
        lines = [x for x in text.splitlines() if x.partition("=")[0].strip() not in new]
        old = {k.strip(): v.strip().strip('"') for k, _, v in (x.partition("=") for x in text.splitlines()) if k.strip() in new}
        lines += [line(k, v) for k, v in new.items() if v is not None]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(sorted(lines)) + "\n", errors="surrogateescape")
        return {k: old.get(k) for k in new}

    before = write(changes) if changes else {}
    try:
        yield
    finally:
        if before:
            write(before)


# ---------------------------------------------------------------- controllers
def bindings(line):
    """{"a": "b0", ...} from one line of SDL's controller list."""
    return {k: v for k, _, v in (part.partition(":") for part in line.split(",")[2:]) if v and k != "platform"}


def one(value, minus=False):
    """SDL's name for a button or a direction, in Mupen64Plus's words."""
    if hit := re.fullmatch(r"b(\d+)", value):
        return f"button({hit[1]})"
    if hit := re.fullmatch(r"h(\d+)\.(\d+)", value):
        return f"hat({hit[1]} {({1: 'Up', 2: 'Right', 4: 'Down', 8: 'Left'}).get(int(hit[2]), 'Up')})"
    if hit := re.fullmatch(r"([+-]?)a(\d+)(~?)", value):
        down = ((hit[1] == "-") != minus) != bool(hit[3])
        return f"axis({hit[2]}{'-' if down else '+'})"
    return ""


def controls(index, line):
    """A controller's section in Mupen64Plus's settings, laid out as Batocera does it."""
    has = bindings(line)
    if "a" not in has or "leftx" not in has:                   # not set up in the menu: Mupen64Plus knows many by name
        return {"version": "2", "mode": "2", "device": str(index), "plugged": "True", "plugin": "2", "mouse": "False"}
    get = lambda key, minus=False: one(has.get(key, ""), minus)

    def stick(key):
        low, high = get(key, True), get(key)
        return f"axis({low[5:-1]},{high[5:-1]})" if low.startswith("axis") else ""

    return {"version": "2", "mode": "0", "device": str(index), "plugged": "True", "plugin": "2", "mouse": "False",
            "AnalogDeadzone": '"4096,4096"', "AnalogPeak": '"32768,32768"',
            **{k: f'"{v}"' for k, v in {
                "DPad R": get("dpright"), "DPad L": get("dpleft"), "DPad D": get("dpdown"), "DPad U": get("dpup"), "Start": get("start"),
                "Z Trig": get("lefttrigger"), "B Button": get("x"), "A Button": get("a"), "C Button R": get("rightx"),
                "C Button L": get("rightx", True), "C Button D": get("righty"), "C Button U": get("righty", True),
                "R Trig": get("rightshoulder"), "L Trig": get("leftshoulder"), "Mempak switch": "", "Rumblepak switch": "",
                "X Axis": stick("leftx"), "Y Axis": stick("lefty")}.items()}}


# ---------------------------------------------------------------- the emulator
def arguments(tpak, rom, size, pads):
    """Mupen64Plus's arguments and settings for a game, for tpak.py to change. pads: [(player, SDL's number, line of SDL's list)]"""
    shutil.rmtree(SETTINGS, ignore_errors=True)
    SETTINGS.mkdir(parents=True)
    for f in tpak.SHARE.glob("*") if tpak.SHARE.is_dir() else ():
        if f.is_file():
            shutil.copy(f, SETTINGS / f.name)
    shutil.copy(tpak.ENGINE_GAMES, SETTINGS / "mupen64plus.ini")
    saves = tpak.SAVES / "n64"
    saves.mkdir(parents=True, exist_ok=True)
    text = lambda path: '"' + os.fsencode(str(path)).decode("latin-1") + '"'
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.optionxform = str
    cfg["Core"] = {"Version": "1.01", "OnScreenDisplay": "False", "SaveSRAMPath": text(f"{saves}/"), "SaveStatePath": text(f"{saves}/"),
                   "ScreenshotPath": text(f"{tpak.PHOTOS}/"), "SharedDataPath": text(f"{SETTINGS}/")}
    if tpak.n64_game(rom)["rule"] in tpak.TOWER_RULES:         # Pokemon Stadium freezes with the faster ones
        cfg["Core"]["R4300Emulator"] = "1"
    cfg["Video-General"] = {"Fullscreen": "True", "VerticalSync": "True", "ScreenWidth": str(size[0]), "ScreenHeight": str(size[1])}
    cfg["Transferpak"] = {}
    for player in range(1, 5):
        cfg[f"Input-SDL-Control{player}"] = {"version": "2", "mode": "0", "device": "-1", "plugged": "False", "plugin": "2", "mouse": "False"}
    for player, index, line in pads:
        if 1 <= player <= 4:
            cfg[f"Input-SDL-Control{player}"] = controls(index, line)
    with open(SETTINGS / "mupen64plus.cfg", "w", encoding="latin-1") as f:
        cfg.write(f)
    return ["--corelib", str(tpak.ENGINE), "--plugindir", str(tpak.PLUGINS), "--gfx", str(tpak.VIDEO),
            "--configdir", str(SETTINGS), "--datadir", str(SETTINGS), str(rom)]


def main():
    try:
        with contextlib.suppress(OSError):
            os.setpriority(os.PRIO_PROCESS, 0, -4)             # as HippOS's own launcher does
        sys.path.append(str(LIB))
        import emulatorlauncher_impl as launcher
        import emulatorlauncher_shared as shared
        from emulatorlauncher_registry import Emulator, register
        import tpak

        def play(ctx):
            rom = os.environ["TPAK_ROM"]
            lines = {}
            for line in shared.generate_sdl_game_controller_config(ctx.controllers).splitlines():
                lines[line.split(",")[0]] = line
            pads = [(c.player, c.index, lines.get(c.guid.strip()) or next(iter(lines.values()), "")) for c in ctx.controllers]
            args = tpak.several_args(arguments(tpak, rom, ctx.resolution or (1920, 1080), pads), rom)
            env = shared._build_game_env(shared._load_hippos_conf(), ctx)
            return shared._run_game_command(ctx, [str(tpak.BIN), *args], env).returncode

        register(Emulator("tpak2game", play, hotkeys="mupen64plus", netplay_upnp=False))
        if os.environ.get("TPAK_LINK"):                        # two linked Game Boys: RetroArch gets both games
            import emulatorlauncher_retroarch as retroarch
            run, games = retroarch._run_game_command, os.environ["TPAK_LINK"].split("\n")
            retroarch._run_game_command = lambda ctx, cmd, env, *rest: run(ctx, [*cmd[:-1], games[0], "--subsystem", "gb_link_2p", games[1]], env, *rest)
    except Exception as e:
        print(f"TPak2Game: {e!r}", file=sys.stderr)
        return NOT_POSSIBLE
    return launcher.main()


if __name__ == "__main__":
    result = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(result if 0 <= result < 256 else 1)
