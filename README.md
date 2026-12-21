# Solar Manager — Home Assistant Integration

[![HACS Badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![GitHub Release](https://img.shields.io/github/release/dgirod/Solarmanager.svg)](https://github.com/dgirod/Solarmanager/releases)
[![License](https://img.shields.io/github/license/dgirod/Solarmanager.svg)](LICENSE)

Home Assistant integration for the **Solar Manager** smart energy management system (solarmanager.ch). Install via HACS.

---

## Features

- **~40–80 sensors** depending on your installation
- Real-time data updated every **10 seconds**
- Daily energy statistics updated every **5 minutes**
- PV production forecast for today and tomorrow
- Per-device sensors (inverter, smart meter, battery, EV charger, appliances, heat pump, V2X, smart plugs, water heater)
- Purchase and feed-in tariff sensors
- **Control entities**: set operating modes for battery, EV charger, heat pump, water heater, V2X; inverter power limit
- **Smart plug and switch** control
- Full **Energy Dashboard** integration
- German and English translations
- No external Python dependencies

---

## Installation via HACS

1. Open HACS in your Home Assistant instance.
2. Go to **Integrations** → click the three-dot menu → **Custom repositories**.
3. Add `https://github.com/dgirod/Solarmanager` as category **Integration**.
4. Click **Download** on the Solar Manager card.
5. Restart Home Assistant.
6. Go to **Settings → Devices & Services → Add Integration** and search for **Solar Manager**.

---

## Configuration

You will need:

| Field | Description |
|-------|-------------|
| **Name** | A friendly name for this integration |
| **E-Mail** | Your solarmanager.ch login e-mail |
| **Password** | Your solarmanager.ch password |
| **Smart Manager ID (SMID)** | Found in solarmanager.ch → Settings (format: `SM-XXXXXX`) |

---

## Sensors

### Real-time (updated every 10 s)

| Sensor | Description | Unit |
|--------|-------------|------|
| PV Generation | Current solar production | W |
| Power Consumption | Current total consumption | W |
| Battery Power | Charge (+) / Discharge (−) | W |
| Grid Power | Import (+) / Export (−) | W |
| Grid Import Power | Grid consumption only | W |
| Grid Export Power | Grid feed-in only | W |
| Self Consumption Power | Solar used directly | W |
| Battery State of Charge | Battery level | % |

### Daily Statistics (updated every 5 min)

| Sensor | Description | Unit |
|--------|-------------|------|
| Daily PV Production | Total solar produced today | Wh |
| Daily Consumption | Total energy consumed today | Wh |
| Daily Self Consumption | Solar used directly today | Wh |
| Daily Grid Feed-In | Exported to grid today | Wh |
| Daily Grid Purchase | Imported from grid today | Wh |
| Daily Battery Charged | Battery charged today | Wh |
| Daily Battery Discharged | Battery discharged today | Wh |
| Self Consumption Rate | % of solar used directly | % |
| Autarchy Degree | % of consumption from solar | % |

The daily counters reset at **local midnight**. Within a day they never decrease: if the API returns a lower value (incomplete data, a temporary `0`), the last value is kept, so the Energy Dashboard cannot count energy twice. Each counter carries a `counter_date` attribute with the day its value belongs to; the value survives a Home Assistant restart.

### Forecast (updated every 30 min)

| Sensor | Description | Unit |
|--------|-------------|------|
| PV Forecast Today | Expected production today | Wh |
| PV Forecast Tomorrow | Expected production tomorrow | Wh |

### Tariffs (updated every 15 min)

| Sensor | Description | Unit |
|--------|-------------|------|
| Purchase Tariff | Current grid purchase price | CHF/kWh |
| Feed-in Tariff | Current feed-in compensation | CHF/kWh |

Read from `/v3/users/{smId}/tariffs`. Single and variable (high/low schedule) tariffs are supported; dynamic prices are only requested when the tariff type is `dynamic`. Both sensors can be used as price entities in the Energy Dashboard.

### Device-specific (updated every 10 s)

All live device values come from one call to `/v3/users/{smId}/data/stream`. Devices are named after their Solar Manager tag, otherwise after their model.

| Device | Sensors |
|--------|---------|
| Inverter | Power, Total Production (lifetime, kWh) |
| Smart meter | Power (+ import / − export), Total Grid Import, Total Grid Export (lifetime, kWh) |
| Battery | Power (+ charge / − discharge), State of Charge, Total Charged (lifetime, kWh) |
| Car charger | Power, Total Charged (lifetime, kWh), Target Current, Target Phases |
| Appliance (e.g. dishwasher) | Status, Remaining Time |
| Heat pump, water heater, smart plug, switch, V2X | Power, Temperature (where reported) |

A sensor is only created when the API reports the value for your device (a counter of `-1` means "not available"). Lifetime counters never decrease, so a bad reading cannot be counted twice in the Energy Dashboard.

---

## Control Entities

All controls use `PUT /v1|v2/control/<type>/{deviceId}` as documented in the [API spec](https://external-web.solar-manager.ch/swagger). Selects show the **real** mode reported by the device (`devices[].mode`), not the last option chosen in Home Assistant.

| Entity | Options |
|--------|---------|
| Battery Mode | Standard, Eco, Peak Shaving, Manual: Charge / Discharge / Off, Tariff Optimized, Standard (actively controlled), Aria |
| Car charger Charging Mode | Always Charge, Solar Only, Solar & Optimized, Do Not Charge, Constant Current, Minimal & Solar, Min. Charge Quantity, Charging Target (SoC), Aria |
| Inverter Power Limit (number) | 0–100 % active power limit (the inverter has no mode) |
| Heat pump Mode | No Mode, On, Off, Solar Only, Solar & Tariff Optimized, No Control, Normal Operation, OEM 14, Aria |
| Water heater Mode | On, Off, Solar Only, Solar & Tariff Optimized, No Control, Eco, Aria |
| V2X Mode | Always Charge, Solar Optimized, Solar & Tariff Optimized, Manual: Charge / Discharge / Off, Charging Target (SoC) |
| Car charging system Mode | Maximum Performance, Optimized, No Charging |

Smart plugs and switches appear as switch entities (on = mode 1, off = mode 2); their state is read back from `switchState`.

Devices and switches that the API no longer reports are removed from Home Assistant at startup.

---

## Energy Dashboard Setup

After installation, go to **Settings → Dashboards → Energy** and map the sensors:

| Dashboard slot | Sensor |
|----------------|--------|
| Solar production | `sensor.solar_manager_daily_pv_production` |
| Grid consumption | `sensor.solar_manager_daily_grid_purchase` |
| Grid return | `sensor.solar_manager_daily_grid_feed_in` |
| Battery charge | `sensor.solar_manager_daily_battery_charged` |
| Battery discharge | `sensor.solar_manager_daily_battery_discharged` |
| Home consumption | `sensor.solar_manager_daily_consumption` |

Alternatively use the lifetime counters of the smart meter (Total Grid Import / Export) for grid consumption and return, and the Purchase / Feed-in Tariff sensors as prices.

---

## Troubleshooting

**"Cannot connect" error during setup**
- Verify your internet connection.
- Check that the solarmanager.ch cloud is reachable.

**"Invalid auth" error**
- Double-check your e-mail address, password, and SMID.
- The SMID typically looks like `SM-123456` — find it in the solarmanager.ch web UI under Settings.

**Missing device sensors**
- Device-specific sensors only appear if devices are registered and active in your Solar Manager gateway.
- Check the HA logs (`Settings → System → Logs`) for details.

---

## License

MIT — see [LICENSE](LICENSE) for details.

## Credits

Inspired by [goir/ha-solarmanager-ch](https://github.com/goir/ha-solarmanager-ch). API: [solar-manager.ch](https://external-web.solar-manager.ch/swagger).
