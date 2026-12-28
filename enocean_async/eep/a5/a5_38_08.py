"""A5-38-08: Central command – gateway."""

from dataclasses import replace

from ...protocol.erp1.rorg import RORG
from ...semantics.action import Action
from ...semantics.entity import (
    BoolOption,
    Entity,
    EntityCategory,
    EnumOptions,
    NumberRange,
)
from ...semantics.instructions.central_command import (
    CentralDim,
    CentralDimOff,
    CentralSwitch,
)
from ...semantics.instructions.cover import (
    CoverClose,
    CoverOpen,
    CoverSetPositionAndAngle,
    CoverStop,
)
from ...semantics.observable import Observable
from ...semantics.observers.cover import cover_factory
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..message import EEPMessageType, RawEEPMessage, ValueWithContext
from ..profile import EEPDataField, EEPSpecification, EEPTelegram


def _edim_to_value(scaled_pct: float, config: dict) -> ValueWithContext:
    min_b: float = config.get("min_brightness", 0.0)
    max_b: float = config.get("max_brightness", 100.0)
    span = max_b - min_b
    dim_value = 0.0 if span == 0 else (scaled_pct - min_b) / span * 100.0
    # the device can be dimmed outside min and max by other means (e.g. a wall switch):
    # below min is 0 %, above max is 100 %
    dim_value = min(max(dim_value, 0.0), 100.0)
    return ValueWithContext(name="Dimming value", value=round(dim_value, 1), unit="%")


def _resolve_edim(raw: dict, _scaled: dict, config: dict) -> ValueWithContext | None:
    """EDIMR=0 (absolute): raw 0–255 → 0–100 %; EDIMR=1 (relative): raw 0–100 → 0–100 %."""
    edim = raw.get("EDIM")
    edimr = raw.get("EDIMR")
    if edim is None or edimr is None or (edimr == 1 and edim > 100):
        return None
    scaled_pct = float(edim) if edimr == 1 else edim * 100.0 / 255.0
    return _edim_to_value(scaled_pct, config)


def _resolve_eltako_edim(
    raw: dict, _scaled: dict, config: dict
) -> ValueWithContext | None:
    """Eltako: EDIM is always 0–100 %; EDIMR is repurposed as lock bit, not a range selector."""
    edim = raw.get("EDIM")
    if edim is None or edim > 100:
        return None
    return _edim_to_value(float(edim), config)


def _resolve_switch_state(
    raw: dict, _scaled: dict, _config: dict
) -> ValueWithContext | None:
    """Whether a dimmer is on, from the SW bit of its status; independent of its dimming
    value, which an Eltako dimmer reports also while it is off."""
    sw = raw.get("SW")
    if sw is None:
        return None
    return ValueWithContext(name="Dimmer on/off", value=bool(sw), unit=None)


def _resolve_twilight_daylight(
    raw: dict, _scaled: dict, _config: dict
) -> ValueWithContext | None:
    # the twilight switch is on when it is dark: day is the switch off
    sw = raw.get("SW")
    if sw is None or raw.get("UNL"):
        return None
    return ValueWithContext(name="Day / Night", value=not sw, unit=None)


def _resolve_eltako_dimmer_output(
    raw: dict, _scaled: dict, _config: dict
) -> ValueWithContext | None:
    edim = raw.get("EDIM")
    if edim is None or edim > 100:
        return None
    return ValueWithContext(name="Device brightness", value=float(edim), unit="%")


def _encode_central_switch(instruction: CentralSwitch) -> RawEEPMessage:
    msg = RawEEPMessage(
        sender=None,
        message_type=EEPMessageType(id=1, description="Switching"),
    )
    msg.raw["TIM"] = instruction.time
    msg.raw["LCK"] = int(instruction.lock)
    msg.raw["DEL"] = int(instruction.delay)
    msg.raw["SW"] = int(instruction.switch_on)
    msg.raw["LRNB"] = 1  # data telegram (not teach-in)
    return msg


