"""Shared entity helpers for the Solar Manager integration."""
from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN


def gateway_device_info(entry_id: str, smid: str) -> DeviceInfo:
    """Device info of the Solar Manager gateway."""
    return DeviceInfo(
        identifiers={(DOMAIN, entry_id)},
        name=f"Solar Manager {smid}",
        manufacturer="Solar Manager AG",
        model="Solar Manager Gateway",
        configuration_url="https://solarmanager.ch",
    )


def device_info(entry_id: str, device: dict[str, Any]) -> DeviceInfo:
    """Device info of one device connected to the gateway."""
    return DeviceInfo(
        identifiers={(DOMAIN, f"{entry_id}_{device['_id']}")},
        name=device["name"],
        manufacturer="Solar Manager AG",
        model=device["model"],
    )


def live_values(realtime_data: dict[str, Any] | None, device_id: str) -> dict[str, Any]:
    """Live values of one device from the realtime coordinator."""
    if not isinstance(realtime_data, dict):
        return {}
    return (realtime_data.get("devices") or {}).get(device_id) or {}
