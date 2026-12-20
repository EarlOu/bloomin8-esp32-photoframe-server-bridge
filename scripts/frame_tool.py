"""CLI helper for inspecting and configuring a Bloomin8 28.5" (EL285TW2) frame."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

# Allow importing converter directly from repo root
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "custom_components" / "bloomin8_esp32_photoframe_server_bridge"))

from converter import EL285TW2_HEIGHT, EL285TW2_WIDTH, image_to_el285tw2  # noqa: E402

# Same as the integration: a frame reporting firmware newer than 2.6.1 gets the
# server's epdgz (4-bit palette indices) instead of a PNG
PHOTOFRAME_FIRMWARE_VERSION = "2.25.0"


def cmd_info(args: argparse.Namespace) -> None:
    for path in ("/deviceInfo", "/upstream/pull_settings"):
        r = requests.get(f"http://{args.frame_ip}{path}", timeout=10)
        print(f"GET {path} -> HTTP {r.status_code}\n{r.text}\n")


def cmd_push(args: argparse.Namespace) -> None:
    url = f"{args.server_url.rstrip('/')}/image"
    headers = {
        "Authorization": f"Bearer {args.server_token}",
        "X-Display-Width": str(EL285TW2_WIDTH),
        "X-Display-Height": str(EL285TW2_HEIGHT),
        "X-Display-Orientation": args.orientation,
        "X-Firmware-Version": PHOTOFRAME_FIRMWARE_VERSION,
    }
    r = requests.get(url, headers=headers, timeout=120)
    r.raise_for_status()
    raw = image_to_el285tw2(r.content)
    up = requests.post(
        f"http://{args.frame_ip}/image/dataUpload",
        params={"filename": args.filename},
        files={"dithered_image": (args.filename, raw, "application/octet-stream")},
        timeout=60,
    )
    print(f"POST /image/dataUpload -> HTTP {up.status_code}: {up.text[:200]}")
    up.raise_for_status()


def cmd_set_pull(args: argparse.Namespace) -> None:
    wake_utc = (datetime.now(timezone.utc) + timedelta(minutes=args.delay_minutes)).replace(
        microsecond=0
    )
    cron_iso = wake_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    payload = {
        "upstream_on": True,
        "upstream_url": args.upstream_url.rstrip("/"),
        "token": args.access_token,
        "cron_time": cron_iso,
    }
    r = requests.put(
        f"http://{args.frame_ip}/upstream/pull_settings",
        json=payload,
        timeout=10,
    )
    print(f"PUT /upstream/pull_settings (cron_time={cron_iso}) -> HTTP {r.status_code}: {r.text}")
    r.raise_for_status()


def cmd_disable_pull(args: argparse.Namespace) -> None:
    payload = {"upstream_on": False}
    r = requests.put(
        f"http://{args.frame_ip}/upstream/pull_settings",
        json=payload,
        timeout=10,
    )
    print(f"PUT /upstream/pull_settings (upstream_on=False) -> HTTP {r.status_code}: {r.text}")
    r.raise_for_status()


def main() -> None:
    parser = argparse.ArgumentParser(description='Bloomin8 28.5" frame CLI helper')
    parser.add_argument("--frame-ip", required=True, help="Bloomin8 frame IP address")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("info", help="Query /deviceInfo and /upstream/pull_settings")

    p_push = sub.add_parser("push", help="Fetch dithered PNG from server and upload to frame")
    p_push.add_argument("--server-url", required=True, help="esp32-photoframe-server base URL")
    p_push.add_argument("--server-token", required=True)
    p_push.add_argument("--orientation", default="portrait", choices=["portrait", "landscape"])
    p_push.add_argument("--filename", default="photoframe.bin")

    p_pull = sub.add_parser("set-pull", help="Configure Schedule Pull on the frame")
    p_pull.add_argument(
        "--upstream-url",
        required=True,
        help="Bridge base URL, e.g. http://<ha-ip>:8123/api/bloomin8_esp32_photoframe_server_bridge",
    )
    p_pull.add_argument("--access-token", required=True)
    p_pull.add_argument("--delay-minutes", type=int, default=3)

    sub.add_parser("disable-pull", help="Disable Schedule Pull (upstream_on=false) on the frame")

    args = parser.parse_args()
    if args.cmd == "info":
        cmd_info(args)
    elif args.cmd == "push":
        cmd_push(args)
    elif args.cmd == "set-pull":
        cmd_set_pull(args)
    elif args.cmd == "disable-pull":
        cmd_disable_pull(args)


if __name__ == "__main__":
    main()
