"""Generic observer that passes on values of an EEP message unchanged."""

from __future__ import annotations

from dataclasses import dataclass, field
from time import time
from typing import TYPE_CHECKING

from ..observable import Observable
from ..observation import Observation, ObservationSource
from ..observer_factory import ObserverFactory
from .observer import Observer

if TYPE_CHECKING:
    from ...eep.message import EEPMessage


@dataclass(frozen=True)
class EntityByField:
    """The entity is determined by a field of the message, for a device with several entities of the
    same kind, e.g. the channels of D2-01.

    Raises:
        ValueError: If ``entity_by_raw`` is empty.
    """

    field: str
    """ID of the field, e.g. ``"I/O"``."""

    entity_by_raw: dict[int, str]
    """The entity, by its ID, for each raw value of the field, e.g.
    ``{0: "energy", 1: "tariff2_energy"}``. A message with a value that is not listed, or without
    the field, gives no Observation."""

    def __post_init__(self) -> None:
        if not self.entity_by_raw:
            raise ValueError(f"No entity is given for the values of {self.field!r}")


@dataclass
class PassThroughObserver(Observer):
    """Maps each message to at most one Observation of one entity, with the values unchanged.

    It reads the values that EEPHandler put into ``EEPMessage.values`` (or, with ``value_field``,
    ``EEPMessage.field_values``), which makes it EEP-agnostic. It works for observables of every
    kind: scalar, binary or enum (including button events). It remembers nothing: the same message
    always gives the same values.

    Profiles create it with ``pass_through_factory()``.
    """

    observable: Observable = field(kw_only=True)
    """The observable to report."""

    more_observables: tuple[Observable, ...] = field(default=(), kw_only=True)
    """Further observables of the same entity, reported in the same Observation, e.g. the switch
    state of a light beside its output value. The Observation has those of ``observable`` and
    ``more_observables`` that the message has a value of; without any, there is none. Not with ``value_field``."""

    entity: str | EntityByField | None = field(default=None, kw_only=True)
    """The entity, by its ID, or the field of the message that determines it. If None, it is named
    after ``observable`` (``observable.value``)."""

    value_field: str | None = field(default=None, kw_only=True)
    """ID of the field that has the value, for a telegram with several fields of the same
    observable, e.g. ``"SNW"`` for the sun in the west of A5-13-02. If None, the value is that of
    ``observable``."""

    def _resolve_entity(self, message: EEPMessage) -> str | None:
        """The entity the message is about, by its ID, or None if it is about none of them."""
        match self.entity:
            case None:
                return str(self.observable.value)
            case EntityByField():
                raw = message.raw.get(self.entity.field)
                return None if raw is None else self.entity.entity_by_raw.get(raw)
            case _:
                return self.entity

    def _decode_impl(self, message: EEPMessage) -> None:
        entity = self._resolve_entity(message)
        if entity is None:
            return
        if self.value_field is not None:
            v = message.field_values.get(self.value_field)
            values = {} if v is None or v.value is None else {self.observable: v.value}
        else:
            values = {
                observable: v.value
                for observable in (self.observable, *self.more_observables)
                if (v := message.values.get(observable)) is not None
                and v.value is not None
            }
        if not values:
            return

        self._emit(
            Observation(
                device=self.device_address,
                entity=entity,
                values=values,
                timestamp=time(),
                source=ObservationSource.TELEGRAM,
            )
        )


def pass_through_factory(
    observable: Observable,
    *more_observables: Observable,
    entity: str | EntityByField | None = None,
    value_field: str | None = None,
) -> ObserverFactory:
    """Return an ``ObserverFactory`` that creates a ``PassThroughObserver``.

    Args:
        observable: The observable to report.
        more_observables: Further observables of the same entity, reported in the same Observation
            (e.g. ``Observable.SWITCH_STATE`` beside ``Observable.OUTPUT_VALUE`` for a light). Not
            with ``value_field``.
        entity: The entity, by its ID, or an ``EntityByField`` if a field of the message determines
            it (e.g. the channel of D2-01). If None, it is named after ``observable``.
        value_field: ID of the field that has the value, for a telegram with several fields of the
            same observable (e.g. ``"SNW"`` for the sun in the west of A5-13-02).

    Raises:
        ValueError: If ``more_observables`` are given with ``value_field``.
    """
    if value_field is not None and more_observables:
        raise ValueError("value_field gives one value, so it takes no more_observables")
    return ObserverFactory(
        factory=lambda addr, cb: PassThroughObserver(
            device_address=addr,
            on_observation=cb,
            observable=observable,
            more_observables=more_observables,
            entity=entity,
            value_field=value_field,
        ),
    )
