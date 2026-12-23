"""A5-10-XX: Room Operating Panel (4BS telegram)."""

from dataclasses import replace

from ...protocol.erp1.rorg import RORG
from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..manufacturer import Manufacturer
from ..message import ValueWithContext
from ..profile import (
    EEPDataField,
    EEPTelegram,
    Entity,
    SemanticResolver,
    SimpleProfileSpecification,
)
from ._supply_voltage import SUPPLY_VOLTAGE_MAX, supply_voltage_resolver

# ---------------------------------------------------------------------------
# Shared enumerations
# ---------------------------------------------------------------------------

_FAN8_ENUM: dict[int, str] = {
    **{i: "Stage Auto" for i in range(210, 256)},
    **{i: "Stage 0" for i in range(190, 210)},
    **{i: "Stage 1" for i in range(165, 190)},
    **{i: "Stage 2" for i in range(145, 165)},
    **{i: "Stage 3" for i in range(0, 145)},
}

_FAN3_ENUM: dict[int, str] = {
    0: "Auto",
    1: "Speed 0",
    2: "Speed 1",
    3: "Speed 2",
    4: "Speed 3",
    5: "Speed 4",
    6: "Speed 5",
    7: "Off",
}

# Types 22-23: only 5 valid steps; 5...7 reserved
_FAN3_2223_ENUM: dict[int, str] = {
    0: "Auto",
    1: "Speed 0 / Off",
    2: "Speed 1",
    3: "Speed 2",
    4: "Speed 3",
}

_FAN_STAGE_OF_TEXT: dict[str, str] = {
    "Stage Auto": "auto",
    "Stage 0": "0",
    "Stage 1": "1",
    "Stage 2": "2",
    "Stage 3": "3",
    "Auto": "auto",
    "Speed 0": "0",
    "Speed 1": "1",
    "Speed 2": "2",
    "Speed 3": "3",
    "Speed 4": "4",
    "Speed 5": "5",
    "Off": "off",
    "Speed 0 / Off": "0",
}
"""Fan stage (``Observable.FAN_STAGE``) of each text of the fan speed enumerations above."""

_BUTTON_ENUM = {0: "Pressed", 1: "Released"}  # OCC, OB, UNOCC — all active-low buttons
_PRESSED = {0: "pressed"}  # the button's value of Observable.BUTTON_EVENT
# an occupancy button reports a press, no release
_ONLY_PRESSED = {Observable.BUTTON_EVENT: frozenset({"pressed"})}
_PRESENT_ENUM = {0: "Absent", 1: "Present"}  # TMP_F, SP_F, FAN_F presence flags
_OCC23_ENUM = {0: "Unoccupied", 1: "Occupied"}  # type 23: occupancy state, not button
_SLSW_ENUM = {0: "Night/Off", 1: "Day/On"}
_CTST_ENUM = {0: "Closed", 1: "Open"}
_OED_ENUM = {0: "Enabled", 1: "Disabled"}
# types 20 and 21; 3 is reserved
_SPM_ENUM = {
    0: "Room temperature defined by SP",
    1: "Frost protection",
    2: "Automatic control",
}
_BATT_ENUM = {0: "OK", 1: "Low"}
_ACT_ENUM = {0: "No action", 1: "User interaction"}

# ---------------------------------------------------------------------------
# Field factories
# ---------------------------------------------------------------------------


def _fan8() -> EEPDataField:
    """8-bit fan speed field (types 01–09, 1F)."""
    return EEPDataField(
        id="FAN",
        name="Fan speed",
        offset=0,
        size=8,
        range_enum=_FAN8_ENUM,
    )


def _fan3(offset: int) -> EEPDataField:
    """3-bit fan speed field (types 18–1D), 8 valid values."""
    return EEPDataField(
        id="FAN",
        name="Fan speed",
        offset=offset,
        size=3,
        range_enum=_FAN3_ENUM,
    )


def _fan3_2223(offset: int) -> EEPDataField:
    """3-bit fan speed field (types 22–23), values 5–7 reserved."""
    return EEPDataField(
        id="FAN",
        name="Fan speed",
        offset=offset,
        size=3,
        range_enum=_FAN3_2223_ENUM,
    )


def _sp8(offset: int) -> EEPDataField:
    """8-bit set point (Min … Max+): the position of the dial, 0→255 raw ↦ 0→100 %."""
    return EEPDataField(
        id="SP",
        name="Set point",
        offset=offset,
        size=8,
        range_min=0,
        range_max=255,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100.0,
        unit_fn=lambda _: "%",
        observable=Observable.SETPOINT,
    )


def _sp6(offset: int) -> EEPDataField:
    """6-bit set point (types 15–16): the position of the dial, 0→63 raw ↦ 0→100 %."""
    return EEPDataField(
        id="SP",
        name="Set point",
        offset=offset,
        size=6,
        range_min=0,
        range_max=63,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100.0,
        unit_fn=lambda _: "%",
        observable=Observable.SETPOINT,
    )


def _tmp_inv() -> EEPDataField:
    """Temperature for types 01–0D: 255→0 raw ↦ 0→40°C (inverted)."""
    return EEPDataField(
        id="TMP",
        name="Temperature",
        offset=16,
        size=8,
        range_min=255,
        range_max=0,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 40.0,
        unit_fn=lambda _: "°C",
        observable=Observable.TEMPERATURE,
    )


