"""Constants for the Solar Manager integration."""
from logging import Logger, getLogger

LOGGER: Logger = getLogger(__name__)

NAME = "Solar Manager"
DOMAIN = "solarmanager"
VERSION = "1.1.1"
ATTRIBUTION = "Data provided by solar-manager.ch"

# Config entry keys
CONF_SMART_MANAGER_ID = "smid"

# API
API_BASE_URL = "https://cloud.solar-manager.ch"

# Update intervals (seconds)
SCAN_INTERVAL_REALTIME = 10      # v3 data stream: gateway totals + all devices
SCAN_INTERVAL_STATISTICS = 300   # 5 min
SCAN_INTERVAL_FORECAST = 1800    # 30 min
SCAN_INTERVAL_TARIFF = 900       # 15 min
SCAN_INTERVAL_SENSORS = 60       # device list + appliance status

# ---------------------------------------------------------------------------
# Device types (normalised from the v3 "type" enum and the v1 type strings)
# ---------------------------------------------------------------------------

TYPE_INVERTER = "inverter"
TYPE_SMART_METER = "smartmeter"
TYPE_BATTERY = "battery"
TYPE_CAR_CHARGER = "carcharging"
TYPE_CAR_CHARGING_SYSTEM = "carchargingsystem"
TYPE_APPLIANCE = "appliances"
TYPE_HEAT_PUMP = "heatpump"
TYPE_WATER_HEATER = "waterheater"
TYPE_SMART_PLUG = "smartplug"
TYPE_SWITCH = "switches"
TYPE_V2X = "v2x"

_TYPE_ALIASES = {
    "energymeasurement": TYPE_SMART_METER,
    "smartmeter": TYPE_SMART_METER,
    "switch": TYPE_SWITCH,
    "switches": TYPE_SWITCH,
    "smartplugs": TYPE_SMART_PLUG,
    "carcharger": TYPE_CAR_CHARGER,
    "evcharger": TYPE_CAR_CHARGER,
    "v2xcarcharger": TYPE_V2X,
    "waterheaters": TYPE_WATER_HEATER,
    "appliance": TYPE_APPLIANCE,
}


def normalize_type(raw: str | None) -> str:
    """Map "Car Charging", "carcharging", "Smart Meter", ... to one key."""
    key = (raw or "").lower()
    for char in (" ", "_", "-"):
        key = key.replace(char, "")
    return _TYPE_ALIASES.get(key, key)


# Configuration keys of a device ("data" in /v3/users/{smId}/devices) that the
# integration may keep. Everything else is dropped right after the request:
# the configuration contains cloud logins, passwords and tokens (e.g. easee).
SAFE_CONFIG_KEYS = frozenset({
    "batteryMode",
    "batteryManualMode",
    "chargingMode",
    "constantCurrentSetting",
    "heatPumpChargingMode",
    "waterHeaterMode",
    "carChargingSystemMode",
    "v2xChargingMode",
    "v2xManualMode",
    "homeApplianceChargingMode",
    "intelligentStartTime",
})

# ---------------------------------------------------------------------------
# Appliance status (homeApplianceStatus of the v1 per-device stream)
# ---------------------------------------------------------------------------

# The API does not document these codes, and they are not Miele's own codes.
# Found by comparing with the Miele integration on a real dishwasher:
# 4 while a program ran, 2 and 5 while the dishwasher was off. The difference
# between 2 and 5 is unknown. All other codes are shown as "other".
APPLIANCE_STATUS_RUNNING = "running"
APPLIANCE_STATUS_NOT_RUNNING = "not_running"
APPLIANCE_STATUS_OTHER = "other"
APPLIANCE_STATUS_MAP: dict[int, str] = {
    2: APPLIANCE_STATUS_NOT_RUNNING,
    4: APPLIANCE_STATUS_RUNNING,
    5: APPLIANCE_STATUS_NOT_RUNNING,
}
APPLIANCE_STATUS_OPTIONS = [
    APPLIANCE_STATUS_RUNNING,
    APPLIANCE_STATUS_NOT_RUNNING,
    APPLIANCE_STATUS_OTHER,
]

# ---------------------------------------------------------------------------
# Control modes (labels shown in HA → values sent to the API)
# Source: official API spec 1.106.3, PUT /v1|v2/control/<type>/{sensorId}
# ---------------------------------------------------------------------------

# PUT /v2/control/battery/{id}: batteryMode 0-6, batteryManualMode 0-2 (mode 3)
BATTERY_MODE_MAP: dict[str, tuple[int, int | None]] = {
    "Standard": (0, None),
    "Eco": (1, None),
    "Peak Shaving": (2, None),
    "Manual: Charge": (3, 0),
    "Manual: Discharge": (3, 1),
    "Manual: Off": (3, 2),
    "Tariff Optimized": (4, None),
    "Standard (actively controlled)": (5, None),
    "Aria": (6, None),
}

# PUT /v1/control/car-charger/{id}: chargingMode 0-8
# Labels 0-6 kept from earlier versions so existing automations keep working.
EV_CHARGER_MODE_MAP: dict[str, int] = {
    "Always Charge": 0,
    "Solar Only": 1,
    "Solar & Optimized": 2,
    "Do Not Charge": 3,
    "Constant Current": 4,
    "Minimal & Solar": 5,
    "Min. Charge Quantity": 6,
    "Charging Target (SoC)": 7,
    "Aria": 8,
}

# PUT /v1/control/car-charging-system/{id}: carChargingSystemMode 0-2
CAR_CHARGING_SYSTEM_MODE_MAP: dict[str, int] = {
    "Maximum Performance": 0,
    "Optimized": 1,
    "No Charging": 2,
}

# PUT /v2/control/v2x/{id}: v2xChargingMode 0-4, v2xManualMode 0-2 (mode 3)
V2X_MODE_MAP: dict[str, tuple[int, int | None]] = {
    "Always Charge": (0, None),
    "Solar Optimized": (1, None),
    "Solar & Tariff Optimized": (2, None),
    "Manual: Charge": (3, 0),
    "Manual: Discharge": (3, 1),
    "Manual: Off": (3, 2),
    "Charging Target (SoC)": (4, None),
}

# PUT /v1/control/heat-pump/{id}: heatPumpChargingMode 0-8
HEATPUMP_MODE_MAP: dict[str, int] = {
    "No Mode": 0,
    "On": 1,
    "Off": 2,
    "Solar Only": 3,
    "Solar & Tariff Optimized": 4,
    "No Control": 5,
    "Normal Operation": 6,
    "OEM 14": 7,
    "Aria": 8,
}

# PUT /v1/control/water-heater/{id}: waterHeaterMode 1-7
WATER_HEATER_MODE_MAP: dict[str, int] = {
    "On": 1,
    "Off": 2,
    "Solar Only": 3,
    "Solar & Tariff Optimized": 4,
    "No Control": 5,
    "Eco": 6,
    "Aria": 7,
}

# PUT /v1/control/smart-plug/{id} and /v1/control/switch/{id}: chargingMode
SWITCH_MODE_ON = 1
SWITCH_MODE_OFF = 2
