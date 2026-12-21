"""Diagnostics support for the Solar Manager integration.

Collects the raw API responses (read-only requests) so that problems can be
analysed without access to the account. Credentials, the Smart Manager ID and
personal data are removed before the file is written.
"""
from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .api.client import SolarManagerApiError, SolarManagerClient
from .const import CONF_SMART_MANAGER_ID, DOMAIN, VERSION

REDACTED = "**REDACTED**"

# Keys whose value is always removed (compared lower-case, without _ and -)
_REDACT_KEYS = {
    "email", "mail", "username", "user", "password", "pass", "token",
    "smid", "smartmanagerid", "gatewayid", "serial", "serialnumber", "sn",
    "mac", "macaddress", "ip", "ipaddress", "host", "hostname", "url",
    "firstname", "lastname", "fullname", "owner", "installer", "phone",
    "address", "street", "city", "zip", "zipcode", "postalcode", "country",
    "lat", "latitude", "lon", "lng", "longitude", "location", "coordinates",
    "apikey", "secret", "accesstoken", "refreshtoken", "ssid",
}

# Long lists (time series) are shortened to keep the file readable;
# short ones such as the device list are kept complete
_LONG_LIST = 50
_MAX_LIST_ITEMS = 8


def _norm(key: str) -> str:
    return key.lower().replace("_", "").replace("-", "")


def _scrub(value: Any, secrets: list[str]) -> Any:
    """Recursively remove private data from an API response."""
    if isinstance(value, dict):
        return {
            k: REDACTED if _norm(str(k)) in _REDACT_KEYS else _scrub(v, secrets)
            for k, v in value.items()
        }
    if isinstance(value, list):
        if len(value) <= _LONG_LIST:
            return [_scrub(v, secrets) for v in value]
        items = [_scrub(v, secrets) for v in value[:_MAX_LIST_ITEMS]]
        items.append(f"... {len(value) - _MAX_LIST_ITEMS} more items omitted")
        return items
    if isinstance(value, str):
        for secret in secrets:
            if secret:
                value = value.replace(secret, REDACTED)
        return value
    return value


async def _fetch(
    client: SolarManagerClient,
    path: str,
    secrets: list[str],
    params: dict[str, str] | None = None,
) -> Any:
    """Run one GET request and return the scrubbed response or the error."""
    try:
        # pylint: disable-next=protected-access
        return _scrub(await client._get(path, params), secrets)
    except SolarManagerApiError as err:
        return {"error": _scrub(str(err), secrets)}
    except Exception as err:  # noqa: BLE001 - diagnostics must never fail
        return {"error": f"{type(err).__name__}: {_scrub(str(err), secrets)}"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    data = hass.data[DOMAIN][entry.entry_id]
    client: SolarManagerClient = data["client"]
    smid: str = data["smid"]

    options = entry.options or entry.data
    secrets = [
        smid,
        options.get(CONF_USERNAME, ""),
        options.get(CONF_PASSWORD, ""),
        options.get(CONF_SMART_MANAGER_ID, ""),
    ]

    # The device IDs are needed unscrubbed for the per-device requests
    try:
        raw_sensors = await client.get_sensors()
    except SolarManagerApiError as err:
        raw_sensors = []
        sensors_result: Any = {"error": _scrub(str(err), secrets)}
    else:
        sensors_result = _scrub(raw_sensors, secrets)

    api: dict[str, Any] = {
        "info_sensors": sensors_result,
        "stream_gateway": await _fetch(client, f"/v1/stream/gateway/{smid}", secrets),
        "info_gateway": await _fetch(client, f"/v1/info/gateway/{smid}", secrets),
        "info_strings": await _fetch(client, f"/v1/info/strings/{smid}", secrets),
        "forecast": await _fetch(client, f"/v1/forecast/gateways/{smid}", secrets),
        "tariff": await _fetch(client, f"/v1/tariff/gateways/{smid}", secrets),
        "tariff_dynamic": await _fetch(
            client, f"/v1/tariff/gateways/{smid}/dynamic", secrets
        ),
        "consumption_gateway_day": await _fetch(
            client, f"/v1/consumption/gateway/{smid}", secrets, {"period": "day"}
        ),
    }

    devices: dict[str, Any] = {}
    for sensor in raw_sensors:
        if not isinstance(sensor, dict):
            continue
        sensor_id = sensor.get("_id") or sensor.get("id", "")
        if not sensor_id:
            continue
        devices[sensor_id] = {
            "type": sensor.get("type"),
            "stream_sensor": await _fetch(
                client, f"/v1/stream/sensor/{smid}/{sensor_id}", secrets
            ),
            "info_sensor": await _fetch(
                client, f"/v1/info/sensor/{sensor_id}", secrets
            ),
            "consumption_sensor_day": await _fetch(
                client, f"/v1/consumption/sensor/{sensor_id}", secrets, {"period": "day"}
            ),
        }

    coordinators: dict[str, Any] = {}
    for name in ("realtime", "statistics", "forecast", "tariff", "sensors"):
        coord = data.get(name)
        if coord is None:
            continue
        coordinators[name] = {
            "last_update_success": coord.last_update_success,
            "data": _scrub(coord.data, secrets),
        }

    return {
        "integration_version": VERSION,
        "api": api,
        "devices": devices,
        "coordinators": coordinators,
    }