def _eltako_tmpsp() -> EEPDataField:
    """Set point of the Eltako temperature controllers: 0→255 raw ↦ 0→40°C."""
    return EEPDataField(
        id="TMPSP",
        name="Temperature set point",
        offset=8,
        size=8,
        range_min=0,
        range_max=255,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 40.0,
        unit_fn=lambda _: "°C",
        observable=Observable.TEMPERATURE_SETPOINT,
    )


def _tmp_fwd() -> EEPDataField:
    """Temperature for types 10–14, 20–23: 0→250 raw ↦ 0→40°C (forward)."""
    return EEPDataField(
        id="TMP",
        name="Temperature",
        offset=16,
        size=8,
        range_min=0,
        range_max=250,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 40.0,
        unit_fn=lambda _: "°C",
        observable=Observable.TEMPERATURE,
    )


def _tmp_inv250() -> EEPDataField:
    """Temperature for types 18–1D: 250→0 raw ↦ 0→40°C (inverted)."""
    return EEPDataField(
        id="TMP",
        name="Temperature",
        offset=16,
        size=8,
        range_min=250,
        range_max=0,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 40.0,
        unit_fn=lambda _: "°C",
        observable=Observable.TEMPERATURE,
    )


def _tmp_inv255() -> EEPDataField:
    """Temperature for type 1F: 255→0 raw ↦ 0→40°C (inverted); counts only while TMP_F says present."""
    return EEPDataField(
        id="TMP",
        name="Temperature",
        offset=16,
        size=8,
        range_min=255,
        range_max=0,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 40.0,
        unit_fn=lambda _: "°C",
    )


def _tmp10_inv() -> EEPDataField:
    """10-bit temperature for types 15–17: 1023→0 raw ↦ -10→41.2°C (inverted)."""
    return EEPDataField(
        id="TMP",
        name="Temperature",
        offset=14,
        size=10,
        range_min=1023,
        range_max=0,
        scale_min_fn=lambda _: -10.0,
        scale_max_fn=lambda _: 41.2,
        unit_fn=lambda _: "°C",
        observable=Observable.TEMPERATURE,
    )


def _tmpsp_inv250() -> EEPDataField:
    """Temperature setpoint for types 18–1D: 250→0 raw ↦ 0→40°C (inverted)."""
    return EEPDataField(
        id="TMPSP",
        name="Temperature set point",
        offset=8,
        size=8,
        range_min=250,
        range_max=0,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 40.0,
        unit_fn=lambda _: "°C",
        observable=Observable.TEMPERATURE_SETPOINT,
    )


def _hum() -> EEPDataField:
    return EEPDataField(
        id="HUM",
        name="Relative humidity",
        offset=8,
        size=8,
        range_min=0,
        range_max=250,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100.0,
        unit_fn=lambda _: "%",
        observable=Observable.HUMIDITY,
    )


def _hum_db3() -> EEPDataField:
    """Humidity in DB3 (offset 0) for types 19, 1D, 21–23."""
    return EEPDataField(
        id="HUM",
        name="Relative humidity",
        offset=0,
        size=8,
        range_min=0,
        range_max=250,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100.0,
        unit_fn=lambda _: "%",
        observable=Observable.HUMIDITY,
    )


def _humsp() -> EEPDataField:
    """Humidity setpoint for type 1D: 0→250 raw ↦ 0→100%."""
    return EEPDataField(
        id="HUMSP",
        name="Humidity set point",
        offset=8,
        size=8,
        range_min=0,
        range_max=250,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 100.0,
        unit_fn=lambda _: "%",
    )


def _ill(offset: int = 0) -> EEPDataField:
    """Illumination in DB3 (offset 0) for types 18 and 1C, in DB2 (offset 8) for 1B and 1E,
    whose DB3 is the supply voltage."""
    return EEPDataField(
        id="ILL",
        name="Illumination",
        offset=offset,
        size=8,
        range_min=0,
        range_max=250,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 1000.0,
        unit_fn=lambda _: "lx",
        observable=Observable.ILLUMINATION,
    )


def _illsp() -> EEPDataField:
    """Illumination setpoint for type 1C: 0→250 raw ↦ 0→1000 lx."""
    return EEPDataField(
        id="ILLSP",
        name="Illumination set point",
        offset=8,
        size=8,
        range_min=0,
        range_max=250,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 1000.0,
        unit_fn=lambda _: "lx",
    )


def _sv() -> EEPDataField:
    """Supply voltage in DB3 (offset 0) for types 1A, 1B, 1E; reported through _SV_RESOLVER."""
    return EEPDataField(
        id="SV",
        name="Supply voltage",
        offset=0,
        size=8,
        range_min=0,
        range_max=SUPPLY_VOLTAGE_MAX,
        scale_min_fn=lambda _: 0.0,
        scale_max_fn=lambda _: 5.0,
        unit_fn=lambda _: "V",
    )


# 251–255 are reserved for error codes and give no voltage
_SV_RESOLVER = {Observable.VOLTAGE: supply_voltage_resolver("SV")}


