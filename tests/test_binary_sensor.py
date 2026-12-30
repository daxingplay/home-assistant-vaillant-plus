"""Test vaillant-plus binary_sensor."""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.helpers.entity import EntityCategory

from custom_components.vaillant_plus.binary_sensor import (
    VaillantBinarySensorDescription,
    VaillantBinarySensorEntity,
)


async def test_binary_sensor_heating_enabled(device_api_client):
    """Test binary sensor."""
    binary_sensor = VaillantBinarySensorEntity(
        device_api_client,
        VaillantBinarySensorDescription(
            key="Heating_Enable",
            name="Heating",
            device_class=BinarySensorDeviceClass.RUNNING,
            entity_category=EntityCategory.DIAGNOSTIC,
            on_state=1,
        ),
    )

    assert binary_sensor.unique_id == "1_Heating_Enable"

    binary_sensor.update_from_latest_data({"Heating_Enable": 1})
    assert binary_sensor.is_on is True

    binary_sensor.update_from_latest_data({"Heating_Enable": 0})
    assert binary_sensor.is_on is False


async def test_binary_sensor_rf_status(device_api_client):
    """Test binary sensor."""
    binary_sensor = VaillantBinarySensorEntity(
        device_api_client,
        VaillantBinarySensorDescription(
            key="RF_Status",
            name="EBus Status",
            device_class=BinarySensorDeviceClass.CONNECTIVITY,
            entity_category=EntityCategory.DIAGNOSTIC,
            on_state=3,
        ),
    )

    assert binary_sensor.unique_id == "1_RF_Status"

    binary_sensor.update_from_latest_data({"RF_Status": 3})
    assert binary_sensor.is_on is True

    binary_sensor.update_from_latest_data({"RF_Status": 4})
    assert binary_sensor.is_on is False

    binary_sensor.update_from_latest_data({"RF_Status": 0})
    assert binary_sensor.is_on is False


async def test_binary_sensor_boiler_info3_bit0(device_api_client):
    """Test binary sensor."""
    binary_sensor = VaillantBinarySensorEntity(
        device_api_client,
        VaillantBinarySensorDescription(
            key="Boiler_info3_bit0",
            name="Boiler heating demand",
            device_class=BinarySensorDeviceClass.RUNNING,
            entity_category=EntityCategory.DIAGNOSTIC,
            on_state=True,
        ),
    )

    assert binary_sensor.unique_id == "1_Boiler_info3_bit0"

    binary_sensor.update_from_latest_data({"Boiler_info3_bit0": "10"})
    assert binary_sensor.is_on is True

    binary_sensor.update_from_latest_data({"Boiler_info3_bit0": "00"})
    assert binary_sensor.is_on is False

    binary_sensor.update_from_latest_data({"Boiler_info3_bit0": "000"})
    assert binary_sensor.is_on is False


async def test_binary_sensor_boiler_info5_bit4(device_api_client):
    """Test binary sensor."""
    binary_sensor = VaillantBinarySensorEntity(
        device_api_client,
        VaillantBinarySensorDescription(
            key="Boiler_info5_bit4",
            name="Boiler need refill water",
            device_class=BinarySensorDeviceClass.PROBLEM,
            entity_category=EntityCategory.DIAGNOSTIC,
            on_state=True,
        ),
    )

    assert binary_sensor.unique_id == "1_Boiler_info5_bit4"

    binary_sensor.update_from_latest_data({"Boiler_info5_bit4": "10"})
    assert binary_sensor.is_on is True

    binary_sensor.update_from_latest_data({"Boiler_info5_bit4": "00"})
    assert binary_sensor.is_on is False

    binary_sensor.update_from_latest_data({"Boiler_info5_bit4": "000"})
    assert binary_sensor.is_on is False


async def test_ngb_binary_sensors_discovery_and_state(hass, device_api_client):
    """NGB diagnostic binary sensors are discovered when reported and track 1/0."""
    from homeassistant.helpers.dispatcher import async_dispatcher_send
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    from custom_components.vaillant_plus.binary_sensor import async_setup_entry
    from custom_components.vaillant_plus.const import (
        API_CLIENT,
        DISPATCHERS,
        DOMAIN,
        EVT_DEVICE_CONNECTED,
    )

    entry = MockConfigEntry(domain=DOMAIN, data={"did": "1"}, entry_id="1")
    entry.add_to_hass(hass)
    hass.data.setdefault(DOMAIN, {API_CLIENT: {}, DISPATCHERS: {}})
    hass.data[DOMAIN][API_CLIENT][entry.entry_id] = device_api_client
    hass.data[DOMAIN][DISPATCHERS]["1"] = []

    added = []
    await async_setup_entry(hass, entry, added.extend)

    ngb_keys = [
        "ngb:legionella_func_enable",
        "ngb:legionella_func_active",
        "ngb:ZCW_enable",
        "ngb:CH_timing_active",
        "ngb:DHW_timing_active",
        "ngb:ZCW_timing_active",
    ]
    attrs = {key: 1 for key in ngb_keys}
    device_api_client._device_attrs = dict(attrs)
    async_dispatcher_send(hass, EVT_DEVICE_CONNECTED.format("1"), dict(attrs))
    await hass.async_block_till_done()

    assert [entity.entity_description.key for entity in added] == ngb_keys
    for entity in added:
        key = entity.entity_description.key
        entity.update_from_latest_data({key: 1})
        assert entity.is_on is True
        assert entity.available is True

        entity.update_from_latest_data({key: 0})
        assert entity.is_on is False

        entity.update_from_latest_data({key: None})
        assert entity.available is False
