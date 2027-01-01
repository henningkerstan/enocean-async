"""Stable semantic observable constants shared across observers and EEP definitions."""

from enum import Enum

from .value_kind import ValueKind

_S = ValueKind.SCALAR
_B = ValueKind.BINARY
_E = ValueKind.ENUM


class Observable(str, Enum):
    """Stable names for observable quantities exposed by devices.

    Each member has four intrinsic properties:
    - ``value`` — the semantic id (e.g. ``"temperature"``); as the member is also a ``str``, it
      equals the member itself and is used as dict key and in comparisons. (``name`` is the
      member's Python name, e.g. ``"TEMPERATURE"``, as for any ``Enum``.)
    - ``unit`` — the physical unit for that quantity (``None`` for dimensionless
      or categorical values). Units are domain-conventional (IoT / building automation domain),
      not necessarily SI base units (e.g. °C rather than K, Wh rather than J).
    - ``kind`` — the nature of the value: ``SCALAR`` (numeric), ``BINARY`` (two-state), or
      ``ENUM`` (a named set).
    - ``possible_values`` — for ``ENUM``-kind observables, the exhaustive list of
      string values the observable can take; ``None`` for SCALAR/BINARY observables.

    The docstring of each member says what it means: for a ``BINARY`` one what ``True`` means,
    for an ``ENUM`` one what its values mean, and where it matters the reference point or the
    state class a sensor of it needs.
    """

    kind: ValueKind
    """Whether the observable is a numeric (``SCALAR``), two-state (``BINARY``), or named-set (``ENUM``) quantity."""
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
    """Air or room temperature."""
    HUMIDITY = ("humidity", "%", _S)
    """Relative humidity."""
    CO2 = ("co2", "ppm", _S)
    """Measured CO2 concentration."""
    VOC_CO2_EQUIVALENT = ("voc_co2_equivalent", "ppm", _S)
    """VOC as an estimated CO2 equivalent: neither a CO2 measurement nor a VOC concentration."""
    TVOC = ("tvoc", "ppb", _S)
    """Total volatile organic compounds."""
    TVOC_MASS = ("tvoc_mass", "μg/m³", _S)
    """Total volatile organic compounds, by mass."""
    VOC_INDEX = ("voc_index", None, _S)
    """An index of the VOC level, without unit."""
    ILLUMINATION = ("illumination", "lx", _S)
    """Illuminance (Home Assistant's device class ``illuminance``)."""
    DAYLIGHT = ("daylight", None, _B)
    """True = daylight, as a device judges it from its light sensor (Home Assistant's device
    class ``light``: on)."""
    ATMOSPHERIC_PRESSURE = ("atmospheric_pressure", "hPa", _S)
    """Air pressure."""
    PRECIPITATION = ("precipitation", "mm", _S)
    """Accumulated since the device started; a sensor of state class ``total_increasing``."""
    ACCELERATION = ("acceleration", "g", _S)
    """Acceleration along one axis."""
    MOTION = ("motion", None, _B)
    """True = motion detected."""
    VOLTAGE = ("voltage", "V", _S)
    """Electric voltage, e.g. of the supply, a battery or an energy storage."""
    WIND_SPEED = ("wind_speed", "m/s", _S)
    """Wind speed."""
    WIND_DIRECTION = ("wind_direction", "°", _S)
    """Where the wind comes from, 0 = north, clockwise; a sensor of state class ``measurement_angle``."""

    # Cover / blind control
    POSITION = ("position", "%", _S)
    """Position of a cover in whole percent, 0 = closed, 100 = fully open, as Home Assistant counts (the profiles
    count the other way round, and the profiles convert)."""
    ANGLE = ("angle", "%", _S)
    """Slat angle of a cover in whole percent, 0 to 100, as the device counts it: the profiles do not say which
    end is open."""
    COVER_STATE = (
        "cover_state",
        None,
        _E,
        ["open", "opening", "closed", "closing", "stopped"],
    )
    """State of a cover: at an end position (open, closed), moving (opening, closing) or stopped in between."""

    # Window handle
    WINDOW_STATE = ("window_state", None, _E, ["open", "tilted", "closed"])
    """Position of a window handle."""

    # Switch / dimmer actuator
    SWITCH_STATE = ("switch_state", None, _B)
    """True = on."""
    OUTPUT_VALUE = ("output_value", "%", _S)
    """Output of an actuator, e.g. the brightness of a dimmer, 0 = off, 100 = full."""
    DIMMER_OUTPUT = ("dimmer_output", "%", _S)
    """The brightness an Eltako dimmer reports of itself, 0 to 100 %."""
    ERROR_LEVEL = ("error_level", None, _B)
    """True = hardware warning or failure."""
    PILOT_WIRE_MODE = (
        "pilot_wire_mode",
        None,
        _E,
        ["off", "comfort", "eco", "anti_freeze", "comfort_1", "comfort_2"],
    )
    """Pilot wire mode of an electric heater (French "fil pilote"): off, comfort, eco,
    anti_freeze (frost protection), and comfort_1 and comfort_2 (comfort lowered by 1 K and
    2 K)."""

    # Button / occupancy / contact
    BUTTON_EVENT = (
        "button_event",
        None,
        _E,
        [
            "press_start",
            "single_press",
            "multi_press",
            "long_press_start",
            "long_press_end",
        ],
    )
    """What happens at a button, named as Home Assistant's standard event types for buttons:
    press_start = it goes down; single_press = a short press, which a rocker reports when it is
    let go before it counts as held; multi_press = two short presses; long_press_start = a long
    press begins; long_press_end = a long press ends. Letting go after a short press is no event
    of its own.

    Not every button reports all of them: a rocker infers short and long presses from the time between
    its press and release telegrams, a push button like D2-03-0A classifies the press itself,
    and an occupancy button only reports press_start."""
    CONTACT_STATE = ("contact_state", None, _B)
    """True = open."""
    OCCUPANCY = ("occupancy", None, _B)
    """True = occupied."""
    KEY_CARD_INSERTED = ("key_card_inserted", None, _B)
    """True = card inserted."""
    UNLOCKED = ("unlocked", None, _B)
    """True = unlocked (Home Assistant's device class ``lock``: on)."""

    # Detectors
    WATER_DETECTED = ("water_detected", None, _B)
    """True = water or leakage detected."""
    SMOKE_DETECTED = ("smoke_detected", None, _B)
    """True = smoke detected."""
    VIBRATION = ("vibration", None, _B)
    """True = vibration detected."""
    RAIN = ("rain", None, _B)
    """True = rain."""
    TAMPER_DETECTED = ("tamper_detected", None, _B)
    """True = tampering detected, e.g. an attempt to break in at a window."""
    ALARM_ARMED = ("alarm_armed", None, _B)
    """True = alarm readiness switched on."""

    # Service life of the device
    REMAINING_LIFETIME = ("remaining_lifetime", "m", _S)
    """Months until the device reaches the end of its service life and is to be replaced ("m" is
    Home Assistant's unit for months). A sensor without device class, as ``duration`` takes no
    months, and without state class."""

    # Power supply of the device
    BATTERY_LOW = ("battery_low", None, _B)
    """True = battery low, or a battery change needed."""
    BATTERY_LEVEL = ("battery_level", "%", _S)
    """Remaining charge of the battery, as a profile reports it."""
    ENERGY_LEVEL = ("energy_level", "%", _S)
    """Energy level as a device reports it in SIGNAL telegrams, whatever its EEP; 0 = its last
    message before a power loss."""
    BACKUP_BATTERY_LEVEL = ("backup_battery_level", "%", _S)
    """Charge of the backup battery, as a device reports it in SIGNAL telegrams."""
    HARVESTER_ENERGY = (
        "harvester_energy",
        None,
        _E,
        ["very_good", "good", "average", "bad", "very_bad"],
    )
    """What the energy harvester delivers at the device's place, from SIGNAL telegrams."""

    # Room operating panel controls
    FAN_SPEED = ("fan_speed", "%", _S)
    """Speed of a fan, 0 to 100 %."""
    FAN_STAGE = (
        "fan_stage",
        None,
        _E,
        ["auto", "off", "0", "1", "2", "3", "4", "5"],
    )
    """A step of a fan speed switch, not a speed."""
    DAY_NIGHT = ("day_night", None, _B)
    """Position of a day/night switch on a panel, a mode the user chooses, not daylight; True =
    day."""
    SETPOINT = ("setpoint", "%", _S)
    """Position of a set point dial, 0 = its minimum, 100 = its maximum; what it sets is up to
    the controller (e.g. a shift of ±3 K). A sensor of state class ``measurement``."""
    TEMPERATURE_SETPOINT = ("temperature_setpoint", "°C", _S)
    """A set point given as a temperature."""
    NIGHT_SETBACK = ("night_setback", "K", _S)
    """Lowering of the set point at night."""

    # HVAC controller and actuator
    HVAC_MODE = ("hvac_mode", None, _E, ["off", "heat", "cool"])
    """Mode of a heating/cooling controller, named as Home Assistant's ``HVACMode``; the mode it
    is in, not whether it heats or cools at the moment."""
    OCCUPANCY_MODE = (
        "occupancy_mode",
        None,
        _E,
        ["occupied", "unoccupied", "standby", "frost_protection"],
    )
    """What a room controller controls for, which selects its set point; not a detected presence
    (see ``OCCUPANCY``)."""
    VALVE_POSITION = ("valve_position", "%", _S)
    """Position of a valve, 0 = closed, 100 = fully open."""

    # Metering
    ENERGY = ("energy", "Wh", _S)
    """Energy as a meter counts it; a sensor of state class ``total_increasing``."""
    POWER = ("power", "W", _S)
    """Electric power."""
    GAS_VOLUME = ("gas_volume", "m³", _S)
    """Gas volume as a meter counts it; a sensor of state class ``total_increasing``."""
    GAS_FLOW = ("gas_flow", "L/s", _S)
    """Current gas flow."""
    WATER_VOLUME = ("water_volume", "m³", _S)
    """Water volume as a meter counts it; a sensor of state class ``total_increasing``."""
    WATER_FLOW = ("water_flow", "L/s", _S)
    """Current water flow."""
    COUNTER = ("counter", None, _S)
    """Reading of a counter of unspecified kind (e.g. of pulses), a count without unit; a
    sensor of state class ``total_increasing``."""
    COUNTER_RATE = ("counter_rate", "1/s", _S)
    """Current rate of a counter of unspecified kind, in counts per second; a sensor of state
    class ``measurement``."""

    # Metadata
    RSSI = ("rssi", "dBm", _S)
    """Signal strength of the last telegram received from the device."""
    LAST_SEEN = ("last_seen", None, _S)
    """When the last telegram of the device was received, as a Unix timestamp."""
    TELEGRAM_COUNT = ("telegram_count", None, _S)
    """Number of telegrams received from the device since it was added to the gateway."""

    # Gateway
    TELEGRAMS_RECEIVED = ("telegrams_received", None, _S)
    """Number of telegrams the gateway received."""
    TELEGRAMS_SENT = ("telegrams_sent", None, _S)
    """Number of telegrams the gateway sent."""
    CONNECTION_STATUS = (
        "connection_status",
        None,
        _E,
        ["connected", "disconnected", "reconnecting"],
    )
    """Connection of the gateway to its module."""
    LEARNING_ACTIVE = ("learning_active", None, _B)
    """True = the gateway is in learning mode (teach-in)."""
    LEARNING_REMAINING = ("learning_remaining", "s", _S)
    """Seconds until learning mode ends."""
