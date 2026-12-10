#!/usr/bin/env bash
set -euo pipefail

DOMAIN="bloomin8_esp32_photoframe_server_bridge"
HA_HOST="${HA_HOST:-root@homeassistant.local}"
SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)/custom_components/${DOMAIN}"

echo "Deploying ${DOMAIN} to ${HA_HOST}:/config/custom_components/${DOMAIN}/"
ssh "$HA_HOST" "mkdir -p /config/custom_components/${DOMAIN}"
scp "$SRC_DIR/manifest.json" "$SRC_DIR/services.yaml" "$SRC_DIR/__init__.py" \
  "$SRC_DIR/ble_wake.py" "$SRC_DIR/button.py" "$SRC_DIR/converter.py" "$SRC_DIR/sensor.py" \
  "${HA_HOST}:/config/custom_components/${DOMAIN}/"

echo "Validating HA configuration..."
ssh "$HA_HOST" "ha core check"
echo "Done! Run 'ssh $HA_HOST \"ha core restart\"' to apply."
