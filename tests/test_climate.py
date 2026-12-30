"""Test vaillant-plus climate."""
from unittest.mock import patch

import pytest

from homeassistant.components.climate.const import (
    ClimateEntityFeature,
    PRESET_AWAY,
    PRESET_BOOST,
    PRESET_COMFORT,
    PRESET_ECO,
    PRESET_NONE,
    HVACAction,
    HVACMode,
)

from custom_components.vaillant_plus.climate import (
    VaillantGatewayClimate,
    VaillantVSmartClimate,
)


async def test_climate_actions(hass, device_api_client):
    """Test binary sensor."""
    climate = VaillantVSmartClimate(
        device_api_client,
    )

    assert climate.unique_id == "1_climate"
    assert climate.should_poll is False
    assert climate.translation_key == "central_heating"

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device"
    ) as send_command_func:
        await climate.async_set_temperature()
        send_command_func.assert_not_called()
        send_command_func.assert_not_awaited()

        await climate.async_set_preset_mode(PRESET_COMFORT)
        send_command_func.assert_not_called()
        send_command_func.assert_not_awaited()

        assert climate.preset_mode == PRESET_COMFORT

        await climate.async_set_preset_mode(PRESET_ECO)
        send_command_func.assert_not_called()
        send_command_func.assert_not_awaited()

        assert climate.preset_mode == PRESET_COMFORT

        await climate.async_set_temperature(temperature=30)
        send_command_func.assert_awaited_with({
            "Room_Temperature_Setpoint_Comfort": 30,
        })

        await climate.async_set_hvac_mode(HVACMode.OFF)
        send_command_func.assert_awaited_with({
            "Heating_Enable": False
        })

        await climate.async_set_hvac_mode(HVACMode.HEAT)
        send_command_func.assert_awaited_with({
            "Heating_Enable": True,
            "Mode_Setting_CH": "Cruising",
        })


async def test_climate_turn_on_off(hass, device_api_client):
    """climate.turn_on / turn_off map onto the heating enable attribute."""
    device_api_client._device_attrs = {
        "Heating_Enable": 1,
        "Room_Temperature": 20.5,
        "Room_Temperature_Setpoint_Comfort": 22,
    }
    climate = VaillantVSmartClimate(device_api_client)

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device"
    ) as send_command_func:
        await climate.async_turn_off()
        send_command_func.assert_awaited_with({"Heating_Enable": False})
        # Optimistically applied, so the UI does not snap back while the
        # cloud takes its time to echo the change.
        assert climate.hvac_mode == HVACMode.OFF
        assert climate.hvac_action == HVACAction.OFF

        await climate.async_turn_on()
        send_command_func.assert_awaited_with(
            {"Heating_Enable": True, "Mode_Setting_CH": "Cruising"}
        )
        assert climate.hvac_mode == HVACMode.HEAT


async def test_climate_target_temperature_is_applied_optimistically(
    hass, device_api_client
):
    """A new setpoint shows immediately instead of after the websocket echo."""
    device_api_client._device_attrs = {
        "Heating_Enable": 1,
        "Room_Temperature_Setpoint_Comfort": 22,
    }
    climate = VaillantVSmartClimate(device_api_client)

    with patch("custom_components.vaillant_plus.VaillantClient.control_device"):
        await climate.async_set_temperature(temperature=24)

    assert climate.native_target_temperature == 24


async def test_water_heater_operation_is_applied_optimistically(
    hass, device_api_client
):
    """Switching DHW on shows immediately in the entity state."""
    from custom_components.vaillant_plus.const import WATER_HEATER_ON
    from custom_components.vaillant_plus.water_heater import VaillantWaterHeater

    device_api_client._device_attrs = {
        "DHW_setpoint": 45,
        "WarmStar_Tank_Loading_Enable": 0,
    }
    water_heater = VaillantWaterHeater(device_api_client)

    with patch("custom_components.vaillant_plus.VaillantClient.control_device"):
        await water_heater.async_turn_on()

    assert water_heater.current_operation == WATER_HEATER_ON