def _encode_central_dim(instruction: CentralDim, config: dict) -> RawEEPMessage:
    msg = RawEEPMessage(
        sender=None,
        message_type=EEPMessageType(id=2, description="Dimming"),
    )
    # dim_value, min_brightness, and max_brightness are all 0–100 %.
    # Scale dim_value into [min_b, max_b] first; then encode to the wire range:
    #   Relative (EDIMR=1): wire 0–100 (already in %)
    #   Absolute (EDIMR=0): wire 0–255
    #
    # Examples with min_brightness=20, max_brightness=80:
    #   dim=  0 % → scaled= 20 % → absolute EDIM=  51,  relative EDIM= 20
    #   dim= 50 % → scaled= 50 % → absolute EDIM= 128,  relative EDIM= 50
    #   dim=100 % → scaled= 80 % → absolute EDIM= 204,  relative EDIM= 80
    #
    # Examples with defaults (min=0, max=100):
    #   dim=  0 % → scaled=  0 % → absolute EDIM=   0,  relative EDIM=  0
    #   dim= 50 % → scaled= 50 % → absolute EDIM= 128,  relative EDIM= 50
    #   dim=100 % → scaled=100 % → absolute EDIM= 255,  relative EDIM=100
    min_b: float = config.get("min_brightness", 0.0)
    max_b: float = config.get("max_brightness", 100.0)
    scaled_pct = min_b + (max_b - min_b) * instruction.dim_value / 100.0
    use_relative = (
        instruction.use_relative
        if instruction.use_relative is not None
        else config.get("dimming_range", "relative") == "relative"
    )
    if use_relative:
        msg.raw["EDIM"] = max(0, min(100, round(scaled_pct)))
        msg.raw["EDIMR"] = 1
    else:
        msg.raw["EDIM"] = max(0, min(255, round(scaled_pct / 100.0 * 255)))
        msg.raw["EDIMR"] = 0
    ramp = (
        instruction.ramp_time
        if instruction.ramp_time is not None
        else int(config.get("ramp_time", 0))
    )
    msg.raw["RMP"] = ramp
    store = (
        instruction.store
        if instruction.store is not None
        else config.get("store", "no") == "yes"
    )
    msg.raw["STR"] = int(store)
    msg.raw["SW"] = int(instruction.switch_on)
    msg.raw["LRNB"] = 1  # data telegram (not teach-in)
    return msg


def _encode_eltako_central_dim(instruction: CentralDim, config: dict) -> RawEEPMessage:
    # Eltako FUD protocol (ORG=0x07 heritage):
    #   EDIM always 0–100 % (no absolute 0–255 range)
    #   EDIMR = DB0_Bit2 = "lock" flag — always 0 (unlocked)
    #   RMP=0x00 → use device's hardware-configured speed
    #   RMP=0x01–0xFF → software-controlled speed (1=fastest, 255=slowest)
    msg = RawEEPMessage(
        sender=None,
        message_type=EEPMessageType(id=2, description="Dimming"),
    )
    min_b: float = config.get("min_brightness", 0.0)
    max_b: float = config.get("max_brightness", 100.0)
    scaled_pct = (
        0.0
        if instruction.dim_value <= 0
        else min_b + (max_b - min_b) * instruction.dim_value / 100.0
    )
    msg.raw["EDIM"] = max(0, min(100, round(scaled_pct)))
    use_hardware = config.get("ramp_mode", "software") == "hardware"
    ramp = (
        instruction.ramp_time
        if instruction.ramp_time is not None
        else int(config.get("ramp_time", 1))
    )
    # RMP 0 selects the hardware speed: a ramp time of 0 (immediately) is the fastest
    # software speed, 1
    msg.raw["RMP"] = 0x00 if use_hardware else max(1, ramp)
    msg.raw["EDIMR"] = 0  # lock=0 (unlocked)
    msg.raw["STR"] = 0  # not used in Eltako protocol
    msg.raw["SW"] = int(instruction.switch_on)
    msg.raw["LRNB"] = 1
    return msg


def _encode_eltako_dim_off(_instruction: CentralDimOff) -> RawEEPMessage:
    """Encode Eltako dimmer-off: 0x02, 0x00, 0x00, 0x08 (DB2/DB1 are wildcards per spec)."""
    msg = RawEEPMessage(
        sender=None,
        message_type=EEPMessageType(id=2, description="Dimming"),
    )
    msg.raw["EDIM"] = 0
    msg.raw["RMP"] = 0
    msg.raw["EDIMR"] = 0
    msg.raw["STR"] = 0
    msg.raw["SW"] = 0
    msg.raw["LRNB"] = 1
    return msg


