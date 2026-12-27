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

    It reads the value that EEPHandler put into ``EEPMessage.values`` (or, with ``field_id``,
    ``EEPMessage.field_values``), which makes it EEP-agnostic, and passes it on unchanged, whatever
    the observable's kind: scalar, binary or enum (including button events).
    """

    observable: Observable = field(kw_only=True)
    """The observable to read from ``EEPMessage.values`` and emit as an Observation."""

    more_observables: tuple[Observable, ...] = field(default=(), kw_only=True)
    """Further observables of the same entity, emitted in the same Observation as far as the
    message has values of them, e.g. the switch state of a light beside its output value. An
    Observation is emitted if the message has a value of any of them. Not with ``field_id``."""

    entity_id: str = field(default="", kw_only=True)
    """Entity ID for the emitted Observation. Defaults to observable.value when empty."""

    entity_id_field: str | None = field(default=None, kw_only=True)
    """If set, derive entity_id from the raw value of this field (``message.raw``)."""

    entity_id_not_applicable: int | None = field(default=None, kw_only=True)
    """Raw entity_id_field value that means 'not channel-specific'; falls back to entity_id."""

    entity_id_prefix: str = field(default="", kw_only=True)
    """Prefix prepended to the field value when building entity_id from entity_id_field (e.g. ``"ch"``)."""

    entity_id_offset: int = field(default=0, kw_only=True)
    """Integer added to the raw field value when building entity_id from entity_id_field (e.g. ``1`` to produce ``"ch1"`` from raw=0)."""

    entity_id_suffix: str = field(default="", kw_only=True)
    """Suffix appended when building entity_id from entity_id_field (e.g. ``"_switch_state"`` → ``"ch1_switch_state"``)."""

    entity_id_names: dict[int, str] = field(default_factory=dict, kw_only=True)
    """Entity IDs by raw value of entity_id_field, for values that name an entity instead of numbering one (e.g. ``{1: "delivered_energy"}``); they take precedence over prefix, offset and suffix, not over entity_id_not_applicable."""

    field_id: str | None = field(default=None, kw_only=True)
    """If set, emit the value of this field (``message.field_values``) instead of ``message.values[observable]``; for a telegram with several fields of the same observable."""

    def _resolve_entity_id(self, message: EEPMessage) -> str:
        """Determine the entity_id for this state change."""
        if self.entity_id_field is not None:
            raw = message.raw.get(self.entity_id_field)
            if raw is not None and raw != self.entity_id_not_applicable:
                if raw in self.entity_id_names:
                    return self.entity_id_names[raw]
                return f"{self.entity_id_prefix}{raw + self.entity_id_offset}{self.entity_id_suffix}"
        return self.entity_id or self.observable.value

    def _decode_impl(self, message: EEPMessage) -> None:
        if self.field_id is not None:
            v = message.field_values.get(self.field_id)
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
                entity=self._resolve_entity_id(message),
                values=values,
                timestamp=time(),
                source=ObservationSource.TELEGRAM,
            )
        )


def pass_through_factory(
    observable: Observable,
    *more_observables: Observable,
    entity_id: str = "",
    entity_id_field: str | None = None,
    entity_id_not_applicable: int | None = None,
    entity_id_prefix: str = "",
    entity_id_offset: int = 0,
    entity_id_suffix: str = "",
    entity_id_names: dict[int, str] | None = None,
    field_id: str | None = None,
) -> ObserverFactory:
    """Return an ``ObserverFactory`` that creates a ``PassThroughObserver`` for ``observable``.

    Args:
        observable: The observable this observer reads and emits.
        more_observables: Further observables of the same entity, emitted in the same
            Observation as far as the message has values of them (e.g. ``Observable.SWITCH_STATE``
            beside ``Observable.OUTPUT_VALUE`` for a light). Not with ``field_id``.
        entity_id: Static entity ID for the Observation (defaults to observable.value).
            Also used as fallback when entity_id_field resolves to entity_id_not_applicable.
        entity_id_field: Optional field ID to read the entity ID from (e.g. ``"I/O"`` for D2-01).
        entity_id_not_applicable: Raw field value meaning "not channel-specific"; falls back to entity_id.
        entity_id_prefix: Prefix prepended to the field value (e.g. ``"ch"`` → ``"ch1"``).
        entity_id_offset: Offset added to the raw field value (e.g. ``1`` to produce ``"ch1"`` from raw=0).
        entity_id_suffix: Suffix appended to the derived id (e.g. ``"_switch_state"`` → ``"ch1_switch_state"``).
        entity_id_names: Entity IDs by raw field value, for values that name an entity instead of
            numbering one (e.g. ``{1: "delivered_energy"}``); not for entity_id_not_applicable.
        field_id: Optional field ID whose value to emit instead of the observable's, for a telegram
            with several fields of the same observable (e.g. ``"SNW"`` for the sun west of A5-13-02).
    """
    return ObserverFactory(
        factory=lambda addr, cb: PassThroughObserver(
            device_address=addr,
            on_observation=cb,
            observable=observable,
            more_observables=more_observables,
            entity_id=entity_id,
            entity_id_field=entity_id_field,
            entity_id_not_applicable=entity_id_not_applicable,
            entity_id_prefix=entity_id_prefix,
            entity_id_offset=entity_id_offset,
            entity_id_suffix=entity_id_suffix,
            entity_id_names=dict(entity_id_names or {}),
            field_id=field_id,
        ),
    )
