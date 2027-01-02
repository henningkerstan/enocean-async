# Changelog

## [0.25.0-dev0] — 2027-01-01

### Breaking changes
- **The values of `button_event` have the names of Home Assistant's standard event types for buttons**. What they mean and when they are reported has not changed:

  | Before | Now |
  |---|---|
  | `pressed` | `press_start` |
  | `clicked` | `single_press` |
  | `double_clicked` | `multi_press` |
  | `held` | `long_press_start` |
  | `released` | `long_press_end` |

  Code that compares or maps these values needs the new names; with the old ones it silently matches nothing. `long_press_end` still follows only a long press, so letting go after a short press is no event of its own. The texts in `decoded` are unchanged, e.g. `pressed` and `released` of a rocker's field `EB`.
- **The constants in `semantics.observers` are named after the new values**: `PRESSED`, `CLICKED`, `HELD` and `RELEASED` are now `PRESS_START`, `SINGLE_PRESS`, `LONG_PRESS_START` and `LONG_PRESS_END`.

### New features
- **New profile `A5-11-02` (temperature controller output)**: a room temperature controller reports its state in this telegram. New observables `hvac_mode` (the mode the controller is in: `off`, `heat` or `cool`, as Home Assistant names them) and `occupancy_mode` (what it controls for: `occupied`, `unoccupied`, `standby` or `frost_protection`). The further entities are `output_value`, `fan_stage`, `temperature_setpoint` and `error_level`. Whether the fan stage is manual or automatic, the override state and the energy hold-off are only in `decoded`
- **New profile `A5-11-03` (blind status)**: a module for blinds, awnings or shutters reports its state in this telegram. The entities `position` and `angle` report them in whole percents, as for the other covers: the position with 100 % = open, also if the module counts the other way round (its "inverse mode"), the slat angle scaled from the config entities `start_angle` (0 %) to `end_angle` (100 %), by default 0° to 90°, as for A5-38-08; a negative angle gives no value with that default, so a blind that reports negative angles needs `start_angle` below 0°. `cover_state` is `opening` or `closing` while the blind moves, else `open` or `closed` at an end position, else `stopped`. `error_level` is True if the end positions are not configured or the module reports an internal failure. A position or angle the module marks as not available gives no value. The profile takes no commands, so these are sensors, not a cover.
- **New profile `D2-14-30` (smoke detector with temperature and humidity)**: `smoke_detected`, `error_level` (True = the smoke sensor has a fault and cannot raise an alarm), `temperature` (0 to 50 °C), `humidity` and the new observable `remaining_lifetime` (months until the detector is to be replaced, unit `m` as in Home Assistant). The conditions of an alarm, the time since the last maintenance, the comfort index, the air analysis and the energy storage status are only in `decoded`
- **New profile `D2-06-01` (multisensor window handle)**: `window_state` (handle down = `closed`, left or right = `open`, up = `tilted`) and `battery_level`. What else a handle has differs by product, so it gets these entities once it reports them: `burglary_alarm` and `protection_plus_alarm` (both with the new observable `tamper_detected`, True = tampering detected), `button_left` and `button_right` (`button_event`), `motion`, `temperature` (−20 to +60 °C), `humidity` and `illumination`. The window's tilt sensor, the vacation mode, the configuration report and the log are only in `decoded`. The settings command to the handle is not supported yet
- **`push_button_factory()` takes the field and the entity of the button** (`button_field`, `entity`), for devices with several push buttons
- **New profile `A5-13-02` (sun intensity)**: for a device taught in with it, the entities `sun_west`, `sun_south` and `sun_east` report `illumination` in lx, as A5-13-01 does for the same telegram; other telegrams of a weather station are ignored.

### Bug fixes
- **D2-20-02 messages are no longer dropped when reserved bits are set**: the message type is the last bit of the first byte, but the seven last bits were read as the message type, so a fan status with any of the reserved ones set gave no `fan_speed`. The telegrams sent are the same.
- **The fan status of D2-20-02 is decoded with its own texts**: it had those of the fan control message. In `decoded`, the room size 15 and the fan speed 255 are now `Not supported` instead of `No change`, and the fan speeds 253 and 254 are `Reserved` instead of `Auto` and `Default`. The room size reference (`RSR`) of the fan status is decoded, too. `fan_speed` is unchanged.

## [0.24.0] — 2027-01-01

### Breaking changes
- **One word for each thing in the send direction**: an entity offers `actions`, and an `Instruction` asks for one of them, as it reports `observables` in an `Observation`. "Command" is now used only for what the protocols call a command. The old names are gone; what they do is unchanged:
  - `Instructable` is now `Action`, and the module `semantics/instructable.py` is `semantics/action.py`. `Entity.actions` and `Instruction.action` are unchanged. Some members have other names and values, see the entries on instructions below.
  - `Gateway.send_command(destination, command, sender)` is now `send_instruction(destination, instruction, sender)`.
  - `Gateway.gateway_command(command)` is now `send_gateway_instruction(instruction)`.
  - `Instruction.entity_id` is now `Instruction.entity`, as in `Observation`: `OpenCover(entity="cover")` is answered with an observation whose `entity` is `"cover"`.
- **`entity` names an entity by its ID everywhere**, as `device` names a device by its address; `entity_id` is no longer used in the API, also as it means something else in Home Assistant. This does not change the IDs themselves; those of D2-01 do change, see below:
  - `Gateway.set_device_config(address, entity_id, value)` is now `set_device_config(address, entity, value)`, and `set_gateway_config(key, value)` is `set_gateway_config(entity, value)`. Calls without parameter names need no change.
  - `pass_through_factory()` and `PassThroughObserver` take `entity` instead of `entity_id`, and `value_field`, the field whose value is emitted, instead of `field_id`. This and the next point matter only to code that defines profiles.
- **`pass_through_factory()` takes one parameter for the entity**: `entity` is its ID or, if a field of the telegram such as a channel or tariff determines it, an `EntityByField` with the entity for each raw value of the field, e.g. `EntityByField("TI", {0: "energy", 1: "tariff2_energy"})`. It replaces `entity_id_field`, `entity_id_prefix`, `entity_id_offset`, `entity_id_suffix`, `entity_id_names` and `entity_id_not_applicable`, which described the same. A value that is not listed gives no observation. `value_field` with several observables raises a `ValueError`, as only the first would be reported.
- **A profile states its entities only once**: a profile that lists no observers now gets a pass-through observer for each entity that reports observables, so most profiles no longer list any; before, a device of such a profile reported nothing. A profile that lists observers, e.g. for a cover or for channels, still lists all of them. `EEPSpecification.create_observers()` creates the observers of a device in either case. What the profiles report is unchanged.
- **`semantic_resolvers` of a profile are now `computed_observables`**: an observable comes from a field (`EEPDataField.observable`) or is computed, and this lists the computed ones with their functions. The type `SemanticResolver` is now `ValueFunction`, like `ScaleFunction` and `UnitFunction`, and `TelegramRawValues` is `RawValues`. `ValueFunction` and `InstructionEncoder` are in `eep/profile.py`, no longer in `semantics/types.py`. This matters only to code that defines profiles; what the functions receive and return is unchanged.
- **`observers` of a profile are now `observer_factories`**: the profile has the factories, and each device gets observers of its own. `ObserverFactory` is no longer a class around a function but the type of the function itself, `(device, on_observation) -> Observer`, and is in `semantics/types.py`. This matters only to code that defines profiles.
- **Observers are named after what they observe, and no longer decode**: this matters only to code that defines observers or profiles; what they report is unchanged:
  - `Observer.decode()` is now `observe()`: the message it gets is already decoded. A subclass implements `_observe()` instead of `_decode_impl()`.
  - `Observer.device_address` is now `device`, as in `Observation`.
  - `F6_02_01_02_ButtonObserver` and `f6_button_factory()` are now `RockerObserver` and `rocker_factory()`, and `F6_01_01_ButtonObserver` and `f6_01_01_button_factory()` are `PushButtonObserver` and `push_button_factory()`.
  - `MetaDataObserver` is now `MetadataObserver`.
- **The position and angle of a cover are whole percents for every profile**, as in the telegrams, in `SetCoverPositionAndAngle` and in Home Assistant. A5-38-08 reported the position as a `float` (`60.0`, now `60`) and the angle with one decimal place (`2.2`, now `2`); with a slat range of up to 180°, each 2° step of the telegram still has a value of its own. D2-05 is unchanged.
- **D2-05 has no config entity `repositioning_mode` any more**: it never had an effect, as no instruction took it into account. Applying it would not help either: the NodOn SIN-2-RS-01, the only D2-05 product in the catalog, ignores an instruction to go to a position with the mode "up first" and does not move. For a cover that supports it, `SetCoverPositionAndAngle` still has `repositioning_mode`.
- **Every instruction starts with what it asks for**, as `SetFanSpeed` and `QueryActuatorStatus` did. The members and values of `Action` have the same names, e.g. `Action.OPEN_COVER` (`"open_cover"`) for `OpenCover`; the entity IDs `learn_telegram` and `learning_toggle` are unchanged:
  - `CoverOpen`, `CoverClose` and `CoverStop` are now `OpenCover`, `CloseCover` and `StopCover`.
  - `CoverSetPositionAndAngle`, `CoverQueryPositionAndAngle` and `CoverSetParameters` are now `SetCoverPositionAndAngle`, `QueryCoverPositionAndAngle` and `SetCoverParameters`.
  - `LearnTelegram` is now `SendLearnTelegram`, and `LearningToggle` is `ToggleLearning`.
  - `CentralSwitch`, `CentralDim` and `CentralDimOff` keep their names, which are those of the central command.
- **D2-01 types with one channel have entities without `ch1_`**: D2-01-00 to D2-01-0F have `switch` or `light`, `error_level`, `energy` and `power` instead of `ch1_switch` etc., as D2-05 with one channel has `cover`. Types with several channels keep `ch1_`, `ch2_`, … The telegrams sent are the same.
- **`SetSwitchOutput` is now `SetActuatorOutput`**, like `QueryActuatorStatus` and `QueryActuatorMeasurement`: it is for the switches and the dimmers of D2-01. `Action.SET_SWITCH_OUTPUT` is `Action.SET_ACTUATOR_OUTPUT`, with the value `"set_actuator_output"`, and the module `semantics/instructions/switch.py` is `semantics/instructions/actuator.py`.
- **Its parameter `dim_value` is now `dim_mode`**: it says how the actuator goes to the output value (at once, with a dim timer, or stop dimming), while `dim_value` of `CentralDim` is a percentage.
- **Times in instructions are in seconds**, as `ramp_time` of `CentralDim` already was. The telegrams sent are the same:
  - `time` of `CentralSwitch` was in steps of 0.1 s and is now in seconds, e.g. `time=5` instead of `time=50`. As the name is the same, code that sets it must be changed by hand.
  - `vertical_run_time_ms` and `rotation_time_ms` of `SetCoverParameters` are now `vertical_run_time` and `rotation_time`, e.g. `vertical_run_time=60` instead of `vertical_run_time_ms=60000`.
- **A button counts as held after 0.5 instead of 0.4 seconds** by default: some slower clicks were reported as `held`. The config entity `hold_threshold` still sets another time for a device.
- **Two names in `Gateway` fit the others**:
  - `start_learning(sender_id=...)` is now `start_learning(sender=...)`, as the parameter is called everywhere else.
  - `add_esp3_send_callback()` is now `add_esp3_sent_callback()`: it reports the packets that were sent, as `add_esp3_received_callback()` those received.

### New features
- **A cover is `opening` or `closing` as soon as it answers an instruction**: `cover_state` followed only from changes of the position, so it told a movement only with the first position on the way, for the NodOn SIN-2-RS-01 up to 3 seconds after the instruction. This cover answers each instruction at once with its current position, which was even reported as `stopped`. The observer of a cover now knows the instructions sent to it: a position within 2 seconds after `OpenCover`, `CloseCover` or `SetCoverPositionAndAngle` gives the direction to the target. If the cover then does not move, its state at rest (`stopped`, `open` or `closed`) follows after 10 seconds. A cover that does not answer is not reported to move. The movement now also ends with the position the cover was sent to, instead of when the next one is overdue. With a `repositioning_mode` or `lock_mode`, the state follows from the positions only, as before.
- **`Entity.for_observable()` creates a read-only entity for a single observable**: `Entity.for_observable(Observable.TEMPERATURE)` is an entity `"temperature"`; `id` gives another ID, e.g. `"supply_voltage"` for `Observable.VOLTAGE`. The entities of the profiles are unchanged.
- **`Gateway.learning_sender_options()` returns `SenderOption`s**, named tuples with `value`, `address` and `devices`. They are still tuples, so code that unpacks them needs no change.
- **The modes of the instructions have names**: `CoverRepositioningMode` and `CoverLockMode` for `repositioning_mode` and `lock_mode` of `SetCoverPositionAndAngle`, `CoverAlarmAction` for `alarm_action` of `SetCoverParameters`, `ActuatorDimMode` for `dim_mode` of `SetActuatorOutput` and `FanRoomSizeReference` for `room_size_reference` of `SetFanSpeed`, e.g. `lock_mode=CoverLockMode.UNBLOCK` instead of `lock_mode=7`. The numbers are still accepted, and become the members of the enums.
- **Observers are told the instructions sent to their device**: `Observer.notify_instruction()` and `Observer.notify_instruction_result()`, which do nothing by default.

### Bug fixes
- **The second of two quick clicks is no longer lost when it arrives only through a repeater**: both presses are the same telegram, so if the first was received directly, the second was dropped as its repeated copy. A release could be lost in the same way, so that a click was reported as `held`. The same could happen to any device that sent the same telegram twice within 2 seconds with a different one in between. Once a device has sent a different telegram, such as the release, only what arrives within 0.15 seconds after the original now counts as its copy.
- **A telegram that arrives only through several repeaters is no longer reported several times**: copies were recognised only if the telegram was also received directly. Now the same telegram received through a repeater within 0.15 seconds after the first is a copy, too.
- **D2-01 types without metering no longer list `query_actuator_measurement`**: `EEPSpecification.encoders` and the list of supported devices had it for 16 types without an entity that takes it, so the gateway refused it anyway.
- **A cover that is stopped is no longer reported as moving**: a cover stopped before it had sent a position on the way answered with a changed position, which was taken for the start of a movement, so it was `closing` or `opening` for 10 more seconds. A position within 2 seconds after `StopCover` now gives `stopped` (`open` or `closed` at an end position), and a moving cover that does not answer `StopCover` is `stopped` after 2 seconds.
- **A cover that seldom sends its position no longer seems to stop on the way**: a moving cover was reported as `stopped` when it sent no position for 1.5 seconds. The NodOn SIN-2-RS-01 sends one only every 10 % of the way, about every 3 seconds, so its `cover_state` alternated between `opening` or `closing` and `stopped` during the whole movement. The time now follows the cover: 1.5 times the longest interval between two positions of the movement, but at least 1.5 seconds, and 10 seconds after the first position, when the interval is not known yet. So a cover that is stopped on the way, e.g. with a wall switch, may be reported as `stopped` later than before. `COVER_WATCHDOG_TIMEOUT` is now the time after the first position, 10 instead of 1.5.

## [0.23.0] — 2026-12-27

### Breaking changes
- **`set_device_config()` and `set_gateway_config()` take only the config entities of the device or the gateway, and only their valid values**: `set_device_config()` took any key, e.g. a value an integration kept for itself, and checked the value only for a config entity of the device's EEP. So a `sender_slot` such as `"abc"` or `5` was taken, and the device silently lost its sender. `set_gateway_config()` took any key and any value, so that e.g. `learning_timeout="abc"` failed only when learning was started. Both now raise `ValueError` for a key that is not one of the config entities `device_spec()` or `gateway_entities` gives, and for a value that is not one of its options or within its range; the config is then unchanged. `add_device(config=...)` still keeps the default for an invalid value and logs a warning, as a stored value from another version must not keep a device from being added.
- **`send_command()` sends an instruction only to an entity of the device that takes it**: `Instruction.entity_id` was not checked: for D2-01 and D2-05, `"ch3_…"` went to channel 3 also of a device with one channel, `"ch1_error_level"` was taken for `SetSwitchOutput` as only its `ch1` was read, and any other text meant all channels; and an action needed only an encoder of the EEP, so a D2-01 without metering took `QueryActuatorMeasurement`. `send_command()` now raises `ValueError` before sending anything if no entity of the device takes the instruction's action, or if `entity_id` is neither `""` (the device as a whole, e.g. all channels) nor the ID of one of the device's entities in `device_spec()` that takes the action. The light of the Eltako dimmers (`A5-38-08.ELTAKO`, `A5-38-08.ELTAKO.FSUD`) now lists `central_switch`, which it took already.
- **Every dimmer is a light that reports whether it is on and its output value**: a channel of the dimming D2-01 types (D2-01-00, 02, 03, 04, 05, 08, 09 and 16) was two entities, a switch `ch<n>_switch_state` (taking `SetSwitchOutput`) and a read-only sensor `ch<n>_output_value`, so an integration could only switch it. Each channel is now one entity `ch<n>_light`, which takes `SetSwitchOutput`; `ch<n>_switch_state` and `ch<n>_output_value` are removed for these types, and the switching types keep their switch (see the next entry). The light of every dimmer (`ch<n>_light` of D2-01, `light` of A5-38-08 and of the Eltako dimmers `A5-38-08.ELTAKO` and `A5-38-08.ELTAKO.FSUD`) now reports `switch_state` beside `output_value`, both in one observation, as a light in Home Assistant has both (`is_on`, `brightness`): an Eltako dimmer reports its dimming value also while it is off (`02 32 00 08`: 50 %, off), and one below its `min_brightness` is on at 0 %, so whether it was on did not follow from `output_value`. The diagnostic entity `dimmer_state` of the Eltako dimmers, which reported that, is removed. `Entity.entity_type` gives `DIMMER` for an entity that is switched and reports `output_value`, and `pass_through_factory()` takes further observables of the same entity (`more_observables`). D2-01 output values of 101 to 126, which the profile does not use, now give no switch state either. Device catalog: the `PERMUNDO/PSC234` (D2-01-09) gets `ch1_light` too.
- **Actuator entities are named after what they are, and `EntityType.BUTTON` is `EntityType.EVENT`**: the channels of the switching D2-01 types are `ch<n>_switch` instead of `ch<n>_switch_state`, and the valve of A5-20-01 is `valve` instead of `valve_position`, as the other actuators are `switch`, `light`, `cover`, `fan` and `climate`; the observables stay `switch_state` and `valve_position`. `EntityType.BUTTON` (`"button"`), the events of a physical button, is renamed `EntityType.EVENT` (`"event"`): they are what Home Assistant calls an `event`, while what it calls a `button` is a `TRIGGER`. Code that selects these entities by `EntityType.BUTTON`, or by its value `"button"`, has to use `EntityType.EVENT` (`"event"`) now.