async def test_climate_failed_command_raises_and_does_not_change_state(
    hass, device_api_client
):
    """A command that never reached the cloud must not look successful.

    `control_device` returns False once it has exhausted its retries, and
    nothing re-sends the command, so the device keeps its old state.
    """
    from homeassistant.exceptions import HomeAssistantError

    device_api_client._device_attrs = {
        "Heating_Enable": 1,
        "Room_Temperature_Setpoint_Comfort": 22,
    }
    climate = VaillantVSmartClimate(device_api_client)

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=False,
    ):
        with pytest.raises(HomeAssistantError):
            await climate.async_set_temperature(temperature=24)

        with pytest.raises(HomeAssistantError):
            await climate.async_turn_off()

    assert climate.native_target_temperature == 22
    assert climate.hvac_mode == HVACMode.HEAT


async def test_water_heater_failed_command_raises(hass, device_api_client):
    """The same for the water heater."""
    from homeassistant.exceptions import HomeAssistantError

    from custom_components.vaillant_plus.const import WATER_HEATER_OFF
    from custom_components.vaillant_plus.water_heater import VaillantWaterHeater

    device_api_client._device_attrs = {
        "DHW_setpoint": 45,
        "WarmStar_Tank_Loading_Enable": 0,
    }
    water_heater = VaillantWaterHeater(device_api_client)

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=False,
    ):
        with pytest.raises(HomeAssistantError):
            await water_heater.async_turn_on()

    assert water_heater.current_operation == WATER_HEATER_OFF
    assert water_heater.native_target_temperature == 45


# Key set captured from a real gateway (productId 81, verboseName
# "WiFiGateway"). Note what is absent: no `Flow_temperature`, and none of the
# `Lower/Upper_Limitation_of_CH_Setpoint` pair the vSMART sends. It names its
# room reading `indoor_temperature`.
GATEWAY_ATTRS = {
    "Heating_Enable": 1,
    "Flow_Temperature_Setpoint": 45,
    "indoor_temperature": 21,
    "Mode_Setting_CH": "Cruising",
    "ebus_status": 1,
}

# The same gateway before a boiler is bound to it (`ebus_status: 0`): every
# reading is the raw eBUS "no data" sentinel rather than an absent key.
GATEWAY_UNPAIRED_ATTRS = {
    "Heating_Enable": 0,
    "Flow_Temperature_Setpoint": 127.5,
    "DHW_setpoint": 127.5,
    "indoor_temperature": 255,
    "Mode_Setting_CH": "Cruising",
    "ebus_status": 0,
}


async def test_gateway_controls_the_flow_temperature(hass, device_api_client):
    """A gateway targets the central heating flow setpoint."""
    device_api_client._device_attrs = dict(GATEWAY_ATTRS)
    climate = VaillantGatewayClimate(device_api_client)

    # No measured flow temperature in this capture, and the room reading is
    # not a stand-in for it.
    assert climate.native_current_temperature is None
    assert climate.native_target_temperature == 45
    # No CH setpoint limits reported here, so the fixed range applies.
    assert climate.min_temp == 30.0
    assert climate.max_temp == 75.0
    assert climate.hvac_action == HVACAction.IDLE

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device"
    ) as send_command_func:
        await climate.async_set_temperature(temperature=50)
        send_command_func.assert_awaited_with({"Flow_Temperature_Setpoint": 50})


async def test_gateway_advertises_no_comfort_preset(hass, device_api_client):
    """PRESET_MODE must not be advertised without a room setpoint.

    Home Assistant rejects an entity that offers the feature and then returns
    None for the mode.
    """
    device_api_client._device_attrs = dict(GATEWAY_ATTRS)
    gateway = VaillantGatewayClimate(device_api_client)
    vsmart = VaillantVSmartClimate(device_api_client)

    assert not gateway.supported_features & ClimateEntityFeature.PRESET_MODE
    assert vsmart.supported_features & ClimateEntityFeature.PRESET_MODE
    assert vsmart.preset_mode == PRESET_COMFORT


async def test_gateway_ignores_no_data_sentinels(hass, device_api_client):
    """A gateway with no boiler must report nothing, not 127.5 / 255."""
    device_api_client._device_attrs = dict(GATEWAY_UNPAIRED_ATTRS)
    climate = VaillantGatewayClimate(device_api_client)

    assert climate.native_current_temperature is None
    assert climate.native_target_temperature is None
    # Neither temperature is known, so no claim about heating can be made.
    assert climate.hvac_action == HVACAction.OFF


