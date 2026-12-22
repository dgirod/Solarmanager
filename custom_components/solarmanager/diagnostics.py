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

# The device list contains logins and tokens of third-party clouds (e.g. the
# wallbox vendor) under unpredictable names. Text is therefore removed by
# default and only kept for these harmless keys.
# All keys are compared lower-case, without _ and -.
_SAFE_TEXT_KEYS = {
    "id", "type", "devicetype", "devicegroup", "devicecategory", "category",
    "name", "tag", "signal", "status", "state", "errors", "mode",
    "chargingmode", "batterymode", "unit", "currency", "tarifftype",
    "timestamp", "time", "date", "from", "to", "start", "end", "period",
    "createdat", "updatedat", "lastupdate", "day", "t", "devicekey", "model",
    "rawtype", "source", "fromtime", "tariffoption", "activetariff",
}

# If a key contains one of these, its value is removed whatever its type
_SENSITIVE_PARTS = (
    "pass", "pwd", "token", "secret", "credential", "auth", "apikey", "pin",
    "code", "login", "user", "mail", "phone", "account", "smid", "gatewayid",
    "smartmanagerid", "serial", "mac", "ssid", "host", "url", "address",
    "street", "city", "zip", "postal", "latitude", "longitude", "coordinate",
    "location", "owner", "installer", "firstname", "lastname",
)

# Long lists (time series) are shortened to keep the file readable;
# short ones such as the device list are kept complete
_LONG_LIST = 50
_MAX_LIST_ITEMS = 8


def _norm(key: str) -> str:
    return key.lower().replace("_", "").replace("-", "")


def _is_sensitive(key: str) -> bool:
    return key in ("ip", "sn", "lat", "lng", "lon") or any(
        part in key for part in _SENSITIVE_PARTS
    )


def _hide_secrets(text: str, secrets: list[str]) -> str:
    """Remove the known credentials of this entry from a text."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, REDACTED)
    return text


def _scrub(value: Any, secrets: list[str], key: str = "") -> Any:
    """Recursively remove private data from an API response.

    Numbers and booleans are kept, text only for keys in _SAFE_TEXT_KEYS.
    """
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for raw_key, item in value.items():
            name = _norm(str(raw_key))
            result[_hide_secrets(str(raw_key), secrets)] = (
                REDACTED if _is_sensitive(name) else _scrub(item, secrets, name)
            )
        return result
    if isinstance(value, (list, tuple)):
        if len(value) <= _LONG_LIST:
            return [_scrub(v, secrets, key) for v in value]
        items = [_scrub(v, secrets, key) for v in value[:_MAX_LIST_ITEMS]]
        items.append(f"... {len(value) - _MAX_LIST_ITEMS} more items omitted")
        return items
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str) and key in _SAFE_TEXT_KEYS:
        return _hide_secrets(value, secrets)
    return REDACTED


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
        return {"error": _hide_secrets(str(err), secrets)}
    except Exception as err:  # noqa: BLE001 - diagnostics must never fail
        return {"error": f"{type(err).__name__}: {_hide_secrets(str(err), secrets)}"}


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
        sensors_result: Any = {"error": _hide_secrets(str(err), secrets)}
    else:
        sensors_result = _scrub(raw_sensors, secrets)

    api: dict[str, Any] = {
        # v3: used by the integration
        "v3_stream": await _fetch(client, f"/v3/users/{smid}/data/stream", secrets),
        "v3_devices": await _fetch(client, f"/v3/users/{smid}/devices", secrets),
        "v3_tariffs": await _fetch(client, f"/v3/users/{smid}/tariffs", secrets),
        "v3_forecast": await _fetch(client, f"/v3/users/{smid}/data/forecast", secrets),
        # v1: fallback and extra information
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
            "type": _scrub(sensor.get("type"), secrets, "type"),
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
