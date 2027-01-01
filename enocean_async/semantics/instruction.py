"""Base class for typed device instructions on the send pipeline."""

from dataclasses import dataclass, field
from enum import IntEnum
import math
from typing import ClassVar

from .action import Action


@dataclass
class Instruction:
    """Base class for all typed device instructions.

    Subclasses must set ``action`` to the ``Action`` constant they represent,
    plus declare typed fields for every parameter the instruction requires.
    The corresponding EEP encoder receives the Instruction instance directly and translates
    its typed fields into raw EEP field values.

    A subclass checks the values of its fields against their documented ranges when it is
    created (in ``__post_init__``, with the ``_check_…`` methods), and raises ``ValueError`` for
    a value outside them. What depends on the device, its profile or its config (e.g. a
    position that a profile cannot keep) is checked by the encoder, when the instruction is sent.
    """

    action: ClassVar[Action]
    """The Action constant this instruction represents. Must be set by each subclass."""

    entity: str = field(default="", kw_only=True)
    """The entity of the device that is to take the instruction (e.g. ``"cover"``, ``"ch2_switch"``),
    by its ID as in ``Observation.entity``; ``""`` for the device as a whole. Encoders use this to
    determine the target channel or sub-unit."""

    def _check_whole_number(
        self, name: str, *allowed: range | int, optional: bool = False
    ) -> None:
        """Raise ``ValueError`` unless the field is a whole number in one of *allowed* (ranges
        or single values), or ``None`` if it is optional."""
        value = getattr(self, name)
        if value is None and optional:
            return
        if (
            isinstance(value, int)
            and not isinstance(value, bool)
            and any(
                value in part if isinstance(part, range) else value == part
                for part in allowed
            )
        ):
            return
        parts = [
            f"{part.start}–{part.stop - 1}" if isinstance(part, range) else str(part)
            for part in allowed
        ]
        if optional:
            parts.append("None")
        raise ValueError(f"{name} must be {' or '.join(parts)}, got {value!r}")

    def _check_number(
        self,
        name: str,
        low: float,
        high: float,
        *,
        or_zero: bool = False,
        optional: bool = False,
    ) -> None:
        """Raise ``ValueError`` unless the field is a number from *low* to *high*, or 0 with
        *or_zero*, or ``None`` if it is optional."""
        value = getattr(self, name)
        if value is None and optional:
            return
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            and (low <= value <= high or (or_zero and value == 0))
        ):
            return
        zero = "0 or " if or_zero else ""
        none = " or None" if optional else ""
        raise ValueError(
            f"{name} must be {zero}a number from {low} to {high}{none}, got {value!r}"
        )

    def _check_flag(self, *names: str, optional: bool = False) -> None:
        """Raise ``ValueError`` unless each field is ``True`` or ``False``, or ``None`` if they
        are optional."""
        for name in names:
            value = getattr(self, name)
            if isinstance(value, bool) or (value is None and optional):
                continue
            allowed = "True, False or None" if optional else "True or False"
            raise ValueError(f"{name} must be {allowed}, got {value!r}")

    def _convert_to_enum(self, name: str, enum: type[IntEnum]) -> None:
        """Replace the number of a field by the member of *enum* with that number; raise
        ``ValueError`` if there is none."""
        value = getattr(self, name)
        if isinstance(value, int) and not isinstance(value, bool) and value in enum:
            setattr(self, name, enum(value))
            return
        members = ", ".join(f"{member.name} ({member.value})" for member in enum)
        raise ValueError(f"{name} must be one of {members}, got {value!r}")
