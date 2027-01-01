# Architecture

<!-- This file documents the architecture of the enocean-async library. -->

## Overview

`enocean-async` is an asyncio-based Python library for communicating with EnOcean devices over an EnOcean USB gateway. The library has two symmetric pipelines:

- **Observable pipeline** (receive): raw radio telegrams → typed `Observation` objects carrying entity state updates like `entity="temperature", values={TEMPERATURE: 21.3}`.
- **Instruction pipeline** (send): typed `Instruction` subclasses carrying `entity` and action-specific parameters → encoded `ERP1Telegram` → radio signal, e.g. `SetCoverPositionAndAngle(entity="cover", position=64)` or `StopCover(entity="cover")`.

Each pipeline layers protocol detail away from the application. The gateway orchestrates both.

---

## Address model

All 32-bit EnOcean addresses are represented by the `Address` class and its three subclasses in `address.py`. The constructor accepts an `int`, a colon-separated hex string (`"AB:CD:EF:01"`), or a 4-byte sequence (`bytes`, `bytearray`, `list[int]`). Use `int(addr)` / `str(addr)` for numeric / string conversion; `addr.bytelist` for the big-endian byte list.

| Class | Range | Role |
|---|---|---|
| `EURID` | `00:00:00:00` – `FF:7F:FF:FF` | Permanent chip ID of a device |
| `BaseAddress` | `FF:80:00:00` – `FF:FF:FF:FE` | Gateway base ID and its 128 sender slots (BaseID+0…+127) |
| `BroadcastAddress` | `FF:FF:FF:FF` | Broadcast destination |

`SenderAddress = EURID | BaseAddress` — the union of all addresses that may appear as the sender of a telegram.

---

## Entities, Observables, and Actions

These three concepts form the semantic vocabulary of the library.

### Entities

An **entity** is a physical real-world thing within a device — a push button, a cover motor, a relay channel, a temperature sensor. It is the primary unit of identity in the library.

Entities are declared statically in the EEP specification, since the EEP fully defines what physical sub-units a device has. Each entity has:

- A stable string **id** within the device (e.g. `"a0"` for a rocker button, `"cover"` for a cover motor, `"ch1_switch"` for the first of several relay channels, `"temperature"` for a temperature sensor).
- A set of **observables** — the quantities this entity reports.
- A set of **actions** — what this entity can be instructed to do.

```python
@dataclass(frozen=True)
class Entity:
    id: str
    observables: frozenset[Observable]
    actions: frozenset[Action] = frozenset()
    possible_enum_values: Mapping[Observable, frozenset[str]] = {}  # per ENUM observable: the values it reports

    def possible_values(self, observable: Observable) -> list[str]: ...  # what an integration reads
```

Examples as declared in EEP files:

```python
# F6-02: four single-rocker entities
# Simultaneous two-button presses (SA=1) fire two atomic events with the same timestamp.
# Each declares the button events it reports: press_start, single_press, long_press_start and long_press_end.
Entity(id="a0", observables=frozenset({BUTTON_EVENT}), possible_enum_values=PRESS_RELEASE_EVENTS)
Entity(id="b0", observables=frozenset({BUTTON_EVENT}), possible_enum_values=PRESS_RELEASE_EVENTS)
Entity(id="a1", observables=frozenset({BUTTON_EVENT}), possible_enum_values=PRESS_RELEASE_EVENTS)
Entity(id="b1", observables=frozenset({BUTTON_EVENT}), possible_enum_values=PRESS_RELEASE_EVENTS)

# A5-08-01: the occupancy button only reports a press, in the telegram the press triggers
Entity(
    id="occupancy_button",
    observables=frozenset({BUTTON_EVENT}),
    possible_enum_values={BUTTON_EVENT: frozenset({"press_start"})},
)

# A5-04: two independent sensor entities (separate concerns)
Entity(id="temperature", observables=frozenset({TEMPERATURE}))
Entity(id="humidity",    observables=frozenset({HUMIDITY}))

# D2-05: one cover entity, multiple observables (all describe the same physical thing)
# (D2-05-01 has four channels: one such entity per channel, ch1_cover … ch4_cover)
Entity(
    id="cover",
    observables=frozenset({COVER_STATE, POSITION, ANGLE}),
    actions=frozenset({SET_COVER_POSITION_AND_ANGLE, STOP_COVER, QUERY_COVER_POSITION_AND_ANGLE, OPEN_COVER, CLOSE_COVER}),
)

# D2-01-07: one relay channel with metering — one entity per observable, and one per query
Entity(id="switch",       observables=frozenset({SWITCH_STATE}), actions=frozenset({SET_ACTUATOR_OUTPUT}))
Entity(id="error_level",  observables=frozenset({ERROR_LEVEL}))
Entity(id="energy",       observables=frozenset({ENERGY}))
Entity(id="power",        observables=frozenset({POWER}))
Entity(id="query_status",      actions=frozenset({QUERY_ACTUATOR_STATUS}))
Entity(id="query_measurement", actions=frozenset({QUERY_ACTUATOR_MEASUREMENT}))

# D2-01-16: two dimmed channels — the output of each is a light (a dimmer): whether it is on, and
# its output value, reported together, as Home Assistant's light needs both (is_on, brightness)
Entity(id="ch1_light", observables=frozenset({SWITCH_STATE, OUTPUT_VALUE}), actions=frozenset({SET_ACTUATOR_OUTPUT}))
Entity(id="ch2_light", observables=frozenset({SWITCH_STATE, OUTPUT_VALUE}), actions=frozenset({SET_ACTUATOR_OUTPUT}))
```

