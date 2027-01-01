from dataclasses import dataclass, field
import logging
import math
from typing import Any, Callable

from ..address import DeviceAddress
from ..semantics.action import Action
from ..semantics.entity import Entity  # noqa: F401  (re-exported for EEP files)
from ..semantics.observable import Observable
from ..semantics.observation import ObservationCallback
from ..semantics.observers.observer import Observer
from ..semantics.observers.pass_through import pass_through_factory
from ..semantics.types import DeviceConfig, ObserverFactory
from .id import EEP
from .message import DecodedValues, RawEEPMessage, RawValues, ValueWithContext

_logger = logging.getLogger(__name__)

type ScaleFunction = Callable[[RawValues], float]
"""Gives the lower or upper end of a field's scale, which may depend on other fields: (raw) → number"""
type UnitFunction = Callable[[RawValues], str]
"""Gives the unit of a field, which may depend on other fields: (raw) → unit"""
type ValueFunction = Callable[
    [RawValues, DecodedValues, DeviceConfig], ValueWithContext | None
]
"""Computes an observable: (raw, decoded, device_config) → value or None"""
type InstructionEncoder = Callable[[Any, DeviceConfig], RawEEPMessage]
"""Encodes an instruction: (instruction, device_config) → message

The instruction is ``Any``, as each encoder takes only the ``Instruction`` subclass of its action,
e.g. ``StopCover``, and a callable type cannot say that."""


@dataclass
class EEPDataField:
    """An EEP data field represents a single data point within an EEP, such as a sensor value or a control command."""

    id: str
    """Unique identifier for the data field, typically a short string like 'R1', 'POS' etc."""

    name: str
    """Human-readable name for the data field, providing a descriptive label."""

    offset: int
    """Bit offset of the data field within the EEP."""

    size: int
    """Size of the data field in bits."""

    range_min: int = 0
    """Minimum value of the data field's range."""

    range_max: int | None = None
    """Maximum value of the data field's range. ``None`` means "derive from field size" (default).
    Always resolved to a concrete ``int`` by ``__post_init__``; callers may treat it as ``int`` thereafter."""

    scale_min_fn: ScaleFunction = lambda _: 0.0
    """Function to compute scale_min based on message values. Defaults to constant 0.0."""

    scale_max_fn: ScaleFunction | None = None
    """Function to compute scale_max based on message values. Defaults to ``range_max``."""

    unit_fn: UnitFunction = lambda _: ""
    """Function to compute unit based on message values. Defaults to empty string."""

    range_enum: dict[int, str] | None = None
    """Enumeration of possible values for the data field, if applicable."""

    observable: Observable | None = None
    """Observable type to which this field's decoded value is propagated (e.g. Observable.TEMPERATURE).
    When set, EEPHandler copies the decoded value (or the value from ``true_values`` or
    ``observable_values``) to msg.field_values[field.id] and, unless several fields of the
    telegram carry the same observable, to msg.values[observable]."""

    true_values: frozenset[int] | None = None
    """Raw values that mean ``True``, for a field whose observable is a two-state value
    (``ValueKind.BINARY``): motion detected, contact open, button pressed, day.
    When set, EEPHandler propagates ``raw in true_values`` (a ``bool``) to msg.values[observable]
    instead of the decoded value, which for a field with ``range_enum`` is a text and would
    count as true whatever it says. msg.decoded keeps the text. A raw value that ``range_enum``
    does not list gives no value for the observable."""

    false_values: frozenset[int] | None = None
    """Raw values that mean ``False``, for a field with ``true_values`` that has more values
    than yes and no. When set, a raw value that is in neither set gives no value for the
    observable (e.g. "not supported"). When ``None``, every raw value that is not in
    ``true_values`` means ``False``."""

    observable_values: dict[int, str] | None = None
    """The observable's value for each raw value, for a field whose observable is a named set
    (``ValueKind.ENUM``) and whose texts in ``range_enum`` are not its values, e.g.
    ``{0: "press_start"}`` for a button whose field also has "released". When set, a raw value it
    does not list gives no value for the observable. msg.decoded keeps the text."""

    in_status: bool = False
    """If True, the field lies in the status byte of the telegram, not in its data. ``offset``
    then counts from bit 7 of the status byte, as in the "Statusfield" table of the EEP
    specification (e.g. T21 at offset 2 and NU at offset 3 of an RPS telegram).
    Such a field is only decoded; EEPHandler.encode() does not write it. Its value is the raw
    value or the text of ``range_enum``; a scale is not applied."""

    def __post_init__(self) -> None:
        if self.in_status and not (
            self.offset >= 0 and self.size >= 1 and self.offset + self.size <= 8
        ):
            raise ValueError(
                f"EEPDataField '{self.id}': a field in the status byte must lie within its 8 bits."
            )
        if self.range_enum:
            # If an enumeration is provided, range_min and range_max are derived from the enum keys
            enum_keys = self.range_enum.keys()
            if self.range_min != 0 or self.range_max is not None:
                _logger.warning(
                    f"EEPDataField '{self.id}': range_min/range_max are ignored when range_enum is provided."
                )
            self.range_min = min(enum_keys)
            self.range_max = max(enum_keys)
        else:
            # If no enumeration, ensure range_max is set based on size if not provided
            bit_max = (1 << self.size) - 1
            if self.range_max is None:
                self.range_max = bit_max
            elif self.range_max > bit_max:
                _logger.warning(
                    f"EEPDataField '{self.id}': range_max {self.range_max} exceeds maximum for {self.size}-bit field ({bit_max}); clamping."
                )
                self.range_max = bit_max

        if self.scale_max_fn is None:
            range_max = self.range_max
            assert range_max is not None  # set above, with or without range_enum
            self.scale_max_fn = lambda _: float(range_max)


