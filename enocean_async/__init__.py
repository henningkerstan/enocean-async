"""
An async implementation of the EnOcean Serial Protocol Version 3.
"""

__version__ = "0.24.1-dev0"
__date__ = "2027-01-01"

from .address import EURID, BaseAddress, BroadcastAddress, DeviceAddress, SenderAddress
from .device import Device
from .eep import DEVICE_TYPES, EEP_SPECIFICATIONS, DeviceType
from .eep.id import EEP
from .eep.manufacturer import Manufacturer
from .gateway import (
    DeviceEntityAddedCallback,
    DeviceTaughtInCallback,
    Gateway,
    SenderOption,
)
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
from .semantics.instructions.actuator import (
    ActuatorDimMode,
    QueryActuatorMeasurement,
    QueryActuatorStatus,
    SetActuatorOutput,
)
from .semantics.instructions.central_command import (
    CentralDim,
    CentralDimOff,
    CentralSwitch,
)
from .semantics.instructions.cover import (
    CloseCover,
    CoverAlarmAction,
    CoverLockMode,
    CoverRepositioningMode,
    OpenCover,
    QueryCoverPositionAndAngle,
    SetCoverParameters,
    SetCoverPositionAndAngle,
    StopCover,
)
from .semantics.instructions.fan import FanRoomSizeReference, SetFanSpeed
from .semantics.instructions.learn_telegram import SendLearnTelegram
from .semantics.instructions.learning import ToggleLearning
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
    "SenderOption",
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
    "CoverAlarmAction",
    "CloseCover",
    "CoverLockMode",
    "OpenCover",
    "QueryCoverPositionAndAngle",
    "CoverRepositioningMode",
    "SetCoverParameters",
    "SetCoverPositionAndAngle",
    "StopCover",
    "CentralDim",
    "CentralDimOff",
    "CentralSwitch",
    "QueryActuatorMeasurement",
    "QueryActuatorStatus",
    "FanRoomSizeReference",
    "SetFanSpeed",
    "SetActuatorOutput",
    "ActuatorDimMode",
    "SetValvePosition",
    "SetValveSetpoint",
    "SetValveService",
    "SendLearnTelegram",
    "ToggleLearning",
    "INSTRUCTION_FOR",
]