The principle for grouping observables into entities: multiple observables belong to the same entity when they describe the **same physical thing** and must be handled as one unit by the consumer (cover POSITION, ANGLE, COVER_STATE are all facets of one cover motor — a HA `CoverEntity` needs all three at once). Observables belong to separate entities when they are independently meaningful with separate real-world identities (temperature and humidity are separate physical quantities).

A fully unique physical thing in the system is the pair `(device address, entity ID)`.

### Observables

An **observable** is a quantity that an entity reports. It has four intrinsic properties:

- A **unique name** — what it is observing (e.g. `"temperature"`, `"switch_state"`, `"button_event"`). This is also the string value of the enum member.
- A **native unit** — the one canonical physical unit for that quantity (`None` for dimensionless or categorical values).
- A **kind** (`ValueKind.SCALAR`, `BINARY`, or `ENUM`) — the nature of the value.
- **`possible_values: list[str] | None`** — for `ENUM`-kinded observables, the exhaustive list of string values the observable can take; `None` for SCALAR/BINARY observables.

```python
class Observable(str, Enum):
    def __new__(cls, name: str, unit: str | None = None,
                kind: ValueKind = SCALAR, possible_values: list[str] | None = None):
        obj = str.__new__(cls, name)
        obj._value_ = name
        obj.unit = unit
        obj.kind = kind
        obj.possible_values = possible_values
        return obj

    TEMPERATURE   = ("temperature",   "°C",  SCALAR)
    HUMIDITY      = ("humidity",      "%",   SCALAR)
    ILLUMINATION  = ("illumination",  "lx",  SCALAR)
    SWITCH_STATE  = ("switch_state",  None,  BINARY)
    BUTTON_EVENT  = ("button_event",  None,  ENUM,   ["press_start", "single_press", "multi_press", "long_press_start", "long_press_end"])
    POSITION      = ("position",      "%",   SCALAR)
    COVER_STATE   = ("cover_state",   None,  ENUM,   ["open", "opening", "closed", "closing", "stopped"])
    WINDOW_STATE  = ("window_state",  None,  ENUM,   ["open", "tilted", "closed"])
    # Metering
    ENERGY        = ("energy",        "Wh",  SCALAR)
    POWER         = ("power",         "W",   SCALAR)
    ...
```

The `str, Enum` pattern makes each member both an `Observable` instance and a plain `str`, preserving dict-key and equality semantics. The unit is fixed per observable type — if two quantities differ in unit, they are different observables (e.g. `POWER = "W"` and `ENERGY = "Wh"` are separate members). `possible_values` is the authoritative source for the allowed string values of ENUM-kinded observables — populated directly on the `Observable` member, so that any consumer (observer, integration, documentation generator) can read them without a device context. An entity that reports only some of them narrows them in `Entity.possible_enum_values` (e.g. an occupancy button reports only `press_start` of `button_event`); it never adds values.

Observable names are **semantic, not unit-encoding**. The name says *what* is being observed (`TEMPERATURE`, `POWER`), not *how* it is expressed. The unit is available as `Observable.TEMPERATURE.unit`.

An observable update is delivered as part of an `Observation` (see below).

### Actions

An **action** is something a device can be instructed to do — a cover to move, a relay to switch, a dimmer to change its brightness. Actions are the members of the enum `Action` (`semantics/action.py`):

```python
class Action(StrEnum):
    SET_COVER_POSITION_AND_ANGLE   = "set_cover_position_and_angle"
    STOP_COVER                     = "stop_cover"
    QUERY_COVER_POSITION_AND_ANGLE = "query_cover_position_and_angle"
    OPEN_COVER                     = "open_cover"
    CLOSE_COVER                    = "close_cover"
    CENTRAL_SWITCH                 = "central_switch"
    CENTRAL_DIM                    = "central_dim"
    SET_FAN_SPEED                  = "set_fan_speed"
    SET_ACTUATOR_OUTPUT            = "set_actuator_output"
    QUERY_ACTUATOR_STATUS          = "query_actuator_status"
    QUERY_ACTUATOR_MEASUREMENT     = "query_actuator_measurement"
    SEND_LEARN_TELEGRAM            = "send_learn_telegram"
    TOGGLE_LEARNING                = "toggle_learning"
```

`SEND_LEARN_TELEGRAM` is used by sender-addressed devices that require the gateway to announce its sender slot to the device (e.g. Eltako FSB/FUD/FSR). `TOGGLE_LEARNING` controls gateway learning mode: `ToggleLearning()` starts a new session (or stops one already in progress); `ToggleLearning(for_device=device_address)` starts a focused session that only accepts teach-in telegrams from that device address.

**`INSTRUCTION_FOR: dict[Action, type[Instruction]]`** is a library-maintained mapping from every `Action` constant to its `Instruction` subclass, exported from the top-level package. Integrations can use this instead of maintaining their own map.

`Action` names what a device can do, `Observable` what it can report. They are separate classifiers: `STOP_COVER` is an action with no direct observable counterpart; `SET_COVER_POSITION_AND_ANGLE` is an action that will eventually produce `POSITION` and `COVER_STATE` updates as the device reports back. The formal link between an action and the observables it affects is declared on the `Entity` — both `observables` and `actions` live together on the entity they belong to.

