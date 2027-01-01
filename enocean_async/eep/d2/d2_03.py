"""D2-03-0A: Push button – single button, with battery autonomy."""

from ...semantics.observable import Observable
from ...semantics.observers.button import PUSH_BUTTON
from ...semantics.types import DeviceConfig
from ..id import EEP
from ..message import DecodedValues, RawValues, ValueWithContext
from ..profile import EEPDataField, Entity, SimpleProfileSpecification

# The device classifies the press itself and sends one telegram for it.
_GESTURES = {
    1: "single_press",
    2: "multi_press",
    3: "long_press_start",
    4: "long_press_end",
}


def _gesture(
    raw: RawValues, _decoded: DecodedValues, _config: DeviceConfig
) -> ValueWithContext | None:
    """Give the press as the device classifies it; a reserved value gives none."""
    gesture = _GESTURES.get(raw.get("BA", 0))
    if gesture is None:
        return None
    return ValueWithContext(name="Button action", value=gesture, unit=None)


EEP_D2_03_0A = SimpleProfileSpecification(
    eep=EEP("D2-03-0A"),
    name="Push button – single button",
    datafields=[
        EEPDataField(
            id="BATT",
            name="Battery autonomy",
            offset=0,
            size=8,
            range_min=1,
            range_max=100,
            scale_min_fn=lambda _: 1.0,
            scale_max_fn=lambda _: 100.0,
            unit_fn=lambda _: "%",
            observable=Observable.BATTERY_LEVEL,
        ),
        EEPDataField(
            id="BA",
            name="Button action",
            offset=8,
            size=8,
            range_enum={
                1: "Simple press",
                2: "Double press",
                3: "Long press",
                4: "Long press released",
            },
        ),
    ],
    computed_observables={Observable.BUTTON_EVENT: _gesture},
    entities=[
        Entity(
            id=PUSH_BUTTON,
            observables=frozenset({Observable.BUTTON_EVENT}),
            possible_enum_values={
                Observable.BUTTON_EVENT: frozenset(_GESTURES.values())
            },
        ),
        Entity.for_observable(Observable.BATTERY_LEVEL),
    ],
)