def _cover_msg(func_id: int) -> RawEEPMessage:
    msg = RawEEPMessage(
        sender=None,
        message_type=EEPMessageType(id=7, description="Shutters / Blinds"),
    )
    msg.raw["FUNC"] = func_id
    msg.raw["LRNB"] = 1  # data telegram
    # a command to one actuator: it reports its new status (1 is for global central commands)
    msg.raw["SSF"] = 0
    return msg


def _encode_cover_stop(_instruction: CoverStop) -> RawEEPMessage:
    """Encode FUNC=1 (stop)."""
    msg = _cover_msg(1)
    msg.raw["P1"] = 0
    msg.raw["P2"] = 0
    msg.raw["PAF"] = 0
    return msg


def _encode_cover_open(_instruction: CoverOpen) -> RawEEPMessage:
    """Encode FUNC=2 (open fully)."""
    msg = _cover_msg(2)
    msg.raw["P1"] = 0
    msg.raw["P2"] = 0
    msg.raw["PAF"] = 0
    return msg


def _encode_cover_close(_instruction: CoverClose) -> RawEEPMessage:
    """Encode FUNC=3 (close fully)."""
    msg = _cover_msg(3)
    msg.raw["P1"] = 0
    msg.raw["P2"] = 0
    msg.raw["PAF"] = 0
    return msg


def _angle_range(config: dict) -> tuple[float, float] | None:
    """The slat angles (°) at ``Observable.ANGLE`` 0 % and 100 %, from the config entities
    ``start_angle`` and ``end_angle``; ``None`` if they are equal, so that there is no scale."""
    start = float(config.get("start_angle", 0.0))
    end = float(config.get("end_angle", 90.0))
    return None if start == end else (start, end)


def _encode_set_cover_position(
    instruction: CoverSetPositionAndAngle, config: dict
) -> RawEEPMessage:
    """Encode FUNC=4 (drive to position with angle).

    P1 = position in % (0–100) with 0 = open, the other way round than the instruction
    (100 = open). Command 7 has no value to keep the current position, and P1 = 0 would open
    the blind fully, so a missing position raises ValueError.
    P2 = the slat angle, bit 7 the sign, bits 6–0 the angle in 2° steps (−180° to 180°): the
    angle in % is scaled linearly from ``start_angle`` (0 %) to ``end_angle`` (100 %), by
    default 0° to 90°. angle=None → P2=0 (0°): command 7 cannot keep the current angle either.

    Raises:
        ValueError: If the position is missing, or ``start_angle`` and ``end_angle`` are equal.
    """
    if instruction.position is None:
        raise ValueError(
            "A5-38-08 cannot keep the current position: give a position (0–100 %)."
        )
    p2 = 0
    if instruction.angle is not None:
        angle_range = _angle_range(config)
        if angle_range is None:
            raise ValueError(
                "A5-38-08: start_angle and end_angle are equal, so no angle can be set."
            )
        start, end = angle_range
        degrees = start + instruction.angle * (end - start) / 100
        steps = max(-90, min(90, round(degrees / 2)))
        p2 = abs(steps) | (0x80 if steps < 0 else 0)
    msg = _cover_msg(4)
    msg.raw["P1"] = 100 - instruction.position
    msg.raw["P2"] = p2
    msg.raw["PAF"] = 1
    return msg


def _resolve_cover_position(
    raw: dict, _scaled: dict, _config: dict
) -> ValueWithContext | None:
    """Extract position from incoming CMD=7 status (FUNC=0, PAF=1).

    P1 carries the current position as 0–100 % with 0 = open; ``Observable.POSITION`` counts
    the other way round (100 = open). A larger value is no position.
    """
    if raw.get("FUNC") != 0 or raw.get("PAF") != 1:
        return None
    p1 = raw.get("P1")
    if p1 is None or p1 > 100:
        return None
    return ValueWithContext(name="Position", value=float(100 - p1), unit="%")


