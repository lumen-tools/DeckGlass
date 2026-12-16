#!/bin/bash
# Compiles converted presets with the same ReShade effect compiler gamescope uses
# (Joshua-Ashton/reshade at the commit gamescope pins), with gamescope's macros.
# gamescope rejects an effect on any compiler message, so every message is a failure.
#   tests/gamescope-fx/check.sh <work-dir> <preset.slangp>...
# Each preset is converted the way Decky Glass does it (here with pixel size 4).
set -euo pipefail
cd "$(dirname "$0")/../.."
WORK=$1; shift
RESHADE_REF=696b14cd6006ae9ca174e6164450619ace043283        # gamescope src/reshade
SPIRV_HEADERS_REF=d790ced752b5bfc06b6988baadef6eb2d16bdf96  # gamescope thirdparty/SPIRV-Headers
mkdir -p "$WORK"
fetch() {  # repo ref dir
  [ -d "$3/.git" ] && return
  git init -q "$3"; git -C "$3" remote add origin "$1"
  git -C "$3" fetch -q --depth 1 origin "$2"; git -C "$3" checkout -q FETCH_HEAD
}
fetch https://github.com/Joshua-Ashton/reshade "$RESHADE_REF" "$WORK/reshade"
fetch https://github.com/KhronosGroup/SPIRV-Headers "$SPIRV_HEADERS_REF" "$WORK/spirv-headers"
if [ ! -x "$WORK/fxcheck" ]; then
  S="$WORK/reshade/source"
  g++ -std=c++20 -O1 -w -include cstring -I "$WORK/reshade/include" -I "$S" \
    -I "$WORK/spirv-headers/include/spirv/unified1" tests/gamescope-fx/fxcheck.cpp \
    "$S"/effect_codegen_spirv.cpp "$S"/effect_expression.cpp "$S"/effect_lexer.cpp "$S"/effect_parser_exp.cpp \
    "$S"/effect_parser_stmt.cpp "$S"/effect_preprocessor.cpp "$S"/effect_symbol_table.cpp -o "$WORK/fxcheck"
fi
fail=0
for p in "$@"; do
  args=(--pixel-size 4)
  if ! python3 -m slangfx "$p" -o "$WORK/test.fx" "${args[@]}" > "$WORK/convert.log" 2>&1; then
    echo "::error::convert failed: $p"; cat "$WORK/convert.log"; fail=1; continue
  fi
  if out=$("$WORK/fxcheck" "$WORK/test.fx" 2>&1); then
    echo "ok   $(basename "$(dirname "$p")")/$(basename "$p")"
  else
    echo "::error::gamescope would reject $p"; echo "$out" | grep -v '^TEX' | head -5; fail=1
  fi
done
exit $fail
