"""Vaillant sensors."""
from __future__ import annotations

from datetime import timedelta
import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
    CONCENTRATION_PARTS_PER_MILLION,
    PERCENTAGE,
    EntityCategory,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    UnitOfEnergy,
    UnitOfPressure,
    UnitOfTemperature,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from vaillant_plus_cn_api import (
    GAS_STATISTICS_DAILY,
    GAS_STATISTICS_MONTHLY,
    VaillantError,
)

from .client import VaillantClient
from .const import CONF_DID, DOMAIN, API_CLIENT
from .device import VaillantDeviceType, resolve_device_type
from .discovery import async_register_discovery
from .entity import VaillantEntity
from .faults import FAULT_LIST_KEYS, is_active_fault_code, lookup_fault_info
from .utils import decode_gas_consumption, valid_temperature

_LOGGER = logging.getLogger(__name__)

# Polling cadence for cloud-fetched sensors (gas statistics, schedule, messages, weather).
# Websocket sensors keep should_poll = False and are unaffected.
SCAN_INTERVAL = timedelta(minutes=30)


SENSOR_DESCRIPTIONS = (
    SensorEntityDescription(
        key="Room_Temperature_Setpoint_Comfort",
        name="Room temperature setpoint of comfort mode",
        translation_key="room_temperature_setpoint_comfort",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Room_Temperature_Setpoint_ECO",
        name="Room temperature setpoint of ECO mode",
        translation_key="room_temperature_setpoint_eco",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Outdoor_Temperature",
        name="Outdoor temperature",
        translation_key="outdoor_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="indoor_temperature",
        name="Indoor temperature",
        translation_key="indoor_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Room_Temperature",
        name="Room temperature",
        translation_key="room_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="DHW_setpoint",
        name="Domestic hot water setpoint",
        translation_key="dhw_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="DHW_readSetPoint",
        name="Domestic hot water read setpoint",
        translation_key="dhw_read_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Lower_Limitation_of_CH_Setpoint",
        name="Lower limitation of central heating setpoint",
        translation_key="lower_limitation_of_ch_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Upper_Limitation_of_CH_Setpoint",
        name="Upper limitation of central heating setpoint",
        translation_key="upper_limitation_of_ch_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Lower_Limitation_of_DHW_Setpoint",
        name="Lower limitation of domestic hot water",
        translation_key="lower_limitation_of_dhw_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Upper_Limitation_of_DHW_Setpoint",
        name="Upper limitation of domestic hot water",
        translation_key="upper_limitation_of_dhw_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Current_DHW_Setpoint",
        name="Current domestic hot water setpoint",
        translation_key="current_dhw_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Flow_Temperature_Setpoint",
        name="Flow temperature setpoint",
        translation_key="flow_temperature_setpoint",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Flow_temperature",
        name="Flow temperature",
        translation_key="flow_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="return_temperature",
        name="Return flow temperature",
        translation_key="return_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Tank_temperature",
        name="Water tank temperature",
        translation_key="tank_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="gas_ch_consumption_today",
        name="Central heating gas consumption today",
        translation_key="gas_ch_consumption_today",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="gas_ch_consumption_yesterday",
        name="Central heating gas consumption yesterday",
        translation_key="gas_ch_consumption_yesterday",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="gas_ch_consumption_monthly",
        name="Central heating gas consumption monthly",
        translation_key="gas_ch_consumption_monthly",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="gas_ch_consumption_yearly",
        name="Central heating gas consumption yearly",
        translation_key="gas_ch_consumption_yearly",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="gas_dhw_consumption_today",
        name="Domestic hot water gas consumption today",
        translation_key="gas_dhw_consumption_today",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="gas_dhw_consumption_yesterday",
        name="Domestic hot water gas consumption yesterday",
        translation_key="gas_dhw_consumption_yesterday",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="gas_dhw_consumption_monthly",
        name="Domestic hot water gas consumption monthly",
        translation_key="gas_dhw_consumption_monthly",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="gas_dhw_consumption_yearly",
        name="Domestic hot water gas consumption yearly",
        translation_key="gas_dhw_consumption_yearly",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="gas_consumption",
        name="Gas consumption",
        translation_key="gas_consumption",
        device_class=SensorDeviceClass.ENERGY,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="gas_ch_consumption_today_raw",
        name="Central heating gas consumption today raw",
        translation_key="gas_ch_consumption_today_raw",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_visible_default=False,
    ),
    SensorEntityDescription(
        key="gas_ch_consumption_yesterday_raw",
        name="Central heating gas consumption yesterday raw",
        translation_key="gas_ch_consumption_yesterday_raw",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_visible_default=False,
    ),
    SensorEntityDescription(
        key="gas_ch_consumption_monthly_raw",
        name="Central heating gas consumption monthly raw",
        translation_key="gas_ch_consumption_monthly_raw",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_visible_default=False,
    ),
    SensorEntityDescription(
        key="gas_ch_consumption_yearly_raw",
        name="Central heating gas consumption yearly raw",
        translation_key="gas_ch_consumption_yearly_raw",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_visible_default=False,
    ),
    SensorEntityDescription(
        key="gas_dhw_consumption_today_raw",
        name="Domestic hot water gas consumption today raw",
        translation_key="gas_dhw_consumption_today_raw",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_visible_default=False,
    ),
    SensorEntityDescription(
        key="gas_dhw_consumption_yesterday_raw",
        name="Domestic hot water gas consumption yesterday raw",
        translation_key="gas_dhw_consumption_yesterday_raw",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_visible_default=False,
    ),
    SensorEntityDescription(
        key="gas_dhw_consumption_monthly_raw",
        name="Domestic hot water gas consumption monthly raw",
        translation_key="gas_dhw_consumption_monthly_raw",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_visible_default=False,
    ),
    SensorEntityDescription(
        key="gas_dhw_consumption_yearly_raw",
        name="Domestic hot water gas consumption yearly raw",
        translation_key="gas_dhw_consumption_yearly_raw",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_visible_default=False,
    ),
    SensorEntityDescription(
        key="gas_consumption_raw",
        name="Gas consumption raw",
        translation_key="gas_consumption_raw",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_visible_default=False,
    ),
    SensorEntityDescription(
        key="CH_workTime",
        name="Central heating work time",
        translation_key="ch_work_time",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="CH_startTimes",
        name="Central heating start count",
        translation_key="ch_start_times",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="DHW_workTime",
        name="Domestic hot water work time",
        translation_key="dhw_work_time",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="DHW_startTimes",
        name="Domestic hot water start count",
        translation_key="dhw_start_times",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="CH_power",
        name="Central heating power raw",
        translation_key="ch_power",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="DHW_power",
        name="Domestic hot water power raw",
        translation_key="dhw_power",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Heating_Curve",
        name="Heating curve",
        translation_key="heating_curve",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Mode_Setting_CH",
        name="Central heating mode setting",
        translation_key="mode_setting_ch",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Mode_Setting_DHW",
        name="Domestic hot water mode setting",
        translation_key="mode_setting_dhw",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Heating_System_Setting",
        name="Heating system setting",
        translation_key="heating_system_setting",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="water_pressure",
        name="Water pressure",
        translation_key="water_pressure",
        device_class=SensorDeviceClass.PRESSURE,
        native_unit_of_measurement=UnitOfPressure.BAR,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="burn_status",
        name="Burn status",
        translation_key="burn_status",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    # How hard the burner is firing, in percent. The gateway keeps reporting
    # its last value after the flame goes out (1 on a turboTEC plus), so read
    # it together with burn_status.
    SensorEntityDescription(
        key="valueModulation_currentValue",
        name="Burner modulation",
        translation_key="burner_modulation",
        icon="mdi:fire",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="pump_status",
        name="Pump status",
        translation_key="pump_status",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="fan_status",
        name="Fan status",
        translation_key="fan_status",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="fan_speed",
        name="Fan speed",
        translation_key="fan_speed",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="ebus_status",
        name="eBUS status",
        translation_key="ebus_status",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="modbus_status",
        name="Modbus status",
        translation_key="modbus_status",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="WiFi_RSSI",
        name="Wi-Fi RSSI",
        translation_key="wifi_rssi",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="maintainence_remainTime",
        name="Maintenance remain time",
        translation_key="maintenance_remain_time",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Fault_List_1",
        name="Fault list 1",
        translation_key="fault_list_1",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Fault_List_2",
        name="Fault list 2",
        translation_key="fault_list_2",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Fault_List_3",
        name="Fault list 3",
        translation_key="fault_list_3",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Fault_List_4",
        name="Fault list 4",
        translation_key="fault_list_4",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Fault_List_5",
        name="Fault list 5",
        translation_key="fault_list_5",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Gateway_Fault_List_1",
        name="Gateway fault list 1",
        translation_key="gateway_fault_list_1",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Gateway_Fault_List_2",
        name="Gateway fault list 2",
        translation_key="gateway_fault_list_2",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Gateway_Fault_List_3",
        name="Gateway fault list 3",
        translation_key="gateway_fault_list_3",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Gateway_Fault_List_4",
        name="Gateway fault list 4",
        translation_key="gateway_fault_list_4",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Gateway_Fault_List_5",
        name="Gateway fault list 5",
        translation_key="gateway_fault_list_5",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="GWH:GWH_mode",
        name="Gas water heater mode",
        translation_key="gwh_mode",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="GWH:ZCW_status",
        name="Zero-cold-water status",
        translation_key="gwh_zcw_status",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="GWH_pump_work_mode",
        name="Water heater pump mode",
        translation_key="gwh_pump_work_mode",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="Appliance_State",
        name="Appliance state",
        translation_key="appliance_state",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="T2_Get",
        name="Tank temperature",
        translation_key="elocirc_tank_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="T3_Get",
        name="Return pipe temperature",
        translation_key="elocirc_return_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Pump_Rev_PWM",
        name="Circulation pump PWM",
        translation_key="elocirc_pump_speed_pwm",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="PM2_5_Supply_AirInlet",
        name="Supply air PM2.5",
        translation_key="recovair_pm25_supply_air",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="PM2_5_3rd",
        name="Outdoor PM2.5",
        translation_key="recovair_pm25_outdoor",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="PM2_5_Room1",
        name="Room 1 PM2.5",
        translation_key="recovair_pm25_room1",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="PM2_5_Room2",
        name="Room 2 PM2.5",
        translation_key="recovair_pm25_room2",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="CO2_Room1",
        name="Room 1 CO2",
        translation_key="recovair_co2_room1",
        device_class=SensorDeviceClass.CO2,
        native_unit_of_measurement=CONCENTRATION_PARTS_PER_MILLION,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="CO2_Room2",
        name="Room 2 CO2",
        translation_key="recovair_co2_room2",
        device_class=SensorDeviceClass.CO2,
        native_unit_of_measurement=CONCENTRATION_PARTS_PER_MILLION,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="VOC_Room1",
        name="Room 1 VOC",
        translation_key="recovair_voc_room1",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="VOC_Room2",
        name="Room 2 VOC",
        translation_key="recovair_voc_room2",
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="ExhaustAir_InletHumidity1",
        name="Indoor humidity",
        translation_key="recovair_exhaust_humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="SupplyAir_InletTemperatue",
        name="Outdoor air temperature",
        translation_key="recovair_supply_air_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="ExhaustAir_OutletTemperatuer",
        name="Indoor air temperature",
        translation_key="recovair_exhaust_air_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="Filter_Life_Usage",
        name="Filter remaining life",
        translation_key="recovair_filter_life_usage",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="M04_768",
        name="Heat pump unit status",
        translation_key="heat_pump_unit_status",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="M03_6405",
        name="Heat pump power mode",
        translation_key="heat_pump_power_mode",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="M03_6406",
        name="Heat pump silence mode",
        translation_key="heat_pump_silence_mode",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="cloud_gas_daily_total",
        name="Gas consumption today (m³)",
        translation_key="cloud_gas_daily_total",
        device_class=SensorDeviceClass.GAS,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    SensorEntityDescription(
        key="cloud_gas_daily_ch",
        name="Central heating gas consumption today (m³)",
        translation_key="cloud_gas_daily_ch",
        device_class=SensorDeviceClass.GAS,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    SensorEntityDescription(
        key="cloud_gas_daily_dhw",
        name="Domestic hot water gas consumption today (m³)",
        translation_key="cloud_gas_daily_dhw",
        device_class=SensorDeviceClass.GAS,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    SensorEntityDescription(
        key="cloud_gas_monthly_total",
        name="Gas consumption this month (m³)",
        translation_key="cloud_gas_monthly_total",
        device_class=SensorDeviceClass.GAS,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    SensorEntityDescription(
        key="cloud_gas_monthly_ch",
        name="Central heating gas consumption this month (m³)",
        translation_key="cloud_gas_monthly_ch",
        device_class=SensorDeviceClass.GAS,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    SensorEntityDescription(
        key="cloud_gas_monthly_dhw",
        name="Domestic hot water gas consumption this month (m³)",
        translation_key="cloud_gas_monthly_dhw",
        device_class=SensorDeviceClass.GAS,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
    ),
    SensorEntityDescription(
        key="cloud_next_schedule",
        name="Next scheduled execution",
        translation_key="cloud_next_schedule",
        icon="mdi:calendar-clock",
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="cloud_unread_messages",
        name="Unread messages",
        translation_key="cloud_unread_messages",
        icon="mdi:bell-badge",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="cloud_outdoor_temperature",
        name="Cloud outdoor temperature",
        translation_key="cloud_outdoor_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="cloud_outdoor_humidity",
        name="Cloud outdoor humidity",
        translation_key="cloud_outdoor_humidity",
        device_class=SensorDeviceClass.HUMIDITY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    SensorEntityDescription(
        key="cloud_outdoor_pm25",
        name="Cloud outdoor PM2.5",
        translation_key="cloud_outdoor_pm25",
        device_class=SensorDeviceClass.PM25,
        native_unit_of_measurement=CONCENTRATION_MICROGRAMS_PER_CUBIC_METER,
        state_class=SensorStateClass.MEASUREMENT,
    ),
)

_SENSOR_DESCRIPTION_BY_KEY: dict[str, SensorEntityDescription] = {
    description.key: description for description in SENSOR_DESCRIPTIONS
}

# Mapping of cloud gas statistics sensor key -> (period, detail_field, chart_field)
_CLOUD_GAS_SENSORS: dict[str, tuple[str, str, str]] = {
    "cloud_gas_daily_total": (GAS_STATISTICS_DAILY, "total", "totalValues"),
    "cloud_gas_daily_ch": (GAS_STATISTICS_DAILY, "ch", "chValues"),
    "cloud_gas_daily_dhw": (GAS_STATISTICS_DAILY, "dhw", "dhwValues"),
    "cloud_gas_monthly_total": (GAS_STATISTICS_MONTHLY, "total", "totalValues"),
    "cloud_gas_monthly_ch": (GAS_STATISTICS_MONTHLY, "ch", "chValues"),
    "cloud_gas_monthly_dhw": (GAS_STATISTICS_MONTHLY, "dhw", "dhwValues"),
}
_CLOUD_WEATHER_SENSORS: dict[str, str] = {
    "cloud_outdoor_temperature": "temperature",
    "cloud_outdoor_humidity": "humidity",
    "cloud_outdoor_pm25": "pm25",
}
CLOUD_SENSOR_KEYS = frozenset(
    set(_CLOUD_GAS_SENSORS)
    | set(_CLOUD_WEATHER_SENSORS)
    | {"cloud_next_schedule", "cloud_unread_messages"}
)
_SCHEDULE_DEVICE_TYPES = frozenset(
    {
        VaillantDeviceType.VSMART,
        VaillantDeviceType.GATEWAY,
        VaillantDeviceType.GWH,
    }
)


RAW_SUFFIX = "_raw"

# The hex gas attributes each get a decoded sensor under the attribute's own
# key, and a hidden `<key>_raw` sensor showing the value as received.
GAS_CONSUMPTION_KEYS = frozenset(
    description.key
    for description in SENSOR_DESCRIPTIONS
    if description.key.startswith("gas_")
    and not description.key.endswith(RAW_SUFFIX)
)
RAW_GAS_CONSUMPTION_KEYS = frozenset(
    f"{key}{RAW_SUFFIX}" for key in GAS_CONSUMPTION_KEYS
)


def _attribute(description: SensorEntityDescription) -> str:
    """Return the device attribute a sensor description reads."""
    if description.key in RAW_GAS_CONSUMPTION_KEYS:
        return description.key.removesuffix(RAW_SUFFIX)
    return description.key


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> bool:
    """Set up Vaillant sensors."""
    device_id = entry.data.get(CONF_DID)
    client: VaillantClient = hass.data[DOMAIN][API_CLIENT][
        entry.entry_id
    ]

    added_entities = []

    @callback
    def async_new_entities(device_attrs: dict[str, Any]):
        _LOGGER.debug("add vaillant sensor entities. device attrs: %s", device_attrs)
        new_entities: list[SensorEntity] = []
        for description in SENSOR_DESCRIPTIONS:
            if description.key in CLOUD_SENSOR_KEYS:
                continue
            if (
                _attribute(description) in device_attrs
                and description.key not in added_entities
            ):
                new_entities.append(VaillantSensorEntity(client, description))
                added_entities.append(description.key)

        device = client.device
        has_device_identity = isinstance(
            getattr(device, "id", None), str
        ) and isinstance(getattr(device, "product_key", None), str)
        if has_device_identity:
            device_type = resolve_device_type(device)
            device_mac = getattr(device, "mac", None)
            has_mac = isinstance(device_mac, str) and bool(device_mac)
            location_id = getattr(device, "location_id", None)
            has_location_id = isinstance(location_id, str) and bool(location_id)
            has_emf = (
                callable(getattr(device, "has_capability", None))
                and device.has_capability("emf") is True
            )

            has_gas_stats = device_type in _SCHEDULE_DEVICE_TYPES and (
                any(attr.startswith("gas_") for attr in device_attrs) or has_emf
            )
            if has_gas_stats:
                for key, (period, detail_field, chart_field) in _CLOUD_GAS_SENSORS.items():
                    if key not in added_entities:
                        new_entities.append(
                            VaillantGasStatisticsSensor(
                                client,
                                _SENSOR_DESCRIPTION_BY_KEY[key],
                                period=period,
                                detail_field=detail_field,
                                chart_field=chart_field,
                            )
                        )
                        added_entities.append(key)

            if (
                device_type in _SCHEDULE_DEVICE_TYPES
                and has_mac
                and "cloud_next_schedule" not in added_entities
            ):
                new_entities.append(
                    VaillantNextScheduleSensor(
                        client, _SENSOR_DESCRIPTION_BY_KEY["cloud_next_schedule"]
                    )
                )
                added_entities.append("cloud_next_schedule")

            if (
                getattr(device, "is_manager", False) is True
                and "cloud_unread_messages" not in added_entities
            ):
                new_entities.append(
                    VaillantUnreadMessagesSensor(
                        client, _SENSOR_DESCRIPTION_BY_KEY["cloud_unread_messages"]
                    )
                )
                added_entities.append("cloud_unread_messages")

            if has_location_id:
                for key, field_name in _CLOUD_WEATHER_SENSORS.items():
                    if key not in added_entities:
                        new_entities.append(
                            VaillantOutdoorWeatherSensor(
                                client,
                                _SENSOR_DESCRIPTION_BY_KEY[key],
                                field_name=field_name,
                            )
                        )
                        added_entities.append(key)

        if len(new_entities) > 0:
            async_add_entities(new_entities)

    async_register_discovery(hass, device_id, client, async_new_entities)

    return True


class VaillantSensorEntity(VaillantEntity, SensorEntity):
    """Define a Vaillant sensor entity."""

    # Required for the entity name translations to be used; also makes Home
    # Assistant prefix the friendly name with the device name.
    _attr_has_entity_name = True

    def __init__(
        self,
        client: VaillantClient,
        description: SensorEntityDescription,
    ):
        super().__init__(client)
        self.entity_description = description
        self._attribute = _attribute(description)

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self.device.id}_{self.entity_description.key}"

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return human-readable fault details when a fault code is active."""
        if self.entity_description.key not in FAULT_LIST_KEYS:
            return None
        return lookup_fault_info(self._attr_native_value, self._client.fault_codes)

    async def _async_load_fault_codes(self) -> None:
        """Load the fault code table in the background and refresh state."""
        if await self._client.async_ensure_fault_codes() and self.hass is not None:
            self.async_write_ha_state()

    @callback
    def update_from_latest_data(self, data: dict[str, Any]) -> None:
        """Update the entity from the latest data."""
        if self._attribute not in data:
            return

        value = data.get(self._attribute)
        if self.entity_description.device_class == SensorDeviceClass.TEMPERATURE:
            value = valid_temperature(value)
        elif self.entity_description.native_unit_of_measurement == PERCENTAGE:
            # Out-of-range values (such as 255) mean "not available"
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not 0 <= value <= 100
            ):
                value = None
        self._attr_available = value is not None
        if self.entity_description.key in GAS_CONSUMPTION_KEYS:
            value = decode_gas_consumption(value)
        self._attr_native_value = value

        if (
            self.entity_description.key in FAULT_LIST_KEYS
            and is_active_fault_code(value)
            and not self._client.fault_codes
            and self.hass is not None
        ):
            self.hass.async_create_task(self._async_load_fault_codes())


def _parse_float(value: Any) -> float | None:
    """Convert a cloud numeric field to float, ignoring booleans and invalid values."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class _VaillantCloudSensorBase(VaillantEntity, SensorEntity):
    """Base class for periodically polled Vaillant cloud sensors."""

    _attr_has_entity_name = True

    def __init__(
        self,
        client: VaillantClient,
        description: SensorEntityDescription,
    ) -> None:
        super().__init__(client)
        self.entity_description = description
        self._extra_attrs: dict[str, Any] | None = None

    @property
    def should_poll(self) -> bool:
        """Poll the Vaillant cloud API periodically."""
        return True

    @property
    def unique_id(self) -> str | None:
        """Return a unique ID."""
        return f"{self.device.id}_{self.entity_description.key}"

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return optional diagnostic metadata."""
        return self._extra_attrs


class VaillantGasStatisticsSensor(_VaillantCloudSensorBase):
    """Official m³ gas consumption statistics sensor from the Vaillant cloud API."""

    def __init__(
        self,
        client: VaillantClient,
        description: SensorEntityDescription,
        *,
        period: str,
        detail_field: str,
        chart_field: str,
    ) -> None:
        super().__init__(client, description)
        self._period = period
        self._detail_field = detail_field
        self._chart_field = chart_field

    async def async_update(self) -> None:
        """Refresh gas statistics from the shared client cache."""
        try:
            data = await self._client.async_get_gas_statistics(self._period)
        except VaillantError as err:
            _LOGGER.debug("Failed to refresh gas statistics (%s): %s", self._period, err)
            return

        if not isinstance(data, dict) or not data:
            return

        value: float | None = None
        date_label: str | None = None

        detail_data = data.get("detailData")
        if isinstance(detail_data, list) and detail_data:
            latest = detail_data[-1]
            if isinstance(latest, dict):
                value = _parse_float(latest.get(self._detail_field))
                raw_date = latest.get("day") or latest.get("month") or latest.get("date")
                if raw_date is not None:
                    date_label = str(raw_date)

        if value is None:
            chart_data = data.get("chartData")
            if isinstance(chart_data, dict):
                values = chart_data.get(self._chart_field)
                if isinstance(values, list) and values:
                    value = _parse_float(values[-1])
                labels = chart_data.get("labels")
                if date_label is None and isinstance(labels, list) and labels:
                    date_label = str(labels[-1])

        self._attr_native_value = value
        attrs: dict[str, Any] = {"period": self._period}
        if date_label:
            attrs["date"] = date_label
        if data.get("unit"):
            attrs["cloud_unit"] = str(data["unit"])
        self._extra_attrs = attrs


class VaillantNextScheduleSensor(_VaillantCloudSensorBase):
    """Next scheduled cloud job execution time sensor."""

    async def async_update(self) -> None:
        """Refresh the next scheduled execution time."""
        try:
            data = await self._client.async_get_next_job_execute_time()
        except VaillantError as err:
            _LOGGER.debug("Failed to refresh next schedule execution: %s", err)
            return

        if isinstance(data, dict):
            exec_date = str(data.get("executeDate") or "").strip()
            exec_time = str(data.get("time") or "").strip()
            combined = " ".join(part for part in (exec_date, exec_time) if part)
            self._attr_native_value = combined or None
            self._extra_attrs = {
                key: val
                for key, val in data.items()
                if key in ("executeDate", "time", "type", "status", "temperature")
                and val is not None
            } or None
        elif isinstance(data, str) and data.strip():
            self._attr_native_value = data.strip()
            self._extra_attrs = None
        else:
            self._attr_native_value = None
            self._extra_attrs = None


class VaillantUnreadMessagesSensor(_VaillantCloudSensorBase):
    """Account unread notifications and maintenance alerts sensor."""

    async def async_update(self) -> None:
        """Refresh unread message count and recent summaries."""
        try:
            info = await self._client.async_get_unread_messages_info()
        except VaillantError as err:
            _LOGGER.debug("Failed to refresh unread messages: %s", err)
            return

        self._attr_native_value = info.get("count", 0)
        messages = info.get("messages")
        self._extra_attrs = {"recent_messages": messages} if messages else None


class VaillantOutdoorWeatherSensor(_VaillantCloudSensorBase):
    """Cloud outdoor temperature, humidity, or PM2.5 sensor for the home location."""

    def __init__(
        self,
        client: VaillantClient,
        description: SensorEntityDescription,
        *,
        field_name: str,
    ) -> None:
        super().__init__(client, description)
        self._field_name = field_name

    async def async_update(self) -> None:
        """Refresh outdoor weather measurements from the shared client cache."""
        try:
            weather = await self._client.async_get_outdoor_weather()
        except VaillantError as err:
            _LOGGER.debug("Failed to refresh cloud outdoor weather: %s", err)
            return

        self._attr_native_value = weather.get(self._field_name)
