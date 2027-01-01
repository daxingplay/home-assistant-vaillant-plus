"""Vaillant switch entities for writable boolean/toggle device settings."""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import VaillantClient
from .const import API_CLIENT, CONF_DID, DOMAIN
from .discovery import async_register_discovery
from .entity import VaillantEntity

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class VaillantSwitchEntityDescription(SwitchEntityDescription):
    """Describe a writable Vaillant toggle setting."""

    turn_on_attrs: tuple[tuple[str, Any], ...] = ()
    turn_off_attrs: tuple[tuple[str, Any], ...] = ()
    excluded_if_present: str | None = None


SWITCH_DESCRIPTIONS: tuple[VaillantSwitchEntityDescription, ...] = (
    VaillantSwitchEntityDescription(
        key="Weather_compensation",
        name="Weather compensation",
        translation_key="weather_compensation",
        entity_category=EntityCategory.CONFIG,
        turn_on_attrs=(("Weather_compensation", 1),),
        turn_off_attrs=(("Weather_compensation", 0),),
        excluded_if_present="ngb:CH_weather_compensation",
    ),
    VaillantSwitchEntityDescription(
        key="ngb:CH_weather_compensation",
        name="Weather compensation",
        translation_key="ngb_ch_weather_compensation",
        entity_category=EntityCategory.CONFIG,
        turn_on_attrs=(("ngb:CH_weather_compensation", 1),),
        turn_off_attrs=(("ngb:CH_weather_compensation", 0),),
    ),
    VaillantSwitchEntityDescription(
        key="ngb:soaping_mode",
        name="Comfort wash",
        translation_key="ngb_soaping_mode",
        entity_category=EntityCategory.CONFIG,
        turn_on_attrs=(("ngb:soaping_mode", 1),),
        turn_off_attrs=(("ngb:soaping_mode", 0),),
    ),
    VaillantSwitchEntityDescription(
        key="ngb:ZCW_24h",
        name="24h zero-cold-water circulation",
        translation_key="ngb_zcw_24h",
        turn_on_attrs=(("ngb:ZCW_enable", 1), ("ngb:ZCW_24h", 1)),
        turn_off_attrs=(("ngb:ZCW_enable", 0), ("ngb:ZCW_24h", 0)),
    ),
    VaillantSwitchEntityDescription(
        key="Pump_mode",
        name="Hot water circulation preheat",
        translation_key="elocirc_pump_mode",
        turn_on_attrs=(("Pump_mode", True),),
        turn_off_attrs=(("Pump_mode", False),),
    ),
    VaillantSwitchEntityDescription(
        key="Time_Window_Enable",
        name="Ventilation schedule",
        translation_key="recovair_schedule_enable",
        entity_category=EntityCategory.CONFIG,
        turn_on_attrs=(("Time_Window_Enable", 1),),
        turn_off_attrs=(("Time_Window_Enable", 0),),
    ),
)


def _is_on_value(value: Any) -> bool | None:
    """Interpret a cloud boolean/0-1 attribute value."""
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    return value in (1, "1", "true", "True", "on")


async def _async_remove_superseded(
    hass: HomeAssistant, entity: VaillantSwitchEntity
) -> None:
    """Remove a superseded switch entity from its platform and entity registry."""
    entity_id = entity.entity_id
    await entity.async_remove(force_remove=True)
    if entity_id:
        registry = er.async_get(hass)
        if registry.async_get(entity_id) is not None:
            registry.async_remove(entity_id)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> bool:
    """Set up Vaillant switch entities."""
    device_id = entry.data.get(CONF_DID)
    client: VaillantClient = hass.data[DOMAIN][API_CLIENT][entry.entry_id]

    added_entities: set[str] = set()
    created_entities: dict[str, VaillantSwitchEntity] = {}

    @callback
    def async_new_entities(device_attrs: dict[str, Any]) -> None:
        for key, existing in list(created_entities.items()):
            excluded = existing.entity_description.excluded_if_present
            if excluded and excluded in device_attrs:
                existing.mark_superseded()
                created_entities.pop(key, None)

        new_entities: list[VaillantSwitchEntity] = []
        for description in SWITCH_DESCRIPTIONS:
            if description.key in added_entities:
                continue
            if description.key not in device_attrs:
                continue
            if (
                description.excluded_if_present
                and description.excluded_if_present in device_attrs
            ):
                continue

            added_entities.add(description.key)
            entity = VaillantSwitchEntity(client, description)
            created_entities[description.key] = entity
            new_entities.append(entity)

        if new_entities:
            async_add_entities(new_entities)

    async_register_discovery(hass, device_id, client, async_new_entities)

    return True


class VaillantSwitchEntity(VaillantEntity, SwitchEntity):
    """A writable Vaillant switch entity."""

    _attr_has_entity_name = True
    entity_description: VaillantSwitchEntityDescription

    def __init__(
        self,
        client: VaillantClient,
        description: VaillantSwitchEntityDescription,
    ) -> None:
        super().__init__(client)
        self.entity_description = description
        self._attr_is_on: bool | None = None
        self._superseded = False
        self._removal_scheduled = False

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self.device.id}_{self.entity_description.key}"

    def _is_superseded(self) -> bool:
        """Return True if a preferred attribute supersedes this switch."""
        if self._superseded:
            return True
        excluded = self.entity_description.excluded_if_present
        return bool(excluded and excluded in self.device_attrs)

    @callback
    def _schedule_superseded_cleanup(self) -> None:
        """Remove this superseded entity once attached to Home Assistant."""
        if self._removal_scheduled or self.hass is None:
            return
        if self.platform is not None:
            self._removal_scheduled = True
            self.hass.async_create_task(_async_remove_superseded(self.hass, self))
        elif self.entity_id is not None:
            self.async_write_ha_state()

    @callback
    def mark_superseded(self) -> None:
        """Mark this entity superseded and clean up now or once attached."""
        self._superseded = True
        self._attr_available = False
        self._schedule_superseded_cleanup()

    async def async_added_to_hass(self) -> None:
        """Register callbacks, or clean up immediately if superseded while queued."""
        await super().async_added_to_hass()
        if self._is_superseded():
            self._attr_available = False
            self._schedule_superseded_cleanup()

    @property
    def available(self) -> bool:
        """Return True if available and not superseded by a preferred control."""
        if self._is_superseded():
            return False
        return super().available

    @callback
    def update_from_latest_data(self, data: dict[str, Any]) -> None:
        """Update the entity from the latest data."""
        excluded = self.entity_description.excluded_if_present
        if excluded and (excluded in data or excluded in self.device_attrs):
            self._attr_available = False
            return
        key = self.entity_description.key
        if key not in data:
            return
        value = data.get(key)
        self._attr_available = value is not None
        self._attr_is_on = _is_on_value(value)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the setting on."""
        if self._is_superseded():
            raise HomeAssistantError(
                f"{self.entity_description.key} is superseded by "
                f"{self.entity_description.excluded_if_present}"
            )
        await self.send_commands(dict(self.entity_description.turn_on_attrs))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the setting off."""
        if self._is_superseded():
            raise HomeAssistantError(
                f"{self.entity_description.key} is superseded by "
                f"{self.entity_description.excluded_if_present}"
            )
        await self.send_commands(dict(self.entity_description.turn_off_attrs))
