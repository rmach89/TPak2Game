#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Puts TPak2Game into a local copy of BUA or SBUA, following their rules. Publishes nothing.

usage: python3 bua/make.py /path/to/batocera-unofficial-addons
"""
import datetime
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUA = "batocera-unofficial-addons/batocera-unofficial-addons"
SBUA = "KevoBato/sbua"
OURS = ("hook.sh", "run.sh", "service.sh", "tpak2game.desktop")     # the rest comes from the GitHub release


def make(repo):
    super_bua = "KevoBato/sbua" in (repo / ".github/scripts/check_apps_json.py").read_text(encoding="utf-8")
    home = SBUA if super_bua else BUA
    out = repo / "tpak2game"
    shutil.rmtree(out, ignore_errors=True)
    (out / "extra").mkdir(parents=True)
    for name in ("tpak2game.sh", "tpak2game_uninstall.sh"):
        text = (HERE / name).read_text(encoding="utf-8").replace(f"github.com/{BUA}/", f"github.com/{home}/")
        (out / name).write_text(text, encoding="utf-8")
        (out / name).chmod(0o755)
    for file in (*(HERE.parent / "app" / n for n in OURS), *(HERE / "extra").iterdir()):
        if file.is_file():
            shutil.copy(file, out / "extra" / file.name)
    shutil.copy(HERE.parent / "images" / "icon.png", out / "extra" / "tpak2game-logo.png")
    entry = {
        "name": "TPak2Game",
        "description": "Plug Game Boy games into N64 Transfer Pak games and share one save",
        "categories": ["Utilities" if super_bua else "Game Utilities"],
        "install": f"curl -L https://github.com/{home}/raw/refs/heads/main/tpak2game/tpak2game.sh | bash",
        "uninstall": f"curl -Ls https://github.com/{home}/raw/refs/heads/main/tpak2game/tpak2game_uninstall.sh | bash",
    }
    if super_bua:
        entry["added"] = datetime.date.today().isoformat()
    for name in ["app/apps_x86.json"] + ([] if super_bua else ["app/apps_arm64.json"]):
        path = repo / name
        text = path.read_text(encoding="utf-8")
        apps = json.loads(text)["apps"]
        if any(a["name"] == entry["name"] for a in apps):
            continue
        # insert as text, so nobody else's lines change
        after = next((a["name"] for a in apps if a["name"].lower() > entry["name"].lower()), None)
        block = "\n".join("    " + line for line in json.dumps(entry, indent=2, ensure_ascii=False).splitlines())
        at = re.search(r'    \{\s*"name": ' + re.escape(json.dumps(after, ensure_ascii=False)), text)
        text = text[:at.start()] + block + ",\n" + text[at.start():]
        json.loads(text)
        path.write_text(text, encoding="utf-8")
    return home


if __name__ == "__main__":
    print("Added to the local copy of", make(Path(sys.argv[1]).resolve()))
