# ☀️ Solar Manager for Home Assistant

[![GitHub Release](https://img.shields.io/github/release/dgirod/Solarmanager.svg)](https://github.com/dgirod/Solarmanager/releases)
[![License](https://img.shields.io/github/license/dgirod/Solarmanager.svg)](LICENSE)

See your solar system, battery and home energy in Home Assistant, and control your devices, all from your **[Solar Manager](https://www.solarmanager.ch)** account.

---

## ✨ What you get

- ⚡ **Live data every 10 seconds:** solar production, consumption, battery and grid
- 📊 **Daily totals** ready for the Home Assistant **Energy Dashboard**
- 🔌 **Your devices** appear automatically: inverter, battery, heat pump, EV charger, smart plugs, water heater
- 🎛️ **Control** battery, heat pump, EV charger and more, right from Home Assistant
- 🌤️ **PV forecast** for the rest of today and for tomorrow
- 🇩🇪 🇬🇧 German and English

---

## 📦 Installation

1. In Home Assistant, open **Settings → Marketplace**.
2. Search for **Solar Manager** and click **Download**.
3. **Restart** Home Assistant.

> Can't find it? Add `https://github.com/dgirod/Solarmanager` as a custom repository (type **Integration**) in the Marketplace, then search again.

---

## ⚙️ Setup

1. Go to **Settings → Devices & Services → Add Integration**.
2. Search for **Solar Manager**.
3. Enter your login details:

| Field | Where to find it |
|-------|------------------|
| **E-Mail** | Your solarmanager.ch login |
| **Password** | Your solarmanager.ch password |
| **Smart Manager ID (SMID)** | solarmanager.ch → Settings (looks like `SM-123456`) |

That's it. Your sensors and devices appear within a few seconds. 🎉

---

## 🔋 Energy Dashboard

Open **Settings → Dashboards → Energy** and select these sensors:

| Dashboard slot | Sensor |
|----------------|--------|
| Solar production | Daily PV Production |
| Grid consumption | Daily Grid Purchase |
| Return to grid | Daily Grid Feed-In |
| Battery charge | Daily Battery Charged |
| Battery discharge | Daily Battery Discharged |

> 💡 Electricity prices are not provided by Solar Manager. Enter a fixed price in the Energy Dashboard instead.

---

## 📋 All entities

<details>
<summary><b>Live sensors</b> (every 10 seconds)</summary>

| Sensor | Unit |
|--------|------|
| PV Generation | W |
| Power Consumption | W |
| Battery Power (charge + / discharge −) | W |
| Battery Charge Power / Discharge Power | W |
| Grid Power (import + / export −) | W |
| Grid Import Power / Grid Export Power | W |
| Self Consumption Power | W |
| Battery State of Charge | % |

</details>

<details>
<summary><b>Daily totals</b> (every 5 minutes)</summary>

| Sensor | Unit |
|--------|------|
| Daily PV Production | Wh |
| Daily Consumption | Wh |
| Daily Self Consumption | Wh |
| Daily Grid Feed-In | Wh |
| Daily Grid Purchase | Wh |
| Daily Battery Charged / Discharged | Wh |
| Self Consumption Rate | % |
| Autarchy Degree | % |

The totals reset at midnight and never go down during the day, so the Energy Dashboard never counts anything twice.

</details>

<details>
<summary><b>PV forecast</b> (every 30 minutes)</summary>

| Sensor | Unit |
|--------|------|
| PV Forecast Today (rest of the day from now) | Wh |
| PV Forecast Tomorrow | Wh |

</details>

<details>
<summary><b>Devices</b> (every 30 seconds)</summary>

Every device in your Solar Manager gets its own sensors, for example power, temperature, state of charge or charging status.

</details>

<details>
<summary><b>Controls</b></summary>

| Entity | Options |
|--------|---------|
| Battery Mode | auto, charge, discharge, idle |
| Inverter Mode | auto, off, manual |
| Heat Pump Mode | auto, on, off, boost |
| EV Charger Mode | Always Charge, Solar Only, Solar & Optimized, Minimal & Solar, Constant Current, Min. Charge Quantity, Do Not Charge |
| V2X Mode | auto, charge, discharge, idle |
| Water Heater Mode | auto, on, off, boost |
| Smart plugs & switches | on / off |

</details>

---

## 🛠️ Problems?

| Message | What to do |
|---------|------------|
| **Cannot connect** | Check your internet connection and that solarmanager.ch is reachable. |
| **Invalid auth** | Check e-mail, password and SMID (`SM-123456`). |
| **A device is missing** | Only devices that are active in your Solar Manager show up. Look at **Settings → System → Logs**. |

Still stuck? [Open an issue](https://github.com/dgirod/Solarmanager/issues) and attach the diagnostics file:
**Settings → Devices & Services → Solar Manager → ⋮ → Download diagnostics**. Logins and personal data are removed automatically. Please have a quick look at the file before you share it.

---

MIT License · Inspired by [goir/ha-solarmanager-ch](https://github.com/goir/ha-solarmanager-ch) · Not an official Solar Manager product