def _resolve_cover_angle(
    raw: dict, _scaled: dict, config: dict
) -> ValueWithContext | None:
    """Extract angle from incoming CMD=7 status (FUNC=0, PAF=1).

    P2 bit 7 is the sign, bits 6–0 the angle in 2° steps, −180° to 180°. It is scaled linearly
    to 0–100 %, from ``start_angle`` (0 %) to ``end_angle`` (100 %), by default 0° to 90°. An
    angle outside that range, one beyond 180°, or equal ``start_angle`` and ``end_angle`` give
    no value.
    """
    if raw.get("FUNC") != 0 or raw.get("PAF") != 1:
        return None
    p2 = raw.get("P2")
    angle_range = _angle_range(config)
    if p2 is None or (p2 & 0x7F) > 90 or angle_range is None:
        return None
    degrees = (p2 & 0x7F) * 2 * (-1 if p2 & 0x80 else 1)
    start, end = angle_range
    angle_pct = (degrees - start) * 100.0 / (end - start)
    if not 0.0 <= angle_pct <= 100.0:
        return None
    return ValueWithContext(name="Angle", value=round(angle_pct, 1), unit="%")


_LEARN_TELEGRAM_ENTITY = Entity(
    id="learn_telegram",
    actions=frozenset({Action.LEARN_TELEGRAM}),
    category=EntityCategory.CONFIG,
)

_DIMMER_ENTITY = Entity(
    id="light",
    observables=frozenset({Observable.SWITCH_STATE, Observable.OUTPUT_VALUE}),
    actions=frozenset({Action.CENTRAL_DIM, Action.CENTRAL_SWITCH}),
)

_ELTAKO_DIMMER_ENTITY = Entity(
    id="light",
    observables=frozenset({Observable.SWITCH_STATE, Observable.OUTPUT_VALUE}),
    actions=frozenset(
        {
            Action.CENTRAL_DIM,
            Action.CENTRAL_DIM_OFF,
            Action.CENTRAL_SWITCH,
        }
    ),
)

_ELTAKO_DIMMER_OUTPUT = Entity(
    id="dimmer_output",
    observables=frozenset({Observable.DIMMER_OUTPUT}),
    category=EntityCategory.DIAGNOSTIC,
)

_DIM_RANGE_SELECT = Entity(
    id="dimming_range",
    config_spec=EnumOptions(options=("relative", "absolute"), default="relative"),
    category=EntityCategory.CONFIG,
)

_RAMP_MODE_SELECT = Entity(
    id="ramp_mode",
    config_spec=EnumOptions(options=("hardware", "software"), default="software"),
    category=EntityCategory.CONFIG,
)

_MIN_BRIGHTNESS = Entity(
    id="min_brightness",
    config_spec=NumberRange(
        min_value=0.0, max_value=100.0, step=1.0, unit="%", default=0.0
    ),
    category=EntityCategory.CONFIG,
)

_MAX_BRIGHTNESS = Entity(
    id="max_brightness",
    config_spec=NumberRange(
        min_value=0.0, max_value=100.0, step=1.0, unit="%", default=100.0
    ),
    category=EntityCategory.CONFIG,
)

_RAMP_TIME = Entity(
    id="ramp_time",
    config_spec=NumberRange(
        min_value=0.0, max_value=255.0, step=1.0, unit="s", default=0.0
    ),
    category=EntityCategory.CONFIG,
)

# Eltako: RMP=0 means "use device's hardware speed"; 1=fastest, 255=slowest.
_ELTAKO_RAMP_TIME = Entity(
    id="ramp_time",
    config_spec=NumberRange(min_value=1.0, max_value=255.0, step=1.0, default=1.0),
    category=EntityCategory.CONFIG,
)

_STORE = Entity(
    id="store",
    config_spec=BoolOption(),
    category=EntityCategory.CONFIG,
)

# The slat angles at Observable.ANGLE 0 % and 100 %: command 7 carries the angle in degrees,
# −180° to 180°, and the profile leaves the blind's range to the blind. They are the angles of
# the profile, which says only that negative angles lie towards the fully shut position, not
# Home Assistant's tilt_start_angle/tilt_end_angle (slat inclination, 0° = open).
_START_ANGLE = Entity(
    id="start_angle",
    config_spec=NumberRange(
        min_value=-180.0, max_value=180.0, step=2.0, unit="°", default=0.0
    ),
    category=EntityCategory.CONFIG,
)

