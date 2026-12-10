"""Lightweight Home Assistant stubs so unit tests run without full HA installed."""

from __future__ import annotations

import asyncio
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

# Ensure repo root is importable
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _install_ha_stubs() -> None:
    if "homeassistant" in sys.modules:
        return

    ha = types.ModuleType("homeassistant")
    components = types.ModuleType("homeassistant.components")
    http_mod = types.ModuleType("homeassistant.components.http")
    button_mod = types.ModuleType("homeassistant.components.button")
    sensor_mod = types.ModuleType("homeassistant.components.sensor")
    const_mod = types.ModuleType("homeassistant.const")
    core_mod = types.ModuleType("homeassistant.core")
    helpers_mod = types.ModuleType("homeassistant.helpers")
    cv_mod = types.ModuleType("homeassistant.helpers.config_validation")
    aiohttp_mod = types.ModuleType("homeassistant.helpers.aiohttp_client")
    discovery_mod = types.ModuleType("homeassistant.helpers.discovery")
    dispatcher_mod = types.ModuleType("homeassistant.helpers.dispatcher")
    entity_plat_mod = types.ModuleType("homeassistant.helpers.entity_platform")
    typing_mod = types.ModuleType("homeassistant.helpers.typing")
    vol_mod = types.ModuleType("voluptuous")

    class HomeAssistantView:
        url: str = ""
        name: str = ""
        requires_auth: bool = True

    http_mod.HomeAssistantView = HomeAssistantView

    class ButtonEntity:
        _attr_name = None
        _attr_unique_id = None
        _attr_icon = None

    button_mod.ButtonEntity = ButtonEntity

    class SensorDeviceClass:
        BATTERY = "battery"

    class SensorStateClass:
        MEASUREMENT = "measurement"

    class SensorEntity:
        hass = None
        _attr_name = None
        _attr_unique_id = None
        _attr_device_class = None
        _attr_state_class = None
        _attr_native_unit_of_measurement = None
        _attr_icon = None

        def async_on_remove(self, func):
            self._unsub = func

        def async_write_ha_state(self):
            self._state_written = True

    sensor_mod.SensorDeviceClass = SensorDeviceClass
    sensor_mod.SensorStateClass = SensorStateClass
    sensor_mod.SensorEntity = SensorEntity

    const_mod.PERCENTAGE = "%"

    core_mod.HomeAssistant = object
    core_mod.ServiceCall = object
    core_mod.callback = lambda fn: fn

    cv_mod.string = str
    cv_mod.positive_int = int
    cv_mod.boolean = bool

    aiohttp_mod.async_get_clientsession = MagicMock()
    discovery_mod.async_load_platform = MagicMock(return_value=asyncio.sleep(0))
    dispatcher_mod.async_dispatcher_send = MagicMock()
    dispatcher_mod.async_dispatcher_connect = MagicMock(return_value=lambda: None)
    entity_plat_mod.AddEntitiesCallback = object
    typing_mod.ConfigType = dict
    typing_mod.DiscoveryInfoType = dict

    # Minimal voluptuous stub if voluptuous isn't installed
    try:
        import voluptuous  # noqa: F401
    except ImportError:
        vol_mod.Schema = lambda s, **kw: s
        vol_mod.Required = lambda k, **kw: k
        vol_mod.Optional = lambda k, **kw: k
        vol_mod.All = lambda *a: a
        vol_mod.Coerce = lambda t: t
        vol_mod.Range = lambda **kw: kw
        vol_mod.In = lambda v: v
        vol_mod.ALLOW_EXTRA = "ALLOW_EXTRA"
        sys.modules["voluptuous"] = vol_mod

    for name, mod in [
        ("homeassistant", ha),
        ("homeassistant.components", components),
        ("homeassistant.components.http", http_mod),
        ("homeassistant.components.button", button_mod),
        ("homeassistant.components.sensor", sensor_mod),
        ("homeassistant.const", const_mod),
        ("homeassistant.core", core_mod),
        ("homeassistant.helpers", helpers_mod),
        ("homeassistant.helpers.config_validation", cv_mod),
        ("homeassistant.helpers.aiohttp_client", aiohttp_mod),
        ("homeassistant.helpers.discovery", discovery_mod),
        ("homeassistant.helpers.dispatcher", dispatcher_mod),
        ("homeassistant.helpers.entity_platform", entity_plat_mod),
        ("homeassistant.helpers.typing", typing_mod),
    ]:
        sys.modules[name] = mod


_install_ha_stubs()
