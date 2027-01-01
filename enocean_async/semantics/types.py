from typing import TYPE_CHECKING, Any, Callable

from ..address import DeviceAddress
from .observation import ObservationCallback

if TYPE_CHECKING:
    from ..eep.message import RawEEPMessage, ValueWithContext
    from .observers.observer import Observer

# Type aliases for the functions of an EEP specification.
type ObserverFactory = Callable[[DeviceAddress, ObservationCallback | None], Observer]
"""Creates an observer for a device: (device, on_observation) → Observer"""

type ValueFunction = Callable[
    [dict[str, int], dict[str, ValueWithContext], dict[str, Any]],
    ValueWithContext | None,
]
"""Computes an observable: (raw, decoded, device_config) → value or None"""
type InstructionEncoder = Callable[[Any, dict[str, Any]], RawEEPMessage]
"""Encodes an instruction: (instruction, device_config) → message

The instruction is ``Any``, as each encoder takes only the ``Instruction`` subclass of its action,
e.g. ``CoverStop``, and a callable type cannot say that."""
