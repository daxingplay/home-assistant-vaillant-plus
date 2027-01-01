"""Tests for Vaillant OTA firmware update platform."""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from vaillant_plus_cn_api import InvalidAuthError, RequestError, Token

from custom_components.vaillant_plus.const import (
    API_CLIENT,
    DISPATCHERS,
    DOMAIN,
    EVT_DEVICE_CONNECTED,
)
from custom_components.vaillant_plus.update import (
    UPDATE_DESCRIPTIONS,
    VaillantUpdateEntity,
    async_setup_entry,
)

from .common import MockConfigEntry


async def _setup(hass, device_api_client):
    entry = MockConfigEntry(domain=DOMAIN, data={"did": "1"}, entry_id="1")
    entry.add_to_hass(hass)
    hass.data.setdefault(DOMAIN, {API_CLIENT: {}, DISPATCHERS: {}})
    hass.data[DOMAIN][API_CLIENT][entry.entry_id] = device_api_client
    hass.data[DOMAIN][DISPATCHERS]["1"] = []

    added = []
    await async_setup_entry(hass, entry, added.extend)
    return added


async def test_update_entity_discovery_and_deduplication(hass, device_api_client):
    """One firmware update entity is created when the device connects."""
    added = await _setup(hass, device_api_client)

    device_api_client._device_attrs = {"Heating_Enable": 1}
    async_dispatcher_send(hass, EVT_DEVICE_CONNECTED.format("1"), {"Heating_Enable": 1})
    await hass.async_block_till_done()
    assert len(added) == 1
    assert added[0].unique_id == "1_firmware"
    assert added[0].should_poll is True

    # Reconnect does not create a duplicate update entity.
    async_dispatcher_send(hass, EVT_DEVICE_CONNECTED.format("1"), {"Heating_Enable": 1})
    await hass.async_block_till_done()
    assert len(added) == 1


async def test_update_entity_detects_available_firmware_and_sets_sw_version(
    hass, device_api_client
):
    """async_update populates installed/latest versions, release notes, and sw_version."""
    device_api_client._api_client.get_wifi_version = AsyncMock(
        return_value={"version": "04020010"}
    )
    device_api_client._api_client.get_latest_version = AsyncMock(
        return_value={"wifiSoftVersion": "04020012"}
    )
    device_api_client._api_client.get_ota_status = AsyncMock(
        return_value={
            "status": 1,
            "softVersion": "04020012",
            "upgradeText": "Stability improvements and bug fixes",
        }
    )

    entity = VaillantUpdateEntity(device_api_client, UPDATE_DESCRIPTIONS[0])
    await entity.async_update()

    assert entity.installed_version == "04020010"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is False
    assert entity.release_summary == "Stability improvements and bug fixes"
    assert await entity.async_release_notes() == "Stability improvements and bug fixes"
    assert device_api_client.sw_version == "04020010"
    info = entity.device_info
    sw_version = (
        info["sw_version"] if isinstance(info, dict) else getattr(info, "sw_version")
    )
    assert sw_version == "04020010"


async def test_update_entity_ignores_older_candidate_and_tracks_in_progress(
    hass, device_api_client
):
    """When installed >= candidate and no OTA prompt, latest equals installed; status 3 is in_progress."""
    device_api_client._api_client.get_wifi_version = AsyncMock(
        return_value={"version": "04020012"}
    )
    device_api_client._api_client.get_latest_version = AsyncMock(
        return_value={"wifiSoftVersion": "04020010"}
    )
    device_api_client._api_client.get_ota_status = AsyncMock(
        return_value={"status": 3}
    )

    entity = VaillantUpdateEntity(device_api_client, UPDATE_DESCRIPTIONS[0])
    await entity.async_update()

    assert entity.installed_version == "04020012"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is True
    assert entity.release_summary is None
    assert await entity.async_release_notes() is None


async def test_update_entity_install_and_failure(hass, device_api_client):
    """Installing triggers notify_ota and marks in_progress; failures raise HomeAssistantError."""
    entity = VaillantUpdateEntity(device_api_client, UPDATE_DESCRIPTIONS[0])

    device_api_client._api_client.notify_ota = AsyncMock(return_value={"ok": True})
    await entity.async_install(version="04020012", backup=False)
    device_api_client._api_client.notify_ota.assert_awaited_once_with("1")
    assert entity.in_progress is True

    device_api_client._api_client.notify_ota = AsyncMock(
        side_effect=RequestError("cloud error")
    )
    with pytest.raises(HomeAssistantError):
        await entity.async_install(version="04020012", backup=False)


