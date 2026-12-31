"""Generic observer that passes on the value of one observable of an EEP message unchanged."""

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


@dataclass
class PassThroughObserver(Observer):
    """Generic observer that emits an Observation with the value of one observable.

    It reads the value that EEPHandler put into ``EEPMessage.values`` (or, with ``value_field``,
    ``EEPMessage.field_values``), which makes it EEP-agnostic, and passes it on unchanged, whatever
    the observable's kind: scalar, binary or enum (including button events).
    """

    observable: Observable = field(kw_only=True)
    """The observable to read from ``EEPMessage.values`` and emit as an Observation."""

    more_observables: tuple[Observable, ...] = field(default=(), kw_only=True)
    """Further observables of the same entity, emitted in the same Observation as far as the
    message has values of them, e.g. the switch state of a light beside its output value. An
    Observation is emitted if the message has a value of any of them. Not with ``value_field``."""

    entity: str = field(default="", kw_only=True)
    """The entity of the emitted Observation, by its ID. Defaults to observable.value when empty."""

    entity_field: str | None = field(default=None, kw_only=True)
    """If set, build the entity's ID from the raw value of this field (``message.raw``)."""

    entity_field_not_applicable: int | None = field(default=None, kw_only=True)
    """Raw entity_field value that means 'not channel-specific'; falls back to entity."""

    entity_prefix: str = field(default="", kw_only=True)
    """Prefix prepended to the field value when building the entity's ID from entity_field (e.g. ``"ch"``)."""

    entity_offset: int = field(default=0, kw_only=True)
    """Integer added to the raw field value when building the entity's ID from entity_field (e.g. ``1`` to produce ``"ch1"`` from raw=0)."""

    entity_suffix: str = field(default="", kw_only=True)
    """Suffix appended when building the entity's ID from entity_field (e.g. ``"_switch"`` → ``"ch1_switch"``)."""

    entity_names: dict[int, str] = field(default_factory=dict, kw_only=True)
    """Entity IDs by raw value of entity_field, for values that name an entity instead of numbering one (e.g. ``{1: "delivered_energy"}``); they take precedence over prefix, offset and suffix, not over entity_field_not_applicable."""

    value_field: str | None = field(default=None, kw_only=True)
    """If set, emit the value of this field (``message.field_values``) instead of ``message.values[observable]``; for a telegram with several fields of the same observable."""

    def _resolve_entity(self, message: EEPMessage) -> str:
        """Determine the entity of the observation, by its ID."""
        if self.entity_field is not None:
            raw = message.raw.get(self.entity_field)
            if raw is not None and raw != self.entity_field_not_applicable:
                if raw in self.entity_names:
                    return self.entity_names[raw]
                return f"{self.entity_prefix}{raw + self.entity_offset}{self.entity_suffix}"
        return self.entity or self.observable.value

    def _decode_impl(self, message: EEPMessage) -> None:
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
                entity=self._resolve_entity(message),
                values=values,
                timestamp=time(),
                source=ObservationSource.TELEGRAM,
            )
        )


def pass_through_factory(
    observable: Observable,
    *more_observables: Observable,
    entity: str = "",
    entity_field: str | None = None,
    entity_field_not_applicable: int | None = None,
    entity_prefix: str = "",
    entity_offset: int = 0,
    entity_suffix: str = "",
    entity_names: dict[int, str] | None = None,
    value_field: str | None = None,
) -> ObserverFactory:
    """Return an ``ObserverFactory`` that creates a ``PassThroughObserver`` for ``observable``.

    Args:
        observable: The observable this observer reads and emits.
        more_observables: Further observables of the same entity, emitted in the same
            Observation as far as the message has values of them (e.g. ``Observable.SWITCH_STATE``
            beside ``Observable.OUTPUT_VALUE`` for a light). Not with ``value_field``.
        entity: The entity of the Observation, by its ID (defaults to observable.value).
            Also used as fallback when entity_field resolves to entity_field_not_applicable.
        entity_field: Optional field ID to build the entity's ID from (e.g. ``"I/O"`` for D2-01).
        entity_field_not_applicable: Raw field value meaning "not channel-specific"; falls back to entity.
        entity_prefix: Prefix prepended to the field value (e.g. ``"ch"`` → ``"ch1"``).
        entity_offset: Offset added to the raw field value (e.g. ``1`` to produce ``"ch1"`` from raw=0).
        entity_suffix: Suffix appended to the derived id (e.g. ``"_switch"`` → ``"ch1_switch"``).
        entity_names: Entity IDs by raw field value, for values that name an entity instead of
            numbering one (e.g. ``{1: "delivered_energy"}``); not for entity_field_not_applicable.
        value_field: Optional field ID whose value to emit instead of the observable's, for a telegram
            with several fields of the same observable (e.g. ``"SNW"`` for the sun west of A5-13-02).
    """
    return ObserverFactory(
        factory=lambda addr, cb: PassThroughObserver(
            device_address=addr,
            on_observation=cb,
            observable=observable,
            more_observables=more_observables,
            entity=entity,
            entity_field=entity_field,
            entity_field_not_applicable=entity_field_not_applicable,
            entity_prefix=entity_prefix,
            entity_offset=entity_offset,
            entity_suffix=entity_suffix,
            entity_names=dict(entity_names or {}),
            value_field=value_field,
        ),
    )
