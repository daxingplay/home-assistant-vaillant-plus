"""Vaillant select entities for writable enum settings."""
from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import VaillantClient
from .const import API_CLIENT, CONF_DID, DOMAIN
from .discovery import async_register_discovery
from .entity import VaillantEntity

_LOGGER = logging.getLogger(__name__)

HEATING_CURVE_OPTIONS = ["0.2", "0.6", "1", "1.2", "1.5", "2", "2.5", "3", "3.5", "4"]
HEATING_SYSTEM_OPTIONS = ["radiator", "floor_heating"]
DHW_FUNCTION_OPTIONS = ["none", "tank_loading", "warmstart"]
MODE_SETTING_DHW_OPTIONS = ["auto", "cruising", "active"]
MODE_SETTING_DHW_VALUE_MAP = (
    ("auto", "Auto"),
    ("cruising", "Cruising"),
    ("active", "Active"),
)
ELOCIRC_LEVEL_OPTIONS = ["low", "medium", "high"]
ELOCIRC_PUMP_SPEED_VALUE_MAP = (
    ("low", "低速"),
    ("medium", "中速"),
    ("high", "高速"),
)
ELOCIRC_TEMP_LEVEL_VALUE_MAP = (
    ("low", "低"),
    ("medium", "中"),
    ("high", "高"),
)
ELOCIRC_LEVEL_READ_ALIASES = (
    ("2", "low"),
    ("1", "medium"),
    ("0", "high"),
)


@dataclass(frozen=True)
class VaillantSelectEntityDescription(SelectEntityDescription):
    """Describe a writable Vaillant enum setting."""

    numeric_payload: bool = False
    value_map: tuple[tuple[str, str], ...] = ()
    read_aliases: tuple[tuple[str, str], ...] = ()


SELECT_DESCRIPTIONS: tuple[VaillantSelectEntityDescription, ...] = (
    VaillantSelectEntityDescription(
        key="Heating_Curve",
        name="Heating curve",
        translation_key="heating_curve",
        options=HEATING_CURVE_OPTIONS,
        entity_category=EntityCategory.CONFIG,
        numeric_payload=True,
    ),
    VaillantSelectEntityDescription(
        key="Heating_System_Setting",
        name="Heating system",
        translation_key="heating_system_setting",
        options=HEATING_SYSTEM_OPTIONS,
        entity_category=EntityCategory.CONFIG,
    ),
    VaillantSelectEntityDescription(
        key="DHW_Function",
        name="Domestic hot water function",
        translation_key="dhw_function",
        options=DHW_FUNCTION_OPTIONS,
        entity_category=EntityCategory.CONFIG,
    ),
    VaillantSelectEntityDescription(
        key="Mode_Setting_DHW",
        name="Domestic hot water mode",
        translation_key="mode_setting_dhw",
        options=MODE_SETTING_DHW_OPTIONS,
        entity_category=EntityCategory.CONFIG,
        value_map=MODE_SETTING_DHW_VALUE_MAP,
    ),
    VaillantSelectEntityDescription(
        key="Pump_Speed_Set",
        name="Circulation pump speed",
        translation_key="elocirc_pump_speed",
        options=ELOCIRC_LEVEL_OPTIONS,
        entity_category=EntityCategory.CONFIG,
        value_map=ELOCIRC_PUMP_SPEED_VALUE_MAP,
        read_aliases=ELOCIRC_LEVEL_READ_ALIASES,
    ),
    VaillantSelectEntityDescription(
        key="T2_Set",
        name="Tank temperature level",
        translation_key="elocirc_tank_temp_level",
        options=ELOCIRC_LEVEL_OPTIONS,
        entity_category=EntityCategory.CONFIG,
        value_map=ELOCIRC_TEMP_LEVEL_VALUE_MAP,
        read_aliases=ELOCIRC_LEVEL_READ_ALIASES,
    ),
    VaillantSelectEntityDescription(
        key="T3_Set",
        name="Return pipe temperature level",
        translation_key="elocirc_return_temp_level",
        options=ELOCIRC_LEVEL_OPTIONS,
        entity_category=EntityCategory.CONFIG,
        value_map=ELOCIRC_TEMP_LEVEL_VALUE_MAP,
        read_aliases=ELOCIRC_LEVEL_READ_ALIASES,
    ),
)


def _format_option(
    value: Any, description: VaillantSelectEntityDescription
) -> str | None:
    """Normalize a cloud attribute value into its select option string."""
    if value is None:
        return None
    if description.numeric_payload:
        try:
            num = float(value)
        except (TypeError, ValueError):
            return None
        return str(int(num)) if num.is_integer() else f"{num:g}"
    raw = str(value)
    if description.value_map:
        reverse = {cloud_val: opt for opt, cloud_val in description.value_map}
        if raw in reverse:
            return reverse[raw]
    if description.read_aliases:
        aliases = dict(description.read_aliases)
        if raw in aliases:
            return aliases[raw]
    return raw


def _encode_payload(
    option: str, description: VaillantSelectEntityDescription
) -> int | float | str:
    """Convert a selected option string into the cloud control payload value."""
    if description.numeric_payload:
        num = float(option)
        return int(num) if num.is_integer() else num
    if description.value_map:
        return dict(description.value_map).get(option, option)
    return option


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> bool:
    """Set up Vaillant select entities."""
    device_id = entry.data.get(CONF_DID)
    client: VaillantClient = hass.data[DOMAIN][API_CLIENT][entry.entry_id]

    added_entities: set[str] = set()

    @callback
    def async_new_entities(device_attrs: dict[str, Any]) -> None:
        new_entities: list[VaillantSelectEntity] = []
        for description in SELECT_DESCRIPTIONS:
            if (
                description.key in device_attrs
                and description.key not in added_entities
            ):
                added_entities.add(description.key)
                new_entities.append(VaillantSelectEntity(client, description))

        if new_entities:
            async_add_entities(new_entities)

    async_register_discovery(hass, device_id, client, async_new_entities)

    return True


class VaillantSelectEntity(VaillantEntity, SelectEntity):
    """A writable Vaillant enum setting."""

    _attr_has_entity_name = True
    entity_description: VaillantSelectEntityDescription

    def __init__(
        self,
        client: VaillantClient,
        description: VaillantSelectEntityDescription,
    ) -> None:
        super().__init__(client)
        self.entity_description = description
        self._attr_current_option: str | None = None

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self.device.id}_{self.entity_description.key}"

    @callback
    def update_from_latest_data(self, data: dict[str, Any]) -> None:
        """Update the entity from the latest data."""
        key = self.entity_description.key
        if key not in data:
            return
        option = _format_option(data.get(key), self.entity_description)
        if option in (self.entity_description.options or ()):
            self._attr_current_option = option
        else:
            # Values such as "not_setted" mean unset: show unknown, stay settable.
            self._attr_current_option = None

    async def async_select_option(self, option: str) -> None:
        """Write the selected option to the device."""
        payload = _encode_payload(option, self.entity_description)
        await self.send_command(self.entity_description.key, payload)
