"""Vaillant number entities: writable numeric settings outside climate/water heater.

* `indoor_temperature` (gateway with boiler): a paired room sensor's reading, or,
  without one, the indoor temperature weather compensation works with, which the
  Vaillant app lets the user set (issue #66).
* `Room_Temperature_Setpoint_ECO` (vSMART): ECO room temperature setpoint used
  during off-peak schedule periods.
* `ngb:CH_rapid_setpoint` / `ngb:CH_leaving_home_setpoint` (NGB boiler gateway):
  target flow temperatures for Rapid Heating (boost) and Leaving Home (away) modes.
"""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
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
ROOM_TEMP_SETPOINT_ECO = "Room_Temperature_Setpoint_ECO"
NGB_CH_RAPID_SETPOINT = "ngb:CH_rapid_setpoint"
NGB_CH_LEAVING_HOME_SETPOINT = "ngb:CH_leaving_home_setpoint"
HEAT_PUMP_COOL_SETPOINT = "M03_6401"
HEAT_PUMP_HEAT_SETPOINT = "M03_6402"


@dataclass(frozen=True)
class VaillantNumberEntityDescription(NumberEntityDescription):
    """Describe a writable Vaillant numeric setting."""

    device_type: VaillantDeviceType = VaillantDeviceType.GATEWAY
    require_ebus: bool = False
    min_attr: str | None = None
    max_attr: str | None = None
    integer_payload: bool = False


NUMBER_DESCRIPTIONS: tuple[VaillantNumberEntityDescription, ...] = (
    # Kept first for backward compatibility with tests referencing NUMBER_DESCRIPTIONS[0].
    # The gateway reports no limits for it, so the usual room setpoint range applies.
    VaillantNumberEntityDescription(
        key=INDOOR_TEMPERATURE,
        name="Indoor temperature setting",
        translation_key="indoor_temperature_setting",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=5.0,
        native_max_value=30.0,
        native_step=0.5,
        device_type=VaillantDeviceType.GATEWAY,
        require_ebus=True,
    ),
    VaillantNumberEntityDescription(
        key=ROOM_TEMP_SETPOINT_ECO,
        name="ECO room temperature setpoint",
        translation_key="room_temperature_setpoint_eco_setting",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=5.0,
        native_max_value=30.0,
        native_step=0.5,
        entity_category=EntityCategory.CONFIG,
        device_type=VaillantDeviceType.VSMART,
    ),
    VaillantNumberEntityDescription(
        key=NGB_CH_RAPID_SETPOINT,
        name="Rapid heating setpoint",
        translation_key="ngb_ch_rapid_setpoint",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=30.0,
        native_max_value=75.0,
        native_step=0.5,
        entity_category=EntityCategory.CONFIG,
        device_type=VaillantDeviceType.GATEWAY,
        min_attr="Lower_Limitation_of_CH_Setpoint",
        max_attr="Upper_Limitation_of_CH_Setpoint",
    ),
    VaillantNumberEntityDescription(
        key=NGB_CH_LEAVING_HOME_SETPOINT,
        name="Away heating setpoint",
        translation_key="ngb_ch_leaving_home_setpoint",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=30.0,
        native_max_value=75.0,
        native_step=0.5,
        entity_category=EntityCategory.CONFIG,
        device_type=VaillantDeviceType.GATEWAY,
        min_attr="Lower_Limitation_of_CH_Setpoint",
        max_attr="Upper_Limitation_of_CH_Setpoint",
    ),
    VaillantNumberEntityDescription(
        key=HEAT_PUMP_COOL_SETPOINT,
        name="Cooling setpoint",
        translation_key="heat_pump_cool_setpoint",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=7.0,
        native_max_value=25.0,
        native_step=1.0,
        entity_category=EntityCategory.CONFIG,
        device_type=VaillantDeviceType.HEAT_PUMP,
        integer_payload=True,
    ),
    VaillantNumberEntityDescription(
        key=HEAT_PUMP_HEAT_SETPOINT,
        name="Heating setpoint",
        translation_key="heat_pump_heat_setpoint",
        device_class=NumberDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        native_min_value=25.0,
        native_max_value=55.0,
        native_step=1.0,
        entity_category=EntityCategory.CONFIG,
        device_type=VaillantDeviceType.HEAT_PUMP,
        integer_payload=True,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> bool:
    """Set up Vaillant number entities."""
    device_id = entry.data.get(CONF_DID)
    client: VaillantClient = hass.data[DOMAIN][API_CLIENT][entry.entry_id]

    added_entities: set[str] = set()

    @callback
    def async_new_entities(device_attrs: dict[str, Any]) -> None:
        device_type = resolve_device_type(client.device)
        new_entities: list[VaillantNumberEntity] = []

        for description in NUMBER_DESCRIPTIONS:
            if description.key in added_entities:
                continue
            if description.device_type is not device_type:
                continue
            if description.key not in device_attrs:
                continue
            if description.require_ebus and device_attrs.get("ebus_status") == 0:
                continue

            added_entities.add(description.key)
            new_entities.append(VaillantNumberEntity(client, description))

        if new_entities:
            async_add_entities(new_entities)

    async_register_discovery(hass, device_id, client, async_new_entities)

    return True


class VaillantNumberEntity(VaillantEntity, NumberEntity):
    """A writable Vaillant numeric setting."""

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
        """Return the minimum value, preferring boiler-reported limits."""
        if self.entity_description.min_attr:
            value = valid_temperature(
                self.get_device_attr(self.entity_description.min_attr)
            )
            if value is not None:
                return float(value)
        return float(self.entity_description.native_min_value)

    @property
    def native_max_value(self) -> float:
        """Return the maximum value, preferring boiler-reported limits."""
        if self.entity_description.max_attr:
            value = valid_temperature(
                self.get_device_attr(self.entity_description.max_attr)
            )
            if value is not None:
                return float(value)
        return float(self.entity_description.native_max_value)

    @callback
    def update_from_latest_data(self, data: dict[str, Any]) -> None:
        """Update the entity from the latest data."""
        key = self.entity_description.key
        if key not in data:
            return
        # 255 / 127.5 until set: unknown, but still settable.
        self._attr_native_value = valid_temperature(data.get(key))

    async def async_set_native_value(self, value: float) -> None:
        """Write the new value to the device."""
        payload: int | float = (
            int(round(value)) if self.entity_description.integer_payload else value
        )
        await self.send_command(self.entity_description.key, payload)
