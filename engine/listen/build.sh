#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Builds app/listen.so and app/speech.zip for x86_64: listen.c with PocketSphinx (BSD) in it, and PocketSphinx's American English
# sounds. Needs git, gcc, curl and python3.
set -e
URL=https://files.pythonhosted.org/packages/61/e7/13e0e787ff467218de880310d79cba14424f13b87171ac44af0bde1e428c/pocketsphinx-5.1.1.tar.gz
SUM=675778b309a22dfc9b7d37f7621976bba491d2a5f8c59696bd77fd6d07271355
CORE=eb403312affbf1e17ad3338367e9a998b2dc90a0
HERE=$(cd "$(dirname "$0")" && pwd)
APP=$HERE/../../app
WORK=${1:-$(mktemp -d)}
if [ -n "$SPHINX_TAR" ]; then cp "$SPHINX_TAR" "$WORK/sphinx.tar.gz"; else curl -fsSL -o "$WORK/sphinx.tar.gz" "$URL"; fi
echo "$SUM  $WORK/sphinx.tar.gz" | sha256sum -c --quiet
mkdir -p "$WORK/ps" "$WORK/obj"
tar xzf "$WORK/sphinx.tar.gz" -C "$WORK/ps" --strip-components=1
git clone -q "${CORE_REPO:-https://github.com/mupen64plus/mupen64plus-core}" "$WORK/api"
git -C "$WORK/api" checkout -q $CORE
cd "$WORK/ps"
cat > config.h <<'C'
#define DEFAULT_RADIX 12
#define PS_USE_THREAD_LOCAL_RNG
#define HAVE_LONG_LONG
#define HAVE_POPEN
#define HAVE_SNPRINTF
#define HAVE_SYS_STAT_H
#define HAVE_SYS_TYPES_H
#define HAVE_UNISTD_H
#define HAVE_INTTYPES_H
#define HAVE_STDINT_H
#define SIZEOF_LONG 8
#define SIZEOF_LONG_LONG 8
C
printf '#define DEFAULT_RADIX 12\n#define HAVE_STDINT_H\n#define SIZEOF_LONG 8\n#define HAVE_LONG_LONG\n#define SIZEOF_LONG_LONG 8\n' > include/pocketsphinx/sphinx_config.h
sed -n '/^add_library(pocketsphinx/,/^ *)/p' src/CMakeLists.txt | grep '\.c$' | while read -r f; do
    gcc -O2 -w -fPIC -D_GNU_SOURCE=1 -DHAVE_CONFIG_H=1 -fvisibility=hidden -ffile-prefix-map="$WORK"=. -I. -Isrc -Iinclude -c "src/$f" -o "$WORK/obj/$(echo "$f" | tr / _).o"
done
gcc -O2 -Wall -std=gnu17 -fPIC -fvisibility=hidden -D_GNU_SOURCE=1 -ffile-prefix-map="$WORK"=. -I"$WORK/api/src/api" -Iinclude -c "$HERE/listen.c" -o "$WORK/obj/0listen.o"
gcc -shared -Wl,--build-id=none -Wl,--gc-sections -Wl,--no-undefined "$WORK"/obj/*.o -lm -lpthread -ldl -o "$APP/listen.so"
strip "$APP/listen.so"
chmod 644 "$APP/listen.so"
python3 - "$WORK/ps/model/en-us/en-us" "$APP/speech.zip" <<'P'
import pathlib, sys, zipfile
with zipfile.ZipFile(sys.argv[2], "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for path in sorted(pathlib.Path(sys.argv[1]).iterdir()):
        z.writestr(zipfile.ZipInfo(path.name, (2020, 1, 1, 0, 0, 0)), path.read_bytes(), zipfile.ZIP_DEFLATED)
P
echo "made: app/listen.so app/speech.zip"
