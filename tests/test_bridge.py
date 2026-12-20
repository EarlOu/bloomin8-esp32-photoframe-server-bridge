"""Unit tests for bloomin8_esp32_photoframe_server_bridge coordinator, HTTP views, and sensors."""

from __future__ import annotations

import asyncio
import gzip
import json
from datetime import datetime, timezone
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from PIL import Image

from custom_components.bloomin8_esp32_photoframe_server_bridge import (
    DOMAIN,
    PHOTOFRAME_FIRMWARE_VERSION,
    Bloomin8BridgeCoordinator,
    Bloomin8PullView,
    Bloomin8SignalView,
    async_setup,
)
from custom_components.bloomin8_esp32_photoframe_server_bridge.button import (
    Bloomin8NextImageButton,
)
from custom_components.bloomin8_esp32_photoframe_server_bridge.button import (
    async_setup_platform as async_setup_button_platform,
)
from custom_components.bloomin8_esp32_photoframe_server_bridge.converter import (
    image_to_el285tw2,
)
from custom_components.bloomin8_esp32_photoframe_server_bridge.sensor import (
    Bloomin8BatterySensor,
    Bloomin8StatusSensor,
    async_setup_platform,
)


def _sample_png(width: int = 4, height: int = 2) -> bytes:
    img = Image.new("RGB", (width, height), (255, 255, 255))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_hass() -> MagicMock:
    hass = MagicMock()
    hass.data = {}
    hass.http = MagicMock()
    hass.services = MagicMock()

    async def _run_executor(fn, *args):
        return fn(*args)

    hass.async_add_executor_job = AsyncMock(side_effect=_run_executor)
    hass.async_create_task = MagicMock(side_effect=lambda coro: asyncio.create_task(coro))
    return hass


def _make_conf(**overrides) -> dict:
    base = {
        "frame_ip": "192.0.2.10",
        "access_token": "secret-pull-token",
        "photoframe_url": "http://192.0.2.20:9607/",
        "photoframe_token": "jwt-token",
        "interval_minutes": 60,
        "width": 4,
        "height": 2,
        "orientation": "portrait",
        "push_before_response": False,
    }
    base.update(overrides)
    return base


class _FakeResponse:
    def __init__(self, status: int, body: bytes | str = b"OK") -> None:
        self.status = status
        self._body = body.encode() if isinstance(body, str) else body

    async def read(self) -> bytes:
        return self._body

    async def text(self) -> str:
        return self._body.decode("utf-8", errors="replace")

    async def json(self, content_type=None):
        return json.loads(self._body.decode("utf-8"))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def test_compute_next_cron_time_utc_format() -> None:
    coord = Bloomin8BridgeCoordinator(_make_hass(), _make_conf(interval_minutes=60))
    now = datetime(2026, 11, 24, 13, 15, 30, 999999, tzinfo=timezone.utc)
    iso = coord.compute_next_cron_time(now=now)
    assert iso == "2026-11-24T14:15:30Z"
    assert coord.next_cron_time == iso


@pytest.mark.asyncio
async def test_fetch_and_push_success() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf())

    session = MagicMock()
    session.get = MagicMock(return_value=_FakeResponse(200, _sample_png(4, 2)))
    session.post = MagicMock(return_value=_FakeResponse(200, "OK"))

    with patch(
        "custom_components.bloomin8_esp32_photoframe_server_bridge.async_get_clientsession",
        return_value=session,
    ):
        ok = await coord.async_fetch_and_push("test.bin")

    assert ok is True
    assert coord.last_upload_status == "ok"
    session.get.assert_called_once()
    _, get_kwargs = session.get.call_args
    assert get_kwargs["headers"]["Authorization"] == "Bearer jwt-token"
    assert get_kwargs["headers"]["X-Display-Width"] == "4"
    assert get_kwargs["headers"]["X-Display-Height"] == "2"
    # Newer than 2.6.1, so the server answers with epdgz rather than PNG
    assert get_kwargs["headers"]["X-Firmware-Version"] == PHOTOFRAME_FIRMWARE_VERSION
    assert tuple(int(p) for p in PHOTOFRAME_FIRMWARE_VERSION.split(".")) > (2, 6, 1)
    hass.async_add_executor_job.assert_awaited_once_with(image_to_el285tw2, _sample_png(4, 2), 4, 2)

    session.post.assert_called_once()
    post_args, post_kwargs = session.post.call_args
    assert post_args[0] == "http://192.0.2.10/image/dataUpload"
    assert post_kwargs["params"] == {"filename": "test.bin"}


