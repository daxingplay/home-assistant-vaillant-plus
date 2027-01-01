"""Vaillant button entities for one-shot device actions."""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from vaillant_plus_cn_api import VaillantError

from .client import VaillantClient
from .const import API_CLIENT, CONF_DID, DOMAIN
from .device import VaillantDeviceType, resolve_device_type
from .discovery import async_register_discovery
from .entity import VaillantEntity

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class VaillantButtonEntityDescription(ButtonEntityDescription):
    """Describe a one-shot Vaillant device action."""

    discovery_attrs: tuple[str, ...] = ()
    press_attrs: tuple[tuple[str, Any], ...] = ()
    device_types: tuple[VaillantDeviceType, ...] = ()
    cloud_action: str | None = None


BUTTON_DESCRIPTIONS: tuple[VaillantButtonEntityDescription, ...] = (
    VaillantButtonEntityDescription(
        key="ngb:ZCW_one_shot",
        name="Zero-cold-water preheat",
        translation_key="ngb_zcw_one_shot",
        icon="mdi:water-boiler",
        discovery_attrs=("ngb:ZCW_one_shot", "ngb:ZCW_enable"),
        press_attrs=(("ngb:ZCW_enable", 1), ("ngb:ZCW_one_shot", 1)),
    ),
    VaillantButtonEntityDescription(
        key="Circulation_request",
        name="One-shot hot water circulation",
        translation_key="circulation_request",
        icon="mdi:pump",
        discovery_attrs=("Circulation_request",),
        press_attrs=(("Circulation_request", "One shot"),),
    ),
    VaillantButtonEntityDescription(
        key="ebus_check",
        name="eBUS diagnostic check",
        translation_key="ebus_check",
        icon="mdi:stethoscope",
        entity_category=EntityCategory.DIAGNOSTIC,
        device_types=(VaillantDeviceType.GATEWAY,),
        cloud_action="ebus_check",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> bool:
    """Set up Vaillant button entities."""
    device_id = entry.data.get(CONF_DID)
    client: VaillantClient = hass.data[DOMAIN][API_CLIENT][entry.entry_id]

    added_entities: set[str] = set()

    @callback
    def async_new_entities(device_attrs: dict[str, Any]) -> None:
        device_type = resolve_device_type(client.device)
        new_entities: list[VaillantButtonEntity] = []
        for description in BUTTON_DESCRIPTIONS:
            if description.key in added_entities:
                continue
            if description.device_types:
                if device_type not in description.device_types:
                    continue
                if description.cloud_action == "ebus_check" and not getattr(
                    client.device, "mac", ""
                ):
                    continue
            elif not any(attr in device_attrs for attr in description.discovery_attrs):
                continue

            added_entities.add(description.key)
            new_entities.append(VaillantButtonEntity(client, description))

        if new_entities:
            async_add_entities(new_entities)

    async_register_discovery(hass, device_id, client, async_new_entities)

    return True


class VaillantButtonEntity(VaillantEntity, ButtonEntity):
    """A one-shot Vaillant action button."""

    _attr_has_entity_name = True
    entity_description: VaillantButtonEntityDescription

    def __init__(
        self,
        client: VaillantClient,
        description: VaillantButtonEntityDescription,
    ) -> None:
        super().__init__(client)
        self.entity_description = description

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self.device.id}_{self.entity_description.key}"

    async def async_press(self) -> None:
        """Trigger the one-shot action on the device."""
        if self.entity_description.cloud_action == "ebus_check":
            try:
                await self._client.async_check_ebus()
            except VaillantError as err:
                raise HomeAssistantError(f"Failed to run eBUS check: {err}") from err
            return
        await self.send_commands(dict(self.entity_description.press_attrs))
