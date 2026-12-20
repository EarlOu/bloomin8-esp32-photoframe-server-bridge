# Architecture

This document summarizes the architecture of **Bloomin8 ESP32 PhotoFrame Server Bridge** (`bloomin8_esp32_photoframe_server_bridge`) so developers and assistants can quickly understand how the system fits together.

## Overview

The integration connects [`aitjcize/esp32-photoframe-server`](https://github.com/aitjcize/esp32-photoframe-server) (which outputs Spectra 6 dithered pictures as `epdgz`, or PNG for old frames) to a **Bloomin8 28.5" (`EL285TW2`)** e-ink frame via Home Assistant.

Two operating modes are supported:

1. **BLE Auto-Wake + HA Push Mode (Recommended for coexisting with native Bloomin8 App schedules)**
   - The frame's `/upstream/pull_settings` remains bound to Bloomin8's own cloud/app schedule (e.g. for the native Weather Widget in the morning).
   - Home Assistant automations (or `button.bloomin8_next_image` / `push_now` service) trigger image updates on demand:
     1. Fetch the pre-dithered `2160 × 3060` picture from `esp32-photoframe-server` (`/image`), reporting a firmware version newer than 2.6.1 so the server answers with `epdgz`: gzipped 4-bit palette indices (0 Black, 1 White, 2 Yellow, 3 Red, 5 Blue, 6 Green), 2 pixels/byte, high nibble left.
     2. Remap each nibble to its `EL285TW2` colour code (one higher: `0x1` Black ... `0x7` Green) with a byte lookup: `3,304,800` bytes raw, no decode or quantize. A PNG from an older server is decoded, quantized and packed instead.
     3. Probe `http://<frame-ip>/deviceInfo`; if the frame is asleep and `bt_mac` is configured, wake it via Home Assistant Bluetooth (`bleak_retry_connector`) by writing the wake pulse `0x01` → 1ms → `0x00` (`response=False`) to GATT characteristic `0000f001-0000-1000-8000-00805f9b34fb`.
     4. Poll `/deviceInfo` until Wi-Fi is online (updating `sensor.bloomin8_battery`).
     5. `POST` the packed 4-bit raw payload to `http://<frame-ip>/image/dataUpload` (**single e-ink refresh per wake**).

2. **Schedule Pull Mode (`upstream_on: true`)**
   - The frame's `/upstream/pull_settings` points to `http://<ha-ip>:8123/api/bloomin8_esp32_photoframe_server_bridge`.
   - On each scheduled wake, the frame calls `GET /api/bloomin8_esp32_photoframe_server_bridge/eink_pull`.
   - The bridge replies immediately with `status: 204` + `next_cron_time` (preventing a redundant JPEG draw) and pushes the 4-bit raw image to `/image/dataUpload`.
   - *Note*: Bloomin8's native App schedules (such as Weather Widget) use the same `/upstream/pull_settings` slot, so enabling Schedule Pull toward HA overrides native App schedules.

## Data Flow (BLE Auto-Wake Mode)

```mermaid
sequenceDiagram
    participant HA as Home Assistant (Automation / Button)
    participant Bridge as bloomin8_esp32_photoframe_server_bridge
    participant Server as esp32-photoframe-server
    participant BT as HA Bluetooth (hci0 / Proxy)
    participant Frame as Bloomin8 EL285TW2

    HA->>Bridge: push_now / button.bloomin8_next_image
    Bridge->>Server: GET /image (2160x3060 portrait, X-Firmware-Version)
    Server-->>Bridge: Spectra 6 dithered epdgz (or PNG from an old server)
    Bridge->>Bridge: image_to_el285tw2() -> 3,304,800 bytes
    Bridge->>Frame: GET /deviceInfo (probe)
    alt Frame is asleep
        Bridge->>BT: Connect bt_mac & write 0x01, 1ms, 0x00 to 0xF001
        BT-->>Frame: BLE wake pulse
        loop Poll until online (wake_timeout)
            Bridge->>Frame: GET /deviceInfo
        end
        Frame-->>Bridge: 200 JSON (battery, etc.)
    end
    Bridge->>Frame: POST /image/dataUpload (4-bit raw)
    Frame-->>Bridge: 200 OK (draws once & returns to sleep)
```

## Repository Layout

- `custom_components/bloomin8_esp32_photoframe_server_bridge/`
  - `__init__.py` — Config schema, `Bloomin8BridgeCoordinator`, HTTP views (`/eink_pull`, `/eink_signal`), services (`push_now`, `wake`), platform loading.
  - `ble_wake.py` — BLE wake pulse helper via HA Bluetooth + `bleak_retry_connector`.
  - `converter.py` — Pure `epdgz` / Spectra 6 PNG → `EL285TW2` 4-bit raw converter. `epdgz` is a nibble remap (indices `0, 1, 2, 3, 5, 6` → `0x1, 0x2, 0x3, 0x4, 0x6, 0x7`); PNG is decoded and quantized (NumPy fast path + pure Python fallback).
  - `button.py` — `Bloomin8NextImageButton` (`button.bloomin8_next_image`).
  - `sensor.py` — `Bloomin8BatterySensor` (`sensor.bloomin8_battery`) and `Bloomin8StatusSensor` (`sensor.bloomin8_bridge_status`).
  - `manifest.json`, `services.yaml` — Integration metadata and service schemas.
- `scripts/`
  - `deploy.sh` — Copies component files to HA over SSH/SCP and runs `ha core check`.
  - `frame_tool.py` — CLI helper (`info`, `push`, `set-pull`, `disable-pull`).
- `tests/` — Pytest suite with lightweight HA stubs (`conftest.py`, `test_bridge.py`, `test_converter.py`, `test_ble_wake.py`).
