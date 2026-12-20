from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class ObserverFactory:
    """Wraps an observer constructor for use in ``EEPSpecification.observers``.

    The entities the observer emits to, with their observables and actions, are declared in
    ``EEPSpecification.entities``.
    """

    factory: Callable[[Any, Any], Any]
    """Callable that takes ``(device_address, on_observation)`` and returns an Observer."""

    def __call__(self, device_address: Any, on_observation: Any) -> Any:
        return self.factory(device_address, on_observation)