### New features
- **The slat angle range of an A5-38-08 blind is configurable**: command 7 carries the slat angle from −180° to 180°, and the profile leaves the range to the blind, but `angle` 0–100 % covered only 0° to 90°; other angles gave no value. The new config entities `start_angle` and `end_angle` (−180° to 180°, in steps of 2°) give the angles at 0 % and 100 %, and `angle` is scaled linearly between them, for the status and for `CoverSetPositionAndAngle`, as Home Assistant scales a tilt position between its start and end angle. Their defaults, 0° and 90°, keep the scale as it was. They are the angles of the profile, whose 0° the profile does not define, so they are not Home Assistant's `tilt_start_angle` and `tilt_end_angle` (slat inclination, 0° = open).

### Bug fixes
- **The sender choices offer only the slots of the base ID**: for the highest base ID FF:FF:FF:80, the choices of the config entities `sender_slot`, `learning_sender` and `default_sender` included `"127"`, which the gateway refuses, as its address would be the broadcast address. They now end with `"126"`, as `learning_sender_options()` already did. Before `start()`, while the base ID is not known, they offer `"0"`–`"127"` as before.
- **`SetSwitchOutput` refuses values that D2-01 does not use**: an output value of 101 to 126 or a dim value of 5 to 7 was sent as it was, although the profile marks them as not used, and values beyond the fields raised a `ValueError` only when the command was encoded. `SetSwitchOutput` now raises a `ValueError` when it is created, for an output value other than 0 to 100 or 127 (not applicable, e.g. with dim value 4 to stop dimming), and for a dim value other than 0 to 4.
- **A5-10-1B and A5-10-1E report the illumination, not the supply voltage, as illumination**: the illumination was read from DB3, which holds the supply voltage; the profiles give it in DB2 (0 to 250 for 0 to 1000 lx, 251 over range). `illumination` now comes from DB2, and the supply voltage stays `voltage`.
- **A rocker value that names no button of F6-02 is no button press**: R1 and R2 have 3 bits, of which F6-02 uses 0 to 3. A press with 4 to 7 gave button events for an entity `Unknown(4)` to `Unknown(7)`, which the device does not have; such a press is now ignored, and a second action with such a value adds no press. F6-03 keeps its buttons c and d.
- **Eltako dimmers report no cover**: `A5-38-08.ELTAKO` and `A5-38-08.ELTAKO.FSUD` took over the cover observer of the generic profile, so a telegram with command 7 (blinds) gave observations of an entity `cover`, which a dimmer does not have. They now report their light and their output only.
- **The set point mode of A5-10-20 and A5-10-21 is decoded with the texts of the profile**: `EEPMessage.decoded["SPM"]` named the modes "Auto", "Auto+User", "Override" and "User"; the profiles name them "Room temperature defined by SP", "Frost protection" and "Automatic control", and 3 is reserved (now `Unknown(3)`). The set point counted only in mode 0 already, as the profiles say.
- **A large chunk from the serial port is parsed whole**: once more than 4096 bytes had come in, the ESP3 receive buffer was cleared before it was parsed, with the valid packets in it, e.g. the bytes a network module (`socket://`) passes at once after a stall. The chunk is now parsed whole. A header that announces a packet longer than 4096 bytes is taken for a false sync byte and skipped at once, instead of holding back the packets after it until the buffer was full.
- **A module whose description is not ASCII starts**: a byte of the application description that is no ASCII character made `start()` fail with a `ConnectionError`. It now becomes U+FFFD in `VersionInfo.app_description`.
- **One answer at a time for a device that listens only after sending** (A5-20-01): each telegram naming the device as sender queued another send of the kept command, also forged ones. While an answer is queued or being sent, further telegrams of the device get none of their own.
- **Instructions refuse values outside their ranges when they are created**: D2-05 and A5-38-08 clamped wrong values silently (a position of −5 was sent as 0, a dimming value of 150 as 100, a ramp time of 300 as 255, a `CentralSwitch` time beyond 65535 as 65535), D2-05 sent reserved values of `repositioning_mode`, `lock_mode` and `alarm_action` as they were, `SetFanSpeed` sent the unused speeds 101 to 252, and A5-20-01 refused wrong values only when the command was encoded. Every instruction now raises `ValueError` when it is created, for a value outside the range its docstring gives, a wrong type (e.g. `True` or `50.5` for a whole number) or a flag that is not `True` or `False`: `CentralSwitch`, `CentralDim`, `CoverSetPositionAndAngle`, `CoverSetParameters`, `SetFanSpeed`, `SetSwitchOutput`, `QueryActuatorMeasurement`, `SetValvePosition`, `SetValveSetpoint` and `SetValveService`. What depends on the profile or the device's config is still refused by `send_command()`, e.g. a position that A5-38-08 cannot keep.
- **Observations only of entities the device has**: `Observation.entity` is meant to be one of the device's entities, but a D2-01 actuator derives the entity from the channel in its status telegram, so a status of a channel the device does not have gave observations of entities such as `ch10_switch_state`, and one of its input channel (0x1F) of `ch32_switch_state`. The gateway now emits only observations of entities in the device's `device_spec()` and drops the others; the telegram still counts for `rssi`, `last_seen` and `telegram_count`.

### Internal / maintenance
- **ruff checks for unused imports and variables**: the pyflakes rules (F) run in CI and the pre-commit hook; the 10 places they found are fixed.
- **The unused definitions of D2-01's extended commands are removed**: the telegrams for the dimming limits (CMD 0xF) were defined but never decoded, as the handler chooses a telegram by the command ID alone; such a telegram is still ignored. Their decoding is on the roadmap. `EEPSpecification.ecid_size` and `ecid_offset` stay for it; no EEP sets them now.

## [0.22.1] — 2026-12-23

### New features
- **`Gateway.teach_in()` teaches the gateway in at an Eltako actuator and waits for its answer**: it sends the learn telegram as `send_command(address, LearnTelegram())` does and returns a `GatewayTeachInResult`: `ACKNOWLEDGED` (the actuator's 4BS acknowledgement, or its MSC status "ID learned" with an ESP3 module), `REJECTED` (MSC "teach-in not accepted"), `NO_ANSWER` (none within the timeout, or the gateway stopped or the device was removed meanwhile), `SENT` (a profile without an answer to wait for) or `NOT_SENT` (the module refused the learn telegram). The new profile flag `EEPSpecification.acknowledges_teach_in` marks the profiles whose devices answer: the Eltako relays (`A5-38-08.ELTAKO.FSR`) and dimmers (`A5-38-08.ELTAKO`). The shutters (`A5-3F-7F.ELTAKO.FSB`) and the FSUD get `SENT`, as their answer has not been seen yet. Contributed by eltakoal (#56).
- **`SendResult.confirmed` and `SendResult.refused`**: whether the module answered that it took the telegram, or answered with an error, so that the telegram was not sent. Without a response in time, both are False, as the module may have sent it.
- **Device catalog: 17 more Eltako pushbuttons and handheld transmitters** (F6-02-01): the frameless pushbuttons for other countries' switch ranges (`ELTAKO/FT55EL`, `ELTAKO/FT55ES`, `ELTAKO/FT55RS`, `ELTAKO/FT4B`, `ELTAKO/FT4BI`, `ELTAKO/FT4BO`, `ELTAKO/FT4CH`, `ELTAKO/FT4CH+2P`), `ELTAKO/FT55R` for Busch-Jäger frames, the mini pushbuttons `ELTAKO/FMT55-2` (only the rocker b0/b1) and `ELTAKO/FMT55-4`, `ELTAKO/F4PT55E`, the inserts `ELTAKO/FTE215` and `ELTAKO/FTE215B`, and the handheld transmitters `ELTAKO/FHS8`, `ELTAKO/FHS8B` and `ELTAKO/FF8`, which have two radio modules with a sender ID each and are added as two devices. Contributed by eltakoal (#59).

## [0.22.0] — 2026-12-21

### Breaking changes
- **The acceleration status of D2-14-40 and D2-14-41 is `vibration`, and `acceleration_status` is removed**: the field tells whether the change of the acceleration exceeded a threshold set in the device since the previous telegram, not why the telegram was sent; the manual of the STM 550 (also inside the Eltako FMS55ESB and FMS55SB) lists it as "above / below threshold", like the vibration detector of A5-14-05 that the same sensors can send instead. `acceleration_status` passed on the profile's values (`periodic_update`, `threshold_1`, `threshold_2`), which an integration had to turn into a state itself. It is now the existing observable `vibration` (True = threshold 1 or 2 exceeded, False = none exceeded, Home Assistant's device class `vibration`) on the entity `vibration`, the same as for A5-14-05. Which threshold was exceeded stays in `EEPMessage.decoded`, now with the profile's texts (`Periodic update`, `Threshold 1 exceeded`, `Threshold 2 exceeded`).
- **`signal_entities` is now `additional_entities`**: `add_device(signal_entities=...)` and `Device.signal_entities` are renamed to `additional_entities`, which takes the same IDs and also the optional entities of the EEP (see the next section). An application that stores the IDs of the entities a device got from SIGNAL telegrams passes them to `add_device(additional_entities=...)`; the IDs stay the same.
- **`Device.capabilities` is now `Device.observers`**: the field holds the observers of the device; its name dated from the module `capabilities`, which became `semantics`. `Device` objects are created by `add_device()`, so this matters only to code that reads the field.
- **`DeviceSpec.gateway_entities` is removed**: for a sender-addressed device without a learn telegram, it held copies of the gateway's `learning_toggle` and `learning_remaining`, which an integration showed on the device's page. Every such device thus had entities that controlled and showed the one learning mode of the gateway, not the device's own teach-in. The learning mode is in `gateway.gateway_entities`.

