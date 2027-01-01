"""Vaillant recoVAIR ventilation fan platform."""
from __future__ import annotations

import logging
import math
from typing import Any

from homeassistant.components.fan import (
    FanEntity,
    FanEntityDescription,
    FanEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.percentage import (
    percentage_to_ranged_value,
    ranged_value_to_percentage,
)

from .client import VaillantClient
from .const import API_CLIENT, CONF_DID, DOMAIN
from .device import VaillantDeviceType, resolve_device_type
from .discovery import async_register_discovery
from .entity import VaillantEntity

_LOGGER = logging.getLogger(__name__)

SPEED_RANGE = (1, 3)

# Mapping between recoVAIR mode codes and Home Assistant preset names.
RECOVAIR_MODE_TO_PRESET: dict[int, str] = {
    0: "auto",
    1: "manual",
    2: "party",
    3: "sleep",
    4: "ventilation",
    5: "recirculation",
    6: "antibacterial",
}
RECOVAIR_PRESET_TO_MODE: dict[str, int] = {
    preset: code for code, preset in RECOVAIR_MODE_TO_PRESET.items()
}
RECOVAIR_PRESET_MODES: list[str] = list(RECOVAIR_MODE_TO_PRESET.values())

# FanEntityFeature.TURN_ON / TURN_OFF were introduced in Home Assistant 2024.8.
_FAN_FEATURES = (
    FanEntityFeature.SET_SPEED
    | FanEntityFeature.PRESET_MODE
    | getattr(FanEntityFeature, "TURN_ON", 0)
    | getattr(FanEntityFeature, "TURN_OFF", 0)
)

FAN_DESCRIPTIONS: tuple[FanEntityDescription, ...] = (
    FanEntityDescription(
        key="ventilation",
        name="Ventilation",
        translation_key="ventilation",
    ),
)

_RECOVAIR_DISCOVERY_ATTRS = (
    "On_Off_State",
    "Fan_Level_Set_MU",
    "Fan_Level_Setpoint",
    "Mode_Set_MU",
    "Mode_Setting_VAIR",
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> bool:
    """Set up Vaillant recoVAIR fan entity."""
    device_id = entry.data.get(CONF_DID)
    client: VaillantClient = hass.data[DOMAIN][API_CLIENT][entry.entry_id]

    added = False

    @callback
    def async_new_fan(device_attrs: dict[str, Any]) -> None:
        nonlocal added
        if added:
            return
        if resolve_device_type(client.device) is not VaillantDeviceType.RECOVAIR:
            return
        if not any(attr in device_attrs for attr in _RECOVAIR_DISCOVERY_ATTRS):
            return
        added = True
        async_add_entities(
            [VaillantVentilationFan(client, description) for description in FAN_DESCRIPTIONS]
        )

    async_register_discovery(hass, device_id, client, async_new_fan)

    return True


def _parse_int(value: Any) -> int | None:
    """Parse an integer attribute value, ignoring booleans and invalid strings."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class VaillantVentilationFan(VaillantEntity, FanEntity):
    """Represent a Vaillant recoVAIR fresh-air ventilation unit."""

    _attr_has_entity_name = True
    _attr_supported_features = _FAN_FEATURES
    _attr_speed_count = SPEED_RANGE[1]
    _attr_preset_modes = RECOVAIR_PRESET_MODES
    entity_description: FanEntityDescription

    def __init__(
        self,
        client: VaillantClient,
        description: FanEntityDescription,
    ) -> None:
        super().__init__(client)
        self.entity_description = description

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self.device.id}_{self.entity_description.key}"

    @property
    def is_on(self) -> bool | None:
        """Return True if the ventilation unit is turned on."""
        value = self.get_device_attr("On_Off_State")
        if value is None:
            return None
        if isinstance(value, bool):
            return value
        return value in (1, "1", "true", "True", "on")

    @property
    def percentage(self) -> int | None:
        """Return the current fan speed percentage."""
        if self.is_on is False:
            return 0
        raw = self.get_device_attr("Fan_Level_Set_MU")
        if raw is None:
            raw = self.get_device_attr("Fan_Level_Setpoint")
        level = _parse_int(raw)
        if level is None:
            return None
        if level <= 0:
            return 0
        clamped = min(max(level, SPEED_RANGE[0]), SPEED_RANGE[1])
        return ranged_value_to_percentage(SPEED_RANGE, clamped)

    @property
    def preset_mode(self) -> str | None:
        """Return the current recoVAIR preset mode."""
        raw = self.get_device_attr("Mode_Set_MU")
        if raw is None:
            raw = self.get_device_attr("Mode_Setting_VAIR")
        code = _parse_int(raw)
        if code is None:
            return None
        return RECOVAIR_MODE_TO_PRESET.get(code)

    async def async_turn_on(
        self,
        percentage: int | None = None,
        preset_mode: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Turn the ventilation unit on with optional speed or preset mode."""
        attrs: dict[str, Any] = {"On_Off_State": 1}
        level: int | None = None
        mode_code: int | None = None

        if percentage is not None and percentage > 0:
            level = math.ceil(percentage_to_ranged_value(SPEED_RANGE, percentage))
            attrs["Fan_Level_Setpoint"] = level
        if preset_mode is not None and preset_mode in RECOVAIR_PRESET_TO_MODE:
            mode_code = RECOVAIR_PRESET_TO_MODE[preset_mode]
            attrs["Mode_Setting_VAIR"] = mode_code

        await self.send_commands(attrs)
        if level is not None and "Fan_Level_Set_MU" in self.device_attrs:
            self.set_optimistic_value("Fan_Level_Set_MU", level)
        if mode_code is not None and "Mode_Set_MU" in self.device_attrs:
            self.set_optimistic_value("Mode_Set_MU", mode_code)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the ventilation unit off."""
        await self.send_command("On_Off_State", 0)

    async def async_set_percentage(self, percentage: int) -> None:
        """Set the ventilation fan speed percentage."""
        if percentage == 0:
            await self.async_turn_off()
            return
        level = math.ceil(percentage_to_ranged_value(SPEED_RANGE, percentage))
        await self.send_command("Fan_Level_Setpoint", level)
        if "Fan_Level_Set_MU" in self.device_attrs:
            self.set_optimistic_value("Fan_Level_Set_MU", level)

    async def async_set_preset_mode(self, preset_mode: str) -> None:
        """Set the ventilation operating mode."""
        if preset_mode not in RECOVAIR_PRESET_TO_MODE:
            return
        code = RECOVAIR_PRESET_TO_MODE[preset_mode]
        await self.send_command("Mode_Setting_VAIR", code)
        if "Mode_Set_MU" in self.device_attrs:
            self.set_optimistic_value("Mode_Set_MU", code)
