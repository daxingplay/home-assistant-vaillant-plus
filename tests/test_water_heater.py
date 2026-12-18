"""Test vaillant-plus climate."""
from unittest.mock import patch

from custom_components.vaillant_plus.const import WATER_HEATER_OFF, WATER_HEATER_ON
from custom_components.vaillant_plus.water_heater import VaillantWaterHeater


async def test_water_heater_actions(hass, device_api_client):
    """Test binary sensor."""
    water_heater = VaillantWaterHeater(
        device_api_client,
    )

    assert water_heater.unique_id == "1_water_heater"
    assert water_heater.should_poll is False
    assert water_heater.translation_key == "domestic_hot_water"

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device"
    ) as send_command_func:
        await water_heater.async_set_temperature()
        send_command_func.assert_not_called()
        send_command_func.assert_not_awaited()

        await water_heater.async_set_operation_mode(WATER_HEATER_OFF)
        send_command_func.assert_awaited_with({
            "WarmStar_Tank_Loading_Enable": 0,
        })

        await water_heater.async_set_operation_mode(WATER_HEATER_ON)
        send_command_func.assert_awaited_with({
            "WarmStar_Tank_Loading_Enable": 1,
        })

        await water_heater.async_set_temperature(temperature=30)
        send_command_func.assert_awaited_with({
            "DHW_setpoint": 30,
        })

        # Device actions and scripts call turn_on/turn_off, see issue #34.
        await water_heater.async_turn_on()
        send_command_func.assert_awaited_with({
            "WarmStar_Tank_Loading_Enable": 1,
        })

        await water_heater.async_turn_off()
        send_command_func.assert_awaited_with({
            "WarmStar_Tank_Loading_Enable": 0,
        })


async def test_water_heater_supports_turn_on_off(hass, device_api_client):
    """The on/off feature must be advertised, or the services are rejected."""
    from homeassistant.components.water_heater import WaterHeaterEntityFeature

    water_heater = VaillantWaterHeater(device_api_client)

    assert water_heater.supported_features & WaterHeaterEntityFeature.ON_OFF
    assert water_heater.supported_features & WaterHeaterEntityFeature.OPERATION_MODE


async def test_water_heater_temperature_limits_have_fallbacks(hass, device_api_client):
    """Gateways that omit the DHW limits must not break the state write."""
    water_heater = VaillantWaterHeater(device_api_client)

    device_api_client._device_attrs = {}
    assert water_heater.min_temp == 35.0
    assert water_heater.max_temp == 65.0

    device_api_client._device_attrs = {
        "Lower_Limitation_of_DHW_Setpoint": 40,
        "Upper_Limitation_of_DHW_Setpoint": 60,
    }
    assert water_heater.min_temp == 40
    assert water_heater.max_temp == 60


async def test_water_heater_limits_ignore_no_data_sentinels(hass, device_api_client):
    """DHW limits reported as the eBUS "no data" sentinel fall back to defaults."""
    from custom_components.vaillant_plus.water_heater import VaillantWaterHeater

    device_api_client._device_attrs = {
        "DHW_setpoint": 45,
        "Lower_Limitation_of_DHW_Setpoint": 127.5,
        "Upper_Limitation_of_DHW_Setpoint": 127.5,
    }
    water_heater = VaillantWaterHeater(device_api_client)

    assert water_heater.min_temp == 35.0
    assert water_heater.max_temp == 65.0
    from homeassistant.components.water_heater import WaterHeaterEntity

    if hasattr(WaterHeaterEntity, "native_target_temperature_low"):
        assert water_heater.native_target_temperature_low is None
        assert water_heater.native_target_temperature_high is None
    else:
        assert water_heater.target_temperature_low is None
        assert water_heater.target_temperature_high is None


async def test_water_heater_native_temperature_properties(hass, device_api_client):
    """Native temperature properties are always exposed; legacy aliases only on HA < 2026.11."""
    from homeassistant.components.water_heater import WaterHeaterEntity
    from homeassistant.const import UnitOfTemperature

    device_api_client._device_attrs = {
        "Flow_temperature": 42.5,
        "DHW_setpoint": 50.0,
    }
    water_heater = VaillantWaterHeater(device_api_client)

    assert water_heater.native_temperature_unit == UnitOfTemperature.CELSIUS
    assert water_heater.native_current_temperature == 42.5
    assert water_heater.native_target_temperature == 50.0

    has_native = hasattr(WaterHeaterEntity, "native_temperature_unit")
    for legacy_attr in ("temperature_unit", "current_temperature", "target_temperature"):
        assert (legacy_attr in VaillantWaterHeater.__dict__) is (not has_native)
        if not has_native:
            assert getattr(water_heater, legacy_attr) == getattr(
                water_heater, f"native_{legacy_attr}"
            )
