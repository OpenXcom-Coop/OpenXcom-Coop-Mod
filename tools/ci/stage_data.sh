#!/bin/sh
# Stages the built game and its data in bin/x64/Release, where the co-op tests look for it, on Linux.
# The Windows twin is stage_data.ps1.
#
# Usage, from the root of the checkout:
#   sh tools/ci/stage_data.sh <folder with the UFO data> [built game, default build/bin/openxcom]
#
# The UFO data is linked, not copied. Run it again after every build: the game itself is copied.
set -eu
ufo=$(cd "$1" && pwd)
exe=${2:-build/bin/openxcom}
d=bin/x64/Release
[ -d "$ufo/GEODATA" ] || { echo "no UFO data in $ufo" >&2; exit 1; }
[ -f "$exe" ] || { echo "no built game at $exe" >&2; exit 1; }
mkdir -p "$d/UFO/multiplayer"
cp -rp bin/standard bin/common "$d/"   # with their dates, run_local_suite.ps1 compares them
for f in "$ufo"/*; do
  case "${f##*/}" in multiplayer) ;; *) ln -sfn "$f" "$d/UFO/${f##*/}" ;; esac
done
cp -r bin/UFO/multiplayer/. "$d/UFO/multiplayer/"
# a rendezvous.json that names no real server
cp tools/coop_test/rendezvous.ci.json "$d/rendezvous.json"
# a new file, so that a running game keeps the old one
cp "$exe" "$d/OpenXcom.exe.new" && mv -f "$d/OpenXcom.exe.new" "$d/OpenXcom.exe"
[ -f "$d/UFO/multiplayer/base.png" ] || { echo "the co-op pictures are missing" >&2; exit 1; }
echo "staged in $d: $(ls -l "$d/OpenXcom.exe" | awk '{print $5}') bytes"