async def test_gateway_sends_cruising_like_a_vsmart(hass, device_api_client):
    """Both families report Mode_Setting_CH, so both are sent it."""
    device_api_client._device_attrs = dict(GATEWAY_ATTRS)
    climate = VaillantGatewayClimate(device_api_client)

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device"
    ) as send_command_func:
        await climate.async_turn_on()
        send_command_func.assert_awaited_with({
            "Heating_Enable": True,
            "Mode_Setting_CH": "Cruising",
        })


async def test_setup_creates_the_entity_for_the_resolved_family(
    hass, device_api_client
):
    """The class is chosen from the device list, not from the attributes.

    The gateway payload here carries no `Flow_Temperature_Setpoint`, so an
    attribute-sniffing implementation would classify it as a vSMART. Only the
    device list says what it is.
    """
    from homeassistant.helpers.dispatcher import async_dispatcher_send
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.vaillant_plus.climate import async_setup_entry
    from custom_components.vaillant_plus.const import (
        API_CLIENT,
        DISPATCHERS,
        DOMAIN,
        EVT_DEVICE_CONNECTED,
    )

    entry = MockConfigEntry(domain=DOMAIN, data={"did": "1"}, entry_id="1")
    entry.add_to_hass(hass)
    hass.data.setdefault(DOMAIN, {API_CLIENT: {}, DISPATCHERS: {}})
    hass.data[DOMAIN][API_CLIENT][entry.entry_id] = device_api_client
    hass.data[DOMAIN][DISPATCHERS]["1"] = []

    device_api_client._device.platform = 1
    device_api_client._device.product_verbose_name = "WiFiGateway"

    added = []
    await async_setup_entry(hass, entry, added.extend)

    device_api_client._device_attrs = {"Heating_Enable": 1}
    async_dispatcher_send(hass, EVT_DEVICE_CONNECTED.format("1"), {"Heating_Enable": 1})
    await hass.async_block_till_done()

    assert len(added) == 1
    assert isinstance(added[0], VaillantGatewayClimate)


async def _setup_climate(hass, device_api_client, platform):
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.vaillant_plus.climate import async_setup_entry
    from custom_components.vaillant_plus.const import API_CLIENT, DISPATCHERS, DOMAIN

    entry = MockConfigEntry(domain=DOMAIN, data={"did": "1"}, entry_id="1")
    entry.add_to_hass(hass)
    hass.data.setdefault(DOMAIN, {API_CLIENT: {}, DISPATCHERS: {}})
    hass.data[DOMAIN][API_CLIENT][entry.entry_id] = device_api_client
    hass.data[DOMAIN][DISPATCHERS]["1"] = []
    device_api_client._device.platform = platform

    added = []
    await async_setup_entry(hass, entry, added.extend)
    return added


async def _connect(hass, device_api_client, attrs):
    from homeassistant.helpers.dispatcher import async_dispatcher_send

    from custom_components.vaillant_plus.const import EVT_DEVICE_CONNECTED

    device_api_client._device_attrs = dict(attrs)
    async_dispatcher_send(hass, EVT_DEVICE_CONNECTED.format("1"), dict(attrs))
    await hass.async_block_till_done()


async def test_gateway_climate_does_not_wait_for_heating_enable(
    hass, device_api_client
):
    """The device list identifies a gateway, so the first frame is enough;
    the mode is unknown rather than OFF until `Heating_Enable` arrives."""
    added = await _setup_climate(hass, device_api_client, platform=1)

    await _connect(hass, device_api_client, {"Flow_Temperature_Setpoint": 45})

    assert len(added) == 1
    assert isinstance(added[0], VaillantGatewayClimate)
    assert added[0].hvac_mode is None


async def test_gateway_reporting_platform_zero_gets_gateway_climate(
    hass, device_api_client
):
    """#81: a familyCONNECT VC 100p CN reporting platform 0 is still a gateway,
    so it controls the flow temperature rather than a room temperature."""
    device_api_client._device.product_verbose_name = "WiFiGateway"
    added = await _setup_climate(hass, device_api_client, platform=0)

    await _connect(hass, device_api_client, {"Flow_Temperature_Setpoint": 45})

    assert len(added) == 1
    assert isinstance(added[0], VaillantGatewayClimate)


