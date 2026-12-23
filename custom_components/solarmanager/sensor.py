"""Sensor platform for the Solar Manager integration."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    UnitOfElectricCurrent,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    APPLIANCE_STATUS_MAP,
    APPLIANCE_STATUS_OPTIONS,
    APPLIANCE_STATUS_OTHER,
    DOMAIN,
    TYPE_APPLIANCE,
    TYPE_BATTERY,
    TYPE_CAR_CHARGER,
    TYPE_CAR_CHARGING_SYSTEM,
    TYPE_HEAT_PUMP,
    TYPE_INVERTER,
    TYPE_SMART_METER,
    TYPE_SMART_PLUG,
    TYPE_SWITCH,
    TYPE_V2X,
    TYPE_WATER_HEATER,
)
from .counter_guard import guard_daily_counter, guard_lifetime_counter
from .coordinator import (
    SolarManagerForecastCoordinator,
    SolarManagerRealtimeCoordinator,
    SolarManagerSensorCoordinator,
    SolarManagerStatisticsCoordinator,
    SolarManagerTariffCoordinator,
)
from .helpers import device_info, gateway_device_info, live_values

_LOGGER = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Entity description helpers
# ---------------------------------------------------------------------------

@dataclass(frozen=True, kw_only=True)
class SolarManagerSensorDescription(SensorEntityDescription):
    """Sensor description with an optional value path."""
    value_path: str | None = None  # dot-separated path into coordinator data


# ---------------------------------------------------------------------------
# Gateway real-time sensor descriptions
# ---------------------------------------------------------------------------

REALTIME_SENSOR_DESCRIPTIONS: tuple[SolarManagerSensorDescription, ...] = (
    SolarManagerSensorDescription(
        key="currentPvGeneration",
        name="PV Generation",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:solar-panel",
    ),
    SolarManagerSensorDescription(
        key="currentPowerConsumption",
        name="Power Consumption",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:home-lightning-bolt",
    ),
    SolarManagerSensorDescription(
        key="currentBatteryChargeDischarge",
        name="Battery Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:battery-charging",
    ),
    SolarManagerSensorDescription(
        key="currentGridPower",
        name="Grid Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:transmission-tower",
    ),
    SolarManagerSensorDescription(
        key="soc",
        name="Battery State of Charge",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:battery",
    ),
    # Derived: grid import (positive grid power = buying from grid)
    SolarManagerSensorDescription(
        key="gridImportPower",
        name="Grid Import Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:transmission-tower-import",
    ),
    # Derived: grid export (negative grid power = selling to grid)
    SolarManagerSensorDescription(
        key="gridExportPower",
        name="Grid Export Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:transmission-tower-export",
    ),
    # Derived: self consumption power
    SolarManagerSensorDescription(
        key="selfConsumptionPower",
        name="Self Consumption Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:home-circle",
    ),
    # Derived: battery charge power (positive currentBatteryChargeDischarge = charging)
    SolarManagerSensorDescription(
        key="batteryChargePower",
        name="Battery Charge Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:battery-arrow-up",
    ),
    # Derived: battery discharge power (negative currentBatteryChargeDischarge = discharging)
    SolarManagerSensorDescription(
        key="batteryDischargePower",
        name="Battery Discharge Power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:battery-arrow-down",
    ),
)

# ---------------------------------------------------------------------------
# Statistics sensor descriptions
# ---------------------------------------------------------------------------

STATISTICS_SENSOR_DESCRIPTIONS: tuple[SolarManagerSensorDescription, ...] = (
    SolarManagerSensorDescription(
        key="production",
        name="Daily PV Production",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:solar-panel-large",
    ),
    SolarManagerSensorDescription(
        key="consumption",
        name="Daily Consumption",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:home-lightning-bolt-outline",
    ),
    SolarManagerSensorDescription(
        key="selfConsumption",
        name="Daily Self Consumption",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:home-circle-outline",
    ),
    SolarManagerSensorDescription(
        key="selfConsumptionRate",
        name="Self Consumption Rate",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.POWER_FACTOR,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:percent-circle",
    ),
    SolarManagerSensorDescription(
        key="autarchyDegree",
        name="Autarchy Degree",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.POWER_FACTOR,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:shield-solar",
    ),
    SolarManagerSensorDescription(
        key="gridFeedIn",
        name="Daily Grid Feed-In",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:transmission-tower-export",
    ),
    SolarManagerSensorDescription(
        key="gridPurchase",
        name="Daily Grid Purchase",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:transmission-tower-import",
    ),
    SolarManagerSensorDescription(
        key="batteryDischarged",
        name="Daily Battery Discharged",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:battery-minus",
    ),
    SolarManagerSensorDescription(
        key="batteryCharged",
        name="Daily Battery Charged",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:battery-plus",
    ),
)

# ---------------------------------------------------------------------------
# Forecast sensor descriptions
# ---------------------------------------------------------------------------

FORECAST_SENSOR_DESCRIPTIONS: tuple[SolarManagerSensorDescription, ...] = (
    SolarManagerSensorDescription(
        key="today",
        name="PV Forecast Today",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        icon="mdi:weather-sunny",
    ),
    SolarManagerSensorDescription(
        key="tomorrow",
        name="PV Forecast Tomorrow",
        native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        icon="mdi:weather-partly-cloudy",
    ),
)


# ---------------------------------------------------------------------------
# Tariff sensor descriptions
# ---------------------------------------------------------------------------

TARIFF_SENSOR_DESCRIPTIONS: tuple[SolarManagerSensorDescription, ...] = (
    SolarManagerSensorDescription(
        key="tariff_purchase",
        name="Purchase Tariff",
        icon="mdi:cash-minus",
        value_path="purchase",
        suggested_display_precision=4,
    ),
    SolarManagerSensorDescription(
        key="tariff_feed_in",
        name="Feed-in Tariff",
        icon="mdi:cash-plus",
        value_path="feed_in",
        suggested_display_precision=4,
    ),
)


# ---------------------------------------------------------------------------
# Platform setup
# ---------------------------------------------------------------------------

async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up Solar Manager sensors from a config entry."""
    data = hass.data[DOMAIN][entry.entry_id]
    realtime_coord: SolarManagerRealtimeCoordinator = data["realtime"]
    statistics_coord: SolarManagerStatisticsCoordinator = data["statistics"]
    forecast_coord: SolarManagerForecastCoordinator = data["forecast"]
    sensor_coord: SolarManagerSensorCoordinator = data["sensors"]
    tariff_coord: SolarManagerTariffCoordinator = data["tariff"]

    smid: str = data["smid"]
    device_info = gateway_device_info(entry.entry_id, smid)

    entities: list[SensorEntity] = []

    # Real-time gateway sensors
    for desc in REALTIME_SENSOR_DESCRIPTIONS:
        entities.append(
            SolarManagerRealtimeSensor(realtime_coord, desc, device_info, entry.entry_id)
        )

    # Statistics sensors
    for desc in STATISTICS_SENSOR_DESCRIPTIONS:
        entities.append(
            SolarManagerStatisticsSensor(statistics_coord, desc, device_info, entry.entry_id)
        )

    # Forecast sensors
    for desc in FORECAST_SENSOR_DESCRIPTIONS:
        entities.append(
            SolarManagerForecastSensor(forecast_coord, desc, device_info, entry.entry_id)
        )

    # Tariff sensors (price per kWh, usable in the Energy Dashboard)
    currency = hass.config.currency
    for desc in TARIFF_SENSOR_DESCRIPTIONS:
        entities.append(
            SolarManagerTariffSensor(tariff_coord, desc, device_info, entry.entry_id, currency)
        )

    # Per-device sensors
    entities.extend(
        _build_device_sensor_entities(realtime_coord, sensor_coord, entry.entry_id)
    )

    async_add_entities(entities)


