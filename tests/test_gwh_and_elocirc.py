"""Tests for GWH-gateway, turboMAG, and eloCIRC device family support."""
from __future__ import annotations

from unittest.mock import patch

from homeassistant.helpers.dispatcher import async_dispatcher_send

from custom_components.vaillant_plus.binary_sensor import (
    async_setup_entry as async_setup_binary_sensor,
)
from custom_components.vaillant_plus.climate import (
    async_setup_entry as async_setup_climate,
)
from custom_components.vaillant_plus.const import (
    API_CLIENT,
    DISPATCHERS,
    DOMAIN,
    EVT_DEVICE_CONNECTED,
    WATER_HEATER_OFF,
    WATER_HEATER_ON,
)
from custom_components.vaillant_plus.select import (
    SELECT_DESCRIPTIONS,
    VaillantSelectEntity,
)
from custom_components.vaillant_plus.sensor import (
    async_setup_entry as async_setup_sensor,
)
from custom_components.vaillant_plus.switch import (
    SWITCH_DESCRIPTIONS,
    VaillantSwitchEntity,
)
from custom_components.vaillant_plus.water_heater import (
    VaillantGasWaterHeater,
    async_setup_entry as async_setup_water_heater,
)

from .common import MockConfigEntry


async def _init_entry(hass, device_api_client):
    entry = MockConfigEntry(domain=DOMAIN, data={"did": "1"}, entry_id="1")
    entry.add_to_hass(hass)
    hass.data.setdefault(DOMAIN, {API_CLIENT: {}, DISPATCHERS: {}})
    hass.data[DOMAIN][API_CLIENT][entry.entry_id] = device_api_client
    hass.data[DOMAIN][DISPATCHERS]["1"] = []
    return entry


async def _connect(hass, device_api_client, attrs):
    device_api_client._device_attrs = dict(attrs)
    async_dispatcher_send(hass, EVT_DEVICE_CONNECTED.format("1"), dict(attrs))
    await hass.async_block_till_done()


async def test_gwh_gateway_creates_gas_water_heater_and_no_climate(
    hass, device_api_client
):
    """GWH-gateway creates VaillantGasWaterHeater (GWH:* attrs) and no climate entity."""
    device_api_client._device.platform = 1
    device_api_client._device.product_verbose_name = "WiFiGateway"
    device_api_client._device.sub_product_key = "f47c51c89915d1288e4b1d1c3b705512"

    entry = await _init_entry(hass, device_api_client)
    climates, heaters = [], []
    await async_setup_climate(hass, entry, climates.extend)
    await async_setup_water_heater(hass, entry, heaters.extend)

    await _connect(
        hass,
        device_api_client,
        {
            "GWH:GWH_enable": 1,
            "GWH:GWH_setpoint": 45,
            "GWH:GWH_mode": 0,
            "GWH:ZCW_enable": 1,
            "GWH:ZCW_status": 0,
            "Lower_Limitation_of_DHW_Setpoint": 38,
            "Upper_Limitation_of_DHW_Setpoint": 60,
        },
    )

    assert climates == []
    assert len(heaters) == 1
    wh = heaters[0]
    assert isinstance(wh, VaillantGasWaterHeater)
    assert wh.current_operation == WATER_HEATER_ON
    assert wh.native_target_temperature == 45
    assert wh.min_temp == 38
    assert wh.max_temp == 60

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await wh.async_set_temperature(temperature=48)
        control.assert_awaited_with({"GWH:GWH_setpoint": 48})

        await wh.async_turn_off()
        control.assert_awaited_with({"GWH:GWH_enable": 0})
        assert wh.current_operation == WATER_HEATER_OFF

        await wh.async_turn_on()
        control.assert_awaited_with({"GWH:GWH_enable": 1})
        assert wh.current_operation == WATER_HEATER_ON


async def test_turbomag_controls_dhw_switch_and_setpoint(hass, device_api_client):
    """turboMAG writes DHW_switch and DHW_setpoint and creates no climate entity."""
    device_api_client._device.product_key = "4ded9ed2d02c43a4a99ce2c41e18bc86"

    entry = await _init_entry(hass, device_api_client)
    climates, heaters = [], []
    await async_setup_climate(hass, entry, climates.extend)
    await async_setup_water_heater(hass, entry, heaters.extend)

    await _connect(
        hass,
        device_api_client,
        {"DHW_switch": 1, "DHW_setpoint": 42},
    )

    assert climates == []
    assert len(heaters) == 1
    wh = heaters[0]
    assert isinstance(wh, VaillantGasWaterHeater)
    assert wh.current_operation == WATER_HEATER_ON
    assert wh.native_target_temperature == 42

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await wh.async_set_temperature(temperature=46)
        control.assert_awaited_with({"DHW_setpoint": 46})

        await wh.async_turn_off()
        control.assert_awaited_with({"DHW_switch": 0})


