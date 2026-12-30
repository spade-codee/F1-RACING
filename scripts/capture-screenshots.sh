#!/usr/bin/env bash
#
# Capture README screenshots from a running instance.
#
# Uses headless Chrome directly rather than Playwright or Puppeteer: the
# screenshots need no interaction beyond loading a page and waiting for the
# models to solve, and depending on a browser-automation package (plus its
# ~150 MB browser download) to take five PNGs is not a trade worth making.
#
# Usage:
#   1. Start the backend:   uvicorn app.main:app --port 8000
#   2. Start the frontend:  npm run dev
#   3. ./scripts/capture-screenshots.sh
#
# Output lands in docs/images/.

set -euo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:3000}"
OUT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/docs/images"
WIDTH="${WIDTH:-1680}"
HEIGHT="${HEIGHT:-1050}"

# Locate a Chromium-family browser.
CHROME=""
for candidate in \
  "/c/Program Files/Google/Chrome/Application/chrome.exe" \
  "/c/Program Files (x86)/Google/Chrome/Application/chrome.exe" \
  "/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
  "/c/Program Files/Microsoft/Edge/Application/msedge.exe" \
  "$(command -v google-chrome || true)" \
  "$(command -v chromium || true)" \
  "$(command -v chromium-browser || true)"; do
  if [ -n "$candidate" ] && [ -f "$candidate" ]; then CHROME="$candidate"; break; fi
done

if [ -z "$CHROME" ]; then
  echo "No Chromium-family browser found. Set CHROME=/path/to/chrome and retry." >&2
  exit 1
fi

mkdir -p "$OUT_DIR"
echo "Browser:  $CHROME"
echo "Base URL: $BASE_URL"
echo "Output:   $OUT_DIR"
echo

# page-path:output-name:settle-ms
#
# Settle times differ because the pages do different amounts of work on load.
# The simulator and strategy pages solve laps and optimise before they have
# anything to show, so they need noticeably longer than a static circuit page.
SHOTS=(
  "/:landing:6000"
  "/dashboard:dashboard:9000"
  "/telemetry:telemetry:9000"
  "/strategy:strategy:11000"
  "/circuits:circuits:9000"
  "/replay:replay:9000"
  "/race:race:9000"
  "/circuits/spa:circuit-detail:8000"
)

for shot in "${SHOTS[@]}"; do
  IFS=":" read -r path name settle <<< "$shot"
  target="$OUT_DIR/$name.png"
  echo "  → $name  ($path)"
  "$CHROME" \
    --headless=new \
    --enable-unsafe-swiftshader \
    --hide-scrollbars \
    --force-color-profile=srgb \
    --force-device-scale-factor=2 \
    --virtual-time-budget="$settle" \
    --window-size="${WIDTH},${HEIGHT}" \
    --screenshot="$(cygpath -w "$target" 2>/dev/null || echo "$target")" \
    "${BASE_URL}${path}" >/dev/null 2>&1 || echo "     (failed)"
done

echo
echo "Done. Captured:"
ls -lh "$OUT_DIR"/*.png 2>/dev/null | awk '{print "  " $9 "  " $5}'
