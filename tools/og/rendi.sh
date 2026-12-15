#!/usr/bin/env bash
# Anteprima social del sito (1200×630, #31): HTML → PNG con Chrome senza interfaccia → docs/assets/og.png
set -euo pipefail
cd "$(dirname "$0")/../.."
LAVORO=.lavoro/og-sito; mkdir -p "$LAVORO"
CHROME=$(command -v google-chrome || command -v chromium || command -v chromium-browser)
"$CHROME" --headless=new --disable-gpu --no-sandbox --hide-scrollbars --force-device-scale-factor=1 \
  --window-size=1200,630 --screenshot="$LAVORO/og.png" "file://$PWD/tools/og/og-sito.html" 2>/dev/null
convert "$LAVORO/og.png" -strip -define png:compression-level=9 docs/assets/og.png
echo "scritto docs/assets/og.png"