### New features
- **A5-12 meters report every channel and tariff, each on an entity of its own**: a meter sends a reading for each of its measurement channels (A5-12-00) or tariffs (A5-12-01 to 03), 0 to 15, but only channel or tariff 0 was reported; the others were dropped, as they would have overwritten it. Channel or tariff 0 keeps its entity (`counter`, `energy`, `gas_volume`, `water_volume`); each other one is an entity of its own, numbered from 1 like the channels of other profiles: raw channel 1 is `ch2_counter` and `ch2_counter_rate`, raw tariff 1 is `tariff2_energy`, `tariff2_gas_volume` or `tariff2_water_volume`. The profile does not say how many channels or tariffs a meter has, so a device gets such an entity when it first reports it (see the next entry). The current value of a tariff meter stays one entity (`power`, `gas_flow`, `water_flow`), as the value of the active tariff. `EEPMessage.values` now has the reading of every channel and tariff, not only of 0. Eltako's meters have variants of their own, see below.
- **Entities a device gets when it first reports them, for EEPs too**: `EEPSpecification.optional_entities` declares entities a device of the EEP has only once it reports them, such as the further channels of a meter. The gateway adds such an entity at its first observation and tells `add_device_entity_added_callback()`, as it did for the readings of SIGNAL telegrams; `device_spec()` includes it from then on. `add_device()` takes the IDs of all these entities with `additional_entities`, and `Device.additional_entities` holds them.
- **An Eltako variant of A5-12-01 for the FASWZ** (`A5-12-01.ELTAKO.FASWZ`): the FASWZ-16A uses the tariff field for the direction, tariff 0 for consumption and 1 for delivery. Its delivered energy is the new entity `delivered_energy`, its power while it delivers is negative, and its serial-number telegram (DB0 `0x8F`), which the generic profile reports as a power of 1179.648 W, gives no value. The catalog entry `ELTAKO/FASWZ-16A` uses the variant. Its teach-in is that of Eltako's other meters, so a FASWZ added by teach-in gets `A5-12-01.ELTAKO` (next entry), where its delivered energy is `tariff2_energy`. The pass-through observer has a new option, `entity_id_names`: entity IDs by raw value of `entity_id_field`. Tested with telegrams captured from a FASWZ-16A; its power while delivering (`0x1C`) rests on Eltako's telegram document. Contributed by eltakoal (#55).
- **An Eltako variant of A5-12-01 for Eltako's meters** (`A5-12-01.ELTAKO`): the readings and power of the normal and the off-peak rate, as in the generic profile (the off-peak reading on `tariff2_energy`, once reported); the serial-number telegram (DB0 `0x8F`) and any tariff but 0 and 1 give no value. It is the profile of an Eltako meter that teaches in: a meter registered as generic A5-12-01 that teaches in again during a learning session moves to it, with the same entity IDs. Device catalog: `ELTAKO/FWZ12-65A`, `ELTAKO/FSS12`. Contributed by eltakoal (#57).
- **Device catalog: the Eltako FKS-SV** (`ELTAKO/FKS-SV`), a valve actuator for radiators (A5-20-01). It teaches in with the manufacturer ID of PMDM, not Eltako's, so a teach-in gives it the generic A5-20-01; one added as the FKS-SV keeps that product when it teaches in again. Contributed by eltakoal (#58).
- **`EEP.generic`**: the EEP without manufacturer and variant, e.g. `A5-30-03` for `A5-30-03.ELTAKO.FSM60B`.

### Bug fixes
- **The `sender_slot` of a device added before `start()`**: such a device gets the default sender with its first command, but its `sender_slot` config stayed `auto` instead of naming the slot, unlike a device added after `start()`.

### Internal / maintenance
- **A snapshot of the entity IDs of every device type**: integrations build unique IDs from them (Home Assistant: the device address and the entity ID), so a renamed or removed entity ID orphans the entity there. `tests/test_entity_ids.py` compares the entity IDs a device of each type gets, including the entities every device has and those that SIGNAL telegrams or the optional entities of its EEP add, with `tests/entity_ids.json`, and lists what was removed and what was added. After a deliberate change, `UPDATE_ENTITY_IDS=1 python -m pytest tests/test_entity_ids.py` updates the snapshot; IMPLEMENT_EEP.md says so.
- **The gateway is split into smaller parts**: recognising own telegrams echoed by a repeater and repeated copies of received ones moved from `Gateway` into `DuplicateFilter` (`protocol/erp1/duplicate_filter.py`), unchanged, with tests of its time and size bounds. A learning session is one `LearningSession` (`learning_session.py`) instead of seven fields of the gateway, UTE and 4BS teach-in choose the EEP and a device's sender the same way, and the gateway sends its responses and answers through one method. The public API of `Gateway` stays as it is.

## [0.21.0] — 2026-12-21

### Breaking changes
- **One observable for all button events, and each button entity declares the events it reports**: `button_gesture` (D2-03-0A) is merged into `button_event`, whose values are now `pressed`, `clicked`, `double_clicked`, `held` and `released`; their meaning is the same for every button. The new field `Entity.possible_enum_values` lists, for an observable of kind `ENUM`, the values the entity reports, and every button entity sets it for `button_event`: `pressed`, `clicked`, `held` and `released` for the buttons of rocker switches and F6-01-01 (`PRESS_RELEASE_EVENTS`), `clicked`, `double_clicked`, `held` and `released` for D2-03-0A, and `pressed` for the occupancy buttons. An `ENUM` observable that an entity does not list there can take all of its values. The new method `Entity.possible_values(observable)` gives the values an entity can report, in the order of `Observable.possible_values`; integrations take a button's event types from it instead of from the observable.
- **The occupancy buttons are reported as button presses, and `occupancy_button` is removed**: the occupancy button of A5-08-01 to 03 and of the A5-10 room operating panels 01, 05, 08, 0C, 10, 13, 16, 17 and 18 to 1F was the binary value `occupancy_button`, which stayed "pressed" until the panel's next telegram, often minutes later. It is now `button_event` with the value `pressed` on the entity `occupancy_button`, whose entity type is now `BUTTON`: each telegram with the button pressed gives a press, and a released button gives none. A5-10-18 to 1E report the press only while the panel enables the button ("occupancy enable/disable"); before, they also reported it while the panel said to ignore it. A5-10-1F also reports its unoccupancy button, on the entity `unoccupancy_button`. The occupancy of A5-10-23, which is a state, is now `occupancy` (True = occupied) on the entity `occupancy`. For profiles, `EEPDataField` has the new `observable_values`: the observable's value for each raw value, where the texts of the field's enumeration are not its values.
- **The set point of the A5-10 room operating panels is `setpoint`, the position of the dial in %**: `set_point` reported the raw value, 0 to 255 for most panels but 0 to 63 for A5-10-15 and 16, so the same value meant different positions. It is now `setpoint` (%, 0 = the dial's minimum, 100 = its maximum; what it sets is up to the controller) on the entity `setpoint`, for A5-10-01 to 06, 0A, 10 to 12, 15, 16, 1F and 20 to 23. A5-10-20 and 21 report it only in set point mode 0 ("room temperature defined by SP"), not in frost protection or automatic control. `temperature_setpoint` (°C) of A5-10-18 to 1A and the Eltako variants is unchanged.
- **The position of a cover counts as Home Assistant counts: 0 = closed, 100 = fully open**: D2-05 and A5-38-08 count 0 % = up (open) and 100 % = down (closed), and `position` passed that on, so an integration had to turn it around. `position` and `CoverSetPositionAndAngle.position` now count the other way round, for reading and for sending; `CoverOpen` and `CoverClose` are unchanged. A rising position is now `opening`. `angle` stays as the device counts it, as the profiles do not say which end is open.
- **The daylight a sensor detects is `daylight`, no longer `day_night`**: the weather station A5-13-01 and the Eltako FHD60SB twilight switch (A5-38-08.ELTAKO.TF) reported it as `day_night` (True = day), like the day/night switch of the A5-10 room operating panels, which is a mode the user sets. They now report the new observable `daylight` (True = daylight, Home Assistant's device class `light`) on the entity `daylight`. The panels' switch stays `day_night`.
- **`counter_rate` is in `1/s`**: the current value of an A5-12-00 counter had no unit, like the counter's reading, so the two could not be told apart by their unit. It is now in counts per second, as the profile gives it.
- **The values of `pilot_wire_mode` are lowercase**: `off`, `comfort`, `eco`, `anti_freeze`, `comfort_1` and `comfort_2` instead of the profile's texts (`Off`, `Anti-freeze`, `Comfort-1`, …), so that they can be Home Assistant's translation keys. `EEPMessage.decoded` keeps the texts.
- **The Eltako switching relays are switches**: the entity `switch` of A5-38-08.ELTAKO.FSR (FSR61, FL62, FR62, FLC61NP and their variants) had the entity type `BINARY`, as only `SET_SWITCH_OUTPUT` counted as switching. `CENTRAL_SWITCH` now counts too, so its entity type is `SWITCH`. The dimmer of A5-38-08, which also takes `CENTRAL_SWITCH`, stays `DIMMER`.
- **`ScalarObserver` is now `PassThroughObserver`, and `scalar_factory` is now `pass_through_factory`**, in the module `enocean_async.semantics.observers.pass_through` (was `.scalar`): the observer passes on the value of one observable unchanged, whatever its kind (scalar, binary or enum, not only scalars), and keeps no state, unlike the cover and button observers. Only profiles defined outside the library need the new names.
- **Units spelled as Home Assistant spells them**: `tvoc_mass` is in `μg/m³` with the Greek mu (U+03BC) instead of the micro sign (U+00B5), and `gas_flow` and `water_flow` are in `L/s` instead of `l/s`, so that `Observable.unit` passes Home Assistant's check of the units of a device class.

### New features
- **A5-10-20 and A5-10-21 report a low battery** ("battery change needed") as `battery_low` on the entity `battery_low`.

### Improvements
- **The fan stage entity of the A5-10 panels offers only the stages of its panel**: it declares them in `possible_enum_values`, so `Entity.possible_values(Observable.FAN_STAGE)` gives `auto` and `0` to `3` for A5-10-01, 02, 04, 07, 08, 09, 1F, 22 and 23, and all eight stages for A5-10-18 to 1E, instead of all eight for every panel.

### Bug fixes
- **D2-01 reports energy in Wh and power in W, whatever unit the device sends**: the measurement was passed on in the device's unit (Ws, Wh or kWh; W or kW), while `energy` is in Wh and `power` in W, and an `Observation` carries no unit. A device that sends kWh was reported 1000 times too small.
- **A button is released by the timeout only after a hold**: the release timeout counted from the press, so a `release_timeout` shorter than the `hold_threshold` reported `released` without `held`, and the hold was never reported. It now counts from the hold; with the defaults, a held button without a release telegram counts as released 10.4 s after the press instead of 10 s.
- **A cover's first position after a stop is no movement**: a stopped observer (device removed or gateway stopped) kept the cover's last position, so after a restart the first report was compared with it and gave `opening` or `closing` for a cover that had not moved. It now forgets the position; the movement shows from the second report on.
- **A dimmer's brightness stays between 0 and 100 %** (A5-38-08 and its Eltako variants): `output_value` is counted from `min_brightness` to `max_brightness`, and a dimmer below or above them, e.g. dimmed by a wall switch, gave a negative value or one above 100 % (min 20 % and the dimmer at 10 % gave −12.5 %). It is now 0 % below min and 100 % above max; `dimmer_output` still gives the dimmer's own value.
- **A5-10-1F reports the set point and the temperature only while the panel says they are present**: it followed the panel's flag for the fan speed, but not those for the set point and the temperature, and reported them also when absent.

### Internal / maintenance
- **The contract tests for Home Assistant cover the device API**: besides what core's EnOcean integration uses today, they pin the device API that the planned extensions of the integration use: the IDs of device types stored in config entries, the observables mapped to sensors, binary sensors and events with their units and values, adding and removing devices, observations, entities added from SIGNAL telegrams, sender slots and the result of a command.
- **Tests check the values of named sets in every profile**: `observable_values` only on fields of an `ENUM` observable, without `true_values`, with values the observable declares and raw values its enumeration lists; the texts of an `ENUM` field without `observable_values` are values the observable declares; and random telegrams give declared values in `field_values` too, not only in `values`.

## [0.20.10] — 2026-12-20

### New features
- **A5-07-02 occupancy sensors**: `motion` on the entity `motion` (the PIR status, one bit; "uncertain of occupancy status" is False, and a device need not send it) and the supply voltage as `voltage` on the entity `supply_voltage` (0 to 5 V; the error codes 251 to 255 give no value).
- **A5-14-01 to A5-14-04 and A5-14-06 multi-function sensors**: the supply voltage as `voltage` on the entity `supply_voltage` (0 to 5 V; the error codes 251 to 255 give no value), and as far as each type sends them: the contact as `contact_state` (True = open; A5-14-01 to 04), `vibration` (A5-14-03, 04 and 06) and `illumination` (0 to 1000 lx; over range and the reserved values give none; A5-14-02, 04 and 06).

## [0.20.9] — 2026-12-19

### New features
- **A5-04-04 temperature and humidity sensors** (−40 °C to +120 °C in 12 bits, 0 % to 100 %): `humidity` and `temperature`, in the steps of 0.5 % and 0.1 K that the profile gives, so the highest values are 99.5 % and 119.9 °C; the reserved values give no reading.
- **A5-30-02 single input contacts**: `contact_state` on the entity `contact_state` (True = open).
- **A5-09-08 and A5-09-09 pure CO2 sensors** (0 to 2000 ppm): `co2`. The power failure detection of A5-09-09 is decoded, but has no observable.
- **The family D2-14-00…24 of indoor and outdoor sensors** (25 profiles): `temperature` (0 to 50 °C in 9 bits; −40 to +60 °C for the outdoor sensors D2-14-20…23), `humidity`, `illumination` (0 to 100,000 lx), `co2` (0 to 2000 ppm; 0 to 5000 ppm for D2-14-0C) and `tvoc` (0 to 1150 ppb), as far as each member sends them, and three new observables: `voc_co2_equivalent` (ppm; VOC as an estimated CO2 equivalent, 0 to 2000 ppm), `atmospheric_pressure` (hPa; 600 to 1100 hPa in steps of 1 hPa, as the pages of D2-14-0F, 1C and 1D give, while the table of the family's parameters gives 600 to 1000 hPa) and `occupancy` (True = occupied; the presence detector of D2-14-10, whose "not detectable" and error give no value). The energy storage status and the buttons A and B are decoded, but have no observable. The error and reserved values of a sensor give no reading.
- **D2-14-53 and D2-14-54 leak detectors**: `water_detected` (True = leak; a leak sensor error gives no value), and for D2-14-54 also `temperature` (0 to 50 °C) and `humidity`. The past leak detection (a leak since it was reset on the device) is decoded, but has no observable.
- **F6-02-03 light control switches** (application style 1): their four codes (automatic mode, manual mode toggle, dim up, dim down) are the codes of the buttons A0, AI, B0 and BI of F6-02-01, and are reported as `button_event` of `a0`, `a1`, `b0` and `b1`.
- **F6-03-01 and F6-03-02 rocker switches with 4 rockers** (application styles 1 and 2): `button_event` on the entities `a0`, `a1` … `d0`, `d1`, with a second button at the same time as for F6-02. A U-message (NU = 0 in the status) gives the number of buttons pressed, not which ones: its press is ignored, and its release ends the press of the buttons that are pressed.
- **A5-30-04, A5-30-05 and A5-30-06 digital inputs**:
  - **A5-30-04** (3 digital inputs and an 8-bit value): the inputs and the value are decoded but have no observable, as for A5-30-03, since the profile leaves their meaning to the application.
  - **A5-30-05** (single input contact with a battery monitor): the supply voltage (0 to 3.3 V) as `voltage` on the entity `supply_voltage`. The profile has no field for the state of the input; the signal type (normal or heartbeat) and the index are decoded.
  - **A5-30-06** (single contact with retransmission and heartbeat): `contact_state` on the entity `contact_state` (True = open), from event and heartbeat telegrams alike. The index, the telegram type and the retransmission counter are decoded.
- **F6-05-02 smoke detectors**: the new observable `smoke_detected` (True = smoke) on the entity `smoke_detected`, and `battery_low`. The "Energy LOW" message sets `battery_low` and gives no smoke state; the alarm messages give the smoke state and clear `battery_low`, so that it ends after the battery has been changed (the profile gives no battery state with them).
- **F6-04-01 key card switches**: the new observable `key_card_inserted` (True = card inserted) on the entity `key_card_inserted`; any data byte other than 0x70 (inserted) and 0x00 (taken out) gives no value.
- **A5-14-07 and A5-14-08 dual door contacts**: the door as `contact_state` (True = open), the lock as the new observable `unlocked` (True = unlocked, as Home Assistant's binary sensor `lock` is on when unlocked), the supply voltage as `voltage` on the entity `supply_voltage` (0 to 5 V; the error codes 251 to 255 give no value), and for A5-14-08 the vibration as `vibration`.
- **A5-13-08 rain sensors**: the rainfall as the new observable `precipitation` (mm, accumulated since the device started; count × 0.6875 mm with the device's correction of up to ±3.9 %, as the profile gives it; a reserved correction gives no value), and `battery_low`.
- **D2-03-0A single push buttons**: the press as the device classifies it, as the new observable `button_gesture` (`clicked`, `double_clicked`, `held`, `released`) on the entity `button`, one event per telegram and with no timing of its own; the battery autonomy as the new observable `battery_level` (%, 1 to 100; other values give none). An entity with `button_gesture` is of the type `BUTTON`, like one with `button_event`.
- **A5-13-07 wind sensors**: the average and the maximum wind speed as `wind_speed` on the entities `wind_speed` and `wind_speed_maximum` (the profile gives 1 to 199.9 mph, converted to m/s), the wind direction as the new observable `wind_direction` in degrees (where the wind comes from, 0° = north; one of 16 compass points, so in steps of 22.5°), and the battery state as `battery_low`.

### Bug fixes
- **Rocker switches (F6-02) reported a button that was not pressed**: a U-message (NU = 0 in the status), which a rocker switch sends when 3 or 4 buttons are pressed at the same time, gives the number of buttons, not which ones, but it was reported as button `b0` pressed. Its press is now ignored; its release ends the press of the buttons that are pressed, as before.
- **Secrets of a network module's URL in log messages**: the gateway and `detect_serial_protocol()` put the port into their log messages and into the `ConnectionError` of a failed start, and so the key of an ESPHome serial proxy (`esphome://…?key=…`, also `password` and `noise_psk`) as well. These are now replaced with `REDACTED`.

### Improvements
- **Network modules documented**: the port can be the URL of a module behind a serial-to-network bridge such as ser2net (`socket://`, `rfc2217://`), which serialx opens; tested with an ESP3 module, including the detection. The README's new section "Network modules" says what the bridge needs; it also has a new section "Scope". serialx 1.12.0 or later is required (was 1.11.0).

## [0.20.8] — 2026-12-19

### New features
- **Eltako FTAF temperature controllers with their night setback**: new variant `A5-10-06.ELTAKO.FTAF` for the controllers that send the telegram of the FTR family with data byte 3 in use. It reports the set point and temperature as `A5-10-06.ELTAKO` does, the night setback (0 to 5 K in steps of 1 K) as the new observable `night_setback` on the entity `night_setback`, and the confirmations of the FTAF55ED's contact (0x70 on, 0x50 off) as `switch_state` on the entity `heating`; a night setback code that Eltako's telegram list does not give, and any other RPS telegram, give no value. Their teach-in names `A5-10-06.ELTAKO`, so the catalog entry has to be picked by hand. Device catalog: `ELTAKO/FTAF55ED` (no night setback: it has a night temperature of its own), `ELTAKO/FTAF55D`, `ELTAKO/FTAF65D` and `ELTAKO/FTR65HS` (no `heating`: no manual tells whether they confirm their contact). Tested with telegrams captured from a controller that was an FTAF55ED by its send behaviour; its confirmations rest on its manual. Contributed by eltakoal (#50).

### Improvements
- **A hold threshold of 0 means no hold**: as a `release_timeout` of 0 means no timeout, a `hold_threshold` of 0 now means no hold (the config entity's minimum is now 0 instead of 0.1). A press is then never `held`, its release telegram makes it `clicked`, and the release timeout does not apply, since it ends a hold. Contributed by eltakoal (#51).

### Bug fixes
- **The Eltako FS55E and FNSN55EB reported button events they did not send**: the FS55E's rocker stays where it is put and sends no release telegram, but each switching was reported as `pressed`, then `held` and, after 10 s, `released`. It now has a `hold_threshold` and `release_timeout` of 0, and reports one `pressed` per switching. A hand held at an FNSN55EB for longer than 10 s was reported as `released` by the timeout, and its real release telegram was then ignored; it now has a `release_timeout` of 0. With a lost release telegram, an FNSN55EB stays `held` until the next hand. Device catalog: `ELTAKO/FS55E`, `ELTAKO/FNSN55EB`. Contributed by eltakoal (#51).

## [0.20.7] — 2026-12-14

### New features
- **Config values per product in the device catalog**: a catalog entry can carry the config values of its product that differ from the defaults of its EEP (`DeviceType.config`, read-only). `add_device()` applies them, unless it is given other values, which still win; an invalid value given to `add_device()` falls back to the product's value. `device_spec()` shows them as the `default` of the config entities, so an integration that builds a setting from the spec starts from the value the device really has. Contributed by eltakoal (#42).
- **Entities a product does not have**: a catalog entry can name the entities of its EEP that its product does not have (`DeviceType.absent_entities`), because it never sends a value for them or only one that means nothing for it. `device_spec()` leaves them out, and the gateway passes on no observation of them, so an integration no longer creates entities that never get a value. Device catalog: no `supply_voltage` for the FB65B, FB55EB, FBHT55ESB in mode A5-07-01 and F4USM61B in mode A5-07-01, which mark it as not supported; no `illumination` for the F4USM61B in mode A5-08-01, which has no light sensor; no `tvoc` for the FLT58 and no `tvoc_mass` for the FLGTF55E; only the rocker b0/b1 for the F2T55E, F2T55EB, F2ZT55E, FHS2, FMH2, FMH2S, FS55E, FSM61, FASM60 and FSMTB, and only a0 for the FZS65. New entry `ELTAKO/F6T55EB/SECOND-ID` for the third rocker of the F6T55EB, which sends from a second sender ID with buttons b0 and b1 only. Contributed by eltakoal (#49).
- **SIGNAL telegrams: energy level, backup battery and harvester**: a device can send SIGNAL telegrams (RORG 0xD0) beside the telegrams of its EEP, which were dropped as an unknown RORG. They are now read, and three readings are reported, each on a diagnostic entity with a new observable: `energy_level` (remaining energy in %, 0 is the last message before power loss), `backup_battery_level` (in %) and `harvester_energy` (what the energy harvester delivers, `very_good` to `very_bad`). Reserved values and "no backup battery detected" give no reading. No EEP says whether a device sends them, so a registered device gets such an entity the first time it reports the reading: the new `add_device_entity_added_callback()` is told with the entity and the reading, `device_spec()` includes the entity from then on, and the reading follows as an observation. An application passes the IDs of these entities to `add_device(..., signal_entities=[...])` after a restart (kept as `Device.signal_entities`; unknown IDs are ignored with a warning); a re-teach-in keeps them. A SIGNAL telegram counts for `rssi`, `last_seen` and `telegram_count`, and `add_signal_received_callback()` passes on every SIGNAL telegram as a `SignalMessage`, also from unregistered senders. An ESP2 module (Eltako FAM-USB) passes SIGNAL telegrams as it does VLD and UTE (#45). Tested with telegrams captured from an Eltako FMS55ESB. Contributed by eltakoal (#46).
- **A5-20-01: commands for battery powered valve actuators**: A5-20-01 was decoded in the direction from the valve only; the gateway can now command it. `SetValvePosition` sets the valve position (0–100 %), and the controller regulates; `SetValveSetpoint` gives the valve a temperature set point together with the room temperature, and the valve regulates itself (send it again when the room temperature changes; the valve does not report its set point); both take the summer bit (`summer_mode`) and the inverted set point (`inverted`). `SetValveService` puts the valve into service mode, with a run to the mounting position, to 0 % or its initialisation. Out-of-range values and flags that are not `bool` are refused. Such a valve listens only right after it has sent, so the gateway keeps the command and sends it as the answer to each of the valve's telegrams, until another command replaces it: new profile flag `listens_only_after_sending`, and `send_command()` then returns a result with neither a response nor a duration. The command is kept in memory only; removing the device or changing its EEP drops it, and `change_base_id()` moves a sender given with it. The entity `valve_position` takes `SetValvePosition`, and the new entities `climate` and `valve_service` take the other two; new entity types `VALVE` and `CLIMATE`. Tested on an Eltako FKS-SV, through ESP3 and ESP2 modules. Contributed by eltakoal (#39).

### Improvements
- **A 4BS re-teach-in gives a device without a sender one**: a device that was added without a sender (e.g. from a configuration) and teaches in again with the same EEP gets one before the confirmation, its own slot if it is sender-addressed, so that it learns the sender its commands come from; e.g. a valve added before its teach-in. No callback reports it; it is in the device's config (`sender_slot`). Contributed by eltakoal (#39).

### Bug fixes
- **Eltako contacts were reported as released after 10 s**: a key card switch, position switch or a transmitter module with a contact wired in can stay closed for long, but its button was reported as `released` once the release timeout of its EEP (10 s) had passed, and the real release telegram was then ignored. These products now have a `release_timeout` of 0 and wait for their release telegram: device catalog `ELTAKO/FKF65`, `ELTAKO/FPE-1`, `ELTAKO/FSM61`, `ELTAKO/FASM60`, `ELTAKO/FSMTB` and `ELTAKO/F4USM61B` (factory setting). With a pushbutton wired into a transmitter module, a lost release telegram now leaves the button `held` until its next press; set a `release_timeout` for such a device. Contributed by eltakoal (#42).
- **A5-38-08 blinds commands went out as teach-in telegrams**: the commands of the central command for blinds (command 7: stop, open, close, drive to position) did not set the LRN bit, so an actuator took them for teach-in telegrams and did not move. They are now sent as data telegrams. They also asked the actuator not to report its new status (SSF=1, meant for global central commands), so a position stayed stale; they now ask for it.
- **A5-38-08 drove a blind fully open when no position was given**: `CoverSetPositionAndAngle` without a position sent position 0, i.e. fully open, although the instruction keeps the current position then. Command 7 cannot keep the position, so such a command now raises `ValueError` and sends nothing; without an angle it sends 0 %, as before, which is now documented.
- **Eltako dimmers ignored `switch_on=False`**: `CentralDim` with `switch_on=False` switched an `A5-38-08.ELTAKO` dimmer (and `A5-38-08.ELTAKO.FSUD`) on; it now switches it off (`02 xx xx 08`, as `CentralDimOff`). Tested on an Eltako FUD61NPN.
- **After a base ID change, the devices kept the senders of the old base ID**: `change_base_id()` changed the module's base ID, but the devices that send from one of its slots kept the old addresses, from which the module refuses to send, so commands and even the learn telegram to teach them in again failed. Their senders now move to the same slots of the new base ID, and a warning names the devices, which have to be taught in again, as they only know the old senders. A device on slot 127, which the base ID FF:FF:FF:80 does not have, loses its slot and gets a free one with its next learn telegram. The docstring of `change_base_id()`, which promised `True`/`False`, now says what it returns and raises.
- **Eltako dimmers accepted blinds commands**: `A5-38-08.ELTAKO` and `A5-38-08.ELTAKO.FSUD` took the blinds commands of the generic A5-38-08 profile, which a dimmer does not understand; `send_command()` now refuses them with `ValueError`.

### Internal / maintenance
- **Gateway tests**: teach-in, connection and reconnect, the commands sent (byte by byte, from the specifications), `gateway_command()` and `change_base_id()`; `gateway.py` from 76 % to 91 % line coverage.
- **Public roadmap**: `docs/ROADMAP.md`, linked from the README and CONTRIBUTING.md.

## [0.20.6] — 2026-12-13

### Bug fixes
- **The `learning_remaining` countdown skipped a second and ended early**: it rounded the remaining time down, so a learning session of 30 s reported 30, 28, 27 … 1, 0 and reported 0 for about the last second while learning was still active. It now reports every second down to 1, and 0 when learning ends.
- **Teach-in responses to devices of unlisted manufacturers carried manufacturer ID 0**: a bidirectional teach-in (UTE or 4BS) from a manufacturer that `Manufacturer` does not list was answered with the ID of `Manufacturer.RESERVED` instead of the device's own, which the response has to echo; such a device could reject the response and stay untaught although the gateway registered it. The response now echoes the received ID, kept as the new field `manufacturer_id` of `UTEMessage` and `FourBSTeachInTelegram`.
- **A 4BS re-teach-in with the same EEP got no response**: a device that taught in again with the EEP it was registered with, e.g. after a reset of its own pairing table, was ignored, so a bidirectional device waited for the response in vain. The gateway now confirms it as a new teach-in, from the sender the device already has; the registration stays unchanged and the device-taught-in callback does not fire, as for UTE.
- **A UTE teach-in counted even if its response was not sent**: for a UTE teach-in, re-teach-in or teach-out that expects a response, the gateway registered, changed or removed the device at once, also if the module then did not send the response (e.g. at its duty cycle limit); the device, which waits for the response, stayed as it was. The gateway now applies it only once the module has sent the response, so the device-taught-in callback fires a few milliseconds later than before, and not at all if the response is not sent. A sender slot promised in a response is not given to another device meanwhile, and a device that repeats its query gets the same one. A 4BS teach-in still registers the device at once, as its query does not say whether the device waits for the response.
- **A reconnect did not check that a module answers**: `start()` took the base ID and version info from its cache once they were known, so after a lost connection the gateway reported `connected` as soon as the port opened, also if no module answered, and kept the base ID and EURID of the module it had before, e.g. after another module was plugged in at the same port. `start()` now reads both from the module every time, retries the reconnect if it does not answer, and logs a warning if the base ID has changed, as the devices' sender slots belong to the old one. `fetch_base_id()` and `fetch_version_info()` still return the cached values.
- **`stop()` cancelled a caller waiting for a response**: a `send_esp3_packet()` waiting for the module's response when the gateway stopped was cancelled, so the caller got a `CancelledError` although it had not cancelled anything. It now returns without a response (`SendResult.response` is `None`), as on a timeout.
- **A UTE teach-in ignored the manufacturer**: it now selects the manufacturer's variant of the EEP if there is one, as a 4BS teach-in does, e.g. `A5-38-08.ELTAKO` for an Eltako device.

### Internal / maintenance
- **Type checking in CI**: mypy checks `enocean_async` on every push and pull request, and every function is annotated; the annotations that did not match the code are fixed, with no change in behaviour.
- **Contract tests for Home Assistant**: a test file pins the API that Home Assistant core's EnOcean integration uses (import paths, gateway start/stop, raw telegrams, sending, detection, field names), so that a breaking change for Home Assistant shows up before a release.

## [0.20.5] — 2026-12-12

### New features
- **Eltako FBHT55ESB with its temperature**: new variant `A5-08-01.ELTAKO.FBHT55ESB`, which reports `voltage` (entity `supply_voltage`), `illumination`, `temperature` (0 to 50 °C) and `motion`, in both protocols the device can send (DB0 0x0D/0x0F and 0x08/0x0A); it reports no occupancy button. `A5-08-01.ELTAKO`, which its teach-in names, reports no temperature, so the catalog entry has to be picked by hand. Device catalog: `ELTAKO/FBHT55ESB` and `ELTAKO/FBHT55ESB/A5-07-01` (motion only). Contributed by eltakoal (#41).
- **Eltako FSSG signal generator**: new variant `F6-02-01.ELTAKO.FSSG`, which reads its confirmation telegrams: the alarm readiness as the new two-state observable `alarm_armed` (True = armed) on the entity `alarm_armed`, and the relay as `switch_state` on the entity `relay`; any other rocker code is ignored. Relay on (0x70) is taken from the manual and was not captured. Device catalog: `ELTAKO/FSSG`. Contributed by eltakoal (#41).
- **New profiles `D2-14-40` and `A5-14-05`**: D2-14-40 is the indoor multisensor of D2-14-41 without the window contact, with the same entities otherwise (`temperature`, `humidity`, `illumination`, `acceleration_status`, `acceleration_x`, `acceleration_y`, `acceleration_z`); both profiles now live in `enocean_async.eep.d2.d2_14`, and the module `enocean_async.eep.d2.d2_14_41` is gone (`EEP_D2_14_41` is still exported by `enocean_async.eep` and `enocean_async.eep.d2`). A5-14-05 reports `vibration` and `voltage` (entity `supply_voltage`); supply voltages the profile reserves for error codes give no value. Contributed by eltakoal (#44).
- **Eltako FMS55ESB and FMS55SB multi sensors**: these hold an EnOcean STM 550 and send one EEP at a time, D2-14-41 as delivered and another one when selected by NFC. Device catalog: one entry per EEP for each, `ELTAKO/FMS55ESB` and `ELTAKO/FMS55SB` for the factory setting and e.g. `ELTAKO/FMS55ESB/A5-04-01` for D2-14-40, A5-02-05, A5-04-01, A5-04-03, A5-06-02, A5-06-03, A5-14-05 and D5-00-01. Tested with telegrams captured from an FMS55ESB in each of them; the FMS55SB entries rest on its manual. Contributed by eltakoal (#44).

### Improvements
- **A5-06 light sensors report their supply voltage**: A5-06-01, A5-06-02, A5-06-03 and A5-06-05 decoded the supply voltage but did not report it; they now report it as `voltage` on the new entity `supply_voltage`, as A5-07, A5-08 and A5-14 do. A device already added with one of these profiles gains the entity. A5-06-03 gives no voltage for the raw values 251 to 255, which its profile reserves for error codes. A5-06-04 and A5-06-01.ELTAKO have no supply voltage and are unchanged. Contributed by eltakoal (#47).

### Bug fixes
- **A5-04-03 read its telegram type from the wrong bit**: the telegram type (heartbeat or event triggered) is DB0.0, as EEP 2.6.8 defines it, not DB0.1, so an event-triggered telegram was decoded as a heartbeat. Humidity and temperature were not affected; the telegram type is not reported as an observable. Contributed by eltakoal (#41).
- **A5-06-03 scaled its illumination over all 10 bits**: it now uses the valid range of the profile, 0 to 1000 at 1 lx per step, so that a raw value of 1000 gives 1000 lx instead of 977.5 lx; the raw values 1001 (over range) to 1023 give no illumination. Contributed by eltakoal (#44).
- **VLD and UTE telegrams did not arrive through an ESP2 module**: the Eltako FAM-USB passes a received VLD or UTE telegram in a frame of its own length, with the RORG in place of the ORG, and the ESP2 reader accepted only 14-byte frames, so such telegrams were dropped; e.g. an Eltako FMS55ESB in its factory setting (D2-14-41) gave nothing. The reader now takes a frame by its length field (1 to 14 data bytes) and passes VLD and UTE telegrams on; frames of other types, e.g. SIGNAL telegrams, are dropped whole. A UTE teach-in that expects a response is ignored on an ESP2 module with a warning, since ESP2 cannot send the response; one that expects none registers the device as on ESP3. Sending is unchanged: ESP2 still sends RPS, 1BS and 4BS only. Contributed by eltakoal (#45).

## [0.20.4] — 2026-12-09

### New features
- **New profile `D2-14-41` (indoor multisensor with window contact)**: it reports `temperature`, `humidity`, `illumination`, the window contact as `contact_state`, the acceleration along each axis on the entities `acceleration_x`, `acceleration_y` and `acceleration_z` (new observable `acceleration`, in g), and why the telegram was sent as the new observable `acceleration_status` (`periodic_update`, `threshold_1`, `threshold_2`). Values the profile reserves for errors or out of range are not reported. Device catalog: EnOcean STM550. Contributed by lolplusultra (#34).
- **Eltako FHD60SB twilight switch**: new variant `A5-38-08.ELTAKO.TF` for the switching telegram the FHD60SB sends from a second sender ID, at the same time as its brightness (A5-06-01.ELTAKO). It is reported as `day_night` on the entity `day_night` (the switch is on when dark, i.e. night); its unlock telegram is not reported. Device catalog: `ELTAKO/FHD60SB/A5-38-08`. Contributed by eltakoal (#40).
- **Eltako FSM60B with the water probe FWS60 in pushbutton mode**: new variant `F6-02-01.ELTAKO.FSM60B`, which reads the rocker codes of jumper positions 1 (0x10 water, 0x00 dry) and 2 (0x70 water, 0x50 dry) as `water_detected`; any other rocker code is ignored. Device catalog: `ELTAKO/FSM60B/F6-02-01`. Contributed by eltakoal (#40).
- **More Eltako devices in the device catalog** that work with existing profiles: FLT58 (A5-09-05), F6T55EB and FS55E (F6-02-01), FASWZ-16A (A5-12-01), and the F4USM61B in modes 3 (A5-08-01.ELTAKO), 4 (D5-00-01) and 8 (A5-07-01). Decoders are now tested against telegrams captured from these and other Eltako devices. Contributed by eltakoal (#40).

### Bug fixes
- **`Gateway.stop()` stops the observers of its devices**: before, only `remove_device()` did, so a button that was pressed when the gateway stopped still reported `held` and, after its release timeout, `released`, and a host that creates a new gateway on reload got these events from the old one. No button or cover timer reports after `stop()` any more; a button that is held when the gateway stops gets no `released`. A gateway that is started again forgets the buttons pressed before the stop, so that a later release telegram is not reported for them, and a cover reports `stopped` again, which it never did after a stop and start before. Contributed by eltakoal (#43).

## [0.20.3] — 2026-12-07

### New features
- **New profile `A5-13-01` (weather station)**: it reads the weather telegram (dawn, outdoor temperature, wind speed, day/night, rain) and the sun intensity telegram of A5-13-02, which a device with A5-13-01 also sends; the telegrams of A5-13-03 to -06 are ignored. The entities `dawn`, `sun_west`, `sun_south` and `sun_east` report `illumination` in lx; `temperature`, `day_night` and the new observables `wind_speed` (m/s) and `rain` (True = rain) have their own entities. In the southern hemisphere the sensor facing north is still reported as `sun_south`. New variant `A5-13-01.ELTAKO` for the Eltako FWS61, which reports no day/night (its day/night bit is always 0) and scales the dawn sensor to 1000 lx; its teach-in selects the variant. Device catalog: Eltako FWS61. Contributed by eltakoal (#24).
- **Several fields of the same observable in one telegram**: `EEPMessage.field_values` holds the value of each field that carries an observable, by field ID, after the same checks as `values`; `scalar_factory(field_id=...)` reports one such field as its own entity. An observable that several fields of a telegram carry (e.g. the sun west, south and east) is left out of `EEPMessage.values`, as it has no single value. A semantic resolver is no longer applied to an observable that a field of the telegram carries, so that `values` and `field_values` never disagree; no existing profile is affected. Contributed by eltakoal (#24).
- **Eltako FFKB and FTKB voltages**: new variant `D5-00-01.ELTAKO`, which reads the contact as D5-00-01 does and also the 4BS telegram these window/door contacts send from the same ID, with the entities `energy_storage_voltage` and `battery_voltage` (0 to 5 V). Device catalog: Eltako FFKB and FTKB; the FTK stays on D5-00-01. Contributed by eltakoal (#36).

## [0.20.2] — 2026-12-06

### New features
- **New profile `F6-01-01` (push button)**: a switch with one button and no rockers. It reports button events (`pressed`, `clicked`, `held`, `released`) on the entity `button`, with the same config entities `hold_threshold` and `release_timeout` as the F6-02 rockers. Only the data bytes 0x10 (pressed) and 0x00 (released) are decoded; any other, such as a rocker's, is ignored. Device catalog: Eltako FNSN55EB, a proximity sensor that sends "pressed" when a hand approaches and "released" when it is removed. Contributed by eltakoal (#23).
- **Eltako relays and switch confirmations**: new variant `A5-38-08.ELTAKO.FSR` for Eltako switching relays, with one `switch` entity and the on/off action; device catalog: FSR61, FSR61NP, FSR61LN, FSR61/8, FLC61NP. Eltako relays and dimmers confirm a change of state about 0.3 s later with an RPS telegram (0x70 on, 0x50 off), which both Eltako variants now read as `switch_state`; a dimmer's `dimmer_state` thus follows its switching sooner. A relay already added with `A5-38-08.ELTAKO` keeps that profile and gains the confirmation; for the `switch` entity it must be added again with the relay variant. Contributed by eltakoal (#25).
- **New profile `A5-14-0A` (window/door sensor with vibration detection)**: A5-14-09 plus the vibration bit, reported on the new two-state observable `vibration`; entities `supply_voltage`, `window_state` and `vibration`. Device catalog: Eltako mTronic, whose alarm bit is reported as vibration. Contributed by eltakoal (#31).
- **Eltako FSUD dimmer**: new variant `A5-38-08.ELTAKO.FSUD`, the Eltako dimmer variant with the FSUD's own learn telegram (`02 00 00 00` instead of `E0 40 0D 80`), so that teaching it in sends the right telegram; device catalog: Eltako FSUD. Contributed by eltakoal (#32).
- **Eltako FABH130 motion sensor**: new variant `F6-02-01.ELTAKO.FABH130`, which reports the rocker codes the FABH130 sends (0x70 on motion, 0x00 when motion ends) as a `motion` entity instead of button events; device catalog: Eltako FABH130. Contributed by eltakoal (#30).
- **40 Eltako devices added to the device catalog** that work with existing profiles: roller shutter actuators (FSB61NP, FSB71, FJ62, FJ62NP), dimmers (FUD61NP, FUD71, FUD71L/1200W, FD62NP, FD62NPN, FSG71), relays (FL62, FL62NP, FR62, FR62NP), window/door contacts (FTK, FTKE, FFTE), the FB55EB, FHD60SB and FTR55EHB, and pushbuttons, hand-held transmitters and transmitter modules on F6-02-01 and F6-01-01. The descriptions of the Eltako entries now follow Eltako's own wording; catalog IDs are unchanged. Contributed by eltakoal (#27).
- **Operating modes in the device catalog**: a product that sends a different EEP depending on a setting (a jumper, a slide switch or a magnet) now has one entry per mode, so that it can be picked by name in each of them. The new optional `DeviceType.mode` is `None` for the factory setting, whose ID stays as it is; another mode is part of the ID after the model, e.g. `ELTAKO/FFG7B/F6-10-00`. Device catalog: the Eltako FFG7B in window-handle mode (F6-10-00), the FSM60B on jumper position 4 (A5-30-01), the FFT55EB, FFT60SB, FTFB and FTFSB in A5-04-02 and A5-04-03, and the F4USM61B. Contributed by eltakoal (#33).
- **New profiles `A5-09-05` and `A5-09-0C` (VOC sensors)**: they report the total VOC as the new observables `tvoc` (ppb) and, for A5-09-0C in µg/m³, `tvoc_mass`; A5-09-05 also reports the VOC index as the new observable `voc_index`. Specific gases are decoded but not reported. Device catalog: Eltako FLGTF55E, whose temperature and humidity come from a second sender ID (A5-04-02) and are added as a second device. Contributed by eltakoal (#29).

### Improvements
- **Eltako variant profiles are named alike**, as "<function> (Eltako <models or family>)", e.g. "Dimmer (Eltako FUD and others)". Only the display names change; EEP IDs and behaviour stay the same. Contributed by eltakoal (#26).
- **A `release_timeout` of 0 means no timeout**: the button stays pressed until its release telegram comes. This suits a switch or contact that stays closed, such as the key card in an Eltako FKF65 or a contact on an FSM61, which before was reported released after at most 300 s; its real release was then ignored. The smallest timeout other than 0 is no longer 5 s.

### Bug fixes
- **A telegram of a RORG the profile does not declare is ignored** instead of being read with the profile's own fields. For example, the 4BS supply-voltage telegram of the Eltako FFKB set its D5-00-01 window contact to open or closed at random. Such a telegram now gives an empty message, which still counts for RSSI, last seen and telegram count; a profile that should read it declares it in `other_rorg_telegrams`. Contributed by eltakoal (#28).
- **High CPU load with an idle FTDI-based module on Linux**: serialx opens a serial port in low-latency mode unless told otherwise, and the FTDI driver then lowers the module's latency timer from 16 ms to 1 ms, so that an idle module is polled 1000 times per second. The gateway and `detect_serial_protocol()` now open the port without low latency; a received telegram may reach the gateway up to 16 ms later, which no response wait comes close to. Other systems and network ports are unaffected (#37). Contributed by pulse-mind (#38).

## [0.20.1] — 2026-11-30

### Bug fixes
- **Sender slots crashed for the base ID FF:FF:FF:80**: a module with the highest base ID has only the sender offsets 0 to 126, because offset 127 would be FF:FF:FF:FF, the broadcast address. `Gateway.sender_slots` and `learning_sender_options()` raised `ValueError` while building slot 127, and so did `start_learning()` once offsets 1 to 126 were taken. They now end at 126. Setting `sender_slot`, `learning_sender` or `default_sender` to `"127"` raises `ValueError` for such a module; before, a device's `sender_slot` of `"127"` silently left it without a sender.
- **A command of another controller to a registered device was decoded as if from that device**: a telegram from an unregistered sender, addressed to a registered device, was decoded with that device's EEP and passed to the EEP message callbacks, e.g. "set output 100 %" with a `switch_state` of on, which the controller asked for and the device never reported. It also raised a parsing failure, as the gateway found no observers for the sender. Such a telegram is no longer decoded, as the docs of `add_eep_message_received_callback()` already said: it reaches the ERP1 callbacks, and the parsing-failed callbacks report its sender as unknown. The state of the device still comes from its own telegrams.
- **A5-12-01: `energy` was 1000 times too small**: the profile gives the meter reading in kWh, and it was passed on unscaled as `energy`, whose unit is Wh; a meter at 1234.5 kWh was reported as 1234.5 Wh. It is now reported in Wh, as an exact whole number. A consumer that keeps a history of the energy sees the value jump by a factor of 1000 once. Contributed by eltakoal (#21).
- **A5-12-00 to A5-12-03: readings of several tariffs or channels overwrote each other**: a meter sends a reading for each of its tariffs (e.g. the normal and the night tariff of an Eltako DSZ14DRS) or channels, and all of them went to the one `energy`, `gas_volume`, `water_volume` or `counter`, which then jumped back and forth. These cumulative values, and the `counter_rate` of A5-12-00, are now reported for tariff or channel 0 only; the readings of the other tariffs and channels are no longer reported. `power`, `gas_flow` and `water_flow` are still reported for every tariff, as the value while that tariff is active. Contributed by eltakoal (#21).

### Internal / maintenance
- The Eltako FSM60B water sensor profiles (`A5-30-03.ELTAKO.FSM60B`, `A5-30-01.ELTAKO.FSM60B`) are confirmed with telegrams captured from a device; for A5-30-01, `00` means water and `FF` dry. Tests cover the data and teach-in telegrams of both jumper settings. No change in behaviour. Contributed by eltakoal (#22).

## [0.20.0] — 2026-11-29

### Breaking changes
- **`device_type_for_eep(eep)` is removed**; use `DeviceType.generic(eep)`, which returns the same generic catalog entry. The new name says what the function always did: it returns the generic entry of an EEP, never a specific product.
- **A5-10 room operating panels report `fan_stage` instead of `fan_speed`**: their fan speed switch has steps (e.g. Auto, 0 to 3), not a speed. It was reported as text in the numeric `fan_speed`, spelled differently per type ("Stage 2", "Speed 2"), with "Unknown(5)" for a reserved value. The new `fan_stage` is a named set with the values `auto`, `off` and `0` to `5`; a reserved value gives none, and so does a fan speed that type 1F flags as absent. The entity of these devices is now `fan_stage`. `fan_speed` stays the speed of a fan (D2-20-02) and now has the unit %.
- **`Gateway.send_command()` raises `ConnectionError` if the gateway is not connected**, e.g. while it reconnects, as its documentation said. Before, the command was dropped with only a warning in the log and an empty `SendResult`, and a learn telegram even allocated a sender slot. Now nothing is sent and nothing changes. `send_esp3_packet()` still returns an empty `SendResult`; its fields now document when they are `None`.
- **`Gateway.set_device_config()` checks the value against the config entity**: a number outside its range, or a value that is not one of its options, raises `ValueError`, and the config stays unchanged. Before, any value was taken, e.g. a `min_brightness` of 150 or a `hold_threshold` of 0. `add_device(config=...)` keeps the default for an invalid value and logs a warning, so that a stored config still loads.

### New features
- **New profile `A5-10-06.ELTAKO`** for Eltako temperature controllers with a hand wheel in their operating mode FHK (FTR55ESB and its siblings): they send the set point as a temperature (0 to 255 for 0 to 40 °C) and no day/night switch. The set point is now reported as `temperature_setpoint` in °C, next to `temperature`; the generic `A5-10-06` is unchanged. A teach-in resolves to the new profile. A device registered earlier keeps the generic profile with its unitless `set_point` until it is taught in again. Device catalog: Eltako FTR55ESB. Contributed by eltakoal (#20).
- **`DeviceType.generic(eep)`** returns the generic catalog entry for an EEP, e.g. `EEP/D2-05-00`. It never returns a specific product such as `NODON/SIN-2-RS-01`: several products can share an EEP, and one of them can only be chosen by its ID (`DEVICE_TYPES["NODON/SIN-2-RS-01"]`).
- **Adjustable button timing**: rocker switches (F6-02-01/02) have two new config entities. `hold_threshold` (default 0.4 s) is the time after which a press is `held` instead of `clicked`. `release_timeout` (default 10 s, before fixed 30 s) is the time after which a held button counts as released if no release telegram arrives: a rocker sends nothing while it is held, so a lost release telegram kept the button held, e.g. dimming, for 30 s. Set them with `add_device(config=...)` or `set_device_config()`; they apply from the next press on. Observers can now take config values of their device: `Observer.apply_config()`, which the gateway calls once the device is set up and whenever a config value changes.

### Bug fixes
- **Telegrams addressed to a device were dropped**: a received telegram with a destination address (not broadcast) failed to parse, and the gateway dropped it with only a debug log. This affected e.g. an actuator that addresses its status to the gateway. Such telegrams are now decoded. `ERP1Telegram.destination` holds the address they are addressed to: a EURID or, new, a base address (any device address); before, a base address was dropped.
- **Received packets were lost after noise on the serial line (ESP3)**: if a byte 0x55 (the ESP3 sync byte) appeared outside a packet, the parser waited for the length announced by the bytes after it before checking their header CRC. The packets that followed were held back until the receive buffer exceeded 4 KB, and were then lost when it was cleared. The header CRC is now checked first, so a false sync byte is skipped at once.
- **Signal strength had the wrong sign**: `rssi` was reported as e.g. `45` dBm; it is now `-45` dBm. ESP3 carries the value without its minus sign, and it was passed on as it was. `ERP1Telegram.rssi` still holds the value as ESP3 carries it.
- **D2-05: an unknown position or angle was reported as 127 %**: a blind that does not know its position (e.g. after power-up) or has no slats answers with 127, which was reported as `position` or `angle` 127 %. The cover state followed from it too, e.g. "closing" after 50 %. Now only 0 to 100 is reported; 127 and the unused values 101 to 126 give no value.
- **A reserved value was reported as text "Unknown(n)"**: for a field with an enumeration, a raw value the enumeration does not list was passed on as the text `Unknown(n)`, e.g. as `window_state` of an Eltako window handle (F6-10-00.ELTAKO) or as `pilot_wire_mode` 6 or 7 of a D2-01 actuator. Such a value now gives no value; the decoded field still shows it.
- **Reserved raw values were reported as measurements**: a value outside the valid range of a field was scaled like a measurement, e.g. humidity 251 to 255 (valid 0 to 250) as more than 100 %, a temperature above the range, an illumination above 1000 lx (A5-07-03) or a valve position above 100 % (A5-20-01). Such a value now gives no value. For A5-38-08: a relative dimming value above 100 (and any Eltako dimming value above 100) gives no `output_value` or `dimmer_output`; a blind position above 100 gives no `position` instead of 100 %; an angle that is negative or above 90° gives no `angle` instead of a wrong positive one. The parameters of a blinds command (CMD 7) are now reported as `position` and `angle` only in a status with both available; before, e.g. the time of "open for time" was reported as a position.
- **A UTE re-teach-in with another EEP was accepted but not applied**: if a registered device was taught in again by UTE with another EEP, the gateway answered "accepted" but kept the old EEP and did not report the teach-in. It now registers the device with the new EEP, keeping its name, sender and the config values the new EEP also has, and calls the taught-in callbacks, as a 4BS re-teach-in already did. A teach-in with the base EEP of a registered variant still keeps the variant.
- **A button released by the timeout was released again**: if no release telegram arrived in time, a held button was reported as `released`, but it still counted as pressed. A late release telegram, or the next press, reported a second `released`. The timeout now ends the press.
- **A button press could get lost**: a release that came just after the hold threshold (0.4 s), while the event loop had not yet run the hold timer, gave neither `clicked` nor `held` nor `released`. The hold timer now alone decides: a press is `held` once it has fired, and a release before is a click.

### Internal / maintenance
- README and docs: device addresses are named `device_address` (a device can have a base address), and the learning API is described as it is: `DeviceTaughtInCallback` receives `(address, eep)`, `start_learning()` takes `for_device=`, and the instruction is `LearningToggle`.
- New tests for the ESP3 framing, UTE teach-in, sending, the button timing and device config, and a test that decodes random data for every telegram of every profile.

## [0.19.0] — 2026-11-26

### Breaking changes
- **The Eltako FSB profile is named `A5-3F-7F.ELTAKO.FSB`** (was `A5-7F-3F.ELTAKO.FSB`, with FUNC and TYPE swapped): the FSB's learn telegram `FF F8 0D 80` carries FUNC 0x3F and TYPE 0x7F ("universal"), as Eltako's telegram document names it too. The former name is not kept: `EEP("A5-7F-3F.ELTAKO.FSB")` is no longer the FSB profile, and the device type ID `ELTAKO/A5-7F-3F/FSB` and the import name `EEP_A5_7F_3F_ELTAKO_FSB` are gone. An integration that stored one of them must change it to `A5-3F-7F.ELTAKO.FSB`, `ELTAKO/A5-3F-7F/FSB` or `EEP_A5_3F_7F_ELTAKO_FSB`; the device type `ELTAKO/FSB61` is unchanged. Contributed by eltakoal (#19).

### New features
- **Eltako FSB confirmations are read** (`A5-3F-7F.ELTAKO.FSB`, FSB14, FSB61, FSB71): the actuator confirms with RPS telegrams when a movement starts and when it reaches an end position. They are now reported as cover state `opening`, `closing`, `open` and `closed`; before, they were not decoded, and after a full movement no cover state arrived at all. The FSB61NP sends confirmation telegrams only once they are switched on (switched off as delivered; see its manual, "Bestätigungs-Telegramme einschalten"). Contributed by eltakoal (#18).
- **`EEPSpecification.other_rorg_telegrams`**: a profile can declare telegrams its device sends with another RORG than the one of its EEP, with their own data fields; they are decoded and passed to the semantic resolvers. A profile that declares none behaves as before. Contributed by eltakoal (#18).
- **New profiles `A5-14-09`, `A5-09-04` and `A5-07-01`**: a window/door sensor with the states open, closed and tilted and its supply voltage (`window_state`, `supply_voltage`), a CO2 sensor with humidity and temperature (`co2`, `humidity`, `temperature`; new observable `co2` in ppm), and occupancy with a supply voltage monitor (`motion`, `supply_voltage`). Device catalog: Eltako FFG7B (in its delivery state), FCO2TS and FB65B. Contributed by eltakoal (#17).
- **Device catalog: Eltako F2T55E, F4T55E and FMH8** (`F6-02-01`), next to the FT55: the pushbuttons with one and two rockers (also the F2T55EOR and F4T55EOR without frame) and the mini hand-held transmitter with 8 buttons. The FMH8 contains two radio modules, each with its own sender ID (buttons 1–4 and 5–8): an application has to add both IDs as two devices. The catalog description says so, since nothing else would tell a user. No profile change; tested with the devices. Contributed by eltakoal (#16).

### Bug fixes
- **A stopped Eltako FSB cover was reported as `open` or `closed`** (`A5-3F-7F.ELTAKO.FSB`): the FSB sends its 4BS status telegram (travel time and direction) only when a movement is stopped before its run time is up, but the direction was taken as an end position. Such a cover is now reported as `stopped`. A consumer that handled `stopped` only for other covers now also gets it from an FSB. Contributed by eltakoal (#18).
- **A reserved supply voltage value was reported as a voltage above 5 V** (`A5-07-03`, `A5-10-1A`, `A5-10-1B`, `A5-10-1E`): these profiles give the supply voltage a valid range of 0 to 250 (0 to 5.0 V) and reserve 251 to 255 for error codes, which were reported as up to 5.1 V. They now give no voltage, as in the new profiles `A5-07-01` and `A5-14-09`.
- **Eltako FAH65S brightness below 100 lx was reported too low** (`A5-06-01.ELTAKO`): the low range (data byte 3) holds 0 to 100 lx as the raw values 0 to 100, but was scaled as 0 to 255, so e.g. 50 lx was reported as 19.6 lx. It is now read as 0 to 100 lx; the high range is unchanged. Contributed by eltakoal (#14).
- **A cover reported `stopped` about 1.5 s after it had reported `open` or `closed`** (`D2-05-xx`): the watchdog that reports `stopped` when no position telegram arrives during a movement was cancelled only at `stopped`, so a fully open or closed cover ended up as stopped. It is now cancelled at an end position as well. Contributed by eltakoal (#15).

## [0.18.1] — 2026-11-25

### New features
- **Water sensors: `A5-30-01`, `A5-30-03` and `F6-05-01`**, with variants for the Eltako FSM60B with the water probe FWS60 (`A5-30-03.ELTAKO.FSM60B`, its factory setting, and `A5-30-01.ELTAKO.FSM60B`) and the Eltako FWS81 (`F6-05-01.ELTAKO`). New observables `water_detected` and `battery_low`. For `A5-30-01.ELTAKO.FSM60B`, "contact closed" is taken as water; this is not yet confirmed on a device. An `EEPDataField` can now lie in the status byte of a telegram (`in_status=True`); such a field is only decoded (see `docs/IMPLEMENT_EEP.md`). Contributed by eltakoal (#11).

### Bug fixes
- **A telegram that differed from the previous one only in its status byte was dropped as a repeated copy**: e.g. the FWS81 sends water and no water with the same data byte and tells them apart by the NU bit of the status byte. The repeat filter now also compares the status byte, without its repeater count. Contributed by eltakoal (#11).
- **A 4BS teach-in with the base EEP of a registered variant replaced the variant**: e.g. an FSM60B registered as `A5-30-03.ELTAKO.FSM60B` became a plain `A5-30-03` when it was taught in again. A variant is never sent over the air, so such a teach-in now keeps the registered variant. Contributed by eltakoal (#11).
- **Sender-addressed devices taught in by the gateway shared one sender** (#4): a device added with `add_device()` without a sender, such as an Eltako FSB61 shutter actuator, was given the default sender BaseID+0, and so was every other one. The learn telegram (`LearnTelegram`) then taught each of them BaseID+0, and a command to one of them moved all of them. Such a device now has no sender slot until the gateway teaches it in: the learn telegram assigns it the lowest free slot (BaseID+1…+127), as `docs/TEACHIN.md` describes for sender-addressed devices. Until then, commands to it are still sent from BaseID+0, so a device taught in by an earlier version keeps working. An integration must persist the assigned slot (read it from `gateway.sender_slots` after the learn telegram). A device that is taught in again still reacts to BaseID+0 until this sender is deleted from it (Eltako: rotary switch at `CLR`), see `docs/TEACHIN.md`.

## [0.18.0] — 2026-11-24

### Breaking changes
- **Two-state values are reported as booleans**: `motion`, `occupancy_button`, `day_night`, `contact_state` and the D2-01 `error_level` are observables of kind `BINARY`, but their value was the text of the field's enumeration, e.g. `"no motion"`. A text counts as true whatever it says, so a consumer reading the value as a boolean saw such an entity as always on. They are now `bool`: `True` means motion detected, button pressed (occupied for `A5-10-23`), day, contact open, and a hardware warning or failure. Consumers that compared these values with the texts must compare with `True`/`False`. The text is still available in `EEPMessage.decoded`. A raw value the enumeration does not list gives no value, as does "not supported" for the D2-01 error level. For new profiles, `EEPDataField` has the new `true_values` and `false_values`; a test fails for a `BINARY` field without `true_values` (see `docs/IMPLEMENT_EEP.md`). Contributed by eltakoal (#10).

### New features
- **`D5-00-01` support (single input contact, 1BS)**, e.g. the NodOn SDO-2-1-05 door/window contact sensor: reports `contact_state` (`True` when open). Contributed by dakonu (#5).
- **A device may have a base address**: `Gateway.add_device()` and `Device.address` are now documented and typed to take a `BaseAddress` as well as an `EURID`, and a test covers decoding such a device. This is the case for a device another gateway speaks for, e.g. an actuator on a wired bus whose telegrams the bus gateway sends under its base address range. Contributed by eltakoal (#7).
- **`DeviceAddress` type**: `EURID | BaseAddress`, exported from the package. All gateway methods and callbacks which take or return the address of a device use it: `add_device()`, `remove_device()`, `device_spec()`, `device_specs`, `set_device_config()`, `send_command(destination=...)`, `start_learning(for_device=...)`, `ToggleLearning(for_device=...)`, `sender_slots`, `learning_sender_options()`, the new-device and device-taught-in callbacks, and `Observation.device`. Previously most of them were typed `EURID` only, although a device may send under a base address (see above). No change in behaviour.

### Bug fixes
- **4BS re-teach-in with another EEP was not reported**: if a registered device was taught in again with a different EEP, the gateway updated its registration but did not call the device-taught-in callbacks, so an integration kept the old device type. The callbacks are now called for such a re-teach-in as well. A re-teach-in with the same EEP is still ignored. Contributed by eltakoal (#7).
- **4BS re-teach-in with another EEP kept the observers of the old EEP**: the gateway updated the device type, but the device was still decoded into observations by the observers of its previous EEP, with that EEP's config defaults. E.g. after a re-teach-in from `A5-02-05` to `A5-04-02`, humidity was never reported. The device is now set up anew for the new EEP; it keeps its name, its sender and the config values the new EEP also has.
- **The list of senders seen grew without limit**: the gateway remembers every sender it has received a telegram from, so that `add_new_device_callback` is called only once per sender, and never trimmed this list for senders that are not registered devices. Sender addresses are not authenticated, so a transmitter using a new sender address with every telegram, by fault or on purpose, made the process grow for as long as the gateway lived. At most `MAX_KNOWN_SENDERS` (4096) such senders are now remembered, the one seen first is forgotten first; a forgotten sender that sends again is reported by `add_new_device_callback` as new again. Registered devices are not affected. Contributed by eltakoal (#9).

### Internal / maintenance
- Dev tools (ruff, pytest, pytest-asyncio, pre-commit, bump-my-version) are now declared as the `dev` extra in `pyproject.toml` and installed by `scripts/setup.sh`. Ruff is pinned to 0.17.6, and pre-commit and CI both use this version: an unpinned newer ruff in CI sorted imports differently than the local one. Ruff now also checks E402 (imports not at the top of a module).

## [0.17.0] — 2026-11-22

ESP2 support and the related changes in this release were contributed by eltakoal (#6).

### Breaking changes
- **`VersionInfo.eurid` and `Gateway.eurid` can be `None` after `start()`**: their type changed from `EURID` to `EURID | None`, because a module which speaks ESP2 does not report its EURID. For ESP3 modules both are set as before. Code which uses `gateway.eurid` to identify the gateway device — e.g. as a device ID in an integration — should use the new `Gateway.device_address` instead: it is the EURID for ESP3 modules and the base ID for ESP2 modules, and it is the `device` of the gateway's own observations. Type checkers will flag uses which assume `eurid` is always set.

### New features
- **`D2-05-01` support (4-channel blinds control)**: previously only `D2-05-00` (1 channel) was implemented. Multi-channel devices get one `chN_cover` entity per channel (`ch1_cover`…`ch4_cover`), each backed by its own `CoverObserver` instance with independent position/cover-state/watchdog tracking and CHN-based filtering, so channels never interfere with each other.
- **`D2-05-02` support (1 channel, reduced command set)**: same wire format as `D2-05-00` for CMD 1–4, without CMD 5 (Set parameters) or alarm-mode support, per the EEP spec's family table.
- **CMD 5 "Set parameters" support for `D2-05-00`/`D2-05-01`**: new `CoverSetParameters` instruction (`Instructable.COVER_SET_PARAMETERS`) configures an actuator's vertical run time, rotation time, and alarm action.
- `enocean_async/eep/d2/d2_05_00.py` consolidated into `enocean_async/eep/d2/d2_05.py`, covering all three TYPE variants via a shared `_spec()` factory — matching the file-per-family convention already used by `d2_01.py`.
- **ESP2 module support (e.g. Eltako FAM-USB)**: `Gateway(port, protocol=SerialProtocol.ESP2)` connects to a module which speaks the EnOcean Serial Protocol Version 2. The new `protocol/esp2/` layer (`ESP2Packet`, `EnOceanSerialProtocol2`) translates between ESP2 frames and ESP3 packets at the serial layer, so everything above it is unchanged: received RPS/1BS/4BS telegrams become `RADIO_ERP1` packets, answers of the module become `RESPONSE` packets, and outgoing `RADIO_ERP1` packets and the read-base-ID/read-version commands are sent as ESP2 frames. Limitations of ESP2: only RPS, 1BS and 4BS telegrams (sending anything else raises `ValueError`); no RSSI, destination address or security level; the base ID cannot be changed.
- **`Gateway.device_address`**: the address that identifies the gateway itself, e.g. as `device` of its own observations — the EURID of the module or, for a module which does not report its EURID (ESP2), its base ID. `Gateway.eurid` and `VersionInfo.eurid` are `None` for such a module, and it has no `"eurid"` sender slot: the `sender_slot`, `learning_sender` and `default_sender` choices omit `"eurid"`, and setting it raises `ValueError`.
- `Gateway(port, baudrate=None, protocol=SerialProtocol.ESP3)`: the baudrate now defaults to the one the serial protocol specifies (57600 for ESP3 as before, 9600 for ESP2). New `Gateway.serial_protocol` property; `SerialProtocol` is exported from the package.
- `examples/serial_monitor.py` takes the serial protocol as optional second argument (`esp3` or `esp2`).

### Bug fixes
- **`telegrams_sent` counted telegrams which were never sent**: `send_command()` incremented the counter before sending, so a command which failed — e.g. a VLD command for an ESP2 module, or any command while disconnected — was still counted. The counter now increments in `send_esp3_packet()` once a radio telegram has actually been written to the module. As a consequence, teach-in responses and radio telegrams sent directly via `send_esp3_packet()` are now counted as well, matching `telegrams_received`, which counts every received telegram.
- **Serial port could still be in use right after `stop()` or a failed `start()`**: the serial connection is closed in the background, so opening the same port again right away — e.g. to try another serial protocol — could fail with "Device or resource busy". `stop()` and a failed `start()` now wait until the port is released, for at most one second: a port whose pending output cannot be sent is only released by the operating system much later.
- **4BS teach-in ignored devices whose manufacturer-specific EEP is not implemented**: a 4BS teach-in telegram carries the manufacturer ID, and the gateway looked up the EEP for exactly that manufacturer (e.g. `A5-04-02.ELTAKO`). If only the generic EEP (`A5-04-02`) is implemented, the device was rejected as "not supported". The gateway now falls back to the generic EEP, as it already does for UTE teach-in. The teach-in response still echoes the EEP and manufacturer ID of the query.
- **Multi-channel commands could silently target "all channels" instead of the intended one**: `SetSwitchOutput`/`QueryActuatorStatus`/`QueryActuatorMeasurement` (`D2-01`) and the `Cover*` instructions (`D2-05`) only recognized a bare digit string (e.g. `"2"`) as `entity_id`, requiring the raw channel index rather than the actual entity catalog id. Passing the catalog id (`"ch2_switch_state"`, `"ch2_cover"`, as returned by the entity list) failed the digit check and fell back to "all channels"/"all output channels" , causing every channel to react to a single-channel command. Fixed with a shared `channel_from_entity_id()` helper (`enocean_async/eep/d2/_util.py`) that correctly parses the `"ch<N>_<suffix>"` catalog id format.

### Internal / maintenance
- `examples/serial_monitor.py` now awaits `gateway.stop()` on Ctrl+C; before, the gateway was never actually stopped.
- README: the send-pipeline example used instruction names which no longer exist (`SetCoverPosition`, `StopCover`) and a wrong `SetSwitchOutput` argument.

## [0.16.0] — 2026-05-28

### Breaking changes
- **`A5-38-08` config key `dimming_mode` replaced by `dimming_range`**: the generic EEP profile now uses `dimming_range` (`"relative"` / `"absolute"`) to reflect that the choice is purely about the EDIM encoding. Any device config persisting `"dimming_mode"` for a generic `A5-38-08` device must be migrated to `"dimming_range"`.
- **`A5-38-08.ELTAKO` config key `dimming_mode` replaced by `ramp_mode`**: the Eltako profile now uses `ramp_mode` (`"hardware"` / `"software"`) to reflect that the choice controls who owns the ramp speed — the device's own hardware setting or the telegram's RMP field. Any device config persisting `"dimming_mode"` for an Eltako device must be migrated to `"ramp_mode"`.

### Bug fixes
- **Eltako FUD/FLD dimmers always dimmed at hardware speed**: `RMP=0x00` was sent by default (via `ramp_time=0`), but for Eltako devices `RMP=0x00` means "use the device's internally configured ramp speed", not "immediate". The Eltako-specific encoder now defaults to `ramp_time=1` (fastest software-controlled speed) with a valid range of 1–255. `RMP=0x00` is only sent in `ramp_mode="hardware"`.
- **`dim_value=0` incorrectly mapped to `min_brightness` for Eltako**: when `min_brightness > 0`, `CentralDim(dim_value=0)` was encoding `EDIM=min_brightness` rather than `EDIM=0`. Turning off via a dim-to-zero command now always sends `EDIM=0` regardless of the `min_brightness` setting.

### New features
- **`CentralDimOff` instruction for Eltako dimmers**: a new instruction that sends the exact Eltako switch-off telegram (`0x02, 0x00, 0x00, 0x08`). Per the Eltako protocol, `DB2`/`DB1` are wildcards when `SW=0`; the device always uses its own hardware-configured ramp speed for switch-off regardless of RMP. `CentralDimOff` is exposed in `_ELTAKO_DIMMER_ENTITY`'s actions alongside `CentralDim`, replacing `CentralSwitch` for Eltako.
- **Two new diagnostic entities for `A5-38-08.ELTAKO`**:
  - `dimmer_state` — binary sensor reporting the `SW` bit from received dimming telegrams (`Observable.SWITCH_STATE`).
  - `dimmer_output` — scalar sensor reporting the raw `EDIM` value (0–100 %) as received from the device, before inverse brightness scaling (`Observable.DIMMER_OUTPUT`).
- **New `Observable.DIMMER_OUTPUT`**: raw device brightness percentage (0–100 %) distinct from `OUTPUT_VALUE`, which is scaled by `min_brightness`/`max_brightness`.

### Internal / maintenance
- **Separate Eltako dim encoder**: `EEP_A5_38_08_ELTAKO` now uses a dedicated `_encode_eltako_central_dim` instead of the generic one. Eltako specifics: EDIM always 0–100 %, EDIMR always 0 (repurposed as lock bit in Eltako protocol), `SW` always 1 for `CentralDim`.
- **Separate Eltako EDIM resolver**: `_resolve_eltako_edim` always treats EDIM as 0–100 % without branching on EDIMR. The shared `_edim_to_value` helper is used by both generic and Eltako resolvers.

## [0.15.0] — 2026-05-17

### Breaking changes
- **`is_eurid()`, `is_base_address()`, `is_broadcast()` converted to properties**: callers must drop the parentheses (`addr.is_eurid` instead of `addr.is_eurid()`).

### New features
- **Identification log on startup**: `Gateway.__init__` now emits an `INFO` log line `"enocean-async vX.Y.Z Gateway init on <port>."` as its very first log message, making the library version immediately visible in application logs.
- **Gateway `default_sender` config**: a new gateway config key `"default_sender"` (options: `"auto"`, `"0"`–`"127"`, `"eurid"`; default: `"auto"`) controls which sender slot is used when a device is registered via `add_device()` without an explicit `sender` argument, and as the backfill sender in `send_command()` when `device.sender` is unset. `"auto"` preserves the previous behaviour (BaseID+0). Set via `gateway.set_gateway_config("default_sender", "1")`. A matching `default_sender` entity is exposed in `gateway_entities` for UI configuration.

## [0.14.0] — 2026-05-16

### Breaking changes
- **`stop()` is now `async`**: callers must `await gateway.stop()`. This was necessary to correctly await the reconnect task and background tasks before returning.

### Bug fixes
- **`stop()` now properly awaits the reconnect task**: previously `stop()` only called `task.cancel()` without awaiting, so the reconnect task could complete `start()` (opening the serial port) after `stop()` returned, leaving the port open. `stop()` now cancels the task and awaits it, then re-asserts `__stopped = True` to handle the case where `start()` ran to completion inside the reconnect task before the cancellation arrived.
- **`stop()` now properly awaits background tasks**: teach-in response tasks were cancelled but not awaited, so they could still attempt to write to the transport after it was closed. `stop()` now uses `asyncio.gather(..., return_exceptions=True)` to wait for all background tasks to finish before closing the transport.
- **Double reconnect task on `start()` failure during reconnect**: when `start()` failed during a reconnect attempt and closed the transport, `connection_lost` fired with `__stopped = False` and spawned a second `__try_to_reconnect` task alongside the one already running. Fixed by introducing `__disconnect()` which sets `__stopped = True` before closing the transport, preventing `connection_lost` from treating a deliberate close as an unexpected disconnect.
- **`stop()` now cancels an in-flight `__send_future`**: if `send_esp3_packet()` was awaiting a response when `stop()` was called, the future was left pending until the 500 ms timeout. `stop()` now cancels it immediately.
- **`fetch_base_id()` and `fetch_version_info()` now raise on failure**: both methods previously returned `None` on timeout, bad response code, or short response data, while `start()` only checked for exceptions — so a silent `None` return would let `start()` complete with no base ID or version info set. Both methods now raise `ConnectionError` in all failure cases; return types narrowed from `… | None` to `BaseAddress` and `VersionInfo` respectively.

### Internal / maintenance
- **Exponential backoff in reconnect**: `__try_to_reconnect` previously waited a fixed 5 s between all 720 attempts (1 hour cap). It now uses exponential backoff starting at 2 s, doubling each failure up to a 300 s maximum, and retries indefinitely.
- **Log level corrections**: `start()` failure logs downgraded from `error` to `warning` (transient during reconnect); individual reconnect attempt failures downgraded from `warning` to `debug`; failed UTE/4BS teach-in response sends downgraded from `error` to `warning`; "cannot send: not connected" downgraded from `error` to `warning`.
- **Removed log-before-raise pattern**: redundant `logger.warning/error` calls immediately before `raise ValueError` removed from `send_command()` and `add_device()` — the exception is the error signal.

## [0.13.5] — 2026-04-19

### New features
- **Echo filter**: the gateway now detects and drops its own packets echoed back by repeaters. Sent RADIO_ERP1 packets are fingerprinted (`RORG + telegram_data + sender`) and cached for 2 seconds (ring buffer, max 32 entries). On receive, if the fingerprint matches a recently sent packet, the telegram is silently dropped with a debug log entry. This prevents the gateway from processing its own commands as if they were incoming device telegrams.
- **Repeat filter**: the gateway now detects and drops repeated copies of device telegrams relayed by repeaters. When an original telegram (`repeater_count` = `Original` or `ShallNotBeRepeated`) is received, its fingerprint is cached for 2 seconds (ring buffer, max 64 entries) and the `repeater_count` check is made at the call site in `__process_erp1_telegram`. If a subsequent telegram with `repeater_count > 0` carries the same fingerprint, it is dropped with a debug log entry. If the original was never received (lost in RF noise), the first repeated copy passes through normally.


## [0.13.4] — 2026-04-19

### Internal / maintenance
- **Relaxed `serialx` version constraint from `==1.2.3` to `>=1.2.2`** to allow use alongside other packages (e.g. Home Assistant) that may pin a compatible version.

## [0.13.3] — 2026-04-19

### New Features
- **`LEARN_TELEGRAM` now allocates a free sender slot for sender-addressed devices**: previously, if a device was added via `add_device()` without an explicit `sender`, sending a learn telegram always used BaseID+0 regardless of EEP type. For sender-addressed EEPs (`uses_addressed_sending=False`), the gateway now calls `__next_available_sender()` to allocate a free BaseID+n slot, persists it on `device.sender` and `device.config["sender_slot"]`.

### Bug fixes
- **A5-38-08 CMD=2 (Dimming) status telegrams silently dropped**: `EDIM` field had `scale_min_fn=lambda _: None`, causing a `TypeError` in `bitstring_scaled_value()` on every incoming dimming status telegram. The exception was swallowed by the gateway, so `OUTPUT_VALUE` was never updated from device feedback. Fixed to `0.0` (the semantic resolver overrides the value anyway).
- **UTE teach-in success log showed gateway address instead of device address**: `response.sender` (the gateway's own sender slot) was logged as "device"; corrected to `response.destination`.
- **4BS re-teach-in crash when `device.sender` is `None`**: `response_for_query()` was called with `existing.sender` directly; if the device had been added before `start()` (base ID not yet available), this is `None`, leading to `AttributeError` in `to_esp3()`. Now falls back to `__sender_id_for_learning` or `__base_id`.
- **`MetaDataObserver` constructor parameter name mismatch**: `__init__` used `on_state_change` while the parent `Observer` dataclass field is `on_observation`; the callback was stored correctly (passed positionally) but the keyword argument in `gateway.add_device()` used the wrong name. Both renamed to `on_observation`.
- **UTE re-teach-in incorrectly fired `DeviceTaughtInCallback` and logged "successfully registered"**: the log line and callback were outside the `if existing is None:` guard, so they fired even for re-teach-ins of already-registered devices.
- **`LEARN_TELEGRAM` always used BaseID+0 for sender-addressed devices**: when `device.sender` was unset (device added via `add_device()` without explicit sender), the LEARN_TELEGRAM path fell back to `self.base_id` regardless of EEP type. For sender-addressed EEPs (`uses_addressed_sending=False`) the gateway now allocates the next free BaseID+n slot, persists it on `device.sender` and `device.config["sender_slot"]`, so the Eltako device learns a unique sender address rather than the shared BaseID+0.
- **`start_learning()` left gateway in broken state on invalid `sender_id`**: state mutations (`__is_learning`, `__allow_teach_out`, `__focus_device`) happened before the `sender_id` validity check, so a `ValueError` left the gateway with `__is_learning=True` but no timeout task or deadline. Validation now runs first.
- **`asyncio.get_event_loop()` replaced with `get_running_loop()`** in `start_learning()` and `__tick_learning_remaining()`.
- **Learning mode is now stopped on disconnect**: previously, `stop_learning()` was not called from `connection_lost()`, so the learning window remained nominally active (countdown ticking, `learning_active=True`) while the gateway was disconnected or reconnecting — a state in which no teach-in telegrams can be received. Learning mode is now cancelled immediately on any disconnect; the user must re-trigger it after reconnection.


### Internal / maintenance
- **`remove_device()` now clears the sender from `__known_senders`**: previously, removing a device left its EURID in the internal seen-senders set, suppressing future `NewDeviceCallback` notifications for that address.
- **`__known_senders` changed from `list` to `set`**: membership test runs on every received telegram; `set` gives O(1) lookup vs. O(n) for `list`.
- **`Address.__eq__` returns `NotImplemented` for non-`Address` types** instead of raising `TypeError`.
- **`CommonCommandTelegram.optional_data` default corrected** from `None` (wrong type) to `b""`; removed now-redundant `__post_init__` null-check.
- **`stop_learning()` is now a no-op when learning is not active**, preventing a spurious "Learning mode stopped" log entry on every disconnect.
- **`send_esp3_packet()`: send callbacks now fire after the serial write**, not before; debug log moved to pre-write position.
- Minor: removed dead `hasattr` check in `gateway_command()`; removed trailing `continue` in reconnect loop; `Optional[X]` → `X | None` in `SendResult`; `bytes +=` chain in `ERP1Telegram.to_esp3()` replaced with a single concatenation expression.

### Other
- Double space removed from 4BS teach-in response log string.

## [0.13.2] — 2026-04-18

### Internal / maintenance
- **Switched serial backend from `pyserial-asyncio-fast` to `serialx==1.2.3`**: no public API changes; `gateway.py` and `protocol/esp3/protocol.py` updated to import `serialx` directly.

## [0.13.1] — 2026-04-12

### Bug fixes
- **`SemanticResolver` signature mismatch in six EEP modules**: resolvers in `a5_06.py` (`_a5_06_illumination_resolver`, `_a5_06_eltako_illumination_resolver`) and `d2_01.py` (`_resolve_switch_state`, `_resolve_output_value`, `_resolve_energy`, `_resolve_power`) were declared with only two positional arguments `(raw, scaled)` instead of the required three `(raw, scaled, config)`, causing a `TypeError` when any of those EEPs received a telegram.

## [0.13.0] — 2026-04-11

### Breaking changes
- **`Dim` → `CentralDim`**, **`Switch` → `CentralSwitch`**, **`Instructable.DIM` → `CENTRAL_DIM`**, **`Instructable.SWITCH` → `CENTRAL_SWITCH`**: A5-38-08 lighting instructions prefixed with `Central` to reflect the "central command gateway" profile and avoid confusion with D2-01's `SetSwitchOutput`. Module `semantics/instructions/dimmer.py` renamed to `central_command.py`.
- **`ToggleLearning` → `LearningToggle`**, **`Instructable.TOGGLE_LEARNING` → `LEARNING_TOGGLE`**: class name, instructable constant, and entity id `learning_toggle` now all use the same noun-first word order.
- **`TeachIn` → `LearnTelegram`**, **`Instructable.TEACH_IN` → `LEARN_TELEGRAM`**: renamed to match Eltako documentation terminology. Module `semantics/instructions/teach_in.py` renamed to `learn_telegram.py`.
- **`EEPSpecification.teach_in_payload` → `learn_telegram_payload`**: field renamed to match the instruction rename.
- **`start_learning(focus_device=...)` → `start_learning(for_device=...)`**: parameter renamed to align with `LearningToggle.for_device`.

### Bug fixes
- **A5-7F-3F FSB open/close commands raised `ValueError: Unknown telegram type`**: the open and close encoders used `EEPMessageType(id=1)` / `id=2)`, treating the message type ID as a semantic command selector. For `SimpleProfileSpecification` the ID is a telegram-definition lookup key and only `0` is valid. Fixed by setting `id=0` in all three encoders; the `DIR` field already encodes the direction distinction.

## [0.12.7] — 2026-04-05

### New features
- **`ToggleLearning` instruction + `Instructable.TOGGLE_LEARNING`**: new `ToggleLearning()` command to start/stop gateway learning mode from the instruction pipeline. When `for_device: EURID | None` is set, the gateway enters **focused learning mode** — UTE and 4BS teach-in telegrams from any EURID other than `for_device` are silently ignored during the window, preventing accidental registration of other devices. Exported from the top-level package.
- **`DeviceSpec.gateway_entities`**: second entity list on `DeviceSpec` for entities that are sourced from the **gateway device** but rendered on the device's config page. The integration observes and commands these via the gateway's EURID. Currently populated with `learning_toggle` and `learning_remaining` for sender-addressed devices that have no fixed `teach_in_payload` (i.e. require the gateway to listen for an inbound teach-in from the device).
- **`sender_slot` entity injected for all devices**: `device_spec()` now always appends a `sender_slot` `CONFIG_ENUM` entity (options: `"auto"`, `"0"`–`"127"`, `"eurid"`; default `"auto"`) to `DeviceSpec.entities`. Setting it via `set_device_config(address, "sender_slot", value)` immediately updates `device.sender`; a collision check raises `ValueError` if the target slot is already in use by another device. The initial value is seeded at `add_device()` time from the device's current sender address.
- **Gateway learning-mode entities**: five new entities added to `gateway.gateway_entities`:
  - `learning_active` — `Observable.LEARNING_ACTIVE` (bool); `True` while a learning session is open
  - `learning_remaining` — `Observable.LEARNING_REMAINING` (seconds); counts down from the timeout once per second via `loop.call_later()`
  - `learning_toggle` — trigger entity accepting `Instructable.TOGGLE_LEARNING`
  - `learning_timeout` — `CONFIG_NUMBER` controlling the default learning window length (seconds)
  - `learning_sender` — `CONFIG_ENUM` selecting which sender slot the gateway uses when responding during teach-in
- **Focused learning mode**: `start_learning(focus_device: EURID | None = None)` — when `focus_device` is set, the UTE and 4BS handlers reject telegrams from any other EURID before processing them. `stop_learning()` clears the focus. Allows integrations to retrigger teach-in for a specific device from the device's config page without the risk of registering an unrelated device.
- **`Observable.LEARNING_ACTIVE`** (bool) and **`Observable.LEARNING_REMAINING`** (seconds) added.

## [0.12.6] — 2026-04-01

### New features
- **`INSTRUCTION_FOR: dict[Instructable, type[Instruction]]`**: library-maintained mapping from every `Instructable` constant to its `Instruction` subclass. Integrations can use this instead of maintaining their own map, eliminating silent gaps when new instructables are added. Exported from the top-level package.

## [0.12.5] — 2026-04-01

### New features
- **`TeachIn` instruction**: new `TeachIn()` command for sender-addressed Eltako devices (FSB shutters, FUD/FSR dimmers/relays). After `add_device()`, call `await gateway.send_command(address, TeachIn())` to register the gateway's sender slot with the device. Exported from the top-level package.
- **`Instructable.TEACH_IN`**: new `"teach_in"` instructable constant.
- **`EEPSpecification.teach_in_payload: bytes | None`**: fixed 4-byte learn telegram payload on specs that require it. The gateway bypasses `EEPHandler.encode()` for `TEACH_IN` and sends the payload directly as a 4BS ERP1 telegram.
- **`EEP.variant` field**: new optional `variant: str | None` parameter on `EEP` for manufacturer-specific profile disambiguation where the same EEP bytes are reused for incompatible payloads. String form: `"A5-7F-3F.ELTAKO.FSB"`; `DeviceType` ID: `"ELTAKO/A5-7F-3F/FSB"`. Variant is a registration-time discriminator — never carried on the wire.
- **`EEP_A5_7F_3F_ELTAKO_FSB`**: full spec for Eltako FSB14/FSB61/FSB71 roller-shutter actuator (`A5-7F-3F.ELTAKO.FSB`). Covers stop/open/close commands with configurable travel time, cover state decoding from completed-movement telegrams, and teach-in support.
- **`EEP_A5_38_08_ELTAKO`**: new Eltako-specific variant of A5-38-08 (`A5-38-08.ELTAKO`) for FUD/FSR sender-addressed dimmers and relays. Identical to `EEP_A5_38_08` but adds `teach_in_payload` and a `teach_in` config entity. Eltako device type entries (`FUD61NPN`, `FLD61`) updated to reference this variant.
- **`Instruction.action` declared in base class**: `ClassVar[Instructable]` contract is now part of `Instruction` itself, enabling correct typing wherever `command: Instruction` is used.
- **`EEP.__hash__` / `__eq__` include `variant`**: `EEP("A5-7F-3F.ELTAKO")` and `EEP("A5-7F-3F.ELTAKO.FSB")` are now different keys. Existing EEPs without a variant (`variant=None`) are unaffected.
- **`EEP_A5_7F_3F_ELTAKO` renamed to `EEP_A5_7F_3F_ELTAKO_FSB`**.


## [0.12.4] — 2026-03-30

### Bug fixes
- **`Address` string parsing rejects malformed parts**: each colon-separated part must now be exactly 2 hex characters; previously a 3-digit part (e.g. `"01:AAA:BB:CC"`) was silently truncated to a wrong integer value.

## [0.12.3] — 2026-03-30

### New features
- **`Gateway.is_connected` property**: new read-only boolean property for direct connection-status polling, complementing the existing observer pattern.

### Improvements
- **`connection_status` gateway entity** now carries `EntityCategory.DIAGNOSTIC`.
- **EEP implementation guide** added at `docs/IMPLEMENT_EEP.md`.

## [0.12.2] - 2026-03-29

### Improvements
- **`Observable` member type annotations added**: added type annotations to `name`, `kind`, `unit`, and `possible_values`.

## [0.12.1] — 2026-03-29

### Bug fixes
- **ESP3 protocol buffer always advanced past processed frames**: packet creation (`ESP3PacketType(packet_type)`) and gateway dispatch (`process_esp3_packet`) are now wrapped in `try/except/finally` so `del buffer[:total_len]` runs unconditionally. Previously, an unknown packet-type byte would raise `ValueError` before the buffer was consumed, causing the same frame to be re-parsed in an infinite loop (fixes [#2](https://github.com/henningkerstan/enocean-async/issues/2)).
- **4BS teach-in tolerates unknown manufacturer IDs**: `Manufacturer.from_id()` is now wrapped in `try/except ValueError` so unrecognized manufacturer codes fall back to `Manufacturer.RESERVED` instead of raising an exception.

## [0.12.0] — 2026-03-25

### Breaking changes
- **`Dim.use_relative`** default changed from `True` to `None` (sentinel for "use device config"). Explicit `True`/`False` still works; `None` (the new default) defers to device config `"dimming_mode"` (`"relative"` → EDIMR=1, `"absolute"` → EDIMR=0; falls back to `"relative"`).

### New features
- **A5-38-08 `dimming_mode` config entity** now active: `_DIM_MODE_SELECT` (`EnumOptions(options=("relative", "absolute"), default="relative")`) is consulted by `_encode_dim` when `Dim.use_relative` is `None`.

### Internal / maintenance
- **`py.typed` marker added** (PEP 561): the package now ships inline type information. Type checkers (mypy, pyright, pylance) will pick up type hints automatically without stubs.
- Missing return type annotations added throughout (`gateway.py`, `address.py`, `eep/id.py`, `protocol/esp3/protocol.py`, `semantics/observers/metadata.py`).


## [0.11.0] — 2026-03-24

### Breaking changes
- **`Device.options` → `Device.config`**: the per-device runtime config dict is now `device.config`; update all read / write call sites.
- **`Entity.option_spec` → `Entity.config_spec`**: the EEP-level config spec field is renamed; update any code that accesses this attribute directly.
- **`EntityType.OPTION_ENUM` → `EntityType.CONFIG_ENUM`** (value `"config_enum"`) and **`EntityType.OPTION_NUMBER` → `EntityType.CONFIG_NUMBER`** (value `"config_number"`): update any code matching on these enum members or their string values.
- **`Gateway.set_device_option()` → `Gateway.set_device_config()`**: rename call sites.
- **`Gateway.add_device(options=...)` → `Gateway.add_device(config=...)`**: rename keyword argument.
- **`SemanticResolver` signature extended**: `(raw, scaled) → value` becomes `(raw, scaled, config) → value`; all custom resolver functions must accept a third `config: dict` positional argument (use `_config` if unused).
- **`Dim.ramp_time`** default changed from `0` to `None` (sentinel for "use device config"). Explicit `0` still means "ramp immediately"; `None` (the new default) defers to device config `"ramp_time"` (falls back to `0`). Code that relied on the old `0` default continues to work via config fallback, but typed call sites that previously passed `ramp_time=0` explicitly are unaffected.
- **`Dim.store`** default changed from `False` to `None` (sentinel for "use device config"). Explicit `False`/`True` still works; `None` (the new default) defers to device config `"store"` (falls back to `False`).

### New features
- **`BoolOption(default=False) → EnumOptions`** — convenience factory exported from `enocean_async`; shorthand for `EnumOptions(options=("no", "yes"), default="yes" if default else "no")`.
- **A5-38-08 `store` config entity**: `Entity(id="store", config_spec=BoolOption(), category=CONFIG)` added to the EEP spec; `"store"` is now auto-populated in `Device.config` at `add_device()` time (default `"no"`). The `_encode_dim` encoder maps `"yes"` → `STR=1`, `"no"` → `STR=0`.
- **Inverse brightness scaling in observe path**: A5-38-08 `_resolve_edim` now applies the inverse of the `min_brightness` / `max_brightness` scaling used when sending, so `Observable.OUTPUT_VALUE` is always reported in the caller's 0–100 % range regardless of brightness limits.
- **`EEPHandler.decode(telegram, config=None)`**: the optional `config: dict | None` argument is forwarded to all semantic resolvers; the gateway automatically passes the sender device's `Device.config`.

### Internal / maintenance
- All built-in semantic resolvers updated to the three-argument `(raw, scaled, config)` signature.


## [0.10.0] — 2026-03-23

### Breaking changes
- **F6-02 simultaneous button presses**: combo entity IDs (`ab0`, `ab1`, `a0b1`, `a1b0`) are removed. A two-button press (SA=1) now fires two separate atomic `PRESSED` events — one for each button (`a0`/`a1`/`b0`/`b1`) — with identical timestamps. Update any callback logic that matched on combo entity IDs.

## [0.9.0] — 2026-03-22

### Breaking changes
- `gateway.base_id`, `gateway.eurid`, `gateway.version_info`, `gateway.base_id_remaining_write_cycles` are now plain sync properties returning the cached value (or `None` before `start()`). Remove all `await` from call sites; the values are guaranteed non-`None` after `start()` returns.
- `gateway.is_valid_sender()` is now a sync method (`def`, not `async def`).
- `gateway.sender_slots` is now a plain sync property (no `await` needed); returns `{}` before `start()`.

### New features
- `gateway.fetch_base_id()` and `gateway.fetch_version_info()` — new async methods to explicitly request and cache gateway info from the module; called automatically by `start()`

## [0.8.0] — 2026-03-22

### Breaking changes
- **D2-01**: `QUERY_ACTUATOR_STATUS` and `QUERY_ACTUATOR_MEASUREMENT` instructables moved from the channel switch entity to dedicated `query_status` / `query_measurement` trigger entities. The switch entity now carries only `SET_SWITCH_OUTPUT`.

### New features
- **Gateway device observables**: the gateway itself is now observable. Three entities are available via `gateway.gateway_entities`:
  - `connection_status` — `Observable.CONNECTION_STATUS` (`"connected"` / `"disconnected"` / `"reconnecting"`); source `ObservationSource.GATEWAY`
  - `telegrams_received` — count of ERP1 telegrams received since `start()` (never reset on reconnect)
  - `telegrams_sent` — count of ERP1 telegrams sent since `start()` (never reset on reconnect)
- `add_observation_callback()` immediately replays the current connection status to newly registered subscribers via `loop.call_soon`
- `ObservationSource.GATEWAY = 2` — new source value for gateway-originated observations (connection status changes)
- **A5-38-08 cover receive**: CMD=7 / FUNC=0 / PAF=1 status telegrams are now decoded into `POSITION` (0–100 %) and `ANGLE` (0–100 %) observables; a new `cover` entity exposes `COVER_STATE`, `POSITION`, and `ANGLE`
- **D2-01 trigger entities**: `query_status` entity (all variants) exposes `QUERY_ACTUATOR_STATUS`; `query_measurement` entity (metering variants) exposes `QUERY_ACTUATOR_MEASUREMENT`
- **Entity option defaults**: `EnumOptions.default: str | None` and `NumberRange.default: float | None` added; all built-in configurable entities (dimming mode, brightness limits, ramp time, repositioning mode) carry sensible defaults

### Internal / maintenance
- Teach-in response tasks (UTE + 4BS) stored in `__background_tasks` set and cancelled in `stop()`; eliminates potential "task was destroyed but it is pending" warnings on gateway shutdown

### Bug fixes
- **A5-38-08** missing entity declaration added: `Entity(id="light", observables={OUTPUT_VALUE}, actions={DIM, SWITCH})`; `EntityType.DIMMER` is now discoverable for this EEP

## [0.7.0] — 2026-03-14

### Breaking changes
- `EEP` constructor redesigned: accepts `str | list[int]` instead of positional ints; `from_string()` classmethod removed; `__repr__` now returns `"A5-02-05"` (not `"EEP(A5-02-05)"`)
  - String form: `EEP("A5-02-05")`, `EEP("A5-08-01", Manufacturer.ELTAKO)`
  - List form for protocol-level use: `EEP([0xA5, 0x02, 0x05])`
- `start_learning()` parameter renamed: `timeout_seconds` → `timeout`; default changed from 60 to 30
- `start_learning()` now raises `RuntimeError` immediately if the gateway's base ID is not yet available (previously the error surfaced later at first teach-in)
- `Gateway.add_device()` signature changed: `eep: EEP` replaced by `device_type: DeviceType`; use `device_type_for_eep(EEP("F6-02-01"))` to obtain a generic DeviceType from an EEP string
- `Gateway.add_device()` now raises `ValueError` if the device address is already registered (previously silently overwrote)
- `Device.eep` is now a read-only property backed by `Device.device_type`; `Device.device_type: DeviceType` is the new primary field
- `Address` API simplified — removed `to_number()` (use `int(addr)`), `to_string()` (use `str(addr)`), `to_bytelist()` (use `.bytelist`), `to_json()`, `from_number()`, `from_string()` (pass value directly to constructor), `broadcast()`, and `validate_string()`
- `Gateway.entities()` renamed to `Gateway.device_specs` (now a `@property`)
- `DeviceDescriptor` renamed to `DeviceSpec`; module `semantics/device_descriptor.py` → `semantics/device_spec.py`; `Gateway.device_descriptor(address)` → `Gateway.device_spec(address)`; `Gateway.device_descriptors` → `Gateway.device_specs`
- `Observable.PUSH_BUTTON` renamed to `Observable.BUTTON_EVENT` (string value `"button_event"`)
- `EntityType.PUSH_BUTTON` renamed to `EntityType.BUTTON` (string value `"button"`)
- `PushButtonObserver` renamed to `ButtonObserver`; `F6_02_01_02PushButtonObserver` → `F6_02_01_02_ButtonObserver`; `f6_push_button_factory()` → `f6_button_factory()`; module `semantics/observers/push_button.py` → `semantics/observers/button.py`
- `Manufacturer` enum redesigned: previously a `StrEnum` (member value = display name); now a plain `Enum` with `(id: int | None, display_name: str)` tuple values. Access the 11-bit Alliance code via `.id` (or `None` for non-Alliance members); display name via `.display_name` or `str(m)`; reverse lookup via `Manufacturer.from_id(id)`. Enum member names stripped of legal-entity suffixes (`ENOCEAN_GMBH` → `ENOCEAN`, `PERMUNDO_GMBH` → `PERMUNDO`, `HOPPE_HOLDING_AG` → `HOPPE`, etc.) and generic descriptors shortened (`EUROTRONIC_TECHNOLOGY_GMBH` → `EUROTRONIC`, `AWAG_ELEKTROTECHNIK_AG` → `AWAG`, `DEUTA_CONTROLS_GMBH` → `DEUTA`, etc.); also fixes two typos (`HUBBEL_LIGHTNING` → `HUBBELL`, `AUTANI_LCC` → `AUTANI`). `ManufacturerID` (separate IntEnum) is removed — its functionality is merged into `Manufacturer.id`.

### New features
- **`DeviceSpec`** (`semantics/device_spec.py`) — built by `gateway.device_spec()` (no longer a method on `EEPSpecification`); includes `device_type: DeviceType` (manufacturer + model + EEP) and `entities` (from EEP spec + 3 gateway-injected metadata entities).
- **`DEVICE_TYPES: dict[str, DeviceType]`** — O(1) catalog lookup by stable `DeviceType.id` string (e.g. `DEVICE_TYPES["NODON/SIN-2-RS-01"]`); exported from top-level package.
- **`Observable.possible_values: list[str] | None`** — ENUM-kinded observables now carry their possible string values as an intrinsic property. Populated for `BUTTON_EVENT` (`pressed`, `clicked`, `held`, `released`), `COVER_STATE`, `WINDOW_STATE`, and `PILOT_WIRE_MODE`.
- **A5-12-00 through A5-12-03** (automated meter reading): full semantic layer with DT-conditional resolvers — `_cumulative_resolver` / `_current_resolver` factory functions select the correct value and unit based on the `DT` (data-type) flag in each telegram. Observables: `COUNTER` / `COUNTER_RATE` (A5-12-00), `ENERGY` / `POWER` (A5-12-01), `GAS_VOLUME` / `GAS_FLOW` (A5-12-02), `WATER_VOLUME` / `WATER_FLOW` (A5-12-03).
- **New `Observable` metering members**: `GAS_VOLUME` (`"m³"`), `GAS_FLOW` (`"l/s"`), `WATER_VOLUME` (`"m³"`), `WATER_FLOW` (`"l/s"`), `COUNTER` (dimensionless), `COUNTER_RATE` (dimensionless).
- **`DeviceType` catalog** (`eep/device_type.py`): associates a manufacturer and model name with an EEP. The catalog (`DEVICE_TYPES`) contains generic entries (auto-derived from `EEP_SPECIFICATIONS`, one per supported EEP) and manufacturer-specific entries (known physical products). Key API:
  - `DeviceType(manufacturer, model, eep, description)` — frozen dataclass
  - `device_type_for_eep(eep) -> DeviceType` — free function; raises `KeyError` for unsupported EEPs
  - `DeviceType.id` — stable `{NAMESPACE}/{CODE}` string (e.g. `"EEP/A5-02-01"`, `"ELTAKO/FAH65S"`, `"ELTAKO/A5-06-01"` for an Eltako-specific EEP variant)
  - `DEVICE_TYPES: dict[str, DeviceType]` — full catalog keyed by `DeviceType.id`, exported from top-level package
- Full UTE teach-in: EEP validation, auto-registration, bidirectional response, sender pool allocation
- Full UTE teach-out: `TEACH_IN_DELETION` and toggle `TEACH_IN_OR_DELETION_OF_TEACH_IN` handling; requires `allow_teach_out=True` in `start_learning()`
- 4BS teach-in: learning mode guard + auto-registration (with profile); profileless telegrams are logged and ignored
- 4BS teach-in bidirectional response: gateway always echoes the EEP back with `SENDER_ID_STORED` / `EEP_SUPPORTED` result bits; `learn_status=RESPONSE` telegrams are discarded to avoid processing loopback responses
- 4BS re-teach-in: same-EEP re-teach-in is acknowledged and ignored; EEP-change re-teach-in updates the registered EEP and responds `ACCEPTED`
- 1BS teach-in: learning mode guard; `NewDeviceCallback` fires; no auto-registration (no EEP in telegram)
- `DeviceTaughtInCallback = Callable[[TaughtInDevice], None]` — fires after successful teach-in and auto-registration
- `Gateway.add_device_taught_in_callback()` to register teach-in callbacks
- `TaughtInDevice` dataclass (fields: `address: EURID`, `eep: EEP`) exported from `enocean_async`
- `EEPSpecification.uses_addressed_sending: bool` flag to distinguish destination-addressed (VLD) from sender-addressed (4BS actuator) devices; `A5-38-08` and `A5-20-01` set to `False`
- `start_learning()` log message now shows the effective sender address(es) — addressed devices (BaseID+0) and the next available sender-addressed slot
- `Address` constructor now accepts `bytes`, `bytearray`, or `list[int]` (4-element big-endian) in addition to `int` and `str`
- `Address.bytelist` property (replaces `to_bytelist()` method)
- `Entity` exported from the top-level `enocean_async` package

### Bug fixes
- `BaseAddress` upper bound corrected from `FF:FF:FF:80` to `FF:FF:FF:FE` (the broadcast address `FF:FF:FF:FF` is excluded; valid base address sender slots extend to `FF:FF:FF:FE`)
- D2-01 channel entity_ids changed from observable-name strings (`"switch_state"`, `"output_value"`, …) to `"ch1_switch_state"`, `"ch2_switch_state"`, … (channel-prefixed, 1-indexed, one entity per observable)
- `gateway.remove_device()` now calls `observer.stop()` on all observers before deregistering; `CoverObserver.stop()` cancels the watchdog timer handle and `ButtonObserver.stop()` cancels hold/release timers, preventing asyncio task leaks
- **D2-20-02** missing entity declaration added: `Entity(id="fan", observables={FAN_SPEED}, actions={SET_FAN_SPEED})`; `EntityType.FAN` is now discoverable for this EEP

### Internal / maintenance
- `SUPPORTED_DEVICES.md` replaces `SUPPORTED_EEPS.md`; auto-generated by `scripts/generate_list_of_devices.py` (replaces `generate_list_of_eeps.py`); contains two sections — manufacturer-specific entries (sorted by manufacturer/model) and generic EEP entries (sorted by RORG/func/type) — each with Entities and Instructions columns. A pre-commit hook (`generate-supported-devices`) regenerates it automatically on any change under `enocean_async/eep/`.
- Sender address pool: lowest free BaseID+1…+127 slot allocated at teach-in time for sender-addressed devices; derived on-demand from device registry
- UTE response encoding (`to_erp1()`) completed; `from_erp1()` length check corrected
- 4BS teach-in classes (`FourBSTeachInTelegram`, `FourBSLearnType`, `FourBSLearnStatus`, `FourBSTeachInResult`, `FourBSEEPResult`) moved to `protocol/erp1/fourbs.py`
- Docs moved to `docs/` folder; all README cross-links updated to absolute GitHub URLs
- `Entity` and `EntityType` moved to `semantics/entity.py` (merged from separate `entity_type.py`)
- `ObserverFactory` moved to `semantics/observer_factory.py`; `SemanticResolver` and `InstructionEncoder` type aliases moved to `semantics/types.py`; `DeviceSpec` moved to `semantics/device_spec.py`; all re-exported from `eep/profile.py` for backward compatibility
- D2-01 `EEPSpecification` now carries static `entities` derived from per-variant `channels`, `dimming`, `metering`, and `pilot_wire` flags; one `Entity` per observable per channel (`"ch1_switch_state"`, `"ch1_error_level"`, …); `ScalarObserver` gains `entity_id_prefix` / `entity_id_offset` / `entity_id_suffix` parameters to support the `"ch{n}_{observable}"` naming scheme
- `Observer.stop()` no-op added to base class; `gateway.remove_device()` calls it on all registered observers; `ButtonObserver.stop()` cancels pending hold/release timer handles
- `CoverObserver` watchdog refactored from `asyncio.Task` + `await asyncio.sleep()` to `loop.call_later()` / `asyncio.TimerHandle`; eliminates the `try/except CancelledError` guard


## [0.6.0] — 2026-03-08

### Breaking changes
- `Observation` fields renamed: `device_id` → `device`, `entity_id` → `entity`
- `Observation.time_elapsed` removed
- `EEPMessage.interpreted_values` renamed to `decoded`; `ValueWithUnit` renamed to `ValueWithContext` (with new optional `name` field)
- `Device.address` restricted to `EURID` only (was `EURID | BaseAddress`)
- `Gateway`'s device registry now only allows to register `EURID`s; also the new device callback only is emitted on `EURID`s
- `Device.telegrams_received` removed (was dead code)
- `NewDeviceCallback` now only fires for EURID senders; BaseAddress senders are silently tracked

### Internal / maintenance
- Single `__devices: dict[EURID, Device]` registry replaces the previous two-dict approach (`__known_device_eeps` + `__devices`)
- Docstrings added to `Observation` and `ObservationSource`


## [0.5.3] — 2026-03-07

### Bug fixes
- Fixed A5-02 temperature family readings


## [0.5.2] — 2026-03-07

### Internal / maintenance
- Simplified PushButton state machine


## [0.5.1] — 2026-03-07

### New features
- Added `value_kind` and `entity_kind` to observations


## [0.5.0] — 2026-03-06

### Breaking changes
- Major semantic refactoring: `Capability` renamed to `Observer`; `EntityStateChange` renamed to `Observation`
- `ObservableUID` → `Observable`; `ActionUID` → `Action`; `Action` → `Command`
- ERP1/ESP3 modules moved into `protocol` subpackage
- Receive and send sides made structurally comparable via `Instructable`/`Instruction`
- Device and version model flattened

### New features
- Push-button events renamed for clarity

### Internal / maintenance
- Restructured into submodules; updated documentation


## [0.4.2] — 2026-03-07 (retroactive patch)

### Bug fixes
- Fixed inverted temperature range in EEP A5-02 (range minimum was treated as maximum)


## [0.4.1] — 2026-03-01

### New features
- Added EEP A5-20-01 (HVAC valve actuator) and the full A5-10 family (room operating panels)
- Added support for inverted ranges in scalar decoding (where `min_range > max_range` in the EEP spec)
- Improved binary enum handling in the A5-10 family


## [0.4.0] — 2026-03-01

### Breaking changes
- Revised public API exports — some symbols moved or renamed (see `enocean_async/__init__.py`)


## [0.3.0] — 2026-03-01

### Breaking changes
- Major refactoring introducing new wording and semantics throughout the library
- Typed `Action` system introduced; send pipeline restructured
- Command byte added to telegrams

### New features
- Full UTE teach-in support (automatic bidirectional response)
- EEP D2-01 family: multi-channel support with channel distinction
- Auto-reconnect on connection loss
- Typed Actions for the send pipeline


## [0.2.0] — 2026-02-24

### Breaking changes
- Architecture change: device type removed; capabilities moved to EEP layer

### New features
- EEP A5-02 temperature sensor family
- EEP A5-06 / A5-07-03 illumination and voltage / motion sensors
- EEP A5-08 light, temperature and occupancy sensors
- EEP A5-38-08 dimmer gateway (dimming command)
- EEP D2-05-00 cover (position/angle receive and query)
- EEP D2-20-02 fan speed controller
- EEP F6-10-00 window handle
- EEP 4BS teach-in telegram parsing
- Metadata capability: RSSI, last-seen timestamp, telegram count
- Cover state inference (`OPEN`/`CLOSED`/`PARTIALLY_OPEN`)
- Push button release timeout
- Destination address field in `EEPMessage`
- Passive EEP parsing for unknown senders when destination is known


## [0.1.1] — 2026-02-18

### Bug fixes
- Fixed `ERP1Telegram.__eq__`
- Improved gateway connection error message


## [0.1.0] — 2026-02-17

### New features
- Sender filter on ERP1/EEP callbacks
- Callback for parsing failures
- Device registration / deregistration on the gateway
- Learning mode with configurable timeout
- UTE teach-in: manufacturer information parsing
- `Manufacturers` enum
- Decoder for EEP F6-02-XX rocker switches
- Partial implementation of EEP D2-20-00
- `add_response_callback` function
- Improved logging throughout

### Internal / maintenance
- Refactored into separate protocol and gateway modules
- New EEP key-value dict approach (replaces dedicated subclasses)


## [0.0.2] — 2026-02-10

### Internal / maintenance
- Renamed example scripts


## [0.0.1] — 2026-02-08

Initial release.

### New features
- ESP3 frame parsing and async serial communication
- ERP1 telegram parsing (RORG, sender EURID, RSSI, security level)
- Base ID read and write (with write-cycle counter)
- Additional gateway callbacks
- Basic packet parsing with CRC validation