def _lrnb() -> EEPDataField:
    return EEPDataField(
        id="LRNB",
        name="LRN Bit",
        offset=28,
        size=1,
        range_enum={0: "Teach-in telegram", 1: "Data telegram"},
    )


def _occ() -> EEPDataField:
    return EEPDataField(
        id="OCC",
        name="Occupancy button",
        offset=31,
        size=1,
        range_enum=_BUTTON_ENUM,
        observable=Observable.BUTTON_EVENT,
        observable_values=_PRESSED,
    )


def _occ23() -> EEPDataField:
    """Occupancy for type 23 (0=Unoccupied, 1=Occupied)."""
    return EEPDataField(
        id="OCC",
        name="Occupancy",
        offset=31,
        size=1,
        range_enum=_OCC23_ENUM,
        observable=Observable.OCCUPANCY,
        true_values=frozenset({1}),  # occupied
    )


def _slsw() -> EEPDataField:
    return EEPDataField(
        id="SLSW",
        name="Day/Night switch",
        offset=31,
        size=1,
        range_enum=_SLSW_ENUM,
        observable=Observable.DAY_NIGHT,
        true_values=frozenset({1}),  # day/on
    )


def _ctst() -> EEPDataField:
    return EEPDataField(
        id="CTST",
        name="Contact state",
        offset=31,
        size=1,
        range_enum=_CTST_ENUM,
        observable=Observable.CONTACT_STATE,
        true_values=frozenset({1}),  # open
    )


def _oed(offset: int) -> EEPDataField:
    """Occupancy enable/disable flag."""
    return EEPDataField(
        id="OED",
        name="Occupancy enable/disable",
        offset=offset,
        size=1,
        range_enum=_OED_ENUM,
    )


def _ob(offset: int) -> EEPDataField:
    """Occupancy button for types 18–1E; it counts only while OED enables it (see below)."""
    return EEPDataField(
        id="OB",
        name="Occupancy button",
        offset=offset,
        size=1,
        range_enum=_BUTTON_ENUM,
    )


def _resolve_occupancy_button(
    raw: dict[str, int], _scaled: dict[str, ValueWithContext], _config: dict
) -> ValueWithContext | None:
    """Give the press of the occupancy button of types 18–1E, unless OED disables the button."""
    if raw.get("OED") != 0 or raw.get("OB") != 0:
        return None
    return ValueWithContext(name="Occupancy button", value="pressed", unit=None)


_OB_RESOLVER: dict[Observable, SemanticResolver] = {
    Observable.BUTTON_EVENT: _resolve_occupancy_button
}


def _spm() -> EEPDataField:
    """Set point mode (2-bit) for types 20–21."""
    return EEPDataField(
        id="SPM",
        name="Set point mode",
        offset=25,
        size=2,
        range_enum=_SPM_ENUM,
    )


def _batt() -> EEPDataField:
    """Battery indicator for types 20–21."""
    return EEPDataField(
        id="BATT",
        name="Battery",
        offset=27,
        size=1,
        range_enum=_BATT_ENUM,
        observable=Observable.BATTERY_LOW,
        true_values=frozenset({1}),  # battery change needed
    )


def _act() -> EEPDataField:
    """User activity for types 20–21."""
    return EEPDataField(
        id="ACT",
        name="User activity",
        offset=31,
        size=1,
        range_enum=_ACT_ENUM,
    )


def _unocc() -> EEPDataField:
    """Unoccupancy button for type 1F (offset 30)."""
    return EEPDataField(
        id="UNOCC",
        name="Unoccupancy",
        offset=30,
        size=1,
        range_enum=_BUTTON_ENUM,
        observable=Observable.BUTTON_EVENT,
        observable_values=_PRESSED,
    )


def _tmp_f() -> EEPDataField:
    """Temperature present flag for type 1F (offset 25)."""
    return EEPDataField(
        id="TMP_F",
        name="Temperature flag",
        offset=25,
        size=1,
        range_enum=_PRESENT_ENUM,
    )


def _sp_f() -> EEPDataField:
    """Set point present flag for type 1F (offset 26)."""
    return EEPDataField(
        id="SP_F",
        name="Set point flag",
        offset=26,
        size=1,
        range_enum=_PRESENT_ENUM,
    )


def _fan_f() -> EEPDataField:
    """Fan speed present flag for type 1F (offset 27)."""
    return EEPDataField(
        id="FAN_F",
        name="Fan speed flag",
        offset=27,
        size=1,
        range_enum=_PRESENT_ENUM,
    )


# ---------------------------------------------------------------------------
# Semantic resolvers
# ---------------------------------------------------------------------------


def _resolve_fan_stage(
    raw: dict[str, int], scaled: dict[str, ValueWithContext], _config: dict
) -> ValueWithContext | None:
    """Fan stage from the fan speed field; none for a reserved value, or if the fan speed flag (type 1F) says it is absent."""
    if raw.get("FAN_F") == 0:
        return None
    fan = scaled.get("FAN")
    stage = _FAN_STAGE_OF_TEXT.get(fan.value) if fan is not None else None
    if stage is None:
        return None
    return ValueWithContext(name="Fan stage", value=stage, unit=None)


