"""Pure helpers that turn Solar Manager API answers into integration data.

No Home Assistant imports, so this module can be unit tested alone.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .const import SAFE_CONFIG_KEYS, normalize_type

# ---------------------------------------------------------------------------
# Real-time stream
# ---------------------------------------------------------------------------


def _num(value: Any) -> float | int | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def parse_v3_stream(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalise ``/v3/users/{smId}/data/stream``.

    The gateway values are returned under the keys of the old v1 gateway
    stream, so existing sensors (and their unique_ids) keep working:

    * ``currentPvGeneration``  = ``pW``
    * ``currentPowerConsumption`` = ``cW``
    * ``currentBatteryChargeDischarge`` = ``bcW - bdW`` (+ charging)
    * ``currentGridPower`` = ``iW - eW`` (+ import)
    * ``soc``

    ``devices`` maps each device id to its values, as delivered by v3.
    """
    out: dict[str, Any] = {"source": "v3", "timestamp": raw.get("t")}
    out["currentPvGeneration"] = raw.get("pW")
    out["currentPowerConsumption"] = raw.get("cW")
    bc, bd = _num(raw.get("bcW")), _num(raw.get("bdW"))
    out["currentBatteryChargeDischarge"] = (
        None if bc is None and bd is None else (bc or 0) - (bd or 0)
    )
    imp, exp = _num(raw.get("iW")), _num(raw.get("eW"))
    out["currentGridPower"] = (
        None if imp is None and exp is None else (imp or 0) - (exp or 0)
    )
    out["soc"] = raw.get("soc")
    out["devices"] = {
        d["_id"]: d for d in raw.get("devices") or [] if isinstance(d, dict) and d.get("_id")
    }
    return out


def parse_v1_gateway_stream(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalise the deprecated ``/v1/stream/gateway`` (fallback only).

    Device values are mapped onto the v3 field names (``power``, ``soc``,
    ``mode``), so the rest of the integration only knows one format.
    """
    out = {
        "source": "v1",
        "timestamp": raw.get("TimeStamp"),
        "currentPvGeneration": raw.get("currentPvGeneration"),
        "currentPowerConsumption": raw.get("currentPowerConsumption"),
        "currentBatteryChargeDischarge": raw.get("currentBatteryChargeDischarge"),
        "currentGridPower": raw.get("currentGridPower"),
        "soc": raw.get("soc"),
    }
    devices: dict[str, dict[str, Any]] = {}
    for dev in raw.get("devices") or []:
        if not isinstance(dev, dict) or not dev.get("_id"):
            continue
        d = dict(dev)
        power = dev.get("currentPower")
        if power is None:
            power = dev.get("currentPowerInvSm")
        if power is not None:
            d["power"] = power
        if "SOC" in dev:
            d["soc"] = dev["SOC"]
        if "currentMode" in dev:
            d["mode"] = dev["currentMode"]
        if "currentWaterTemp" in dev:
            d["temperature"] = dev["currentWaterTemp"]
        # Lifetime counters (Wh); -1 means "not available"
        if "CurrentEnergyPurchaseTariff1" in dev:
            d["iWhTotal"] = dev["CurrentEnergyPurchaseTariff1"]
        if "CurrentEnergyDeliveryTariff1" in dev:
            d["eWhTotal"] = dev["CurrentEnergyDeliveryTariff1"]
        devices[dev["_id"]] = d
    out["devices"] = devices
    return out


# ---------------------------------------------------------------------------
# Device list
# ---------------------------------------------------------------------------


def _tag_name(tag: Any) -> str | None:
    if isinstance(tag, str) and tag.strip():
        return tag.strip()
    if isinstance(tag, dict) and isinstance(tag.get("name"), str) and tag["name"].strip():
        return tag["name"].strip()
    return None


def sanitize_device(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Reduce one device from ``/v3/users/{smId}/devices`` (or v1 sensors).

    Returns ``{_id, type, raw_type, model, name, config}``. ``config`` only
    holds keys from ``SAFE_CONFIG_KEYS``: the device configuration can contain
    logins, passwords and tokens, which must never be kept, logged or shown.
    """
    device_id = raw.get("_id") or raw.get("id")
    if not device_id:
        return None
    raw_type = raw.get("type") or ""
    dev_type = normalize_type(raw_type)
    model = raw.get("deviceKey") or raw.get("device_group") or None
    name = (
        _tag_name(raw.get("tag"))
        or raw.get("name")
        or model
        or f"{raw_type or 'Device'} {str(device_id)[-4:]}"
    )
    config_raw = raw.get("data") if isinstance(raw.get("data"), dict) else {}
    config = {k: v for k, v in config_raw.items() if k in SAFE_CONFIG_KEYS}
    return {
        "_id": device_id,
        "type": dev_type,
        "raw_type": raw_type,
        "model": model or raw_type or "Device",
        "name": str(name),
        "config": config,
    }


# ---------------------------------------------------------------------------
# Tariffs
# ---------------------------------------------------------------------------

_DAY_GROUPS = ("mondayFriday",) * 5 + ("saturday", "sunday")


def _variable_option(variable: dict[str, Any], now: datetime) -> str | None:
    """Return the tariff option (``highTariff``, ...) active at ``now``."""
    season = variable.get("commonSeason") or {}
    slots = season.get(_DAY_GROUPS[now.weekday()]) or []
    current = now.strftime("%H:%M")
    option = None
    for slot in sorted(slots, key=lambda s: str(s.get("fromTime", ""))):
        if str(slot.get("fromTime", "")) <= current:
            option = slot.get("tariffOption")
    return option


def current_tariff(
    tariff: dict[str, Any] | None,
    now: datetime,
    dynamic: dict[str, Any] | None = None,
) -> tuple[float | None, dict[str, Any]]:
    """Return (price in the API unit, attributes) for one tariff block.

    The API states prices per kWh in the currency's minor unit (Rp./ct.).
    """
    if not isinstance(tariff, dict):
        return None, {}
    tariff_type = tariff.get("tariffType")
    attrs: dict[str, Any] = {"tariff_type": tariff_type}
    price: float | None = None

    if tariff_type == "single":
        price = _num((tariff.get("singleTariff") or {}).get("price"))
    elif tariff_type == "variable":
        variable = tariff.get("variableTariff") or {}
        prices = variable.get("prices") or {}
        attrs["prices"] = prices
        option = _variable_option(variable, now)
        attrs["active_tariff"] = option
        if variable.get("isWinterTimeEnabled"):
            attrs["note"] = "winter season schedule is not evaluated"
        if option:
            price = _num(prices.get(option))
    elif tariff_type == "dynamic" and isinstance(dynamic, dict):
        best = None
        for entry in dynamic.get("prices") or []:
            ts = entry.get("time")
            try:
                start = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
            except ValueError:
                continue
            if start <= now and (best is None or start > best[0]):
                best = (start, entry)
        if best:
            price = _num(best[1].get("price"))
            attrs["dynamic_level"] = best[1].get("tariff")
        attrs["provider"] = dynamic.get("provider")
        attrs["currency"] = dynamic.get("currency")
    return price, attrs
