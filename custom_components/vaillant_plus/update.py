"""Vaillant OTA firmware update platform."""
from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityDescription,
    UpdateEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from vaillant_plus_cn_api import VaillantError

from .client import VaillantClient
from .const import API_CLIENT, CONF_DID, DOMAIN
from .discovery import async_register_discovery
from .entity import VaillantEntity

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(hours=6)

OTA_STATUS_UPDATE_AVAILABLE = 1
OTA_STATUS_UPGRADING = 3

UPDATE_DESCRIPTIONS: tuple[UpdateEntityDescription, ...] = (
    UpdateEntityDescription(
        key="firmware",
        name="Firmware",
        translation_key="firmware",
        device_class=UpdateDeviceClass.FIRMWARE,
        entity_category=EntityCategory.CONFIG,
    ),
)


def _is_newer_version(installed: str | None, candidate: str | None) -> bool:
    """Return True if candidate represents a newer firmware version than installed."""
    if not candidate:
        return False
    if not installed:
        return True
    try:
        return float(candidate) > float(installed)
    except ValueError:
        return candidate != installed


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> bool:
    """Set up Vaillant firmware update entity."""
    device_id = entry.data.get(CONF_DID)
    client: VaillantClient = hass.data[DOMAIN][API_CLIENT][entry.entry_id]

    added = False

    @callback
    def async_new_update(_device_attrs: dict[str, Any]) -> None:
        nonlocal added
        if added:
            return
        added = True
        async_add_entities(
            [VaillantUpdateEntity(client, description) for description in UPDATE_DESCRIPTIONS]
        )

    async_register_discovery(hass, device_id, client, async_new_update)

    return True


class VaillantUpdateEntity(VaillantEntity, UpdateEntity):
    """Represent a Vaillant device's OTA firmware update state."""

    _attr_has_entity_name = True
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL | UpdateEntityFeature.RELEASE_NOTES
    )
    entity_description: UpdateEntityDescription

    def __init__(
        self,
        client: VaillantClient,
        description: UpdateEntityDescription,
    ) -> None:
        super().__init__(client)
        self.entity_description = description
        self._release_notes_text: str | None = None

    @property
    def should_poll(self) -> bool:
        """Poll cloud OTA status periodically."""
        return True

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self.device.id}_{self.entity_description.key}"

    async def async_update(self) -> None:
        """Fetch installed firmware version and cloud OTA status."""
        if self._client.device is None:
            return

        try:
            info = await self._client.async_get_ota_info()
        except VaillantError as err:
            _LOGGER.debug("Failed to refresh OTA firmware status: %s", err)
            return

        if not info:
            return

        installed = info.get("installed_version")
        latest = info.get("latest_version")
        ota_status = info.get("ota_status")
        upgrade_text = info.get("release_notes")

        if "ota_status_ok" in info:
            ota_status_ok = bool(info["ota_status_ok"])
        else:
            ota_status_ok = ota_status is not None or upgrade_text is not None

        if "latest_check_complete" in info:
            latest_check_complete = bool(info["latest_check_complete"])
        else:
            latest_check_complete = latest is not None or ota_status_ok

        if installed is not None:
            self._attr_installed_version = str(installed)

        if ota_status == OTA_STATUS_UPDATE_AVAILABLE and latest:
            self._attr_latest_version = str(latest)
        elif latest and _is_newer_version(self._attr_installed_version, str(latest)):
            self._attr_latest_version = str(latest)
        elif self._attr_installed_version is not None and (
            latest_check_complete
            or self._attr_latest_version is None
            or not _is_newer_version(
                self._attr_installed_version, self._attr_latest_version
            )
        ):
            self._attr_latest_version = self._attr_installed_version

        if ota_status_ok:
            self._attr_in_progress = ota_status == OTA_STATUS_UPGRADING

            if isinstance(upgrade_text, str) and upgrade_text.strip():
                self._release_notes_text = upgrade_text.strip()
                self._attr_release_summary = self._release_notes_text[:255]
            else:
                self._release_notes_text = None
                self._attr_release_summary = None

    async def async_release_notes(self) -> str | None:
        """Return full firmware release notes when available."""
        return self._release_notes_text

    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Trigger an OTA firmware upgrade via the Vaillant cloud."""
        if not await self._client.async_notify_ota():
            raise HomeAssistantError("Failed to trigger Vaillant OTA firmware update")
        self._attr_in_progress = True
        if self.hass is not None:
            self.async_write_ha_state()