def _when(field_id: str, condition_id: str, raw_value: int) -> SemanticResolver:
    """A field's value, only while another field (a flag or a mode) has the given raw value."""

    def resolve(
        raw: dict[str, int], scaled: dict[str, ValueWithContext], _config: dict
    ) -> ValueWithContext | None:
        if raw.get(condition_id) != raw_value:
            return None
        return scaled.get(field_id)

    return resolve


def _without_observable(field: EEPDataField) -> EEPDataField:
    """The field without its observable, for an observable that a resolver gives instead."""
    return replace(field, observable=None)


# ---------------------------------------------------------------------------
# Capability factory helpers
# ---------------------------------------------------------------------------

_CAP_TMP = pass_through_factory(Observable.TEMPERATURE)
_CAP_HUM = pass_through_factory(Observable.HUMIDITY)
_CAP_SP = pass_through_factory(Observable.SETPOINT)
_CAP_BATT = pass_through_factory(Observable.BATTERY_LOW)
_CAP_TMPSP = pass_through_factory(Observable.TEMPERATURE_SETPOINT)
_CAP_FAN = pass_through_factory(Observable.FAN_STAGE)
# a press is reported in the telegram it triggers
_CAP_OCC = pass_through_factory(Observable.BUTTON_EVENT, entity_id="occupancy_button")
_CAP_OCCUPANCY = pass_through_factory(Observable.OCCUPANCY)
_CAP_SLSW = pass_through_factory(Observable.DAY_NIGHT)
_CAP_CTST = pass_through_factory(Observable.CONTACT_STATE)
_CAP_ILL = pass_through_factory(Observable.ILLUMINATION)
_CAP_VOLT = pass_through_factory(Observable.VOLTAGE, entity_id="supply_voltage")

# ---------------------------------------------------------------------------
# Entity helpers — ids use Observable.value to match PassThroughObserver output
# ---------------------------------------------------------------------------

_E_TMP = Entity(
    id=Observable.TEMPERATURE.value, observables=frozenset({Observable.TEMPERATURE})
)
_E_HUM = Entity(
    id=Observable.HUMIDITY.value, observables=frozenset({Observable.HUMIDITY})
)
_E_SP = Entity(
    id=Observable.SETPOINT.value, observables=frozenset({Observable.SETPOINT})
)
_E_TMPSP = Entity(
    id=Observable.TEMPERATURE_SETPOINT.value,
    observables=frozenset({Observable.TEMPERATURE_SETPOINT}),
)
_E_FAN = Entity(
    id=Observable.FAN_STAGE.value, observables=frozenset({Observable.FAN_STAGE})
)
_E_OCC = Entity(
    id="occupancy_button",
    observables=frozenset({Observable.BUTTON_EVENT}),
    possible_enum_values=_ONLY_PRESSED,
)
_E_OCCUPANCY = Entity(
    id=Observable.OCCUPANCY.value, observables=frozenset({Observable.OCCUPANCY})
)
_E_UNOCC = Entity(
    id="unoccupancy_button",
    observables=frozenset({Observable.BUTTON_EVENT}),
    possible_enum_values=_ONLY_PRESSED,
)
_E_SLSW = Entity(
    id=Observable.DAY_NIGHT.value, observables=frozenset({Observable.DAY_NIGHT})
)
_E_CTST = Entity(
    id=Observable.CONTACT_STATE.value, observables=frozenset({Observable.CONTACT_STATE})
)
_E_ILL = Entity(
    id=Observable.ILLUMINATION.value, observables=frozenset({Observable.ILLUMINATION})
)
_E_VOLT = Entity(id="supply_voltage", observables=frozenset({Observable.VOLTAGE}))
_E_BATT = Entity(
    id=Observable.BATTERY_LOW.value, observables=frozenset({Observable.BATTERY_LOW})
)

# ---------------------------------------------------------------------------
# Profile builder
# ---------------------------------------------------------------------------


def _spec(
    type_id: int,
    name: str,
    datafields: list[EEPDataField],
    observers: list,
    entities: list[Entity] | None = None,
    semantic_resolvers: dict[Observable, SemanticResolver] | None = None,
) -> SimpleProfileSpecification:
    resolvers = dict(semantic_resolvers or {})
    entities = list(entities or [])
    fan = next((field for field in datafields if field.id == "FAN"), None)
    if fan is not None:
        resolvers[Observable.FAN_STAGE] = _resolve_fan_stage
        entities = [_fan_stage_entity(fan) if e is _E_FAN else e for e in entities]
    return SimpleProfileSpecification(
        eep=EEP(f"A5-10-{type_id:02X}"),
        name=name,
        datafields=datafields,
        semantic_resolvers=resolvers,
        observers=observers,
        entities=entities,
    )


def _fan_stage_entity(fan: EEPDataField) -> Entity:
    """The fan stage entity with the stages of the panel's fan speed switch, from its field."""
    assert fan.range_enum is not None
    stages = frozenset(_FAN_STAGE_OF_TEXT[text] for text in fan.range_enum.values())
    return Entity(
        id=_E_FAN.id,
        observables=_E_FAN.observables,
        possible_enum_values={Observable.FAN_STAGE: stages},
    )


# ---------------------------------------------------------------------------
# Types 01–0D — 8-bit temperature, inverted (255=0°C, 0=40°C)
# ---------------------------------------------------------------------------

