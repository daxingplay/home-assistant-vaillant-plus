"""Tests for Phase 4 cloud sensors, eBUS button, and Home Assistant services."""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.dispatcher import async_dispatcher_send
from vaillant_plus_cn_api import (
    GAS_STATISTICS_DAILY,
    GAS_STATISTICS_MONTHLY,
    RequestError,
)

from custom_components.vaillant_plus.button import (
    async_setup_entry as async_setup_button,
)
from custom_components.vaillant_plus.const import (
    API_CLIENT,
    DISPATCHERS,
    DOMAIN,
    EVT_DEVICE_CONNECTED,
)
from custom_components.vaillant_plus.sensor import (
    VaillantGasStatisticsSensor,
    VaillantNextScheduleSensor,
    VaillantOutdoorWeatherSensor,
    VaillantUnreadMessagesSensor,
    async_setup_entry as async_setup_sensor,
)
from custom_components.vaillant_plus.services import (
    SERVICE_ADD_SCHEDULE,
    SERVICE_DELETE_SCHEDULE,
    SERVICE_LIST_SCHEDULES,
    SERVICE_SET_DEVICE_ALIAS,
    SERVICE_SET_SCHEDULE_STATUS,
    SERVICE_UPDATE_SCHEDULE,
    async_register_services,
)

from .common import MockConfigEntry


async def _init_entry(hass, device_api_client, entry_id: str = "1", did: str = "1"):
    entry = MockConfigEntry(domain=DOMAIN, data={"did": did}, entry_id=entry_id)
    entry.add_to_hass(hass)
    hass.data.setdefault(DOMAIN, {API_CLIENT: {}, DISPATCHERS: {}})
    hass.data[DOMAIN][API_CLIENT][entry.entry_id] = device_api_client
    hass.data[DOMAIN][DISPATCHERS][did] = []
    return entry


async def _connect(hass, device_api_client, attrs, did: str = "1"):
    device_api_client._device_attrs = dict(attrs)
    async_dispatcher_send(hass, EVT_DEVICE_CONNECTED.format(did), dict(attrs))
    await hass.async_block_till_done()


async def test_cloud_gas_statistics_sensors_and_shared_cache(hass, device_api_client):
    """Official m³ gas sensors are created for gas-capable devices and share cached polls."""
    device_api_client._device.platform = 1
    device_api_client._device.product_verbose_name = "WiFiGateway"
    device_api_client._device.capability = ["emf"]

    entry = await _init_entry(hass, device_api_client)
    sensors = []
    await async_setup_sensor(hass, entry, sensors.extend)
    await _connect(hass, device_api_client, {"Heating_Enable": 1})

    gas_sensors = {
        s.entity_description.key: s
        for s in sensors
        if isinstance(s, VaillantGasStatisticsSensor)
    }
    assert set(gas_sensors) == {
        "cloud_gas_daily_total",
        "cloud_gas_daily_ch",
        "cloud_gas_daily_dhw",
        "cloud_gas_monthly_total",
        "cloud_gas_monthly_ch",
        "cloud_gas_monthly_dhw",
    }

    async def fake_gas_stats(product_key, device_id, period):
        if period == GAS_STATISTICS_DAILY:
            return {
                "unit": "m³",
                "detailData": [
                    {"day": "2026/12/31", "total": "4.25", "ch": "3.10", "dhw": "1.15"}
                ],
            }
        return {
            "unit": "m³",
            "chartData": {
                "labels": ["2026-12"],
                "totalValues": [92.5],
                "chValues": [70.0],
                "dhwValues": [22.5],
            },
        }

    device_api_client._api_client.get_gas_consumption_statistics = AsyncMock(
        side_effect=fake_gas_stats
    )

    for sensor in gas_sensors.values():
        await sensor.async_update()

    # 6 sensors share 2 cached API calls (1 daily + 1 monthly).
    assert device_api_client._api_client.get_gas_consumption_statistics.await_count == 2
    assert gas_sensors["cloud_gas_daily_total"].native_value == 4.25
    assert gas_sensors["cloud_gas_daily_ch"].native_value == 3.10
    assert gas_sensors["cloud_gas_daily_dhw"].native_value == 1.15
    assert gas_sensors["cloud_gas_daily_total"].extra_state_attributes == {
        "period": GAS_STATISTICS_DAILY,
        "date": "2026/12/31",
        "cloud_unit": "m³",
    }
    assert gas_sensors["cloud_gas_monthly_total"].native_value == 92.5
    assert gas_sensors["cloud_gas_monthly_ch"].native_value == 70.0
    assert gas_sensors["cloud_gas_monthly_dhw"].native_value == 22.5


