"""Bloomin8 28.5" (EL285TW2) <-> esp32-photoframe-server bridge for Home Assistant."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import aiohttp
import voluptuous as vol
from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.discovery import async_load_platform
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from .converter import EL285TW2_HEIGHT, EL285TW2_WIDTH, png_to_el285tw2

_LOGGER = logging.getLogger(__name__)

DOMAIN = "bloomin8_esp32_photoframe_server_bridge"
SIGNAL_UPDATE = f"{DOMAIN}_update"

CONF_FRAME_IP = "frame_ip"
CONF_ACCESS_TOKEN = "access_token"
CONF_PHOTOFRAME_URL = "photoframe_url"
CONF_PHOTOFRAME_TOKEN = "photoframe_token"
CONF_INTERVAL_MINUTES = "interval_minutes"
CONF_WIDTH = "width"
CONF_HEIGHT = "height"
CONF_ORIENTATION = "orientation"
CONF_PUSH_BEFORE_RESPONSE = "push_before_response"

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Required(CONF_FRAME_IP): cv.string,
                vol.Required(CONF_ACCESS_TOKEN): cv.string,
                vol.Required(CONF_PHOTOFRAME_URL): cv.string,
                vol.Required(CONF_PHOTOFRAME_TOKEN): cv.string,
                vol.Optional(CONF_INTERVAL_MINUTES, default=60): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=1440)
                ),
                vol.Optional(CONF_WIDTH, default=EL285TW2_WIDTH): cv.positive_int,
                vol.Optional(CONF_HEIGHT, default=EL285TW2_HEIGHT): cv.positive_int,
                vol.Optional(CONF_ORIENTATION, default="portrait"): vol.In(
                    ["portrait", "landscape"]
                ),
                vol.Optional(CONF_PUSH_BEFORE_RESPONSE, default=False): cv.boolean,
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)


class Bloomin8BridgeCoordinator:
    """Handles fetching dithered PNGs from esp32-photoframe-server and pushing to Bloomin8."""

    def __init__(self, hass: HomeAssistant, conf: dict[str, Any]) -> None:
        self.hass = hass
        self.frame_ip: str = conf[CONF_FRAME_IP]
        self.access_token: str = conf[CONF_ACCESS_TOKEN]
        self.photoframe_url: str = conf[CONF_PHOTOFRAME_URL].rstrip("/")
        self.photoframe_token: str = conf[CONF_PHOTOFRAME_TOKEN]
        self.interval_minutes: int = conf[CONF_INTERVAL_MINUTES]
        self.width: int = conf[CONF_WIDTH]
        self.height: int = conf[CONF_HEIGHT]
        self.orientation: str = conf[CONF_ORIENTATION]
        self.push_before_response: bool = conf[CONF_PUSH_BEFORE_RESPONSE]

        self.battery: int | None = None
        self.last_pull: str | None = None
        self.last_upload_status: str = "idle"
        self.next_cron_time: str | None = None
        self._push_lock = asyncio.Lock()

    def compute_next_cron_time(self, now: datetime | None = None) -> str:
        """Return next wake time as UTC ISO 8601 string."""
        now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        next_utc = (now_utc + timedelta(minutes=self.interval_minutes)).replace(microsecond=0)
        iso = next_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        self.next_cron_time = iso
        return iso

    async def async_fetch_and_push(self, filename: str = "photoframe.bin") -> bool:
        """Fetch dithered PNG from esp32-photoframe-server, pack 4-bit, and POST to frame."""
        if self._push_lock.locked():
            _LOGGER.warning("Bloomin8 push already in progress, skipping duplicate")
            return False

        async with self._push_lock:
            session = async_get_clientsession(self.hass)
            img_url = f"{self.photoframe_url}/image"
            headers = {
                "Authorization": f"Bearer {self.photoframe_token}",
                "X-Display-Width": str(self.width),
                "X-Display-Height": str(self.height),
                "X-Display-Orientation": self.orientation,
            }
            try:
                _LOGGER.info("Fetching dithered PNG from %s", img_url)
                async with session.get(
                    img_url, headers=headers, timeout=aiohttp.ClientTimeout(total=120)
                ) as resp:
                    if resp.status != 200:
                        body = await resp.text()
                        _LOGGER.error(
                            "esp32-photoframe-server returned HTTP %s: %s",
                            resp.status,
                            body[:300],
                        )
                        self.last_upload_status = f"server_error_{resp.status}"
                        async_dispatcher_send(self.hass, SIGNAL_UPDATE)
                        return False
                    png_bytes = await resp.read()

                _LOGGER.info(
                    "Fetched %d-byte PNG; packing to EL285TW2 4-bit format",
                    len(png_bytes),
                )
                raw_bytes = await self.hass.async_add_executor_job(
                    png_to_el285tw2, png_bytes, self.width, self.height
                )

                upload_url = f"http://{self.frame_ip}/image/dataUpload"
                form = aiohttp.FormData()
                form.add_field(
                    "dithered_image",
                    raw_bytes,
                    filename=filename,
                    content_type="application/octet-stream",
                )
                _LOGGER.info(
                    "Uploading %d bytes to %s?filename=%s",
                    len(raw_bytes),
                    upload_url,
                    filename,
                )
                async with session.post(
                    upload_url,
                    params={"filename": filename},
                    data=form,
                    timeout=aiohttp.ClientTimeout(total=60),
                ) as up_resp:
                    up_text = await up_resp.text()
                    if up_resp.status == 200:
                        _LOGGER.info("Bloomin8 upload succeeded (HTTP 200): %s", up_text[:200])
                        self.last_upload_status = "ok"
                        async_dispatcher_send(self.hass, SIGNAL_UPDATE)
                        return True
                    _LOGGER.error(
                        "Bloomin8 upload failed (HTTP %s): %s",
                        up_resp.status,
                        up_text[:200],
                    )
                    self.last_upload_status = f"frame_error_{up_resp.status}"
                    async_dispatcher_send(self.hass, SIGNAL_UPDATE)
                    return False
            except Exception as err:  # noqa: BLE001
                _LOGGER.exception("Bloomin8 fetch/push failed: %s", err)
                self.last_upload_status = f"error: {type(err).__name__}"
                async_dispatcher_send(self.hass, SIGNAL_UPDATE)
                return False


class Bloomin8PullView(HomeAssistantView):
    """Handles GET /api/<domain>/eink_pull from the Bloomin8 frame."""

    url = "/api/bloomin8_esp32_photoframe_server_bridge/eink_pull"
    name = "api:bloomin8_esp32_photoframe_server_bridge:eink_pull"
    requires_auth = False

    def __init__(self, coordinator: Bloomin8BridgeCoordinator) -> None:
        self._coord = coordinator

    async def get(self, request: web.Request) -> web.Response:
        token = request.headers.get("X-Access-Token", "")
        if token != self._coord.access_token:
            _LOGGER.warning("Rejected /eink_pull with invalid X-Access-Token")
            return web.json_response({"status": 401, "message": "Unauthorized"}, status=401)

        device_id = request.query.get("device_id", "")
        pull_id = request.query.get("pull_id", "")
        batt_str = request.query.get("battery")
        if batt_str is not None:
            try:
                self._coord.battery = int(batt_str)
            except ValueError:
                pass

        self._coord.last_pull = datetime.now(timezone.utc).isoformat()
        next_cron = self._coord.compute_next_cron_time()
        _LOGGER.info(
            "Received /eink_pull device_id=%s pull_id=%s battery=%s -> next_cron=%s",
            device_id,
            pull_id,
            self._coord.battery,
            next_cron,
        )
        async_dispatcher_send(self._coord.hass, SIGNAL_UPDATE)

        if self._coord.push_before_response:
            await self._coord.async_fetch_and_push()
        else:
            self._coord.hass.async_create_task(self._coord.async_fetch_and_push())

        return web.json_response(
            {
                "status": 204,
                "message": "Pushing dithered image directly",
                "data": {"next_cron_time": next_cron},
            }
        )


class Bloomin8SignalView(HomeAssistantView):
    """Handles GET /api/<domain>/eink_signal from the Bloomin8 frame."""

    url = "/api/bloomin8_esp32_photoframe_server_bridge/eink_signal"
    name = "api:bloomin8_esp32_photoframe_server_bridge:eink_signal"
    requires_auth = False

    def __init__(self, coordinator: Bloomin8BridgeCoordinator) -> None:
        self._coord = coordinator

    async def get(self, request: web.Request) -> web.Response:
        token = request.headers.get("X-Access-Token", "")
        if token != self._coord.access_token:
            return web.json_response({"status": 401, "message": "Unauthorized"}, status=401)
        _LOGGER.info("Received /eink_signal query=%s", dict(request.query))
        return web.json_response({"status": 200, "message": "ok"})


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the bloomin8_esp32_photoframe_server_bridge component."""
    if DOMAIN not in config:
        return True

    coord = Bloomin8BridgeCoordinator(hass, config[DOMAIN])
    hass.data[DOMAIN] = coord

    hass.http.register_view(Bloomin8PullView(coord))
    hass.http.register_view(Bloomin8SignalView(coord))

    async def handle_push_now(call: ServiceCall) -> None:
        await coord.async_fetch_and_push()

    hass.services.async_register(DOMAIN, "push_now", handle_push_now)

    hass.async_create_task(async_load_platform(hass, "sensor", DOMAIN, {}, config))
    return True
