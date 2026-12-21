"""Set up the integration in Home Assistant against a mocked API."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.solarmanager.api.client import SolarManagerApiError
from custom_components.solarmanager.const import DOMAIN

from .conftest import BAT, CAR, DISH, INV, METER, V3_DEVICES, V3_STREAM, V3_TARIFFS

ORPHAN = "ffffffffffffffffffff6afd"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


def _client_mock():
    client = AsyncMock()
    client.get_data_stream.return_value = V3_STREAM
    client.get_devices.return_value = V3_DEVICES
    client.get_tariffs.return_value = V3_TARIFFS
    client.get_statistics.return_value = {"production": 1000, "consumption": 2000}
    client.get_daily_energy.return_value = {"iWh": 1, "eWh": 2, "bdWh": 3, "bcWh": 4}
    client.get_forecast.return_value = {"data": []}
    client.get_sensor_stream.return_value = {
        "date": "x", "data": {"_id": DISH, "homeApplianceStatus": 2, "remainingTime": "00:00"},
    }
    client.get_tariff_dynamic.side_effect = SolarManagerApiError("400", status=400)
    return client


async def _setup(hass: HomeAssistant, client):
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="ENTRY",
        data={"name": "Solar Manager", "username": "u", "password": "p", "smid": "SM1"},
    )
    entry.add_to_hass(hass)
    # Leftovers of earlier versions: an orphaned "Switches" device + switch,
    # and the gateway inverter mode select.
    dev_reg = dr.async_get(hass)
    orphan = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(DOMAIN, f"ENTRY_{ORPHAN}")}, name="Switches"
    )
    ent_reg = er.async_get(hass)
    ent_reg.async_get_or_create(
        "switch", DOMAIN, f"ENTRY_{ORPHAN}_switch", config_entry=entry, device_id=orphan.id
    )
    ent_reg.async_get_or_create("select", DOMAIN, "ENTRY_inverter_mode", config_entry=entry)
    with patch("custom_components.solarmanager.SolarManagerClient", return_value=client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    return entry


def _state_by_uid(hass, domain, unique_id):
    ent_reg = er.async_get(hass)
    entity_id = ent_reg.async_get_entity_id(domain, DOMAIN, unique_id)
    assert entity_id, f"no {domain} with unique_id {unique_id}"
    return hass.states.get(entity_id)


async def test_setup_entities(hass: HomeAssistant):
    hass.config.currency = "CHF"
    client = _client_mock()
    await _setup(hass, client)

    # Device power sensors keep their old unique_id and now have values
    assert _state_by_uid(hass, "sensor", f"{INV}_currentPower").state == "731"
    assert _state_by_uid(hass, "sensor", f"{BAT}_currentPower").state == "303"
    assert _state_by_uid(hass, "sensor", f"{CAR}_currentPower").state == "0"
    assert _state_by_uid(hass, "sensor", f"{METER}_currentPower").state == "498"
    assert _state_by_uid(hass, "sensor", f"{BAT}_soc").state == "10"
    # Lifetime counters (-1 means not available -> no sensor)
    assert float(_state_by_uid(hass, "sensor", f"{METER}_iWhTotal").state) == pytest.approx(10297.44)
    assert float(_state_by_uid(hass, "sensor", f"{METER}_eWhTotal").state) == pytest.approx(14059.88)
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{INV}_iWhTotal") is None
    # Appliance
    assert _state_by_uid(hass, "sensor", f"{DISH}_homeApplianceStatus").state == "2"
    # Gateway values from the v3 stream under the old keys
    assert _state_by_uid(hass, "sensor", "ENTRY_currentPvGeneration").state == "731"
    assert _state_by_uid(hass, "sensor", "ENTRY_gridImportPower").state == "498"
    # Tariffs
    purchase = _state_by_uid(hass, "sensor", "ENTRY_tariff_purchase")
    assert float(purchase.state) == pytest.approx(0.2968)
    assert purchase.attributes["unit_of_measurement"] == "CHF/kWh"
    assert float(_state_by_uid(hass, "sensor", "ENTRY_tariff_feed_in").state) == pytest.approx(0.12)
    client.get_tariff_dynamic.assert_not_called()

    # Selects show the real mode
    assert _state_by_uid(hass, "select", "ENTRY_battery_mode").state == "Standard (actively controlled)"
    assert _state_by_uid(hass, "select", f"ENTRY_{CAR}_ev_mode").state == "Always Charge"
    # Inverter: power limit instead of a mode
    assert _state_by_uid(hass, "number", f"ENTRY_{INV}_power_limit").state == "100"

    # Leftovers are gone, no switches for this plant
    ent_reg = er.async_get(hass)
    assert ent_reg.async_get_entity_id("switch", DOMAIN, f"ENTRY_{ORPHAN}_switch") is None
    assert ent_reg.async_get_entity_id("select", DOMAIN, "ENTRY_inverter_mode") is None
    assert dr.async_get(hass).async_get_device({(DOMAIN, f"ENTRY_{ORPHAN}")}) is None
    assert hass.states.async_entity_ids("switch") == []

    # Device names come from the tag / model
    names = {d.name for d in dr.async_entries_for_config_entry(dr.async_get(hass), "ENTRY")}
    assert {"Solar-Batterie", "Auto-Ladestation", "Huawei SUN2000", "Huawei SM", "Miele Dishwasher"} <= names

    # No secret from the device configuration ends up in any state
    for state in hass.states.async_all():
        assert "SECRET" not in repr(state.as_dict())


async def test_controls_use_documented_paths(hass: HomeAssistant):
    client = _client_mock()
    await _setup(hass, client)
    bat = er.async_get(hass).async_get_entity_id("select", DOMAIN, "ENTRY_battery_mode")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": bat, "option": "Manual: Discharge"}, blocking=True
    )
    client.set_battery_mode.assert_awaited_once_with(BAT, 3, 1)
    assert hass.states.get(bat).state == "Manual: Discharge"  # pending until stream confirms

    car = er.async_get(hass).async_get_entity_id("select", DOMAIN, f"ENTRY_{CAR}_ev_mode")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": car, "option": "Solar Only"}, blocking=True
    )
    client.set_ev_charger_mode.assert_awaited_once_with(CAR, 1)

    inv = er.async_get(hass).async_get_entity_id("number", DOMAIN, f"ENTRY_{INV}_power_limit")
    await hass.services.async_call(
        "number", "set_value", {"entity_id": inv, "value": 70}, blocking=True
    )
    client.set_inverter_power_limit.assert_awaited_once_with(INV, 70)


async def test_v1_fallback(hass: HomeAssistant):
    client = _client_mock()
    client.get_data_stream.side_effect = SolarManagerApiError("gone", status=404)
    client.get_gateway_stream.return_value = {
        "currentPvGeneration": 435,
        "devices": [{"_id": INV, "currentPowerInvSm": 500}],
    }
    await _setup(hass, client)
    assert _state_by_uid(hass, "sensor", f"{INV}_currentPower").state == "500"