_END_ANGLE = Entity(
    id="end_angle",
    config_spec=NumberRange(
        min_value=-180.0, max_value=180.0, step=2.0, unit="°", default=90.0
    ),
    category=EntityCategory.CONFIG,
)

_COVER_ENTITY = Entity(
    id="cover",
    observables=frozenset(
        {Observable.POSITION, Observable.ANGLE, Observable.COVER_STATE}
    ),
    actions=frozenset(
        {
            Action.COVER_STOP,
            Action.COVER_OPEN,
            Action.COVER_CLOSE,
            Action.COVER_SET_POSITION_AND_ANGLE,
        }
    ),
)

# Shared LRN bit field (4BS data telegram indicator)
_LRNB = EEPDataField(
    id="LRNB",
    name="LRN Bit",
    offset=28,
    size=1,
    range_enum={0: "Teach-in telegram", 1: "Data telegram"},
)


EEP_A5_38_08 = EEPSpecification(
    eep=EEP("A5-38-08"),
    name="Central command – gateway",
    cmd_size=8,
    cmd_offset=0,
    telegrams={
        1: EEPTelegram(
            name="Switching",
            datafields=[
                EEPDataField(
                    id="CMD",
                    name="Command",
                    offset=0,
                    size=8,
                    range_enum={1: "Switching"},
                ),
                EEPDataField(
                    id="TIM",
                    name="Time",
                    offset=8,
                    size=16,
                    range_min=0,
                    range_max=65535,
                    scale_min_fn=lambda _: 0.0,
                    scale_max_fn=lambda _: 6553.5,
                    unit_fn=lambda _: "s",
                ),
                _LRNB,
                EEPDataField(
                    id="LCK",
                    name="Lock",
                    offset=29,
                    size=1,
                    range_enum={0: "Unlock", 1: "Lock"},
                ),
                EEPDataField(
                    id="DEL",
                    name="Delay or duration",
                    offset=30,
                    size=1,
                    range_enum={0: "Duration", 1: "Delay"},
                ),
                EEPDataField(
                    id="SW",
                    name="Switching command",
                    offset=31,
                    size=1,
                    range_enum={0: "Off", 1: "On"},
                ),
            ],
        ),
        2: EEPTelegram(
            name="Dimming",
            datafields=[
                EEPDataField(
                    id="CMD",
                    name="Command",
                    offset=0,
                    size=8,
                    range_enum={2: "Dimming"},
                ),
                EEPDataField(
                    id="EDIM",
                    name="Dimming value",
                    offset=8,
                    size=8,
                    range_min=0,
                    range_max=255,
                    # actual scaling done by semantic resolver
                    scale_min_fn=lambda _: 0.0,
                ),
                EEPDataField(
                    id="RMP",
                    name="Ramping time",
                    offset=16,
                    size=8,
                    scale_min_fn=lambda _: 0.0,
                    scale_max_fn=lambda _: 255.0,
                    unit_fn=lambda _: "s",
                ),
                _LRNB,
                EEPDataField(
                    id="EDIMR",
                    name="Dimming range",
                    offset=29,
                    size=1,
                    range_enum={
                        0: "Absolute",
                        1: "Relative",
                    },
                ),
                EEPDataField(
                    id="STR",
                    name="Store final value",
                    offset=30,
                    size=1,
                    range_enum={
                        0: "No",
                        1: "Yes",
                    },
                ),
                EEPDataField(
                    id="SW",
                    name="Switching command",
                    offset=31,
                    size=1,
                    range_enum={
                        0: "Off",
                        1: "On",
                    },
                ),
            ],
        ),
        3: EEPTelegram(
            name="Setpoint shift",
            datafields=[
                EEPDataField(
                    id="CMD",
                    name="Command",
                    offset=0,
                    size=8,
                    range_enum={3: "Setpoint shift"},
                ),
                EEPDataField(
                    id="SP",
                    name="Setpoint shift",
                    offset=16,
                    size=8,
                    range_min=0,
                    range_max=255,
                    scale_min_fn=lambda _: -12.7,
                    scale_max_fn=lambda _: 12.8,
                    unit_fn=lambda _: "K",
                ),
                _LRNB,
            ],
        ),
        4: EEPTelegram(
            name="Basic setpoint",
            datafields=[
                EEPDataField(
                    id="CMD",
                    name="Command",
                    offset=0,
                    size=8,
                    range_enum={4: "Basic setpoint"},
                ),
                EEPDataField(
                    id="BSP",
                    name="Basic setpoint",
                    offset=16,
                    size=8,
                    range_min=0,
                    range_max=255,
                    scale_min_fn=lambda _: 0.0,
                    scale_max_fn=lambda _: 51.2,
                    unit_fn=lambda _: "°C",
                ),
                _LRNB,
            ],
        ),
        5: EEPTelegram(
            name="Control variable",
            datafields=[
                EEPDataField(
                    id="CMD",
                    name="Command",
                    offset=0,
                    size=8,
                    range_enum={5: "Control variable"},
                ),
                EEPDataField(
                    id="CVOV",
                    name="Control variable override",
                    offset=16,
                    size=8,
                    range_min=0,
                    range_max=255,
                    scale_min_fn=lambda _: 0.0,
                    scale_max_fn=lambda _: 100.0,
                    unit_fn=lambda _: "%",
                ),
                EEPDataField(
                    id="CM",
                    name="Controller mode",
                    offset=25,
                    size=2,
                    range_enum={
                        0: "Automatic",
                        1: "Heating",
                        2: "Cooling",
                        3: "Off",
                    },
                ),
                EEPDataField(
                    id="CS",
                    name="Controller state",
                    offset=27,
                    size=1,
                    range_enum={0: "Automatic", 1: "Override"},
                ),
                _LRNB,
                EEPDataField(
                    id="ENHO",
                    name="Energy hold off",
                    offset=29,
                    size=1,
                    range_enum={0: "Normal", 1: "Energy holdoff / Dew point"},
                ),
                EEPDataField(
                    id="RMOCC",
                    name="Room occupancy",
                    offset=30,
                    size=2,
                    range_enum={0: "Occupied", 1: "Unoccupied", 2: "Standby"},
                ),
            ],
        ),
        6: EEPTelegram(
            name="Fan stage",
            datafields=[
                EEPDataField(
                    id="CMD",
                    name="Command",
                    offset=0,
                    size=8,
                    range_enum={6: "Fan stage"},
                ),
                EEPDataField(
                    id="FO",
                    name="Fan stage override",
                    offset=16,
                    size=8,
                    range_enum={
                        0: "Stage 0",
                        1: "Stage 1",
                        2: "Stage 2",
                        3: "Stage 3",
                        255: "Auto",
                    },
                ),
                _LRNB,
            ],
        ),
        7: EEPTelegram(
            name="Shutters / Blinds",
            datafields=[
                EEPDataField(
                    id="CMD",
                    name="Command",
                    offset=0,
                    size=8,
                    range_enum={7: "Shutters / Blinds"},
                ),
                # P1/P2 depend on FUNC; position and angle come from _resolve_cover_position/_angle
                EEPDataField(
                    id="P1",
                    name="Parameter 1",
                    offset=8,
                    size=8,
                    range_min=0,
                    range_max=255,
                ),
                EEPDataField(
                    id="P2",
                    name="Parameter 2",
                    offset=16,
                    size=8,
                    range_min=0,
                    range_max=255,
                ),
                EEPDataField(
                    id="FUNC",
                    name="Function",
                    offset=24,
                    size=4,
                    range_enum={
                        0: "Status request",
                        1: "Stop",
                        2: "Open",
                        3: "Close",
                        4: "Drive to position",
                        5: "Open for time",
                        6: "Close for time",
                        7: "Set runtime parameters",
                        8: "Set angle configuration",
                        9: "Set min/max values",
                        10: "Set slat angles",
                        11: "Set position logic",
                    },
                ),
                _LRNB,
                EEPDataField(
                    id="SSF",
                    name="Send status flag",
                    offset=29,
                    size=1,
                    range_enum={0: "Send new status", 1: "Send no status"},
                ),
                EEPDataField(
                    id="PAF",
                    name="Position and angle availability flag",
                    offset=30,
                    size=1,
                    range_enum={0: "Not available", 1: "Available"},
                ),
                EEPDataField(
                    id="SMF",
                    name="Service mode flag",
                    offset=31,
                    size=1,
                    range_enum={0: "Normal", 1: "Service mode"},
                ),
            ],
        ),
    },
    entities=[
        _DIMMER_ENTITY,
        _COVER_ENTITY,
        _START_ANGLE,
        _END_ANGLE,
        _DIM_RANGE_SELECT,
        _MIN_BRIGHTNESS,
        _MAX_BRIGHTNESS,
        _RAMP_TIME,
        _STORE,
    ],
    observers=[
        pass_through_factory(
            Observable.OUTPUT_VALUE, Observable.SWITCH_STATE, entity_id="light"
        ),
        cover_factory(message_type_id=7),
    ],
    semantic_resolvers={
        Observable.OUTPUT_VALUE: _resolve_edim,
        Observable.SWITCH_STATE: _resolve_switch_state,
        Observable.POSITION: _resolve_cover_position,
        Observable.ANGLE: _resolve_cover_angle,
    },
    encoders={
        Action.CENTRAL_SWITCH: lambda a, _: _encode_central_switch(a),
        Action.CENTRAL_DIM: _encode_central_dim,
        Action.COVER_STOP: lambda a, _: _encode_cover_stop(a),
        Action.COVER_OPEN: lambda a, _: _encode_cover_open(a),
        Action.COVER_CLOSE: lambda a, _: _encode_cover_close(a),
        Action.COVER_SET_POSITION_AND_ANGLE: _encode_set_cover_position,
    },
    uses_addressed_sending=False,
)


