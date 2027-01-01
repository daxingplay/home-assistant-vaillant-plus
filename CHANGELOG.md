# Changelog

<!--next-version-placeholder-->
## v2.6.0 (2026-12-31)
* **Weekly schedule (`AUTO`) mode on familyCONNECT gateways (#84, #87).** `VaillantGatewayClimate` now exposes `HVACMode.AUTO` whenever a central heating schedule exists in the Vaillant app (or is currently running):
  * Reports `HVACMode.AUTO` while `Mode_Setting_CH == "timingbycloud"` (including during scheduled off periods, while `hvac_action` continues to reflect active heating/idle state).
  * Switching to `AUTO` resumes the cloud heating schedule via `/app/job/updateStatus` (`status: "Active"`, `execute: true`) with automatic token-refresh retry and invalidates the cached `next_schedule` state.
  * Switching from `AUTO` to `OFF` sends `Heating_Enable: False` together with `Mode_Setting_CH: "Cruising"` (and clears `ngb:CH_hyper_mode` if boost/away is active) so the cloud suspends the schedule cleanly; `climate.turn_on` leaves an active `AUTO` schedule untouched.
  * Automatically hides `AUTO` when the cloud confirms no central heating schedule exists for the gateway.
* **Test suite coverage improvements (#110).** Expanded integration test coverage across climate, client, services, diagnostics, sensors, switches, updates, and fault handling.

## v2.5.1 (2026-12-31)
* **OTA firmware polling preserves state on failed or empty polls (#104, #108).** Tracked per-endpoint OTA payload success so transient errors or empty `{}` cloud responses no longer reset `latest_version`, `in_progress`, or release notes until confirmed completion (`status: 0` / updated installed version).
* **Weather compensation switch deduplication on split-frame updates (#105, #108).** When `ngb:CH_weather_compensation` arrives in a later frame after legacy `Weather_compensation` was already discovered (including while queued before registration), the legacy switch is marked unavailable, rejects writes, and cleans itself up from the platform and entity registry.
* **Recent message unread flags preserved (#106, #108).** `async_get_unread_messages_info()` now falls back from `readFlag` to `isRead` only when `readFlag is None`, preserving explicit `False` / `0` unread values.
* **Schedule target MAC validation (#107, #108).** `add_schedule` and `update_schedule` now require a usable selected device MAC, fill it when omitted or blank, and reject conflicting MACs before sending or invalidating the `next_schedule` cache.
* **Requires `vaillant-plus-cn-api` 2.6.1**, which distinguishes confirmed auth failures (including `401`, `424`, token-expiry codes, and `invalid_grant` during token refresh) from HTTP `400` validation and `429` rate-limit errors (preserving `Retry-After`) and closes internally created `aiohttp` sessions cleanly.

## v2.5.0 (2026-12-31)
* **Official `m³` gas consumption statistics sensors (#102).** Added 6 Energy Dashboard-ready `GAS` (`m³`, `total_increasing`) sensors for daily and monthly total, central heating, and domestic hot water consumption on gas-capable boilers and gateways (`cloud_gas_daily_total`, `cloud_gas_daily_ch`, `cloud_gas_daily_dhw`, `cloud_gas_monthly_total`, `cloud_gas_monthly_ch`, `cloud_gas_monthly_dhw`), backed by a shared per-client cache.
* **Cloud schedule sensor & management services (#102).** Added a diagnostic `Next scheduled execution` (`cloud_next_schedule`) sensor plus 5 Home Assistant services (`vaillant_plus.list_schedules`, `set_schedule_status`, `add_schedule`, `update_schedule`, `delete_schedule`) to inspect and manage cloud schedules.
* **Unread messages, outdoor weather, eBUS diagnostic check & device alias (#102).** Added an `Unread messages` diagnostic sensor with recent message summaries, cloud outdoor temperature / humidity / PM2.5 sensors when the home reports a weather location ID (redacted in diagnostics), an `eBUS diagnostic check` button on familyCONNECT gateways, and the `vaillant_plus.set_device_alias` service.
* **Full English and Simplified Chinese translations** for all new entities and services.
* **Requires `vaillant-plus-cn-api` 2.6.0**, which adds `Device.location_id`, schedule `add_job` / `delete_job`, message/maintenance endpoints, outdoor weather endpoints, `check_ebus`, and `update_device_alias`.

## v2.4.0 (2026-12-31)
* **Gas Water Heater (`GWH-gateway` & `turboMAG`) support (#99).** Added `VaillantDeviceType.GWH` and `VaillantGasWaterHeater` with power and target temperature control (`GWH:GWH_enable` / `GWH:GWH_setpoint` on gateway-fronted units, `DHW_switch` / `DHW_setpoint` on standalone `turboMAG` units), plus zero-cold-water and appliance diagnostic sensors (`GWH:GWH_mode`, `GWH:ZCW_status`, `GWH_pump_work_mode`, `Appliance_State`, `GWH:ZCW_enable`, `Circulation_demand`, `Circulation_setpoint_accomplish`).
* **`eloCIRC` hot water circulation pump support (#99).** Added `VaillantDeviceType.ELOCIRC` with preheat switch (`Pump_mode`), circulation speed and tank/return temperature level selects (`Pump_Speed_Set`, `T2_Set`, `T3_Set`), tank/return pipe temperature and PWM sensors (`T2_Get`, `T3_Get`, `Pump_Rev_PWM`), and pump/heating status binary sensors (`Pump_Switch`, `HT_effective_flag`, `Temp_Accomplish`, `Pump_not_reach`).
* **`recoVAIR` fresh-air ventilation support (#100).** Added `VaillantDeviceType.RECOVAIR` and the `fan` platform (`VaillantVentilationFan`) with power, 3-level fan speed percentage, and 7 operating presets (`auto`, `manual`, `party`, `sleep`, `ventilation`, `recirculation`, `antibacterial`), ventilation schedule switch (`Time_Window_Enable`), 12 air-quality/temperature/humidity/filter sensors (PM2.5, CO2, VOC, indoor/outdoor air temperatures, humidity, filter remaining life), and 6 filter/safety protection binary sensors.
* **Heat Pump support (#100).** Added `VaillantDeviceType.HEAT_PUMP` and `VaillantHeatPumpClimate` supporting `OFF`, `HEAT`, `COOL`, and `AUTO` modes with mode-aware cooling (7–25 °C) and heating (25–55 °C) setpoints, direct cooling/heating setpoint `number` entities, and unit status / power mode / silence mode diagnostic sensors.
* **Full English and Simplified Chinese translations** for all new entities and states.

## v2.3.0 (2026-12-31)
* **OTA firmware `update` platform & device `sw_version` (#97).** Added a `Firmware` (`固件`) `update` entity that polls cloud OTA status every 6 hours, reports installed and latest Wi-Fi module firmware versions, exposes `DeviceInfo.sw_version` once known, shows release notes when available, and lets you trigger OTA upgrades from Home Assistant.
* **Human-readable cloud fault code descriptions (#97).** When any `Fault_List_1..5` or `Gateway_Fault_List_1..5` sensor reports an active non-zero fault code, the integration lazily fetches and caches the cloud fault code lookup table and exposes `fault_code`, `description`, `reason`, and `solution` as `extra_state_attributes` (with zero extra cloud calls while no faults are active).
* **Home Assistant 2026.12 `DeviceInfo` dataclass compatibility (#97).**
* **Requires `vaillant-plus-cn-api` 2.5.0**, which adds fault code / alarm detail and OTA firmware APIs.

## v2.2.0 (2026-12-31)
* **OAuth `refresh_token` renewal (#95).** When an access token expires, the integration now renews the session via `refresh_token` first instead of immediately re-running password login, helping avoid invalidating the Vaillant mobile app session. Falls back automatically to password login if no refresh token is stored or if the cloud rejects it.
* **Richer device diagnostics (#95).** Diagnostics now include device `generation` (e.g. `"ngb"`) and `capability` flags when reported by the cloud, and explicitly redact `refresh_token`.
* **Requires `vaillant-plus-cn-api` 2.4.0**, which adds OAuth `refresh_token` support, parses `Device.generation` and `Device.capability`, and adds the gas consumption statistics (`m³`) API.

## v2.1.0 (2026-12-30)
* **vSMART `AUTO` HVAC mode & ECO room setpoint.** vSMART thermostats now expose `HVACMode.AUTO` (mapped to `Mode_Setting_CH: "Auto"`) alongside `HEAT` and `OFF`, plus a writable `Room_Temperature_Setpoint_ECO` number entity (5–30 °C, 0.5 °C step).
* **NGB boiler presets & setpoints on familyCONNECT gateways.** Gateways reporting `ngb:CH_hyper_mode` now advertise `none`, `boost` (Rapid Heating), and `away` (Leaving Home) presets on the central heating climate entity, alongside writable `ngb:CH_rapid_setpoint` and `ngb:CH_leaving_home_setpoint` number entities honoring the boiler's reported central heating limits (with 30–75 °C fallback). Standard gateways without NGB hyper mode are unchanged.
* **New writable `select`, `switch`, and `button` controls.**
  * `select`: `Heating_Curve` (0.2–4), `Heating_System_Setting` (`radiator` / `floor_heating`), `DHW_Function` (`none` / `tank_loading` / `warmstart`), and `Mode_Setting_DHW` (`auto` / `cruising` / `active`).
  * `switch`: `Weather_compensation` / `ngb:CH_weather_compensation`, `ngb:soaping_mode` (Comfort wash), and `ngb:ZCW_24h` (24h zero-cold-water circulation).
  * `button`: `ngb:ZCW_one_shot` (one-shot zero-cold-water preheat) and `Circulation_request` (one-shot hot water circulation).
* **New NGB diagnostic binary sensors.** Added `ngb:legionella_func_enable`, `ngb:legionella_func_active`, `ngb:ZCW_enable`, `ngb:CH_timing_active`, `ngb:DHW_timing_active`, and `ngb:ZCW_timing_active`.
* **Full English and Simplified Chinese translations** for all new entities and select states, and CI test coverage extended through Home Assistant 2026.11 and 2026.12.

## v2.0.2 (2026-12-18)
* **No more deprecation warnings on Home Assistant 2026.11+.** The `climate` and `water_heater` entities now implement `native_temperature_unit`, `native_current_temperature`, and `native_target_temperature` (and keep the legacy aliases on Home Assistant 2024.2–2026.10).
* **Cleaner and safer debug logs.** Outbound control commands are now logged concisely at `DEBUG` in `VaillantClient` without the device ID.
* **Requires `vaillant-plus-cn-api` 2.3.1**, which fixes unhandled `ClientConnectionResetError: Cannot write to closing transport` tracebacks from the WebSocket watchdog `ping` when the server closes a connection, and redacts tokens, home/location names, device identifiers, and sensitive gateway attributes (`WiFi_SSID`, `WiFi_IP`, `gateway_sn`, etc.) from API and WebSocket logs by default (set `VAILLANT_PLUS_FULL_LOG=1` to opt into full unredacted logs).

## v2.0.1 (2026-12-09)
* [#81](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/81) **A familyCONNECT gateway that reports itself like a vSMART is now set up as a gateway.** Some familyCONNECT VC 100p CN gateways report `platform` 0, the value a vSMART thermostat reports, so they got room temperature controls instead of the central heating flow temperature controls. The device's `WiFiGateway` verbose name is now checked first. Nothing changes for vSMART thermostats, or for gateways that were already recognised.

## v2.0.0 (2026-11-22)
* **First stable release of 2.0.** It contains everything from [v2.0.0-beta.1](#v200-beta1-2026-11-21) and [v2.0.0-beta.2](#v200-beta2-2026-11-22) below, with no changes since beta.2. **Read v2.0.0-beta.1 before upgrading from v1.5.1:** the climate and water heater entities are renamed (entity ids do not change), familyCONNECT gateways get central heating control, and vSMART owners see changes too.
* Verified on a vSMART Pro by the maintainer, and on a familyCONNECT VC 100p CN with a turboTEC plus by [@Archie87](https://github.com/Archie87) (#62).

## v2.0.0-beta.2 (2026-11-22)
* [#64](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/64) **Devices in a second home, and devices shared from another account, can now be added.** Only the first home of an account was read, so its other devices never appeared in the device list.
* **Several devices of the same model can be told apart when adding them.** The device list shows the name each device was given in the Vaillant app and its device id, instead of only the shared model name, and a new entry is titled with that name, so two vSMART Pro no longer both show as "vSMART Pro". Devices that are already set up are marked ✓, and the first one not yet set up is preselected. Each device is still added as its own entry: add the integration again for the next device. Existing entries keep their titles, and nothing changes for devices already set up.
* Requires vaillant-plus-cn-api 2.2.0, which reads every home of the account and the devices shared into it.

## v2.0.0-beta.1 (2026-11-21)
* [#30](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/30) **Support central heating on familyCONNECT gateway devices.** A gateway sits at the boiler and controls the central heating *flow* temperature rather than a room temperature, so it now gets its own climate entity targeting `Flow_Temperature_Setpoint`. It shows the measured flow temperature (`Flow_temperature`) as its current temperature, and takes its setpoint range from the boiler's reported central heating limits (30–60 °C on a turboTEC plus), falling back to 30–75 °C when none are reported, in 0.5 °C steps. It shows as heating only while the burner fires for central heating (`burn_status` 4, Vaillant's S.4), not whenever the water has cooled below the setpoint. This is why a gateway previously showed hot water control only. **vSMART owners see changes too:** the entity names below, and on a vSMART without a hot water tank the water heater shows the flow temperature again (as before v1.2.5) instead of 127.5 °C. Verified on a familyCONNECT VC 100p CN with a turboTEC plus by [@Archie87](https://github.com/Archie87). Thanks to [@elwinchen1986](https://github.com/elwinchen1986) whose fork worked out the initial gateway attribute mapping.
* **The climate and water heater entities have names of their own** - 供暖 / 生活热水 (Central heating / Domestic hot water) after the device name - instead of both showing the device name alone, which listed two identical rows on a gateway's device page. Entity ids do not change.
* **The water heater shows its target temperature again.** It reported the settable DHW limits as a target range, so the UI showed "35 °C-65 °C" instead of the setpoint; the limits stay as the entity's min / max. Its "on" / "off" operations are now translated (开启 / 关闭).
* **Temperatures a device reports as "no reading" are no longer shown as real measurements.** Neither device omits an attribute it has no value for — it sends the raw eBUS sentinel instead — so a gateway with no boiler bound reported every temperature as 127.5 °C and its room temperature as 255 °C, and a vSMART with no tank reported a 127.5 °C tank. Those values were rendered as genuine readings and written into long term statistics. Affected sensors now show as unavailable instead.
* Domestic hot water limits sent as the "no reading" sentinel (127.5 °C) no longer become the water heater's range; the 35–65 °C defaults apply instead.
* **Accounts with more than one device no longer fight over the login session.** The cloud keeps a single session per account, and each bound device gets its own config entry, so two entries would take turns logging in and invalidating each other's token — showing up as entries repeatedly going unavailable and reconnecting, and as the Vaillant app being logged out. A token obtained by one entry is now adopted by the others instead of being answered with another login, and entries rejected at the same moment, typically at startup, log in once between them.
* Turning a vSMART's heating on or off from Home Assistant now shows straight away instead of snapping back until the cloud echoes the change. The state is still read from `Enabled_Heating`, so changes made at the thermostat or in the Vaillant app keep showing up.
* [#66](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/66) **New "Indoor temperature setting" (室内温度设定) on gateways.** It writes `indoor_temperature`, the indoor temperature weather compensation works with, as in the Vaillant app (5–30 °C, 0.5 °C steps). Every gateway with a boiler connected gets it. If a room sensor is paired, the gateway reports the sensor's reading in the same field, so leave the setting alone in that case.
* New sensors: indoor temperature, the domestic hot water mode setting, and **burner modulation**. The gateway reports how hard the burner is firing (`valueModulation_currentValue`, 0–100 %); it is now a sensor, so a slow warm-up can be told apart from a burner that is barely lit. The value stays at its last reading after the flame goes out, so read it together with the burn status.
* Requires vaillant-plus-cn-api 2.1.0, which exposes the fields identifying which product family a device belongs to.

## v1.5.1 (2026-11-21)
* **Diagnostics no longer expose a familyCONNECT gateway's Wi-Fi name, home network address, serial numbers or location code.** The gateway reports these as device attributes, several of them hex-encoded, so they were included as-is. If you have posted a gateway diagnostics file in a public issue, consider editing it to remove the `WiFi_SSID`, `WiFi_IP`, `gateway_sn`, `device_sn`, `device_serial_number`, `traceability_number`, `Gateway_traceability_number` and `location_group` values. Found and fixed by [@Archie87](https://github.com/Archie87) in #62.

## v1.5.0 (2026-11-21)
* [#65](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/65) **Chinese entity names now actually show up.** The Chinese translations shipped as `translations/zh.json`, but Home Assistant asks for `zh-Hans.json` on a Simplified Chinese install and never reads `zh`, so every entity name, and the config flow, quietly fell back to English. The file is now `zh-Hans.json`. If you worked around this by copying `zh.json` to `zh-Hans.json` by hand, nothing more is needed: the update replaces your copy with the same content. The translation test now compares the names Home Assistant resolves with the language's own file. The old check only asked whether a name resolved, which the English fallback always satisfies.
* [#67](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/67) **The gas consumption sensors now show kWh instead of hex strings, and can be added to the Energy dashboard.** The cloud's 8-digit values are decoded as kilojoules and converted to kWh. **The unit is inferred from sample data, not documented by Vaillant**: if the figures disagree with the Vaillant app, please comment on #67. The today, monthly, yearly and total sensors are `total_increasing`, so any of them can be picked as a gas source in the Energy dashboard (pick one, or the consumption is counted twice). The yesterday sensors carry no state class, since their value jumps once a day. These sensors keep their entity ids, are no longer diagnostic entities, and lose "raw" from their names. The undecoded hex values move to new `…_raw` diagnostic sensors, which are hidden by default: they keep updating and recording history, so the conversion can be checked. Unhide them from the entity settings to see them.
* Diagnostics now report the fields that identify a device's product family (`platform`, `product_id`, `sub_product_key`), so a report about an unsupported device can be acted on without asking for a second round of information. Per-unit identifiers such as the serial number stay out of the dump, as before.

## v1.4.0 (2026-08-30)
* **This release requires Home Assistant 2024.2 or later.** Older installations keep working on v1.3.0 and HACS will not offer them the update. Dropping them removes the compatibility shims the integration carried for releases from 2022.11 on, and is what allows entity names to be translated at all.
* Entity names are now translatable. Every sensor and binary sensor carries a `translation_key`, and Chinese names are provided for all of them, so the entities show as 供水温度 / 水箱温度 / 暖气开启状态 rather than English. Languages without a translation keep the English names. Chinese wording follows [@elwinchen1986](https://github.com/elwinchen1986)'s fork where it had a name for an attribute.
* **The displayed names of your entities change.** Entities now use `has_entity_name`, which is what allows Home Assistant to translate them, and it also makes Home Assistant compose the friendly name from the device name and the entity name — `Flow temperature` becomes `威精灵 供水温度`. The climate and water heater entities, which had no name of their own, now show the device name instead of their entity id.
  * **Entity ids do not change**, so automations, scripts and dashboards keep working. Only the displayed names do.
  * Anything that keys on the *name* rather than the entity id — an automatically titled dashboard card, a voice assistant phrase, a template matching `friendly_name` — will see the new name.
  * New installations get device-prefixed entity ids (`sensor.wei_jing_ling_flow_temperature`); existing installations keep the ids they already have.
* **Upgrading from v1.2.4 or earlier: temperature statistics need a one-time fix.** After the restart, Home Assistant logs `The unit of sensor.… (°C) cannot be converted to the unit of previously compiled statistics (None)` once per temperature sensor and stops generating long term statistics for them. v1.2.5 added the `°C` that those sensors were missing, and the recorder will not mix unitless history with `°C` history. Open [Developer tools -> Statistics](https://my.home-assistant.io/redirect/developer_statistics/), pick each listed sensor and update the unit of the historical statistics to `°C` — the old readings were already Celsius, only unlabelled, so nothing is lost. Current values and short term history were never affected. See [Troubleshooting](README.md#troubleshooting).

## v1.3.0 (2026-08-30)
* Support `climate.turn_on` / `climate.turn_off`, so scripts and device actions can switch the central heating on and off. Home Assistant 2024.2 and later only accept these on entities that advertise the feature, the same gap [#34](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/34) hit on the water heater.
* A command that could not be delivered now raises instead of being silently ignored. `control_device` gives up after three failed attempts and nothing re-sends the command, but its result was discarded, so a failed command looked exactly like a successful one.
* Successful commands are applied to the entity state immediately instead of waiting for the cloud to echo them back over the websocket, so the UI no longer snaps back to the old value for a few seconds after a change. Failed commands leave the state untouched, since the device still holds its old value.
* Expose the central heating mode setting (`Mode_Setting_CH`) as a diagnostic sensor.

## v1.2.9 (2026-08-30)
* [#27](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/27) [#28](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/28) The device list is now fetched inside the config flow's error handling, so a device the API library cannot describe shows a proper "unsupported device" message instead of aborting the flow with an unhandled `TypeError` that looked like a login failure.
* Login failures are no longer all reported as `invalid_auth`: wrong credentials, an unreachable server and unexpected errors are told apart, so network problems stop looking like a wrong password.
* Add the missing `no_devices` message to the strings and translations, and fix the Chinese translation of `unknown` (位置错误 → 未知错误).

## v1.2.8 (2026-08-30)
* [#27](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/27) [#28](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/28) Require `vaillant-plus-cn-api` 2.0.1, which no longer crashes on accounts containing a device it cannot describe. Previously a single such device (for example an eloCIRC 循环水魔方, returned by the cloud with `"modelInfo": null`) raised `TypeError: 'NoneType' object is not subscriptable` while reading the device list, so the integration could not be set up at all — including for the supported devices in the same account.

## v1.2.7 (2026-08-30)
* [#34](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/34) Support `water_heater.turn_on` / `water_heater.turn_off`, so device actions and scripts can switch domestic hot water on and off. The DHW temperature limits now fall back to 35–65 °C when the gateway does not report them.
* [#29](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/29) [#35](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/35) Reuse the access token stored in the config entry. Previously every start sent unauthenticated requests, was rejected with `token 过期` and logged in again, which invalidated the session of the Vaillant mobile app. Re-login failures now back off instead of retrying in a tight loop.
* [#33](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/33) [#30](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/30) Discover entities from all attributes received so far, on every gateway frame, instead of only the first one. Attributes that arrive in a later partial update now create their entities, and the "missing required attribute" warning is logged once, listing what was expected and what the device reported.
* Add config entry diagnostics (device attributes with credentials redacted) to make gateway issues reportable in one click.
* Import `DeviceInfo` and `EntityCategory` from their canonical locations, with a fallback for older Home Assistant releases.

## v1.2.6 (2026-08-30)
* Use Home Assistant unit constants for water pressure (`bar`) and Wi-Fi RSSI (`dBm`) instead of hard-coded strings.
* Add regression tests validating every sensor description against the unit table of the Home Assistant version under test, so a missing or invalid unit fails CI instead of warning in users' logs.

## v1.2.5 (2026-06-24)
* Improve China gateway state handling: more device attributes exposed as sensors, better partial-update guards for climate and water heater.
* Declare `°C` on all temperature sensors, fixing the `is using native unit of measurement 'None' which is not a valid unit for the device class ('temperature')` warnings in Home Assistant.
* Fix test compatibility with newer `pytest-homeassistant-custom-component` releases and extend the CI matrix to recent Home Assistant versions.

## v1.2.4 (2024-04-05)
* [#13](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/13) Support to disable IPv6 in this integration for Home Assistant version >= `2023.10.0`.
* Add Github actions for more HA versions.

## v0.6.0 (2023-05-13)
* Refactor to use new API. Resolve [#5](https://github.com/daxingplay/home-assistant-vaillant-plus/issues/5)

## v0.6.0 (2023-05-13)
### Others
* Re-tag to match HACS requirements.

## v0.5.1 (2023-05-13)
### Bug
* Fix login failed issues when auth token expired.

## v0.3.1 (2023-02-27)
### Bug
* Fix custom components cannot be installed due to dependency conflict.