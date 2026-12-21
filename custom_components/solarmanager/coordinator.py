"""DataUpdateCoordinators for the Solar Manager integration."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api.client import SolarManagerClient, SolarManagerApiError, today_range
from .data import (
    current_tariff,
    parse_v1_gateway_stream,
    parse_v3_stream,
    sanitize_device,
)
from .const import (
    DOMAIN,
    TYPE_APPLIANCE,
    SCAN_INTERVAL_REALTIME,
    SCAN_INTERVAL_STATISTICS,
    SCAN_INTERVAL_FORECAST,
    SCAN_INTERVAL_TARIFF,
    SCAN_INTERVAL_SENSORS,
)

_LOGGER = logging.getLogger(__name__)


class SolarManagerRealtimeCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator for real-time data (10 second updates).

    Reads ``/v3/users/{smId}/data/stream``: gateway totals and, under
    ``devices``, the live values of every device (power, soc, mode, ...).
    Falls back to the deprecated v1 gateway stream if v3 fails.
    """

    def __init__(self, hass: HomeAssistant, client: SolarManagerClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_realtime",
            update_interval=timedelta(seconds=SCAN_INTERVAL_REALTIME),
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            raw = await self.client.get_data_stream()
            if isinstance(raw, dict):
                return parse_v3_stream(raw)
            v3_error: Exception = TypeError(f"unexpected format {type(raw).__name__}")
        except SolarManagerApiError as err:
            v3_error = err
        _LOGGER.debug("v3 data stream failed (%s), trying v1 gateway stream", v3_error)
        try:
            raw = await self.client.get_gateway_stream()
        except SolarManagerApiError as err:
            raise UpdateFailed(f"Data stream error: {v3_error}; v1 fallback: {err}") from err
        if not isinstance(raw, dict):
            raise UpdateFailed(f"Data stream error: {v3_error}")
        return parse_v1_gateway_stream(raw)


class SolarManagerStatisticsCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator for daily energy statistics (5 minute updates)."""

    def __init__(self, hass: HomeAssistant, client: SolarManagerClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_statistics",
            update_interval=timedelta(seconds=SCAN_INTERVAL_STATISTICS),
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, Any]:
        # One day range for both requests, so a poll around midnight cannot
        # mix values of two different days. "_day" tags the values with the
        # local day they belong to (used by the counter guard in sensor.py).
        day_range = today_range()
        try:
            stats = await self.client.get_statistics(day_range)
        except SolarManagerApiError as err:
            raise UpdateFailed(f"Statistics error: {err}") from err
        if not isinstance(stats, dict):
            raise UpdateFailed(f"Unexpected statistics format: {type(stats).__name__}")
        stats["_day"] = day_range.day

        # Augment with daily energy breakdown (import/export/battery) from v3 range endpoint
        try:
            daily = await self.client.get_daily_energy(day_range)
            stats["gridPurchase"] = daily.get("iWh", 0.0)
            stats["gridFeedIn"] = daily.get("eWh", 0.0)
            stats["batteryDischarged"] = daily.get("bdWh", 0.0)
            stats["batteryCharged"] = daily.get("bcWh", 0.0)
        except SolarManagerApiError as err:
            _LOGGER.warning("Daily energy range data not available: %s", err)

        return stats


class SolarManagerForecastCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator for PV production forecast (30 minute updates)."""

    def __init__(self, hass: HomeAssistant, client: SolarManagerClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_forecast",
            update_interval=timedelta(seconds=SCAN_INTERVAL_FORECAST),
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            raw = await self.client.get_forecast()
        except SolarManagerApiError as err:
            _LOGGER.warning("Forecast not available: %s", err)
            return {}
        try:
            return parse_forecast(raw)
        except (TypeError, ValueError, AttributeError) as err:
            _LOGGER.warning("Unexpected forecast format: %s", err)
            return {}


# ---------------------------------------------------------------------------
# Forecast parsing
# ---------------------------------------------------------------------------

_TS_KEYS = ("timestamp", "t", "time", "date", "datetime", "start")
_VALUE_KEYS = ("expected", "pW", "value", "power", "forecast", "p")


def _parse_ts(value: Any) -> datetime | None:
    """Convert an epoch (s or ms) or ISO string into an aware datetime."""
    if isinstance(value, (int, float)):
        if value > 1e11:  # milliseconds
            value = value / 1000
        return datetime.fromtimestamp(value, tz=timezone.utc)
    if isinstance(value, str):
        return dt_util.parse_datetime(value)
    return None


def _first(entry: dict[str, Any], keys: tuple[str, ...]) -> Any:
    for key in keys:
        if entry.get(key) is not None:
            return entry[key]
    return None


def parse_forecast(raw: Any) -> dict[str, Any]:
    """Turn the forecast API response into {"today": Wh, "tomorrow": Wh}.

    The API returns a list of power values (W) with timestamps. Each value is
    multiplied by its interval length and summed up per local day.
    """
    if isinstance(raw, dict):
        if "today" in raw or "tomorrow" in raw:
            return raw
        raw = raw.get("data") or raw.get("forecast") or []
    if not isinstance(raw, list):
        return {}

    points: list[tuple[datetime, float]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        ts = _parse_ts(_first(entry, _TS_KEYS))
        val = _first(entry, _VALUE_KEYS)
        if ts is None or val is None:
            continue
        points.append((ts, float(val)))

    if not points:
        return {}
    points.sort(key=lambda p: p[0])

    # Each value counts until the next timestamp. The API may mix
    # resolutions (e.g. a first point at "now" followed by full hours),
    # so a single global interval would be wrong.
    gaps = [
        (b[0] - a[0]).total_seconds()
        for a, b in zip(points, points[1:])
        if b[0] > a[0]
    ]
    default_gap = sorted(gaps)[len(gaps) // 2] if gaps else 900  # median

    totals: dict[date, float] = {}
    for idx, (ts, power) in enumerate(points):
        if idx + 1 < len(points) and points[idx + 1][0] > ts:
            gap = (points[idx + 1][0] - ts).total_seconds()
            gap = min(gap, 2 * default_gap)  # don't bridge holes in the data
        else:
            gap = default_gap
        day = dt_util.as_local(ts).date()
        totals[day] = totals.get(day, 0.0) + power * gap / 3600

    today = dt_util.now().date()
    tomorrow = today + timedelta(days=1)
    return {
        "today": round(totals[today], 1) if today in totals else None,
        "tomorrow": round(totals[tomorrow], 1) if tomorrow in totals else None,
        "attributes": {
            "first_timestamp": dt_util.as_local(points[0][0]).isoformat(),
            "last_timestamp": dt_util.as_local(points[-1][0]).isoformat(),
            "points": len(points),
            "resolution_minutes": round(default_gap / 60, 1),
            "fields": sorted(raw[0].keys()) if raw and isinstance(raw[0], dict) else [],
        },
    }


class SolarManagerTariffCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Coordinator for purchase and feed-in tariffs (15 minute updates).

    Returns ``{"purchase": (price, attrs), "feed_in": (price, attrs)}`` with
    prices per kWh in the API unit (Rp./ct.). Dynamic prices are only
    requested when the tariff type is ``dynamic``; otherwise the API answers
    HTTP 400 ("User do not have dynamic prices").
    """

    def __init__(self, hass: HomeAssistant, client: SolarManagerClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_tariff",
            update_interval=timedelta(seconds=SCAN_INTERVAL_TARIFF),
        )
        self.client = client

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            tariffs = await self.client.get_tariffs()
        except SolarManagerApiError as err:
            _LOGGER.warning("Tariff data not available: %s", err)
            return {}
        if not isinstance(tariffs, dict):
            return {}

        now = dt_util.now()
        result: dict[str, Any] = {}
        for key, api_key, dyn_type in (
            ("purchase", "purchase", "purchase"),
            ("feed_in", "feedIn", "feed-in"),
        ):
            block = tariffs.get(api_key)
            dynamic = None
            if isinstance(block, dict) and block.get("tariffType") == "dynamic":
                try:
                    dynamic = await self.client.get_tariff_dynamic(dyn_type)
                except SolarManagerApiError as err:
                    _LOGGER.debug("No dynamic %s prices: %s", dyn_type, err)
            result[key] = current_tariff(block, now, dynamic)
        return result


class SolarManagerSensorCoordinator(DataUpdateCoordinator[list[dict[str, Any]]]):
    """Coordinator for the device list (60 second updates).

    Returns one sanitised entry per device (id, type, name, model and the
    safe part of its configuration, see ``data.sanitize_device``). Live
    values come from the realtime coordinator. Appliances additionally get
    ``status`` with ``homeApplianceStatus``/``remainingTime``, which only the
    v1 per-device stream provides.
    """

    def __init__(self, hass: HomeAssistant, client: SolarManagerClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_sensors",
            update_interval=timedelta(seconds=SCAN_INTERVAL_SENSORS),
        )
        self.client = client
        # True once a device list was fetched successfully (used to decide
        # whether stale registry entries may be cleaned up).
        self.loaded = False

    async def _async_update_data(self) -> list[dict[str, Any]]:
        try:
            raw_devices = await self.client.get_devices()
        except SolarManagerApiError as err:
            _LOGGER.debug("v3 device list failed (%s), trying v1", err)
            try:
                raw_devices = await self.client.get_sensors()
            except SolarManagerApiError as err2:
                _LOGGER.warning("Could not fetch device list: %s", err2)
                return self.data or []

        devices: list[dict[str, Any]] = []
        for raw in raw_devices or []:
            if not isinstance(raw, dict):
                continue
            device = sanitize_device(raw)
            if device is None:
                continue
            if device["type"] == TYPE_APPLIANCE:
                try:
                    stream = await self.client.get_sensor_stream(device["_id"])
                    values = stream.get("data") if isinstance(stream, dict) else None
                    if isinstance(values, dict):
                        device["status"] = {
                            k: values.get(k)
                            for k in ("homeApplianceStatus", "remainingTime", "activeDevice", "signal")
                            if k in values
                        }
                except SolarManagerApiError as err:
                    _LOGGER.debug("No appliance status for %s: %s", device["_id"], err)
            devices.append(device)

        self.loaded = True
        return devices