# Eltako telegram list: about 300 to 400 ms after switching on or off, an Eltako switching
# actuator or dimmer sends an RPS telegram from its own ID, 0x70 for on and 0x50 for off; for the
# relays the list adds that a release (0x00) is never sent. A dimmer also sends its 4BS status
# about 1 s after reaching its dimming value.
def _confirmation(on: str, off: str) -> EEPTelegram:
    return EEPTelegram(
        name="Confirmation",
        datafields=[
            EEPDataField(
                id="CONF",
                name="Confirmation",
                offset=0,
                size=8,
                range_enum={0x70: on, 0x50: off},
                observable=Observable.SWITCH_STATE,
                true_values=frozenset({0x70}),
            )
        ],
    )


EEP_A5_38_08_ELTAKO = EEPSpecification(
    eep=EEP("A5-38-08.ELTAKO"),
    name="Dimmer (Eltako FUD and others)",
    cmd_size=EEP_A5_38_08.cmd_size,
    cmd_offset=EEP_A5_38_08.cmd_offset,
    telegrams=EEP_A5_38_08.telegrams,
    entities=[
        _ELTAKO_DIMMER_ENTITY,
        _RAMP_MODE_SELECT,
        _MIN_BRIGHTNESS,
        _MAX_BRIGHTNESS,
        _ELTAKO_RAMP_TIME,
        _LEARN_TELEGRAM_ENTITY,
        _ELTAKO_DIMMER_OUTPUT,
    ],
    # a dimmer: not the cover observer and resolvers of the generic profile, which would
    # report a cover the dimmer does not have for a telegram with command 7
    observers=[
        pass_through_factory(
            Observable.OUTPUT_VALUE, Observable.SWITCH_STATE, entity_id="light"
        ),
        pass_through_factory(Observable.DIMMER_OUTPUT, entity_id="dimmer_output"),
    ],
    semantic_resolvers={
        Observable.OUTPUT_VALUE: _resolve_eltako_edim,
        Observable.SWITCH_STATE: _resolve_switch_state,
        Observable.DIMMER_OUTPUT: _resolve_eltako_dimmer_output,
    },
    # a dimmer: no blinds commands (command 7) of the generic profile
    encoders={
        Action.CENTRAL_SWITCH: EEP_A5_38_08.encoders[Action.CENTRAL_SWITCH],
        Action.CENTRAL_DIM: _encode_eltako_central_dim,
        Action.CENTRAL_DIM_OFF: lambda a, _: _encode_eltako_dim_off(a),
    },
    uses_addressed_sending=False,
    learn_telegram_payload=bytes([0xE0, 0x40, 0x0D, 0x80]),
    acknowledges_teach_in=True,
    other_rorg_telegrams={RORG.RORG_RPS: _confirmation("Dimmer on", "Dimmer off")},
)

