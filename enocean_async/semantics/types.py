from typing import TYPE_CHECKING, Any, Callable

from ..address import DeviceAddress
from .observation import ObservationCallback

if TYPE_CHECKING:
    from .observers.observer import Observer

type DeviceConfig = dict[str, Any]
"""The value of each config entity of a device, by entity ID: a number for a ``NumberRange``, a
``str`` for ``EnumOptions``"""

type ObserverFactory = Callable[[DeviceAddress, ObservationCallback | None], Observer]
"""Creates an observer for a device: (device, on_observation) → Observer"""
