"""Sensors for bloomin8_esp32_photoframe_server_bridge."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from . import DOMAIN, SIGNAL_UPDATE, Bloomin8BridgeCoordinator


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up Bloomin8 bridge sensors."""
    coord: Bloomin8BridgeCoordinator = hass.data[DOMAIN]
    async_add_entities(
        [
            Bloomin8BatterySensor(coord),
            Bloomin8StatusSensor(coord),
        ]
    )


class Bloomin8BatterySensor(SensorEntity):
    """Battery percentage reported by Bloomin8 on each /eink_pull."""

    _attr_name = "Bloomin8 Battery"
    _attr_unique_id = "bloomin8_esp32_photoframe_server_bridge_battery"
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE

    def __init__(self, coord: Bloomin8BridgeCoordinator) -> None:
        self._coord = coord

    @property
    def native_value(self) -> int | None:
        return self._coord.battery

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self._handle_update)
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()


class Bloomin8StatusSensor(SensorEntity):
    """Last upload status and metadata for Bloomin8 bridge."""

    _attr_name = "Bloomin8 Bridge Status"
    _attr_unique_id = "bloomin8_esp32_photoframe_server_bridge_status"
    _attr_icon = "mdi:image-frame"

    def __init__(self, coord: Bloomin8BridgeCoordinator) -> None:
        self._coord = coord

    @property
    def native_value(self) -> str:
        return self._coord.last_upload_status

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "last_pull": self._coord.last_pull,
            "next_cron_time": self._coord.next_cron_time,
            "interval_minutes": self._coord.interval_minutes,
        }

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_UPDATE, self._handle_update)
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
