#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Builds app/achieve.so for x86_64: achieve.c with RetroAchievements' library rcheevos (MIT) in it. Needs git and gcc.
set -e
RC=1433173220a7eaede6a9ed7a18e94117be1821e0        # v12.5.0
CORE=eb403312affbf1e17ad3338367e9a998b2dc90a0
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${1:-$(mktemp -d)}
get() { git init -q "$1"; git -C "$1" fetch -q --depth 1 "$2" "$3"; git -C "$1" checkout -q FETCH_HEAD; }
get "$WORK/rc" "${RC_REPO:-https://github.com/RetroAchievements/rcheevos}" $RC
get "$WORK/api" "${CORE_REPO:-https://github.com/mupen64plus/mupen64plus-core}" $CORE
cp "$HERE/achieve.c" "$WORK/"
cd "$WORK"
gcc -O2 -std=gnu17 -fPIC -fvisibility=hidden -fno-signed-char -D_GNU_SOURCE=1 -DRC_DISABLE_LUA -DRC_CLIENT_SUPPORTS_HASH -DRC_HASH_NO_ENCRYPTED -DRC_HASH_NO_DISC -DRC_HASH_NO_ZIP -shared -Wl,--build-id=none \
    -Irc/include -Irc/src -Iapi/src/api achieve.c rc/src/rc_client.c rc/src/rc_compat.c rc/src/rc_util.c rc/src/rc_version.c rc/src/rapi/*.c rc/src/rcheevos/{alloc,condition,condset,consoleinfo,format,lboard,memref,operand,richpresence,runtime,runtime_progress,trigger,value}.c \
    rc/src/rhash/{hash,hash_rom,md5}.c -lpthread -ldl -lm -o "$HERE/../../app/achieve.so"
strip "$HERE/../../app/achieve.so"
chmod 644 "$HERE/../../app/achieve.so"
echo "made: app/achieve.so"
