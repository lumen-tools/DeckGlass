#!/bin/bash
# Build an installable Decky zip:
#   ./package.sh <path-to-libretro-slang-shaders> [path-to-unpacked-retro-crisis-release] [path-to-lola-retro-repo]
# The second path is the folder that contains "retro crisis/", the third a checkout of
# https://github.com/zoran123456/lola-retro (its shaders/lola-retro folder is bundled without the HDR presets).
set -euo pipefail
cd "$(dirname "$0")"
# Folder inside the zip: the plugin's technical name. It stays "DeckGlass" after the rename to Decky Glass
# (1.6.0): Decky keys the settings directory by this folder, so an update keeps every setting.
NAME=DeckGlass
ZIP_NAME=Decky-Glass
VER=$(python3 -c 'import json;print(json.load(open("package.json"))["version"])')
STAGE=$(mktemp -d)/$NAME
mkdir -p "$STAGE/shaders"
pnpm run build >/dev/null
cp -r dist main.py plugin.json package.json LICENSE README.md "$STAGE/"
rm -f "$STAGE/dist/"*.map
cp -r slangfx "$STAGE/"
cp -r "$1" "$STAGE/shaders/shaders_slang"
rm -rf "$STAGE/shaders/shaders_slang/"{.git,.github,bezel}
cp -r extras "$STAGE/shaders/extras"
# CRT Vibe (slang port of Vilithos' ReShade presets), from the repo folder crt-vibe/
cp -r crt-vibe "$STAGE/shaders/crt-vibe"
rm -rf "$STAGE/shaders/crt-vibe/tools"
if [ $# -ge 3 ]; then
  cp -r "$3/shaders/lola-retro" "$STAGE/shaders/lola-retro"
  # HDR presets write HDR10 themselves; gamescope's ReShade output is SDR, so they would look grey
  rm -rf "$STAGE/shaders/lola-retro/hdr"
  cp "$3/LICENSE" "$STAGE/shaders/lola-retro/LICENSE"
fi
if [ $# -ge 2 ]; then
  mkdir -p "$STAGE/shaders/rc"
  cp -r "$2/retro crisis" "$STAGE/shaders/rc/"
  [ -f "$2/LICENSE" ] && cp "$2/LICENSE" "$STAGE/shaders/rc/LICENSE"
fi
find "$STAGE/shaders" \( -name '__MACOSX' -o -name '._*' -o -name '.DS_Store' \) -prune -exec rm -rf {} +
find "$STAGE" -name '__pycache__' -type d -prune -exec rm -rf {} +
chmod 755 "$STAGE/slangfx/bin/"*
mkdir -p out
rm -f "out/$ZIP_NAME-$VER.zip"
(cd "$(dirname "$STAGE")" && zip -qr9 - "$NAME") > "out/$ZIP_NAME-$VER.zip"
ls -la "out/$ZIP_NAME-$VER.zip"