async def test_vsmart_climate_waits_for_a_heating_state(hass, device_api_client):
    """Unrecognised devices fall back to vSMART, so it still needs evidence."""
    added = await _setup_climate(hass, device_api_client, platform=0)

    await _connect(hass, device_api_client, {"Room_Temperature": 21})
    assert added == []

    await _connect(
        hass, device_api_client, {"Room_Temperature": 21, "Enabled_Heating": 1}
    )
    assert len(added) == 1
    assert isinstance(added[0], VaillantVSmartClimate)


async def test_vsmart_turn_off_is_applied_optimistically_with_both_enable_attrs(
    hass, device_api_client
):
    """A real vSMART reports both `Heating_Enable` and `Enabled_Heating`.

    Only `Heating_Enable` is written, but the state is read from
    `Enabled_Heating`, so the written value is mirrored to it locally: without
    that, turning the heating off snaps back to HEAT until the cloud echoes.
    """
    device_api_client._device_attrs = {
        "Heating_Enable": 1,
        "Enabled_Heating": 1,
        "Room_Temperature": 20.5,
        "Room_Temperature_Setpoint_Comfort": 22,
    }
    climate = VaillantVSmartClimate(device_api_client)

    with patch("custom_components.vaillant_plus.VaillantClient.control_device"):
        await climate.async_turn_off()

    assert climate.hvac_mode == HVACMode.OFF
    assert climate.hvac_action == HVACAction.OFF


async def test_gateway_compares_flow_temperatures_not_the_room(
    hass, device_api_client
):
    """A gateway's setpoint is a flow temperature; the room is not compared to it.

    With a 21 °C room against a 45 °C flow setpoint the heating would always
    look like it is running.
    """
    device_api_client._device_attrs = {
        **GATEWAY_ATTRS,
        "Flow_temperature": 47.5,
    }
    climate = VaillantGatewayClimate(device_api_client)

    assert climate.native_current_temperature == 47.5
    assert climate.hvac_action == HVACAction.IDLE

    device_api_client._device_attrs["Flow_temperature"] = 38
    assert climate.hvac_action == HVACAction.HEATING


async def test_gateway_without_measured_flow_claims_no_heating(
    hass, device_api_client
):
    """No measured flow temperature: nothing to compare, so no HEATING claim."""
    device_api_client._device_attrs = dict(GATEWAY_ATTRS)
    climate = VaillantGatewayClimate(device_api_client)

    assert climate.native_current_temperature is None
    assert climate.hvac_action == HVACAction.IDLE


async def test_gateway_uses_the_central_heating_limits_it_reports(
    hass, device_api_client
):
    """A gateway bound to a boiler reports its CH setpoint range; use it.

    Captured from a familyCONNECT on a turboTEC plus: 30-60 °C. Offering 75
    would let Home Assistant send a setpoint the boiler does not accept.
    """
    device_api_client._device_attrs = {
        **GATEWAY_ATTRS,
        "Lower_Limitation_of_CH_Setpoint": 30,
        "Upper_Limitation_of_CH_Setpoint": 60,
    }
    climate = VaillantGatewayClimate(device_api_client)

    assert climate.min_temp == 30
    assert climate.max_temp == 60

    # Sentinels or no limits at all: the fixed range applies.
    device_api_client._device_attrs["Upper_Limitation_of_CH_Setpoint"] = 127.5
    assert climate.max_temp == 75.0


@pytest.mark.parametrize("enabled", [0, 1])
async def test_vsmart_follows_enabled_heating_changed_elsewhere(
    hass, device_api_client, enabled
):
    """A change made at the thermostat or in the app may update only
    `Enabled_Heating`, leaving the last written `Heating_Enable` behind."""
    device_api_client._device_attrs = {
        "Heating_Enable": 1 - enabled,
        "Enabled_Heating": enabled,
        "Room_Temperature": 20.5,
        "Room_Temperature_Setpoint_Comfort": 22,
    }
    climate = VaillantVSmartClimate(device_api_client)

    assert climate.hvac_mode == (HVACMode.HEAT if enabled else HVACMode.OFF)


