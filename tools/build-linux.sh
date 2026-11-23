#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
expected=$(cat lgtbot.commit)
test "$(git -C lgtbot rev-parse HEAD)" = "$expected"
patch_file="$(pwd)/patches/lgtbot-linux.patch"
if ! git -C lgtbot apply --reverse --check "$patch_file" 2>/dev/null; then
    git -C lgtbot apply --check "$patch_file"
    git -C lgtbot apply "$patch_file"
fi
init_dependency() {
    local parent=$1 path=$2 mirror=$3 dest="$1/$2"
    local commit
    commit=$(git -C "$parent" ls-tree HEAD "$path" | awk '{print $3}')
    if [[ ! -e "$dest/.git" || -z "$(git -C "$dest" rev-parse --verify HEAD 2>/dev/null)" ]]; then
        if [[ -n "${LGTBOT_LOCAL_SOURCE:-}" ]]; then
            git -C "$dest" init -q
            git -C "$dest" fetch -q --depth=1 "$mirror" "$commit"
            git -C "$dest" checkout -q --detach FETCH_HEAD
        else
            git -C "$parent" submodule update --init "$path"
        fi
    fi
    test "$(git -C "$dest" rev-parse HEAD)" = "$commit"
}
for dep in reproc json sqlite_modern_cpp markdown2image; do
    init_dependency lgtbot "third_party/$dep" "${LGTBOT_LOCAL_SOURCE:-}/third_party/$dep"
done
init_dependency lgtbot/third_party/markdown2image third-party/md4c "${LGTBOT_LOCAL_SOURCE:-}/third_party/markdown2image/third-party/md4c"
cmake -S lgtbot -B build/linux -G Ninja -DCMAKE_POSITION_INDEPENDENT_CODE=ON -DKUANSONG_LONG_NIGHT_ONLY=ON -DWITH_TEST=OFF -DWITH_TOOLS=OFF -DWITH_SQLITE=ON -DWITH_GLOG=OFF -DWITH_IMAGE=ON -DCMAKE_POLICY_VERSION_MINIMUM=3.5 -DCMAKE_BUILD_TYPE=Release -DCMAKE_CXX_FLAGS_RELEASE="-O1 -g0 -DNDEBUG"
cmake --build build/linux --parallel "${BUILD_JOBS:-4}" --target markdown2image kuansong_cli long_night resource_dir_long_night
cmake -S players -B build/linux-players -G Ninja
cmake --build build/linux-players
c++ -std=c++20 -O2 -Ithird_party state/games/long_night/vision/pool_reader.cpp -lpng -o build/linux/pool_reader
