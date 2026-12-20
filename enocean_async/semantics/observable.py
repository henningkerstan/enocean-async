"""Stable semantic observable constants shared across capabilities and EEP definitions."""

from enum import Enum

from .value_kind import ValueKind

_S = ValueKind.SCALAR
_B = ValueKind.BINARY
_E = ValueKind.ENUM


class Observable(str, Enum):
    """Stable names for observable quantities exposed by devices.

    Each member has four intrinsic properties:
    - ``name`` - its string value (the semantic id, e.g. "temperature") — used as dict key and in comparisons.
    - ``unit`` — the physical unit for that quantity (``None`` for dimensionless
      or categorical values). Units are domain-conventional (IoT / building automation domain),
      not necessarily SI base units (e.g. °C rather than K, Wh rather than J).
    - ``kind`` — the nature of the value: ``SCALAR`` (continuous numeric), ``BINARY``
      (two-state), or ``ENUM`` (multi-value named set).
    - ``possible_values`` — for ``ENUM``-kind observables, the exhaustive list of
      string values the observable can take; ``None`` for SCALAR/BINARY observables.
    """

    name: str
    """The semantic identifier of the observable (e.g. ``"temperature"``). Doubles as the enum value."""
    kind: ValueKind
    """Whether the observable is a continuous numeric (``SCALAR``), two-state (``BINARY``), or named-set (``ENUM``) quantity."""
    unit: str | None
    """Physical unit of the quantity (e.g. ``"°C"``, ``"W"``), or ``None`` for dimensionless / categorical values."""
    possible_values: list[str] | None
    """Exhaustive list of string values for ``ENUM``-kind observables; ``None`` for ``SCALAR`` / ``BINARY``."""

    def __new__(
        cls,
        name: str,
        unit: str | None = None,
        kind: ValueKind = ValueKind.SCALAR,
        possible_values: list[str] | None = None,
    ) -> "Observable":
        obj = str.__new__(cls, name)
        obj._value_ = name
        obj.unit = unit
        obj.kind = kind
        obj.possible_values = possible_values
        return obj

    # Sensor values
    TEMPERATURE = ("temperature", "°C", _S)
    HUMIDITY = ("humidity", "%", _S)
    CO2 = ("co2", "ppm", _S)
    # VOC as an estimated CO2 equivalent: neither a CO2 measurement nor a VOC concentration
    VOC_CO2_EQUIVALENT = ("voc_co2_equivalent", "ppm", _S)
    TVOC = ("tvoc", "ppb", _S)  # total volatile organic compounds
    TVOC_MASS = ("tvoc_mass", "µg/m³", _S)  # total volatile organic compounds by mass
    VOC_INDEX = ("voc_index", None, _S)  # an index of the VOC level, without unit
    ILLUMINATION = ("illumination", "lx", _S)
    ATMOSPHERIC_PRESSURE = ("atmospheric_pressure", "hPa", _S)
    # accumulated since the device started; a sensor of state class total_increasing
    PRECIPITATION = ("precipitation", "mm", _S)
    # along one axis; the entity names the axis (e.g. acceleration_x)
    ACCELERATION = ("acceleration", "g", _S)
    ACCELERATION_STATUS = (
        "acceleration_status",
        None,
        _E,
        ["periodic_update", "threshold_1", "threshold_2"],
    )
    MOTION = ("motion", None, _B)
    VOLTAGE = ("voltage", "V", _S)
    WIND_SPEED = ("wind_speed", "m/s", _S)
    WIND_DIRECTION = ("wind_direction", "°", _S)  # where the wind comes from, 0 = north

    # Cover / blind control
    POSITION = ("position", "%", _S)
    ANGLE = ("angle", "%", _S)
    COVER_STATE = (
        "cover_state",
        None,
        _E,
        ["open", "opening", "closed", "closing", "stopped"],
    )

    # Window handle
    WINDOW_STATE = ("window_state", None, _E, ["open", "tilted", "closed"])

    # Switch / dimmer actuator
    SWITCH_STATE = ("switch_state", None, _B)
    OUTPUT_VALUE = ("output_value", "%", _S)
    DIMMER_OUTPUT = ("dimmer_output", "%", _S)
    ERROR_LEVEL = ("error_level", None, _B)  # True = hardware warning or failure
    PILOT_WIRE_MODE = (
        "pilot_wire_mode",
        None,
        _E,
        ["Off", "Comfort", "Eco", "Anti-freeze", "Comfort-1", "Comfort-2"],
    )

    # Button / occupancy / contact
    # what happens at a button: pressed = it goes down; clicked = a short press, which a
    # rocker reports when it is let go before it counts as held; double_clicked = two short
    # presses; held = a long press begins; released = a long press ends. Each button entity
    # lists the values it reports in Entity.possible_enum_values: a rocker infers clicked and held
    # from the time between its press and release telegrams, a push button like D2-03-0A
    # classifies the press itself, and an occupancy button only reports pressed.
    BUTTON_EVENT = (
        "button_event",
        None,
        _E,
        ["pressed", "clicked", "double_clicked", "held", "released"],
    )
    CONTACT_STATE = ("contact_state", None, _B)  # True = open
    DAY_NIGHT = ("day_night", None, _B)  # True = day
    OCCUPANCY = ("occupancy", None, _B)  # True = occupied
    KEY_CARD_INSERTED = ("key_card_inserted", None, _B)  # True = card inserted
    UNLOCKED = ("unlocked", None, _B)  # True = unlocked (Home Assistant's lock: on)

    # Detectors
    WATER_DETECTED = ("water_detected", None, _B)  # True = water / leakage
    SMOKE_DETECTED = ("smoke_detected", None, _B)  # True = smoke
    VIBRATION = ("vibration", None, _B)  # True = vibration detected
    RAIN = ("rain", None, _B)  # True = rain
    ALARM_ARMED = ("alarm_armed", None, _B)  # True = alarm readiness switched on

    # Power supply of the device
    BATTERY_LOW = ("battery_low", None, _B)  # True = battery low
    # remaining charge, as a profile reports it
    BATTERY_LEVEL = ("battery_level", "%", _S)
    # ... as a device reports it in SIGNAL telegrams, whatever its EEP
    ENERGY_LEVEL = ("energy_level", "%", _S)  # 0 = last message before power loss
    BACKUP_BATTERY_LEVEL = ("backup_battery_level", "%", _S)
    HARVESTER_ENERGY = (
        "harvester_energy",
        None,
        _E,
        ["very_good", "good", "average", "bad", "very_bad"],
    )  # what the energy harvester delivers at its place

    # Room operating panel controls
    FAN_SPEED = ("fan_speed", "%", _S)
    FAN_STAGE = (
        "fan_stage",
        None,
        _E,
        ["auto", "off", "0", "1", "2", "3", "4", "5"],
    )  # a step of a fan speed switch, not a speed
    # position of a set point dial, 0 = its minimum, 100 = its maximum; what it sets is up to
    # the controller (e.g. a shift of ±3 K); a sensor of state class measurement
    SETPOINT = ("setpoint", "%", _S)
    TEMPERATURE_SETPOINT = ("temperature_setpoint", "°C", _S)
    NIGHT_SETBACK = ("night_setback", "K", _S)  # lowering of the set point at night

    # HVAC actuator
    VALVE_POSITION = ("valve_position", "%", _S)

    # Metering
    ENERGY = ("energy", "Wh", _S)
    POWER = ("power", "W", _S)
    GAS_VOLUME = ("gas_volume", "m³", _S)
    GAS_FLOW = ("gas_flow", "l/s", _S)
    WATER_VOLUME = ("water_volume", "m³", _S)
    WATER_FLOW = ("water_flow", "l/s", _S)
    COUNTER = ("counter", None, _S)
    COUNTER_RATE = ("counter_rate", None, _S)

    # Metadata
    RSSI = ("rssi", "dBm", _S)
    LAST_SEEN = ("last_seen", None, _S)
    TELEGRAM_COUNT = ("telegram_count", None, _S)

    # Gateway
    TELEGRAMS_RECEIVED = ("telegrams_received", None, _S)
    TELEGRAMS_SENT = ("telegrams_sent", None, _S)
    CONNECTION_STATUS = (
        "connection_status",
        None,
        _E,
        ["connected", "disconnected", "reconnecting"],
    )
    LEARNING_ACTIVE = ("learning_active", None, _B)
    LEARNING_REMAINING = ("learning_remaining", "s", _S)
