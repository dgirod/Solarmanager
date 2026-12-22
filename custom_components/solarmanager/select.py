"""Select platform for Solar Manager: operating modes of devices.

Every select shows the device's *real* mode, read back from ``devices[].mode``
of the v3 data stream (fallback: the mode stored in the device
configuration), and sets it via ``PUT /v1|v2/control/<type>/{sensorId}``.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api.client import SolarManagerApiError, SolarManagerClient
from .const import (
    BATTERY_MODE_MAP,
    CAR_CHARGING_SYSTEM_MODE_MAP,
    DOMAIN,
    EV_CHARGER_MODE_MAP,
    HEATPUMP_MODE_MAP,
    TYPE_BATTERY,
    TYPE_CAR_CHARGER,
    TYPE_CAR_CHARGING_SYSTEM,
    TYPE_HEAT_PUMP,
    TYPE_V2X,
    TYPE_WATER_HEATER,
    V2X_MODE_MAP,
    WATER_HEATER_MODE_MAP,
)
from .coordinator import SolarManagerRealtimeCoordinator, SolarManagerSensorCoordinator
from .helpers import device_info, live_values

_LOGGER = logging.getLogger(__name__)

# How long a newly selected option is shown before the stream confirms it.
PENDING_SECONDS = 90

# Mode value as stored by the API: int, or (mode, manual sub-mode)
ModeValue = Any


@dataclass(frozen=True)
class ModeSpec:
    """How one device type's mode is shown, read back and set."""

    suffix: str                 # unique_id suffix (kept from earlier versions)
    name: str
    icon: str
    options: dict[str, ModeValue]
    config_key: str             # mode key in the device configuration
    manual_key: str | None      # sub-mode key for "manual" (battery, V2X)
    set_fn: Callable[[SolarManagerClient, str, ModeValue], Awaitable[None]]


def _with_manual(fn):
    """Adapter for modes that are (mode, manual sub-mode) tuples."""
    return lambda c, dev_id, value: fn(c, dev_id, value[0], value[1])


MODE_SPECS: dict[str, ModeSpec] = {
    TYPE_BATTERY: ModeSpec(
        "battery_mode", "Battery Mode", "mdi:battery-charging-medium",
        BATTERY_MODE_MAP, "batteryMode", "batteryManualMode",
        _with_manual(lambda c, d, m, s: c.set_battery_mode(d, m, s)),
    ),
    TYPE_CAR_CHARGER: ModeSpec(
        "ev_mode", "Charging Mode", "mdi:ev-station",
        EV_CHARGER_MODE_MAP, "chargingMode", None,
        lambda c, d, v: c.set_ev_charger_mode(d, v),
    ),
    TYPE_CAR_CHARGING_SYSTEM: ModeSpec(
        "charging_system_mode", "Charging Mode", "mdi:ev-station",
        CAR_CHARGING_SYSTEM_MODE_MAP, "carChargingSystemMode", None,
        lambda c, d, v: c.set_car_charging_system_mode(d, v),
    ),
    TYPE_V2X: ModeSpec(
        "v2x_mode", "Mode", "mdi:car-electric",
        V2X_MODE_MAP, "v2xChargingMode", "v2xManualMode",
        _with_manual(lambda c, d, m, s: c.set_v2x_mode(d, m, s)),
    ),
    TYPE_HEAT_PUMP: ModeSpec(
        "heatpump_mode", "Mode", "mdi:heat-pump",
        HEATPUMP_MODE_MAP, "heatPumpChargingMode", None,
        lambda c, d, v: c.set_heatpump_mode(d, v),
    ),
    TYPE_WATER_HEATER: ModeSpec(
        "water_heater_mode", "Mode", "mdi:water-boiler",
        WATER_HEATER_MODE_MAP, "waterHeaterMode", None,
        lambda c, d, v: c.set_water_heater_mode(d, v),
    ),
}


