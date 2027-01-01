"""Home Assistant services for Vaillant Plus cloud schedules and device management."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from vaillant_plus_cn_api import (
    JOB_STATUS_ACTIVE,
    JOB_STATUS_SUSPEND,
    JOB_TYPE_CH,
    JOB_TYPE_DHW,
    VaillantError,
)

from .client import VaillantClient
from .const import API_CLIENT, DOMAIN

_LOGGER = logging.getLogger(__name__)

SERVICE_LIST_SCHEDULES = "list_schedules"
SERVICE_SET_SCHEDULE_STATUS = "set_schedule_status"
SERVICE_ADD_SCHEDULE = "add_schedule"
SERVICE_UPDATE_SCHEDULE = "update_schedule"
SERVICE_DELETE_SCHEDULE = "delete_schedule"
SERVICE_SET_DEVICE_ALIAS = "set_device_alias"

ATTR_DEVICE_ID = "device_id"
ATTR_JOB_TYPE = "job_type"
ATTR_JOB_ID = "job_id"
ATTR_JOB = "job"
ATTR_STATUS = "status"
ATTR_EXECUTE = "execute"
ATTR_ALIAS = "alias"

ALL_SERVICES = (
    SERVICE_LIST_SCHEDULES,
    SERVICE_SET_SCHEDULE_STATUS,
    SERVICE_ADD_SCHEDULE,
    SERVICE_UPDATE_SCHEDULE,
    SERVICE_DELETE_SCHEDULE,
    SERVICE_SET_DEVICE_ALIAS,
)

LIST_SCHEDULES_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Optional(ATTR_JOB_TYPE, default=JOB_TYPE_CH): vol.In(
            [JOB_TYPE_CH, JOB_TYPE_DHW]
        ),
    }
)
SET_SCHEDULE_STATUS_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Required(ATTR_JOB_ID): vol.Any(int, cv.string),
        vol.Required(ATTR_STATUS): vol.In([JOB_STATUS_ACTIVE, JOB_STATUS_SUSPEND]),
        vol.Optional(ATTR_EXECUTE, default=True): cv.boolean,
    }
)
ADD_OR_UPDATE_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Required(ATTR_JOB): dict,
    }
)
DELETE_SCHEDULE_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Required(ATTR_JOB_ID): vol.Any(int, cv.string),
    }
)
SET_DEVICE_ALIAS_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_DEVICE_ID): cv.string,
        vol.Required(ATTR_ALIAS): cv.string,
    }
)


def _resolve_client(hass: HomeAssistant, device_id: str | None) -> VaillantClient:
    """Resolve the VaillantClient for a Home Assistant device_id, Vaillant did, or single entry."""
    clients: dict[str, VaillantClient] = hass.data.get(DOMAIN, {}).get(API_CLIENT, {})
    if not clients:
        raise HomeAssistantError("No Vaillant Plus devices are currently loaded")

    if not device_id:
        if len(clients) == 1:
            return next(iter(clients.values()))
        raise HomeAssistantError(
            "Multiple Vaillant Plus devices are configured; specify device_id"
        )

    if device_id in clients:
        return clients[device_id]

    for client in clients.values():
        if client.device is not None and client.device.id == device_id:
            return client

    device_registry = dr.async_get(hass)
    device_entry = device_registry.async_get(device_id)
    if device_entry is not None:
        for domain, identifier in device_entry.identifiers:
            if domain != DOMAIN:
                continue
            for client in clients.values():
                if client.device is not None and client.device.id == identifier:
                    return client
        for entry_id in device_entry.config_entries:
            if entry_id in clients:
                return clients[entry_id]

    raise HomeAssistantError(f"Vaillant Plus device not found: {device_id}")


async def async_register_services(hass: HomeAssistant) -> None:
    """Register Vaillant Plus domain services once."""
    if hass.services.has_service(DOMAIN, SERVICE_LIST_SCHEDULES):
        return

    async def handle_list_schedules(call: ServiceCall) -> ServiceResponse:
        client = _resolve_client(hass, call.data.get(ATTR_DEVICE_ID))
        job_type = call.data[ATTR_JOB_TYPE]
        try:
            schedules = await client.async_get_job_list(job_type)
        except VaillantError as err:
            raise HomeAssistantError(f"Failed to list schedules: {err}") from err
        return {
            "device_id": client.device.id if client.device else None,
            "job_type": job_type,
            "schedules": schedules,
        }

    async def handle_set_schedule_status(call: ServiceCall) -> None:
        client = _resolve_client(hass, call.data.get(ATTR_DEVICE_ID))
        try:
            await client.async_update_job_status(
                call.data[ATTR_JOB_ID],
                call.data[ATTR_STATUS],
                call.data[ATTR_EXECUTE],
            )
        except VaillantError as err:
            raise HomeAssistantError(f"Failed to update schedule status: {err}") from err

    async def handle_add_schedule(call: ServiceCall) -> ServiceResponse:
        client = _resolve_client(hass, call.data.get(ATTR_DEVICE_ID))
        try:
            result = await client.async_add_job(call.data[ATTR_JOB])
        except VaillantError as err:
            raise HomeAssistantError(f"Failed to add schedule: {err}") from err
        return {"result": result}

    async def handle_update_schedule(call: ServiceCall) -> None:
        client = _resolve_client(hass, call.data.get(ATTR_DEVICE_ID))
        try:
            await client.async_update_job(call.data[ATTR_JOB])
        except VaillantError as err:
            raise HomeAssistantError(f"Failed to update schedule: {err}") from err

    async def handle_delete_schedule(call: ServiceCall) -> None:
        client = _resolve_client(hass, call.data.get(ATTR_DEVICE_ID))
        try:
            await client.async_delete_job(call.data[ATTR_JOB_ID])
        except VaillantError as err:
            raise HomeAssistantError(f"Failed to delete schedule: {err}") from err

    async def handle_set_device_alias(call: ServiceCall) -> None:
        alias = call.data[ATTR_ALIAS].strip()
        if not alias:
            raise HomeAssistantError("Device alias cannot be empty")
        client = _resolve_client(hass, call.data.get(ATTR_DEVICE_ID))
        try:
            await client.async_update_device_alias(alias)
        except VaillantError as err:
            raise HomeAssistantError(f"Failed to update device alias: {err}") from err

    hass.services.async_register(
        DOMAIN,
        SERVICE_LIST_SCHEDULES,
        handle_list_schedules,
        schema=LIST_SCHEDULES_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_SCHEDULE_STATUS,
        handle_set_schedule_status,
        schema=SET_SCHEDULE_STATUS_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD_SCHEDULE,
        handle_add_schedule,
        schema=ADD_OR_UPDATE_SCHEDULE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_UPDATE_SCHEDULE,
        handle_update_schedule,
        schema=ADD_OR_UPDATE_SCHEDULE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_SCHEDULE,
        handle_delete_schedule,
        schema=DELETE_SCHEDULE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SET_DEVICE_ALIAS,
        handle_set_device_alias,
        schema=SET_DEVICE_ALIAS_SCHEMA,
    )