async def test_elocirc_creates_no_climate_or_water_heater_and_exposes_controls(
    hass, device_api_client
):
    """eloCIRC skips climate/water_heater and exposes sensors, binary sensors, switch, selects."""
    device_api_client._device.product_key = "cc381b83261c44e3871116dd33ee1850"

    entry = await _init_entry(hass, device_api_client)
    climates, heaters, sensors, bin_sensors = [], [], [], []
    await async_setup_climate(hass, entry, climates.extend)
    await async_setup_water_heater(hass, entry, heaters.extend)
    await async_setup_sensor(hass, entry, sensors.extend)
    await async_setup_binary_sensor(hass, entry, bin_sensors.extend)

    attrs = {
        "Pump_mode": False,
        "Pump_Switch": True,
        "HT_effective_flag": True,
        "Temp_Accomplish": False,
        "Pump_not_reach": False,
        "Pump_Speed_Set": "中速",
        "T2_Set": "中",
        "T3_Set": "高",
        "T2_Get": 41.5,
        "T3_Get": 33.0,
        "Pump_Rev_PWM": 75,
    }
    await _connect(hass, device_api_client, attrs)

    assert climates == []
    assert heaters == []
    assert {s.entity_description.key for s in sensors} == {
        "T2_Get",
        "T3_Get",
        "Pump_Rev_PWM",
        "cloud_unread_messages",
    }
    assert {b.entity_description.key for b in bin_sensors} == {
        "Pump_Switch",
        "HT_effective_flag",
        "Temp_Accomplish",
        "Pump_not_reach",
    }

    # Test Pump_mode switch writes boolean True/False.
    pump_desc = next(d for d in SWITCH_DESCRIPTIONS if d.key == "Pump_mode")
    pump_switch = VaillantSwitchEntity(device_api_client, pump_desc)
    pump_switch.update_from_latest_data(attrs)
    assert pump_switch.is_on is False
    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await pump_switch.async_turn_on()
        control.assert_awaited_with({"Pump_mode": True})
        assert pump_switch.is_on is True

    # Test eloCIRC selects map Chinese strings and integer aliases to HA options.
    speed_desc = next(d for d in SELECT_DESCRIPTIONS if d.key == "Pump_Speed_Set")
    speed_select = VaillantSelectEntity(device_api_client, speed_desc)
    speed_select.update_from_latest_data({"Pump_Speed_Set": "中速"})
    assert speed_select.current_option == "medium"
    speed_select.update_from_latest_data({"Pump_Speed_Set": 0})
    assert speed_select.current_option == "high"
    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await speed_select.async_select_option("low")
        control.assert_awaited_with({"Pump_Speed_Set": "低速"})
        assert speed_select.current_option == "low"

    t3_desc = next(d for d in SELECT_DESCRIPTIONS if d.key == "T3_Set")
    t3_select = VaillantSelectEntity(device_api_client, t3_desc)
    t3_select.update_from_latest_data({"T3_Set": "高"})
    assert t3_select.current_option == "high"
    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await t3_select.async_select_option("medium")
        control.assert_awaited_with({"T3_Set": "中"})
        assert t3_select.current_option == "medium"


async def test_gwh_and_boiler_water_heater_edge_branches(hass, device_api_client):
    """Cover GWH missing discovery attrs, WarmStar fallback, None temperature, and Tank_temperature."""
    from custom_components.vaillant_plus.water_heater import VaillantWaterHeater

    # GWH without any GWH discovery attrs skips entity creation.
    device_api_client._device.platform = 1
    device_api_client._device.product_verbose_name = "WiFiGateway"
    device_api_client._device.sub_product_key = "f47c51c89915d1288e4b1d1c3b705512"
    entry = await _init_entry(hass, device_api_client)
    heaters = []
    await async_setup_water_heater(hass, entry, heaters.extend)
    await _connect(hass, device_api_client, {"Unrelated": 1})
    assert heaters == []

    # Standalone GWH with WarmStar_Tank_Loading_Enable fallback and None temperature no-op.
    device_api_client._device_attrs = {"WarmStar_Tank_Loading_Enable": 1, "DHW_setpoint": 45}
    gwh = VaillantGasWaterHeater(device_api_client)
    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await gwh.async_set_temperature()  # no temperature kwarg -> no-op
        control.assert_not_awaited()
        await gwh.async_turn_off()
        control.assert_awaited_once_with({"WarmStar_Tank_Loading_Enable": 0})

    # GWH with no temperature/operation attrs returns None cleanly.
    device_api_client._device_attrs = {}
    assert gwh.native_current_temperature is None
    assert gwh.native_target_temperature is None
    assert gwh.current_operation is None

    # Boiler VaillantWaterHeater uses Tank_temperature when present and handles None current/target/op.
    device_api_client._device_attrs = {"Tank_temperature": 48.5}
    wh = VaillantWaterHeater(device_api_client)
    assert wh.native_current_temperature == 48.5
    assert wh.native_target_temperature is None
    assert wh.current_operation is None
