#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "${HESAI_SDK_DIR:-$here/../../02_Tools/hesai}"

includes=()
while IFS= read -r -d '' dir; do
    includes+=("-I$dir")
done < <(find libhesai -type d -print0)

"${CXX:-g++}" -std=c++17 -O3 -pthread "${includes[@]}" "$here/decode.cpp" \
    libhesai/Common/src/*.cc libhesai/Logger/src/logger.cc -o "$here/decode"
