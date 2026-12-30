"""Tests for Vaillant button entities."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vaillant_plus.button import (
    BUTTON_DESCRIPTIONS,
    VaillantButtonEntity,
    async_setup_entry,
)
from custom_components.vaillant_plus.const import (
    API_CLIENT,
    DISPATCHERS,
    DOMAIN,
    EVT_DEVICE_CONNECTED,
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
    return next(d for d in BUTTON_DESCRIPTIONS if d.key == key)


async def test_button_discovery(hass, device_api_client):
    """Buttons are discovered from their trigger/capability attributes without duplicates."""
    added = await _setup(hass, device_api_client)

    await _connect(
        hass,
        device_api_client,
        {"ngb:ZCW_enable": 0, "Circulation_request": "None"},
    )
    assert [entity.entity_description.key for entity in added] == [
        "ngb:ZCW_one_shot",
        "Circulation_request",
    ]

    # Reconnect with ngb:ZCW_one_shot also present does not duplicate.
    await _connect(
        hass,
        device_api_client,
        {"ngb:ZCW_enable": 0, "ngb:ZCW_one_shot": 0, "Circulation_request": "None"},
    )
    assert len(added) == 2


async def test_zcw_one_shot_button_press(hass, device_api_client):
    """Pressing zero-cold-water preheat sends ngb:ZCW_enable=1 and ngb:ZCW_one_shot=1."""
    device_api_client._device_attrs = {"ngb:ZCW_enable": 0}
    entity = VaillantButtonEntity(device_api_client, _desc("ngb:ZCW_one_shot"))
    assert entity.unique_id == "1_ngb:ZCW_one_shot"

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await entity.async_press()

    control.assert_awaited_once_with({"ngb:ZCW_enable": 1, "ngb:ZCW_one_shot": 1})


async def test_circulation_request_button_press(hass, device_api_client):
    """Pressing one-shot hot water circulation sends Circulation_request='One shot'."""
    device_api_client._device_attrs = {"Circulation_request": "None"}
    entity = VaillantButtonEntity(device_api_client, _desc("Circulation_request"))
    assert entity.unique_id == "1_Circulation_request"

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=True,
    ) as control:
        await entity.async_press()

    control.assert_awaited_once_with({"Circulation_request": "One shot"})


async def test_button_failed_press_raises(hass, device_api_client):
    """A failed button press raises HomeAssistantError."""
    device_api_client._device_attrs = {"Circulation_request": "None"}
    entity = VaillantButtonEntity(device_api_client, _desc("Circulation_request"))

    with patch(
        "custom_components.vaillant_plus.VaillantClient.control_device",
        return_value=False,
    ), pytest.raises(HomeAssistantError):
        await entity.async_press()