def option_for(spec: ModeSpec, mode: Any, manual: Any) -> str | None:
    """Translate the API's numeric mode back into an option label."""
    try:
        mode = int(mode)
    except (TypeError, ValueError):
        return None
    for label, value in spec.options.items():
        if isinstance(value, tuple):
            if value[0] != mode:
                continue
            if value[1] is None:
                return label
            try:
                if manual is not None and int(manual) == value[1]:
                    return label
            except (TypeError, ValueError):
                pass
        elif value == mode:
            return label
    return None


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up one mode select per controllable device."""
    data = hass.data[DOMAIN][entry.entry_id]
    client: SolarManagerClient = data["client"]
    realtime: SolarManagerRealtimeCoordinator = data["realtime"]
    devices: SolarManagerSensorCoordinator = data["sensors"]

    entities: list[SelectEntity] = []
    first_battery = True
    for device in devices.data or []:
        spec = MODE_SPECS.get(device["type"])
        if spec is None:
            continue
        unique_id = f"{entry.entry_id}_{device['_id']}_{spec.suffix}"
        if device["type"] == TYPE_BATTERY and first_battery:
            # Before 1.1.0 the battery select lived on the gateway with this
            # unique_id; keep it for the first battery (same entity_id).
            unique_id = f"{entry.entry_id}_battery_mode"
            first_battery = False
        entities.append(
            SolarManagerModeSelect(
                realtime, devices, client, spec, device["_id"], unique_id,
                device_info(entry.entry_id, device),
            )
        )

    async_add_entities(entities)


class SolarManagerModeSelect(CoordinatorEntity, SelectEntity):
    """Operating mode of one device, read back from the live stream."""

    _attr_has_entity_name = True

    def __init__(
        self,
        realtime: SolarManagerRealtimeCoordinator,
        devices: SolarManagerSensorCoordinator,
        client: SolarManagerClient,
        spec: ModeSpec,
        device_id: str,
        unique_id: str,
        dev_info: DeviceInfo,
    ) -> None:
        super().__init__(realtime)
        self._devices = devices
        self._client = client
        self._spec = spec
        self._device_id = device_id
        self._device_info = dev_info
        self.entity_description = SelectEntityDescription(
            key=spec.suffix, name=spec.name, icon=spec.icon
        )
        self._attr_unique_id = unique_id
        self._attr_options = list(spec.options)
        self._pending: tuple[str, float] | None = None

    @property
    def device_info(self) -> DeviceInfo:
        return self._device_info

    def _config(self) -> dict[str, Any]:
        for device in self._devices.data or []:
            if device["_id"] == self._device_id:
                return device.get("config") or {}
        return {}

    def _actual_option(self) -> str | None:
        live = live_values(self.coordinator.data, self._device_id)
        config = self._config()
        mode = live.get("mode")
        if mode is None:
            mode = config.get(self._spec.config_key)
        manual = live.get(self._spec.manual_key) if self._spec.manual_key else None
        if manual is None and self._spec.manual_key:
            manual = config.get(self._spec.manual_key)
        return option_for(self._spec, mode, manual)

    @property
    def current_option(self) -> str | None:
        actual = self._actual_option()
        if self._pending is not None:
            option, since = self._pending
            if actual == option or time.monotonic() - since > PENDING_SECONDS:
                self._pending = None
            else:
                return option
        return actual

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        live = live_values(self.coordinator.data, self._device_id)
        mode = live.get("mode", self._config().get(self._spec.config_key))
        return {"mode_value": mode} if mode is not None else None

    async def async_select_option(self, option: str) -> None:
        """Send the selected mode to the API."""
        value = self._spec.options[option]
        try:
            await self._spec.set_fn(self._client, self._device_id, value)
        except SolarManagerApiError as err:
            raise HomeAssistantError(
                f"Could not set {self.entity_id} to {option}: {err}"
            ) from err
        self._pending = (option, time.monotonic())
        self.async_write_ha_state()