# Lifetime counter names per device type: field -> (name, icon)
_TOTAL_NAMES: dict[str, dict[str, tuple[str, str]]] = {
    TYPE_INVERTER: {
        "iWhTotal": ("Total Consumption", "mdi:counter"),
        "eWhTotal": ("Total Production", "mdi:solar-power"),
    },
    TYPE_SMART_METER: {
        "iWhTotal": ("Total Grid Import", "mdi:transmission-tower-import"),
        "eWhTotal": ("Total Grid Export", "mdi:transmission-tower-export"),
    },
    TYPE_BATTERY: {
        "iWhTotal": ("Total Charged", "mdi:battery-plus"),
        "eWhTotal": ("Total Discharged", "mdi:battery-minus"),
    },
}
_DEFAULT_TOTAL_NAMES = {
    "iWhTotal": ("Total Energy Consumed", "mdi:counter"),
    "eWhTotal": ("Total Energy Delivered", "mdi:counter"),
}

# Device types that report a power value
_POWER_TYPES = {
    TYPE_INVERTER, TYPE_SMART_METER, TYPE_BATTERY, TYPE_CAR_CHARGER,
    TYPE_CAR_CHARGING_SYSTEM, TYPE_HEAT_PUMP, TYPE_WATER_HEATER,
    TYPE_SMART_PLUG, TYPE_SWITCH, TYPE_V2X,
}


