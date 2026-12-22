"""Switch platform for Solar Manager: smart plugs and switches.

Only devices of type ``smartplug`` or ``switches`` get a switch. The state is
read back from ``devices[].switchState`` of the v3 data stream; on/off is sent
as ``chargingMode`` 1/2 via ``PUT /v1/control/smart-plug|switch/{sensorId}``.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchDeviceClass, SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .api.client import SolarManagerApiError, SolarManagerClient
from .const import DOMAIN, SWITCH_MODE_OFF, SWITCH_MODE_ON, TYPE_SMART_PLUG, TYPE_SWITCH
from .coordinator import SolarManagerRealtimeCoordinator
from .helpers import device_info, live_values

_LOGGER = logging.getLogger(__name__)

SWITCH_TYPES = (TYPE_SMART_PLUG, TYPE_SWITCH)


def switch_unique_id(entry_id: str, device_id: str) -> str:
    """unique_id of a device's switch (unchanged since earlier versions)."""
    return f"{entry_id}_{device_id}_switch"


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up a switch for each smart plug and switch device."""
    data = hass.data[DOMAIN][entry.entry_id]
    client: SolarManagerClient = data["client"]
    realtime: SolarManagerRealtimeCoordinator = data["realtime"]

    entities = [
        SolarManagerSwitch(
            realtime, client, device, device_info(entry.entry_id, device), entry.entry_id
        )
        for device in data["sensors"].data or []
        if device["type"] in SWITCH_TYPES
    ]
    async_add_entities(entities)


class SolarManagerSwitch(CoordinatorEntity, SwitchEntity):
    """A Solar Manager smart plug or switch."""

    _attr_has_entity_name = True
    _attr_name = None  # the device name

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
        self._is_plug = device["type"] == TYPE_SMART_PLUG
        self._device_info = dev_info
        self._attr_unique_id = switch_unique_id(entry_id, self._device_id)
        self._attr_device_class = (
            SwitchDeviceClass.OUTLET if self._is_plug else SwitchDeviceClass.SWITCH
        )

    @property
    def device_info(self) -> DeviceInfo:
        return self._device_info

    @property
    def is_on(self) -> bool | None:
        state = live_values(self.coordinator.data, self._device_id).get("switchState")
        return None if state is None else bool(state)

    async def _set(self, mode: int) -> None:
        setter = self._client.set_smart_plug_mode if self._is_plug else self._client.set_switch_mode
        try:
            await setter(self._device_id, mode)
        except SolarManagerApiError as err:
            raise HomeAssistantError(f"Could not switch {self.entity_id}: {err}") from err
        await self.coordinator.async_request_refresh()

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(SWITCH_MODE_ON)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(SWITCH_MODE_OFF)