---

## Observation

When an observer processes a telegram and produces an update, it emits an `Observation`:

```python
@dataclass
class Observation:
    device: SenderAddress       # which device
    entity: str                 # which entity within the device
    values: dict[Observable, Any]  # all observable values reported in this telegram
    timestamp: float            # wall-clock time
    source: ObservationSource   # TELEGRAM or TIMER
```

The complete entity identity is the pair `(device, entity)`; the `entity` is only sufficient within the scope of a device. The `values` dict may be a partial update — a telegram may only carry a subset of an entity's observables (e.g. a D2-01 measurement response carries `POWER` but not `SWITCH_STATE`). The unit for any value is always `observable.unit`.

Examples:

```python
# Cover — all three observables arrive in one telegram
Observation(entity="cover", values={POSITION: 100, COVER_STATE: "open", ANGLE: 0})

# Push button — single observable entity, timer-sourced hold event
Observation(entity="a0", values={BUTTON_EVENT: "long_press_start"}, source=ObservationSource.TIMER)

# D2-01 actuator status — one entity per observable, one observation each
Observation(entity="switch",       values={SWITCH_STATE: True})
Observation(entity="error_level",  values={ERROR_LEVEL: False})
```

---

## Instruction

An `Instruction` asks a device to carry out one action, with none, one or several parameters: `StopCover()` has none, `SetCoverPositionAndAngle(position=50, angle=20)` has two. An `Observation`, in contrast, reports one or more observables. Each action has its own `Instruction` subclass.

"Command" is the word of the protocols, e.g. for the CMD field of an EEP, the central command profile A5-38-08 or the common commands of ESP3. An encoder turns an instruction into such a telegram.

```python
@dataclass
class Instruction:
    entity: str   # which entity within the device to target
    action: ClassVar[Action]  # declared on each subclass

@dataclass
class SetActuatorOutput(Instruction):
    action = Action.SET_ACTUATOR_OUTPUT
    output_value: int   # 0=OFF, 1–100=percentage ON

@dataclass
class SetCoverPositionAndAngle(Instruction):
    action = Action.SET_COVER_POSITION_AND_ANGLE
    position: int | None = None   # 0 = closed, 100 = fully open, or None to leave unchanged
    angle: int | None = None      # 0–100 %, or None to leave unchanged

@dataclass
class StopCover(Instruction):
    action = Action.STOP_COVER

@dataclass
class CentralDim(Instruction):
    action = Action.CENTRAL_DIM
    dim_value: float           # 0–100 % (percent of full brightness)
    switch_on: bool = True
    use_relative: bool | None = None   # None → use device config "dimming_range"
    ramp_time: int | None = None       # None → use device config "ramp_time"
    store: bool | None = None          # None → use device config "store"
```

Instruction parameters are action-specific and typed — there is no generic values dict, because instruction parameters are not "things being observed." The `entity` targets the physical sub-unit; the typed fields provide action-specific inputs. `send_instruction()` refuses an instruction that no entity of the device takes, and one whose `entity` is not an entity of the device in `device_spec()` that takes its action; `entity=""` targets the device as a whole (e.g. all channels of a D2-01 actuator).

The gateway send method:

```python
await gateway.send_instruction(
    destination=device_address,
    instruction=SetCoverPositionAndAngle(entity="cover", position=64, angle=0),
)
```

---

## DeviceSpec

`DeviceSpec` (`semantics/device_spec.py`) is the setup-time description of what a device type exposes and accepts. It is built by `gateway.device_spec(address)` after calling `add_device()`, before any telegrams arrive:

```python
@dataclass
class DeviceSpec:
    device_type: DeviceType
    entities: list[Entity]

    @property
    def eep(self) -> EEP: ...  # shortcut for device_type.eep
```

`entities` always includes entities added by the gateway regardless of EEP:

- Three **metadata** entities (`rssi`, `last_seen`, `telegram_count`)
- One **`sender_slot`** `CONFIG_ENUM` entity (options: `"auto"`, `"0"`–`"127"`, `"eurid"`). Setting this via `set_device_config(address, "sender_slot", value)` immediately updates `device.sender` and validates no collision with other devices.

A device that reports a reading in a SIGNAL telegram (`semantics/signal.py`: `energy_level`, `backup_battery_level`, `harvester_energy`) gets the entity for it as well, placed before the metadata entities. No EEP says whether a device sends such telegrams. Likewise, an EEP can declare `optional_entities`, which a device has only once it reports them, e.g. the further channels and tariffs of a meter (A5-12: `ch2_counter` … `ch16_counter`, `tariff2_energy` …), of which the profile does not say how many a device has. These are the two cases in which `entities` grows after `add_device()`: on the first report the gateway adds the entity to the device, fires `add_device_entity_added_callback` with the device address, the entity and the reading, and then emits the reading as an `Observation`. An application remembers the IDs of these entities and hands them to `add_device(..., additional_entities=...)` the next time, so that the entities exist from the start. After its reading was reported, a SIGNAL telegram of a registered device takes the path of every telegram: no EEP declares its RORG, so the EEP-message callbacks get an empty message, and `rssi`, `last_seen` and `telegram_count` follow from it. A device whose EEP the library does not know has no `DeviceSpec` and gets no such entity.

The entities the gateway adds depend on how the device is addressed:

