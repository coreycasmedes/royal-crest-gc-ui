#!/usr/bin/env bash
# Converts the Blender frames in .tour-assets/render-tudor/{wide,tall}/ (or the folder given as the
# first argument) to the WebP files the page plays:
# src/assets/tour/frames/wide (1600x900, landscape screens) and tall (608x1080, portrait screens).
# Needs cwebp (brew install webp).
set -euo pipefail
cd "$(dirname "$0")/../.."
src=${1:-.tour-assets/render-tudor}

for variant in wide tall; do
  out=src/assets/tour/frames/$variant
  rm -rf "$out"
  mkdir -p "$out"
  for png in "$src"/$variant/frame_*.png; do
    [ -s "$png" ] || continue  # the frame Blender is still rendering
    n=$(basename "$png" .png | sed 's/frame_//')
    cwebp -quiet -q 78 -m 6 "$png" -o "$out/$n.webp"
  done
  echo "$variant: $(ls "$out" | wc -l | tr -d ' ') frames, $(du -sh "$out" | cut -f1)"
done
