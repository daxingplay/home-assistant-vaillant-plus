"""Vaillant Plus client."""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Callable

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from vaillant_plus_cn_api import (
    EVT_DEVICE_ATTR_UPDATE,
    Device,
    InvalidAuthError,
    RequestError,
    Token,
    VaillantApiClient,
    VaillantWebsocketClient,
)
from vaillant_plus_cn_api.const import APP_KEY

from .utils import get_aiohttp_session
from .const import EVT_DEVICE_CONNECTED, EVT_DEVICE_UPDATED, EVT_TOKEN_UPDATED

_LOGGER = logging.getLogger(__name__)

# hass.data key for the per-account login state shared by config entries.
TOKEN_REFRESH = "vaillant_plus_token_refresh"

# The weekly central heating schedule (定时模式) is not a device attribute: it
# is a "job" kept and run by the cloud (#84).
SCHEDULE_TYPE_CH = "CH"
SCHEDULE_STATUS_ACTIVE = "Active"
_SCHEDULE_LIST = "app/job/list"
_SCHEDULE_UPDATE_STATUS = "app/job/updateStatus"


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

    async def _job_request(self, url: str, data: dict[str, Any]) -> Any:
        """Call one of the cloud's schedule (job) endpoints.

        vaillant-plus-cn-api has no method for these yet, so this goes through
        its request helper: it adds the app key and the bearer token, and
        raises InvalidAuthError on a rejected token like every other call.
        The body is wrapped the same way as a control request.
        """
        retry_times = 0
        while True:
            token_in_use = self._token
            try:
                resp = await self._api_client._request(  # pylint: disable=protected-access
                    "post",
                    url,
                    json={"appKey": APP_KEY, "data": data, "version": "1.0"},
                )
            except InvalidAuthError as error:
                if retry_times >= 2:
                    raise HomeAssistantError(
                        "The Vaillant cloud rejected the login while changing the heating schedule"
                    ) from error
                await self._get_token(token_in_use)
                retry_times += 1
                _LOGGER.warning(
                    "Heating schedule request failed due to invalid token, retry %d time",
                    retry_times,
                )
                continue
            except RequestError as error:
                raise HomeAssistantError(
                    f"Failed to reach the Vaillant cloud: {error}"
                ) from error

            if not isinstance(resp, dict) or resp.get("code") != 200:
                message = resp.get("msg") if isinstance(resp, dict) else resp
                raise HomeAssistantError(
                    f"The Vaillant cloud refused the heating schedule request: {message}"
                )
            return resp.get("data")

    async def get_heating_schedule(self) -> dict[str, Any] | None:
        """Return the central heating schedule set up in the app, if any."""
        if self._device is None or not self._device.mac:
            return None

        data = await self._job_request(
            _SCHEDULE_LIST,
            {"type": SCHEDULE_TYPE_CH, "mac": self._device.mac},
        )
        # Read defensively: a list of jobs, a page of them, or a single one.
        if isinstance(data, dict):
            for key in ("records", "list"):
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
            else:
                data = [data]
        if not isinstance(data, list):
            return None

        for job in data:
            if not isinstance(job, dict) or job.get("id") is None:
                continue
            if job.get("type") in (None, SCHEDULE_TYPE_CH):
                return job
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

        await self._job_request(
            _SCHEDULE_UPDATE_STATUS,
            {"id": job["id"], "status": SCHEDULE_STATUS_ACTIVE, "execute": True},
        )


class ShouldUpdateConfigEntry(HomeAssistantError):
    """Error to reconfigure entry"""