| Device type | `entities` additions |
|---|---|
| Destination-addressed (`uses_addressed_sending=True`) | metadata + `sender_slot` |
| Sender-addressed, has `learn_telegram_payload` (e.g. Eltako) | metadata + `sender_slot` + `learn_telegram` |
| Sender-addressed, no `learn_telegram_payload` | metadata + `sender_slot` |

An integration (e.g. Home Assistant) uses `DeviceSpec.entities` to create the entities of the device. The gateway's own entities, among them the learning mode, are in `gateway.gateway_entities`.

---

## Receive pipeline (Observables)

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
  .raw      {field_id → int}                ← EEP spec vocabulary raw bits: "TMP", "ILL1", "R1"
  .decoded  {field_id → ValueWithContext}   ← EEP spec vocabulary decoded: "TMP", "ILL1", "R1"
  .values   {observable → ValueWithContext} ← semantic vocabulary: TEMPERATURE, ILLUMINATION
  .field_values {field_id → ValueWithContext} ← the same values by field: "SNW", "SNS", "SNE"
    │ Observer.observe()  (one call per observer in device.observers)
    ├── PassThroughObserver(observable=TEMPERATURE) → reads values[TEMPERATURE]
    ├── PassThroughObserver(observable=ILLUMINATION) → reads values[ILLUMINATION]
    ├── CoverObserver → reads values[POSITION]+values[ANGLE], infers COVER_STATE
    ├── ButtonObserver → reads decoded["R1"], decoded["EB"], … (by field)
    └── MetadataObserver → reads rssi, generates timestamps
    │ _emit()
    ▼
Observation(device, entity, values, timestamp, source)
    │ add_observation_callback
    ▼
Application
```

A telegram with another RORG than the EEP's is decoded only if the EEP declares that RORG in `other_rorg_telegrams` (e.g. the RPS confirmations of the Eltako FSB); any other RORG gives an empty `EEPMessage` without a message type, as an unknown command value does, so that a device's second telegram type is not read with the fields of the first.

The `EEPHandler` runs four passes during decode:

| Pass | Purpose |
|------|---------|
| **1 — Raw extraction** | Read every field's raw int from the telegram bitstring into a scratch dict. Done first so interdependent scale functions have full context. |
| **2 — Value decoding** | Apply enum lookup or linear scaling per field → `EEPMessage.decoded[field.id]` as `ValueWithContext(value, unit, name)`. |
| **3 — Observable propagation** | For each field with `observable` set: copy `decoded[field.id]` → `values[observable]` as `ValueWithContext`. Translates spec vocabulary to semantic vocabulary. The same value goes to `field_values[field.id]`. An observable that several fields of the telegram carry (e.g. the sun west, south and east of A5-13-02) has no single value: it is left out of `values`, and only `field_values` holds the value of each field. |
| **4 — Computed observables** | Compute the observables that no field carries by itself, with the functions in `computed_observables` (e.g. A5-06: pick ILL1 or ILL2 based on the range-select bit). An observable that a field of the telegram carries is not computed: the field takes precedence. |

Note: `EEPMessage.decoded` holds per-field `ValueWithContext` objects (decoded value + unit + name) keyed by EEP field ID. `EEPMessage.values` holds the same type keyed by `Observable` — the semantic vocabulary used by observers. Raw integer field values are in `EEPMessage.raw`.

---

## Send pipeline (Instructions)

```
Application
    │ gateway.send_instruction(destination, SetCoverPositionAndAngle(entity="cover", position=64))
    ▼
Instruction subclass instance (typed, with entity and validated fields)
    │ spec.encoders[instruction.action](instruction, device.config)
    ▼
RawEEPMessage
  .message_type  ← selects which telegram type to encode
  .raw           ← {field_id → int} filled in by the encoder
    │ EEPHandler.encode()
    ├── Determine data buffer size from max(field.offset+field.size) + cmd_size
    ├── Allocate zero-filled bytearray
    ├── Write CMD bits at cmd_offset/cmd_size
    └── Write each field's raw value at field.offset/field.size
    ▼
ERP1Telegram(rorg, telegram_data, sender=device.sender, destination=address)
    │ .to_esp3()
    ▼
ESP3Packet
    │ Gateway.send_esp3_packet()
    ▼