EEP_A5_10_01 = _spec(
    0x01,
    "Room operating panel – temperature sensor, set point, fan speed and occupancy control",
    [_fan8(), _sp8(8), _tmp_inv(), _lrnb(), _occ()],
    [_CAP_FAN, _CAP_SP, _CAP_TMP, _CAP_OCC],
    [_E_FAN, _E_SP, _E_TMP, _E_OCC],
)

EEP_A5_10_02 = _spec(
    0x02,
    "Room operating panel – temperature sensor, set point, fan speed and day/night control",
    [_fan8(), _sp8(8), _tmp_inv(), _lrnb(), _slsw()],
    [_CAP_FAN, _CAP_SP, _CAP_TMP, _CAP_SLSW],
    [_E_FAN, _E_SP, _E_TMP, _E_SLSW],
)

EEP_A5_10_03 = _spec(
    0x03,
    "Room operating panel – temperature sensor and set point control",
    [_sp8(8), _tmp_inv(), _lrnb()],
    [_CAP_SP, _CAP_TMP],
    [_E_SP, _E_TMP],
)

EEP_A5_10_04 = _spec(
    0x04,
    "Room operating panel – temperature sensor, set point and fan speed control",
    [_fan8(), _sp8(8), _tmp_inv(), _lrnb()],
    [_CAP_FAN, _CAP_SP, _CAP_TMP],
    [_E_FAN, _E_SP, _E_TMP],
)

EEP_A5_10_05 = _spec(
    0x05,
    "Room operating panel – temperature sensor, set point and occupancy control",
    [_sp8(8), _tmp_inv(), _lrnb(), _occ()],
    [_CAP_SP, _CAP_TMP, _CAP_OCC],
    [_E_SP, _E_TMP, _E_OCC],
)

EEP_A5_10_06 = _spec(
    0x06,
    "Room operating panel – temperature sensor, set point and day/night control",
    [_sp8(8), _tmp_inv(), _lrnb(), _slsw()],
    [_CAP_SP, _CAP_TMP, _CAP_SLSW],
    [_E_SP, _E_TMP, _E_SLSW],
)


# Eltako temperature controllers with a hand wheel in the operating mode FHK (FTR55ESB and
# its siblings) send A5-10-06 with their own reading of two bytes: the set point is a
# temperature, 0→255 raw ↦ 0→40°C (adjustable from 12 to 28°C; the frost position sends
# 8°C), and DB0 is always 0x0F, so there is no day/night switch.
# Learn telegram: 0x40300D87 (FUNC=0x10, TYPE=0x06, manufacturer Eltako).
# Reference: Eltako "Inhalte der Eltako-Funktelegramme", p. T-13.
EEP_A5_10_06_ELTAKO = SimpleProfileSpecification(
    eep=EEP("A5-10-06", Manufacturer.ELTAKO),
    name="Room operating panel – temperature sensor and temperature set point (Eltako FTR)",
    datafields=[_eltako_tmpsp(), _tmp_inv(), _lrnb()],
    observers=[_CAP_TMPSP, _CAP_TMP],
    entities=[_E_TMPSP, _E_TMP],
)

# Eltako temperature controllers with a night setback (FTAF55ED, FTAF55D, FTAF65D, FTR65HS) send
# the telegram of the FTR family above with data byte 3 in use: the night setback, 0 to 5 K in
# steps of 1 K, given as six codes. The set point has the same scale, 0→255 raw ↦ 0→40°C, also
# where a device can be set beyond 12 to 28°C (the FTAF55ED: 8 to 40°C in steps of 0.5°C).
# The FTAF55ED switches the heating with its contact (1 NO contact); by its manual it confirms
# that by an RPS telegram, 0x70 on and 0x50 off, which this profile reads from the device's ID
# (the manual does not say which ID sends it).
# Learn telegram: 0x40300D87, the same as the FTR family's, so a teach-in by radio gives the FTR
# variant; this variant comes with the product chosen from the device catalog.
# References: Eltako "Inhalte der Eltako-Funktelegramme", p. T-13 ("A5-10-06 plus Data_byte3");
# Eltako, operating instructions FTAF55ED, 30 055 797 - 2.
_NIGHT_SETBACK_OF_CODE: dict[int, int] = {
    0x00: 0,
    0x06: 1,
    0x0C: 2,
    0x13: 3,
    0x19: 4,
    0x1F: 5,
}


def _resolve_night_setback(
    raw: dict[str, int], _scaled: dict[str, ValueWithContext], _config: dict
) -> ValueWithContext | None:
    """Night setback in whole kelvin from its code; none for a code the telegram list does not give."""
    code = raw.get("NSB")
    kelvin = _NIGHT_SETBACK_OF_CODE.get(code) if code is not None else None
    if kelvin is None:
        return None
    return ValueWithContext(name="Night setback", value=kelvin, unit="K")


