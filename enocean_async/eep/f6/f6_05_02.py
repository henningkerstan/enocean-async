"""F6-05-02: Smoke detector."""

from ...semantics.observable import Observable
from ...semantics.observers.pass_through import pass_through_factory
from ..id import EEP
from ..message import ValueWithContext
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

_ALARM_OFF = 0x00
_ALARM_ON = 0x10
_ENERGY_LOW = 0x30


def _resolve_smoke(raw: dict, _scaled: dict, _config: dict) -> ValueWithContext | None:
    """Give the smoke state of an alarm message; an energy message tells nothing about it."""
    status = raw.get("SMO")
    if status not in (_ALARM_OFF, _ALARM_ON):
        return None
    return ValueWithContext(name="Smoke", value=status == _ALARM_ON, unit=None)


def _resolve_battery_low(
    raw: dict, _scaled: dict, _config: dict
) -> ValueWithContext | None:
    """Give the battery state: low with the energy message, not low with an alarm message.

    The profile gives no battery state with the alarm messages; taking them as "not low"
    ends the low state after the battery has been changed, which a device sends no message for.
    """
    status = raw.get("SMO")
    if status not in (_ALARM_OFF, _ALARM_ON, _ENERGY_LOW):
        return None
    return ValueWithContext(name="Battery", value=status == _ENERGY_LOW, unit=None)


# The device repeats "Alarm ON" every 10 s while there is smoke, and "Alarm OFF" every
# 20 minutes otherwise.
EEP_F6_05_02 = SimpleProfileSpecification(
    eep=EEP("F6-05-02"),
    name="Smoke detector",
    datafields=[
        EEPDataField(
            id="SMO",
            name="Status of detection and battery",
            offset=0,
            size=8,
            range_enum={
                _ALARM_OFF: "Smoke alarm off",
                _ALARM_ON: "Smoke alarm on",
                _ENERGY_LOW: "Energy low",
            },
        ),
    ],
    semantic_resolvers={
        Observable.SMOKE_DETECTED: _resolve_smoke,
        Observable.BATTERY_LOW: _resolve_battery_low,
    },
    observers=[
        pass_through_factory(Observable.SMOKE_DETECTED),
        pass_through_factory(Observable.BATTERY_LOW),
    ],
    entities=[
        Entity(
            id=Observable.SMOKE_DETECTED.value,
            observables=frozenset({Observable.SMOKE_DETECTED}),
        ),
        Entity(
            id=Observable.BATTERY_LOW.value,
            observables=frozenset({Observable.BATTERY_LOW}),
        ),
    ],
)
