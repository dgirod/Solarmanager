"""Number platform for Solar Manager: inverter power limit.

The inverter has no operating mode in the API, only an active power limit
(``PUT /v1/control/inverter/{sensorId}`` with ``activePowerLimit`` 0-100 %).
The current value is read back from ``devices[].targetPercent``.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api.client import SolarManagerApiError, SolarManagerClient
from .const import DOMAIN, TYPE_INVERTER
from .coordinator import SolarManagerRealtimeCoordinator
from .helpers import PendingValue, device_info, live_values


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up a power limit for each inverter."""
    data = hass.data[DOMAIN][entry.entry_id]
    entities = [
        SolarManagerInverterLimit(
            data["realtime"], data["client"], device,
            device_info(entry.entry_id, device), entry.entry_id,
        )
        for device in data["sensors"].data or []
        if device["type"] == TYPE_INVERTER
    ]
    async_add_entities(entities)


class SolarManagerInverterLimit(CoordinatorEntity, NumberEntity):
    """Active power limit of an inverter in percent."""

    _attr_has_entity_name = True
    _attr_name = "Power Limit"
    _attr_icon = "mdi:solar-power-variant"
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self,
        realtime: SolarManagerRealtimeCoordinator,
        client: SolarManagerClient,
        device: dict[str, Any],
        dev_info: DeviceInfo,
        entry_id: str,
    ) -> None:
        super().__init__(realtime)
        self._client = client
        self._device_id = device["_id"]
        self._device_info = dev_info
        self._attr_unique_id = f"{entry_id}_{self._device_id}_power_limit"
        self._pending = PendingValue()

    @property
    def device_info(self) -> DeviceInfo:
        return self._device_info

    def _actual_value(self) -> float | None:
        return live_values(self.coordinator.data, self._device_id).get("targetPercent")

    @property
    def native_value(self) -> float | None:
        return self._pending.value if self._pending.active else self._actual_value()

    @callback
    def _handle_coordinator_update(self) -> None:
        if self.coordinator.last_update_success:
            self._pending.resolve(self._actual_value())
        super()._handle_coordinator_update()

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        live = live_values(self.coordinator.data, self._device_id)
        if "limitType" not in live:
            return None
        return {"limit_type": live["limitType"]}

    async def async_set_native_value(self, value: float) -> None:
        percent = int(round(value))
        try:
            await self._client.set_inverter_power_limit(self._device_id, percent)
        except SolarManagerApiError as err:
            raise HomeAssistantError(f"Could not set {self.entity_id}: {err}") from err
        self._pending.start(percent)
        self.async_write_ha_state()
