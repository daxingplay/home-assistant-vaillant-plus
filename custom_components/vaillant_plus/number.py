"""Vaillant number entities: settings that are not part of a climate.

A gateway reports `indoor_temperature`: a paired room sensor's reading, or,
without one, the indoor temperature weather compensation works with, which the
Vaillant app lets the user set (issue #66). Which one a gateway has cannot be
told from the value, so every gateway with a boiler gets the setting and the
user decides whether to use it.

A vSMART controls a room temperature and works out the flow temperature it
asks the boiler for by itself, so its climate cannot set one. What the user
can set is the ceiling on that flow temperature, `Upper_Limitation_of_CH_Setpoint`
- 最高供暖水温 in the Vaillant app (issue #85). It matters most for underfloor
heating, which must not be fed water as hot as radiators.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import VaillantClient
from .const import API_CLIENT, CONF_DID, DOMAIN
from .device import VaillantDeviceType, resolve_device_type
from .discovery import async_register_discovery
from .entity import VaillantEntity
from .utils import valid_temperature

_LOGGER = logging.getLogger(__name__)

INDOOR_TEMPERATURE = "indoor_temperature"
MAX_FLOW_TEMPERATURE = "Upper_Limitation_of_CH_Setpoint"


@dataclass(frozen=True, kw_only=True)
class VaillantNumberEntityDescription(NumberEntityDescription):
    """A Vaillant setting, and which product family offers it."""

    device_type: VaillantDeviceType
    # The device reports this attribute as its lower bound, when it does.
    min_value_attr: str | None = None


NUMBER_DESCRIPTIONS = (
    # The gateway reports no limits for it, so the usual room setpoint range.
    VaillantNumberEntityDescription(
        key=INDOOR_TEMPERATURE,
        name="Indoor temperature setting",
        translation_key="indoor_temperature_setting",
        device_type=VaillantDeviceType.GATEWAY,
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=5.0,
        native_max_value=30.0,
        native_step=0.5,
    ),
    # A vSMART reports 30-75 °C by default. The floor is the boiler's lowest
    # flow setpoint, which it reports alongside; the top of the range is the
    # highest a Vaillant boiler's central heating goes.
    VaillantNumberEntityDescription(
        key=MAX_FLOW_TEMPERATURE,
        name="Maximum flow temperature",
        translation_key="max_flow_temperature",
        device_type=VaillantDeviceType.VSMART,
        device_class=NumberDeviceClass.TEMPERATURE,
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.BOX,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=30.0,
        native_max_value=80.0,
        native_step=1.0,
        min_value_attr="Lower_Limitation_of_CH_Setpoint",
    ),
)


def _should_add(
    description: VaillantNumberEntityDescription,
    device_type: VaillantDeviceType,
    device_attrs: dict[str, Any],
) -> bool:
    """Return whether this device offers the setting."""
    if description.device_type is not device_type:
        return False
    if description.key not in device_attrs:
        return False
    # Without a boiler on the bus there is nothing for it to act on.
    if device_type is VaillantDeviceType.GATEWAY and device_attrs.get("ebus_status") == 0:
        return False
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> bool:
    """Set up Vaillant number entities."""
    device_id = entry.data.get(CONF_DID)
    client: VaillantClient = hass.data[DOMAIN][API_CLIENT][entry.entry_id]

    added_entities: list[str] = []

    @callback
    def async_new_entities(device_attrs: dict[str, Any]) -> None:
        device_type = resolve_device_type(client.device)
        new_entities = []
        for description in NUMBER_DESCRIPTIONS:
            if description.key in added_entities:
                continue
            if not _should_add(description, device_type, device_attrs):
                continue
            added_entities.append(description.key)
            new_entities.append(VaillantNumberEntity(client, description))

        if new_entities:
            async_add_entities(new_entities)

    async_register_discovery(hass, device_id, client, async_new_entities)

    return True


class VaillantNumberEntity(VaillantEntity, NumberEntity):
    """A writable Vaillant setting."""

    _attr_has_entity_name = True
    entity_description: VaillantNumberEntityDescription

    def __init__(
        self,
        client: VaillantClient,
        description: VaillantNumberEntityDescription,
    ) -> None:
        super().__init__(client)
        self.entity_description = description

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self.device.id}_{self.entity_description.key}"

    @property
    def native_min_value(self) -> float:
        """Return the lower bound the device reports, else the default one."""
        attr = self.entity_description.min_value_attr
        if attr is not None:
            value = valid_temperature(self.get_device_attr(attr))
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
                return float(value)
        return super().native_min_value

    @callback
    def update_from_latest_data(self, data: dict[str, Any]) -> None:
        """Update the entity from the latest data."""
        key = self.entity_description.key
        if key not in data:
            return
        # 255 until it is first set: unknown, but still settable.
        self._attr_native_value = valid_temperature(data.get(key))

    async def async_set_native_value(self, value: float) -> None:
        """Write the new value to the device."""
        # Whole-degree settings are reported as integers, so send them as one
        # rather than as 60.0.
        if self.entity_description.native_step == 1 and float(value).is_integer():
            value = int(value)
        await self.send_command(self.entity_description.key, value)
