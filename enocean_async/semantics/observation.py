from dataclasses import dataclass, field
from enum import IntEnum
from time import time
from typing import Any, Callable

from ..address import DeviceAddress
from .observable import Observable


class ObservationSource(IntEnum):
    """Origin of an ``Observation``.

    Distinguishes observations derived from a received telegram from those
    synthesised by an internal timer (e.g. a cover watchdog or button-release timeout).
    """

    TELEGRAM = 0
    """Observation was produced by a received ERP1 telegram."""

    TIMER = 1
    """Observation was produced by an internal timer (no telegram received)."""

    GATEWAY = 2
    """Observation was produced by the gateway itself (connection status, counters)."""


@dataclass
class Observation:
    """A semantic update emitted by an observer for one entity.

    Each ``Observation`` carries a snapshot of one or more observable values for a
    single ``(device, entity)`` pair.  Updates are partial: ``values`` only contains
    the observables that were present in the triggering event.  For example, a D2-01
    measurement response carrying only ``POWER`` will produce an ``Observation`` with
    a single entry in ``values``; the caller must not infer anything about absent keys.

    The unit for any value is defined by ``Observable.unit`` and is not repeated here.
    """

    device: DeviceAddress
    """Address of the device that produced this observation."""

    entity: str
    """Identifier for the logical entity within the device (e.g. ``"temperature"``, ``"a0"``).

    One of the IDs of the device's entities in ``Gateway.device_spec()``: the gateway emits no
    observation of an entity the device does not have. Often the observable's string value
    (``observable.value``), but not always: e.g. ``"ch1_switch"`` for a channel of D2-01,
    ``"a0"`` for a button of F6-02, ``"occupancy_button"`` for the button event of a panel.
    """

    values: dict[Observable, Any]
    """Observable values reported by this observation, keyed by ``Observable``.

    The type of a value follows from ``Observable.kind``: ``bool`` for ``BINARY``, ``str`` for
    ``ENUM`` (one of ``Observable.possible_values``) and ``int`` or ``float`` for ``SCALAR``.
    Only observables present in the triggering event are included.
    """

    timestamp: float = field(default_factory=time)
    """Wall-clock time of the observation as a Unix timestamp (seconds since epoch).

    Defaults to ``time.time()`` at construction.
    """

    source: ObservationSource = ObservationSource.TELEGRAM
    """Whether this observation was triggered by a telegram or an internal timer."""


type ObservationCallback = Callable[[Observation], None]
"""Callback type for receiving ``Observation`` events."""
