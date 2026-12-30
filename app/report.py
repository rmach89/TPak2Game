# SPDX-License-Identifier: GPL-2.0-or-later
"""Report a problem: collects the logs, hides private details and sends them to the relay, which makes a
public issue at github.com/rmach89/TPak2Game/issues. The GitHub key is on the relay, never here."""
import contextlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

import tpak
from realpak import PakError

RELAY = os.environ.get("TPAK_RELAY", "https://ps5bato-log-relay.rmachnowski2000.workers.dev") + "/"
ISSUES = "github.com/rmach89/TPak2Game/issues"
LOGS = tpak.USERDATA / "system" / "logs"
COPY = LOGS / "tpak2game-report.txt"
PROBLEMS = (
    ("The N64 game doesn't start", "It closes, freezes or stays black"),
    ("The cartridge isn't seen", "The N64 game says there's no Game Pak"),
    ("A save is wrong or missing", "On the Game Boy or the N64 side"),
    ("A problem with several players", "Players 2, 3 or 4"),
    ("The controller", "A button does the wrong thing, or nothing"),
    ("Moving Pokémon", "Something went wrong with a move"),
    ("Real cartridges", "The adapter, or reading and writing"),
    ("Something in this app", "Lists, pictures, updates or the text"),
    ("Something else", "Say what it is in the next step"),
)
# What nobody has reported to work yet. Take one off this list, and its mark off the README, once someone has
UNTESTED = (
    ("Game Boy Printer", "Printing from a Game Boy game"),
    ("Game Boy Camera with a webcam", "Taking photos, or using a picture"),
    ("Infrared for two players", "Mystery Gift and other games"),
    ("4-player adapter", "F-1 Race, Wave Race and others"),
    ("Accessory in the game menu", "Starting a Game Boy game with one from its options"),
    ("Another Game Boy accessory", "Barcodes, tilt, Pokémon Pikachu 2 and the rest"),
    ("Link cable", "Trading or battling between two games"),
    ("Battles in Pokémon Stadium", "With six of your own Pokémon"),
    ("Pokémon Stadium 2 with several players", "2 to 4 cartridges"),
    ("Mario Tennis, Perfect Dark or another game", "Also a real transfer in Mario Golf"),
    ("Real cartridges", "Copying or playing live with a raphnet adapter"),
    ("Real controllers", "N64 controllers, real Memory Paks and Rumble Paks"),
    ("Hey You, Pikachu!", "Talking to Pikachu with a microphone"),
    ("Bio Sensor", "Bio Tetris in Tetris 64"),
    ("64DD disks", "F-Zero X with its Expansion Kit"),
    ("Celebi event", "In Pokémon Crystal"),
    ("Achievements", "In GB Tower or with several players"),
    ("Cartridge pictures in the game list", "The option under Tools"),
    ("HippOS", "Anything on a HippOS computer"),
    ("Batocera 42 or 43", "Anything on an older Batocera"),
    ("Something else", "Say what it is in the next step"),
)
MAX_DETAILS = 600


def title(name, worked=None):
    """The first line of a report. worked is None for a problem, or how a test went."""
    return name if worked is None else f"Test: {name} {'works' if worked else 'does not work right'}"


def private_values():
    """Logins and names from batocera.conf that a log might repeat."""
    values = set()
    with contextlib.suppress(OSError):
        for line in tpak.CONF.read_text("utf-8", "replace").splitlines():
            key, _, value = line.partition("=")
            if re.search(r"(user|username|pass|password|token|secret|apikey|key|ssid|nickname|hostname|email)\d*$", key.strip(), re.I) \
                    and not key.startswith("#") and len(value.strip()) >= 4 and value.strip().lower() not in ("batocera", "auto", "true", "false"):
                values.add(value.strip())
    return sorted(values, key=len, reverse=True)


def hide_private(text, values=()):
    for value in values:
        text = text.replace(value, "[hidden]")
    text = re.sub(r"\b(?!127\.0\.0\.1\b)(?:\d{1,3}\.){3}\d{1,3}\b", "[address]", text)
    text = re.sub(r"\b(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\b", "[address]", text)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", text)
    return re.sub(r"(?i)(\w*(?:token|password|passwd|secret|api_?key|username|nickname|ssid)\w*[\"']?\s*[=:]\s*)[^\s,}]+", r"\1[hidden]", text)


def shorten(text, start, end):
    """A long log's beginning, which says how a game was started, and its end."""
    if len(text) <= start + end:
        return text
    return text[:start].rsplit("\n", 1)[0] + "\n[lines left out]\n" + text[-end:].split("\n", 1)[-1]


