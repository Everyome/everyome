#!/usr/bin/env bash
# Intent: assemble the everyome.app site into one folder (default _site) from site/ plus files the repository
# already keeps, so the logo, fonts, favicon and install.sh are never copied by hand and the version shown is
# always the one in everyome/__init__.py. Used by .github/workflows/pages.yml and for previewing locally.
set -euo pipefail
cd "$(dirname "$0")/.."
OUT="${1:-_site}"
rm -rf "$OUT" && mkdir -p "$OUT/brand" "$OUT/fonts"

VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' everyome/__init__.py)
sed "s/{{VERSION}}/$VERSION/g" site/index.html > "$OUT/index.html"
cp site/style.css site/CNAME "$OUT/"
cp docs/brand/*.svg docs/brand/everyome_social_preview_1280x640.png "$OUT/brand/"
cp everyome/static/favicon.svg everyome/static/favicon.ico everyome/static/icon-512.png "$OUT/"
cp everyome/static/icon-512.png "$OUT/apple-touch-icon.png"
for f in ibm-plex-sans-latin-400-normal ibm-plex-sans-latin-500-normal ibm-plex-mono-latin-400-normal \
         ibm-plex-mono-latin-500-normal jetbrains-mono-latin-400-normal jetbrains-mono-latin-700-normal; do
  cp "everyome/static/fonts/$f.woff2" "$OUT/fonts/"; done
cp everyome/static/fonts/{ibm-plex-sans,ibm-plex-mono,jetbrains-mono}-LICENSE "$OUT/fonts/"
# The colour schemes are the app's house styles, written from themes.json so the site and app always match.
python3 site/schemes.py "$OUT"
# `curl -fsSL https://everyome.app/install.sh | bash` serves the same script as the repository's main branch.
cp install.sh "$OUT/install.sh"
echo "Built $OUT (Everyome $VERSION)"
