"""Tests for Vaillant select entities."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vaillant_plus.const import (
    API_CLIENT,
    DISPATCHERS,
    DOMAIN,
    EVT_DEVICE_CONNECTED,
)
from custom_components.vaillant_plus.select import (
    SELECT_DESCRIPTIONS,
    VaillantSelectEntity,
    async_setup_entry,
)


async def _setup(hass, device_api_client):
    entry = MockConfigEntry(domain=DOMAIN, data={"did": "1"}, entry_id="1")
    entry.add_to_hass(hass)
    hass.data.setdefault(DOMAIN, {API_CLIENT: {}, DISPATCHERS: {}})
    hass.data[DOMAIN][API_CLIENT][entry.entry_id] = device_api_client
    hass.data[DOMAIN][DISPATCHERS]["1"] = []

    added = []
    await async_setup_entry(hass, entry, added.extend)
    return added


async def _connect(hass, device_api_client, attrs):
    device_api_client._device_attrs = dict(attrs)
    async_dispatcher_send(hass, EVT_DEVICE_CONNECTED.format("1"), dict(attrs))
    await hass.async_block_till_done()


def _desc(key: str):
    return next(d for d in SELECT_DESCRIPTIONS if d.key == key)


async def test_select_discovery_and_deduplication(hass, device_api_client):
    """Select entities are discovered for matching attributes and added once."""
    added = await _setup(hass, device_api_client)

    attrs = {
        "Heating_Curve": 1.2,
        "Heating_System_Setting": "radiator",
        "DHW_Function": "warmstart",
        "Mode_Setting_DHW": "Cruising",
    }
    await _connect(hass, device_api_client, attrs)
    assert len(added) == 4

    # Reconnecting with the same payload does not duplicate entities.
    await _connect(hass, device_api_client, attrs)
    assert len(added) == 4


async def test_heating_curve_normalizes_and_writes_numeric(hass, device_api_client):
    """Heating_Curve normalizes floats/strings to option keys and writes numbers."""
    device_api_client._device_attrs = {"Heating_Curve": 1.0}
    entity = VaillantSelectEntity(device_api_client, _desc("Heating_Curve"))
    assert entity.unique_id == "1_Heating_Curve"

    entity.update_from_latest_data({"Heating_Curve": 1.0})
    assert entity.current_option == "1"

    entity.update_from_latest_data({"Heating_Curve": "1.50"})
    assert entity.current_option == "1.5"

    entity.update_from_latest_data({"Heating_Curve": "invalid"})
    assert entity.current_option is None

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await entity.async_select_option("2")
        control.assert_awaited_with({"Heating_Curve": 2})
        assert type(control.await_args.args[0]["Heating_Curve"]) is int
        assert entity.current_option == "2"

        await entity.async_select_option("1.2")
        control.assert_awaited_with({"Heating_Curve": 1.2})
        assert type(control.await_args.args[0]["Heating_Curve"]) is float
        assert entity.current_option == "1.2"


async def test_heating_system_setting_handles_unset_and_writes(hass, device_api_client):
    """'not_setted' maps to unknown while remaining selectable."""
    device_api_client._device_attrs = {"Heating_System_Setting": "not_setted"}
    entity = VaillantSelectEntity(device_api_client, _desc("Heating_System_Setting"))
    entity.update_from_latest_data(device_api_client.device_attrs)
    assert entity.current_option is None

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await entity.async_select_option("floor_heating")

    control.assert_awaited_once_with({"Heating_System_Setting": "floor_heating"})
    assert entity.current_option == "floor_heating"


async def test_mode_setting_dhw_maps_between_ha_and_cloud_values(
    hass, device_api_client
):
    """Mode_Setting_DHW exposes lowercase HA options and sends capitalized cloud values."""
    device_api_client._device_attrs = {"Mode_Setting_DHW": "Auto"}
    entity = VaillantSelectEntity(device_api_client, _desc("Mode_Setting_DHW"))
    entity.update_from_latest_data(device_api_client.device_attrs)
    assert entity.current_option == "auto"

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await entity.async_select_option("active")

    control.assert_awaited_once_with({"Mode_Setting_DHW": "Active"})
    assert entity.current_option == "active"
    assert device_api_client.device_attrs["Mode_Setting_DHW"] == "Active"


async def test_dhw_function_and_failed_write_keeps_previous_state(
    hass, device_api_client
):
    """A failed select command raises HomeAssistantError and keeps prior state."""
    device_api_client._device_attrs = {"DHW_Function": "warmstart"}
    entity = VaillantSelectEntity(device_api_client, _desc("DHW_Function"))
    entity.update_from_latest_data(device_api_client.device_attrs)
    assert entity.current_option == "warmstart"

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=False,
    ), pytest.raises(HomeAssistantError):
        await entity.async_select_option("tank_loading")

    assert entity.current_option == "warmstart"
    assert device_api_client.device_attrs["DHW_Function"] == "warmstart"
