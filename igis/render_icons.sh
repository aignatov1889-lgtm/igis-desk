#!/usr/bin/env bash
# Renders the PNGs the build uses from the SVG masters in this folder.
#   icon.svg     -> icon.png      (Windows and in-app icon: the tile fills the canvas)
#                -> icon-mac.png  (macOS Dock icon: Apple's 824 px tile on a 1024 px canvas, soft shadow)
#   tray-mac.svg -> tray-mac.png  (macOS menu bar glyph, drawn by the system as a template: only its shape counts)
# Needs rsvg-convert (librsvg). Run it after editing an SVG, then commit the PNGs.
set -euo pipefail
cd "$(dirname "$0")"

body() { sed -e '1d' -e '$d' icon.svg; }   # everything between <svg ...> and </svg>

scaled() {  # scaled <factor> [extra defs] [filter attribute for the tile]
  local s="$1"
  printf '<svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">\n'
  printf '<g transform="translate(512 512) scale(%s) translate(-512 -512)">\n' "$s"
  body
  printf '</g>\n</svg>\n'
}

# Windows / generic: tile 960 px (the master tile is 896 px wide).
scaled 1.0714 | rsvg-convert -w 1024 -h 1024 -o icon.png

# macOS: tile 824 px with a soft drop shadow under it.
scaled 0.9196 \
  | sed -e 's|<defs>|<defs><filter id="shadow" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="12" stdDeviation="14" flood-color="#000" flood-opacity="0.32"/></filter>|' \
        -e 's|<rect x="64" y="64" width="896" height="896" rx="200" fill="url(#bg)"/>|<rect x="64" y="64" width="896" height="896" rx="200" fill="url(#bg)" filter="url(#shadow)"/>|' \
  | rsvg-convert -w 1024 -h 1024 -o icon-mac.png

rsvg-convert -w 72 -h 72 tray-mac.svg -o tray-mac.png
ls -l icon.png icon-mac.png tray-mac.png