def computer():
    lines = [f"TPak2Game {tpak.version()}"]
    with contextlib.suppress(OSError):
        lines[0] += " from " + (tpak.HERE / "installed-from").read_text().strip()
    with contextlib.suppress(OSError):
        lines.append(f"{tpak.OS} " + Path("/etc/hippos-version" if tpak.hippos.ON else "/usr/share/batocera/batocera.version").read_text().strip()[:200])
    lines.append(os.uname().machine)
    with contextlib.suppress(OSError):
        cpu = re.search(r"model name\s*:\s*(.+)", Path("/proc/cpuinfo").read_text())
        lines += ["CPU " + cpu[1].strip()] if cpu else []
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        cards = subprocess.run(["lspci", "-mm"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=10, check=False).stdout
        lines += ["Graphics " + " ".join(re.findall(r'"([^"]*)"', c)[1:3]) for c in cards.splitlines() if re.search(r'"(VGA|3D|Display)', c)]
    lines.append(f"One-player emulator: {'yes' if tpak.core_available() else 'missing'}. Several players: "
                 f"{'yes' if tpak.VIDEO.exists() else 'missing'}. Menu option: {'yes' if tpak.esmenu.available() else 'not possible'}. "
                 f"GB Tower: {'yes' if tpak.ENGINE_VIDEO.exists() and tpak.engine_loads() else 'not possible'}")
    return lines


def cartridges():
    """What is plugged in where, and what the app says about it."""
    lines = []
    for n64, link in tpak.load_state()["links"].items():
        lines += ["", Path(n64).name + ("" if Path(n64).exists() else " (missing)")]
        for player, cart in tpak.carts_in(link).items():
            save = Path(cart["save"]) if cart["save"] else None
            size = f"save {save.stat().st_size} bytes" if save and save.is_file() else "no save"
            lines.append(f"  player {player}: {Path(cart['gb']).name} ({cart['system']}, needs {cart['ram']}, {size})")
        with contextlib.suppress(OSError):
            lines.append("  status: " + tpak.status(n64, link)[1])
            if tpak.has_tower(n64):
                lines.append("  GB Tower: " + tpak.tower(n64))
        settings = {opt: tpak.conf_get(key) for opt, key in tpak.conf_keys(n64).items()}
        lines.append(f"  {link['mode']}, " + ", ".join(f"{k}={v}" for k, v in settings.items()))
    return lines or ["", "No cartridges plugged in"]


def collect():
    """{"system": text, "logs": [{"name", "text"}]} with private details blanked."""
    values, logs = private_values(), []
    for name, start in (("tpak2game.log", 0), ("es_launch_stdout.log", 6000), ("es_launch_stderr.log", 6000)):
        with contextlib.suppress(OSError):
            text = (LOGS / name).read_text("utf-8", "replace").strip()
            if name.startswith("es_") and not re.search(r"n64|mupen", text, re.I):
                continue                                        # the last game wasn't one of ours
            if text:
                logs.append({"name": name, "text": shorten(hide_private(text, values), start, 14000 - start)})
    return {"system": hide_private("\n".join(computer() + cartridges()), values)[:4000], "logs": logs}


def preview(problem, details, found):
    """Everything that will be public, as text."""
    parts = [problem, details or "(no details written)", "", "THIS COMPUTER", found["system"]]
    for log in found["logs"]:
        parts += ["", log["name"].upper(), log["text"]]
    return "\n".join(parts)


def send(problem, details, found):
    """Returns the issue's (number, address)."""
    what = hide_private(details, private_values())
    with contextlib.suppress(OSError):
        LOGS.mkdir(parents=True, exist_ok=True)
        COPY.write_text(preview(problem, what, found), encoding="utf-8")
    summary = problem + (": " + what if what else "")
    data = json.dumps({"summary": summary[:80], "what": f"{problem}\n{what}".strip(), **found}).encode()
    request = urllib.request.Request(RELAY, data=data, method="POST", headers={
        "Content-Type": "application/json", "X-Transfer-Pak": "log-1", "User-Agent": "tpak2game/" + tpak.version()})
    kept = " The report is saved as system/logs/tpak2game-report.txt."
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            answer = json.load(reply)
        return int(answer["number"]), str(answer.get("url", ""))
    except urllib.error.HTTPError as e:
        message = None
        with contextlib.suppress(ValueError, OSError, AttributeError):
            message = json.load(e).get("error")
        tpak.log(f"report: {e.code} {message}")
        if e.code == 403:
            message = "Reports can't be received yet. Try again later."
        raise PakError((message or f"The report wasn't taken (error {e.code}).") + kept) from None
    except (OSError, ValueError, KeyError, TypeError) as e:
        tpak.log(f"report: {e!r}")
        raise PakError("The report couldn't be sent. Check that this computer is online." + kept) from None
