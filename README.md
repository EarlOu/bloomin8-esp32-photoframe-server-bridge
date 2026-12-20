# Bloomin8 ESP32 PhotoFrame Server Bridge

Home Assistant custom component that bridges [`aitjcize/esp32-photoframe-server`](https://github.com/aitjcize/esp32-photoframe-server) to a **Bloomin8 28.5" (`EL285TW2`)** Spectra 6 e-ink frame using the frame's **Schedule Pull** self-wakeup and direct **4-bit raw dithered upload** (`/image/dataUpload`).

## How it works

1. The Bloomin8 frame wakes on schedule and calls `GET /api/bloomin8_esp32_photoframe_server_bridge/eink_pull`.
2. The bridge responds immediately with `status: 204` + `next_cron_time` (so Schedule Pull does **not** draw a JPEG).
3. The bridge fetches the pre-dithered `2160 × 3060` Spectra 6 picture (including any overlays) from `esp32-photoframe-server` in its `epdgz` format (gzipped 4-bit palette indices, what the ESP32 frames themselves consume), remaps the nibbles to the `EL285TW2` colour codes (`3,304,800` bytes raw), and `POST`s it to `http://<frame-ip>/image/dataUpload` (**single draw per wake**). A server too old to send `epdgz` answers with a PNG, which is decoded and quantized instead.

## Installation

### HACS (Custom Repository)

1. Open HACS in Home Assistant → **Custom repositories**.
2. Add `https://github.com/EarlOu/bloomin8-esp32-photoframe-server-bridge` as an **Integration**.
3. Install **Bloomin8 ESP32 PhotoFrame Server Bridge** and restart Home Assistant.

### Manual

Copy `custom_components/bloomin8_esp32_photoframe_server_bridge` into your Home Assistant `/config/custom_components/` directory (or run `HA_HOST=root@<ha-ip> ./scripts/deploy.sh`), then restart Home Assistant.

## Configuration

Add the following to your Home Assistant `configuration.yaml`:

```yaml
bloomin8_esp32_photoframe_server_bridge:
  frame_ip: "192.168.1.100"
  access_token: !secret bloomin8_bridge_access_token
  photoframe_url: "http://192.168.1.10:9607"
  photoframe_token: !secret photoframe_server_token
  interval_minutes: 60        # optional (1-1440, default: 60)
  width: 2160                 # optional (default: 2160)
  height: 3060                # optional (default: 3060)
  orientation: "portrait"     # optional ("portrait" | "landscape", default: "portrait")
  push_before_response: false # optional (default: false)
  bt_mac: "AA:BB:CC:DD:EE:FF" # optional: enables BLE auto-wake via HA Bluetooth
  wake_timeout: 45            # optional: seconds to wait for Wi-Fi after BLE wake (default: 45)
```

### BLE Auto-Wake Mode (optional)

If Home Assistant has Bluetooth (built-in or ESPHome Bluetooth proxy) within range of the frame, set `bt_mac` (found in `/deviceInfo`). Calling `bloomin8_esp32_photoframe_server_bridge.push_now` will automatically wake the sleeping frame over BLE, wait for Wi-Fi, update `sensor.bloomin8_battery`, and push the dithered image. This also lets you disable Schedule Pull (`upstream_on: false`) so native Bloomin8 App schedules (such as the Weather Widget) can run alongside HA time-based automations.

### Configure Schedule Pull on the Bloomin8 frame

While the frame is awake on your LAN, configure its Schedule Pull endpoint using the CLI helper:

```sh
uv run scripts/frame_tool.py \
  --frame-ip 192.168.1.100 \
  set-pull \
  --upstream-url http://<ha-ip>:8123/api/bloomin8_esp32_photoframe_server_bridge \
  --access-token "<your-access-token>" \
  --delay-minutes 3
```

## Entities & Services

- `button.bloomin8_next_image`: One-tap button to fetch the next image and push it to the frame (auto-wakes via BLE if `bt_mac` is configured).
- `sensor.bloomin8_battery`: Battery percentage reported by the frame on each `/eink_pull` or BLE wake.
- `sensor.bloomin8_bridge_status`: Last upload status (`idle`, `ok`, `server_error_*`, `frame_error_*`, `error: *`) with `last_pull`, `next_cron_time`, and `interval_minutes` attributes.
- Service `bloomin8_esp32_photoframe_server_bridge.push_now`: Fetch a dithered image and push it to the frame (auto-wakes via BLE if `bt_mac` is configured).
- Service `bloomin8_esp32_photoframe_server_bridge.wake`: Wake the frame via BLE and wait until its HTTP API is reachable.

## Development & Tests

```sh
uv run pytest --cov=custom_components/bloomin8_esp32_photoframe_server_bridge --cov-report=term-missing
uv run ruff check .
```

## License

MIT
