"""Tests for cloud fault code indexing and fault sensor enrichment."""
from __future__ import annotations

from unittest.mock import AsyncMock

from vaillant_plus_cn_api import RequestError

from custom_components.vaillant_plus.faults import (
    index_fault_codes,
    is_active_fault_code,
    lookup_fault_info,
)
from custom_components.vaillant_plus.sensor import (
    SENSOR_DESCRIPTIONS,
    VaillantSensorEntity,
)


def _fault_desc(key: str = "Fault_List_1"):
    return next(d for d in SENSOR_DESCRIPTIONS if d.key == key)


def test_index_and_lookup_fault_codes():
    """Fault code records normalize F.22 / F22 / 22 and extract reason/solution."""
    raw = [
        {
            "faultCode": "F.22",
            "faultName": "Low water pressure",
            "faultCodeVO": {
                "reason": ["Dry fire", "Water pressure too low"],
                "solveMethod": ["Refill heating circuit"],
            },
        },
        {
            "code": "28",
            "description": "Ignition failure",
            "reason": "No gas supply",
            "solution": "Check gas valve",
        },
        {"ignored": True},
    ]

    table = index_fault_codes(raw)
    assert lookup_fault_info(22, table) == {
        "fault_code": "F.22",
        "description": "Low water pressure",
        "reason": "Dry fire\nWater pressure too low",
        "solution": "Refill heating circuit",
    }
    assert lookup_fault_info("F22", table)["fault_code"] == "F.22"
    assert lookup_fault_info("F.28", table) == {
        "fault_code": "28",
        "description": "Ignition failure",
        "reason": "No gas supply",
        "solution": "Check gas valve",
    }

    # Inactive / no-fault values return None.
    assert lookup_fault_info(0, table) is None
    assert lookup_fault_info("00", table) is None
    assert lookup_fault_info(255, table) is None
    assert lookup_fault_info(None, table) is None
    assert is_active_fault_code(False) is False
    assert is_active_fault_code(22) is True


def test_index_fault_codes_accepts_dict_shape():
    """Cloud responses structured as a dict of code -> details are also indexed."""
    table = index_fault_codes(
        {"F.75": {"faultDesc": "Pressure sensor fault", "reason": "Pump failure"}}
    )
    assert lookup_fault_info(75, table) == {
        "fault_code": "F.75",
        "description": "Pressure sensor fault",
        "reason": "Pump failure",
    }


async def test_fault_sensor_lazily_fetches_and_exposes_attributes(
    hass, device_api_client
):
    """Fault_List sensors fetch the fault table only when a non-zero fault arrives."""
    device_api_client._api_client.get_all_fault_codes = AsyncMock(
        return_value=[
            {
                "faultCode": "F.22",
                "faultName": "Water shortage",
                "reason": ["Pressure below 0.5 bar"],
                "solveMethod": ["Refill system"],
            }
        ]
    )

    sensor = VaillantSensorEntity(device_api_client, _fault_desc("Fault_List_1"))
    sensor.hass = hass
    sensor.async_write_ha_state = lambda: None

    # No fault -> no cloud call, no extra attributes.
    sensor.update_from_latest_data({"Fault_List_1": 0})
    await hass.async_block_till_done()
    device_api_client._api_client.get_all_fault_codes.assert_not_awaited()
    assert sensor.extra_state_attributes is None

    # Active fault -> fetches fault table once and caches it on hass.data.
    sensor.update_from_latest_data({"Fault_List_1": 22})
    await hass.async_block_till_done()
    device_api_client._api_client.get_all_fault_codes.assert_awaited_once()
    assert sensor.native_value == 22
    assert sensor.extra_state_attributes == {
        "fault_code": "F.22",
        "description": "Water shortage",
        "reason": "Pressure below 0.5 bar",
        "solution": "Refill system",
    }

    # A second fault sensor reuses the cached table without another API call.
    gateway_sensor = VaillantSensorEntity(
        device_api_client, _fault_desc("Gateway_Fault_List_1")
    )
    gateway_sensor.hass = hass
    gateway_sensor.update_from_latest_data({"Gateway_Fault_List_1": "F.22"})
    await hass.async_block_till_done()
    device_api_client._api_client.get_all_fault_codes.assert_awaited_once()
    assert gateway_sensor.extra_state_attributes["fault_code"] == "F.22"


async def test_fault_code_fetch_failure_is_non_fatal(hass, device_api_client):
    """A cloud error fetching the fault code table does not break the sensor."""
    device_api_client._api_client.get_all_fault_codes = AsyncMock(
        side_effect=RequestError("offline")
    )
    assert await device_api_client.async_ensure_fault_codes() == {}


async def test_fault_code_helpers_edge_cases(hass, device_api_client):
    """Cover None/empty/zero codes, dict-of-lists indexing, unknown lookup, and cache hit."""
    from custom_components.vaillant_plus.faults import (
        _normalize_code_keys,
        index_fault_codes,
        lookup_fault_info,
    )

    assert _normalize_code_keys(None) == []
    assert _normalize_code_keys("   ") == []
    assert _normalize_code_keys("0") == []

    table = index_fault_codes(
        {
            "boiler": [
                {"faultCode": "F.28", "faultName": "Ignition failure"},
            ]
        }
    )
    assert lookup_fault_info("F.28", table)["description"] == "Ignition failure"
    assert lookup_fault_info("F.99", table) is None

    # Cache hit on async_ensure_fault_codes returns cached dict without API call.
    device_api_client._api_client.get_all_fault_codes = AsyncMock(
        return_value=[{"faultCode": "F.28", "faultName": "Ignition failure"}]
    )
    first = await device_api_client.async_ensure_fault_codes()
    second = await device_api_client.async_ensure_fault_codes()
    assert first == second
    device_api_client._api_client.get_all_fault_codes.assert_awaited_once()
