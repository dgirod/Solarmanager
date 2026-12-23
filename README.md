# ☀️ Solar Manager for Home Assistant

[![GitHub Release](https://img.shields.io/github/release/dgirod/Solarmanager.svg)](https://github.com/dgirod/Solarmanager/releases)
[![License](https://img.shields.io/github/license/dgirod/Solarmanager.svg)](LICENSE)

See your solar system, battery and home energy in Home Assistant, and control your devices, all from your **[Solar Manager](https://www.solarmanager.ch)** account.

---

## ✨ What you get

- ⚡ **Live data every 10 seconds:** solar production, consumption, battery and grid
- 📊 **Daily totals** ready for the Home Assistant **Energy Dashboard**
- 🔌 **Your devices** appear automatically: inverter, battery, heat pump, EV charger, smart meter, smart plugs, water heater, appliances
- 🎛️ **Control** battery, heat pump, EV charger and more, right from Home Assistant
- 💰 **Electricity prices:** purchase and feed-in tariff from your Solar Manager account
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

> 💡 For costs, use the **Purchase Tariff** and **Feed-in Tariff** sensors as price entities. They show the prices stored in your Solar Manager account.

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
<summary><b>Tariffs</b> (every 15 minutes)</summary>

| Sensor | Unit |
|--------|------|
| Purchase Tariff | CHF/kWh (your Home Assistant currency) |
| Feed-in Tariff | CHF/kWh (your Home Assistant currency) |

Fixed, high/low and dynamic tariffs are supported. A separate winter schedule is not evaluated yet.

</details>

<details>
<summary><b>Devices</b> (every 10 seconds)</summary>

| Device | Sensors |
|--------|---------|
| Inverter | Power, Total Production |
| Smart meter | Power (import + / export −), Total Grid Import, Total Grid Export |
| Battery | Power (charge + / discharge −), State of Charge, Total Charged |
| EV charger | Power, Total Charged, Target Current, Target Phases |
| Appliance (e.g. dishwasher) | Status (running / not running), Remaining Time |
| Heat pump, water heater, smart plug, switch, V2X | Power, Temperature |

A sensor only appears if Solar Manager provides the value for your device. Devices that no longer exist in Solar Manager are removed when Home Assistant starts.

</details>

<details>
<summary><b>Controls</b></summary>

The selection always shows the mode your device is really in.

| Entity | Options |
|--------|---------|
| Battery Mode | Standard, Eco, Peak Shaving, Manual: Charge / Discharge / Off, Tariff Optimized, Standard (actively controlled), Aria |
| EV charger: Charging Mode | Always Charge, Solar Only, Solar & Optimized, Do Not Charge, Constant Current, Minimal & Solar, Min. Charge Quantity, Charging Target (SoC), Aria |
| Inverter: Power Limit | 0–100 % (lower values reduce your solar production) |
| Heat pump: Mode | No Mode, On, Off, Solar Only, Solar & Tariff Optimized, No Control, Normal Operation, OEM 14, Aria |
| Water heater: Mode | On, Off, Solar Only, Solar & Tariff Optimized, No Control, Eco, Aria |
| V2X: Mode | Always Charge, Solar Optimized, Solar & Tariff Optimized, Manual: Charge / Discharge / Off, Charging Target (SoC) |
| Car charging system: Charging Mode | Maximum Performance, Optimized, No Charging |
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
