# enocean-async
A light-weight, asynchronous, fully typed Python library for communicating with EnOcean devices through a USB gateway or a module on the network. Based on [serialx](https://pypi.org/project/serialx/) and the [EnOcean Serial Protocol Version 3 (ESP3)](https://www.enocean.com/wp-content/uploads/Knowledge-Base/EnOceanSerialProtocol3-1.pdf). Modules which speak the older ESP2 are supported as well, see [ESP2 modules](#esp2-modules).

## At a glance

- **Meaningful values, not raw bits:** telegrams become observations of named entities, such as a temperature in °C, a window state, a button press or a cover position, each observable with one unit. An application needs no code per profile.
- **Broad profile support:** more than 190 EnOcean Equipment Profiles, standard ones and manufacturer variants, written from the specification and each covered by tests. Profiles are declarative data, so a new one is mostly a field table.
- **Devices by name, teach-in built in:** a catalog of more than 90 products from 8 manufacturers, including the operating modes of devices that send different profiles depending on a setting; UTE and 4BS teach-in with automatic answers, and sender addresses managed per device.
- **ESP3 and ESP2 behind one API:** current ESP3 modules and older ESP2 modules such as the Eltako FAM-USB.
- **asyncio-native, fully typed, well tested:** one runtime dependency ([serialx](https://pypi.org/project/serialx/)), every function annotated and checked by mypy in CI, and more than 3,100 test cases, including telegrams captured from real devices.

> **Note:** The API may still change (even significantly!). Feedback and contributions are welcome.


## Features

### Receive pipeline — observables
Incoming radio telegrams are decoded into typed `Observation` objects. Callbacks are available at every stage for lower-level access:

```python
# Stage 4 — semantic: one Observation per entity per device
gateway.add_observation_callback(lambda obs: print(obs))
# Observation(device=…, entity='temperature', values={Observable.TEMPERATURE: 21.3}, …)

# Stage 3 — decoded EEP message (field values + semantic entities)
gateway.add_eep_message_received_callback(lambda msg: ..., sender_filter=device_address)

# Stage 2 — parsed ERP1 telegram (RORG, sender, raw payload bits)
gateway.add_erp1_received_callback(lambda erp1: ...)

# Stage 1 — raw ESP3 packet (before any parsing)
gateway.add_esp3_received_callback(lambda pkt: ...)
```

`Observable` members are stable string constants (`Observable.TEMPERATURE`, `Observable.ILLUMINATION`, `Observable.SWITCH_STATE`, `Observable.POSITION`, `Observable.COVER_STATE`, `Observable.ENERGY`, `Observable.POWER`, `Observable.GAS_VOLUME`, `Observable.GAS_FLOW`, `Observable.WATER_VOLUME`, `Observable.WATER_FLOW`, …). Each member carries its native unit as `Observable.TEMPERATURE.unit == "°C"`.

### Send pipeline — typed instructions
Instructions are sent to devices using typed `Instruction` subclasses:

```python
from enocean_async import CoverSetPositionAndAngle, CoverStop, SetSwitchOutput

await gateway.send_command(destination=device_address, command=CoverSetPositionAndAngle(position=75))
await gateway.send_command(destination=device_address, command=CoverStop())
await gateway.send_command(destination=device_address, command=SetSwitchOutput(output_value=100))
```

`send_command()` raises `ConnectionError` if the gateway is not connected to the module, e.g. while it reconnects; nothing is sent then.

### Device management
```python
from enocean_async import DeviceType, EEP, EURID

# Register by EEP — DeviceType.generic() looks up the generic catalog entry
# (the same entry as DEVICE_TYPES["EEP/D2-05-00"])
gateway.add_device(address=EURID("01:23:45:67"),
                   device_type=DeviceType.generic(EEP("D2-05-00")),
                   name="Living room blind")

# Or register a known manufacturer-specific product from the catalog
from enocean_async import DEVICE_TYPES
nodon_shutter = DEVICE_TYPES["NODON/SIN-2-RS-01"]
gateway.add_device(address=EURID("01:23:45:67"), device_type=nodon_shutter)
```

`DeviceType.generic(eep)` raises `KeyError` for unsupported EEPs; it never returns a specific product, which can only be chosen by its ID. `DEVICE_TYPES` is a `dict[str, DeviceType]` keyed by `DeviceType.id`, containing generic entries (one per supported EEP, `manufacturer=None`) and manufacturer-specific entries (known physical products). Each `DeviceType` has a stable `id` string in `NAMESPACE/CODE` format (e.g. `"EEP/D2-05-00"`, `"NODON/SIN-2-RS-01"`).

#### Entities a device gets when it first reports them
Most entities come with the EEP, but for some the profile cannot say whether a device has them. A device gets such an entity the first time it reports it:

- readings in SIGNAL telegrams, e.g. the energy level: no EEP says whether a device sends them (table below);
- the further channels and tariffs of a meter (A5-12): the profile does not say how many a meter has. Channel or tariff 0 is the entity named after the observable (`counter`, `energy`, `gas_volume`, `water_volume`); the others are numbered from 1 like the channels of other profiles: raw channel 1 is `ch2_counter` (and `ch2_counter_rate`), raw tariff 1 is `tariff2_energy`.

```python
def on_entity_added(address, entity, observation):
    # e.g. entity.id == "energy_level" or "ch2_counter"; device_spec(address) has it from now on.
    # observation is the reading that made it known; it is also emitted as an
    # Observation right after, which may be before your entity exists
    remember(address, entity.id)  # your own storage

gateway.add_device_entity_added_callback(on_entity_added)

# after a restart, hand the remembered IDs back, so the device has these entities from the start
gateway.add_device(address=EURID("01:23:45:67"), device_type=nodon_shutter,
                   additional_entities=["energy_level"])
```

| Entity | Reading | From SIGNAL message |
|---|---|---|
| `energy_level` | Remaining energy in %; 0 is the last message of a device that loses power | `0x06` |
| `backup_battery_level` | Charge of the backup battery in % | `0x10` |
| `harvester_energy` | What the energy harvester delivers at its place: `very_good` … `very_bad` | `0x0D` |

A SIGNAL telegram also counts for `last_seen`, `rssi` and `telegram_count` of its device. A device registered with an EEP this library does not support gets no such entity. `add_signal_received_callback()` hands over every received SIGNAL telegram, also those without a reading and those of senders that are not registered.

#### Per-device configuration

Devices support per-device runtime config values (brightness limits, ramp time, etc.). Defaults are populated automatically from the EEP spec at `add_device()` time and can be overridden at registration or updated later:

```python
# Override at registration time (other keys keep EEP defaults)
gateway.add_device(address=device_address, device_type=...,
                   config={"min_brightness": 20.0, "max_brightness": 80.0})

# Update at runtime
gateway.set_device_config(device_address, "ramp_time", 5)

# Rocker switches: when a press counts as held, and when a held button counts as released without a release telegram
gateway.set_device_config(rocker_address, "hold_threshold", 0.6)  # seconds, default 0.4; 0 = no hold
gateway.set_device_config(rocker_address, "release_timeout", 15)  # seconds after the hold, default 10; 0 = no timeout
```

A value is checked against its config entity: `set_device_config()` raises `ValueError` for a number outside its range or a value that is not one of its options. `add_device(config=...)` keeps the default for an invalid value and logs a warning.

A product of the device catalog can have config values of its own (`DeviceType.config`), which replace the defaults of its EEP for that product: they are the values the device starts with, and the `default` its config entities show in `device_spec()`. A key card switch, for example, has a `release_timeout` of 0, because its card stays in for long. A value given to `add_device()` still wins.

A product can also lack entities of its EEP (`DeviceType.absent_entities`): it never sends a value for them, or one that means nothing for it. `device_spec()` leaves them out, and no observation of them is passed on. A motion sensor that marks its supply voltage as not supported, for example, has no `supply_voltage`.

Config values are automatically applied in the send path (encoders) and the receive path (semantic resolvers).

`DeviceAddress` (`EURID | BaseAddress`) is the type of a device address throughout the gateway API: usually the device's own EURID, or a base address of another gateway which sends on behalf of the device (e.g. an actuator on a wired bus). `EURID`, `BaseAddress`, and `Address` all accept an `int`, a colon-separated hex string (`"01:23:45:67"`), or a 4-byte sequence (`bytes`, `bytearray`, `list[int]`). Use `int(addr)` and `str(addr)` for numeric/string conversion.

### Learning / teach-in
```python
from enocean_async import EEP, DeviceAddress

def on_taught_in(address: DeviceAddress, eep: EEP) -> None:
    print(f"New device: {address} ({eep})")

gateway.add_device_taught_in_callback(on_taught_in)
await gateway.start_learning(timeout=30)
# gateway now accepts teach-in telegrams and auto-registers devices
gateway.stop_learning()
```

Supported teach-in methods:
- **UTE**: automatic bidirectional response; sender address auto-allocated from the base ID pool
- **4BS with profile**: auto-registered when EEP is supported; bidirectional response always sent
- **Outbound learn telegram**: for Eltako-style sender-addressed actuators, call `await gateway.send_command(address, LearnTelegram())` to send a fixed 4BS payload that registers the gateway's sender slot with the device; `await gateway.teach_in(address)` sends it and waits for the answer of an Eltako relay or dimmer, and of a shutter, which is taken to answer the same way (`TeachInResult.ACKNOWLEDGED`, `REJECTED`, `NO_ANSWER`, `SENT` for a device without an answer, or `NOT_SENT` if the module refused to send)

1BS teach-in is intentionally not auto-registered (no EEP information available). The `NewDeviceCallback` fires in all cases.

**Focused learning mode:** pass `for_device=device_address` to `start_learning()` (or send `LearningToggle(for_device=device_address)` with `gateway.gateway_command()`) to restrict the learning window to a single device — useful for re-commissioning a specific device from a device config page without accidentally registering nearby devices.

See [TEACHIN.md](https://github.com/henningkerstan/enocean-async/blob/main/docs/TEACHIN.md) for the full teach-in and teach-out behavior.

### Gateway utilities
- Retrieve EURID, Base ID and firmware version info
- Change the Base ID
- Auto-reconnect: when the serial connection is lost, the gateway retries until it is back or `stop()` is called, waiting 2 s at first and twice as long after each attempt, at most 5 min; each attempt checks that the module answers
- **Gateway device**: the gateway itself is observable via `gateway.gateway_entities`. Available entities:
  - `connection_status` — `"connected"` / `"disconnected"` / `"reconnecting"`
  - `telegrams_received` / `telegrams_sent` — counters (never reset on reconnect); `telegrams_sent` counts radio telegrams actually written to the module
  - `learning_active` — `True` while a learning session is open
  - `learning_remaining` — seconds remaining in the current learning window (counts down per second)
  - `learning_toggle` — trigger; accepts `LearningToggle()` / `LearningToggle(for_device=device_address)`
  - `learning_timeout` — config: default window length in seconds
  - `learning_sender` — config: sender slot used during teach-in responses
- **Per-device `sender_slot`**: every device gets a `sender_slot` `CONFIG_ENUM` in its `DeviceSpec.entities`. Use `gateway.set_device_config(address, "sender_slot", "3")` to change it at runtime; `device.sender` is updated immediately and collisions are checked.

#### Sender address selection rules

Every outbound telegram carries a sender address. The gateway selects it as follows:

| Device type | Default sender | Reason |
|---|---|---|
| Destination-addressed (`uses_addressed_sending=True`, e.g. D2-01, D2-05) | BaseID+0 (the base ID itself) | Device is addressed by EURID in the destination field; the sender is irrelevant to routing |
| Sender-addressed (`uses_addressed_sending=False`, e.g. A5-38-08, A5-3F-7F Eltako) | Next free BaseID+n slot (1–127) | Device filters incoming telegrams by the sender address it learned at teach-in time |

The slot is allocated at teach-in time (or at `add_device()` time if `sender=None`) and stored in `device.sender`. The `sender_slot` config entity reflects this as `"0"`–`"127"` or `"eurid"` (not available on ESP2 modules). `"auto"` means no sender has been assigned yet — the first `send_command()` (also of `LearnTelegram()`) that needs one will allocate the next free slot from the pool and backfill `device.sender` and `device.config["sender_slot"]`.
- **`DeviceSpec.gateway_entities`**: for sender-addressed devices that need an inbound teach-in from the device (no fixed teach-in payload), `device_spec()` populates this list with `learning_toggle` and `learning_remaining` so integrations can surface them on the device's config page (observed/commanded via `gateway.device_address`).


## ESP2 modules
Modules of the first EnOcean generation speak the EnOcean Serial Protocol Version 2 (ESP2), for example the Eltako FAM-USB. Select the protocol when creating the gateway:

```python
from enocean_async import Gateway, SerialProtocol

gateway = Gateway("/dev/ttyUSB1", protocol=SerialProtocol.ESP2)
```

ESP2 frames are translated to and from ESP3 packets at the serial layer, so callbacks, devices, observations and instructions work as with an ESP3 module. The baudrate defaults to 9600; pass `baudrate=` for a module which uses a different one. The Eltako FAM-USB exposes two serial ports; the second one carries the data.

Limitations of ESP2:
- Only RPS, 1BS and 4BS telegrams can be sent. Sending any other telegram (e.g. VLD or UTE) raises `ValueError`, so a device that takes VLD commands cannot be controlled.
- A UTE teach-in or teach-out that expects a response is ignored with a warning; the device is neither registered nor removed, because the response cannot be sent. A UTE teach-in that expects no response works.
- VLD, UTE and SIGNAL telegrams are received if the module passes them. Observed with the Eltako FAM-USB: it hands them over with their RORG and all their data bytes, in a frame of their own length. Other types (e.g. MSC) are dropped.
- No signal strength (RSSI), destination address or security level.
- The module does not report its EURID: `gateway.eurid` is `None`, and the gateway device is identified by its base ID (`gateway.device_address`).
- The base ID cannot be changed.
- The sender of a telegram must be in the base ID range of the module (base ID … base ID+127). Observed with the Eltako FAM-USB: another base address is refused with an error, and any other address is replaced by the module's own EURID.


## Network modules
The port can also be the URL of a module that is reachable over the network through a serial-to-network bridge such as ser2net. [serialx](https://puddly.github.io/serialx/) opens the URL. Tested with an ESP3 USB module behind ser2net, including `detect_serial_protocol()`:

```python
gateway = Gateway("socket://192.0.2.10:3333")  # raw TCP
gateway = Gateway("rfc2217://192.0.2.10:3333")  # Telnet with RFC 2217
```

- With `socket://` the bridge sets the baudrate: set it to 57600 for an ESP3 module and 9600 for an ESP2 module. With `rfc2217://` the gateway passes its baudrate to the bridge.
- The bridge has to give the module to one connection at a time and release it when the connection closes, as ser2net does. socat with `fork` does not: after `detect_serial_protocol()` its earlier connection still holds the port, and the gateway's start fails.
- Not tested: ESP2 modules over the network, and the other URLs serialx opens, such as the serial proxy of an ESPHome device (`esphome://`, needs `serialx[esphome]`). Secrets in such a URL (`key`, `password`, `noise_psk`) are replaced with `REDACTED` in the gateway's log messages and exceptions. Reports are welcome.

## Scope
enocean-async talks to EnOcean devices over the radio, through an EnOcean module that speaks ESP3 or ESP2. It does not cover:
- the functions of a master on the wired Eltako bus (Series 14): polling the bus, and reading or writing the memory of bus devices or an FAM14, as PCT14 does. Whether a bus gateway such as the FGW14-USB passes telegrams to the gateway with `SerialProtocol.ESP2` has not been tested;
- the manufacturer-specific D1 profiles.


## What works
- Full receive pipeline: raw serial bytes → ESP3 → ERP1 → EEP decode → observers → `Observation` callbacks
- ESP2 modules (e.g. Eltako FAM-USB): receiving and sending RPS, 1BS and 4BS telegrams, receiving VLD, UTE and SIGNAL telegrams the module passes, base ID and firmware version retrieval (see [ESP2 modules](#esp2-modules))
- Full send pipeline: typed `Instruction` → `EEPHandler.encode()` → ERP1 → ESP3 → serial
- Device registration with per-device EEP and observer instantiation
- SIGNAL telegrams: energy level, backup battery level and energy delivery of the harvester, as entities a device gets when it first reports them (see [Entities a device gets when it first reports them](#entities-a-device-gets-when-it-first-reports-them))
- Learning mode: UTE and 4BS-with-profile teach-in (auto-response, device registration, sender pool allocation); UTE and 4BS re-teach-in with EEP change supported; focused learning mode (restricted to one device address)
- Outbound learn telegram (`LearnTelegram`) for Eltako-style sender-addressed actuators; `teach_in()` waits for the actuator's answer
- `DeviceTaughtInCallback` with device address + EEP on successful teach-in
- Auto-reconnect on connection loss
- EURID, Base ID, firmware version retrieval; Base ID change
- Gateway device: connection status, telegram counters, learning state (active/remaining), learning control entities (see [Gateway utilities](#gateway-utilities))
- Per-device `sender_slot` config entity; runtime slot change updates `device.sender` with collision detection
- `DeviceSpec.gateway_entities` for gateway-sourced entities rendered on device config pages
- Parsing of all EEPs listed in [SUPPORTED_DEVICES.md](https://github.com/henningkerstan/enocean-async/blob/main/docs/SUPPORTED_DEVICES.md)
- Sending instructions for: D2-05-00 (covers), D2-20-02 (fan), A5-38-08 (dim gateway + cover status receive + teach-in), A5-3F-7F Eltako FSB (shutter + teach-in), D2-01 (switches/dimmers), A5-20-01 (valve position, set point, service; sent as the answer to the valve's telegrams)


## What is missing / not yet implemented
- ECID sub-dispatch for D2-01 extended commands
- More EEPs (contributions welcome — see [IMPLEMENT_EEP.md](https://github.com/henningkerstan/enocean-async/blob/main/docs/IMPLEMENT_EEP.md) for the step-by-step guide)
- Logging coverage is partial

See [ROADMAP.md](https://github.com/henningkerstan/enocean-async/blob/main/docs/ROADMAP.md) for what is planned next.


## Implemented EEPs
See [SUPPORTED_DEVICES.md](https://github.com/henningkerstan/enocean-async/blob/main/docs/SUPPORTED_DEVICES.md).


## Architecture

### Receive pipeline (observables)

```
Radio signal
    │ serial bytes
    ▼
EnOceanSerialProtocol3
    │ ESP3 framing (sync, CRC, packet type)
    ▼
ESP3Packet
    │ RADIO_ERP1 detection
    ▼
ERP1Telegram      rorg, sender EURID, raw payload bits, rssi
    │ EEP profile lookup → EEPHandler.decode()
    ▼
EEPMessage
  .raw      {field_id → int}                ← EEP spec vocabulary: "TMP", "ILL1", "R1"
  .decoded  {field_id → ValueWithContext}   ← EEP spec vocabulary: "TMP", "ILL1", "R1"
  .values   {observable → ValueWithContext} ← semantic vocabulary: TEMPERATURE, ILLUMINATION
    │ Observer.decode()  (one call per observer in device.observers)
    ├── PassThroughObserver(observable=TEMPERATURE)  → reads values[TEMPERATURE]
    ├── PassThroughObserver(observable=ILLUMINATION) → reads values[ILLUMINATION]
    ├── CoverObserver  → reads values[POSITION] + values[ANGLE], infers COVER_STATE
    ├── ButtonObserver → reads raw["R1"], raw["EB"], … (stateful, hold timer)
    └── MetaDataObserver → emits rssi, last_seen, telegram_count
    │ _emit()
    ▼
Observation(device, entity, values, timestamp, source)
    │ add_observation_callback
    ▼
Application
```

### Send pipeline (instructions)

```
Application
    │ gateway.send_command(destination, command=SetCoverPosition(position=75))
    ▼
Instruction subclass  (typed dataclass with ClassVar[Instructable] action)
    │ spec.encoders[command.action](command, device.config)
    ▼
EEPMessage
  .message_type  ← selects which telegram type to encode
  .values        ← {field_id → EEPMessageValue(raw)} filled in by the encoder
    │ EEPHandler.encode()
    ├── Determine buffer size from field layout
    ├── Write CMD bits at cmd_offset / cmd_size
    └── Write each field's raw value at field.offset / field.size
    ▼
ERP1Telegram(rorg, telegram_data, sender, destination)
    │ .to_esp3()
    ▼
ESP3Packet
    │ Gateway.send_esp3_packet()
    ▼
Radio signal → Device
```

See [ARCHITECTURE.md](https://github.com/henningkerstan/enocean-async/blob/main/docs/ARCHITECTURE.md) for a detailed description of the EEP layer, the semantics layer, and the key design decisions.


## Contributing
See [CONTRIBUTING.md](https://github.com/henningkerstan/enocean-async/blob/main/CONTRIBUTING.md).


## Versioning
See [VERSIONING.md](https://github.com/henningkerstan/enocean-async/blob/main/VERSIONING.md) for the version scheme and bump instructions.


## Dependencies
This library has one dependency:
- [serialx](https://pypi.org/project/serialx/)


## Technology documentation
- [EnOcean Serial Protocol Version 3 (ESP3)](https://www.enocean.com/wp-content/uploads/Knowledge-Base/EnOceanSerialProtocol3-1.pdf)
- [EnOcean Radio Protocol 1 (ERP1)](https://www.enocean.com/wp-content/uploads/Knowledge-Base/EnOceanRadioProtocol1.pdf)
- [EnOcean Alliance Specifications](https://www.enocean-alliance.org/specifications/)
  - [EURID Specification V1.2](https://www.enocean-alliance.org/wp-content/uploads/2021/03/EURID-v1.2.pdf)
  - [EEP V3.1 (high-level)](https://www.enocean-alliance.org/wp-content/uploads/2020/07/EnOcean-Equipment-Profiles-3-1.pdf)
  - [EEPViewer](https://tools.enocean-alliance.org/EEPViewer) (individual profiles)


## Copyright & license
Copyright 2026 Henning Kerstan and contributors

Licensed under the Apache License, Version 2.0 (the "License"). See [LICENSE](./LICENSE) file for details.

### EnOcean Equipment Profiles
The profiles are implemented from the EnOcean Equipment Profiles (EEP) of the [EnOcean Alliance](https://www.enocean-alliance.org/specifications/). According to the notice in each profile document, the EEP are free for non-commercial purposes, but "no part of this specification may be used in development of a product or service for sale without being a participant or promoter member of the EnOcean Alliance and/or joint owner of the appropriate joint IPR."

The Apache License covers the code of this library; it cannot grant rights in the specification. If you develop a product or service for sale with this library, check these terms with the EnOcean Alliance.
