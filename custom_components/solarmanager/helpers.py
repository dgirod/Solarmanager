"""Shared entity helpers for the Solar Manager integration."""
from __future__ import annotations

import time
from typing import Any

from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN

# The stream needs up to about two polls to reflect a command. Until then it
# may still report the previous value, so an earlier match proves nothing.
SETTLE_SECONDS = 20
# How long a newly set value is shown if the stream never confirms it.
PENDING_SECONDS = 90


class PendingValue:
    """A value that was just sent to the API and is shown until confirmed."""

    def __init__(self) -> None:
        self.value: Any = None
        self._since: float | None = None

    @property
    def active(self) -> bool:
        return self._since is not None

    def start(self, value: Any) -> None:
        """Remember a value the API has just accepted."""
        self.value = value
        self._since = time.monotonic()

    def resolve(self, actual: Any) -> None:
        """Compare with a freshly polled value; drop once confirmed or expired."""
        if self._since is None:
            return
        age = time.monotonic() - self._since
        if age > PENDING_SECONDS or (age >= SETTLE_SECONDS and actual == self.value):
            self.value = None
            self._since = None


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
