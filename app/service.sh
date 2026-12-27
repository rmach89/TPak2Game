#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Batocera user service "transfer_pak".
# start: puts TPak2Game in the F1 menu and connects the save sync.
# Batocera rebuilds /usr on every boot, so the menu entry is a symlink made here.

APP=/userdata/system/add-ons/tpak2game
MENU=/usr/share/applications/transfer-pak.desktop
HOOK=/userdata/system/scripts/transfer-pak
PIDFILE=/var/run/transfer-pak-watch.pid

stop_watch() {
    [ -f "$PIDFILE" ] && start-stop-daemon -K -q -p "$PIDFILE" 2>/dev/null
    rm -f "$PIDFILE"
}

case "$1" in
    start)
        ln -sfn "$APP/transfer-pak.desktop" "$MENU"
        mkdir -p "$(dirname "$HOOK")"
        ln -sfn "$APP/hook.sh" "$HOOK" 2>/dev/null
        python3 "$APP/tpak.py" menu-on
        python3 "$APP/tpak.py" sync
        # Drives without symlinks or executable files can't run hook scripts: watch instead.
        stop_watch
        if [ ! -x "$HOOK" ]; then
            start-stop-daemon -S -b -q -m -p "$PIDFILE" --exec "$(command -v python3)" -- "$APP/tpak.py" watch
        fi
        ;;
    stop)
        stop_watch
        rm -f "$MENU" "$HOOK"
        ;;
    status)
        [ -L "$MENU" ] && echo "started" || echo "stopped"
        ;;
    *)
        echo "Usage: $0 {start|stop|status}"
        ;;
esac