# Eltako FSUD (socket universal dimmer): the Eltako telegram list gives it the dimmers' command
# and confirmations, but its own learn telegram, 02 00 00 00 instead of E0 40 0D 80. Whether it
# acknowledges a teach-in as the other dimmers do is not known.
EEP_A5_38_08_ELTAKO_FSUD = replace(
    EEP_A5_38_08_ELTAKO,
    eep=EEP("A5-38-08.ELTAKO.FSUD"),
    name="Dimmer (Eltako FSUD)",
    learn_telegram_payload=bytes([0x02, 0x00, 0x00, 0x00]),
    acknowledges_teach_in=False,
)

_ELTAKO_SWITCH = Entity(
    id="switch",
    observables=frozenset({Observable.SWITCH_STATE}),
    actions=frozenset({Action.CENTRAL_SWITCH}),
)

# Eltako switching actuators with a relay (FSR61, FLC61NP, FL62, FR62): the Eltako telegram list
# gives them the switching command of A5-38-08 (DB0.2 lock, DB0.0 on/off) and the learn telegram
# of the dimmers. They send the RPS confirmation only.
EEP_A5_38_08_ELTAKO_FSR = EEPSpecification(
    eep=EEP("A5-38-08.ELTAKO.FSR"),
    name="Switching relay (Eltako FSR61 and others)",
    cmd_size=EEP_A5_38_08.cmd_size,
    cmd_offset=EEP_A5_38_08.cmd_offset,
    telegrams={1: EEP_A5_38_08.telegrams[1]},
    entities=[_ELTAKO_SWITCH, _LEARN_TELEGRAM_ENTITY],
    observers=[pass_through_factory(Observable.SWITCH_STATE, entity_id="switch")],
    encoders={
        Action.CENTRAL_SWITCH: lambda a, _: _encode_central_switch(a),
    },
    uses_addressed_sending=False,
    learn_telegram_payload=bytes([0xE0, 0x40, 0x0D, 0x80]),
    acknowledges_teach_in=True,
    other_rorg_telegrams={RORG.RORG_RPS: _confirmation("Relay on", "Relay off")},
)


