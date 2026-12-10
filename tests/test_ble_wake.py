"""Unit tests for BLE wake pulse helper."""

from __future__ import annotations

import sys
import types
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.bloomin8_esp32_photoframe_server_bridge.ble_wake import (
    BLE_WAKE_CHAR_UUID,
    BLE_WAKE_PAYLOAD_OFF,
    BLE_WAKE_PAYLOAD_ON,
    async_ble_wake,
)


def _install_ble_stubs(monkeypatch: pytest.MonkeyPatch, ble_device, client):
    bleak_mod = types.ModuleType("bleak")
    bleak_mod.BleakClient = object

    retry_mod = types.ModuleType("bleak_retry_connector")
    retry_mod.establish_connection = AsyncMock(return_value=client)

    bt_mod = types.ModuleType("homeassistant.components.bluetooth")
    bt_mod.async_ble_device_from_address = MagicMock(return_value=ble_device)

    monkeypatch.setitem(sys.modules, "bleak", bleak_mod)
    monkeypatch.setitem(sys.modules, "bleak_retry_connector", retry_mod)
    monkeypatch.setitem(sys.modules, "homeassistant.components.bluetooth", bt_mod)
    monkeypatch.setattr(sys.modules["homeassistant.components"], "bluetooth", bt_mod, raising=False)
    return retry_mod, bt_mod


@pytest.mark.asyncio
async def test_async_ble_wake_sends_pulse_and_disconnects(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock()
    client.is_connected = True
    client.write_gatt_char = AsyncMock()
    client.disconnect = AsyncMock()
    ble_device = object()

    retry_mod, bt_mod = _install_ble_stubs(monkeypatch, ble_device, client)

    hass = MagicMock()
    ok = await async_ble_wake(hass, "aa:bb:cc:dd:ee:ff")
    assert ok is True

    bt_mod.async_ble_device_from_address.assert_called_once_with(
        hass, "AA:BB:CC:DD:EE:FF", connectable=True
    )
    retry_mod.establish_connection.assert_awaited_once()
    assert client.write_gatt_char.await_count == 2
    first_call, second_call = client.write_gatt_char.await_args_list
    assert first_call.args == (BLE_WAKE_CHAR_UUID, BLE_WAKE_PAYLOAD_ON)
    assert first_call.kwargs == {"response": False}
    assert second_call.args == (BLE_WAKE_CHAR_UUID, BLE_WAKE_PAYLOAD_OFF)
    assert second_call.kwargs == {"response": False}
    client.disconnect.assert_awaited_once()


@pytest.mark.asyncio
async def test_async_ble_wake_returns_false_when_device_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _install_ble_stubs(monkeypatch, None, MagicMock())
    assert await async_ble_wake(MagicMock(), "AA:BB:CC:DD:EE:FF") is False
