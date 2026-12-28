#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Builds the emulator files in app/engine-* from their public source, for x86_64:
#   Mupen64Plus core  GPL-2.0-or-later  the first version whose Transfer Pak runs Pokemon Stadium's GB Tower
#   cxd4 RSP plugin   CC0               the only one that runs it
# The patches are Batocera's own for the core (github.com/batocera-linux/batocera.linux, package/batocera/emulators/mupen64plus):
# its emulator window expects them. Needs git, gcc, g++, make, nasm, and the headers of SDL2, libpng and zlib.
set -e
CORE=eb403312affbf1e17ad3338367e9a998b2dc90a0
RSP=2a4a30094fdb9f593157cfec978c6560212752fd
HERE=$(cd "$(dirname "$0")" && pwd)
WORK=${1:-$(mktemp -d)}
FLAGS="-O3 -std=gnu17 -Wno-error=implicit-function-declaration -Wno-error=int-conversion -Wno-error=incompatible-pointer-types -D_GNU_SOURCE"

git clone -q "${CORE_REPO:-https://github.com/mupen64plus/mupen64plus-core}" "$WORK/core"
git -C "$WORK/core" checkout -q $CORE
for patch in "$HERE"/*.patch; do git -C "$WORK/core" apply --whitespace=nowarn "$patch"; done
make -C "$WORK/core/projects/unix" all OSD=0 VULKAN=0 NEW_DYNAREC=1 PREFIX=/usr OPTFLAGS="$FLAGS"

git clone -q "${RSP_REPO:-https://github.com/mupen64plus/mupen64plus-rsp-cxd4}" "$WORK/cxd4"
git -C "$WORK/cxd4" checkout -q $RSP
make -C "$WORK/cxd4/projects/unix" all APIDIR="$WORK/core/src/api"

cp "$WORK/core/projects/unix/libmupen64plus.so.2.0.0" "$HERE/../app/engine-core.so"
cp "$WORK/cxd4/projects/unix/mupen64plus-rsp-cxd4-sse2.so" "$HERE/../app/engine-rsp.so"
strip "$HERE/../app/engine-core.so" "$HERE/../app/engine-rsp.so"
cp "$WORK/core/data/mupen64plus.ini" "$HERE/../app/engine-games.ini"
chmod 644 "$HERE"/../app/engine-*
echo "made: $(ls "$HERE"/../app/engine-*)"