# Eltako FHD60SB, twilight switch: it sends the switching command of A5-38-08 (DB3 0x01, DB0
# 0x09 on, 0x08 off), on when it is dark, and DB0 0x28 to unlock, which is not a switching
# state and is not reported; learn telegram E0 40 0D 80 (Eltako telegram list, page T-11). It
# sends this from a sender ID of its own, at the same time as its brightness (A5-06-01) from
# another (captured from a device on 2026-12-07; 0x28 was not in the capture). The switch
# tells dark from bright against the device's threshold, so it is reported as daylight.
EEP_A5_38_08_ELTAKO_TF = EEPSpecification(
    eep=EEP("A5-38-08.ELTAKO.TF"),
    name="Twilight switch (Eltako FHD60SB)",
    cmd_size=EEP_A5_38_08.cmd_size,
    cmd_offset=EEP_A5_38_08.cmd_offset,
    telegrams={
        1: replace(
            EEP_A5_38_08.telegrams[1],
            datafields=[
                *EEP_A5_38_08.telegrams[1].datafields,
                EEPDataField(
                    id="UNL",
                    name="Unlock",
                    offset=26,
                    size=1,
                    range_enum={0: "-", 1: "Unlock"},
                ),
            ],
        )
    },
    entities=[Entity(id="daylight", observables=frozenset({Observable.DAYLIGHT}))],
    observers=[pass_through_factory(Observable.DAYLIGHT)],
    semantic_resolvers={Observable.DAYLIGHT: _resolve_twilight_daylight},
)