async def test_update_entity_retries_auth_on_invalid_token(hass, device_api_client):
    """OTA API calls refresh the token once on InvalidAuthError."""
    fresh = Token("a1", "u1", "p1", access_token="fresh", uid="1")
    device_api_client._api_client.login = AsyncMock(return_value=fresh)
    device_api_client._api_client.get_wifi_version = AsyncMock(
        side_effect=[InvalidAuthError, {"version": "04020015"}]
    )
    device_api_client._api_client.get_latest_version = AsyncMock(
        side_effect=RequestError("temporary error")
    )
    device_api_client._api_client.get_ota_status = AsyncMock(return_value={})

    entity = VaillantUpdateEntity(device_api_client, UPDATE_DESCRIPTIONS[0])
    await entity.async_update()

    assert entity.installed_version == "04020015"
    assert entity.latest_version == "04020015"
    device_api_client._api_client.login.assert_awaited_once()


async def test_update_entity_preserves_state_on_failures_and_confirms_completion(
    hass, device_api_client
):
    """Failed or partial OTA polls preserve last known upgrade state until completion is confirmed."""
    device_api_client._api_client.get_wifi_version = AsyncMock(
        return_value={"version": "04020010"}
    )
    device_api_client._api_client.get_latest_version = AsyncMock(
        return_value={"wifiSoftVersion": "04020012"}
    )
    device_api_client._api_client.get_ota_status = AsyncMock(
        return_value={
            "status": 3,
            "softVersion": "04020012",
            "upgradeText": "Stability fixes",
        }
    )

    entity = VaillantUpdateEntity(device_api_client, UPDATE_DESCRIPTIONS[0])
    await entity.async_update()

    assert entity.installed_version == "04020010"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is True
    assert entity.release_summary == "Stability fixes"
    assert await entity.async_release_notes() == "Stability fixes"

    # Total failure: all three cloud requests raise RequestError.
    device_api_client._api_client.get_wifi_version = AsyncMock(
        side_effect=RequestError("wifi timeout")
    )
    device_api_client._api_client.get_latest_version = AsyncMock(
        side_effect=RequestError("latest timeout")
    )
    device_api_client._api_client.get_ota_status = AsyncMock(
        side_effect=RequestError("status timeout")
    )
    await entity.async_update()

    assert entity.installed_version == "04020010"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is True
    assert entity.release_summary == "Stability fixes"
    assert await entity.async_release_notes() == "Stability fixes"

    # Total failure via mocked all-None info dict without explicit *_ok flags.
    original_get_ota_info = device_api_client.async_get_ota_info
    device_api_client.async_get_ota_info = AsyncMock(
        return_value={
            "installed_version": None,
            "latest_version": None,
            "ota_status": None,
            "release_notes": None,
        }
    )
    await entity.async_update()
    device_api_client.async_get_ota_info = original_get_ota_info

    assert entity.installed_version == "04020010"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is True
    assert entity.release_summary == "Stability fixes"

    # Partial failure 1: wifi version succeeds, latest & ota_status fail.
    device_api_client._api_client.get_wifi_version = AsyncMock(
        return_value={"version": "04020010"}
    )
    device_api_client._api_client.get_latest_version = AsyncMock(
        side_effect=RequestError("latest failed")
    )
    device_api_client._api_client.get_ota_status = AsyncMock(
        side_effect=RequestError("status failed")
    )
    await entity.async_update()

    assert entity.installed_version == "04020010"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is True
    assert entity.release_summary == "Stability fixes"

    # Partial failure 2: latest version fails, ota_status succeeds without softVersion.
    device_api_client._api_client.get_ota_status = AsyncMock(
        return_value={"status": 3, "upgradeText": "Installing firmware"}
    )
    await entity.async_update()

    assert entity.installed_version == "04020010"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is True
    assert entity.release_summary == "Installing firmware"
    assert await entity.async_release_notes() == "Installing firmware"

    # Subsequent confirmed completion: all checks succeed with updated firmware & idle status.
    device_api_client._api_client.get_wifi_version = AsyncMock(
        return_value={"version": "04020012"}
    )
    device_api_client._api_client.get_latest_version = AsyncMock(
        return_value={"wifiSoftVersion": "04020012"}
    )
    device_api_client._api_client.get_ota_status = AsyncMock(
        return_value={"status": 0}
    )
    await entity.async_update()

    assert entity.installed_version == "04020012"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is False
    assert entity.release_summary is None
    assert await entity.async_release_notes() is None


