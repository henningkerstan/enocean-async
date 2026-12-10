"""Readings a device reports in SIGNAL telegrams, beside the telegrams of its EEP.

No EEP says whether a device sends them, so a device has such a reading from the first time it
reports it: the gateway then adds the entity to the device (see
``Gateway.add_device_entity_added_callback()``).

Reference: EnOcean Alliance, "Signal Telegram", V3.6.
"""

from ..protocol.erp1.signal import SignalMID, SignalMessage
from .entity import Entity, EntityCategory
from .observable import Observable

_HARVESTER_ENERGY = {0: "very_good", 1: "good", 2: "average", 3: "bad", 4: "very_bad"}


def _signal_entity(observable: Observable) -> Entity:
    return Entity(
        id=observable.value,
        observables=frozenset({observable}),
        category=EntityCategory.DIAGNOSTIC,
    )


SIGNAL_ENTITIES: dict[str, Entity] = {
    observable.value: _signal_entity(observable)
    for observable in (
        Observable.ENERGY_LEVEL,
        Observable.BACKUP_BATTERY_LEVEL,
        Observable.HARVESTER_ENERGY,
    )
}
"""The entities for the readings of SIGNAL telegrams, by entity ID."""


def signal_reading(message: SignalMessage) -> tuple[Observable, float | str] | None:
    """Return the reading a SIGNAL message carries, or ``None`` if it carries none.

    A message index without a reading, a reserved value and "no backup battery detected" give
    ``None``.
    """
    if not message.data:
        return None
    value = message.data[0]

    match message.mid:
        case SignalMID.ENERGY_STATUS if value <= 100:
            # 0 is the last message of a device that loses power
            return Observable.ENERGY_LEVEL, float(value)
        case SignalMID.BACKUP_BATTERY_STATUS if value <= 100:
            return Observable.BACKUP_BATTERY_LEVEL, float(value)
        case SignalMID.HARVESTER_ENERGY_DELIVERY if value in _HARVESTER_ENERGY:
            # the low four bits; the high four are not used. Before V3.3 of the specification
            # the value was in the high four bits: such a byte gives no reading. 0 is "very
            # good" in both layouts, so a device of the old layout reports that step only
            return Observable.HARVESTER_ENERGY, _HARVESTER_ENERGY[value]
    return None
