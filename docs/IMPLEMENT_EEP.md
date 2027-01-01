# Implementing a new EEP

A step-by-step guide for adding support for a new EnOcean Equipment Profile (EEP).

---

## 1. Read the spec

Download the relevant EEP from the [EnOcean Alliance EEPViewer](https://tools.enocean-alliance.org/EEPViewer). Key things to capture:

- **RORG** (e.g. `D2` = VLD, `A5` = 4BS, `F6` = RPS)
- **FUNC / TYPE** — the profile family and all its type variants
- **Payload layout** — bit offsets and sizes for every field, per CMD
- **CMD field** — location (offset, size) and enumerated command IDs
- **ECID field** — if present, its location and sub-command IDs
- **Field semantics** — enum entries, scaling formulas, physical units
- **Which fields are observable** (reported state) vs. command-only (sent to device)
- **Shared telegram format across type variants** — many families (like D2-01) share one wire format across all TYPEs; only the supported command subset differs per device

---

## 2. Choose the right profile class

| Situation | Class |
|-----------|-------|
| Single telegram, no CMD field | `SimpleProfileSpecification` |
| Multiple telegrams dispatched on a CMD field | `EEPSpecification` |

`SimpleProfileSpecification` wraps a flat field list into a single telegram at key `0` automatically. For anything with a CMD field, use `EEPSpecification` and supply a `telegrams: dict[int, EEPTelegram]`.

---

## 3. Create the module

Place the file at `enocean_async/eep/<rorg>/<rorg>_<func>_<type>.py` (or `<rorg>_<func>.py` for a whole family).

If this is the first EEP in an RORG directory, add an `__init__.py` alongside it.

### 3a. Single-telegram EEP (SimpleProfileSpecification)

```python
from enocean_async.eep.profile import EEPDataField, Entity, SimpleProfileSpecification
from enocean_async.eep.id import EEP
from enocean_async.semantics.observable import Observable

_ENTITIES = [
    Entity.for_observable(Observable.SOME_OBSERVABLE)
]

EEP_XX_YY_ZZ = SimpleProfileSpecification(
    eep=EEP("XX-YY-ZZ"),
    name="Human-readable profile name",
    datafields=[
        EEPDataField(
            id="FIELD_ID",
            name="Field name",
            offset=0,
            size=8,
            range_enum={0: "Off", 1: "On"},
            observable=Observable.SOME_OBSERVABLE,
        ),
        ...
    ],
    entities=_ENTITIES,
)
```

### 3b. Multi-telegram EEP (EEPSpecification)

```python
from enocean_async.eep.profile import EEPDataField, EEPSpecification, EEPTelegram
from enocean_async.eep.id import EEP

EEP_XX_YY_ZZ = EEPSpecification(
    eep=EEP("XX-YY-ZZ"),
    name="Human-readable profile name",
    cmd_offset=<bit offset of CMD field>,
    cmd_size=<bit size of CMD field>,
    telegrams={
        0x1: EEPTelegram("Telegram name", [<fields>]),
        0x2: EEPTelegram("Telegram name", [<fields>]),
    },
    observer_factories=[...], # only for special cases, see §10
    encoders={...},           # optional
)
```

---

## 4. Define `EEPDataField` correctly

```python
EEPDataField(
    id="FIELD_ID",         # short EEP spec identifier — used as dict key in raw_values
    name="Human name",
    offset=<bit offset>,   # from bit 0 of the EEP payload (not byte 0 of the radio packet)
    size=<bit size>,
    range_enum={0: "Off", 1: "On", ...},   # for enum fields
    # — OR — for numeric fields with linear scaling:
    range_min=0, range_max=255,
    scale_min_fn=lambda _: 0.0,
    scale_max_fn=lambda _: 100.0,
    unit_fn=lambda _: "°C",
    observable=Observable.TEMPERATURE,    # connect to semantic vocabulary
)
```

The `scale_min_fn`, `scale_max_fn`, and `unit_fn` arguments are callables of type
`Callable[[RawValues], float]` and `Callable[[RawValues], str]` respectively.
They receive the current telegram's raw field values and return the appropriate value, enabling
dynamic scaling (e.g. when a range selector field changes the interpretation of another field).
For constant scaling the lambdas simply ignore the argument: `lambda _: 40.0`.

**Enum dictionaries** can be built compactly with dict comprehensions:

```python
range_enum={
    0x00: "Off",
    **{i: f"{i}%" for i in range(1, 101)},
    **{i: "Reserved" for i in range(101, 128)},
}
```

**Fields in the status byte**: some RPS profiles tell their telegrams apart by the T21 and NU bits of the status byte. Declare such a field with `in_status=True`; its `offset` then counts from bit 7 of the status byte, as in the "Statusfield" table of the EEP specification (T21 at offset 2, NU at offset 3). It is decoded only and never written by `EEPHandler.encode()`. Example: `F6-05-01.ELTAKO` in `eep/f6/f6_05_01.py`.

**Telegrams of another RORG**: a device that also sends telegrams of another RORG than its EEP's (e.g. an Eltako actuator confirming with RPS) declares them in `other_rorg_telegrams={RORG.RORG_RPS: EEPTelegram(...)}`. A telegram of any other RORG gives an empty `EEPMessage` without a message type. Examples: `A5-3F-7F.ELTAKO.FSB` in `eep/a5/a5_3f_7f.py` (RPS confirmations), `D5-00-01.ELTAKO` in `eep/d5/d5_00.py` (a 4BS voltage telegram beside a 1BS contact).

**Last field** in each `EEPTelegram.datafields` must extend to the last meaningful bit; `EEPHandler.encode()` uses `max(f.offset + f.size)` to size the output buffer.

---

## 5. Handle shared structure across type variants

When many TYPE variants share the same wire format (e.g. D2-01 types 0x00–0x16):

1. Build a single `_TELEGRAMS: dict[int, EEPTelegram]` shared across all specs.
2. Use a factory function to stamp out the individual `EEPSpecification` objects:

```python
def _spec(type_id: int, name: str) -> EEPSpecification:
    return EEPSpecification(
        eep=EEP(f"XX-YY-{type_id:02X}"),
        name=f"Profile family – {name}",
        cmd_offset=4, cmd_size=4,
        telegrams=_TELEGRAMS,
        encoders=_ENCODERS,
    )

EEP_XX_YY_00 = _spec(0x00, "Type 0x00 – ...")
EEP_XX_YY_01 = _spec(0x01, "Type 0x01 – ...")
```

### Use a command registry for CMD-heavy families

If the EEP has many CMDs, define a registry as the single source of truth for IDs and names, then derive `range_enum` from it:

```python
@dataclass(frozen=True)
class _TelegramName:
    key: int
    name: str

_COMMANDS: dict[int, _TelegramName] = {
    0x1: _TelegramName(0x1, "Set output"),
    0x2: _TelegramName(0x2, "Set local"),
    ...
}

def _cmd(cmd_id: int) -> EEPDataField:
    c = _COMMANDS[cmd_id]
    return EEPDataField(id="CMD", name="Command", offset=4, size=4,
                        range_enum={c.key: c.name})
```

This ensures the CMD field's `range_enum` and the telegram's name are always in sync, and avoids repeating magic numbers.

### Use shared field constants and helpers for repeated structure

Fields that appear verbatim in multiple telegrams should be named constants or factory functions:

```python
# Named constant
_IO_FIELD = EEPDataField(id="IO", name="I/O channel", offset=11, size=5,
                         range_enum={...})

# Factory function — use when the field varies by one parameter
def _io(offset: int = 11, *, not_applicable_at_1e: bool = False) -> EEPDataField:
    return EEPDataField(...)
```

---

## 6. Extended commands (CMD + ECID)

Some EEPs use a two-level dispatch: an outer CMD field and an inner ECID field, e.g. the dimming limits of D2-01 (CMD 0xF). `EEPHandler` chooses a telegram by CMD only, so such telegrams cannot be decoded yet; leave them out of the telegrams dict rather than registering them under keys that never match. Choosing by ECID is on the [roadmap](ROADMAP.md).

---

## 7. Observables

`Observable` (`semantics/observable.py`) is the semantic vocabulary that ties EEP field data to observers. It is an `Enum` of strings (`str, Enum`); each member carries its `unit`, `kind` (`SCALAR`/`BINARY`/`ENUM`), and optionally `possible_values`.

- **Reuse an existing constant** if the concept is the same (e.g. `Observable.TEMPERATURE`, `Observable.POSITION`).
- **Add a new constant** only if no existing constant fits. Add it to `Observable` with the appropriate `(name, unit, kind)` tuple and group it with related constants.

Annotate fields with `observable=Observable.XXX` where there is a clear 1:1 mapping from one EEP field to one observable. For a multi-field observable (e.g. combining a raw value with a range-select bit), list it in `computed_observables` instead (see §8).

A raw value that `range_enum` does not list, or that lies outside `range_min`…`range_max`, gives no observable value: it is reserved or not used. So declare the valid range of the spec, e.g. `range_max=250` for a field of 8 bits valid for 0…250, and its reserved values 251…255 are filtered out. A test in `tests/test_enum_values.py` decodes random data for every profile and fails if an observable gets an `Unknown(n)` text.

For an observable of kind `BINARY` (motion, contact, button, day/night), also give the field `true_values`: the raw values that mean `True`, e.g. `true_values=frozenset({1})`. The handler then reports a `bool`. Without it the observable would get the text of `range_enum`, and a text counts as true whatever it says. A test in `tests/test_two_state_values.py` fails for a `BINARY` field without `true_values`.

For an observable of kind `ENUM`, the texts of `range_enum` are its values, so write them as the observable's `possible_values` (e.g. `"open"`, `"tilted"`). Where the texts are not its values, give the field `observable_values` instead: the observable's value for each raw value, e.g. `observable_values={0: "press_start"}` for a button whose field has the texts "pressed" and "released". A raw value it does not list gives no value, and `EEPMessage.decoded` keeps the text. Example: the occupancy buttons in `eep/a5/a5_10.py`.

An entity that reports an `ENUM` observable only in part declares the values it reports in `possible_enum_values`, e.g. `possible_enum_values={Observable.BUTTON_EVENT: frozenset({"press_start"})}` for an occupancy button; an integration reads them with `Entity.possible_values(observable)` and offers only these (a button's event types, an enum sensor's options). Every entity with `button_event` declares them, and a test in `tests/test_button_events.py` checks that.

**Several fields of the same observable in one telegram** (e.g. the sun intensity west, south and east of A5-13-02): `EEPMessage.values` leaves that observable out, as it has no single value, and `EEPMessage.field_values` holds the value of each field by field ID. Give each field its own observer and entity, e.g. `pass_through_factory(Observable.ILLUMINATION, entity="sun_west", value_field="SNW")`. Example: `eep/a5/a5_13.py`.

### Entity IDs of channels

Number the entities of channels, outputs, tariffs etc. only if there are several, as an ID can't change once a device has it:

- **The profile says how many there are**: a single one has no number (`switch` of D2-01-0F, `cover` of D2-05-00). Of several, each has one, from 1: `ch1_switch`, `ch2_switch` (D2-01-12).
- **Only the device knows**, as for the meters of A5-12: the first has no number (`counter`, `energy`), and each further one is an optional entity, numbered from 2 (`ch2_counter`, `tariff2_energy`), which the device gets when it first reports it.

The numbers count from 1, also where the telegram counts from 0.

---

## 8. Computed observables

An observable comes from a field (`EEPDataField.observable`) or is computed. List it in `computed_observables` only if a field cannot carry it by itself:

- its value needs several fields, e.g. a range selector that says which of two illumination fields counts (A5-06), or a value and its unit (D2-01);
- its value depends on the device's config, e.g. the slat angle range (A5-38-08);
- one field gives several observables, e.g. the output value of D2-01: on or off, and the percentage;
- its value is another one than the field's, and none of the field's options (`scale_min_fn` / `scale_max_fn`, `true_values`, `observable_values`) can express it, e.g. an inverted position.

A field whose reserved values must give no value needs no function: declare its valid range (see §7).

The function that computes it (`ValueFunction`) has the signature:

```python
def _temperature(
    raw: RawValues,
    decoded: DecodedValues,
    config: DeviceConfig,
) -> ValueWithContext | None:
    ...
```

Register it in the spec:

```python
EEPSpecification(
    ...
    computed_observables={Observable.TEMPERATURE: _temperature},
)
```

`config` contains the device's per-device config (see §10). Return `None` to suppress the observable for this telegram. Name the function after the value it returns (`_temperature`, `_cover_position`), and one that builds such a function so that the entry reads well, e.g. `_percent_of("ANG", ...)` in `eep/d2/d2_05.py`.

A field takes precedence: the handler does not compute an observable that a field of the received telegram carries, so that `EEPMessage.values` and `EEPMessage.field_values` never disagree. A profile may therefore take an observable from a field in one telegram and compute it in another (e.g. the switch state of A5-38-08.ELTAKO: the `CONF` field of the RPS confirmation, computed from the 4BS status). Leave the observable off the fields the function reads (`EEPDataField.observable=None`).

---

## 9. Instructions (send path)

If devices of the EEP can be instructed to do something:

1. Add a constant to `Action` (`semantics/action.py`) with a comment naming the EEP family.
2. Create a typed `Instruction` subclass in `semantics/instructions/<family>.py`:

```python
from dataclasses import dataclass
from ..action import Action
from ..instruction import Instruction

@dataclass
class SetOutput(Instruction):
    action: ClassVar[Action] = Action.SET_OUTPUT
    output_value: int = 0
    """0–100 %, or 127 for not applicable."""

    def __post_init__(self) -> None:
        self._check_whole_number("output_value", range(101), 127)
```

The instruction checks its own ranges when it is created (`_check_whole_number`, `_check_number`, `_check_flag`); the encoder does not clamp them. An encoder refuses only what depends on the profile or the device's config, with `ValueError`.

3. Write an encoder function in the EEP module:

```python
from enocean_async.eep.message import EEPMessageType, RawEEPMessage

def _encode_set_output(instruction: SetOutput, _config: DeviceConfig) -> RawEEPMessage:
    msg = RawEEPMessage(
        sender=None,
        message_type=EEPMessageType(id=0x01, description=_COMMANDS[0x1].name),
    )
    msg.raw["OV"] = instruction.output_value
    return msg
```

4. Register it in the spec's `encoders`:

```python
encoders={Action.SET_OUTPUT: _encode_set_output}
```

Encoder signature is `(instruction: Instruction, config: DeviceConfig) -> RawEEPMessage`. The `config` dict contains the device's per-device config (see §10). Use `lambda i, _: _encode_foo(i)` when the encoder doesn't need config.

---

## 10. Observers

Observers consume decoded `EEPMessage` data and emit `Observation` objects. They are instantiated per-device at registration time by the `observer_factories` of the profile: an `ObserverFactory` is a function that takes the device address and the callback for the observations, and returns the observer.

**Most profiles list no `observer_factories`.** Each of the entities that reports observables then gets a pass-through observer, which reports the values of these observables in the message, all in one observation:

```python
entities=[
    Entity.for_observable(Observable.TEMPERATURE),  # its ID is "temperature"
    Entity.for_observable(Observable.VOLTAGE, id="supply_voltage"),
]
```

**List `observer_factories` if an entity needs another one:** a cover or a rocker switch, whose state does not follow from one telegram, several entities of the same kind that a field of the telegram tells apart (channels, tariffs), or several fields of the same observable. The list then has to be complete, with the pass-through observers of the other entities. `tests/test_profile_observers.py` fails if an entity of a profile cannot get its values.

Available built-in factories (from `semantics/observers/`):

- **`pass_through_factory(observable, entity=...)`** — covers every observable whose decoded value is passed on unchanged, of any kind (temperature, motion, window state, output value, …). Without `entity`, the entity is named after the observable. Further observables after the first are reported in the same observation, e.g. `pass_through_factory(Observable.OUTPUT_VALUE, Observable.SWITCH_STATE, entity="light")`. With `value_field=...` it reads one of several fields of the same observable (see §7). With `entity=EntityByField(...)` a field of the telegram, such as a channel or tariff, determines the entity, by a table of its raw values: `EntityByField("TI", {0: "energy", 1: "delivered_energy"})` for the Eltako FASWZ, which gives the direction in the tariff field (`A5-12-01.ELTAKO.FASWZ`). A value that is not listed gives no observation.
- **`cover_factory(message_type_id=4)`** — stateful; infers cover state from successive position deltas.
- **`rocker_factory()`** — stateful; the buttons of the rocker switches of F6-02 and F6-03, e.g. entity `a0`.
- **`push_button_factory()`** — stateful; the one push button of F6-01-01, entity `button`. For a device with several push buttons list one per button, with `button_field` and `entity` (see `d2_06.py`).

A profile with button events also lists `BUTTON_CONFIG_ENTITIES` (`semantics/observers/button.py`) among its entities: the config entities `hold_threshold` and `release_timeout` that the button observer reads.

`MetadataObserver` (RSSI, last_seen, telegram_count) is always prepended automatically by the gateway — do not add it yourself.

An entity whose existence the profile leaves open, e.g. a further channel of a meter (A5-12: up to 16, but the profile does not say how many a device has), goes into `optional_entities` instead of `entities`: a device gets it when the first observation of it arrives, and the gateway tells the application through `add_device_entity_added_callback()`. The observer determines it from a field with `EntityByField` (see `a5_12_00_03.py`). Declare entities a device always has in `entities`, even if it reports them rarely.

---

## 11. Config entities (per-device configuration)

If the EEP has runtime-configurable parameters (brightness limits, ramp time, operating mode, etc.), declare them as `Entity` objects with a `config_spec` in the `entities` list. The gateway auto-populates `Device.config` from defaults at `add_device()` time.

### Config spec types

| Type | `EntityCategory` | Python type in `Device.config` |
|---|---|---|
| `EnumOptions(options=("a","b"), default="a")` | `CONFIG` | `str` |
| `BoolOption(default=False)` | `CONFIG` | `str` (`"no"` / `"yes"`) |
| `NumberRange(min_value=0, max_value=100, step=1, unit="%", default=0.0)` | `CONFIG` | `float` |

`BoolOption(default=False)` is a convenience factory: it returns `EnumOptions(options=("no","yes"), default="no")`.

### Example

```python
from enocean_async.semantics.entity import BoolOption, Entity, EntityCategory, EnumOptions, NumberRange

_MIN_BRIGHTNESS = Entity(
    id="min_brightness",
    config_spec=NumberRange(min_value=0.0, max_value=100.0, step=1.0, unit="%", default=0.0),
    category=EntityCategory.CONFIG,
)

_STORE = Entity(
    id="store",
    config_spec=BoolOption(),        # EnumOptions(options=("no", "yes"), default="no")
    category=EntityCategory.CONFIG,
)
```

Add these to `EEPSpecification(entities=[..., _MIN_BRIGHTNESS, _STORE])`. Entities with no `default` in their `config_spec` are not written to `Device.config`.

---

## 12. Register the EEP

### In the RORG `__init__.py`

```python
# enocean_async/eep/<rorg>/__init__.py
from .<module> import EEP_XX_YY_ZZ

__all__ = ["EEP_XX_YY_ZZ"]
```

### In `eep/__init__.py`

```python
from .<rorg> import EEP_XX_YY_ZZ

EEP_SPECIFICATIONS: dict[EEP, EEPSpecification] = {
    ...
    EEP_XX_YY_ZZ.eep: EEP_XX_YY_ZZ,
}
```

For a family with many type variants, import and register each one.

---

## 13. Add devices to the catalog

Every EEP gets a generic catalog entry automatically. Products that send it belong in `_MANUFACTURER_TYPES` in `enocean_async/eep/device_type.py`:

- Every manufacturer variant (e.g. `A5-38-08.ELTAKO.FSR`) needs at least one product that uses it.
- IDs are `MANUFACTURER/MODEL[/MODE]`; a space or `/` in the model becomes `-`. A released ID never changes.
- A product that sends a different EEP depending on a setting (a jumper, a switch, a menu) gets one entry per mode: the factory setting with `mode=None`, each other one with `mode` set, usually to its EEP.
- A description describes the device, in the manufacturer's wording where possible: not how to configure it, and not what the library reports.

`docs/SUPPORTED_DEVICES.md` is generated from the catalog and the EEP specifications by the pre-commit hook (`python scripts/generate_list_of_devices.py`); never edit it by hand.

The entity IDs of every device type are kept in `tests/entity_ids.json`, since integrations build unique IDs from them (Home Assistant: the device address and the entity ID). A new profile, device type or entity makes `tests/test_entity_ids.py` fail until you update the snapshot with `UPDATE_ENTITY_IDS=1 python -m pytest tests/test_entity_ids.py`. A released entity ID never changes: if the test reports a removed one, rename it back, unless the change is meant as a breaking one.

---

## 14. Verify

Run what CI runs:

```bash
ruff check .
ruff format --check enocean_async
mypy enocean_async
python -m pytest -q
```

mypy refuses a function without full type annotations. Use `python -m pytest` rather than `pytest`, so that the tests import the code of the checkout you run them in.

New EEPs are picked up by the tests that run over every profile in `EEP_SPECIFICATIONS` as soon as they are registered, e.g. random telegrams of each profile in `tests/test_enum_values.py` and the units in `tests/test_observable_units.py`. Beyond these, add tests that fail without your change:

- telegrams captured from a real device, if you have one (with its sender ID replaced), checked as the observations users get;
- the boundaries of the fields, and the values the profile reserves for errors or out of range;
- encoders and computed observables with logic of their own.

Tests that only repeat the field table or the catalog entry add nothing.

---

## Appendix: Eltako devices and teach-in telegrams

Some Eltako actuators (shutters, dimmers, relays, valves) require a manufacturer-specific teach-in: Before the device will respond to commands, the gateway must send a **learn (teach-in) telegram** to register its sender address with the device. 

### `uses_addressed_sending = False`

Set this on the spec when the device uses sender-addressed communication:

```python
EEP_XX_YY_ZZ = SimpleProfileSpecification(
    ...
    uses_addressed_sending=False,
)
```

The gateway then allocates a dedicated BaseID+n sender slot per device (see `add_device()`).

### `listens_only_after_sending = True`

Set this on the spec when the device listens only right after it has sent, as a battery powered
valve actuator (A5-20-01) does:

```python
EEP_A5_20_01 = EEPSpecification(
    ...
    listens_only_after_sending=True,
)
```

`send_instruction()` then keeps the instruction instead of sending it, and the gateway sends it,
addressed to the device, as the answer to each of the device's telegrams. An ESP2 module does not
carry the destination: there the answer goes out unaddressed, which an Eltako FKS-SV takes. The
answer has to be quick (FKS-SV: about 0.5 s). An encoder whose telegram has another layout than
the device's status puts it in a telegram of its own (A5-20-01: telegram 1) and sets
`message_type.id` to it.

### `learn_telegram_payload`

The learn telegram is a fixed 4-byte 4BS payload (DB3..DB0). Add it to the spec:

```python
EEP_XX_YY_ZZ = SimpleProfileSpecification(
    ...
    uses_addressed_sending=False,
    learn_telegram_payload=bytes([0xFF, 0xF8, 0x0D, 0x80]),  # FSB family
)
```

Known Eltako actuator learn telegram payloads (from "Inhalte der Eltako-Funktelegramme"):

| Devices | DB3 | DB2 | DB1 | DB0 |
|---|---|---|---|---|
| FSB14, FSB61, FSB71, FJ62 (shutters) | `0xFF` | `0xF8` | `0x0D` | `0x80` |
| FUD14/61/71, FDG14/71L, FSR14/61/71 etc. (dimmers/relays) | `0xE0` | `0x40` | `0x0D` | `0x80` |
| FRGBW14, FRGBW71L, FWWKW71L (RGB/WW dimmers) | `0xFF` | `0xF8` | `0x0D` | `0x87` |
| FHK61, FHK61SSR (heating valve) | `0x40` | `0x30` | `0x0D` | `0x87` |
| FSUD-230V | `0x02` | `0x00` | `0x00` | `0x00` |

### `acknowledges_teach_in = True`

Set this on the spec when the device answers the learn telegram, as the Eltako relays and dimmers do: from its own address, a 4BS acknowledgement naming the sender it learned, and with an ESP3 module the MSC teach-in status "ID learned" or "teach-in not accepted" (`protocol/erp1/gateway_teach_in.py`). `Gateway.teach_in()` then waits for the answer; for a spec without it, it only sends the learn telegram. A variant made with `replace()` keeps the flag of its base spec: set it to False where the answer is not known, as for the FSUD. Leave it False until the answer has been seen: for a device that does not answer, `teach_in()` would give `NO_ANSWER` for every teach-in that worked.

### `_LEARN_TELEGRAM_ENTITY`

Add a learn telegram trigger entity to any sender-addressed Eltako spec so integrations can expose the commissioning action:

```python
from ...semantics.entity import Entity, EntityCategory
from ...semantics.action import Action

_LEARN_TELEGRAM_ENTITY = Entity(
    id="learn_telegram",
    actions=frozenset({Action.SEND_LEARN_TELEGRAM}),
    category=EntityCategory.CONFIG,
)
```

Add it to `entities=[..., _LEARN_TELEGRAM_ENTITY]`.

### Sending the learn telegram

The caller teaches the gateway in at the device after `add_device()`, with the device in learn mode:

```python
gateway.add_device(address, DEVICE_TYPES["ELTAKO/FSB61NP"], name="Living room blind")
result = await gateway.teach_in(address)
```

`teach_in()` sends `learn_telegram_payload` as a 4BS ERP1 telegram from the device's registered sender slot and waits for the device's answer (see `acknowledges_teach_in` above and `docs/TEACHIN.md`). No encoder registration is needed in the spec — `learn_telegram_payload` is the sole source of truth. `send_instruction(address, SendLearnTelegram())` sends the same telegram without waiting: the gateway detects `Action.SEND_LEARN_TELEGRAM` and bypasses the normal encoder.

### Separate Eltako variant specs

`EEP_A5_38_08` is shared with devices of other manufacturers, so Eltako's additions live in variants of their own: `EEP_A5_38_08_ELTAKO` (`eep=EEP("A5-38-08.ELTAKO")`) for Eltako dimmers, with Eltako's learn telegram, and `EEP_A5_38_08_ELTAKO_FSR` (`eep=EEP("A5-38-08.ELTAKO.FSR")`) for Eltako relays, which only switch: one `switch` entity instead of the dimmer's dimmable `light`. `EEP_A5_38_08_ELTAKO_FSUD` (`eep=EEP("A5-38-08.ELTAKO.FSUD")`) is the dimmer variant with the learn telegram of the Eltako FSUD. Likewise, `EEP_F6_02_01_ELTAKO_FABH130` (`eep=EEP("F6-02-01.ELTAKO.FABH130")`) reads the rocker codes the Eltako FABH130 sends on motion as a `motion` entity, where `EEP_F6_02_01` reports button events. Follow the same pattern when a generic spec needs something only one manufacturer's devices use, such as their teach-in: create a manufacturer-specific variant rather than modifying the shared spec.

---

## Appendix: Reading vendor documentation (Eltako)

Eltako datasheets and older EnOcean documentation sometimes use **ESP2 terminology** instead of the current ESP3 terms. The key difference is the `ORG` field (Organisation) in ESP2, which corresponds to the `RORG` in ESP3:

| ORG (ESP2) | RORG (ESP3) | Telegram type |
|---|---|---|
| `0x05` | `0xF6` | RPS — rocker switch |
| `0x06` | `0xD5` | 1BS — 1-byte sensor |
| `0x07` | `0xA5` | 4BS — 4-byte sensor |

ESP2 has no ORG for VLD (`0xD2`) or UTE (`0xD4`) telegrams. The Eltako FAM-USB still passes them on: with their RORG in place of the ORG and all their data bytes, in a frame as long as its length field says. The library reads such frames (`protocol/esp2/packet.py`).

So when an Eltako datasheet says **ORG = 0x07**, it means the EEP family is **A5-xx-xx** (4BS). Use the corresponding `RORG = 0xA5` when writing the EEP class.