async def test_update_entity_empty_api_dicts_preserve_upgrade_until_confirmed_completion(
    hass, device_api_client
):
    """Empty {} responses from the three OTA API methods do not clear an active upgrade."""
    device_api_client._api_client.get_wifi_version = AsyncMock(
        return_value={"version": "04020010"}
    )
    device_api_client._api_client.get_latest_version = AsyncMock(
        return_value={"wifiSoftVersion": "04020012"}
    )
    device_api_client._api_client.get_ota_status = AsyncMock(
        return_value={
            "status": 3,
            "softVersion": "04020012",
            "upgradeText": "Release notes for 04020012",
        }
    )

    entity = VaillantUpdateEntity(device_api_client, UPDATE_DESCRIPTIONS[0])
    await entity.async_update()

    assert entity.installed_version == "04020010"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is True
    assert entity.release_summary == "Release notes for 04020012"
    assert await entity.async_release_notes() == "Release notes for 04020012"

    # Next poll: all three underlying API methods return empty dicts (missing cloud data).
    device_api_client._api_client.get_wifi_version = AsyncMock(return_value={})
    device_api_client._api_client.get_latest_version = AsyncMock(return_value={})
    device_api_client._api_client.get_ota_status = AsyncMock(return_value={})
    await entity.async_update()

    assert entity.installed_version == "04020010"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is True
    assert entity.release_summary == "Release notes for 04020012"
    assert await entity.async_release_notes() == "Release notes for 04020012"

    # Valid idle status + updated installed version still clears the upgrade cleanly.
    device_api_client._api_client.get_wifi_version = AsyncMock(
        return_value={"version": "04020012"}
    )
    device_api_client._api_client.get_latest_version = AsyncMock(return_value={})
    device_api_client._api_client.get_ota_status = AsyncMock(
        return_value={"status": 0}
    )
    await entity.async_update()

    assert entity.installed_version == "04020012"
    assert entity.latest_version == "04020012"
    assert entity.in_progress is False
    assert entity.release_summary is None
    assert await entity.async_release_notes() is None


async def test_update_helper_and_edge_branches(hass, device_api_client):
    """Cover _is_newer_version, missing device, VaillantError, empty info, and async_install state write."""
    from unittest.mock import MagicMock
    from custom_components.vaillant_plus.update import _is_newer_version

    assert _is_newer_version("1.0", None) is False
    assert _is_newer_version(None, "1.0") is True
    assert _is_newer_version("v1.0.0", "v1.0.1") is True
    assert _is_newer_version("v1.0.0", "v1.0.0") is False

    entity = VaillantUpdateEntity(device_api_client, UPDATE_DESCRIPTIONS[0])

    # Device is None -> async_get_ota_info returns {} and async_update returns early.
    device_api_client._device = None
    assert await device_api_client.async_get_ota_info() == {}
    await entity.async_update()
    assert entity.installed_version is None

    # Restore device, test VaillantError from async_get_ota_info and empty info dict.
    device_api_client._device = MagicMock(id="1", mac="mac2", product_key="pk")
    device_api_client.async_get_ota_info = AsyncMock(
        side_effect=RequestError("ota error")
    )
    await entity.async_update()

    device_api_client.async_get_ota_info = AsyncMock(return_value={})
    await entity.async_update()

    # async_install writes HA state when attached to hass.
    entity.hass = hass
    entity.async_write_ha_state = MagicMock()
    device_api_client._api_client.notify_ota = AsyncMock(return_value={"ok": True})
    await entity.async_install(version="04020012", backup=False)
    entity.async_write_ha_state.assert_called_once_with()