async def test_vsmart_turn_on_is_mirrored_to_enabled_heating(hass, device_api_client):
    device_api_client._device_attrs = {
        "Heating_Enable": 0,
        "Enabled_Heating": 0,
        "Room_Temperature": 20.5,
        "Room_Temperature_Setpoint_Comfort": 22,
    }
    climate = VaillantVSmartClimate(device_api_client)

    with patch("custom_components.vaillant_plus.VaillantClient.control_device"):
        await climate.async_turn_on()

    assert climate.hvac_mode == HVACMode.HEAT
    assert device_api_client.device_attrs["Enabled_Heating"] == 1


async def test_gateway_reads_only_heating_enable(hass, device_api_client):
    device_api_client._device_attrs = {**GATEWAY_ATTRS, "Heating_Enable": 0}
    climate = VaillantGatewayClimate(device_api_client)

    assert climate.hvac_mode == HVACMode.OFF


@pytest.mark.parametrize(
    ("burn_status", "action"),
    [
        (4, HVACAction.HEATING),  # S.4: burner on, central heating
        ("4", HVACAction.HEATING),
        (14, HVACAction.IDLE),  # S.14: burner on, hot water
        (7, HVACAction.IDLE),  # S.7: pump overrun
        (8, HVACAction.IDLE),  # S.8: anti-cycling
        (30, HVACAction.IDLE),  # S.30: room thermostat blocks heating
    ],
)
async def test_gateway_heating_action_follows_the_burner(
    hass, device_api_client, burn_status, action
):
    """The flow cools below its setpoint whenever the burner rests, so the
    status code decides, not the temperatures. Codes as observed in #62."""
    device_api_client._device_attrs = {
        **GATEWAY_ATTRS,
        "Heating_Enable": 1,
        "Flow_temperature": 25,
        "burn_status": burn_status,
    }
    climate = VaillantGatewayClimate(device_api_client)

    assert climate.hvac_action == action


async def test_gateway_without_burn_status_compares_temperatures(
    hass, device_api_client
):
    attrs = {**GATEWAY_ATTRS, "Heating_Enable": 1, "Flow_temperature": 25}
    attrs.pop("burn_status", None)
    device_api_client._device_attrs = attrs
    climate = VaillantGatewayClimate(device_api_client)

    assert climate.hvac_action == HVACAction.HEATING


async def test_gateway_heating_off_ignores_the_burner(hass, device_api_client):
    device_api_client._device_attrs = {
        **GATEWAY_ATTRS,
        "Heating_Enable": 0,
        "burn_status": 4,
    }
    climate = VaillantGatewayClimate(device_api_client)

    assert climate.hvac_action == HVACAction.OFF


async def test_gateway_setpoint_moves_in_half_degrees(hass, device_api_client):
    device_api_client._device_attrs = dict(GATEWAY_ATTRS)
    climate = VaillantGatewayClimate(device_api_client)

    assert climate.target_temperature_step == 0.5


async def test_climate_native_temperature_properties(hass, device_api_client):
    """Native temperature properties are always exposed; legacy aliases only on HA < 2026.11."""
    from homeassistant.components.climate import ClimateEntity
    from homeassistant.const import UnitOfTemperature

    from custom_components.vaillant_plus.climate import VaillantClimate

    device_api_client._device_attrs = {
        "Heating_Enable": 1,
        "Room_Temperature": 20.5,
        "Room_Temperature_Setpoint_Comfort": 22.5,
    }
    climate = VaillantVSmartClimate(device_api_client)

    assert climate.native_temperature_unit == UnitOfTemperature.CELSIUS
    assert climate.native_current_temperature == 20.5
    assert climate.native_target_temperature == 22.5

    has_native = hasattr(ClimateEntity, "native_temperature_unit")
    for legacy_attr in ("temperature_unit", "current_temperature", "target_temperature"):
        assert (legacy_attr in VaillantClimate.__dict__) is (not has_native)
        if not has_native:
            assert getattr(climate, legacy_attr) == getattr(
                climate, f"native_{legacy_attr}"
            )