EEP_A5_10_06_ELTAKO_FTAF = SimpleProfileSpecification(
    eep=EEP("A5-10-06.ELTAKO.FTAF"),
    name="Room operating panel – temperature sensor, temperature set point and night setback (Eltako FTAF, FTR65HS)",
    datafields=[
        EEPDataField(
            id="NSB",
            name="Night setback",
            offset=0,
            size=8,
            range_enum={
                code: f"{kelvin} K" for code, kelvin in _NIGHT_SETBACK_OF_CODE.items()
            },
        ),
        _eltako_tmpsp(),
        _tmp_inv(),
        _lrnb(),
    ],
    observers=[
        _CAP_TMPSP,
        _CAP_TMP,
        pass_through_factory(Observable.NIGHT_SETBACK),
        pass_through_factory(Observable.SWITCH_STATE, entity_id="heating"),
    ],
    entities=[
        _E_TMPSP,
        _E_TMP,
        Entity(
            id=Observable.NIGHT_SETBACK.value,
            observables=frozenset({Observable.NIGHT_SETBACK}),
        ),
        Entity(id="heating", observables=frozenset({Observable.SWITCH_STATE})),
    ],
    semantic_resolvers={Observable.NIGHT_SETBACK: _resolve_night_setback},
    other_rorg_telegrams={
        RORG.RORG_RPS: EEPTelegram(
            name="Confirmation",
            datafields=[
                EEPDataField(
                    id="CONF",
                    name="Confirmation",
                    offset=0,
                    size=8,
                    range_enum={0x70: "Heating on", 0x50: "Heating off"},
                    observable=Observable.SWITCH_STATE,
                    true_values=frozenset({0x70}),
                )
            ],
        )
    },
)

EEP_A5_10_07 = _spec(
    0x07,
    "Room operating panel – temperature sensor and fan speed control",
    [_fan8(), _tmp_inv(), _lrnb()],
    [_CAP_FAN, _CAP_TMP],
    [_E_FAN, _E_TMP],
)

EEP_A5_10_08 = _spec(
    0x08,
    "Room operating panel – temperature sensor, fan speed and occupancy control",
    [_fan8(), _tmp_inv(), _lrnb(), _occ()],
    [_CAP_FAN, _CAP_TMP, _CAP_OCC],
    [_E_FAN, _E_TMP, _E_OCC],
)

EEP_A5_10_09 = _spec(
    0x09,
    "Room operating panel – temperature sensor, fan speed and day/night control",
    [_fan8(), _tmp_inv(), _lrnb(), _slsw()],
    [_CAP_FAN, _CAP_TMP, _CAP_SLSW],
    [_E_FAN, _E_TMP, _E_SLSW],
)

EEP_A5_10_0A = _spec(
    0x0A,
    "Room operating panel – temperature sensor, set point adjust and single input contact",
    [_sp8(8), _tmp_inv(), _lrnb(), _ctst()],
    [_CAP_SP, _CAP_TMP, _CAP_CTST],
    [_E_SP, _E_TMP, _E_CTST],
)

EEP_A5_10_0B = _spec(
    0x0B,
    "Room operating panel – temperature sensor and single input contact",
    [_tmp_inv(), _lrnb(), _ctst()],
    [_CAP_TMP, _CAP_CTST],
    [_E_TMP, _E_CTST],
)

EEP_A5_10_0C = _spec(
    0x0C,
    "Room operating panel – temperature sensor and occupancy control",
    [_tmp_inv(), _lrnb(), _occ()],
    [_CAP_TMP, _CAP_OCC],
    [_E_TMP, _E_OCC],
)

EEP_A5_10_0D = _spec(
    0x0D,
    "Room operating panel – temperature sensor and day/night control",
    [_tmp_inv(), _lrnb(), _slsw()],
    [_CAP_TMP, _CAP_SLSW],
    [_E_TMP, _E_SLSW],
)

# ---------------------------------------------------------------------------
# Types 10–14 — 8-bit temperature forward (0=0°C, 250=40°C) + humidity
# ---------------------------------------------------------------------------

EEP_A5_10_10 = _spec(
    0x10,
    "Room operating panel – temperature and humidity sensor, set point and occupancy control",
    [_sp8(0), _hum(), _tmp_fwd(), _lrnb(), _occ()],
    [_CAP_SP, _CAP_HUM, _CAP_TMP, _CAP_OCC],
    [_E_SP, _E_HUM, _E_TMP, _E_OCC],
)

EEP_A5_10_11 = _spec(
    0x11,
    "Room operating panel – temperature and humidity sensor, set point and day/night control",
    [_sp8(0), _hum(), _tmp_fwd(), _lrnb(), _slsw()],
    [_CAP_SP, _CAP_HUM, _CAP_TMP, _CAP_SLSW],
    [_E_SP, _E_HUM, _E_TMP, _E_SLSW],
)

EEP_A5_10_12 = _spec(
    0x12,
    "Room operating panel – temperature and humidity sensor and set point",
    [_sp8(0), _hum(), _tmp_fwd(), _lrnb()],
    [_CAP_SP, _CAP_HUM, _CAP_TMP],
    [_E_SP, _E_HUM, _E_TMP],
)

EEP_A5_10_13 = _spec(
    0x13,
    "Room operating panel – temperature and humidity sensor, occupancy control",
    [_hum(), _tmp_fwd(), _lrnb(), _occ()],
    [_CAP_HUM, _CAP_TMP, _CAP_OCC],
    [_E_HUM, _E_TMP, _E_OCC],
)