Radio signal → Device
```

---

## Layers

### 1. Serial / ESP3 Layer / ERP1 Layer

**Files:** `protocol/esp3/`, `protocol/esp2/`, `protocol/serial_protocol.py`, `protocol/erp1/`, `protocol/version.py`

`EnOceanSerialProtocol3` (an `asyncio.Protocol`) reassembles byte streams into `ESP3Packet` objects. The gateway routes packets by type: `RADIO_ERP1` → ERP1 processing; `RESPONSE` → matched to a pending `send_esp3_packet()` future.

`EnOceanSerialProtocol2` does the same for a module which speaks ESP2 (`Gateway(..., protocol=SerialProtocol.ESP2)`). It reassembles the `ESP2Packet` frames (14 bytes, or as long as their length field says for a telegram of a type ESP2 has no number for, which a module passes with its RORG) and translates them into `ESP3Packet` objects before handing them to the gateway: a received radio telegram becomes `RADIO_ERP1`, an answer of the module becomes `RESPONSE`. Both protocol classes offer `serialize()` for the send direction; the ESP2 one translates `RADIO_ERP1` packets and the read-base-ID/read-version common commands into ESP2 frames and raises `ValueError` for anything ESP2 cannot express. This keeps the gateway and all layers above it working on ESP3 packets only. The two places where the gateway itself distinguishes the protocols are the version info (an ESP2 module does not report its EURID, so the gateway device is identified by its base ID, see `Gateway.device_address`) and changing the base ID (not supported for ESP2).

`ERP1Telegram` provides bit-addressable access to the payload (`bitstring_raw_value`, `set_bitstring_raw_value`) used by both the decode and encode paths.

`protocol/erp1/ute.py` holds `UTEMessage` — parsing (`from_erp1`), response construction (`response_for_query`), and serialisation (`to_erp1`) for UTE (0xD4) teach-in/teach-out telegrams.

`protocol/erp1/signal.py` holds `SignalMessage` and `SignalMID` — parsing (`from_erp1`) of SIGNAL (0xD0) telegrams, which a device sends beside the telegrams of its EEP: a message index and the data that belongs to it.

`protocol/erp1/fourbs.py` holds `FourBSTeachInTelegram` and its associated enums (`FourBSLearnType`, `FourBSLearnStatus`, `FourBSTeachInResult`, `FourBSEEPResult`) — parsing, response construction, and serialisation for 4BS (0xA5) teach-in telegrams.

`protocol/version.py` holds `VersionIdentifier` and `VersionInfo` — data classes for the dongle firmware version returned by the gateway's common-command query.

### 2. EEP Layer

**Files:** `eep/profile.py`, `eep/handler.py`, `eep/message.py`, `eep/a5/`, `eep/f6/`, `eep/d2/`

Every supported EEP is a module-level `EEPSpecification` (or `SimpleProfileSpecification`) instance in `EEP_SPECIFICATIONS`, keyed by `EEP` (the ID struct).

The two key types are:

- **`EEP`** (`eep/id.py`): The 4-tuple identifier — `rorg`, `func`, `type_`, optional `manufacturer`. Used as the dict key in `EEP_SPECIFICATIONS` and as a reference in `EEPMessage.eep`.
- **`EEPSpecification`** (`eep/profile.py`): The full profile — `cmd_size`, `cmd_offset`, `telegrams` dict, `computed_observables`, `observer_factories`, `encoders`, `entities`, and `uses_addressed_sending`. The simpler `SimpleProfileSpecification` is a convenience subclass for single-telegram EEPs (no CMD field; wraps datafields into a single `EEPTelegram` at key `0`).

`EEPDataField` is the atomic unit: bit offset, size, scale functions, unit function, enum map, and optional `observable` annotation that bridges the spec and semantic vocabularies.

`EEPSpecification` carries five extension points: `telegrams`, `computed_observables`, `observer_factories` (receive path behaviour, only for profiles whose entities need others than pass-through observers), `encoders` (send path encoding), and `entities` (static declaration of physical entities).

The types referenced by `EEPSpecification` that belong conceptually to the semantics layer live in `semantics/` and are re-exported by `eep/profile.py` for convenience:
- `ValueFunction`, `InstructionEncoder` (`eep/profile.py`) and `ObserverFactory` (`semantics/types.py`) — type aliases for the functions of a profile: those that compute an observable, encode an instruction and create an observer
- `RawValues`, `DecodedValues` (`eep/message.py`) and `DeviceConfig` (`semantics/types.py`) — type aliases for what these functions take: the values of a message and the config of a device
- `DeviceSpec` (`semantics/device_spec.py`) — setup-time description of a device's entities
- `Entity`, `EntityType` (`semantics/entity.py`) — physical entity declaration and its classification

`uses_addressed_sending: bool` (default `True`) distinguishes destination-addressed devices (VLD / D2 family, use BaseID+0 + destination field) from sender-addressed devices (4BS actuators, learn the gateway's sender at teach-in time and filter by it). The gateway uses this flag at teach-in time to decide whether to allocate a dedicated sender slot from the pool.

`acknowledges_teach_in: bool` (default `False`) marks a device that answers the learn telegram (the Eltako relays and dimmers; not the shutters and the FSUD, for which it is not known); `teach_in()` then waits for the answer.

`listens_only_after_sending: bool` (default `False`) marks a device that listens only right after it has sent, such as a battery powered valve actuator (A5-20-01). `send_instruction()` then sends nothing at once: the gateway keeps the instruction (in memory only) and, as soon as a telegram of the device's own RORG arrives, encodes it with the device's sender at that time and sends it addressed to the device, scheduled before the telegram is decoded, and again after each later one. A new instruction replaces the kept one; removing the device or changing its EEP drops it.

### 3. Semantics Layer

**Files:** `semantics/`

The semantics layer is the behavioural abstraction between raw EEP bytes and typed Python objects. It contains both the receive side (observers, observables, observations) and the send side (actions, instructions).

Key semantic types:
- `entity.py` — `Entity` (physical entity declaration) and `EntityType` (sensor / actuator / combined classification)
- `types.py` — `ObserverFactory` and `DeviceConfig` type aliases
- `device_spec.py` — `DeviceSpec` (setup-time snapshot of a device's EEP and entities)
- `signal.py` — the readings of SIGNAL telegrams: `SIGNAL_ENTITIES` and `signal_reading()` (a `SignalMessage` to an `Observable` and its value)

#### Observers

Each `Observer` subclass turns the decoded `EEPMessage`s of one device into `Observation` objects, usually of one entity: the gateway gives it each message with `observe()`, and the subclass implements `_observe()`. The gateway calls `stop()` on the observers of a device when the device is removed or gets another device type, and on all of them when it stops; an observer works again with the next telegram, since a stopped gateway can be started again. It also tells them each instruction it sends to the device: `notify_instruction()` before sending, as the device may answer before the module confirms the telegram, and `notify_instruction_result()` with whether it was sent. An observer may use the instruction to understand what the device reports next, but emits nothing just because of an instruction: an observation tells what the device reported.

- **`PassThroughObserver`** (`observers/pass_through.py`): Generic: maps each message to at most one `Observation` of one entity, with the values unchanged. It reports `observable`, and with `more_observables` further ones of the same entity (the output value and switch state of a light). The `entity` is named after the observable unless given, either by its ID or as an `EntityByField`, if a field of the telegram such as the channel determines it. Reads `message.values[observable]`, or with `value_field` `message.field_values[value_field]`. Covers every observable whose decoded value is passed on unchanged, of any kind (temperature, illumination, motion, voltage, window state, …).
- **`CoverObserver`** (`observers/cover.py`): Stateful: takes the received position and angle values, infers `cover_state` from successive position deltas, and schedules a `loop.call_later()` timer handle to emit `stopped` when the next position is overdue: 1.5 times the longest interval between two positions of the movement, at least 1.5 s, and 10 s after the first one. It uses the instructions to understand the positions: one within 2 s after an instruction is the answer to it, so the cover is `opening` or `closing` before its position has changed, or `stopped` after a `StopCover`, and the movement ends at the position the cover was sent to. `stop()` cancels the timers and forgets the last position and instruction, as the cover may move while stopped. Emits one `Observation` with `entity="cover"` and `values={POSITION: …, ANGLE: …, COVER_STATE: …}`.
- **`ButtonObserver` / `RockerObserver` / `PushButtonObserver`** (`observers/button.py`): Stateful: decodes the telegrams of rocker switches and push buttons into button events using `loop.call_later()` hold and release-timeout timer handles. `stop()` cancels all pending handles and forgets the buttons that are pressed. Each button emits an `Observation` with its own `entity` (`"a0"`, `"b0"`, …; the one push button of F6-01-01 is `"button"`). Event semantics, with the names of Home Assistant's standard event types for buttons: `press_start` fires immediately on press; `single_press` fires on release if the hold timer has not fired yet; `long_press_start` fires when the hold threshold elapses while still pressed; `long_press_end` fires only after a hold — it is not emitted for short presses. This makes the event pairs semantically distinct: `press_start`/`single_press` bracket a tap, (`press_start`/)`long_press_start`/`long_press_end` bracket a hold. The hold threshold and the release timeout come from the device's config entities `hold_threshold` (default 0.5 s; 0 for no hold, and then no release timeout either, for a switch whose rocker stays where it is put) and `release_timeout` (counted from the hold, default 10 s; 0 for no timeout, for a switch or contact that stays closed): the gateway hands the device config to every observer with `Observer.apply_config()`, once the device is set up and whenever a config value changes.
- **`MetadataObserver`** (`observers/metadata.py`): Emits RSSI, last-seen timestamp, and telegram count as separate `Observation` objects. Always prepended to a device's observer list by the gateway.

#### Instructions

Typed `Instruction` subclasses live in `semantics/instructions/`. Each subclass declares a `ClassVar[Action]` named `action` and typed fields for its parameters. It checks its fields against their documented ranges in `__post_init__`, with the `_check_whole_number`, `_check_number` and `_check_flag` methods of `Instruction`, and raises `ValueError` when it is created. An encoder refuses only what depends on the profile or the device's config (e.g. A5-38-08, which cannot keep a position) and does not clamp the values it is given.

### 4. Device Type Catalog

**File:** `eep/device_type.py`

`DeviceType` maps a manufacturer and model name to an EEP. It is the public-facing unit for device selection in UI integrations (e.g. Home Assistant) — users pick a device by name rather than entering an EEP code directly.

```python
@dataclass(frozen=True)
class DeviceType:
    manufacturer: Manufacturer | None  # None = generic (any manufacturer)
    model: str
    eep: EEP
    description: str = ""
    mode: str | None = None  # operating mode; None = factory setting
    config: Mapping[str, Any] = {}  # config values that differ from the EEP's defaults
    absent_entities: frozenset[str] = frozenset()  # entities of the EEP the product does not have

    @property
    def id(self) -> str: ...  # stable NAMESPACE/CODE string
