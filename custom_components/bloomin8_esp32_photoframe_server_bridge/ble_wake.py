"""BLE wake helper for Bloomin8 E-Ink frames via Home Assistant Bluetooth."""

from __future__ import annotations

import asyncio
import logging

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

# Bloomin8 GATT wake characteristic (assert 0x01 then release 0x00 without response)
BLE_WAKE_CHAR_UUID = "0000f001-0000-1000-8000-00805f9b34fb"
BLE_WAKE_PAYLOAD_ON = b"\x01"
BLE_WAKE_PAYLOAD_OFF = b"\x00"
BLE_WAKE_PULSE_GAP_SECONDS = 0.001


async def async_ble_wake(hass: HomeAssistant, bt_mac: str) -> bool:
    """Send the BLE wake pulse to a sleeping Bloomin8 frame via HA Bluetooth."""
    try:
        from bleak import BleakClient
        from bleak_retry_connector import establish_connection
        from homeassistant.components import bluetooth
    except ImportError as err:
        _LOGGER.error("Bluetooth dependencies unavailable for BLE wake: %s", err)
        return False

    mac = bt_mac.strip().upper()
    ble_device = bluetooth.async_ble_device_from_address(hass, mac, connectable=True)
    if ble_device is None:
        _LOGGER.warning("BLE device %s not found by Home Assistant Bluetooth", mac)
        return False

    _LOGGER.info("Sending BLE wake pulse to Bloomin8 (%s)", mac)
    client: BleakClient | None = None
    try:
        client = await establish_connection(BleakClient, ble_device, name=f"Bloomin8 ({mac})")
        await client.write_gatt_char(BLE_WAKE_CHAR_UUID, BLE_WAKE_PAYLOAD_ON, response=False)
        await asyncio.sleep(BLE_WAKE_PULSE_GAP_SECONDS)
        await client.write_gatt_char(BLE_WAKE_CHAR_UUID, BLE_WAKE_PAYLOAD_OFF, response=False)
        _LOGGER.info("BLE wake pulse sent to %s", mac)
        return True
    except Exception as err:  # noqa: BLE001
        _LOGGER.error("BLE wake failed for %s: %s", mac, err)
        return False
    finally:
        if client is not None and getattr(client, "is_connected", False):
            try:
                await client.disconnect()
            except Exception:  # noqa: BLE001
                pass
