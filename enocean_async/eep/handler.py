import logging
from typing import Any

from ..protocol.erp1.telegram import RORG, ERP1Telegram
from ..semantics.types import DeviceConfig
from .message import EEPMessage, EEPMessageType, RawEEPMessage, ValueWithContext
from .profile import EEPDataField, EEPSpecification


class EEPHandler:
    """An EEP handler is responsible for encoding and decoding messages for a specific EEP."""

    def __init__(self, eep: EEPSpecification) -> None:
        self.__eep = eep
        self.__logger = logging.getLogger(__name__)

    def decode(
        self, telegram: ERP1Telegram, config: DeviceConfig | None = None
    ) -> EEPMessage:
        """Convert an ERP1Telegram into an EEPMessage."""

        msg = EEPMessage(
            sender=telegram.sender,
            eep=self.__eep.eep,
            # ESP3 reports the signal strength in dBm without its minus sign
            rssi=-telegram.rssi if telegram.rssi is not None else None,
        )

        if telegram.destination is not None and not telegram.destination.is_broadcast:
            msg.destination = telegram.destination

        # a telegram with another RORG than the EEP's own, which the EEP declares: it has its own fields
        other = self.__eep.other_rorg_telegrams.get(int(telegram.rorg))
        if other is not None:
            msg.message_type = EEPMessageType(
                id=0, description=other.name or f"{telegram.rorg.simple_name} telegram"
            )
            self.__decode_fields(msg, telegram, other.datafields, config)
            return msg

        # a telegram with another RORG that the EEP does not declare (e.g. the 4BS voltage telegram
        # of a 1BS contact): the EEP's fields would read it wrongly
        if int(telegram.rorg) != self.__eep.eep.rorg:
            self.__logger.debug(
                f"{telegram.rorg.simple_name} telegram for EEP {self.__eep.eep}, which does not declare this RORG; ignoring telegram."
            )
            return msg

        # determine the command/telegram type based on the EEP's cmd_size and cmd_offset, if applicable
        cmd_value = 0

        if self.__eep.cmd_size > 0 and self.__eep.cmd_offset is not None:
            offset = (
                self.__eep.cmd_offset
                if self.__eep.cmd_offset >= 0
                else len(telegram.telegram_data) * 8 + self.__eep.cmd_offset
            )

            cmd_value = telegram.bitstring_raw_value(
                offset=offset, size=self.__eep.cmd_size
            )

        if cmd_value not in self.__eep.telegrams:
            self.__logger.debug(
                f"Unknown telegram command 0x{cmd_value:02X} for EEP {self.__eep.eep}; ignoring telegram."
            )
            return msg

        msg.message_type = EEPMessageType(
            id=cmd_value,
            description=self.__eep.telegrams[cmd_value].name or f"Telegram {cmd_value}",
        )

        self.__decode_fields(
            msg, telegram, self.__eep.telegrams[cmd_value].datafields, config
        )
        return msg

    def __decode_fields(
        self,
        msg: EEPMessage,
        telegram: ERP1Telegram,
        datafields: list[EEPDataField],
        config: DeviceConfig | None,
    ) -> None:
        """Decode the given fields of a telegram into the message, with the values of its observables."""

        # First pass: collect all raw values
        for field in datafields:
            if field.in_status:
                msg.raw[field.id] = (
                    telegram.status >> (8 - field.offset - field.size)
                ) & ((1 << field.size) - 1)
                continue
            msg.raw[field.id] = telegram.bitstring_raw_value(
                offset=field.offset, size=field.size
            )

        # Second pass: decode the values with context (for field interdependencies)
        for field in datafields:
            raw_value = msg.raw[field.id]
            value: Any = None

            if field.range_enum is not None:
                value = field.range_enum.get(raw_value, f"Unknown({raw_value})")
            elif field.in_status:
                value = raw_value
            elif field.range_max is not None and field.scale_max_fn is not None:
                value = telegram.bitstring_scaled_value(
                    offset=field.offset,
                    size=field.size,
                    range_min=field.range_min,
                    range_max=field.range_max,
                    scale_min=field.scale_min_fn(msg.raw),
                    scale_max=field.scale_max_fn(msg.raw),
                )
            else:
                value = raw_value

            unit = field.unit_fn(msg.raw) or None  # "" treated as None (no unit)
            msg.decoded[field.id] = ValueWithContext(
                name=field.name or field.id, value=value, unit=unit
            )

        # Third pass: observables from fields — copy the decoded values of fields to their observables.
        # An observable that several fields of the telegram carry (e.g. the sun intensity west,
        # south and east of A5-13-02) has no single value: only field_values holds those.
        observables = [f.observable for f in datafields if f.observable is not None]
        shared = {o for o in observables if observables.count(o) > 1}
        for field in datafields:
            if field.observable is not None and field.id in msg.decoded:
                raw = msg.raw[field.id]
                if field.range_enum is not None and raw not in field.range_enum:
                    # a value the enumeration does not know (reserved or not used) is no value of the observable
                    continue
                # range_max is always set by EEPDataField.__post_init__
                assert field.range_max is not None
                low, high = sorted((field.range_min, field.range_max))
                if not low <= raw <= high:
                    # a value outside the valid range (e.g. 251...255 of a field valid for 0...250) is no measurement
                    continue
                if field.observable_values is not None:
                    if raw not in field.observable_values:
                        continue
                    value = ValueWithContext(
                        name=field.name or field.id,
                        value=field.observable_values[raw],
                        unit=None,
                    )
                elif field.true_values is None:
                    value = msg.decoded[field.id]
                elif (
                    field.false_values is not None
                    and raw not in field.true_values
                    and raw not in field.false_values
                ):
                    # a value that is declared to mean neither
                    continue
                else:
                    # a two-state value: a bool, not the text of the enumeration
                    value = ValueWithContext(
                        name=field.name or field.id,
                        value=raw in field.true_values,
                        unit=None,
                    )
                msg.field_values[field.id] = value
                if field.observable not in shared:
                    msg.values[field.observable] = value

        # Fourth pass: computed observables, e.g. from several fields.
        # A field of this telegram that carries the observable is its only source here (e.g. the
        # switch state of the RPS confirmation of A5-38-08.ELTAKO), so that values and
        # field_values never disagree.
        cfg = config or {}
        for observable, compute in self.__eep.computed_observables.items():
            if observable in observables:
                continue
            result = compute(msg.raw, msg.decoded, cfg)
            if result is not None:
                msg.values[observable] = result

    def encode(self, message: RawEEPMessage) -> ERP1Telegram:
        """Convert a RawEEPMessage into an ERP1Telegram.

        The message must have:
        - message.sender set to a valid sender address (BaseAddress or EURID) for the gateway
        - message.message_type.id set to the telegram command value (0 for single-telegram EEPs)
        - message.raw_values[field_id] = <int> for each field to encode

        Raises:
            ValueError: if message.sender is None or the telegram type is unknown.
        """
        if message.sender is None:
            raise ValueError("message.sender must be set before encoding")

        cmd_value = message.message_type.id if message.message_type else 0

        if cmd_value not in self.__eep.telegrams:
            raise ValueError(
                f"Unknown telegram type {cmd_value} for EEP {self.__eep.eep}"
            )

        telegram_def = self.__eep.telegrams[cmd_value]
        datafields = telegram_def.datafields
        buffer_size = telegram_def.byte_size

        rorg = RORG(self.__eep.eep.rorg)
        erp1 = ERP1Telegram(
            rorg=rorg,
            telegram_data=bytes(buffer_size),
            sender=message.sender,
            destination=message.destination,
        )

        # Write each field's raw value
        for f in datafields:
            if f.in_status:
                continue
            raw = message.raw.get(f.id)
            if raw is None:
                self.__logger.debug(
                    f"encode: field '{f.id}' not provided for EEP {self.__eep.eep}; defaulting to 0."
                )
                raw = 0
            erp1.set_bitstring_raw_value(offset=f.offset, size=f.size, value=raw)

        # Write CMD bits last so they are never overwritten by the field loop
        # (the CMD field may also appear in datafields for decoding purposes).
        if self.__eep.cmd_size > 0 and self.__eep.cmd_offset is not None:
            cmd_bit_offset = (
                self.__eep.cmd_offset
                if self.__eep.cmd_offset >= 0
                else buffer_size * 8 + self.__eep.cmd_offset
            )
            erp1.set_bitstring_raw_value(
                offset=cmd_bit_offset, size=self.__eep.cmd_size, value=cmd_value
            )

        return erp1

    def __call__(
        self, telegram: ERP1Telegram, config: DeviceConfig | None = None
    ) -> EEPMessage:
        """Allow decoder instances to be called like functions."""
        return self.decode(telegram, config)
