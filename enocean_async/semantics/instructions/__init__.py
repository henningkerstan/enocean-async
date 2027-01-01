from ..action import Action
from ..instruction import Instruction
from .actuator import QueryActuatorMeasurement, QueryActuatorStatus, SetActuatorOutput
from .central_command import CentralDim, CentralDimOff, CentralSwitch
from .cover import (
    CloseCover,
    OpenCover,
    QueryCoverPositionAndAngle,
    SetCoverParameters,
    SetCoverPositionAndAngle,
    StopCover,
)
from .fan import SetFanSpeed
from .learn_telegram import SendLearnTelegram
from .learning import ToggleLearning
from .valve import SetValvePosition, SetValveService, SetValveSetpoint

_INSTRUCTIONS: list[type[Instruction]] = [
    CloseCover,
    OpenCover,
    QueryCoverPositionAndAngle,
    SetCoverParameters,
    SetCoverPositionAndAngle,
    StopCover,
    CentralDim,
    CentralDimOff,
    CentralSwitch,
    SetFanSpeed,
    QueryActuatorMeasurement,
    QueryActuatorStatus,
    SetActuatorOutput,
    SetValvePosition,
    SetValveSetpoint,
    SetValveService,
    SendLearnTelegram,
    ToggleLearning,
]

INSTRUCTION_FOR: dict[Action, type[Instruction]] = {
    cls.action: cls for cls in _INSTRUCTIONS
}
"""Maps each ``Action`` constant to its ``Instruction`` subclass.

Use this to construct a default (no-arg) instruction from an action, or to
introspect which instructions the library supports without hardcoding the mapping
in an integration.
"""

__all__ = [
    "Action",
    "Instruction",
    "INSTRUCTION_FOR",
    "CloseCover",
    "OpenCover",
    "QueryCoverPositionAndAngle",
    "SetCoverParameters",
    "SetCoverPositionAndAngle",
    "StopCover",
    "CentralDim",
    "CentralDimOff",
    "CentralSwitch",
    "SetFanSpeed",
    "QueryActuatorMeasurement",
    "QueryActuatorStatus",
    "SetActuatorOutput",
    "SetValvePosition",
    "SetValveSetpoint",
    "SetValveService",
    "SendLearnTelegram",
    "ToggleLearning",
]
