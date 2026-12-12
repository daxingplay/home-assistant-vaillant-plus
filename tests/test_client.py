"""Tests for vaillant-plus client."""
from unittest.mock import AsyncMock

import pytest
import logging
import asyncio
from homeassistant.exceptions import HomeAssistantError
from vaillant_plus_cn_api import InvalidAuthError, RequestError, Token

from custom_components.vaillant_plus.client import (
    # ShouldUpdateConfigEntry,
    VaillantClient,
)

# from .const import CONF_HOST, CONF_HOST_API, MOCK_PASSWORD, MOCK_USERNAME


# @pytest.mark.asyncio
# async def test_client(hass, aioclient_mock, caplog):
#     """Test API calls."""

#     # To test the api submodule, we first create an instance of our API client
#     client = VaillantApiHub(hass=hass)

#     # Use aioclient_mock which is provided by `pytest_homeassistant_custom_components`
#     # to mock responses to aiohttp requests.
#     aioclient_mock.post(
#         f"{CONF_HOST}/app/user/login",
#         json={"code": "200", "data": {"token": "1", "uid": "2"}},
#     )
#     token = await client.login(MOCK_USERNAME, MOCK_PASSWORD)
#     assert token.username == MOCK_USERNAME
#     assert token.password == MOCK_PASSWORD
#     assert token.token == "1"
#     assert token.uid == "2"

#     # We do the same for `async_set_title`. Note the difference in the mock call
#     # between the previous step and this one. We use `patch` here instead of `get`
#     # because we know that `async_set_title` calls `api_wrapper` with `patch` as the
#     # first parameter
#     aioclient_mock.get(
#         f"{CONF_HOST_API}/app/bindings",
#         json={
#             "devices": [
#                 {
#                     "remark": "",
#                     "protoc": 3,
#                     "wss_port": 8,
#                     "ws_port": 9,
#                     "did": "1",
#                     "port_s": 10,
#                     "is_disabled": False,
#                     "wifi_soft_version": "wsv1",
#                     "product_key": "abcdefg",
#                     "port": 11,
#                     "mac": "12345678abcd",
#                     "role": "owner",
#                     "dev_alias": "",
#                     "is_sandbox": True,
#                     "is_online": True,
#                     "host": "test_host",
#                     "type": "normal",
#                     "product_name": "vSmartPro",
#                 }
#             ]
#         },
#     )
#     device_list = await client.get_device_list("test")
#     assert device_list is not None
#     assert len(device_list) == 1

#     aioclient_mock.get(
#         f"{CONF_HOST}/app/device/sn/status",
#         json={
#             "code": "200",
#             "data": {
#                 "gizDid": "1",
#                 "mac": "12345678abcd",
#                 "model": "model_test",
#                 "serialNumber": "2",
#                 "sno": "3",
#                 "status": 1,
#             },
#             "display": None,
#             "message": "本次请求成功!",
#         },
#     )
#     device_info = await client.get_device_info("test", "12345678abcd")
#     assert device_info == {
#         "sno": "3",
#         "mac": "12345678abcd",
#         "device_id": "1",
#         "serial_number": "2",
#         "model": "model_test",
#         "status_code": 1,
#     }

#     device = await client.get_device(token, "1")
#     assert device.id == "1"

#     with pytest.raises(ShouldUpdateConfigEntry):
#         await client.get_device(token, "2")


@pytest.mark.asyncio
async def test_client_control_device_invalid_auth(
    hass, invalid_auth_on_control_device, bypass_login, caplog
):
    """Test API calls."""

    client = VaillantClient(hass=hass, token=Token("a1", "u1", "p1"), device_id="1")

    caplog.clear()
    caplog.set_level(logging.WARNING)
    ret = await client.control_device({"Test_Attr": "1"})

    messages = [
        x.message for x in caplog.records if x.message.startswith("Control device failed")
    ]

    assert ret is False
    assert len(messages) == 3

@pytest.mark.asyncio
async def test_client_control_device(
    hass, bypass_control_device, bypass_login, caplog
):
    """Test API calls."""

    client = VaillantClient(hass=hass, token=Token("a1", "u1", "p1"), device_id="1")

    caplog.clear()
    caplog.set_level(logging.WARNING)
    ret = await client.control_device({"Test_Attr": "1"})

    messages = [
        x.message for x in caplog.records if x.message.startswith("Control device failed")
    ]

    assert ret is True
    assert len(messages) == 0

