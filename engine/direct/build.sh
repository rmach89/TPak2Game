#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Builds app/direct.so for x86_64: raphnet's input plugin for Mupen64Plus (GPL-2.0), with our patch and a small USB layer.
# Needs git and gcc. Please don't send questions about this copy to raphnet.
set -e
PLUGIN=551360d89221cfb5183d2839d108e3e8bd326a9a
CORE=eb403312affbf1e17ad3338367e9a998b2dc90a0
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${1:-$(mktemp -d)}
git clone -q "${PLUGIN_REPO:-https://github.com/raphnet/mupen64plus-input-raphnetraw}" "$WORK/plugin"
git -C "$WORK/plugin" checkout -q $PLUGIN
git -C "$WORK/plugin" apply --whitespace=nowarn "$HERE/raphnetraw.patch"
git clone -q "${CORE_REPO:-https://github.com/mupen64plus/mupen64plus-core}" "$WORK/api"
git -C "$WORK/api" checkout -q $CORE
cp "$HERE/hidapi.h" "$HERE/hidraw.c" "$WORK/plugin/src/"
cd "$WORK/plugin/src"
gcc -O2 -std=gnu17 -Wno-unused -fPIC -fvisibility=hidden -shared -I. -I"$WORK/api/src/api" -D_GNU_SOURCE=1 -Wl,--build-id=none \
    plugin_front.c plugin_back.c gcn64.c gcn64lib.c hexdump.c osal_dynamiclib_unix.c hidraw.c -ldl -o "$HERE/../../app/direct.so"
strip "$HERE/../../app/direct.so"
chmod 644 "$HERE/../../app/direct.so"
echo "made: app/direct.so"
