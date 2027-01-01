"""Tests for recoVAIR ventilation and Heat Pump device family support."""
from __future__ import annotations

from unittest.mock import patch

from homeassistant.components.climate.const import HVACAction, HVACMode
from homeassistant.helpers.dispatcher import async_dispatcher_send

from custom_components.vaillant_plus.binary_sensor import (
    async_setup_entry as async_setup_binary_sensor,
)
from custom_components.vaillant_plus.climate import (
    VaillantHeatPumpClimate,
    async_setup_entry as async_setup_climate,
)
from custom_components.vaillant_plus.const import (
    API_CLIENT,
    DISPATCHERS,
    DOMAIN,
    EVT_DEVICE_CONNECTED,
)
from custom_components.vaillant_plus.fan import (
    VaillantVentilationFan,
    async_setup_entry as async_setup_fan,
)
from custom_components.vaillant_plus.number import (
    async_setup_entry as async_setup_number,
)
from custom_components.vaillant_plus.sensor import (
    async_setup_entry as async_setup_sensor,
)
from custom_components.vaillant_plus.switch import (
    async_setup_entry as async_setup_switch,
)
from custom_components.vaillant_plus.water_heater import (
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


async def test_recovair_creates_fan_sensors_binary_sensors_and_switch(
    hass, device_api_client
):
    """recoVAIR creates a fan entity, air quality/protection sensors, and schedule switch."""
    device_api_client._device.product_key = "95ed77cec87d4145bad5fa17c7079e92"

    entry = await _init_entry(hass, device_api_client)
    climates, heaters, fans, sensors, bin_sensors, switches = [], [], [], [], [], []
    await async_setup_climate(hass, entry, climates.extend)
    await async_setup_water_heater(hass, entry, heaters.extend)
    await async_setup_fan(hass, entry, fans.extend)
    await async_setup_sensor(hass, entry, sensors.extend)
    await async_setup_binary_sensor(hass, entry, bin_sensors.extend)
    await async_setup_switch(hass, entry, switches.extend)

    attrs = {
        "On_Off_State": 1,
        "Fan_Level_Set_MU": 2,
        "Fan_Level_Setpoint": 2,
        "Mode_Set_MU": 0,
        "Mode_Setting_VAIR": 0,
        "Time_Window_Enable": 1,
        "PM2_5_Supply_AirInlet": 12,
        "PM2_5_3rd": 48,
        "PM2_5_Room1": 15,
        "PM2_5_Room2": 18,
        "CO2_Room1": 620,
        "CO2_Room2": 580,
        "VOC_Room1": 1,
        "VOC_Room2": 2,
        "ExhaustAir_InletHumidity1": 45,
        "SupplyAir_InletTemperatue": 14.5,
        "ExhaustAir_OutletTemperatuer": 22.0,
        "Filter_Life_Usage": 78,
        "Filter_Exchange_Request": False,
        "Antifreeze": False,
        "CO_Protection": True,
        "CH4_Protection": False,
        "HighTemperatureProtection": False,
        "LowTemperatureProtection": False,
    }
    await _connect(hass, device_api_client, attrs)

    assert climates == []
    assert heaters == []
    assert len(fans) == 1
    fan = fans[0]
    assert isinstance(fan, VaillantVentilationFan)
    assert fan.is_on is True
    assert fan.percentage == 66
    assert fan.preset_mode == "auto"

    assert {s.entity_description.key for s in sensors} == {
        "PM2_5_Supply_AirInlet",
        "PM2_5_3rd",
        "PM2_5_Room1",
        "PM2_5_Room2",
        "CO2_Room1",
        "CO2_Room2",
        "VOC_Room1",
        "VOC_Room2",
        "ExhaustAir_InletHumidity1",
        "SupplyAir_InletTemperatue",
        "ExhaustAir_OutletTemperatuer",
        "Filter_Life_Usage",
        "cloud_unread_messages",
    }
    assert {b.entity_description.key for b in bin_sensors} == {
        "Filter_Exchange_Request",
        "Antifreeze",
        "CO_Protection",
        "CH4_Protection",
        "HighTemperatureProtection",
        "LowTemperatureProtection",
    }
    co_sensor = next(b for b in bin_sensors if b.entity_description.key == "CO_Protection")
    co_sensor.update_from_latest_data(attrs)
    assert co_sensor.is_on is True
    assert len(switches) == 1
    assert switches[0].entity_description.key == "Time_Window_Enable"
    switches[0].update_from_latest_data(attrs)
    assert switches[0].is_on is True

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await fan.async_set_percentage(100)
        control.assert_awaited_with({"Fan_Level_Setpoint": 3})
        assert fan.percentage == 100

        await fan.async_set_preset_mode("party")
        control.assert_awaited_with({"Mode_Setting_VAIR": 2})
        assert fan.preset_mode == "party"

        await fan.async_set_percentage(0)
        control.assert_awaited_with({"On_Off_State": 0})
        assert fan.is_on is False
        assert fan.percentage == 0

        await fan.async_turn_on(percentage=33, preset_mode="sleep")
        control.assert_awaited_with(
            {"On_Off_State": 1, "Fan_Level_Setpoint": 1, "Mode_Setting_VAIR": 3}
        )
        assert fan.is_on is True
        assert fan.percentage == 33
        assert fan.preset_mode == "sleep"

        await switches[0].async_turn_off()
        control.assert_awaited_with({"Time_Window_Enable": 0})
        assert switches[0].is_on is False


async def test_recovair_does_not_create_fan_for_gateway(hass, device_api_client):
    """Non-recoVAIR devices do not create a ventilation fan entity."""
    device_api_client._device.platform = 1
    device_api_client._device.product_verbose_name = "WiFiGateway"

    entry = await _init_entry(hass, device_api_client)
    fans = []
    await async_setup_fan(hass, entry, fans.extend)
    await _connect(hass, device_api_client, {"On_Off_State": 1, "Fan_Level_Set_MU": 2})
    assert fans == []


async def test_heat_pump_creates_climate_numbers_and_sensors(hass, device_api_client):
    """Heat pump creates VaillantHeatPumpClimate, setpoint numbers, and diagnostic sensors."""
    device_api_client._device.platform = 1
    device_api_client._device.product_verbose_name = "WiFiGateway"
    device_api_client._device.sub_product_key = "7dcc4b2c43369c9f7066248a7edc60e1"

    entry = await _init_entry(hass, device_api_client)
    climates, heaters, fans, numbers, sensors = [], [], [], [], []
    await async_setup_climate(hass, entry, climates.extend)
    await async_setup_water_heater(hass, entry, heaters.extend)
    await async_setup_fan(hass, entry, fans.extend)
    await async_setup_number(hass, entry, numbers.extend)
    await async_setup_sensor(hass, entry, sensors.extend)

    attrs = {
        "M04_768": "0001",
        "M03_6400": 2,
        "M03_6401": 14,
        "M03_6402": 42,
        "M03_6405": 2,
        "M03_6406": 0,
        "Flow_temperature": 38.5,
    }
    await _connect(hass, device_api_client, attrs)

    assert heaters == []
    assert fans == []
    assert len(climates) == 1
    climate = climates[0]
    assert isinstance(climate, VaillantHeatPumpClimate)
    assert climate.hvac_mode == HVACMode.HEAT
    assert climate.hvac_action == HVACAction.HEATING
    assert climate.native_target_temperature == 42
    assert climate.min_temp == 25.0
    assert climate.max_temp == 55.0

    assert {n.entity_description.key for n in numbers} == {"M03_6401", "M03_6402"}
    assert {s.entity_description.key for s in sensors} == {
        "Flow_temperature",
        "M04_768",
        "M03_6405",
        "M03_6406",
        "cloud_unread_messages",
    }

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await climate.async_set_temperature(temperature=45)
        control.assert_awaited_with({"M03_6402": 45})
        assert climate.native_target_temperature == 45

        await climate.async_set_hvac_mode(HVACMode.COOL)
        control.assert_awaited_with({"M03_6400": 1})
        assert climate.hvac_mode == HVACMode.COOL
        assert climate.hvac_action == HVACAction.COOLING
        assert climate.native_target_temperature == 14
        assert climate.min_temp == 7.0
        assert climate.max_temp == 25.0

        await climate.async_set_temperature(temperature=16)
        control.assert_awaited_with({"M03_6401": 16})
        assert climate.native_target_temperature == 16

        await climate.async_set_hvac_mode(HVACMode.OFF)
        control.assert_awaited_with({"M05_1": "FF00"})
        assert climate.hvac_mode == HVACMode.OFF
        assert climate.hvac_action == HVACAction.OFF

        await climate.async_set_hvac_mode(HVACMode.AUTO)
        control.assert_awaited_with({"M03_6400": 3, "M05_0": "FF00"})
        assert climate.hvac_mode == HVACMode.AUTO

        cool_number = next(n for n in numbers if n.entity_description.key == "M03_6401")
        await cool_number.async_set_native_value(18.0)
        control.assert_awaited_with({"M03_6401": 18})


async def test_recovair_fan_and_heat_pump_edge_branches(hass, device_api_client):
    """Cover recoVAIR fan and heat pump discovery guards, fallbacks, and invalid inputs."""
    from custom_components.vaillant_plus.climate import (
        HEAT_PUMP_HVAC_MODES,
        VaillantGatewayClimate,
        VaillantVSmartClimate,
    )
    from custom_components.vaillant_plus.fan import _parse_int

    assert _parse_int(None) is None
    assert _parse_int(True) is None
    assert _parse_int("bad") is None

    # recoVAIR fan discovery skips when discovery attrs are missing, and deduplicates on reconnect.
    device_api_client._device.product_key = "95ed77cec87d4145bad5fa17c7079e92"
    entry = await _init_entry(hass, device_api_client)
    fans = []
    await async_setup_fan(hass, entry, fans.extend)

    await _connect(hass, device_api_client, {"Unrelated_Attr": 1})
    assert fans == []

    await _connect(hass, device_api_client, {"Fan_Level_Setpoint": 2, "Mode_Setting_VAIR": 1})
    assert len(fans) == 1
    # Reconnect does not create a duplicate fan entity.
    await _connect(hass, device_api_client, {"Fan_Level_Setpoint": 2, "Mode_Setting_VAIR": 1})
    assert len(fans) == 1

    fan = fans[0]
    assert fan.unique_id == "1_ventilation"
    assert fan.is_on is None  # no On_Off_State
    assert fan.percentage == 66  # falls back to Fan_Level_Setpoint=2
    assert fan.preset_mode == "manual"  # falls back to Mode_Setting_VAIR=1

    # Boolean On_Off_State, zero/None speed, None preset, and unknown preset no-op.
    device_api_client._device_attrs = {
        "On_Off_State": True,
        "Fan_Level_Set_MU": 0,
        "Mode_Setting_VAIR": None,
    }
    assert fan.is_on is True
    assert fan.percentage == 0
    assert fan.preset_mode is None

    device_api_client._device_attrs = {"On_Off_State": False}
    assert fan.is_on is False
    assert fan.percentage == 0

    device_api_client._device_attrs = {"On_Off_State": True}
    assert fan.percentage is None

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await fan.async_set_preset_mode("nonexistent_preset")
        control.assert_not_awaited()

    # Heat pump edge cases: invalid hex/int, None hvac_mode, unknown hvac_mode, None temperature.
    hp = VaillantHeatPumpClimate(device_api_client)
    assert hp.hvac_modes == HEAT_PUMP_HVAC_MODES
    device_api_client._device_attrs = {}
    assert hp.hvac_mode is None

    device_api_client._device_attrs = {"M05_0": "ZZZZ", "M03_6400": "bad"}
    assert hp.hvac_mode is None

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await hp.async_set_hvac_mode(HVACMode.DRY)
        await hp.async_set_temperature()
        control.assert_not_awaited()

    # Non-NGB gateway preset properties and vSMART None hvac_mode.
    device_api_client._device_attrs = {"Heating_Enable": 1}
    gw = VaillantGatewayClimate(device_api_client)
    assert gw.preset_modes is None
    assert gw.preset_mode is None
    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await gw.async_set_preset_mode("boost")
        control.assert_not_awaited()

    device_api_client._device_attrs = {}
    vsmart = VaillantVSmartClimate(device_api_client)
    assert vsmart.hvac_mode is None