@pytest.mark.asyncio
async def test_client_close_with_sleep(
    hass, bypass_control_device, bypass_login, caplog
):
    """Test API calls."""

    client = VaillantClient(hass=hass, token=Token("a1", "u1", "p1"), device_id="1")

    client._sleep_task = asyncio.create_task(asyncio.sleep(10))
    await client.close()

    assert client._sleep_task.cancelled

# # In order to get 100% coverage, we need to test `api_wrapper` to test the code
# # that isn't already called by `async_get_data` and `async_set_title`. Because the
# # only logic that lives inside `api_wrapper` that is not being handled by a third
# # party library (aiohttp) is the exception handling, we also want to simulate
# # raising the exceptions to ensure that the function handles them as expected.
# # The caplog fixture allows access to log messages in tests. This is particularly
# # useful during exception handling testing since often the only action as part of
# # exception handling is a logging statement
# # caplog.clear()
# # aioclient_mock.put(
# #     "https://jsonplaceholder.typicode.com/posts/1", exc=asyncio.TimeoutError
# # )
# # assert (
# #     await api.api_wrapper("put", "https://jsonplaceholder.typicode.com/posts/1")
# #     is None
# # )
# # assert (
# #     len(caplog.record_tuples) == 1
# #     and "Timeout error fetching information from" in caplog.record_tuples[0][2]
# # )

# # caplog.clear()
# # aioclient_mock.post(
# #     "https://jsonplaceholder.typicode.com/posts/1", exc=aiohttp.ClientError
# # )
# # assert (
# #     await api.api_wrapper("post", "https://jsonplaceholder.typicode.com/posts/1")
# #     is None
# # )
# # assert (
# #     len(caplog.record_tuples) == 1
# #     and "Error fetching information from" in caplog.record_tuples[0][2]
# # )

# # caplog.clear()
# # aioclient_mock.post("https://jsonplaceholder.typicode.com/posts/2", exc=Exception)
# # assert (
# #     await api.api_wrapper("post", "https://jsonplaceholder.typicode.com/posts/2")
# #     is None
# # )
# # assert (
# #     len(caplog.record_tuples) == 1
# #     and "Something really wrong happened!" in caplog.record_tuples[0][2]
# # )

# # caplog.clear()
# # aioclient_mock.post("https://jsonplaceholder.typicode.com/posts/3", exc=TypeError)
# # assert (
# #     await api.api_wrapper("post", "https://jsonplaceholder.typicode.com/posts/3")
# #     is None
# # )
# # assert (
# #     len(caplog.record_tuples) == 1
# #     and "Error parsing information from" in caplog.record_tuples[0][2]
# # )


async def test_client_reuses_the_stored_token(hass, device_api_client):
    """The stored token must be applied before the first request, see issue #29."""
    device_api_client._api_client.update_token.assert_called_once()
    token = device_api_client._api_client.update_token.call_args[0][0]
    assert token.access_token == device_api_client._token.access_token
    device_api_client._api_client.login.assert_not_called()


@pytest.mark.parametrize(
    ("jobs", "expected_id"),
    [
        ([{"id": 42, "type": "CH", "status": "Suspend"}], 42),
        ([{"id": 99, "type": "DHW"}, {"id": 42, "type": "CH"}], 42),
        ([{"id": 10, "status": "Suspend"}, {"id": 42, "type": "CH"}], 42),
        ([{"id": 42, "status": "Suspend"}], None),
        ([{"id": 99, "type": "DHW"}], None),
        ([], None),
    ],
)
async def test_client_get_heating_schedule(hass, device_api_client, jobs, expected_id):
    """get_heating_schedule picks the CH job from get_job_list (#84)."""
    device_api_client._api_client.get_job_list = AsyncMock(return_value=jobs)

    job = await device_api_client.get_heating_schedule()

    device_api_client._api_client.get_job_list.assert_awaited_once_with(
        device_api_client.device.mac, job_type="CH"
    )
    if expected_id is None:
        assert job is None
    else:
        assert job["id"] == expected_id


async def test_client_get_heating_schedule_without_device_mac(hass, device_api_client):
    """Without a device MAC there is nothing to query."""
    device_api_client._device = None
    device_api_client._api_client.get_job_list = AsyncMock()

    assert await device_api_client.get_heating_schedule() is None
    device_api_client._api_client.get_job_list.assert_not_called()


