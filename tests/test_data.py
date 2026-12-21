"""Tests for the pure parsing helpers."""
from __future__ import annotations

from datetime import datetime, timezone

from custom_components.solarmanager.const import normalize_type
from custom_components.solarmanager.counter_guard import guard_lifetime_counter
from custom_components.solarmanager.data import (
    current_tariff,
    parse_v1_gateway_stream,
    parse_v3_stream,
    sanitize_device,
)

from .conftest import BAT, CAR, INV, V3_DEVICES, V3_STREAM


def test_normalize_type():
    assert normalize_type("Car Charging") == "carcharging"
    assert normalize_type("Smart Meter") == "smartmeter"
    assert normalize_type("energymeasurement") == "smartmeter"
    assert normalize_type("Switches") == "switches"
    assert normalize_type("Appliances") == "appliances"


def test_v3_stream_maps_gateway_keys():
    out = parse_v3_stream(V3_STREAM)
    assert out["currentPvGeneration"] == 731
    assert out["currentPowerConsumption"] == 926
    assert out["currentBatteryChargeDischarge"] == 303
    assert out["currentGridPower"] == 498
    assert out["soc"] == 10
    assert out["devices"][BAT]["mode"] == 5
    assert out["devices"][INV]["power"] == 731


def test_v1_stream_maps_device_fields():
    raw = {
        "currentPvGeneration": 435, "currentGridPower": -8,
        "devices": [
            {"_id": INV, "currentPowerInvSm": 500, "CurrentEnergyDeliveryTariff1": 32726220},
            {"_id": BAT, "currentPower": -249, "SOC": 11, "currentMode": 5},
        ],
    }
    out = parse_v1_gateway_stream(raw)
    assert out["devices"][INV]["power"] == 500
    assert out["devices"][INV]["eWhTotal"] == 32726220
    assert {k: out["devices"][BAT][k] for k in ("power", "soc", "mode")} == {"power": -249, "soc": 11, "mode": 5}


def test_sanitize_device_drops_secrets_and_names():
    car = sanitize_device(next(d for d in V3_DEVICES if d["_id"] == CAR))
    assert car["name"] == "Auto-Ladestation"
    assert car["type"] == "carcharging"
    assert car["config"] == {"chargingMode": 0}
    assert "SECRET" not in repr(car)
    inv = sanitize_device(next(d for d in V3_DEVICES if d["_id"] == INV))
    assert inv["name"] == "Huawei SUN2000"
    # v1 shape: tag is an object, model in device_group
    v1 = sanitize_device({"_id": BAT, "type": "Battery", "device_group": "LUNA",
                          "tag": {"name": "Solar-Batterie"}, "data": {"batteryMode": 5}})
    assert (v1["name"], v1["model"], v1["type"]) == ("Solar-Batterie", "LUNA", "battery")
    assert all("SECRET" not in repr(sanitize_device(d)) for d in V3_DEVICES)


def test_single_and_variable_tariff():
    now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)  # Monday
    assert current_tariff({"tariffType": "single", "singleTariff": {"price": 29.68}}, now)[0] == 29.68
    variable = {
        "tariffType": "variable",
        "variableTariff": {
            "prices": {"lowTariff": 20, "highTariff": 30},
            "commonSeason": {"mondayFriday": [
                {"fromTime": "00:00", "tariffOption": "lowTariff"},
                {"fromTime": "07:00", "tariffOption": "highTariff"},
                {"fromTime": "20:00", "tariffOption": "lowTariff"},
            ]},
        },
    }
    price, attrs = current_tariff(variable, now)
    assert price == 30 and attrs["active_tariff"] == "highTariff"
    assert current_tariff(variable, now.replace(hour=21))[0] == 20


def test_dynamic_tariff_picks_current_slot():
    now = datetime(2026, 12, 21, 10, 20, tzinfo=timezone.utc)
    dyn = {"prices": [
        {"time": "2026-12-21T10:00:00Z", "price": 25, "tariff": "medium"},
        {"time": "2026-12-21T10:15:00Z", "price": 22, "tariff": "low"},
        {"time": "2026-12-21T10:30:00Z", "price": 30, "tariff": "high"},
    ]}
    price, attrs = current_tariff({"tariffType": "dynamic"}, now, dyn)
    assert price == 22 and attrs["dynamic_level"] == "low"


def test_lifetime_counter_guard():
    assert guard_lifetime_counter(-1, None) is None
    assert guard_lifetime_counter(100, None) == 100
    assert guard_lifetime_counter(90, 100) == 100
    assert guard_lifetime_counter(None, 100) == 100
    assert guard_lifetime_counter(-1, 100) == 100
    assert guard_lifetime_counter(110, 100) == 110
