"""Set up the integration in Home Assistant against a mocked API."""
from __future__ import annotations

import json
from copy import deepcopy
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    mock_restore_cache_with_extra_data,
)

from custom_components.solarmanager.api.client import SolarManagerApiError, SolarManagerClient
from custom_components.solarmanager.const import DOMAIN
from custom_components.solarmanager.diagnostics import async_get_config_entry_diagnostics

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
        data={"name": "Solar Manager", "username": "me@example.com", "password": "pw-123", "smid": "SM1"},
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
    dish = _state_by_uid(hass, "sensor", f"{DISH}_homeApplianceStatus")
    assert dish.state == "not_running"
    assert dish.attributes["status_code"] == 2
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
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), "ENTRY")
    assert all((DOMAIN, f"ENTRY_{ORPHAN}") not in d.identifiers for d in devices)
    assert hass.states.async_entity_ids("switch") == []

    # Device names come from the tag / model
    names = {d.name for d in devices}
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


def _stream(device_id, **values):
    stream = deepcopy(V3_STREAM)
    next(d for d in stream["devices"] if d["_id"] == device_id).update(values)
    return stream


async def _poll(hass, client, stream):
    client.get_data_stream.return_value = stream
    await hass.data[DOMAIN]["ENTRY"]["realtime"].async_refresh()
    await hass.async_block_till_done()


@pytest.fixture
def clock():
    with patch("custom_components.solarmanager.helpers.time.monotonic") as monotonic:
        monotonic.return_value = 1000.0
        yield monotonic


async def test_mode_does_not_jump_back(hass: HomeAssistant, clock):
    """Switching there and back quickly, as seen on a real plant.

    The stream lags behind: when "Always Charge" is selected again it still
    reports 0 from before, and only then 1 from the first command.
    """
    client = _client_mock()
    await _setup(hass, client)
    car = er.async_get(hass).async_get_entity_id("select", DOMAIN, f"ENTRY_{CAR}_ev_mode")

    async def select(option):
        await hass.services.async_call(
            "select", "select_option", {"entity_id": car, "option": option}, blocking=True
        )

    await select("Solar Only")
    clock.return_value += 8
    await select("Always Charge")
    assert hass.states.get(car).state == "Always Charge"
    for seconds, mode in ((2, 0), (3, 1), (10, 0), (10, 0)):
        clock.return_value += seconds
        await _poll(hass, client, _stream(CAR, mode=mode))
        assert hass.states.get(car).state == "Always Charge"

    # Confirmed: a change made elsewhere (e.g. in the app) shows immediately
    clock.return_value += 10
    await _poll(hass, client, _stream(CAR, mode=3))
    assert hass.states.get(car).state == "Do Not Charge"


async def test_unconfirmed_mode_expires(hass: HomeAssistant, clock):
    client = _client_mock()
    await _setup(hass, client)
    car = er.async_get(hass).async_get_entity_id("select", DOMAIN, f"ENTRY_{CAR}_ev_mode")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": car, "option": "Solar Only"}, blocking=True
    )
    clock.return_value += 91
    await _poll(hass, client, V3_STREAM)
    assert hass.states.get(car).state == "Always Charge"


async def test_power_limit_does_not_jump_back(hass: HomeAssistant, clock):
    client = _client_mock()
    await _setup(hass, client)
    inv = er.async_get(hass).async_get_entity_id("number", DOMAIN, f"ENTRY_{INV}_power_limit")
    await hass.services.async_call(
        "number", "set_value", {"entity_id": inv, "value": 70}, blocking=True
    )
    assert float(hass.states.get(inv).state) == 70
    for seconds, percent in ((2, 100), (10, 70), (10, 70)):
        clock.return_value += seconds
        await _poll(hass, client, _stream(INV, targetPercent=percent))
        assert float(hass.states.get(inv).state) == 70
    clock.return_value += 10
    await _poll(hass, client, _stream(INV, targetPercent=100))
    assert float(hass.states.get(inv).state) == 100


@pytest.mark.parametrize(
    ("code", "state"),
    [(4, "running"), (5, "not_running"), (3, "other"), (None, "unknown")],
)
async def test_appliance_status(hass: HomeAssistant, code, state):
    client = _client_mock()
    client.get_sensor_stream.return_value = {"data": {"homeApplianceStatus": code}}
    await _setup(hass, client)
    dish = _state_by_uid(hass, "sensor", f"{DISH}_homeApplianceStatus")
    assert dish.state == state
    assert dish.attributes.get("status_code") == code


async def test_v1_fallback(hass: HomeAssistant):
    client = _client_mock()
    client.get_data_stream.side_effect = SolarManagerApiError("gone", status=404)
    client.get_gateway_stream.return_value = {
        "currentPvGeneration": 435,
        "devices": [{"_id": INV, "currentPowerInvSm": 500}],
    }
    await _setup(hass, client)
    assert _state_by_uid(hass, "sensor", f"{INV}_currentPower").state == "500"


async def test_lifetime_counter_restores_native_unit(hass: HomeAssistant):
    """The state is shown in kWh, but the restored value must be in Wh."""
    ent_reg = er.async_get(hass)
    client = _client_mock()
    entry = await _setup(hass, client)
    entity_id = ent_reg.async_get_entity_id("sensor", DOMAIN, f"{METER}_iWhTotal")
    assert await hass.config_entries.async_unload(entry.entry_id)
    mock_restore_cache_with_extra_data(
        hass,
        [(State(entity_id, "10300"), {"native_value": 10300000, "native_unit_of_measurement": "Wh"})],
    )
    # The first reading after the restart is lower than the restored one
    stream = deepcopy(V3_STREAM)
    client.get_data_stream.return_value = stream
    with patch("custom_components.solarmanager.SolarManagerClient", return_value=client):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert float(hass.states.get(entity_id).state) == pytest.approx(10300)


async def test_timeout_becomes_api_error():
    session = MagicMock()
    session.get.side_effect = TimeoutError()
    session.put.side_effect = TimeoutError()
    client = SolarManagerClient(session, "u", "p", "SM1")
    with pytest.raises(SolarManagerApiError):
        await client.get_data_stream()
    with pytest.raises(SolarManagerApiError):
        await client.set_ev_charger_mode(CAR, 1)


async def test_diagnostics_contain_no_secrets(hass: HomeAssistant):
    client = _client_mock()
    client.get_sensors.return_value = V3_DEVICES

    async def _get(path, params=None):
        if path.endswith("/devices"):
            return V3_DEVICES
        if path.endswith("/data/stream"):
            return V3_STREAM
        raise SolarManagerApiError(f"API error 404 for https://x{path}", status=404)

    client._get.side_effect = _get
    entry = await _setup(hass, client)
    result = await async_get_config_entry_diagnostics(hass, entry)
    text = json.dumps(result)
    assert "SECRET" not in text
    assert "someone" not in text
    assert not any(s in text for s in ("SM1", "me@example.com", "pw-123"))
    assert result["api"]["v3_stream"]["devices"][0]["power"] == 731
    assert result["api"]["v3_devices"][2]["data"]["chargingMode"] == 0
    assert result["api"]["v3_devices"][2]["deviceKey"] == "easee Home"
