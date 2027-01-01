#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Installs or updates TPak2Game on Batocera or HippOS, from its latest release:
#   curl -L https://raw.githubusercontent.com/rmach89/TPak2Game/main/install.sh | bash
# or put this file in roms/ports and start it from Ports.
# Links, saves, settings and backups are kept when it's run again.

RELEASE=https://github.com/rmach89/TPak2Game/releases/latest/download/tpak2game.tar.gz
NEWEST=https://github.com/rmach89/TPak2Game/archive/refs/heads/main.tar.gz
SYSTEM=/userdata/system
APP=$SYSTEM/add-ons/tpak2game
OLD=$SYSTEM/transfer-pak                 # where versions before the move lived
SERVICE=$SYSTEM/services/tpak2game
LOGS=$SYSTEM/logs
PORT=/userdata/roms/ports/TPak2Game.sh     # its entry in the Ports menu, on Batocera

HIPPOS=; [ -d /usr/lib/hippos ] && HIPPOS=1

fail() {
    echo "TPak2Game was not installed: $1" >&2
    exit 1
}

# Ports lists any script in its folder, so gamelist.xml isn't touched.
add_to_ports() {
    mkdir -p "${PORT%/*}" || return
    printf '#!/bin/bash\n# TPak2Game, installed by its install.sh\nexec bash "%s/run.sh"\n' "$APP" > "$PORT.new" \
        && mv "$PORT.new" "$PORT" || return
    chmod +x "$PORT" 2>/dev/null
    # Hotkey+Start closes it
    cat > "$PORT.keys" <<'KEYS'
{
    "actions_player1": [
        {
            "trigger": [
                "hotkey",
                "start"
            ],
            "type": "exec",
            "target": "pkill -f /userdata/system/add-ons/tpak2game/app.py"
        }
    ]
}
KEYS
    curl -s -m 10 http://127.0.0.1:1234/reloadgames >/dev/null
    return 0
}

main() {
    [ -d "$SYSTEM" ] || fail "this isn't Batocera or HippOS."
    SERVICES=batocera-services
    [ -n "$HIPPOS" ] && SERVICES=hippos-services
    for tool in python3 tar curl $SERVICES; do
        command -v "$tool" >/dev/null || fail "$tool is missing on this system."
    done
    python3 -c "import pygame" >/dev/null 2>&1 || fail "this version of the system has no pygame, which the app needs."
    TMP=$(mktemp -d) || fail "no room for temporary files."
    trap 'rm -rf "$TMP"' EXIT

    HERE=$(cd "$(dirname "${BASH_SOURCE[0]:-/}")" 2>/dev/null && pwd)
    if [ -f "$HERE/app/tpak.py" ]; then
        FROM=$HERE/app                   # started from an unpacked release or a copy of the project
    else
        echo "Downloading TPak2Game..."
        curl -fsSL --retry 2 -o "$TMP/tpak2game.tar.gz" "$RELEASE" \
            || curl -fsSL --retry 2 -o "$TMP/tpak2game.tar.gz" "$NEWEST" \
            || fail "the download didn't work. Check the internet connection."
        tar -xzf "$TMP/tpak2game.tar.gz" -C "$TMP" || fail "the download is damaged. Try again."
        FROM=$(echo "$TMP"/*/app)
    fi
    for f in tpak.py app.py hook.sh run.sh service.sh version.txt; do
        [ -s "$FROM/$f" ] || fail "$f is missing from the download."
    done
    python3 - "$FROM" <<'CHECK' || fail "the download is damaged. Try again."
import pathlib, sys
for path in pathlib.Path(sys.argv[1]).glob("*.py"):
    compile(path.read_bytes(), str(path), "exec")
CHECK

    # Earlier versions lived in another folder: move everything over once.
    MOVED=
    if [ -f "$OLD/tpak.py" ] && [ ! -e "$APP" ]; then
        mkdir -p "$(dirname "$APP")"
        mv "$OLD" "$APP" || fail "the older version couldn't be moved."
        MOVED=1
    fi
    mkdir -p "$LOGS"
    for f in transfer-pak.log tpak2game.log; do
        [ -f "$APP/$f" ] && mv "$APP/$f" "$LOGS/tpak2game.log"
    done
    rm -f "$APP/transfer-pak.desktop"

    mkdir -p "$APP" "$(dirname "$SERVICE")" || fail "the folder couldn't be made."
    for f in "$FROM"/*; do
        [ -f "$f" ] || continue
        n=${f##*/}
        cp "$f" "$APP/$n.new" && mv "$APP/$n.new" "$APP/$n" || fail "$n couldn't be written. Is the drive full?"
    done
    echo github > "$APP/installed-from"  # so the app looks for updates itself
    cp "$APP/service.sh" "$SERVICE" || fail "the service couldn't be written."
    chmod +x "$APP/hook.sh" "$APP/run.sh" "$SERVICE" 2>/dev/null

    [ -n "$MOVED" ] && python3 "$APP/tpak.py" moved
    if [ -n "$HIPPOS" ]; then
        [ "$(id -u)" = 0 ] && chown -R hippos: "$SYSTEM/add-ons" "$SERVICE" "$LOGS"
        FIRST=; [ -f "$SYSTEM/configs/emulationstation/es_systems_tpak2game.cfg" ] || FIRST=1
    fi
    $SERVICES enable tpak2game
    $SERVICES start tpak2game
    if [ -n "$HIPPOS" ]; then
        echo "TPak2Game $(cat "$APP/version.txt") is installed. You'll find it on the desktop, and in the menu under Desktop Shortcuts."
        [ -n "$FIRST" ] && echo "Restart HippOS once before you play, so the menu knows about it."
    else
        WHERE="open it from Ports, or press F1 in the menu and look under Applications"
        add_to_ports || WHERE="press F1 in the menu, then open it under Applications. It couldn't be added to Ports"
        echo "TPak2Game $(cat "$APP/version.txt") is installed: $WHERE."
    fi

    case "$HERE" in
        */roms/ports) bash "$APP/run.sh" ;;      # started from the menu: open it right away
    esac
}

main "$@"
