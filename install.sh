#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Installs or updates TPak2Game on Batocera:
#   curl -L https://raw.githubusercontent.com/rmach89/TPak2Game/main/install.sh | bash
# or put this file in roms/ports and start it from Ports.
# Links, saves, settings and backups are kept when it's run again.

REPO=https://github.com/rmach89/TPak2Game/archive/refs/heads/main.tar.gz
SYSTEM=/userdata/system
APP=$SYSTEM/add-ons/tpak2game
OLD=$SYSTEM/transfer-pak                 # where versions before the move lived
SERVICE=$SYSTEM/services/transfer_pak
FILES="tpak.py realpak.py pokesave.py pokedata.py n64db.py guide.py esmenu.py app.py hook.sh run.sh service.sh transfer-pak.desktop title.ttf title-font-license.txt icon.png"

fail() {
    echo "TPak2Game was not installed: $1" >&2
    exit 1
}

main() {
    [ -d "$SYSTEM" ] || fail "this isn't Batocera."
    TMP=$(mktemp -d) || fail "no room for temporary files."
    trap 'rm -rf "$TMP"' EXIT

    HERE=$(cd "$(dirname "${BASH_SOURCE[0]:-/}")" 2>/dev/null && pwd)
    if [ -f "$HERE/app/tpak.py" ]; then
        FROM=$HERE/app                   # started from a downloaded copy of the whole project
    else
        echo "Downloading TPak2Game..."
        curl -fsSL --retry 2 -o "$TMP/tpak2game.tar.gz" "$REPO" || fail "the download didn't work. Check the internet connection."
        tar -xzf "$TMP/tpak2game.tar.gz" -C "$TMP" || fail "the download is damaged. Try again."
        FROM=$(echo "$TMP"/*/app)
    fi
    for f in $FILES; do
        [ -s "$FROM/$f" ] || fail "$f is missing from the download."
    done

    # Earlier versions lived in another folder: move everything over once.
    MOVED=
    if [ -f "$OLD/tpak.py" ] && [ ! -e "$APP" ]; then
        [ -f "$SERVICE" ] && bash "$SERVICE" stop
        mkdir -p "$(dirname "$APP")"
        mv "$OLD" "$APP" || fail "the older version couldn't be moved."
        [ -f "$APP/transfer-pak.log" ] && mv "$APP/transfer-pak.log" "$APP/tpak2game.log"
        MOVED=1
    fi

    mkdir -p "$APP" "$(dirname "$SERVICE")" || fail "the folder couldn't be made."
    for f in $FILES; do
        cp "$FROM/$f" "$APP/$f.new" && mv "$APP/$f.new" "$APP/$f" || fail "$f couldn't be written. Is the drive full?"
    done
    cp "$APP/service.sh" "$SERVICE" || fail "the service couldn't be written."
    chmod +x "$APP/hook.sh" "$APP/run.sh" "$SERVICE" 2>/dev/null

    [ -n "$MOVED" ] && python3 "$APP/tpak.py" moved
    batocera-services enable transfer_pak
    batocera-services start transfer_pak
    echo "TPak2Game is installed. Press F1 in the menu, then open it under Applications."

    case "$HERE" in
        */roms/ports) bash "$APP/run.sh" ;;      # started from the menu: open it right away
    esac
}

main "$@"
