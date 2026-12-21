"""Shared fixtures. Data shaped like real API answers (ids and secrets fake)."""
from __future__ import annotations

import pytest

INV, METER, BAT, CAR, DISH = (
    "aaaaaaaaaaaaaaaaaaaa93fc",
    "bbbbbbbbbbbbbbbbbbbb55d5",
    "cccccccccccccccccccc9787",
    "ddddddddddddddddddddac60",
    "eeeeeeeeeeeeeeeeeeee42fb",
)

V3_DEVICES = [
    {"_id": DISH, "type": "appliances", "deviceKey": "Miele Dishwasher",
     "data": {"homeApplianceChargingMode": 4, "tokenString": "SECRET-TOKEN"}},
    {"_id": BAT, "type": "battery", "deviceKey": "Huawei LUNA2000", "tag": "Solar-Batterie",
     "data": {"batteryMode": 5, "batteryChargingMode": 1, "batteryCapacity": 10}},
    {"_id": CAR, "type": "carcharging", "deviceKey": "easee Home", "tag": "Auto-Ladestation",
     "data": {"chargingMode": 0, "User": "someone", "Password": "SECRET-PASSWORD"}},
    {"_id": INV, "type": "inverter", "deviceKey": "Huawei SUN2000", "data": {}},
    {"_id": METER, "type": "smartmeter", "deviceKey": "Huawei SM", "data": {}},
]

V3_STREAM = {
    "v": 3, "t": "2026-12-21T09:54:22.716Z", "iv": 10, "cW": 926, "pW": 731,
    "soc": 10, "bcW": 303, "bdW": 0, "iW": 498, "eW": 0,
    "devices": [
        {"_id": INV, "signal": "connected", "power": 731, "iWhTotal": -1,
         "eWhTotal": 32726350, "limitType": 0, "targetPercent": 100},
        {"_id": METER, "signal": "connected", "power": 498,
         "iWhTotal": 10297440, "eWhTotal": 14059880},
        {"_id": CAR, "signal": "connected", "power": 0, "iWhTotal": 5244340,
         "activeDevice": 0, "mode": 0, "switchState": 0, "targetCurrent": 16,
         "targetPhases": 3},
        {"_id": BAT, "signal": "connected", "power": 303, "soc": 10,
         "iWhTotal": 6015900, "activeDevice": 1, "mode": 5},
        {"_id": DISH, "signal": "connected", "activeDevice": 0},
    ],
}

V3_TARIFFS = {
    "purchase": {"tariffType": "single", "singleTariff": {"price": 29.68}},
    "feedIn": {"tariffType": "single", "singleTariff": {"price": 12}},
}


@pytest.fixture
def ids():
    return {"inv": INV, "meter": METER, "bat": BAT, "car": CAR, "dish": DISH}
