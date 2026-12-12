"""Vaillant Plus client."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from vaillant_plus_cn_api import (
    EVT_DEVICE_ATTR_UPDATE,
    JOB_STATUS_ACTIVE,
    JOB_TYPE_CH,
    Device,
    InvalidAuthError,
    RequestError,
    Token,
    VaillantApiClient,
    VaillantWebsocketClient,
)

from .utils import get_aiohttp_session
from .const import EVT_DEVICE_CONNECTED, EVT_DEVICE_UPDATED, EVT_TOKEN_UPDATED

_LOGGER = logging.getLogger(__name__)

# hass.data key for the per-account login state shared by config entries.
TOKEN_REFRESH = "vaillant_plus_token_refresh"


class _TokenRefresh:
    """Serialises logins for one account and remembers the newest token."""

    def __init__(self, token: Token) -> None:
        self.lock = asyncio.Lock()
        self.token = token


class VaillantClient:
    """API client for communicating with the cloud."""

    def __init__(
        self,
        hass: HomeAssistant,
        token: Token,
        device_id: str,
    ) -> None:
        self._hass = hass
        self._device_id = device_id
        self._device_attrs: dict[str, Any] = {}
        self._device: Device | None = None
        self._token = token

        self._api_client = VaillantApiClient(session=get_aiohttp_session(self._hass))
        # Reuse the token stored in the config entry. Without this every start
        # would send unauthenticated requests, get rejected with
        # `{"code":9006,"msg":"token 过期"}` and re-login, which invalidates the
        # session of the Vaillant mobile app.
        self._api_client.update_token(token)

        self._websocket_client: VaillantWebsocketClient | None = None

        self._sleep_task: asyncio.Task | None = None

        self._state = "INITED"

        self._unsub_token_update: Callable[[], None] | None = None

        # Whether a central heating schedule exists in the app: None until a
        # lookup has succeeded, so a failed lookup hides nothing.
        self._heating_schedule_available: bool | None = None

        # One account can have several config entries - one per bound device -
        # and the cloud keeps a single session per account, so a login from one
        # of them invalidates the token every other one is holding. Each entry
        # publishes the token it obtains; listen for those so a refresh
        # anywhere is adopted here instead of answered with a login of our
        # own, which would in turn invalidate theirs.
        self._unsub_token_update = async_dispatcher_connect(
            self._hass,
            EVT_TOKEN_UPDATED.format(token.username),
            self._handle_token_update,
        )

    @callback
    def _handle_token_update(self, token_new: Token) -> None:
        """Adopt a token another config entry obtained for this account."""
        if Token.equals(self._token, token_new):
            return

        _LOGGER.debug("Adopting the token refreshed by another config entry")
        self._token = token_new
        self._api_client.update_token(token_new)

    @property
    def device(self) -> Device:
        return self._device

    @property
    def device_attrs(self) -> dict[str, Any]:
        return self._device_attrs

    @property
    def heating_schedule_available(self) -> bool | None:
        """Return whether the app has a central heating schedule, if known."""
        return self._heating_schedule_available

    def mark_heating_schedule_available(self) -> None:
        """Record that a central heating schedule is known to exist."""
        self._heating_schedule_available = True

    @property
    def is_connected(self) -> bool:
        """Return True if the client is connected to the cloud."""
        return self._state != "CLOSED" and self._device is not None

    async def _connect(self) -> None:
        device_list = await self._api_client.get_device_list()
        filtered_device_list = [device for device in device_list if device.id == self._device_id]
        if len(filtered_device_list) == 0:
            raise ShouldUpdateConfigEntry

        self._device = filtered_device_list[0]

        if self._websocket_client is not None:
            try:
                await self._websocket_client.close()
            except Exception:
                pass

        @callback
        def device_connected(device_attrs: dict[str, Any]):
            self._device_attrs = device_attrs.copy()
            async_dispatcher_send(
                self._hass, EVT_DEVICE_CONNECTED.format(self._device_id), device_attrs.copy()
            )

        @callback
        def device_update(event: str, data: dict[str, Any]):
            if event == EVT_DEVICE_ATTR_UPDATE:
                device_attrs: dict[str, Any] = data.get("data", {})
                if len(device_attrs) > 0:
                    self._device_attrs.update(device_attrs)
                    async_dispatcher_send(
                        self._hass, EVT_DEVICE_UPDATED.format(self._device.id), device_attrs.copy()
                    )

        self._websocket_client = VaillantWebsocketClient(
            token=self._token,
            device=self._device,
            session=get_aiohttp_session(self._hass),
        )
        self._websocket_client.on_subscribe(device_connected)
        self._websocket_client.on_update(device_update)

        await self._websocket_client.connect()

    def _token_refresh(self) -> _TokenRefresh:
        """Return the login state shared by this account's config entries."""
        accounts: dict[str, _TokenRefresh] = self._hass.data.setdefault(
            TOKEN_REFRESH, {}
        )
        if self._token.username not in accounts:
            accounts[self._token.username] = _TokenRefresh(self._token)
        return accounts[self._token.username]

    async def _get_token(self, failed_token: Token | None = None) -> None:
        """Get a working token, by login only if nobody else already did.

        `failed_token` is the token the rejected request used. If the newest
        token for this account is no longer that one, another config entry
        refreshed it while this request was in flight, and logging in again
        would invalidate the token it just published - each entry knocking the
        other offline in turn. Adopt theirs instead.

        Logins are serialised per account, so two entries rejected at the same
        moment (typically both starting with the same expired stored token)
        log in once between them: the second finds the newer token once it
        gets the lock.
        """
        refresh = self._token_refresh()
        async with refresh.lock:
            if failed_token is not None and not Token.equals(
                refresh.token, failed_token
            ):
                _LOGGER.debug(
                    "Token was refreshed by another config entry, retrying with it"
                )
                self._token = refresh.token
                self._api_client.update_token(refresh.token)
                return

            _LOGGER.info("Token expired, retrieve new token...")
            token_new = await self._api_client.login(
                self._token.username, self._token.password
            )
            refresh.token = token_new
            self._token = token_new
            self._api_client.update_token(token_new)
        async_dispatcher_send(
            self._hass, EVT_TOKEN_UPDATED.format(token_new.username), token_new
        )

    async def start(self) -> None:
        """Start connection to cloud."""
        retry_delay = 5
        max_delay = 300  # 5 minutes max
        while self._state != "CLOSED":
            # Remember which token this attempt used, so a rejection can tell
            # "the token is stale" from "another entry already replaced it".
            token_in_use = self._token
            try:
                await self._connect()
                retry_delay = 5  # Reset on success
            except InvalidAuthError:
                try:
                    await self._get_token(token_in_use)
                    retry_delay = 5
                except Exception as error:  # pylint: disable=broad-except
                    # Do not hammer the login endpoint when the credentials
                    # themselves are rejected.
                    retry_delay = min(retry_delay * 2, max_delay)
                    _LOGGER.error(
                        "Failed to refresh the access token: %s, retrying in %ds",
                        error,
                        retry_delay,
                    )
            except ShouldUpdateConfigEntry:
                _LOGGER.error("Device not found, config entry needs update")
                break
            except Exception as error:
                _LOGGER.warning(
                    "Unhandled client exception: %s, retrying in %ds",
                    error,
                    retry_delay,
                )
                retry_delay = min(retry_delay * 2, max_delay)

            self._sleep_task = asyncio.create_task(asyncio.sleep(retry_delay))
            await self._sleep_task

    async def close(self) -> None:
        """Close connection to cloud."""
        if self._websocket_client is not None:
            try:
                await self._websocket_client.close()
            except Exception as error:
                _LOGGER.exception("%s", error)

        if self._sleep_task is not None:
            self._sleep_task.cancel()
            try:
                await self._sleep_task
            except asyncio.CancelledError:
                pass

        self._state = "CLOSED"

        if self._unsub_token_update is not None:
            self._unsub_token_update()
            self._unsub_token_update = None

    async def control_device(self, attrs: dict[str, Any]) -> bool:
        """Send command to control device."""
        retry_times = 0
        while retry_times < 3:
            token_in_use = self._token
            try:
                await self._api_client.control_device(self._device_id, attrs)
                return True
            except InvalidAuthError:
                await self._get_token(token_in_use)
                await asyncio.sleep(retry_times * 5)
                retry_times = retry_times + 1
                _LOGGER.warning("Control device failed due to invalid token, retry %d time", retry_times)

        return False

    async def _call_schedule_api(
        self, api_call: Callable[[], Awaitable[Any]]
    ) -> Any:
        """Run a cloud schedule API call with token refresh retry."""
        retry_times = 0
        while True:
            token_in_use = self._token
            try:
                return await api_call()
            except InvalidAuthError as error:
                if retry_times >= 2:
                    raise HomeAssistantError(
                        "The Vaillant cloud rejected the login while changing the heating schedule"
                    ) from error
                try:
                    await self._get_token(token_in_use)
                except Exception as login_error:  # pylint: disable=broad-except
                    # InvalidCredentialsError, RequestError or a timeout from
                    # the login itself: still a failed schedule request.
                    raise HomeAssistantError(
                        f"Could not log in to the Vaillant cloud to change the heating schedule: {login_error}"
                    ) from login_error
                retry_times += 1
                _LOGGER.warning(
                    "Heating schedule request failed due to invalid token, retry %d time",
                    retry_times,
                )
            except RequestError as error:
                raise HomeAssistantError(
                    f"The Vaillant cloud refused the heating schedule request: {error}"
                ) from error
            except asyncio.TimeoutError as error:
                # vaillant-plus-cn-api wraps aiohttp.ClientError, not timeouts.
                raise HomeAssistantError(
                    "The Vaillant cloud did not answer the heating schedule request in time"
                ) from error

    async def get_heating_schedule(self) -> dict[str, Any] | None:
        """Return the central heating schedule set up in the app, if any."""
        if self._device is None or not self._device.mac:
            return None

        mac = self._device.mac
        jobs = await self._call_schedule_api(
            lambda: self._api_client.get_job_list(mac, job_type=JOB_TYPE_CH)
        )
        # One central heating schedule is expected per device; if the cloud
        # ever returns several, the first one is the one that gets resumed.
        for job in jobs:
            if job.get("type") == JOB_TYPE_CH:
                self._heating_schedule_available = True
                return job
        self._heating_schedule_available = False
        return None

    async def activate_heating_schedule(self) -> None:
        """Run the central heating schedule again, as the app's 运行 does.

        Writing `Mode_Setting_CH: "timingbycloud"` is not enough: switching to
        constant temperature mode suspends the job, and only this call resumes
        it. The cloud then pushes the mode and the current period's
        `Heating_Enable` itself.
        """
        job = await self.get_heating_schedule()
        if job is None:
            raise HomeAssistantError(
                "No central heating schedule is set up for this device;"
                " create one in the Vaillant app first"
            )

        job_id = job["id"]
        await self._call_schedule_api(
            lambda: self._api_client.update_job_status(
                job_id, status=JOB_STATUS_ACTIVE, execute=True
            )
        )


class ShouldUpdateConfigEntry(HomeAssistantError):
    """Error to reconfigure entry"""