```

A product whose operating modes send different EEPs (e.g. a sensor switched by a jumper) has one entry per mode. The entry for its factory setting has `mode=None`; each other entry names its mode, which becomes part of its ID.

**`DEVICE_TYPES: dict[str, DeviceType]`** is the full catalog keyed by `DeviceType.id` for O(1) lookup (e.g. `DEVICE_TYPES["NODON/SIN-2-RS-01"]`). It contains generic entries (auto-derived from `EEP_SPECIFICATIONS`, `manufacturer=None`) and manufacturer-specific entries (known physical products). The two are always in sync — every supported EEP has exactly one generic entry.

**`DeviceType.generic(eep: EEP) -> DeviceType`** returns the generic catalog entry for an EEP; it never returns a specific product, since several products can share an EEP. It raises `KeyError` if the EEP is not in the catalog. `DEVICE_TYPES` and `DeviceType` are exported from the top-level `enocean_async` package.

**IDs** use a `{NAMESPACE}/{CODE}` format in uppercase:
- `EEP/A5-02-01` — generic entry for a plain EEP
- `ELTAKO/A5-06-01` — generic entry for an Eltako-qualified EEP variant
- `ELTAKO/FAH65S` — manufacturer-specific product entry
- `ELTAKO/FFG7B/F6-10-00` — the same kind of entry for a product in another operating mode
- `ELTAKO/F6T55EB/SECOND-ID` — the entry for a product's second sender ID that sends the same EEP with fewer entities

At teach-in time the gateway uses `DeviceType.generic` to associate the taught-in EEP with a generic `DeviceType`; integrations can then offer the user the full list of specific products with the same EEP as alternatives.

### 5. Device Layer

**File:** `device.py`

`Device` is a runtime object (created by `add_device()`) holding the device's address, `DeviceType` (EEP + optional manufacturer/model), name, instantiated `Observer` list, and `additional_entities`, the IDs of the entities it got because it reported them (SIGNAL readings and optional entities of its EEP). Every incoming `EEPMessage` is forwarded to all observers. `Device.eep` is a convenience property returning `device_type.eep`.

### 6. Gateway Layer

**File:** `gateway.py`

The top-level orchestrator. For receiving: serial I/O → packet routing → ERP1 routing → EEP decoding → observer dispatch. For sending: `send_instruction()` → encoder lookup → `EEPHandler.encode()` → `Observer.notify_instruction()` → `send_esp3_packet()` → `Observer.notify_instruction_result()`.

Layered callbacks for application code:
- `add_esp3_received_callback` — raw packet level
- `add_erp1_received_callback` — parsed telegram (filterable by sender)
- `add_eep_message_received_callback` — decoded EEP message (filterable by sender)
- `add_observation_callback` — semantic entity state updates from observers
- `add_new_device_callback` — first telegram seen from an unknown EURID (again, if the EURID was forgotten: only the last `MAX_KNOWN_SENDERS` unregistered senders are remembered)
- `add_device_taught_in_callback` — fires after a device is successfully taught in and auto-registered, carrying `(address: EURID, eep: EEP)`
- `add_signal_received_callback` — every received SIGNAL telegram (RORG `0xD0`) as a `SignalMessage`, from any sender
- `add_device_entity_added_callback` — a registered device got an entity it did not have when it was added (a reading first reported in a SIGNAL telegram, or an optional entity of its EEP), carrying `(address, entity: Entity, observation: Observation)`

`gateway.device_spec(address)` returns a `DeviceSpec` for one registered device. `gateway.device_specs` (property) returns `dict[EURID, DeviceSpec]` for all registered devices.

#### Teach-in

The gateway handles UTE and 4BS teach-in telegrams during an active learning session (`start_learning()`). On a successful teach-in it calls `add_device()` internally and emits `DeviceTaughtInCallback`. For sender-addressed devices it allocates the lowest free slot from the BaseID+1…+127 pool.

Both UTE and 4BS-with-profile support bidirectional teach-in: the gateway sends a protocol-level response acknowledging or rejecting the pairing. For UTE this is mandatory; for 4BS it is conditional on the device requesting a response (`learn_status=QUERY`). An ESP2 module cannot send a UTE telegram: there, a UTE message that expects a response is ignored with a warning. Re-teach-in of an already-registered device is handled gracefully — same EEP is acknowledged and ignored; a different EEP updates the registration.

**Focused learning mode:** `start_learning(for_device: DeviceAddress | None = None)` — when `for_device` is set, UTE and 4BS handlers silently discard telegrams from any other address. This allows integrations to retrigger teach-in for a specific device (e.g. from the device's config page) without risk of accidentally registering an unrelated device that happens to be in teaching mode nearby. `stop_learning()` always clears the focus.

The gateway can also teach itself in at Eltako-style sender-addressed devices (those with `EEPSpecification.learn_telegram_payload` set): `teach_in(address)` sends the fixed 4BS payload that registers the gateway's sender slot with the device and, for a device with `acknowledges_teach_in`, waits for the device's answer (`protocol/erp1/gateway_teach_in.py`); a teach-in that waits ends with no answer when the gateway stops or the device is removed or changes its EEP. `send_instruction(address, SendLearnTelegram())` sends the same payload without waiting.

See [TEACHIN.md](https://github.com/henningkerstan/enocean-async/blob/main/docs/TEACHIN.md) for the full behavior.

#### Gateway learning entities and sender_slot

The gateway itself exposes additional observable and configurable entities beyond the connection-status group. All are available via `gateway.gateway_entities`:

- **`learning_active`** — `Observable.LEARNING_ACTIVE` (bool); emitted `True`/`False` on session start/stop
- **`learning_remaining`** — `Observable.LEARNING_REMAINING` (seconds); counted down once per second via `loop.call_later()` while learning is active
- **`learning_toggle`** — trigger entity accepting `Action.TOGGLE_LEARNING`; `send_gateway_instruction(ToggleLearning())` starts or stops the session; `ToggleLearning(for_device=device_address)` starts a focused session
- **`learning_timeout`** — `CONFIG_NUMBER`; default session length in seconds
- **`learning_sender`** — `CONFIG_ENUM`; sender slot used when the gateway responds during teach-in

Every registered device also receives a **`sender_slot`** `CONFIG_ENUM` entity (injected by `device_spec()`). Updating it via `set_device_config(address, "sender_slot", value)` resolves the string to a `BaseAddress` or `EURID`, validates no slot collision, and updates `device.sender` in place. The next `send_instruction()`, also of `SendLearnTelegram()`, picks up the new sender automatically.

#### Auto-reconnect

When the serial connection is lost unexpectedly, the gateway automatically attempts to re-establish it. This is controlled by the `auto_reconnect` parameter. When enabled (default) and the connection is lost, the gateway tries to reconnect until it succeeds or `stop()` is called: it waits 2 s before the first attempt and twice as long after each failed one, at most 5 min. Each attempt runs `start()`, which reads the base ID and version info from the module again, so a port that opens without a module answering does not count; a changed base ID (another module) is logged as a warning. A successful reconnect logs a confirmation.

---

## Key design decisions

### EEP definitions are self-describing

`EEPSpecification.entities` (physical entity model), `observer_factories` (receive behaviour), and `encoders` (send encoding) mean the gateway contains zero EEP-specific logic. Adding a new EEP or a new action never requires touching `gateway.py`.

### Entities are physical things, declared in the EEP

Each EEP statically declares its `Entity` list. Entities are physical real-world sub-units (push buttons, relay channels, cover motors, sensor elements). The EEP fully specifies what entities exist — including their observable types and accepted actions — before any telegram arrives. The exceptions are the entities for what a device reports about itself in SIGNAL telegrams, which belong to no EEP, and the `optional_entities` of an EEP, e.g. the further channels of a meter: a device gets them when it first reports them (see [DeviceSpec](#devicespec)).

### Observable carries intrinsic metadata

`Observable` is a `str, Enum` whose members carry `unit`, `kind`, and `possible_values` as intrinsic properties. The unit is fixed per observable type — temperature is always in `°C`, illumination always in `lx`. If two quantities differ in unit, they are distinct `Observable` members. `possible_values` for ENUM-kinded observables lives on `Observable`, so any consumer can read allowed values without a device context. This eliminates all scattered `(Observable, str | None)` unit pairs and per-entity `possible_values` dicts that previously appeared in factory declarations, `DeviceSpec`, and `Entity`. An entity may only narrow them, in `Entity.possible_enum_values`, so that an integration offers only what the entity reports (a button's event types).

### Observation is entity-centric, not observable-centric

A single telegram updates an entity's state. When a cover reports its position, angle, and state simultaneously, a single `Observation` with `values={POSITION: 100, ANGLE: 0, COVER_STATE: "open"}` is emitted — not three separate events. The consumer receives one coherent update per entity per telegram. Partial updates (when a telegram only carries some of an entity's observables) are naturally expressed as a `values` dict with fewer keys.

### Two-vocabulary `EEPMessage`

`EEPMessage.raw` holds the raw integer field view (spec field IDs: `"TMP"`, `"ILL1"`). `EEPMessage.decoded` holds per-field `ValueWithContext` objects (scaled value + unit + name) by the same field IDs. `EEPMessage.values` holds the semantic observable view keyed by `Observable` enum members, also as `ValueWithContext`. `EEPMessage.field_values` holds the same values by field ID, for a telegram with several fields of the same observable. The `PassThroughObserver` takes the values it reports only from `values` and `field_values`, which makes it EEP-agnostic: `PassThroughObserver(observable=TEMPERATURE)` works for A5-02, A5-04, A5-08, or any future temperature-bearing EEP without modification.

### An observable comes from a field or is computed

Most observables are carried by one field (`EEPDataField.observable`). Some EEP profiles spread one observable across multiple fields (A5-06: two illumination ranges + a select bit): it is listed in `computed_observables` with a `ValueFunction`, which lives in the EEP definition module and runs in pass 4 of the decoder. Observers remain oblivious to this complexity.

---

## Adding a new EEP

1. Create a module under `eep/<rorg>/` with an `EEPSpecification` or `SimpleProfileSpecification` instance.
2. Declare `entities` — one `Entity` per physical entity, with its `observables` and `actions`.
3. Annotate fields with `observable` where a 1:1 mapping to an observable exists. List the others, e.g. those that need several fields, in `computed_observables`.
4. List `observer_factories` only if an entity needs another one than a `PassThroughObserver` (e.g. `cover_factory`, `rocker_factory`), then all of them. Otherwise each entity that reports observables gets one by itself.
5. Set `uses_addressed_sending=False` if the device is sender-addressed (learns the gateway's BaseID+n at teach-in). Default is `True` (VLD / destination-addressed).
5a. For sender-addressed devices where the gateway announces itself with a fixed 4BS payload (e.g. Eltako actuators), set `learn_telegram_payload: bytes` (4 bytes). The gateway's `send_instruction(address, SendLearnTelegram())` will send this payload directly, bypassing `EEPHandler.encode()`. These devices get a `learn_telegram` trigger entity in `DeviceSpec.entities`.
6. Optionally populate `encoders` if the device accepts instructions. Add the corresponding `Instruction` subclass in `semantics/instructions/<profile>.py`.
7. Register in `eep/__init__.py`'s `EEP_SPECIFICATIONS`. A generic `DeviceType` entry is auto-derived from this automatically.
8. Optionally add known physical products for this EEP to `_MANUFACTURER_TYPES` in `eep/device_type.py`.

No changes to `gateway.py`, `device.py`, or any observer class are required.