def _valid_counter(value: Any) -> bool:
    try:
        return value is not None and float(value) >= 0
    except (TypeError, ValueError):
        return False


def _build_device_sensor_entities(
    realtime: SolarManagerRealtimeCoordinator,
    devices_coord: SolarManagerSensorCoordinator,
    entry_id: str,
) -> list[SensorEntity]:
    """Build per-device sensors from the device list and the live stream.

    unique_ids keep the scheme of earlier versions (``{deviceId}_{field}``,
    power as ``{deviceId}_currentPower``) so the history is kept.
    """
    entities: list[SensorEntity] = []

    for device in devices_coord.data or []:
        dev_id = device["_id"]
        dev_type = device["type"]
        live = live_values(realtime.data, dev_id)
        info = device_info(entry_id, device)

        def add(field: str, uid_field: str, desc: SolarManagerSensorDescription, cls=None) -> None:
            entities.append(
                (cls or SolarManagerDeviceSensor)(realtime, dev_id, field, uid_field, desc, info)
            )

        if "power" in live or dev_type in _POWER_TYPES:
            add("power", "currentPower", SolarManagerSensorDescription(
                key=f"{dev_id}_power",
                name="Power",
                native_unit_of_measurement=UnitOfPower.WATT,
                device_class=SensorDeviceClass.POWER,
                state_class=SensorStateClass.MEASUREMENT,
                icon="mdi:lightning-bolt",
            ))

        if "soc" in live or dev_type == TYPE_BATTERY:
            add("soc", "soc", SolarManagerSensorDescription(
                key=f"{dev_id}_soc",
                name="State of Charge",
                native_unit_of_measurement=PERCENTAGE,
                device_class=SensorDeviceClass.BATTERY,
                state_class=SensorStateClass.MEASUREMENT,
            ))

        names = _TOTAL_NAMES.get(dev_type, _DEFAULT_TOTAL_NAMES)
        for field in ("iWhTotal", "eWhTotal"):
            if not _valid_counter(live.get(field)):
                continue  # -1 = not available for this device
            name, icon = names.get(field, _DEFAULT_TOTAL_NAMES[field])
            if dev_type == TYPE_CAR_CHARGER and field == "iWhTotal":
                name, icon = "Total Charged", "mdi:ev-station"
            add(field, field, SolarManagerSensorDescription(
                key=f"{dev_id}_{field}",
                name=name,
                native_unit_of_measurement=UnitOfEnergy.WATT_HOUR,
                suggested_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
                device_class=SensorDeviceClass.ENERGY,
                state_class=SensorStateClass.TOTAL_INCREASING,
                icon=icon,
            ), SolarManagerLifetimeCounterSensor)

        if "temperature" in live:
            add("temperature", "currentWaterTemp", SolarManagerSensorDescription(
                key=f"{dev_id}_temperature",
                name="Temperature",
                native_unit_of_measurement=UnitOfTemperature.CELSIUS,
                device_class=SensorDeviceClass.TEMPERATURE,
                state_class=SensorStateClass.MEASUREMENT,
            ))

        if "targetCurrent" in live:
            add("targetCurrent", "targetCurrent", SolarManagerSensorDescription(
                key=f"{dev_id}_target_current",
                name="Target Current",
                native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
                device_class=SensorDeviceClass.CURRENT,
                state_class=SensorStateClass.MEASUREMENT,
                icon="mdi:current-ac",
            ))

        if "targetPhases" in live:
            add("targetPhases", "targetPhases", SolarManagerSensorDescription(
                key=f"{dev_id}_target_phases",
                name="Target Phases",
                state_class=SensorStateClass.MEASUREMENT,
                icon="mdi:sine-wave",
            ))

        if dev_type == TYPE_APPLIANCE:
            entities.append(SolarManagerApplianceStatusSensor(
                devices_coord, dev_id, "homeApplianceStatus",
                SolarManagerSensorDescription(
                    key=f"{dev_id}_status", name="Status", icon="mdi:dishwasher",
                    translation_key="appliance_status",
                    device_class=SensorDeviceClass.ENUM,
                    options=APPLIANCE_STATUS_OPTIONS,
                ), info,
            ))
            entities.append(SolarManagerApplianceSensor(
                devices_coord, dev_id, "remainingTime",
                SolarManagerSensorDescription(
                    key=f"{dev_id}_remaining_time", name="Remaining Time",
                    icon="mdi:timer-outline",
                ), info,
            ))

    return entities


# ---------------------------------------------------------------------------
# Base entity
# ---------------------------------------------------------------------------

