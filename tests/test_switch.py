"""Tests for Vaillant switch entities."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_send
from .common import MockConfigEntry

from custom_components.vaillant_plus.const import (
    API_CLIENT,
    DISPATCHERS,
    DOMAIN,
    EVT_DEVICE_CONNECTED,
    EVT_DEVICE_UPDATED,
)
from custom_components.vaillant_plus.switch import (
    SWITCH_DESCRIPTIONS,
    VaillantSwitchEntity,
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
    return next(d for d in SWITCH_DESCRIPTIONS if d.key == key)


async def test_switch_discovery_prefers_ngb_weather_compensation(
    hass, device_api_client
):
    """When both weather compensation keys exist, only the NGB switch is created."""
    added = await _setup(hass, device_api_client)

    await _connect(
        hass,
        device_api_client,
        {
            "Weather_compensation": 1,
            "ngb:CH_weather_compensation": 0,
            "ngb:soaping_mode": 1,
            "ngb:ZCW_24h": 0,
        },
    )

    keys = {entity.entity_description.key for entity in added}
    assert keys == {
        "ngb:CH_weather_compensation",
        "ngb:soaping_mode",
        "ngb:ZCW_24h",
    }


async def test_legacy_weather_compensation_switch_discovered_alone(
    hass, device_api_client
):
    """Without NGB weather compensation, Weather_compensation switch is created."""
    added = await _setup(hass, device_api_client)

    await _connect(hass, device_api_client, {"Weather_compensation": 1})

    assert [entity.entity_description.key for entity in added] == [
        "Weather_compensation"
    ]


async def test_single_attr_switch_turn_on_off(hass, device_api_client):
    """Single-attribute switches send 1/0 and update optimistically."""
    device_api_client._device_attrs = {"ngb:soaping_mode": 0}
    entity = VaillantSwitchEntity(device_api_client, _desc("ngb:soaping_mode"))
    assert entity.unique_id == "1_ngb:soaping_mode"

    entity.update_from_latest_data({"ngb:soaping_mode": 0})
    assert entity.is_on is False

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await entity.async_turn_on()
        control.assert_awaited_with({"ngb:soaping_mode": 1})
        assert entity.is_on is True

        await entity.async_turn_off()
        control.assert_awaited_with({"ngb:soaping_mode": 0})
        assert entity.is_on is False

    entity.update_from_latest_data({"ngb:soaping_mode": None})
    assert entity.available is False


async def test_zcw_24h_switch_sends_combined_payload(hass, device_api_client):
    """24h zero-cold-water sends both ngb:ZCW_enable and ngb:ZCW_24h together."""
    device_api_client._device_attrs = {"ngb:ZCW_24h": 0, "ngb:ZCW_enable": 0}
    entity = VaillantSwitchEntity(device_api_client, _desc("ngb:ZCW_24h"))
    entity.update_from_latest_data(device_api_client.device_attrs)
    assert entity.is_on is False

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await entity.async_turn_on()
        control.assert_awaited_with({"ngb:ZCW_enable": 1, "ngb:ZCW_24h": 1})
        assert entity.is_on is True
        assert device_api_client.device_attrs["ngb:ZCW_enable"] == 1

        await entity.async_turn_off()
        control.assert_awaited_with({"ngb:ZCW_enable": 0, "ngb:ZCW_24h": 0})
        assert entity.is_on is False
        assert device_api_client.device_attrs["ngb:ZCW_enable"] == 0


async def test_switch_failed_write_raises_and_keeps_state(hass, device_api_client):
    """A failed switch command raises HomeAssistantError and keeps prior state."""
    device_api_client._device_attrs = {"Weather_compensation": 1}
    entity = VaillantSwitchEntity(device_api_client, _desc("Weather_compensation"))
    entity.update_from_latest_data(device_api_client.device_attrs)
    assert entity.is_on is True

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=False,
    ), pytest.raises(HomeAssistantError):
        await entity.async_turn_off()

    assert entity.is_on is True
    assert device_api_client.device_attrs["Weather_compensation"] == 1


async def test_switch_split_frames_legacy_then_ngb_supersedes_legacy(
    hass, device_api_client
):
    """When NGB weather compensation arrives in a later frame, legacy switch is superseded."""
    added = await _setup(hass, device_api_client)

    # Frame 1: only legacy key arrives.
    await _connect(hass, device_api_client, {"Weather_compensation": 1})
    assert [entity.entity_description.key for entity in added] == [
        "Weather_compensation"
    ]
    legacy = added[0]
    legacy.update_from_latest_data(device_api_client.device_attrs)
    assert legacy.available is True
    assert legacy.is_on is True

    # Attach legacy entity to hass + mock platform + entity registry to verify cleanup.
    registry = er.async_get(hass)
    reg_entry = registry.async_get_or_create(
        "switch", DOMAIN, legacy.unique_id, suggested_object_id="weather_compensation"
    )
    legacy.hass = hass
    legacy.entity_id = reg_entry.entity_id
    legacy.platform = MagicMock()
    legacy.async_remove = AsyncMock()

    # Frame 2: partial update introduces the preferred NGB key.
    partial = {"ngb:CH_weather_compensation": 0}
    device_api_client._device_attrs.update(partial)
    async_dispatcher_send(hass, EVT_DEVICE_UPDATED.format("1"), dict(partial))
    await hass.async_block_till_done()

    assert [entity.entity_description.key for entity in added] == [
        "Weather_compensation",
        "ngb:CH_weather_compensation",
    ]
    ngb = added[1]
    ngb.update_from_latest_data(device_api_client.device_attrs)

    # Only the preferred NGB switch remains usable; legacy is unavailable, removed, and rejects writes.
    assert ngb.available is True
    assert ngb.is_on is False
    assert legacy.available is False
    legacy.async_remove.assert_awaited_once_with(force_remove=True)
    assert registry.async_get(reg_entry.entity_id) is None

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        with pytest.raises(HomeAssistantError):
            await legacy.async_turn_on()
        with pytest.raises(HomeAssistantError):
            await legacy.async_turn_off()
        control.assert_not_awaited()

        await ngb.async_turn_on()
        control.assert_awaited_once_with({"ngb:CH_weather_compensation": 1})


async def test_switch_split_frames_ngb_then_legacy_skips_legacy(
    hass, device_api_client
):
    """When NGB weather compensation arrives first, a later legacy frame never adds a duplicate."""
    added = await _setup(hass, device_api_client)

    # Frame 1: preferred NGB key arrives first.
    await _connect(hass, device_api_client, {"ngb:CH_weather_compensation": 0})
    assert [entity.entity_description.key for entity in added] == [
        "ngb:CH_weather_compensation"
    ]

    # Frame 2: legacy key arrives later in a partial update.
    partial = {"Weather_compensation": 1}
    device_api_client._device_attrs.update(partial)
    async_dispatcher_send(hass, EVT_DEVICE_UPDATED.format("1"), dict(partial))
    await hass.async_block_till_done()

    assert [entity.entity_description.key for entity in added] == [
        "ngb:CH_weather_compensation"
    ]
    ngb = added[0]
    ngb.update_from_latest_data(device_api_client.device_attrs)
    assert ngb.available is True
    assert ngb.is_on is False


async def test_switch_split_frames_both_before_legacy_finishes_registration(
    hass, device_api_client
):
    """If NGB arrives while the legacy switch is still queued (hass is None), cleanup runs on attachment."""
    added = await _setup(hass, device_api_client)

    # Frame 1: legacy switch is queued via async_add_entities, but not yet attached (hass is None).
    await _connect(hass, device_api_client, {"Weather_compensation": 1})
    legacy = added[0]
    assert legacy.hass is None

    # Frame 2: NGB arrives before the platform finishes registering the legacy entity.
    partial = {"ngb:CH_weather_compensation": 0}
    device_api_client._device_attrs.update(partial)
    async_dispatcher_send(hass, EVT_DEVICE_UPDATED.format("1"), dict(partial))
    await hass.async_block_till_done()

    assert [entity.entity_description.key for entity in added] == [
        "Weather_compensation",
        "ngb:CH_weather_compensation",
    ]
    assert legacy.available is False

    # Now the platform finishes attaching the queued legacy entity.
    registry = er.async_get(hass)
    reg_entry = registry.async_get_or_create(
        "switch", DOMAIN, legacy.unique_id, suggested_object_id="weather_compensation"
    )
    legacy.hass = hass
    legacy.entity_id = reg_entry.entity_id
    legacy.platform = MagicMock()
    legacy.async_remove = AsyncMock()

    await legacy.async_added_to_hass()
    await hass.async_block_till_done()

    # Deferred cleanup removes the duplicate legacy entity and its registry entry.
    legacy.async_remove.assert_awaited_once_with(force_remove=True)
    assert registry.async_get(reg_entry.entity_id) is None

    ngb = added[1]
    ngb.update_from_latest_data(device_api_client.device_attrs)
    assert ngb.available is True
    assert ngb.is_on is False
