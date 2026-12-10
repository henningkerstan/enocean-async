from dataclasses import dataclass, field
from typing import Any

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
    signal_entities: set[str] = field(default_factory=set)
    """IDs of the entities for what the device has reported in SIGNAL telegrams (e.g.
    ``"energy_level"``). Given at registration time, and grown by the gateway when the device
    reports another one."""

    @property
    def eep(self) -> EEP:
        return self.device_type.eep
