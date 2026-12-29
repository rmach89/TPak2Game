#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Builds app/gameboy.so and app/gameboy.zip for x86_64: GBE+'s Game Boy, which knows most of the accessories, without its window
# (see gameboy.cpp). Needs git, g++, SDL2's headers and python3. GBE_COMMIT=... tries another version of GBE+, which is what the
# weekly check on GitHub does.
set -e
COMMIT=${GBE_COMMIT:-4db249feade51e827d9690b28106b1273f2feebe}
HERE=$(cd "$(dirname "$0")" && pwd)
APP=${OUT:-$HERE/../../app}
WORK=${1:-$(mktemp -d)}
git clone -q "${GBE_REPO:-https://github.com/shonumi/gbe-plus}" "$WORK/gbe"
git -C "$WORK/gbe" checkout -q "$COMMIT"
git -C "$WORK/gbe" apply "$HERE/gbe-plus.patch"
mkdir -p "$WORK/obj"
cd "$WORK/gbe/src"
FLAGS="-O2 -w -std=c++17 -fPIC -DGBE_NETPLAY -fvisibility=hidden -ffunction-sections -fdata-sections -ffile-prefix-map=$WORK=. -I$HERE -I. $(sdl2-config --cflags)"
ls dmg/*.cpp common/*.cpp "$HERE/gameboy.cpp" | xargs -P "$(nproc)" -I{} sh -c 'g++ '"$FLAGS"' -c "{}" -o "'"$WORK"'/obj/$(echo "{}" | tr / _).o"'
g++ -shared -static-libstdc++ -static-libgcc -Wl,--build-id=none -Wl,--gc-sections -Wl,--no-undefined -Wl,--exclude-libs,ALL \
    "$WORK"/obj/*.o -lSDL2 -lpthread -o "$APP/gameboy.so"
strip "$APP/gameboy.so"
chmod 644 "$APP/gameboy.so"
python3 - data "$APP/gameboy.zip" <<'P'
import pathlib, sys, zipfile
data = pathlib.Path(sys.argv[1])
with zipfile.ZipFile(sys.argv[2], "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for path in sorted((data / "bin/infrared").glob("*.bin")):
        z.writestr(zipfile.ZipInfo(str(path.relative_to(data)), (2020, 1, 1, 0, 0, 0)), path.read_bytes(), zipfile.ZIP_DEFLATED)
P
echo "made: gameboy.so gameboy.zip"