EEP_A5_10_14 = _spec(
    0x14,
    "Room operating panel – temperature and humidity sensor, day/night control",
    [_hum(), _tmp_fwd(), _lrnb(), _slsw()],
    [_CAP_HUM, _CAP_TMP, _CAP_SLSW],
    [_E_HUM, _E_TMP, _E_SLSW],
)

# ---------------------------------------------------------------------------
# Types 15–17 — 10-bit temperature, inverted (1023=−10°C, 0=41.2°C)
# ---------------------------------------------------------------------------

EEP_A5_10_15 = _spec(
    0x15,
    "Room operating panel – 10-bit temperature sensor and 6-bit set point",
    [_sp6(8), _tmp10_inv(), _lrnb()],
    [_CAP_SP, _CAP_TMP],
    [_E_SP, _E_TMP],
)

EEP_A5_10_16 = _spec(
    0x16,
    "Room operating panel – 10-bit temperature sensor, 6-bit set point and occupancy control",
    [_sp6(8), _tmp10_inv(), _lrnb(), _occ()],
    [_CAP_SP, _CAP_TMP, _CAP_OCC],
    [_E_SP, _E_TMP, _E_OCC],
)

EEP_A5_10_17 = _spec(
    0x17,
    "Room operating panel – 10-bit temperature sensor and occupancy control",
    [_tmp10_inv(), _lrnb(), _occ()],
    [_CAP_TMP, _CAP_OCC],
    [_E_TMP, _E_OCC],
)

# ---------------------------------------------------------------------------
# Types 18–1D — 8-bit temperature inverted (250=0°C, 0=40°C) + 3-bit fan
# ---------------------------------------------------------------------------

EEP_A5_10_18 = _spec(
    0x18,
    "Room operating panel – illumination, temperature set point, temperature, fan speed, occupancy",
    [_ill(), _tmpsp_inv250(), _tmp_inv250(), _fan3(25), _lrnb(), _oed(30), _ob(31)],
    [_CAP_ILL, _CAP_TMPSP, _CAP_TMP, _CAP_FAN, _CAP_OCC],
    [_E_ILL, _E_TMPSP, _E_TMP, _E_FAN, _E_OCC],
    _OB_RESOLVER,
)

EEP_A5_10_19 = _spec(
    0x19,
    "Room operating panel – humidity, temperature set point, temperature, fan speed, occupancy",
    [_hum_db3(), _tmpsp_inv250(), _tmp_inv250(), _fan3(25), _lrnb(), _ob(30), _oed(31)],
    [_CAP_HUM, _CAP_TMPSP, _CAP_TMP, _CAP_FAN, _CAP_OCC],
    [_E_HUM, _E_TMPSP, _E_TMP, _E_FAN, _E_OCC],
    _OB_RESOLVER,
)

EEP_A5_10_1A = _spec(
    0x1A,
    "Room operating panel – supply voltage, temperature set point, temperature, fan speed, occupancy",
    [_sv(), _tmpsp_inv250(), _tmp_inv250(), _fan3(25), _lrnb(), _oed(30), _ob(31)],
    [_CAP_VOLT, _CAP_TMPSP, _CAP_TMP, _CAP_FAN, _CAP_OCC],
    [_E_VOLT, _E_TMPSP, _E_TMP, _E_FAN, _E_OCC],
    _SV_RESOLVER | _OB_RESOLVER,
)

EEP_A5_10_1B = _spec(
    0x1B,
    "Room operating panel – supply voltage, illumination, temperature, fan speed, occupancy",
    [_sv(), _ill(offset=8), _tmp_inv250(), _fan3(25), _lrnb(), _oed(30), _ob(31)],
    [_CAP_VOLT, _CAP_ILL, _CAP_TMP, _CAP_FAN, _CAP_OCC],
    [_E_VOLT, _E_ILL, _E_TMP, _E_FAN, _E_OCC],
    _SV_RESOLVER | _OB_RESOLVER,
)

EEP_A5_10_1C = _spec(
    0x1C,
    "Room operating panel – illumination, illumination set point, temperature, fan speed, occupancy",
    [_ill(), _illsp(), _tmp_inv250(), _fan3(25), _lrnb(), _oed(30), _ob(31)],
    [_CAP_ILL, _CAP_TMP, _CAP_FAN, _CAP_OCC],
    [_E_ILL, _E_TMP, _E_FAN, _E_OCC],
    _OB_RESOLVER,
)

EEP_A5_10_1D = _spec(
    0x1D,
    "Room operating panel – humidity, humidity set point, temperature, fan speed, occupancy",
    [_hum_db3(), _humsp(), _tmp_inv250(), _fan3(25), _lrnb(), _oed(30), _ob(31)],
    [_CAP_HUM, _CAP_TMP, _CAP_FAN, _CAP_OCC],
    [_E_HUM, _E_TMP, _E_FAN, _E_OCC],
    _OB_RESOLVER,
)