@pytest.mark.asyncio
async def test_fetch_and_push_takes_epdgz_from_the_server() -> None:
    """An epdgz body (what the server sends for the reported firmware) is pushed as remapped raw."""
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf())
    # 4x2 of White, Red, Blue, Green on both rows -> EL285TW2 0x24 0x67 per row
    epdgz = gzip.compress(bytes([0x13, 0x56] * 2))

    session = MagicMock()
    session.get = MagicMock(return_value=_FakeResponse(200, epdgz))
    session.post = MagicMock(return_value=_FakeResponse(200, "OK"))

    with patch(
        "custom_components.bloomin8_esp32_photoframe_server_bridge.async_get_clientsession",
        return_value=session,
    ):
        ok = await coord.async_fetch_and_push("test.bin")

    assert ok is True
    assert coord.last_upload_status == "ok"
    hass.async_add_executor_job.assert_awaited_once_with(image_to_el285tw2, epdgz, 4, 2)
    _, post_kwargs = session.post.call_args
    field = post_kwargs["data"]._fields[0]
    assert field[-1] == bytes([0x24, 0x67] * 2)


@pytest.mark.asyncio
async def test_fetch_and_push_server_error() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf())

    session = MagicMock()
    session.get = MagicMock(return_value=_FakeResponse(500, "boom"))

    with patch(
        "custom_components.bloomin8_esp32_photoframe_server_bridge.async_get_clientsession",
        return_value=session,
    ):
        ok = await coord.async_fetch_and_push()

    assert ok is False
    assert coord.last_upload_status == "server_error_500"
    session.post.assert_not_called()


@pytest.mark.asyncio
async def test_fetch_and_push_frame_error() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf())

    session = MagicMock()
    session.get = MagicMock(return_value=_FakeResponse(200, _sample_png(4, 2)))
    session.post = MagicMock(return_value=_FakeResponse(503, "busy"))

    with patch(
        "custom_components.bloomin8_esp32_photoframe_server_bridge.async_get_clientsession",
        return_value=session,
    ):
        ok = await coord.async_fetch_and_push()

    assert ok is False
    assert coord.last_upload_status == "frame_error_503"


@pytest.mark.asyncio
async def test_fetch_and_push_exception_sets_error_status() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf())

    session = MagicMock()
    session.get = MagicMock(side_effect=TimeoutError("timed out"))

    with patch(
        "custom_components.bloomin8_esp32_photoframe_server_bridge.async_get_clientsession",
        return_value=session,
    ):
        ok = await coord.async_fetch_and_push()

    assert ok is False
    assert coord.last_upload_status == "error: TimeoutError"


@pytest.mark.asyncio
async def test_fetch_and_push_skips_when_locked() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf())
    async with coord._push_lock:
        assert await coord.async_fetch_and_push() is False


@pytest.mark.asyncio
async def test_pull_view_rejects_bad_token() -> None:
    coord = Bloomin8BridgeCoordinator(_make_hass(), _make_conf())
    view = Bloomin8PullView(coord)
    req = SimpleNamespace(headers={"X-Access-Token": "wrong"}, query={})
    resp = await view.get(req)
    assert resp.status == 401


@pytest.mark.asyncio
async def test_pull_view_returns_204_and_triggers_async_push() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf(push_before_response=False))
    coord.async_fetch_and_push = AsyncMock(return_value=True)
    view = Bloomin8PullView(coord)

    req = SimpleNamespace(
        headers={"X-Access-Token": "secret-pull-token"},
        query={"device_id": "ABC", "pull_id": "p1", "battery": "42"},
    )
    resp = await view.get(req)
    assert resp.status == 200
    body = json.loads(resp.text)
    assert body["status"] == 204
    assert "image_url" not in body["data"]
    assert body["data"]["next_cron_time"].endswith("Z")
    assert coord.battery == 42
    assert coord.last_pull is not None

    # Allow scheduled task to run
    await asyncio.sleep(0)
    coord.async_fetch_and_push.assert_awaited_once()


@pytest.mark.asyncio
async def test_pull_view_push_before_response_mode() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf(push_before_response=True))
    coord.async_fetch_and_push = AsyncMock(return_value=True)
    view = Bloomin8PullView(coord)

    req = SimpleNamespace(
        headers={"X-Access-Token": "secret-pull-token"},
        query={"battery": "not-an-int"},
    )
    resp = await view.get(req)
    assert resp.status == 200
    assert coord.battery is None
    coord.async_fetch_and_push.assert_awaited_once()


