#!/usr/bin/env bash
#
# Build BeebAsm 1.11 from its source, for CI. PROBE5's BBC half needs it.
# usage: scripts/install-beebasm.sh BIN_DIRPATH
set -euo pipefail

bin_dirpath="${1:?usage: install-beebasm.sh BIN_DIRPATH}"
commit=0015cbf7cf0c74954fa7003dd2f511ba204809f6    # the tag v1.11

work_dirpath="$(mktemp -d)"
trap 'rm -rf "$work_dirpath"' EXIT
git init -q "$work_dirpath"
git -C "$work_dirpath" fetch -q --depth 1 https://github.com/stardot/beebasm.git "$commit"
git -C "$work_dirpath" checkout -q FETCH_HEAD
mkdir -p "$bin_dirpath"
# Not with its makefile, which makes every warning an error, so that a newer compiler than
# its authors used can't build it.
"${CXX:-c++}" -std=c++11 -O2 -w -o "$bin_dirpath/beebasm" "$work_dirpath"/src/*.cpp
