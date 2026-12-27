#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Opens the TPak2Game window.
if [ -z "$DISPLAY" ] && [ -z "$WAYLAND_DISPLAY" ] && command -v getLocalXDisplay >/dev/null; then
    DISPLAY=$(getLocalXDisplay)
    export DISPLAY
fi
cd /userdata/system/add-ons/tpak2game && exec python3 app.py 2>>tpak2game.log
