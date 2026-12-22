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

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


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

    async def get_data_stream(self) -> dict[str, Any]:
        """Real-time data (v3): gateway totals plus ``devices[]`` per device.

        One call replaces the deprecated v1 gateway and per-sensor streams.
        Every device carries ``power``, and where available ``soc``, ``mode``,
        ``switchState``, ``iWhTotal``/``eWhTotal`` (lifetime counters, Wh),
        ``targetPercent``, ``temperature``, ...
        """
        return await self._get(f"/v3/users/{self._smid}/data/stream")

    async def get_gateway_stream(self) -> dict[str, Any]:
        """Real-time gateway data (v1, deprecated; fallback only)."""
        return await self._get(f"/v1/stream/gateway/{self._smid}")

    async def get_statistics(self, day_range: DayRange | None = None) -> dict[str, Any]:
        """Today's energy statistics (requires accuracy + date range)."""
        rng = day_range or today_range()
        return await self._get(
            f"/v1/statistics/gateways/{self._smid}",
            params={"accuracy": "low", "from": rng.from_str, "to": rng.to_str},
        )

    async def get_forecast(self) -> dict[str, Any]:
        """PV production forecast (v3): ``data[]{t, pW, pWmin, pWmax}``."""
        return await self._get(f"/v3/users/{self._smid}/data/forecast")

    async def get_tariffs(self) -> dict[str, Any]:
        """Purchase and feed-in tariffs (v3): ``{purchase: {...}, feedIn: {...}}``."""
        return await self._get(f"/v3/users/{self._smid}/tariffs")

    async def get_tariff_dynamic(self, tariff_type: str = "purchase") -> dict[str, Any]:
        """Dynamic prices (v3). Answers HTTP 400 if the user has none."""
        return await self._get(
            f"/v3/users/{self._smid}/tariff/dynamic",
            params={"type": tariff_type, "resolutionMinutes": "15"},
        )

    async def get_devices(self) -> list[dict[str, Any]]:
        """All devices of the gateway (v3).

        Note: each device's ``data`` holds its full configuration, which can
        include cloud logins and passwords. Never log or expose it; the
        coordinator keeps only the keys in ``SAFE_CONFIG_KEYS``.
        """
        result = await self._get(f"/v3/users/{self._smid}/devices")
        if isinstance(result, list):
            return result
        return result.get("data") or result.get("devices") or []

    async def get_sensors(self) -> list[dict[str, Any]]:
        """All devices (v1, deprecated; fallback only). Same secrets caveat."""
        result = await self._get(f"/v1/info/sensors/{self._smid}")
        if isinstance(result, list):
            return result
        return result.get("sensors", [])

    async def get_sensor_stream(self, sensor_id: str) -> dict[str, Any]:
        """Real-time data for one device (v1). Values are nested under ``data``.

        Only used for appliances: ``homeApplianceStatus`` and ``remainingTime``
        are not part of the v3 stream.
        """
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

    async def get_overview(self) -> dict[str, Any]:
        """Gateway overview information."""
        return await self._get(f"/v1/info/gateway/{self._smid}")

    # ------------------------------------------------------------------
    # Public control methods
    # All are PUT /v1|v2/control/<type>/{sensorId} with numeric values,
    # as documented in the official API spec (1.106.3).
    # ------------------------------------------------------------------

    async def set_battery_mode(
        self, device_id: str, battery_mode: int, manual_mode: int | None = None
    ) -> None:
        """Set the battery mode (0-6); ``manual_mode`` 0-2 is used with mode 3."""
        body: dict[str, Any] = {"batteryMode": battery_mode}
        if manual_mode is not None:
            body["batteryManualMode"] = manual_mode
        await self._put(f"/v2/control/battery/{device_id}", body)

    async def set_inverter_power_limit(self, device_id: str, percent: int) -> None:
        """Limit the inverter's active power to 0-100 %."""
        await self._put(f"/v1/control/inverter/{device_id}", {"activePowerLimit": percent})

    async def set_heatpump_mode(self, device_id: str, mode: int) -> None:
        """Set the heat pump mode (0-8)."""
        await self._put(f"/v1/control/heat-pump/{device_id}", {"heatPumpChargingMode": mode})

    async def set_ev_charger_mode(self, device_id: str, charging_mode: int) -> None:
        """Set the car charger mode (0-8)."""
        await self._put(f"/v1/control/car-charger/{device_id}", {"chargingMode": charging_mode})

    async def set_car_charging_system_mode(self, device_id: str, mode: int) -> None:
        """Set the car charging system mode (0-2)."""
        await self._put(
            f"/v1/control/car-charging-system/{device_id}", {"carChargingSystemMode": mode}
        )

    async def set_v2x_mode(
        self, device_id: str, mode: int, manual_mode: int | None = None
    ) -> None:
        """Set the V2X mode (0-4); ``manual_mode`` 0-2 is used with mode 3."""
        body: dict[str, Any] = {"v2xChargingMode": mode}
        if manual_mode is not None:
            body["v2xManualMode"] = manual_mode
        await self._put(f"/v2/control/v2x/{device_id}", body)

    async def set_water_heater_mode(self, device_id: str, mode: int) -> None:
        """Set the water heater mode (1-7)."""
        await self._put(f"/v1/control/water-heater/{device_id}", {"waterHeaterMode": mode})

    async def set_smart_plug_mode(self, device_id: str, mode: int) -> None:
        """Set a smart plug's mode (1 on, 2 off, 3-5 automatic modes)."""
        await self._put(f"/v1/control/smart-plug/{device_id}", {"chargingMode": mode})

    async def set_switch_mode(self, device_id: str, mode: int) -> None:
        """Set a switch's mode (1 on, 2 off, 3-5 automatic modes)."""
        await self._put(f"/v1/control/switch/{device_id}", {"chargingMode": mode})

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
                        f"API error {resp.status} for {url}: {text[:200]}",
                        status=resp.status,
                    )
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise SolarManagerApiError(
                f"Network error for {url}: {exc or type(exc).__name__}"
            ) from exc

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
                        f"API error {resp.status} for {url}: {text[:200]}",
                        status=resp.status,
                    )
                try:
                    return await resp.json()
                except Exception:
                    return {}
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise SolarManagerApiError(
                f"Network error for {url}: {exc or type(exc).__name__}"
            ) from exc