class SolarManagerBaseEntity(CoordinatorEntity, SensorEntity):
    """Base class for all Solar Manager sensors."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator,
        description: SolarManagerSensorDescription,
        device_info: DeviceInfo,
        entry_id: str,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._device_info = device_info
        self._attr_unique_id = f"{entry_id}_{description.key}"

    @property
    def device_info(self) -> DeviceInfo:
        return self._device_info


# ---------------------------------------------------------------------------
# Real-time gateway sensors
# ---------------------------------------------------------------------------

class SolarManagerRealtimeSensor(SolarManagerBaseEntity):
    """Sensor reading values from the gateway real-time stream."""

    def __init__(
        self,
        coordinator: SolarManagerRealtimeCoordinator,
        description: SolarManagerSensorDescription,
        device_info: DeviceInfo,
        entry_id: str,
    ) -> None:
        super().__init__(coordinator, description, device_info, entry_id)
        self._key = description.key

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_value()
        self.async_write_ha_state()

    def _update_value(self) -> None:
        data: dict = self.coordinator.data or {}

        if self._key == "gridImportPower":
            grid = data.get("currentGridPower", 0) or 0
            self._attr_native_value = max(0, grid)
        elif self._key == "gridExportPower":
            grid = data.get("currentGridPower", 0) or 0
            self._attr_native_value = max(0, -grid)
        elif self._key == "selfConsumptionPower":
            pv = data.get("currentPvGeneration", 0) or 0
            grid_export = max(0, -(data.get("currentGridPower", 0) or 0))
            self._attr_native_value = max(0, pv - grid_export)
        elif self._key == "batteryChargePower":
            batt = data.get("currentBatteryChargeDischarge", 0) or 0
            self._attr_native_value = max(0, batt)
        elif self._key == "batteryDischargePower":
            batt = data.get("currentBatteryChargeDischarge", 0) or 0
            self._attr_native_value = max(0, -batt)
        else:
            self._attr_native_value = data.get(self._key)

    @property
    def native_value(self):
        self._update_value()
        return self._attr_native_value


# ---------------------------------------------------------------------------
# Statistics sensors
# ---------------------------------------------------------------------------

ATTR_COUNTER_DATE = "counter_date"


class SolarManagerStatisticsSensor(SolarManagerBaseEntity, RestoreEntity):
    """Sensor reading values from the daily statistics endpoint.

    Daily energy counters (``total_increasing``) are passed through
    ``guard_daily_counter``: they only reset when a new local day starts and
    never drop within a day, so a bad API answer cannot be counted twice in
    the Energy Dashboard. The last value and its day survive a restart.
    """

    def __init__(
        self,
        coordinator: SolarManagerStatisticsCoordinator,
        description: SolarManagerSensorDescription,
        device_info: DeviceInfo,
        entry_id: str,
    ) -> None:
        super().__init__(coordinator, description, device_info, entry_id)
        self._key = description.key
        self._guarded = description.state_class == SensorStateClass.TOTAL_INCREASING
        self._last_value: float | None = None
        self._last_day: date | None = None

    async def async_added_to_hass(self) -> None:
        """Restore the last guarded value, then take the first reading."""
        await super().async_added_to_hass()
        if self._guarded and (last := await self.async_get_last_state()) is not None:
            try:
                self._last_value = float(last.state)
                self._last_day = date.fromisoformat(
                    str(last.attributes.get(ATTR_COUNTER_DATE))
                )
            except (TypeError, ValueError):
                self._last_value = None
                self._last_day = None
        self._update_value()

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_value()
        self.async_write_ha_state()

    def _update_value(self) -> None:
        data: dict = self.coordinator.data or {}
        raw = data.get(self._key)
        if not self._guarded:
            self._attr_native_value = raw
            return

        result = guard_daily_counter(raw, data.get("_day"), self._last_value, self._last_day)
        if result.held and raw is not None:
            _LOGGER.debug(
                "%s: ignored implausible value %s for %s, keeping %s",
                self.entity_id, raw, data.get("_day"), result.value,
            )
        self._last_value = result.value
        self._last_day = result.day
        self._attr_native_value = result.value

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if not self._guarded or self._last_day is None:
            return None
        return {ATTR_COUNTER_DATE: self._last_day.isoformat()}


# ---------------------------------------------------------------------------
# Forecast sensors
# ---------------------------------------------------------------------------

class SolarManagerForecastSensor(SolarManagerBaseEntity):
    """Sensor reading values from the forecast endpoint."""

    def __init__(
        self,
        coordinator: SolarManagerForecastCoordinator,
        description: SolarManagerSensorDescription,
        device_info: DeviceInfo,
        entry_id: str,
    ) -> None:
        super().__init__(coordinator, description, device_info, entry_id)
        self._key = description.key

    @property
    def native_value(self):
        data = self.coordinator.data
        if not isinstance(data, dict):
            return None
        return data.get(self._key)

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data
        if not isinstance(data, dict):
            return None
        return data.get("attributes")



# ---------------------------------------------------------------------------
# Tariff sensors
# ---------------------------------------------------------------------------

class SolarManagerTariffSensor(SolarManagerBaseEntity):
    """Current purchase or feed-in price in <currency>/kWh.

    The API states prices in the currency's minor unit (29.68 = 29.68 Rp.),
    the sensor reports CHF/kWh (0.2968) so the Energy Dashboard can use it.
    """

    def __init__(
        self,
        coordinator: SolarManagerTariffCoordinator,
        description: SolarManagerSensorDescription,
        device_info: DeviceInfo,
        entry_id: str,
        currency: str,
    ) -> None:
        super().__init__(coordinator, description, device_info, entry_id)
        self._attr_native_unit_of_measurement = f"{currency}/kWh"

    def _entry(self) -> tuple[float | None, dict[str, Any]]:
        data = self.coordinator.data or {}
        value = data.get(self.entity_description.value_path)
        if isinstance(value, (tuple, list)) and len(value) == 2:
            return value[0], value[1]
        return None, {}

    @property
    def native_value(self) -> float | None:
        price, _ = self._entry()
        return None if price is None else round(price / 100, 6)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        price, attrs = self._entry()
        if not attrs:
            return None
        return {**attrs, "price_minor_unit_per_kwh": price}


# ---------------------------------------------------------------------------
# Per-device sensors
# ---------------------------------------------------------------------------

class SolarManagerDeviceSensor(CoordinatorEntity, SensorEntity):
    """One live value of one device, read from the v3 data stream."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SolarManagerRealtimeCoordinator,
        device_id: str,
        field: str,
        uid_field: str,
        description: SolarManagerSensorDescription,
        device_info: DeviceInfo,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._device_id = device_id
        self._field = field
        self._device_info = device_info
        # Same scheme as before 1.1.0, so the recorded history is kept.
        self._attr_unique_id = f"{device_id}_{uid_field}"

    @property
    def device_info(self) -> DeviceInfo:
        return self._device_info

    def _live(self) -> dict[str, Any]:
        return live_values(self.coordinator.data, self._device_id)

    @property
    def native_value(self):
        return self._live().get(self._field)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        live = self._live()
        attrs = {k: live[k] for k in ("signal", "activeDevice") if k in live}
        return attrs or None


