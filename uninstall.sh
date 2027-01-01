#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Removes TPak2Game from Batocera or HippOS:
#   curl -L https://raw.githubusercontent.com/rmach89/TPak2Game/main/uninstall.sh | bash
# Takes every cartridge out, puts the N64 games' settings back, and removes the
# app, its service and its F1 and Ports entries. Game saves aren't touched. The app's own
# backups are kept; add "-s -- --all" after "bash" to delete those too.

SYSTEM=/userdata/system
APP=$SYSTEM/add-ons/tpak2game
ES=$SYSTEM/configs/emulationstation
PORT=/userdata/roms/ports/TPak2Game.sh
SERVICES=batocera-services; [ -d /usr/lib/hippos ] && SERVICES=hippos-services

main() {
    MENU=; [ -f "$ES/es_systems_tpak2game.cfg" ] && MENU=1

    # Close the app. It finishes writing a cartridge first, so give it time.
    pkill -f "$APP/app.py" 2>/dev/null
    for _ in $(seq 180); do pgrep -f "$APP/(app|tpak).py" >/dev/null || break; sleep 1; done

    if [ -f "$APP/tpak.py" ] && ! python3 "$APP/tpak.py" eject-all; then
        echo "Some N64 games couldn't be put back, so nothing was removed. Is the drive with your games connected?" >&2
        exit 1
    fi
    if [ -f "$SYSTEM/services/tpak2game" ]; then
        $SERVICES stop tpak2game
        $SERVICES disable tpak2game
        rm -f "$SYSTEM/services/tpak2game"
    fi
    rm -f "$ES/es_systems_tpak2game.cfg" "$ES/es_features_tpak2game.cfg"
    rm -f "$PORT" "$PORT.keys"
    # everything but the user's own files
    for f in "$APP"/* "$APP/.lock"; do
        case "${f##*/}" in state.json|backups|cartridges|real-cartridges|memory-paks|camera|gameboy) ;; *) rm -rf "$f" ;; esac
    done
    rm -f "$SYSTEM/logs/tpak2game.log" "$SYSTEM/logs/tpak2game.old"
    [ "$1" = --all ] && rm -rf "${APP:?}"
    rmdir "$APP" 2>/dev/null

    echo "TPak2Game is removed."
    [ -d "$APP" ] && echo "Your backups and settings were kept in $APP. Delete that folder if you don't need them."
    [ -n "$MENU" ] && echo "Restart this computer once, so the game menu forgets the cartridge option."
    return 0
}

main "$@"