@dataclass
class EEPTelegram:
    """An EEP telegram represents a specific type of message defined within an EEP, which may have its own structure and data fields."""

    name: str | None
    """Human-readable name for the telegram, describing its purpose or function."""

    datafields: list[EEPDataField] = field(default_factory=list)
    """List of data fields within the telegram, including the CMD selector field if applicable."""

    @property
    def byte_size(self) -> int:
        """Minimum number of bytes required to hold all data fields (including the CMD field if present)."""
        max_bit = max(
            (f.offset + f.size for f in self.datafields if not f.in_status), default=0
        )
        return math.ceil(max_bit / 8)


@dataclass
class EEPSpecification:
    """A full specification of an EnOcean Equipment Profile (EEP). This contains all information to fully de- and encode messages according to the EEP."""

    eep: EEP
    """Unique identifier for the EEP."""

    name: str
    """Human-readable name/description for the EEP."""

    cmd_size: int = 0
    """Size of the telegram's command/message identifier in bits. If zero, there is only one telegram type."""

    cmd_offset: int | None = None
    """Bit offset of the telegram's command/message identifier within the EEP; either measured from left (if cmd_offset is non-negative) or from right (if cmd_offset is negative)."""

    ecid_size: int = 0
    """Size of the telegram's extended command/message identifier in bits. Not used yet: the
    handler chooses a telegram by the command identifier alone (see the roadmap); no EEP sets it."""

    ecid_offset: int | None = None
    """Bit offset of the telegram's extended command/message identifier within the EEP; either measured from left (if ecid_offset is non-negative) or from right (if ecid_offset is negative)."""

    telegrams: dict[int, EEPTelegram] = field(default_factory=dict)
    """Dictionary of telegrams defined for this EEP, keyed by their command/message identifier, each with its own structure and data fields.

    Without a command field (``cmd_size`` 0) a telegram is always decoded with key 0; a further key
    can then hold a layout that is only sent, e.g. the command of A5-20-01 (key 1)."""

    computed_observables: dict[Observable, ValueFunction] = field(default_factory=dict)
    """The observables whose value no field carries by itself (``EEPDataField.observable``), e.g. as
    it takes several fields or the device's config, each with the function that computes it. The
    function receives the message's raw and decoded values and the device's config, and returns a
    ValueWithContext, or None for no value."""

    observer_factories: list[ObserverFactory] = field(default_factory=list)
    """The factories of the observers, if the entities need others than one pass-through observer
    each, e.g. for a cover or for channels: then all of them, also the pass-through ones. See
    ``create_observers()``."""

    encoders: dict[Action, InstructionEncoder] = field(default_factory=dict)
    """Dict mapping Action → encoder function. Each encoder takes an Instruction and the
    device's configuration and returns a RawEEPMessage with message_type.id set and raw filled
    (field_id → raw int).
    The gateway sets message.sender and message.destination before calling EEPHandler.encode()."""

    entities: list[Entity] = field(default_factory=list)
    """Physical entities declared by this EEP — one per real-world sub-unit (push button,
    relay channel, sensor element, cover motor). Consumed by ``device_spec()``."""

    optional_entities: list[Entity] = field(default_factory=list)
    """Entities a device of this EEP has only once it reports them, e.g. the further channels of a
    meter (A5-12-00), of which the profile does not say how many a device has. The gateway adds
    such an entity to the device at its first observation and tells the entity-added callbacks
    (``Gateway.add_device_entity_added_callback()``); ``device_spec()`` includes it from then on."""

    uses_addressed_sending: bool = True
    """If True (default), the device is destination-addressed (VLD): the gateway uses BaseID+0
    and sets the destination field to the device's EURID.
    If False, the device is sender-addressed: it learned the gateway's sender address at teach-in
    and filters commands by sender. The gateway allocates a dedicated BaseID+n slot per device."""

    learn_telegram_payload: bytes | None = None
    """Fixed 4-byte (DB3..DB0) payload for the learn telegram sent to sender-addressed devices.
    ``None`` for devices that do not require a gateway-initiated learn telegram.

    The gateway's send_instruction() detects SEND_LEARN_TELEGRAM and sends this payload directly as a 4BS ERP1
    telegram, bypassing EEPHandler.encode()."""

    acknowledges_teach_in: bool = False
    """If True, the device answers the learn telegram: an Eltako actuator acknowledges the sender
    it learned, and reports with an ESP3 module whether it accepted it. ``Gateway.teach_in()`` then
    waits for that answer; see ``protocol/erp1/gateway_teach_in.py``."""

    other_rorg_telegrams: dict[int, EEPTelegram] = field(default_factory=dict)
    """Telegrams the device also sends with another RORG than the one of its EEP, keyed by that RORG.

    Some devices confirm what they do with a telegram of another radio type than the one their
    profile is named after: e.g. the Eltako FSB61 (a 4BS profile) reports the start of a movement
    and an end position with an RPS telegram. The fields of such a telegram are decoded like any
    other and passed to the functions of ``computed_observables``; a telegram with a RORG that is
    neither the EEP's own nor listed here is decoded as before."""

    listens_only_after_sending: bool = False
    """If True, the device listens only right after it has sent a telegram, as a battery powered
    valve actuator (A5-20-01) does. ``Gateway.send_instruction()`` then sends nothing at once but keeps
    the instruction as the device's answer, and the gateway sends it, addressed to the device, as soon
    as the device's next telegram arrives, and again after every telegram after that."""

    def create_observers(
        self, device: DeviceAddress, on_observation: ObservationCallback | None
    ) -> list[Observer]:
        """Create the observers of a device of this EEP: those that ``observer_factories`` create or,
        if the profile lists none, a ``PassThroughObserver`` for each entity that reports observables."""
        factories = self.observer_factories or [
            pass_through_factory(*sorted(entity.observables), entity=entity.id)
            for entity in (*self.entities, *self.optional_entities)
            if entity.observables
        ]
        return [factory(device, on_observation) for factory in factories]