async def test_vsmart_supports_hvac_mode_auto(hass, device_api_client):
    """vSMART exposes HVACMode.AUTO mapped to Mode_Setting_CH='Auto'."""
    device_api_client._device_attrs = {
        "Heating_Enable": 0,
        "Enabled_Heating": 0,
        "Mode_Setting_CH": "Auto",
        "Room_Temperature": 20.5,
        "Room_Temperature_Setpoint_Comfort": 22,
    }
    climate = VaillantVSmartClimate(device_api_client)

    assert HVACMode.AUTO in climate.hvac_modes
    # Disabled heating is still OFF even when Mode_Setting_CH is Auto.
    assert climate.hvac_mode == HVACMode.OFF

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await climate.async_set_hvac_mode(HVACMode.AUTO)

    control.assert_awaited_once_with({
        "Heating_Enable": True,
        "Mode_Setting_CH": "Auto",
    })
    assert climate.hvac_mode == HVACMode.AUTO
    assert device_api_client.device_attrs["Enabled_Heating"] == 1

    # Switching back to HEAT restores Cruising mode.
    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await climate.async_set_hvac_mode(HVACMode.HEAT)

    control.assert_awaited_once_with({
        "Heating_Enable": True,
        "Mode_Setting_CH": "Cruising",
    })
    assert climate.hvac_mode == HVACMode.HEAT


async def test_gateway_ngb_presets(hass, device_api_client):
    """An NGB gateway exposes boost (rapid) and away (leaving home) presets."""
    device_api_client._device_attrs = {
        **GATEWAY_ATTRS,
        "ngb:CH_hyper_mode": 0,
        "ngb:CH_rapid_setpoint": 60,
        "ngb:CH_leaving_home_setpoint": 35,
    }
    climate = VaillantGatewayClimate(device_api_client)

    assert climate.supported_features & ClimateEntityFeature.PRESET_MODE
    assert climate.preset_modes == [PRESET_NONE, PRESET_BOOST, PRESET_AWAY]
    assert climate.preset_mode == PRESET_NONE

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await climate.async_set_preset_mode(PRESET_BOOST)
        control.assert_awaited_with({
            "ngb:CH_hyper_mode": 1,
            "ngb:CH_rapid_setpoint": 60,
        })
        assert climate.preset_mode == PRESET_BOOST

        await climate.async_set_preset_mode(PRESET_AWAY)
        control.assert_awaited_with({
            "ngb:CH_hyper_mode": 2,
            "ngb:CH_leaving_home_setpoint": 35,
        })
        assert climate.preset_mode == PRESET_AWAY

        await climate.async_set_preset_mode(PRESET_NONE)
        control.assert_awaited_with({"ngb:CH_hyper_mode": 0})
        assert climate.preset_mode == PRESET_NONE


async def test_gateway_ngb_presets_omit_invalid_setpoints(hass, device_api_client):
    """Sentinel or absent rapid/away setpoints are not sent when switching preset."""
    device_api_client._device_attrs = {
        **GATEWAY_ATTRS,
        "ngb:CH_hyper_mode": 0,
        "ngb:CH_rapid_setpoint": 127.5,
    }
    climate = VaillantGatewayClimate(device_api_client)

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await climate.async_set_preset_mode(PRESET_BOOST)
        control.assert_awaited_with({"ngb:CH_hyper_mode": 1})

        await climate.async_set_preset_mode(PRESET_AWAY)
        control.assert_awaited_with({"ngb:CH_hyper_mode": 2})


@pytest.mark.parametrize(
    ("hyper_mode", "expected_payload"),
    [
        (1, {"Heating_Enable": False, "ngb:CH_hyper_mode": 0}),
        (2, {"Heating_Enable": False, "ngb:CH_hyper_mode": 0}),
        (0, {"Heating_Enable": False}),
    ],
)
async def test_gateway_turn_off_clears_active_ngb_hyper_mode(
    hass, device_api_client, hyper_mode, expected_payload
):
    """Turning off heating while boost/away is active clears ngb:CH_hyper_mode."""
    device_api_client._device_attrs = {
        **GATEWAY_ATTRS,
        "ngb:CH_hyper_mode": hyper_mode,
    }
    climate = VaillantGatewayClimate(device_api_client)

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await climate.async_set_hvac_mode(HVACMode.OFF)

    control.assert_awaited_once_with(expected_payload)
    assert climate.hvac_mode == HVACMode.OFF
    assert climate.preset_mode == PRESET_NONE
