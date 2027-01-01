from typing import TYPE_CHECKING, Any, Callable

from ..address import DeviceAddress
from .observation import ObservationCallback

if TYPE_CHECKING:
    from .observers.observer import Observer

# Type aliases for the functions of an EEP specification.
type ObserverFactory = Callable[[DeviceAddress, ObservationCallback | None], Observer]
"""Creates an observer for a device: (device, on_observation) → Observer"""

# Using Any to avoid circular imports (semantics/ imports from eep/).
type ValueFunction = Callable[
    [dict[str, Any], dict[str, Any], dict[str, Any]], Any | None
]
"""Computes an observable: (raw, decoded, device_config) → value or None"""
type InstructionEncoder = Callable[[Any, dict[str, Any]], Any]
"""Encodes an instruction: (Instruction, device_config) → RawEEPMessage"""
