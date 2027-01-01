"""Entity model: physical sub-units of a device and their functional type classification."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import Self

from .action import Action
from .observable import Observable
from .value_kind import ValueKind


class EntityCategory(StrEnum):
    """Entity categorization for UI/UX purposes. Does not affect semantics or EEP code generation."""

    DEFAULT = "default"
    """Default — main device entities (light, cover, fan, switch, sensor)."""

    CONFIG = "config"
    """Setup-time configuration; shown under device settings (dimming mode, brightness limits)."""

    DIAGNOSTIC = "diagnostic"
    """Infrastructure / diagnostic info; shown under device diagnostics (rssi, last_seen)."""


class EntityType(StrEnum):
    """The physical/functional type of a device entity.

    Describes what kind of real-world thing the entity represents, using
    library-semantic names. Computed from an entity's ``observables``, ``actions``,
    and ``config_spec`` via ``Entity.entity_type``. No separate declaration needed
    in EEP files.
    """

    SENSOR = "sensor"
    """Read-only value: a measurement (temperature, illumination, …) or a state from a fixed set
    (window state, fan stage, …)."""

    BINARY = "binary"
    """Read-only two-state value (motion, contact, switch status, …)."""

    SWITCH = "switch"
    """Controllable on/off relay."""

    COVER = "cover"
    """Position-controllable cover / blind."""

    EVENT = "event"
    """Inbound: events of a physical button (a0, b1, an occupancy button, …), which have no
    lasting state (Home Assistant's ``event``). Not a button to press in an integration: that
    is a ``TRIGGER``."""

    DIMMER = "dimmer"
    """Controllable dimmer / PWM output."""

    FAN = "fan"
    """Fan speed control."""

    VALVE = "valve"
    """Position-controllable valve, e.g. of a radiator."""

    CLIMATE = "climate"
    """Thermostat: takes a temperature set point and regulates itself."""

    TRIGGER = "trigger"
    """Outbound: one-shot command / query trigger."""

    CONFIG_ENUM = "config_enum"
    """Integration-local enum config; ``config_spec`` is ``EnumOptions``."""

    CONFIG_NUMBER = "config_number"
    """Integration-local numeric config; ``config_spec`` is ``NumberRange``."""

    METADATA = "metadata"
    """Infrastructure: rssi, last_seen, telegram_count."""


@dataclass(frozen=True)
class EnumOptions:
    """Valid string choices for a ``CONFIG_ENUM`` entity.

    Example::

        EnumOptions(options=("relative", "absolute"))
    """

    options: tuple[str, ...]
    """The valid values, in the order they should be presented."""

    default: str | None = None
    """The value a device starts with, one of ``options``; ``None`` if there is no default."""


@dataclass(frozen=True)
class NumberRange:
    """Numeric range specification for a ``CONFIG_NUMBER`` entity.

    Example::

        NumberRange(min_value=0.0, max_value=100.0, step=1.0, unit="%")
    """

    min_value: float
    """Smallest valid value."""

    max_value: float
    """Largest valid value."""

    step: float = 1.0
    """Granularity of valid values, e.g. ``1.0`` for whole numbers."""

    unit: str | None = None
    """Unit of the value for display, e.g. ``"%"`` or ``"s"``; ``None`` if it has no unit."""

    default: float | None = None
    """The value a device starts with; ``None`` if there is no default."""


def BoolOption(default: bool = False) -> EnumOptions:
    """Shorthand for a two-state ``CONFIG_ENUM`` entity with ``"no"`` / ``"yes"`` options.

    Equivalent to ``EnumOptions(options=("no", "yes"), default="yes" if default else "no")``.

    Example::

        BoolOption()           # default "no"
        BoolOption(default=True)  # default "yes"
    """
    return EnumOptions(options=("no", "yes"), default="yes" if default else "no")


_METADATA_OBSERVABLES = frozenset(
    {Observable.RSSI, Observable.LAST_SEEN, Observable.TELEGRAM_COUNT}
)
# Cover *control* actions — excludes QUERY_COVER_POSITION_AND_ANGLE (a trigger/query).
_COVER_CONTROL_ACTIONS = frozenset(
    {
        Action.SET_COVER_POSITION_AND_ANGLE,
        Action.STOP_COVER,
        Action.OPEN_COVER,
        Action.CLOSE_COVER,
    }
)

# switching on and off, directly or with the central command of A5-38-08
_SWITCH_ACTIONS = frozenset({Action.SET_ACTUATOR_OUTPUT, Action.CENTRAL_SWITCH})


@dataclass(frozen=True)
class Entity:
    """A physical real-world sub-unit of a device (button, relay channel, cover motor, sensor).

    Declared statically in the EEP specification. Each entity has a stable string ``id``
    within the device, a set of ``observables`` it reports, and a set of ``actions`` it accepts.
    A unique physical thing in the system is the pair ``(device address, entity ID)``.

    **Config / auxiliary entities** use ``config_spec``:

    * ``EnumOptions(options=(...))`` — produces ``EntityType.CONFIG_ENUM``
    * ``NumberRange(min, max, step, unit)`` — produces ``EntityType.CONFIG_NUMBER``

    Set ``category`` to ``EntityCategory.CONFIG`` or ``EntityCategory.DIAGNOSTIC`` as appropriate.
    """

    id: str
    """Stable identifier of the entity within its device, e.g. ``"temperature"``, ``"ch2_cover"`` or ``"a0"``.
    Together with the device address it identifies the entity in the system."""

    observables: frozenset[Observable] = field(default_factory=frozenset)
    """The quantities this entity reports, as keys of ``Observation.values``. Empty for entities which only accept actions."""

    actions: frozenset[Action] = field(default_factory=frozenset)
    """The actions this entity accepts via ``Gateway.send_instruction()``. Empty for read-only entities."""

    config_spec: EnumOptions | NumberRange | None = None
    """For a setting, i.e. a value the user chooses and the gateway keeps in the device's config
    (see ``Gateway.set_device_config()``): its valid values and default. ``None`` for entities
    which report values of the device or accept actions."""

    category: EntityCategory = EntityCategory.DEFAULT
    """Where an integration should present the entity: as a main entity, under settings or under diagnostics."""

    possible_enum_values: Mapping[Observable, frozenset[str]] = field(
        default_factory=dict, hash=False
    )
    """For an observable of kind ``ENUM`` that this entity reports only in part: the values it
    reports, out of the observable's ``possible_values``, e.g.
    ``{Observable.BUTTON_EVENT: frozenset({"press_start"})}`` for an occupancy button. An ENUM
    observable of the entity that is not listed can take all of its values. Read-only; to read
    the values of an observable, use ``possible_values()``."""

    @classmethod
    def for_observable(
        cls,
        observable: Observable,
        *,
        id: str | None = None,
        category: EntityCategory = EntityCategory.DEFAULT,
    ) -> Self:
        """A read-only entity that reports a single observable, e.g. a sensor.

        Its ID is the observable's name unless ``id`` gives another one::

            Entity.for_observable(Observable.TEMPERATURE)  # "temperature"
            Entity.for_observable(Observable.VOLTAGE, id="supply_voltage")
        """
        return cls(
            id=observable.value if id is None else id,
            observables=frozenset({observable}),
            category=category,
        )

    def possible_values(self, observable: Observable) -> list[str]:
        """The values this entity can report for an observable of kind ``ENUM``.

        The observable's ``possible_values``, in their order, as far as
        ``possible_enum_values`` lists them for this entity, e.g. ``["press_start"]`` of
        ``button_event`` for an occupancy button.

        Raises:
            ValueError: if the observable is not one of this entity's, or not of kind ``ENUM``.
        """
        if observable not in self.observables or observable.kind != ValueKind.ENUM:
            raise ValueError(
                f"Entity '{self.id}' has no observable '{observable}' of kind ENUM."
            )
        values = observable.possible_values or []
        declared = self.possible_enum_values.get(observable)
        if declared is None:
            return list(values)
        return [value for value in values if value in declared]

    def __post_init__(self) -> None:
        for observable, values in self.possible_enum_values.items():
            if observable not in self.observables or observable.kind != ValueKind.ENUM:
                raise ValueError(
                    f"Entity '{self.id}': possible_enum_values lists '{observable}', which is no "
                    "observable of kind ENUM of this entity."
                )
            unknown = values - set(observable.possible_values or ())
            if unknown:
                raise ValueError(
                    f"Entity '{self.id}': {sorted(unknown)} are no values of '{observable}'."
                )
        object.__setattr__(
            self,
            "possible_enum_values",
            MappingProxyType(dict(self.possible_enum_values)),
        )

    @property
    def entity_type(self) -> EntityType:
        """Classify this entity's functional type from its observables, actions, and config_spec.

        Classification priority (first match wins):

        1. Actuator types driven by specific actions (DIMMER, FAN, SWITCH, COVER, VALVE,
           CLIMATE). An entity that is switched and reports an output value (``output_value``)
           is a DIMMER, e.g. a channel of a D2-01 dimmer.
        2. Event of a physical button (``Observable.BUTTON_EVENT``).
        3. ``CONFIG_ENUM`` — ``config_spec`` is an ``EnumOptions`` instance.
        4. ``CONFIG_NUMBER`` — ``config_spec`` is a ``NumberRange`` instance.
        5. ``TRIGGER`` — entity has outbound actions but no observables.
        6. Metadata sensors (rssi, last_seen, telegram_count).
        7. Binary sensor (any BINARY-kind observable).
        8. ``SENSOR`` — default.
        """
        obs, act = self.observables, self.actions
        if Action.CENTRAL_DIM in act:
            return EntityType.DIMMER
        if Action.SET_FAN_SPEED in act:
            return EntityType.FAN
        if act & _SWITCH_ACTIONS:
            if Observable.OUTPUT_VALUE in obs:
                return EntityType.DIMMER
            return EntityType.SWITCH
        if act & _COVER_CONTROL_ACTIONS:
            return EntityType.COVER
        if Action.SET_VALVE_POSITION in act:
            return EntityType.VALVE
        if Action.SET_VALVE_SETPOINT in act:
            return EntityType.CLIMATE
        if Observable.BUTTON_EVENT in obs:
            return EntityType.EVENT
        if isinstance(self.config_spec, EnumOptions):
            return EntityType.CONFIG_ENUM
        if isinstance(self.config_spec, NumberRange):
            return EntityType.CONFIG_NUMBER
        if act and not obs:
            return EntityType.TRIGGER
        if obs <= _METADATA_OBSERVABLES:
            return EntityType.METADATA
        if any(o.kind == ValueKind.BINARY for o in obs):
            return EntityType.BINARY
        return EntityType.SENSOR