@pytest.mark.asyncio
async def test_signal_view_auth_and_ok() -> None:
    coord = Bloomin8BridgeCoordinator(_make_hass(), _make_conf())
    view = Bloomin8SignalView(coord)

    bad = await view.get(SimpleNamespace(headers={}, query={}))
    assert bad.status == 401

    ok = await view.get(
        SimpleNamespace(headers={"X-Access-Token": "secret-pull-token"}, query={"success": "1"})
    )
    assert ok.status == 200


@pytest.mark.asyncio
async def test_async_setup_and_sensors() -> None:
    hass = _make_hass()
    assert await async_setup(hass, {}) is True

    conf = {DOMAIN: _make_conf()}
    assert await async_setup(hass, conf) is True
    assert DOMAIN in hass.data
    assert hass.http.register_view.call_count == 2
    assert hass.services.async_register.call_count == 2

    coord: Bloomin8BridgeCoordinator = hass.data[DOMAIN]
    coord.battery = 88
    coord.last_upload_status = "ok"
    coord.last_pull = "2026-11-24T13:00:00+00:00"
    coord.next_cron_time = "2026-11-24T14:00:00Z"

    added = []
    await async_setup_platform(hass, {}, added.extend)
    assert len(added) == 2
    batt, status = added
    assert isinstance(batt, Bloomin8BatterySensor)
    assert isinstance(status, Bloomin8StatusSensor)
    assert batt.native_value == 88
    assert status.native_value == "ok"
    assert status.extra_state_attributes["interval_minutes"] == 60

    await batt.async_added_to_hass()
    await status.async_added_to_hass()
    batt._handle_update()
    status._handle_update()
    assert batt._state_written is True
    assert status._state_written is True


@pytest.mark.asyncio
async def test_probe_device_info_updates_battery() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf())
    session = MagicMock()
    session.get = MagicMock(return_value=_FakeResponse(200, json.dumps({"battery": 77})))

    assert await coord.async_probe_device_info(session) is True
    assert coord.battery == 77


@pytest.mark.asyncio
async def test_ensure_awake_wakes_via_ble_and_polls() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf(bt_mac="AA:BB:CC:DD:EE:FF", wake_timeout=5))
    coord.wake_poll_interval = 0.0

    # First probe fails (sleeping), second probe succeeds after BLE wake
    session = MagicMock()
    session.get = MagicMock(
        side_effect=[
            TimeoutError("asleep"),
            _FakeResponse(200, json.dumps({"battery": 95})),
        ]
    )

    with patch(
        "custom_components.bloomin8_esp32_photoframe_server_bridge.async_ble_wake",
        new=AsyncMock(return_value=True),
    ) as mock_wake:
        assert await coord.async_ensure_awake(session) is True

    mock_wake.assert_awaited_once_with(hass, "AA:BB:CC:DD:EE:FF")
    assert coord.battery == 95


@pytest.mark.asyncio
async def test_fetch_and_push_sets_wake_failed_when_ble_wake_fails() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf(bt_mac="AA:BB:CC:DD:EE:FF"))

    session = MagicMock()
    session.get = MagicMock(
        side_effect=[
            _FakeResponse(200, _sample_png(4, 2)),
            TimeoutError("asleep"),
        ]
    )
    session.post = MagicMock()

    with (
        patch(
            "custom_components.bloomin8_esp32_photoframe_server_bridge.async_get_clientsession",
            return_value=session,
        ),
        patch(
            "custom_components.bloomin8_esp32_photoframe_server_bridge.async_ble_wake",
            new=AsyncMock(return_value=False),
        ),
    ):
        ok = await coord.async_fetch_and_push(auto_wake=True)

    assert ok is False
    assert coord.last_upload_status == "wake_failed"
    session.post.assert_not_called()


@pytest.mark.asyncio
async def test_next_image_button_triggers_fetch_and_push() -> None:
    hass = _make_hass()
    coord = Bloomin8BridgeCoordinator(hass, _make_conf(bt_mac="AA:BB:CC:DD:EE:FF"))
    coord.async_fetch_and_push = AsyncMock(return_value=True)
    hass.data[DOMAIN] = coord

    added = []
    await async_setup_button_platform(hass, {}, added.extend)
    assert len(added) == 1
    btn = added[0]
    assert isinstance(btn, Bloomin8NextImageButton)

    await btn.async_press()
    coord.async_fetch_and_push.assert_awaited_once_with(auto_wake=True)
