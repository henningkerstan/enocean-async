from dataclasses import dataclass, field
from typing import Any
import warnings

from .address import DeviceAddress, SenderAddress
from .eep.device_type import DeviceType
from .eep.id import EEP
from .semantics.observers.observer import Observer


@dataclass
class Device:
    """Representation of an EnOcean device."""

    address: DeviceAddress
    device_type: DeviceType
    name: str
    sender: SenderAddress | None = None
    capabilities: list[Observer] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    """Per-device configuration values keyed by entity ID (e.g. ``"min_brightness": 20.0``).
    Populated from EEP spec defaults at registration time; updated via ``gateway.set_device_config()``."""
    additional_entities: set[str] = field(default_factory=set)
    """IDs of the entities the device got because it reported them: readings in SIGNAL telegrams
    (e.g. ``"energy_level"``) and the optional entities of its EEP (e.g. ``"ch2_counter"``). Given
    at registration time, and grown by the gateway when the device reports another one."""

    @property
    def signal_entities(self) -> set[str]:
        """Deprecated: use ``additional_entities``, which also holds the EEP's optional entities."""
        warnings.warn(
            "Device.signal_entities is deprecated; use Device.additional_entities.",
            DeprecationWarning,
            stacklevel=2,
        )
        return self.additional_entities

    @property
    def eep(self) -> EEP:
        return self.device_type.eep
