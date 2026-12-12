"""Async HTTP client for the Solar Manager cloud API."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

import aiohttp
from homeassistant.util import dt as dt_util

from ..const import API_BASE_URL

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class DayRange:
    """The current local day as sent to the API."""

    day: date        # local calendar day the values belong to
    from_str: str    # local midnight, as UTC ISO string
    to_str: str      # now, as UTC ISO string


def today_range() -> DayRange:
    """Return the current *local* day as UTC ISO strings, plus its date.

    The day starts at local midnight (Home Assistant time zone), not at
    midnight UTC. Otherwise all daily counters reset at 01:00/02:00 local time.
    """
    now = datetime.now(timezone.utc)
    start_local = dt_util.start_of_local_day()
    start = start_local.astimezone(timezone.utc)
    fmt = "%Y-%m-%dT%H:%M:%S.000Z"
    return DayRange(start_local.date(), start.strftime(fmt), now.strftime(fmt))


class SolarManagerApiError(Exception):
    """Raised when an API request fails."""


class SolarManagerAuthError(SolarManagerApiError):
    """Raised on authentication failure (401/403)."""


class SolarManagerClient:
    """Async wrapper around the Solar Manager REST API.

    Uses HTTP Basic Auth — no external dependencies beyond aiohttp,
    which is already bundled with Home Assistant.
    """

    def __init__(self, session: aiohttp.ClientSession, username: str, password: str, smid: str) -> None:
        self._session = session
        self._auth = aiohttp.BasicAuth(username, password)
        self._smid = smid

    # ------------------------------------------------------------------
    # Public read methods
    # ------------------------------------------------------------------

    async def get_gateway_stream(self) -> dict[str, Any]:
        """Real-time gateway data: PV, consumption, battery, grid."""
        return await self._get(f"/v1/stream/gateway/{self._smid}")

    async def get_statistics(self, day_range: DayRange | None = None) -> dict[str, Any]:
        """Today's energy statistics (requires accuracy + date range)."""
        rng = day_range or today_range()
        return await self._get(
            f"/v1/statistics/gateways/{self._smid}",
            params={"accuracy": "low", "from": rng.from_str, "to": rng.to_str},
        )

    async def get_forecast(self) -> dict[str, Any]:
        """PV production forecast (today & tomorrow)."""
        return await self._get(f"/v1/forecast/gateways/{self._smid}")

    async def get_tariff(self) -> dict[str, Any]:
        """Current energy tariffs."""
        return await self._get(f"/v1/tariff/gateways/{self._smid}")

    async def get_tariff_dynamic(self) -> dict[str, Any]:
        """Current dynamic tariffs."""
        return await self._get(f"/v1/tariff/gateways/{self._smid}/dynamic")

    async def get_sensors(self) -> list[dict[str, Any]]:
        """List of all sensors/devices registered on the gateway."""
        result = await self._get(f"/v1/info/sensors/{self._smid}")
        if isinstance(result, list):
            return result
        return result.get("sensors", [])

    async def get_sensor_stream(self, sensor_id: str) -> dict[str, Any]:
        """Real-time data for a specific sensor/device."""
        return await self._get(f"/v1/stream/sensor/{self._smid}/{sensor_id}")

    async def get_daily_energy(self, day_range: DayRange | None = None) -> dict[str, Any]:
        """Today's energy breakdown: grid import, export, battery charge/discharge (Wh).

        Uses the /v3/users/{smId}/data/range endpoint with hourly intervals and
        sums up all hourly records from local midnight to now.

        Returns a dict with keys:
          - iWh  : total grid import energy (Bezug)
          - eWh  : total grid export/feed-in energy (Export)
          - bdWh : total battery discharge energy (Batteriebezug)
          - bcWh : total battery charge energy
        """
        rng = day_range or today_range()
        result = await self._get(
            f"/v3/users/{self._smid}/data/range",
            params={"from": rng.from_str, "to": rng.to_str, "interval": "3600"},
        )
        # The endpoint may return a list directly or an object with a "data" key
        records = result if isinstance(result, list) else result.get("data", [])
        totals: dict[str, float] = {"iWh": 0.0, "eWh": 0.0, "bdWh": 0.0, "bcWh": 0.0}
        for r in records:
            for key in totals:
                val = r.get(key)
                if val is not None:
                    totals[key] += float(val)
        return totals

    async def get_strings(self) -> list[dict[str, Any]]:
        """PV string information."""
        result = await self._get(f"/v1/info/strings/{self._smid}")
        if isinstance(result, list):
            return result
        return result.get("strings", [])

    async def get_overview(self) -> dict[str, Any]:
        """Gateway overview information."""
        return await self._get(f"/v1/info/gateway/{self._smid}")

    # ------------------------------------------------------------------
    # Public control methods
    # ------------------------------------------------------------------

    async def set_battery_mode(self, mode: str, smid: str | None = None) -> None:
        """Set battery operating mode."""
        await self._put("/v1/control/battery/mode", {"smId": smid or self._smid, "mode": mode})

    async def set_inverter_mode(self, mode: str, smid: str | None = None) -> None:
        """Set inverter operating mode."""
        await self._put("/v1/control/inverter/mode", {"smId": smid or self._smid, "mode": mode})

    async def set_heatpump_mode(self, device_id: str, mode: str) -> None:
        """Set heat pump operating mode."""
        await self._put("/v1/control/heatpump/mode", {"deviceId": device_id, "mode": mode})

    async def set_ev_charger_mode(self, device_id: str, charging_mode: int) -> None:
        """Set EV charger charging mode.

        charging_mode integers (from API spec):
          0 = Fast Charge
          1 = Solar Only
          2 = Solar & tariff optimized
          3 = Do Not Charge
          5 = Minimal & Solar
        """
        await self._put(f"/v1/control/car-charger/{device_id}", {"chargingMode": charging_mode})

    async def set_v2x_mode(self, device_id: str, mode: str) -> None:
        """Set V2X car charger operating mode."""
        await self._put("/v1/control/v2x-car-charger/mode", {"deviceId": device_id, "mode": mode})

    async def set_water_heater_mode(self, device_id: str, mode: str) -> None:
        """Set water heater operating mode."""
        await self._put("/v1/control/water-heater/mode", {"deviceId": device_id, "mode": mode})

    async def set_smart_plug_mode(self, device_id: str, mode: str) -> None:
        """Turn smart plug on/off."""
        await self._put("/v1/control/smart-plug/mode", {"deviceId": device_id, "mode": mode})

    async def set_switch_mode(self, device_id: str, mode: str) -> None:
        """Toggle a switch device."""
        await self._put("/v1/control/switch/mode", {"deviceId": device_id, "mode": mode})

    # ------------------------------------------------------------------
    # Validation helper
    # ------------------------------------------------------------------

    async def validate_credentials(self) -> bool:
        """Return True if credentials are valid (performs a lightweight API call)."""
        try:
            await self.get_overview()
            return True
        except SolarManagerAuthError:
            return False

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    async def _get(self, path: str, params: dict[str, str] | None = None) -> Any:
        url = f"{API_BASE_URL}{path}"
        _LOGGER.debug("GET %s params=%s", url, params)
        try:
            async with self._session.get(url, auth=self._auth, params=params, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                if resp.status in (401, 403):
                    raise SolarManagerAuthError(f"Authentication failed for {url} (HTTP {resp.status})")
                if not resp.ok:
                    text = await resp.text()
                    raise SolarManagerApiError(
                        f"API error {resp.status} for {url}: {text[:200]}"
                    )
                return await resp.json()
        except aiohttp.ClientError as exc:
            raise SolarManagerApiError(f"Network error for {url}: {exc}") from exc

    async def _put(self, path: str, data: dict[str, Any]) -> Any:
        url = f"{API_BASE_URL}{path}"
        _LOGGER.debug("PUT %s  body=%s", url, data)
        try:
            async with self._session.put(url, auth=self._auth, json=data, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                if resp.status in (401, 403):
                    raise SolarManagerAuthError(f"Authentication failed for {url} (HTTP {resp.status})")
                if not resp.ok:
                    text = await resp.text()
                    raise SolarManagerApiError(
                        f"API error {resp.status} for {url}: {text[:200]}"
                    )
                try:
                    return await resp.json()
                except Exception:
                    return {}
        except aiohttp.ClientError as exc:
            raise SolarManagerApiError(f"Network error for {url}: {exc}") from exc
