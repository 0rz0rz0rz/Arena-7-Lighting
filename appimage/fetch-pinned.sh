#!/usr/bin/env bash
# Download everything the AppImage build uses and verify each file against
# appimage/pins.sh and the lock files. Downloads are cached under
# appimage/cache/ (re-verified by sha256 on every run); the build installs
# only those verified wheels (PIP_NO_INDEX=1 + PIP_FIND_LINKS in
# build-appimage.sh).
#
#   appimage/fetch-pinned.sh <work-dir> [arch]      default arch: uname -m
#
# Leaves in <work-dir>: venv/ (python-appimage), wheels/ (the app's packages),
# base/<release file name> (Python; python-appimage reads its version from that
# name), appimagetool.AppImage and runtime. Any mismatch stops with an error.
set -euo pipefail

work="${1:?usage: fetch-pinned.sh <work-dir> [arch]}"
arch="${2:-$(uname -m)}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cache="$here/cache"
# shellcheck source=appimage/pins.sh
. "$here/pins.sh"

pin() { local name="$1_$arch"; printf '%s' "${!name:-}"; }
for kind in BASE_IMAGE APPIMAGETOOL RUNTIME; do
    [ -n "$(pin "${kind}_URL")" ] || { echo "No pinned ${kind,,} for $arch in appimage/pins.sh" >&2; exit 1; }
done

fetch() {  # url sha256 destination — cached under appimage/cache/, sha256-checked
    local url="$1" sha="$2" dest="$3" name cached
    name="${url##*/}"
    cached="$cache/$name"
    if [ ! -f "$cached" ] || ! echo "$sha  $cached" | sha256sum -c --quiet -; then
        rm -f "$cached"
        mkdir -p "$cache"
        curl -fsSL --retry 3 -o "$cached" "$url"
        echo "$sha  $cached" | sha256sum -c --quiet - \
            || { echo "Checksum mismatch: $url" >&2; rm -f "$cached"; exit 1; }
    fi
    cp "$cached" "$dest"
}

mkdir -p "$work"
export PIP_DISABLE_PIP_VERSION_CHECK=1
python3 -m venv "$work/venv"
"$work/venv/bin/pip" install --quiet --require-hashes --only-binary :all: -r "$here/build-tools.lock"

base_url="$(pin BASE_IMAGE_URL)"
base_image="$work/base/${base_url##*/}"
mkdir -p "$work/base"
fetch "$base_url" "$(pin BASE_IMAGE_SHA256)" "$base_image"
fetch "$(pin APPIMAGETOOL_URL)" "$(pin APPIMAGETOOL_SHA256)" "$work/appimagetool.AppImage"
fetch "$(pin RUNTIME_URL)" "$(pin RUNTIME_SHA256)" "$work/runtime"
chmod +x "$base_image" "$work/appimagetool.AppImage"

# Wheels for the bundled Python and this machine type; the build installs only
# from this folder. Cached under appimage/cache/wheels: pip download skips
# files already there, so every cached wheel is hash-checked against the lock.
abi="cp${PINNED_PYTHON_VERSION/./}"
platforms=()
for tag in manylinux_2_39 manylinux_2_34 manylinux_2_28 manylinux_2_17 manylinux2014; do
    platforms+=(--platform "${tag}_$arch")
done
mkdir -p "$cache/wheels" "$work/wheels"
"$work/venv/bin/pip" download --quiet --require-hashes --no-deps --only-binary :all: \
    --python-version "$PINNED_PYTHON_VERSION" --implementation cp --abi "$abi" --abi abi3 --abi none \
    "${platforms[@]}" -r "$here/requirements.lock" -d "$cache/wheels"
known="$(sed -n 's/.*--hash=sha256:\([0-9a-f]*\).*/\1/p' "$here/requirements.lock" | sort -u)"
for wheel in "$cache"/wheels/*.whl; do
    hash="$(sha256sum "$wheel" | cut -d' ' -f1)"
    grep -q "^$hash$" <<<"$known" \
        || { echo "Cached wheel not covered by requirements.lock: $wheel" >&2; exit 1; }
    cp "$wheel" "$work/wheels/"
done
echo "Verified downloads in $work (cache: $cache)"