EEP_A5_10_1E = _spec(
    0x1E,
    "Room operating panel – supply voltage, illumination, temperature, fan speed, occupancy (alias for 1B)",
    [_sv(), _ill(offset=8), _tmp_inv250(), _fan3(25), _lrnb(), _oed(30), _ob(31)],
    [_CAP_VOLT, _CAP_ILL, _CAP_TMP, _CAP_FAN, _CAP_OCC],
    [_E_VOLT, _E_ILL, _E_TMP, _E_FAN, _E_OCC],
    _SV_RESOLVER | _OB_RESOLVER,
)

# ---------------------------------------------------------------------------
# Type 1F — 8-bit fan + set point + temperature inverted + presence flags
# ---------------------------------------------------------------------------

EEP_A5_10_1F = _spec(
    0x1F,
    "Room operating panel – fan speed, set point, temperature, occupancy and unoccupancy",
    [
        _fan8(),
        # the set point and the temperature count only while their flags say present
        _without_observable(_sp8(8)),
        _tmp_inv255(),
        _tmp_f(),
        _sp_f(),
        _fan_f(),
        _lrnb(),
        _unocc(),
        _occ(),
    ],
    [
        _CAP_FAN,
        _CAP_SP,
        _CAP_TMP,
        # two buttons of the same observable: each from its own field
        pass_through_factory(
            Observable.BUTTON_EVENT, entity_id="occupancy_button", field_id="OCC"
        ),
        pass_through_factory(
            Observable.BUTTON_EVENT, entity_id="unoccupancy_button", field_id="UNOCC"
        ),
    ],
    [_E_FAN, _E_SP, _E_TMP, _E_OCC, _E_UNOCC],
    {
        Observable.SETPOINT: _when("SP", "SP_F", 1),
        Observable.TEMPERATURE: _when("TMP", "TMP_F", 1),
    },
)

# ---------------------------------------------------------------------------
# Types 20–21 — set point + temperature (forward) + SPM + battery + activity
# ---------------------------------------------------------------------------

# the set point is the one in effect only in set point mode 0 ("room temperature defined by
# SP"), not in frost protection or automatic control
_SP_IN_USE: dict[Observable, SemanticResolver] = {
    Observable.SETPOINT: _when("SP", "SPM", 0)
}

EEP_A5_10_20 = _spec(
    0x20,
    "Room operating panel – set point, temperature, set point mode, battery, user activity",
    [_without_observable(_sp8(0)), _tmp_fwd(), _spm(), _batt(), _lrnb(), _act()],
    [_CAP_SP, _CAP_TMP, _CAP_BATT],
    [_E_SP, _E_TMP, _E_BATT],
    _SP_IN_USE,
)

EEP_A5_10_21 = _spec(
    0x21,
    "Room operating panel – set point, humidity, temperature, set point mode, battery, user activity",
    [
        _without_observable(_sp8(0)),
        _hum(),
        _tmp_fwd(),
        _spm(),
        _batt(),
        _lrnb(),
        _act(),
    ],
    [_CAP_SP, _CAP_HUM, _CAP_TMP, _CAP_BATT],
    [_E_SP, _E_HUM, _E_TMP, _E_BATT],
    _SP_IN_USE,
)

# ---------------------------------------------------------------------------
# Types 22–23 — set point + humidity + temperature (forward) + 3-bit fan
# ---------------------------------------------------------------------------

EEP_A5_10_22 = _spec(
    0x22,
    "Room operating panel – temperature, set point, humidity, fan speed",
    [_sp8(0), _hum(), _tmp_fwd(), _fan3_2223(24), _lrnb()],
    [_CAP_SP, _CAP_HUM, _CAP_TMP, _CAP_FAN],
    [_E_SP, _E_HUM, _E_TMP, _E_FAN],
)

EEP_A5_10_23 = _spec(
    0x23,
    "Room operating panel – temperature, set point, humidity, fan speed, occupancy",
    [_sp8(0), _hum(), _tmp_fwd(), _fan3_2223(24), _lrnb(), _occ23()],
    [_CAP_SP, _CAP_HUM, _CAP_TMP, _CAP_FAN, _CAP_OCCUPANCY],
    [_E_SP, _E_HUM, _E_TMP, _E_FAN, _E_OCCUPANCY],
)

__all__ = [
    "EEP_A5_10_01",
    "EEP_A5_10_02",
    "EEP_A5_10_03",
    "EEP_A5_10_04",
    "EEP_A5_10_05",
    "EEP_A5_10_06",
    "EEP_A5_10_07",
    "EEP_A5_10_08",
    "EEP_A5_10_09",
    "EEP_A5_10_0A",
    "EEP_A5_10_0B",
    "EEP_A5_10_0C",
    "EEP_A5_10_0D",
    "EEP_A5_10_10",
    "EEP_A5_10_11",
    "EEP_A5_10_12",
    "EEP_A5_10_13",
    "EEP_A5_10_14",
    "EEP_A5_10_15",
    "EEP_A5_10_16",
    "EEP_A5_10_17",
    "EEP_A5_10_18",
    "EEP_A5_10_19",
    "EEP_A5_10_1A",
    "EEP_A5_10_1B",
    "EEP_A5_10_1C",
    "EEP_A5_10_1D",
    "EEP_A5_10_1E",
    "EEP_A5_10_1F",
    "EEP_A5_10_20",
    "EEP_A5_10_21",
    "EEP_A5_10_22",
    "EEP_A5_10_23",
]
