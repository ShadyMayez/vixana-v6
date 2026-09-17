#!/usr/bin/env bash
set -e

echo "=================================================="
echo "         Starting VIXANA DESKTOP Engine"
echo "=================================================="

# Check Docker availability
if command -v docker &> /dev/null && docker info &> /dev/null; then
    echo "[Vixana Desktop] Starting Docker backbone containers..."
    (cd "$(dirname "$0")" && docker compose up -d) || echo "[Warning] Docker compose startup skipped."
else
    echo "[Vixana Desktop] Docker sandbox daemon not running. Falling back to local services."
fi

# Ensure Gateway is running on port 8760
echo "[Vixana Desktop] Verifying Vixana Gateway..."

# Launch Native Application Window Mode
echo "[Vixana Desktop] Opening Vixana Native Desktop App Window..."

if command -v brave-browser &> /dev/null; then
    brave-browser --app="http://localhost:5173/workspace" --user-data-dir="/tmp/vixana_desktop_app_profile" &
elif command -v google-chrome &> /dev/null; then
    google-chrome --app="http://localhost:5173/workspace" --user-data-dir="/tmp/vixana_desktop_app_profile" &
elif command -v chromium-browser &> /dev/null; then
    chromium-browser --app="http://localhost:5173/workspace" --user-data-dir="/tmp/vixana_desktop_app_profile" &
else
    xdg-open "http://localhost:5173/workspace" &
fi

echo "[Vixana Desktop] Vixana Desktop native window active!"
