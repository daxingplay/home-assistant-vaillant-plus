from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any, Literal

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import VaillantClient
from .const import CONF_DID, DOMAIN, API_CLIENT
from .discovery import async_register_discovery
from .entity import VaillantEntity

_LOGGER = logging.getLogger(__name__)


@dataclass
class VaillantBinarySensorDescriptionMixin:
    """Define an entity description mixin for binary sensors."""

    on_state: Literal[False, True]


@dataclass
class VaillantBinarySensorDescription(
    BinarySensorEntityDescription, VaillantBinarySensorDescriptionMixin
):
    """Describe a Vaillant binary sensor."""


BINARY_SENSOR_DESCRIPTIONS = (
    VaillantBinarySensorDescription(
        key="Circulation_Enable",
        name="Circulation",
        translation_key="circulation_enable",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="Heating_Enable",
        name="Heating",
        translation_key="heating_enable",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="WarmStar_Tank_Loading_Enable",
        name="WarmStar tank loading",
        translation_key="warmstar_tank_loading_enable",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="Enabled_Heating",
        name="Heating boiler",
        translation_key="enabled_heating",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="Enabled_DHW",
        name="Domestic hot water",
        translation_key="enabled_dhw",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="BMU_Platform",
        name="BMU platform",
        translation_key="bmu_platform",
        # device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="Weather_compensation",
        name="Weather compensation",
        translation_key="weather_compensation",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="RF_Status",
        name="EBus status",
        translation_key="rf_status",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=3,
    ),
    VaillantBinarySensorDescription(
        key="Boiler_info3_bit0",
        name="Boiler heating demand",
        translation_key="boiler_info3_bit0",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="Boiler_info5_bit4",
        name="Boiler need refill water",
        translation_key="boiler_info5_bit4",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="ngb:legionella_func_enable",
        name="Legionella protection enabled",
        translation_key="ngb_legionella_func_enable",
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="ngb:legionella_func_active",
        name="Legionella protection active",
        translation_key="ngb_legionella_func_active",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="ngb:ZCW_enable",
        name="Zero-cold-water circulation",
        translation_key="ngb_zcw_enable",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="ngb:CH_timing_active",
        name="Central heating schedule active",
        translation_key="ngb_ch_timing_active",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="ngb:DHW_timing_active",
        name="Domestic hot water schedule active",
        translation_key="ngb_dhw_timing_active",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="ngb:ZCW_timing_active",
        name="Zero-cold-water schedule active",
        translation_key="ngb_zcw_timing_active",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="GWH:ZCW_enable",
        name="Zero-cold-water enabled",
        translation_key="gwh_zcw_enable",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=1,
    ),
    VaillantBinarySensorDescription(
        key="Circulation_demand",
        name="Circulation demand",
        translation_key="circulation_demand",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="Circulation_setpoint_accomplish",
        name="Circulation target reached",
        translation_key="circulation_setpoint_accomplish",
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="Pump_Switch",
        name="Circulation pump running",
        translation_key="elocirc_pump_running",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="HT_effective_flag",
        name="Tank heating active",
        translation_key="elocirc_heating_active",
        device_class=BinarySensorDeviceClass.RUNNING,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="Temp_Accomplish",
        name="Target temperature reached",
        translation_key="elocirc_temp_accomplished",
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="Pump_not_reach",
        name="Circulation target not reached",
        translation_key="elocirc_pump_not_reached",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="Filter_Exchange_Request",
        name="Filter exchange required",
        translation_key="recovair_filter_exchange_request",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="Antifreeze",
        name="Antifreeze active",
        translation_key="recovair_antifreeze",
        device_class=BinarySensorDeviceClass.COLD,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="CO_Protection",
        name="CO protection active",
        translation_key="recovair_co_protection",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="CH4_Protection",
        name="CH4 protection active",
        translation_key="recovair_ch4_protection",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="HighTemperatureProtection",
        name="High temperature protection active",
        translation_key="recovair_high_temp_protection",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
    VaillantBinarySensorDescription(
        key="LowTemperatureProtection",
        name="Low temperature protection active",
        translation_key="recovair_low_temp_protection",
        device_class=BinarySensorDeviceClass.PROBLEM,
        entity_category=EntityCategory.DIAGNOSTIC,
        on_state=True,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> bool:
    """Set up Vaillant binary sensors."""
    device_id = entry.data.get(CONF_DID)
    client: VaillantClient = hass.data[DOMAIN][API_CLIENT][
        entry.entry_id
    ]

    added_entities = []

    @callback
    def async_new_entities(device_attrs: dict[str, Any]):
        _LOGGER.debug(
            "add vaillant binary sensor entities. device attrs: %s", device_attrs
        )
        new_entities = []
        for description in BINARY_SENSOR_DESCRIPTIONS:
            if (
                description.key in device_attrs
                and description.key not in added_entities
            ):
                new_entities.append(VaillantBinarySensorEntity(client, description))
                added_entities.append(description.key)

        if len(new_entities) > 0:
            async_add_entities(new_entities)

    async_register_discovery(hass, device_id, client, async_new_entities)

    return True


class VaillantBinarySensorEntity(VaillantEntity, BinarySensorEntity):
    """Define a Vaillant binary sensor entity."""

    # Required for the entity name translations to be used; also makes Home
    # Assistant prefix the friendly name with the device name.
    _attr_has_entity_name = True

    entity_description: VaillantBinarySensorDescription

    def __init__(
        self,
        client: VaillantClient,
        description: VaillantBinarySensorDescription,
    ):
        super().__init__(client)
        self.entity_description = description

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self.device.id}_{self.entity_description.key}"

    @callback
    def update_from_latest_data(self, data: dict[str, Any]) -> None:
        """Update the entity from the latest data."""
        if self.entity_description.key not in data:
            return
        value: Any = data.get(self.entity_description.key)
        self._attr_available = value is not None
        if value is None:
            return

        if self.entity_description.key == "RF_Status":
            self._attr_is_on = value == 3
        elif self.entity_description.key == "Boiler_info3_bit0":
            self._attr_is_on = str(value).startswith("1")
        elif self.entity_description.key == "Boiler_info5_bit4":
            self._attr_is_on = str(value).startswith("1")
        elif self.entity_description.on_state is not None:
            self._attr_is_on = value == self.entity_description.on_state
        else:
            self._attr_is_on = value is True