async def test_next_schedule_and_unread_messages_sensors(hass, device_api_client):
    """Next schedule and unread message diagnostic sensors parse cloud payloads."""
    entry = await _init_entry(hass, device_api_client)
    sensors = []
    await async_setup_sensor(hass, entry, sensors.extend)
    await _connect(hass, device_api_client, {"Heating_Enable": 1})

    next_sched = next(s for s in sensors if isinstance(s, VaillantNextScheduleSensor))
    unread = next(s for s in sensors if isinstance(s, VaillantUnreadMessagesSensor))

    device_api_client._api_client.get_next_job_execute_time = AsyncMock(
        return_value={"executeDate": "2026-12-31", "time": "18:30", "type": "CH"}
    )
    await next_sched.async_update()
    assert next_sched.native_value == "2026-12-31 18:30"
    assert next_sched.extra_state_attributes == {
        "executeDate": "2026-12-31",
        "time": "18:30",
        "type": "CH",
    }

    # Count 0 does not call get_message_list.
    device_api_client._api_client.get_unread_message_count = AsyncMock(return_value=0)
    device_api_client._api_client.get_message_list = AsyncMock(return_value=[])
    await unread.async_update()
    assert unread.native_value == 0
    assert unread.extra_state_attributes is None
    device_api_client._api_client.get_message_list.assert_not_awaited()

    # Count > 0 fetches recent summaries.
    device_api_client.clear_cloud_cache("messages")
    device_api_client._api_client.get_unread_message_count = AsyncMock(return_value=2)
    device_api_client._api_client.get_message_list = AsyncMock(
        return_value=[
            {"id": 11, "title": "Annual maintenance", "type": 2, "createTime": "2026-12-30"}
        ]
    )
    await unread.async_update()
    assert unread.native_value == 2
    assert unread.extra_state_attributes == {
        "recent_messages": [
            {
                "id": 11,
                "title": "Annual maintenance",
                "type": 2,
                "create_time": "2026-12-30",
                "read": None,
            }
        ]
    }


async def test_outdoor_weather_sensors_only_when_location_id_present(
    hass, device_api_client
):
    """Cloud outdoor temperature, humidity, and PM2.5 sensors require location_id."""
    device_api_client._device.location_id = "101020100"
    entry = await _init_entry(hass, device_api_client)
    sensors = []
    await async_setup_sensor(hass, entry, sensors.extend)
    await _connect(hass, device_api_client, {"Heating_Enable": 1})

    weather_sensors = {
        s.entity_description.key: s
        for s in sensors
        if isinstance(s, VaillantOutdoorWeatherSensor)
    }
    assert set(weather_sensors) == {
        "cloud_outdoor_temperature",
        "cloud_outdoor_humidity",
        "cloud_outdoor_pm25",
    }

    device_api_client._api_client.get_outdoor_temperature = AsyncMock(
        return_value={"temp": "12.5", "humidity": "60"}
    )
    device_api_client._api_client.get_outdoor_air_quality = AsyncMock(return_value=28)

    for sensor in weather_sensors.values():
        await sensor.async_update()

    # Shared cache: 1 temperature call + 1 air quality call across all 3 sensors.
    device_api_client._api_client.get_outdoor_temperature.assert_awaited_once_with(
        "101020100"
    )
    device_api_client._api_client.get_outdoor_air_quality.assert_awaited_once_with(
        "101020100"
    )
    assert weather_sensors["cloud_outdoor_temperature"].native_value == 12.5
    assert weather_sensors["cloud_outdoor_humidity"].native_value == 60.0
    assert weather_sensors["cloud_outdoor_pm25"].native_value == 28.0


