set -euo pipefail
cd "$(dirname "$0")"
here="$PWD"
cd ../02_Tools/hesai
g++ -std=c++17 -O3 -pthread $(find libhesai -type d | sed 's/^/-I/') "$here/decode.cpp" libhesai/Common/src/*.cc libhesai/Logger/src/logger.cc -o "$here/decode"
