"""Button entities for bloomin8_esp32_photoframe_server_bridge."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import ConfigType, DiscoveryInfoType

from . import DOMAIN, Bloomin8BridgeCoordinator


async def async_setup_platform(
    hass: HomeAssistant,
    config: ConfigType,
    async_add_entities: AddEntitiesCallback,
    discovery_info: DiscoveryInfoType | None = None,
) -> None:
    """Set up Bloomin8 bridge button entities."""
    coord: Bloomin8BridgeCoordinator = hass.data[DOMAIN]
    async_add_entities([Bloomin8NextImageButton(coord)])


class Bloomin8NextImageButton(ButtonEntity):
    """Button to fetch the next photo and push it to the Bloomin8 frame."""

    _attr_name = "Bloomin8 Next Image"
    _attr_unique_id = "bloomin8_esp32_photoframe_server_bridge_next_image"
    _attr_icon = "mdi:image-refresh"

    def __init__(self, coord: Bloomin8BridgeCoordinator) -> None:
        self._coord = coord

    async def async_press(self) -> None:
        """Fetch next image from esp32-photoframe-server and push (auto-waking via BLE)."""
        await self._coord.async_fetch_and_push(auto_wake=True)