async def test_ebus_check_button_gateway_only_and_press(hass, device_api_client):
    """eBUS diagnostic button is created for gateways and triggers check_ebus."""
    device_api_client._device.platform = 1
    device_api_client._device.product_verbose_name = "WiFiGateway"

    entry = await _init_entry(hass, device_api_client)
    buttons = []
    await async_setup_button(hass, entry, buttons.extend)
    await _connect(hass, device_api_client, {"Heating_Enable": 1})

    assert [b.entity_description.key for b in buttons] == ["ebus_check"]
    ebus_btn = buttons[0]

    device_api_client._api_client.check_ebus = AsyncMock(return_value={"ok": True})
    await ebus_btn.async_press()
    device_api_client._api_client.check_ebus.assert_awaited_once_with("pk", "mac2")

    device_api_client._api_client.check_ebus = AsyncMock(
        side_effect=RequestError("offline")
    )
    with pytest.raises(HomeAssistantError):
        await ebus_btn.async_press()


async def test_domain_services_schedules_and_alias(hass, device_api_client):
    """Schedule CRUD services and set_device_alias resolve target device and invoke API."""
    entry = await _init_entry(hass, device_api_client)
    await async_register_services(hass)

    # Register a Home Assistant device registry entry to verify device_id resolution.
    device_registry = dr.async_get(hass)
    ha_device = device_registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "1")},
        manufacturer="Vaillant",
        name="Boiler",
    )

    device_api_client._api_client.get_job_list = AsyncMock(
        return_value=[{"id": 101, "type": "CH", "status": "Active"}]
    )
    resp = await hass.services.async_call(
        DOMAIN,
        SERVICE_LIST_SCHEDULES,
        {"device_id": ha_device.id, "job_type": "CH"},
        blocking=True,
        return_response=True,
    )
    assert resp == {
        "device_id": "1",
        "job_type": "CH",
        "schedules": [{"id": 101, "type": "CH", "status": "Active"}],
    }

    device_api_client._api_client.update_job_status = AsyncMock(return_value=None)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_SCHEDULE_STATUS,
        {"job_id": 101, "status": "Suspend", "execute": False},
        blocking=True,
    )
    device_api_client._api_client.update_job_status.assert_awaited_once_with(
        101, "Suspend", False
    )

    device_api_client._api_client.add_job = AsyncMock(return_value={"id": 202})
    add_resp = await hass.services.async_call(
        DOMAIN,
        SERVICE_ADD_SCHEDULE,
        {"job": {"type": "DHW", "time": "06:30"}},
        blocking=True,
        return_response=True,
    )
    assert add_resp == {"result": {"id": 202}}
    device_api_client._api_client.add_job.assert_awaited_once_with(
        {"type": "DHW", "time": "06:30", "mac": "mac2"}
    )

    device_api_client._api_client.update_job = AsyncMock(return_value=None)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_UPDATE_SCHEDULE,
        {"job": {"id": 202, "time": "07:00"}},
        blocking=True,
    )
    device_api_client._api_client.update_job.assert_awaited_once_with(
        {"id": 202, "time": "07:00", "mac": "mac2"}
    )

    device_api_client._api_client.delete_job = AsyncMock(return_value=None)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_DELETE_SCHEDULE,
        {"job_id": 202},
        blocking=True,
    )
    device_api_client._api_client.delete_job.assert_awaited_once_with(202)

    device_api_client._api_client.update_device_alias = AsyncMock(return_value=None)
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_DEVICE_ALIAS,
        {"alias": "Main Boiler"},
        blocking=True,
    )
    device_api_client._api_client.update_device_alias.assert_awaited_once_with(
        "pk", "mac2", "Main Boiler"
    )
    assert device_api_client.device.dev_alias == "Main Boiler"

    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_DEVICE_ALIAS,
            {"alias": "   "},
            blocking=True,
        )