async def test_client_activate_heating_schedule(hass, device_api_client):
    """Activating the schedule looks up the job id and calls update_job_status (#84)."""
    device_api_client._api_client.get_job_list = AsyncMock(
        return_value=[{"id": 12345, "type": "CH", "status": "Suspend"}]
    )
    device_api_client._api_client.update_job_status = AsyncMock()

    await device_api_client.activate_heating_schedule()

    device_api_client._api_client.get_job_list.assert_awaited_once_with(
        device_api_client.device.mac, job_type="CH"
    )
    device_api_client._api_client.update_job_status.assert_awaited_once_with(
        12345, status="Active", execute=True
    )


async def test_client_activate_heating_schedule_without_job_raises(
    hass, device_api_client
):
    """Activating when no schedule exists in the app fails clearly."""
    device_api_client._api_client.get_job_list = AsyncMock(return_value=[])
    device_api_client._api_client.update_job_status = AsyncMock()

    with pytest.raises(HomeAssistantError, match="No central heating schedule"):
        await device_api_client.activate_heating_schedule()

    device_api_client._api_client.update_job_status.assert_not_called()


async def test_client_schedule_retries_after_token_refresh(hass, device_api_client):
    """An expired token is refreshed and the schedule call retried."""
    new_token = Token("a1", "u1", "p1", "fresh_token", "uid1")
    device_api_client._api_client.login = AsyncMock(return_value=new_token)
    device_api_client._api_client.get_job_list = AsyncMock(
        side_effect=[
            InvalidAuthError,
            [{"id": 7, "type": "CH", "status": "Suspend"}],
        ]
    )
    device_api_client._api_client.update_job_status = AsyncMock()

    await device_api_client.activate_heating_schedule()

    device_api_client._api_client.login.assert_awaited_once()
    assert device_api_client._api_client.get_job_list.await_count == 2
    device_api_client._api_client.update_job_status.assert_awaited_once_with(
        7, status="Active", execute=True
    )


async def test_client_schedule_exhausted_auth_raises(hass, device_api_client):
    """Repeated auth rejections raise HomeAssistantError instead of looping."""
    device_api_client._api_client.login = AsyncMock(
        return_value=Token("a1", "u1", "p1", "still_bad", "uid1")
    )
    device_api_client._api_client.get_job_list = AsyncMock(side_effect=InvalidAuthError)

    with pytest.raises(HomeAssistantError, match="rejected the login"):
        await device_api_client.get_heating_schedule()

    assert device_api_client._api_client.get_job_list.await_count == 3


async def test_client_schedule_request_error_raises_home_assistant_error(
    hass, device_api_client
):
    """API errors from vaillant-plus-cn-api surface as HomeAssistantError."""
    device_api_client._api_client.get_job_list = AsyncMock(
        side_effect=RequestError("boom")
    )

    with pytest.raises(HomeAssistantError, match="boom"):
        await device_api_client.get_heating_schedule()


async def test_client_schedule_login_failure_raises_home_assistant_error(
    hass, device_api_client
):
    """A login that fails during the retry surfaces as HomeAssistantError."""
    from vaillant_plus_cn_api import InvalidCredentialsError

    device_api_client._api_client.login = AsyncMock(
        side_effect=InvalidCredentialsError
    )
    device_api_client._api_client.get_job_list = AsyncMock(side_effect=InvalidAuthError)

    with pytest.raises(HomeAssistantError, match="Could not log in"):
        await device_api_client.get_heating_schedule()

    assert device_api_client._api_client.get_job_list.await_count == 1


async def test_client_schedule_timeout_raises_home_assistant_error(
    hass, device_api_client
):
    """A timeout, which the API library does not wrap, surfaces as HomeAssistantError."""
    device_api_client._api_client.get_job_list = AsyncMock(
        side_effect=asyncio.TimeoutError
    )

    with pytest.raises(HomeAssistantError, match="did not answer"):
        await device_api_client.get_heating_schedule()


@pytest.mark.parametrize(
    ("jobs", "expected"),
    [
        ([{"id": 7, "type": "CH"}], True),
        ([{"id": 9, "type": "DHW"}], False),
    ],
)
async def test_client_get_heating_schedule_records_availability(
    hass, device_api_client, jobs, expected
):
    """A successful lookup records whether a schedule exists."""
    assert device_api_client.heating_schedule_available is None
    device_api_client._api_client.get_job_list = AsyncMock(return_value=jobs)

    await device_api_client.get_heating_schedule()

    assert device_api_client.heating_schedule_available is expected
