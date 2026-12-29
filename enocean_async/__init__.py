"""
An async implementation of the EnOcean Serial Protocol Version 3.
"""

from typing import TYPE_CHECKING
import warnings

__version__ = "0.24.0-dev0"
__date__ = "2026-12-29"

from .address import EURID, BaseAddress, BroadcastAddress, DeviceAddress, SenderAddress
from .device import Device
from .eep import DEVICE_TYPES, EEP_SPECIFICATIONS, DeviceType
from .eep.id import EEP
from .eep.manufacturer import Manufacturer
from .gateway import DeviceEntityAddedCallback, DeviceTaughtInCallback, Gateway
from .protocol.detection import detect_serial_protocol
from .protocol.erp1.gateway_teach_in import GatewayTeachInResult
from .protocol.serial_protocol import SerialProtocol
from .semantics.action import Action
from .semantics.device_spec import DeviceSpec
from .semantics.entity import (
    BoolOption,
    Entity,
    EntityCategory,
    EntityType,
    EnumOptions,
    NumberRange,
)
from .semantics.instruction import Instruction
from .semantics.instructions import INSTRUCTION_FOR
from .semantics.instructions.central_command import (
    CentralDim,
    CentralDimOff,
    CentralSwitch,
)
from .semantics.instructions.cover import (
    CoverClose,
    CoverOpen,
    CoverQueryPositionAndAngle,
    CoverSetParameters,
    CoverSetPositionAndAngle,
    CoverStop,
)
from .semantics.instructions.fan import SetFanSpeed
from .semantics.instructions.learn_telegram import LearnTelegram
from .semantics.instructions.learning import LearningToggle
from .semantics.instructions.switch import (
    QueryActuatorMeasurement,
    QueryActuatorStatus,
    SetSwitchOutput,
)
from .semantics.instructions.valve import (
    SetValvePosition,
    SetValveService,
    SetValveSetpoint,
)
from .semantics.observable import Observable
from .semantics.observation import Observation, ObservationCallback, ObservationSource
from .semantics.value_kind import ValueKind

__all__ = [
    # Gateway
    "Gateway",
    "DeviceTaughtInCallback",
    "DeviceEntityAddedCallback",
    "GatewayTeachInResult",
    "SerialProtocol",
    "detect_serial_protocol",
    # Addresses
    "BaseAddress",
    "BroadcastAddress",
    "DeviceAddress",
    "EURID",
    "SenderAddress",
    # Device / EEP
    "Device",
    "DeviceSpec",
    "DeviceType",
    "DEVICE_TYPES",
    "Entity",
    "EntityCategory",
    "EntityType",
    "BoolOption",
    "EnumOptions",
    "NumberRange",
    "EEP",
    "EEP_SPECIFICATIONS",
    "Manufacturer",
    # Receive side
    "Observable",
    "Observation",
    "ObservationCallback",
    "ObservationSource",
    "ValueKind",
    # Send side
    "Action",
    "Instruction",
    "CoverClose",
    "CoverOpen",
    "CoverQueryPositionAndAngle",
    "CoverSetParameters",
    "CoverSetPositionAndAngle",
    "CoverStop",
    "CentralDim",
    "CentralDimOff",
    "CentralSwitch",
    "QueryActuatorMeasurement",
    "QueryActuatorStatus",
    "SetFanSpeed",
    "SetSwitchOutput",
    "SetValvePosition",
    "SetValveSetpoint",
    "SetValveService",
    "LearnTelegram",
    "LearningToggle",
    "INSTRUCTION_FOR",
]

if TYPE_CHECKING:
    # Written out for type checkers: with __getattr__, they would take any name as exported
    Instructable = Action
else:

    def __getattr__(name: str) -> object:
        """Give the old name of ``Action``, with a warning."""
        if name == "Instructable":
            warnings.warn(
                "Instructable is deprecated and will be removed in 1.0; use Action instead",
                DeprecationWarning,
                stacklevel=2,
            )
            return Action
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