class SolarManagerLifetimeCounterSensor(SolarManagerDeviceSensor, RestoreSensor):
    """Lifetime energy counter (``iWhTotal``/``eWhTotal``, Wh).

    Never decreases: a missing value, ``-1`` or a lower reading keeps the
    last value, so the Energy Dashboard cannot count energy twice.
    """

    _last: float | None = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        # Restore the native value (Wh). The state itself is in the display
        # unit (kWh) and would look like a drop by a factor of 1000.
        if (last := await self.async_get_last_sensor_data()) is not None:
            try:
                self._last = float(last.native_value)
            except (TypeError, ValueError):
                self._last = None

    @property
    def native_value(self) -> float | None:
        self._last = guard_lifetime_counter(self._live().get(self._field), self._last)
        return self._last


class SolarManagerApplianceSensor(CoordinatorEntity, SensorEntity):
    """Appliance status (only available from the v1 per-device stream)."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: SolarManagerSensorCoordinator,
        device_id: str,
        field: str,
        description: SolarManagerSensorDescription,
        device_info: DeviceInfo,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._device_id = device_id
        self._field = field
        self._device_info = device_info
        self._attr_unique_id = f"{device_id}_{field}"

    @property
    def device_info(self) -> DeviceInfo:
        return self._device_info

    @property
    def native_value(self):
        for device in self.coordinator.data or []:
            if device["_id"] == self._device_id:
                return (device.get("status") or {}).get(self._field)
        return None


class SolarManagerApplianceStatusSensor(SolarManagerApplianceSensor):
    """Appliance status as text; the API's number is kept as an attribute."""

    @property
    def native_value(self) -> str | None:
        code = super().native_value
        if code is None:
            return None
        return APPLIANCE_STATUS_MAP.get(code, APPLIANCE_STATUS_OTHER)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        code = super().native_value
        return {"status_code": code} if code is not None else None
