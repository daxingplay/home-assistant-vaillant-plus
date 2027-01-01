"""Tests for vaillant-plus client."""
import pytest
import logging
import asyncio
from vaillant_plus_cn_api import Token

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


@pytest.mark.asyncio
async def test_client_control_device_logs_command(
    hass, bypass_control_device, bypass_login, caplog
):
    """Outbound control commands are logged at DEBUG without leaking the device ID."""
    client = VaillantClient(
        hass=hass, token=Token("a1", "u1", "p1"), device_id="secret-did-123"
    )

    caplog.clear()
    with caplog.at_level(logging.DEBUG, logger="custom_components.vaillant_plus.client"):
        ret = await client.control_device({"WarmStar_Tank_Loading_Enable": 0})

    assert ret is True
    assert any(
        "Sending control command: {'WarmStar_Tank_Loading_Enable': 0}" in r.message
        for r in caplog.records
    )
    assert all("secret-did-123" not in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_client_request_error_400_and_429_do_not_trigger_auth_retry(
    hass, device_api_client
):
    """HTTP 400/429 RequestError surfaces directly without refreshing tokens or retrying."""
    from unittest.mock import AsyncMock
    from vaillant_plus_cn_api import RequestError

    device_api_client._api_client.refresh_token = AsyncMock()
    device_api_client._api_client.login = AsyncMock()

    rate_limit_err = RequestError("429 Too Many Requests (Retry-After: 30)")
    device_api_client._api_client.get_unread_message_count = AsyncMock(
        side_effect=rate_limit_err
    )
    with pytest.raises(RequestError, match="429"):
        await device_api_client.async_get_unread_messages_info()
    assert device_api_client._api_client.get_unread_message_count.await_count == 1
    device_api_client._api_client.refresh_token.assert_not_awaited()
    device_api_client._api_client.login.assert_not_awaited()

    validation_err = RequestError("400 Bad Request")
    device_api_client._api_client.control_device = AsyncMock(
        side_effect=validation_err
    )
    with pytest.raises(RequestError, match="400"):
        await device_api_client.control_device({"Heating_Enable": 1})
    assert device_api_client._api_client.control_device.await_count == 1
    device_api_client._api_client.refresh_token.assert_not_awaited()
    device_api_client._api_client.login.assert_not_awaited()
