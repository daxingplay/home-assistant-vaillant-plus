"""Which product family a bound device belongs to.

The cloud sells two things this integration talks to, and they are different
shapes rather than different attribute sets:

* the **vSMART** (威精灵) room thermostat, which controls a room temperature;
* the **familyCONNECT WiFi gateway** (智能网关), which sits at the boiler and
  controls the central heating flow temperature instead.

The type is resolved once, from the device list, rather than inferred from
which attributes happen to arrive in a websocket frame. Attribute sniffing
reads as a heuristic buried in the entity code and silently changes behaviour
if the cloud starts or stops reporting an attribute; the device list answers
the question directly.
"""
from __future__ import annotations

import logging
from enum import Enum
from typing import Any

_LOGGER = logging.getLogger(__name__)

# `verboseName` for a gateway. This is the explicit signal and is checked
# first: `platform` alone does not separate the families (see below).
_GATEWAY_VERBOSE_NAME = "WiFiGateway"

# Explicit sub-product / product keys for additional Vaillant China device
# families. Checked before `_GATEWAY_VERBOSE_NAME` / `platform` because
# gateway-fronted appliances (e.g. GWH-gateway) share `WiFiGateway` and
# `platform == 1` with central-heating boiler gateways.
_SUBPK_GWH = "f47c51c89915d1288e4b1d1c3b705512"
_SUBPK_HEAT_PUMP = "7dcc4b2c43369c9f7066248a7edc60e1"
_SUBPK_RECOVAIR = frozenset(
    {
        "rfNwSDhHC1vzCWGMVkQM4kM10l5Lv2Fw",
        "WkGTr4duBCd7jivu59gOUFdFsQXO6jmy",
    }
)
_PK_TURBOMAG = frozenset(
    {
        "4ded9ed2d02c43a4a99ce2c41e18bc86",
        "7b2a3767347c438b994765fefd4e2632",
    }
)
_PK_ELOCIRC = "cc381b83261c44e3871116dd33ee1850"
_PK_RECOVAIR = "95ed77cec87d4145bad5fa17c7079e92"

# Observed values of the `platform` field, which is a family flag rather than
# a per-SKU identifier: a vSMART (productId 75) reports 0, and a gateway
# (productId 81) usually reports 1. It is not exclusive, though: a
# familyCONNECT VC 100p CN has been seen reporting 0 (#81), so 0 only means
# vSMART once the verbose name has ruled out a gateway.
_PLATFORM_VSMART = 0
_PLATFORM_GATEWAY = 1


class VaillantDeviceType(Enum):
    """The product family of a bound device."""

    VSMART = "vsmart"
    GATEWAY = "gateway"
    GWH = "gwh"
    ELOCIRC = "elocirc"
    RECOVAIR = "recovair"
    HEAT_PUMP = "heat_pump"


def resolve_device_type(device: Any) -> VaillantDeviceType:
    """Return the product family of ``device``.

    Resolves to GATEWAY, GWH, ELOCIRC, RECOVAIR, or HEAT_PUMP only on positive
    evidence. Anything unrecognised is treated as a vSMART, which is what every
    installation did before other families were supported, so an unknown device
    can never change the behaviour of a working setup - it can only fail to
    gain the new one.

    An unrecognised device is logged with its full identity, so the first
    report of a misresolved device is a one line fix rather than another wait
    for hardware.
    """
    sub_product_key = getattr(device, "sub_product_key", None)
    product_key = getattr(device, "product_key", None)

    if sub_product_key == _SUBPK_GWH or product_key in _PK_TURBOMAG:
        return VaillantDeviceType.GWH

    if product_key == _PK_ELOCIRC:
        return VaillantDeviceType.ELOCIRC

    if product_key == _PK_RECOVAIR or sub_product_key in _SUBPK_RECOVAIR:
        return VaillantDeviceType.RECOVAIR

    if sub_product_key == _SUBPK_HEAT_PUMP:
        return VaillantDeviceType.HEAT_PUMP

    platform = getattr(device, "platform", None)

    # The verbose name names the family outright, so it wins over `platform`,
    # which some gateways report as 0 like a vSMART (#81). `platform` 1 still
    # identifies a gateway on its own, for a response without a verbose name.
    if (
        getattr(device, "product_verbose_name", None) == _GATEWAY_VERBOSE_NAME
        or platform == _PLATFORM_GATEWAY
    ):
        return VaillantDeviceType.GATEWAY

    if platform == _PLATFORM_VSMART:
        return VaillantDeviceType.VSMART

    _LOGGER.warning(
        "Unrecognised Vaillant product family, treating it as a vSMART"
        " thermostat. If this device is a gateway and its central heating"
        " controls are missing, please report these values:"
        " platform=%r product_id=%r product_key=%r verbose_name=%r"
        " product_name=%r",
        platform,
        getattr(device, "product_id", None),
        getattr(device, "product_key", None),
        getattr(device, "product_verbose_name", None),
        getattr(device, "product_name", None),
    )
    return VaillantDeviceType.VSMART
