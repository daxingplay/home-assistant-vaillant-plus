"""Vaillant Plus client."""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from vaillant_plus_cn_api import (
    EVT_DEVICE_ATTR_UPDATE,
    GAS_STATISTICS_DAILY,
    JOB_STATUS_ACTIVE,
    JOB_TYPE_CH,
    Device,
    InvalidAuthError,
    RequestError,
    Token,
    VaillantApiClient,
    VaillantError,
    VaillantWebsocketClient,
)

from .faults import index_fault_codes
from .utils import get_aiohttp_session
from .const import DOMAIN, EVT_DEVICE_CONNECTED, EVT_DEVICE_UPDATED, EVT_TOKEN_UPDATED

_LOGGER = logging.getLogger(__name__)

# hass.data key for the per-account login state shared by config entries.
TOKEN_REFRESH = "vaillant_plus_token_refresh"
FAULT_CODES_CACHE = "fault_codes"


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
        self._sw_version: str | None = None
        self._token = token
        self._cloud_cache: dict[str, tuple[float, Any]] = {}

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
    def sw_version(self) -> str | None:
        """Return the device's Wi-Fi firmware version when known."""
        return self._sw_version

    @property
    def fault_codes(self) -> dict[str, dict[str, Any]]:
        """Return the cached cloud fault code lookup table."""
        return self._hass.data.get(DOMAIN, {}).get(FAULT_CODES_CACHE, {})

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
            token_new: Token | None = None
            if getattr(self._token, "refresh_token", ""):
                try:
                    token_new = await self._api_client.refresh_token(self._token)
                except InvalidAuthError:
                    _LOGGER.debug(
                        "Refresh token rejected, falling back to password login"
                    )
            if token_new is None:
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
        _LOGGER.debug("Sending control command: %s", attrs)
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

    async def _call_with_auth_retry(self, method: Callable[..., Any], *args: Any) -> Any:
        """Invoke an API client coroutine, refreshing the token once on InvalidAuthError."""
        token_in_use = self._token
        try:
            return await method(*args)
        except InvalidAuthError:
            await self._get_token(token_in_use)
            return await method(*args)

    async def async_ensure_fault_codes(self) -> dict[str, dict[str, Any]]:
        """Fetch and cache the cloud fault code lookup table once per HA session."""
        domain_data = self._hass.data.setdefault(DOMAIN, {})
        cached = domain_data.get(FAULT_CODES_CACHE)
        if cached:
            return cached

        try:
            raw = await self._call_with_auth_retry(
                self._api_client.get_all_fault_codes
            )
        except VaillantError as err:
            _LOGGER.debug("Failed to fetch cloud fault code table: %s", err)
            return {}

        indexed = index_fault_codes(raw)
        if indexed:
            domain_data[FAULT_CODES_CACHE] = indexed
        return indexed

    async def async_get_ota_info(self) -> dict[str, Any]:
        """Fetch Wi-Fi firmware version, latest version, and OTA status."""
        if self._device is None:
            return {}

        installed_version: str | None = None
        latest_version: str | None = None
        ota_status: int | None = None
        release_notes: str | None = None

        wifi_version_attempted = bool(self._device.mac)
        latest_version_attempted = bool(self._device.product_key)
        wifi_version_ok = False
        latest_version_ok = False
        ota_status_ok = False

        if wifi_version_attempted:
            try:
                wifi_data = await self._call_with_auth_retry(
                    self._api_client.get_wifi_version, self._device.mac
                )
                if isinstance(wifi_data, dict) and wifi_data.get("version"):
                    installed_version = str(wifi_data["version"])
                    self._sw_version = installed_version
                    wifi_version_ok = True
            except VaillantError as err:
                _LOGGER.debug("Failed to fetch Wi-Fi firmware version: %s", err)

        if latest_version_attempted:
            try:
                latest_data = await self._call_with_auth_retry(
                    self._api_client.get_latest_version,
                    self._device.product_key,
                    getattr(self._device, "sub_product_key", "") or "",
                )
                if isinstance(latest_data, dict) and latest_data.get("wifiSoftVersion"):
                    latest_version = str(latest_data["wifiSoftVersion"])
                    latest_version_ok = True
            except VaillantError as err:
                _LOGGER.debug("Failed to fetch latest firmware version: %s", err)

        try:
            status_data = await self._call_with_auth_retry(
                self._api_client.get_ota_status, self._device_id
            )
            if isinstance(status_data, dict):
                if status_data.get("status") is not None:
                    ota_status = status_data["status"]
                    ota_status_ok = True
                if status_data.get("softVersion"):
                    latest_version = str(status_data["softVersion"])
                if status_data.get("upgradeText"):
                    release_notes = str(status_data["upgradeText"])
        except VaillantError as err:
            _LOGGER.debug("Failed to fetch OTA status: %s", err)

        return {
            "installed_version": installed_version,
            "latest_version": latest_version,
            "ota_status": ota_status,
            "release_notes": release_notes,
            "wifi_version_ok": wifi_version_ok,
            "latest_version_ok": latest_version_ok,
            "ota_status_ok": ota_status_ok,
            "latest_check_complete": (
                ota_status_ok
                and (latest_version_ok or not latest_version_attempted)
            ),
        }

    async def async_notify_ota(self) -> bool:
        """Trigger an OTA firmware upgrade notification for this device."""
        try:
            await self._call_with_auth_retry(
                self._api_client.notify_ota, self._device_id
            )
            return True
        except VaillantError as err:
            _LOGGER.warning("Failed to trigger OTA upgrade: %s", err)
            return False

    def _get_cached(self, key: str, ttl_seconds: float) -> tuple[bool, Any]:
        """Return (True, value) if a cached cloud response is still fresh."""
        entry = self._cloud_cache.get(key)
        if entry is None:
            return False, None
        fetched_at, value = entry
        if time.monotonic() - fetched_at < ttl_seconds:
            return True, value
        return False, None

    def _set_cached(self, key: str, value: Any) -> Any:
        """Store a cloud response with the current monotonic timestamp."""
        self._cloud_cache[key] = (time.monotonic(), value)
        return value

    def clear_cloud_cache(self, prefix: str = "") -> None:
        """Invalidate cached cloud responses (optionally matching a key prefix)."""
        if not prefix:
            self._cloud_cache.clear()
            return
        for key in [k for k in self._cloud_cache if k.startswith(prefix)]:
            self._cloud_cache.pop(key, None)

    async def async_get_gas_statistics(
        self, period: str = GAS_STATISTICS_DAILY, *, cache_ttl: float = 1800.0
    ) -> dict[str, Any]:
        """Fetch official m³ gas consumption statistics for this device."""
        if self._device is None or not self._device.product_key:
            return {}
        cache_key = f"gas_stats:{period}"
        hit, cached = self._get_cached(cache_key, cache_ttl)
        if hit:
            return cached
        data = await self._call_with_auth_retry(
            self._api_client.get_gas_consumption_statistics,
            self._device.product_key,
            self._device_id,
            period,
        )
        return self._set_cached(cache_key, data if isinstance(data, dict) else {})

    async def async_get_job_list(
        self, job_type: str = JOB_TYPE_CH
    ) -> list[dict[str, Any]]:
        """Fetch cloud schedule jobs for this device."""
        if self._device is None or not self._device.mac:
            return []
        return await self._call_with_auth_retry(
            self._api_client.get_job_list,
            self._device.mac,
            job_type,
        )

    def _prepare_job_payload(self, job: dict[str, Any]) -> dict[str, Any]:
        """Validate and normalize the target device MAC on a schedule payload."""
        if self._device is None:
            raise HomeAssistantError("Device is not connected")
        device_mac = (self._device.mac or "").strip()
        if not device_mac:
            raise HomeAssistantError(
                "Device MAC is unavailable for schedule operation"
            )

        payload = dict(job)
        raw_mac = payload.get("mac")
        if raw_mac is None or (isinstance(raw_mac, str) and not raw_mac.strip()):
            payload["mac"] = device_mac
            return payload

        if not isinstance(raw_mac, str):
            raise HomeAssistantError(
                f"Schedule job MAC {raw_mac!r} does not match selected device MAC {device_mac!r}"
            )

        job_mac = raw_mac.strip()
        if job_mac.lower() != device_mac.lower():
            raise HomeAssistantError(
                f"Schedule job MAC {job_mac!r} does not match selected device MAC {device_mac!r}"
            )

        payload["mac"] = device_mac
        return payload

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
        self.clear_cloud_cache("next_schedule")

    async def async_add_job(self, job: dict[str, Any]) -> Any:
        """Create a cloud schedule job for this device."""
        payload = self._prepare_job_payload(job)
        result = await self._call_with_auth_retry(self._api_client.add_job, payload)
        if payload.get("type") == JOB_TYPE_CH:
            self.mark_heating_schedule_available()
        self.clear_cloud_cache("next_schedule")
        return result

    async def async_update_job(self, job: dict[str, Any]) -> None:
        """Update an existing cloud schedule job."""
        payload = self._prepare_job_payload(job)
        await self._call_with_auth_retry(self._api_client.update_job, payload)
        self.clear_cloud_cache("next_schedule")

    async def async_update_job_status(
        self,
        job_id: int | str,
        status: str = JOB_STATUS_ACTIVE,
        execute: bool = True,
    ) -> None:
        """Enable or suspend a cloud schedule job."""
        await self._call_with_auth_retry(
            self._api_client.update_job_status, job_id, status, execute
        )
        self.clear_cloud_cache("next_schedule")

    async def async_delete_job(self, job_id: int | str) -> None:
        """Delete a cloud schedule job by ID."""
        await self._call_with_auth_retry(self._api_client.delete_job, job_id)
        self._heating_schedule_available = None
        self.clear_cloud_cache("next_schedule")

    async def async_get_next_job_execute_time(
        self, *, cache_ttl: float = 900.0
    ) -> Any:
        """Fetch the next cloud schedule execution time for this device."""
        if self._device is None or not self._device.mac:
            return None
        hit, cached = self._get_cached("next_schedule", cache_ttl)
        if hit:
            return cached
        data = await self._call_with_auth_retry(
            self._api_client.get_next_job_execute_time, self._device.mac
        )
        return self._set_cached("next_schedule", data)

    async def async_get_unread_messages_info(
        self, *, cache_ttl: float = 900.0
    ) -> dict[str, Any]:
        """Fetch unread message count and recent message summaries."""
        hit, cached = self._get_cached("messages", cache_ttl)
        if hit:
            return cached

        count = await self._call_with_auth_retry(
            self._api_client.get_unread_message_count
        )
        records: list[dict[str, Any]] = []
        if count > 0:
            try:
                raw_records = await self._call_with_auth_retry(
                    self._api_client.get_message_list,
                    self._token.username,
                    1,
                    5,
                )
                for item in raw_records[:5]:
                    read_flag = item.get("readFlag")
                    if read_flag is None:
                        read_flag = item.get("isRead")
                    records.append(
                        {
                            "id": item.get("id"),
                            "title": item.get("title") or item.get("msgTitle"),
                            "type": item.get("type") or item.get("msgType"),
                            "create_time": item.get("createTime") or item.get("ctime"),
                            "read": read_flag,
                        }
                    )
            except VaillantError as err:
                _LOGGER.debug("Failed to fetch recent messages: %s", err)

        return self._set_cached("messages", {"count": count, "messages": records})

    async def async_check_ebus(self) -> Any:
        """Trigger a cloud eBUS communication diagnostic check for this gateway."""
        if self._device is None or not self._device.product_key or not self._device.mac:
            raise HomeAssistantError("Device metadata is unavailable for eBUS check")
        return await self._call_with_auth_retry(
            self._api_client.check_ebus,
            self._device.product_key,
            self._device.mac,
        )

    async def async_get_outdoor_weather(
        self, *, cache_ttl: float = 900.0
    ) -> dict[str, float | None]:
        """Fetch cloud outdoor temperature, humidity, and PM2.5 for the home location."""
        location_id = getattr(self._device, "location_id", "") if self._device else ""
        if not location_id:
            return {}
        hit, cached = self._get_cached("outdoor_weather", cache_ttl)
        if hit:
            return cached

        result: dict[str, float | None] = {
            "temperature": None,
            "humidity": None,
            "pm25": None,
        }
        try:
            tmp_data = await self._call_with_auth_retry(
                self._api_client.get_outdoor_temperature, location_id
            )
            if isinstance(tmp_data, dict):
                result["temperature"] = _to_float(tmp_data.get("temp"))
                result["humidity"] = _to_float(tmp_data.get("humidity"))
        except VaillantError as err:
            _LOGGER.debug("Failed to fetch cloud outdoor temperature: %s", err)

        try:
            air_data = await self._call_with_auth_retry(
                self._api_client.get_outdoor_air_quality, location_id
            )
            if isinstance(air_data, dict):
                raw_pm25 = air_data.get("pm2p5")
                if raw_pm25 is None:
                    raw_pm25 = air_data.get("pm25")
                result["pm25"] = _to_float(raw_pm25)
            else:
                result["pm25"] = _to_float(air_data)
        except VaillantError as err:
            _LOGGER.debug("Failed to fetch cloud outdoor air quality: %s", err)

        return self._set_cached("outdoor_weather", result)

    async def async_update_device_alias(self, alias: str) -> None:
        """Update the user-visible device alias in the Vaillant cloud."""
        if self._device is None or not self._device.product_key or not self._device.mac:
            raise HomeAssistantError("Device metadata is unavailable for alias update")
        await self._call_with_auth_retry(
            self._api_client.update_device_alias,
            self._device.product_key,
            self._device.mac,
            alias,
        )
        self._device.dev_alias = alias


def _to_float(value: Any) -> float | None:
    """Convert a numeric cloud field to float, ignoring booleans and invalid values."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class ShouldUpdateConfigEntry(HomeAssistantError):
    """Error to reconfigure entry"""