@dataclass
class SimpleProfileSpecification(EEPSpecification):
    """Simpler variant for profiles with a single telegram type (cmd_size=0, no telegram selector)."""

    def __init__(
        self,
        eep: EEP,
        name: str,
        datafields: list[EEPDataField],
        computed_observables: dict[Observable, ValueFunction] | None = None,
        observer_factories: list[ObserverFactory] | None = None,
        encoders: dict[Action, InstructionEncoder] | None = None,
        entities: list[Entity] | None = None,
        optional_entities: list[Entity] | None = None,
        uses_addressed_sending: bool = True,
        learn_telegram_payload: bytes | None = None,
        acknowledges_teach_in: bool = False,
        other_rorg_telegrams: dict[int, EEPTelegram] | None = None,
        listens_only_after_sending: bool = False,
    ) -> None:
        """Initialize a single-telegram EEP.

        Args:
            eep: Unique identifier for the EEP.
            name: Human-readable name/description.
            datafields: List of data fields in the unique telegram that is defined for this EEP.
            computed_observables: See EEPSpecification.computed_observables.
            observer_factories: See EEPSpecification.observer_factories.
            encoders: Optional dict of Action → encoder callables.
            entities: Optional list of Entity declarations for this EEP.
            optional_entities: See EEPSpecification.optional_entities.
            uses_addressed_sending: See EEPSpecification.uses_addressed_sending.
            learn_telegram_payload: See EEPSpecification.learn_telegram_payload.
            acknowledges_teach_in: See EEPSpecification.acknowledges_teach_in.
            other_rorg_telegrams: See EEPSpecification.other_rorg_telegrams.
            listens_only_after_sending: See EEPSpecification.listens_only_after_sending.
        """

        super().__init__(
            eep=eep,
            name=name,
            cmd_size=0,
            cmd_offset=None,
            telegrams={0: EEPTelegram(name=None, datafields=datafields)},
            computed_observables=computed_observables or {},
            observer_factories=observer_factories or [],
            encoders=encoders or {},
            entities=entities or [],
            optional_entities=optional_entities or [],
            uses_addressed_sending=uses_addressed_sending,
            learn_telegram_payload=learn_telegram_payload,
            acknowledges_teach_in=acknowledges_teach_in,
            other_rorg_telegrams=other_rorg_telegrams or {},
            listens_only_after_sending=listens_only_after_sending,
        )
