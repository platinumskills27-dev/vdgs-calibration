#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
here=$PWD
dest=$here/cache/$1
mkdir -p "$dest"
cd ../../08_Exports/Fleet30/"$1"
sha256sum OT128.pcap angles.csv fire.csv "$here/decode" > "$dest/hash.tmp"
if cmp -s "$dest/hash.tmp" "$dest/hash" && test -s "$dest/frames.bin"; then exit 0; fi
"$here/decode" "$dest/frames.tmp" > "$dest/decode.log" 2>&1
mv "$dest/frames.tmp" "$dest/frames.bin"
mv "$dest/hash.tmp" "$dest/hash"
tail -1 "$dest/decode.log"
