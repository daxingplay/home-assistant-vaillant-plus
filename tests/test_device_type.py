"""Resolving the product family from the device list.

The type must be decided from the device list rather than from whichever
attributes happen to arrive over the websocket, and an unrecognised device
must never lose behaviour an existing installation already had.
"""
from __future__ import annotations

import logging

from vaillant_plus_cn_api import Device

from custom_components.vaillant_plus.device import (
    VaillantDeviceType,
    resolve_device_type,
)


def _device(**overrides) -> Device:
    """Build a Device with the fields the resolver looks at."""
    fields = dict(
        id="1",
        mac="mac",
        product_key="pk",
        product_id=75,
        product_name="威精灵",
        product_verbose_name="威能温控器",
        is_online=True,
        is_manager=True,
        group_id=1,
        sno="sno",
        create_time="2000-01-01 00:00:00",
    )
    fields.update(overrides)
    return Device(**fields)


def test_vsmart_resolves_from_platform_zero():
    """A vSMART reports platform 0."""
    assert resolve_device_type(_device(platform=0)) is VaillantDeviceType.VSMART


def test_gateway_resolves_from_platform_one():
    """A gateway reports platform 1, productId 81."""
    device = _device(
        platform=1,
        product_id=81,
        product_name="智能网关",
        product_verbose_name="WiFiGateway",
    )
    assert resolve_device_type(device) is VaillantDeviceType.GATEWAY


def test_gateway_reporting_platform_zero_resolves_as_gateway():
    """Regression for #81: a familyCONNECT VC 100p CN reporting platform 0.

    Metadata as returned for the reporter's account. `platform` 0 is not
    exclusive to vSMART, so the explicit verbose name has to win.
    """
    device = _device(
        platform=0,
        product_id=81,
        product_name="familyCONNECT",
        product_verbose_name="WiFiGateway",
    )
    assert resolve_device_type(device) is VaillantDeviceType.GATEWAY


def test_gateway_resolves_from_platform_one_without_verbose_name():
    """`platform` 1 alone still identifies a gateway."""
    device = _device(platform=1, product_id=81, product_verbose_name=None)
    assert resolve_device_type(device) is VaillantDeviceType.GATEWAY


def test_gateway_resolves_from_verbose_name_without_platform():
    """Fallback for a response that omits platform entirely."""
    device = _device(product_id=81, product_verbose_name="WiFiGateway")
    assert device.platform is None
    assert resolve_device_type(device) is VaillantDeviceType.GATEWAY


def test_unknown_family_falls_back_to_vsmart(caplog):
    """An unrecognised device keeps the behaviour every install had before.

    Resolving it as a gateway instead would take the room controls away from
    a working thermostat; resolving it as a vSMART can only fail to add the
    new behaviour, never remove the old one.
    """
    device = _device(platform=7, product_id=999, product_verbose_name="Something")

    with caplog.at_level(logging.WARNING):
        assert resolve_device_type(device) is VaillantDeviceType.VSMART

    # The report has to be actionable without a second round of questions.
    assert "platform=7" in caplog.text
    assert "product_id=999" in caplog.text


def test_missing_fields_do_not_raise():
    """A Device from an older api library has none of these fields."""

    class _OldDevice:
        id = "1"

    assert resolve_device_type(_OldDevice()) is VaillantDeviceType.VSMART


def test_gwh_gateway_resolves_as_gwh_over_gateway():
    """A GWH-gateway shares WiFiGateway / platform=1 but its subProductKey wins."""
    device = _device(
        platform=1,
        product_key="dab9eda3bec64b9b8a76508b2f5a3e3a",
        sub_product_key="f47c51c89915d1288e4b1d1c3b705512",
        product_verbose_name="WiFiGateway",
    )
    assert resolve_device_type(device) is VaillantDeviceType.GWH


def test_turbomag_resolves_as_gwh():
    """turboMAG standalone gas water heaters resolve as GWH."""
    for product_key in (
        "4ded9ed2d02c43a4a99ce2c41e18bc86",
        "7b2a3767347c438b994765fefd4e2632",
    ):
        assert resolve_device_type(_device(product_key=product_key)) is VaillantDeviceType.GWH


def test_elocirc_resolves_as_elocirc():
    """eloCIRC circulation pump resolves as ELOCIRC."""
    device = _device(
        product_key="cc381b83261c44e3871116dd33ee1850",
        product_verbose_name="eloCIRC",
    )
    assert resolve_device_type(device) is VaillantDeviceType.ELOCIRC


def test_recovair_resolves_from_product_key_and_sub_product_keys():
    """recoVAIR resolves from its standalone productKey and gateway subProductKeys."""
    assert (
        resolve_device_type(
            _device(product_key="95ed77cec87d4145bad5fa17c7079e92")
        )
        is VaillantDeviceType.RECOVAIR
    )
    for sub_pk in (
        "rfNwSDhHC1vzCWGMVkQM4kM10l5Lv2Fw",
        "WkGTr4duBCd7jivu59gOUFdFsQXO6jmy",
    ):
        device = _device(
            platform=1,
            product_verbose_name="WiFiGateway",
            sub_product_key=sub_pk,
        )
        assert resolve_device_type(device) is VaillantDeviceType.RECOVAIR


def test_heat_pump_resolves_as_heat_pump_over_gateway():
    """Heat pump subProductKey wins over WiFiGateway / platform=1."""
    device = _device(
        platform=1,
        product_verbose_name="WiFiGateway",
        sub_product_key="7dcc4b2c43369c9f7066248a7edc60e1",
    )
    assert resolve_device_type(device) is VaillantDeviceType.HEAT_PUMP
