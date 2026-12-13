from dataclasses import dataclass
from enum import IntEnum

from ...address import BroadcastAddress, DeviceAddress, SenderAddress
from ...eep.id import EEP
from ...eep.manufacturer import Manufacturer
from .rorg import RORG
from .telegram import ERP1Telegram


class UTEQueryRequestType(IntEnum):
    TEACH_IN = 0
    TEACH_IN_DELETION = 1
    TEACH_IN_OR_DELETION_OF_TEACH_IN = 2
    NOT_USED = 3


class UTEResponseType(IntEnum):
    NOT_ACCEPTED_GENERAL_REASON = 0
    ACCEPTED_TEACH_IN = 1
    ACCEPTED_DELETION_OF_TEACH_IN = 2
    NOT_ACCEPTED_EEP_NOT_SUPPORTED = 3


class CommunicationDuringEEPOperation(IntEnum):
    UNIDIRECTIONAL = 0
    BIDIRECTIONAL = 1


class CommandIdentifier(IntEnum):
    TEACH_IN_QUERY = 0
    TEACH_IN_RESPONSE = 1


class EEPTeachInResponseMessageExpectation(IntEnum):
    RESPONSE_EXPECTED = 0
    NO_TEACH_IN_RESPONSE = 1


@dataclass
class UTEMessage:
    communication_during_eep_operation: CommunicationDuringEEPOperation
    teach_in_response_message_expectation: EEPTeachInResponseMessageExpectation | None
    request_type: UTEQueryRequestType | UTEResponseType
    command: CommandIdentifier
    number_of_channels_to_be_taught_in: int
    manufacturer: Manufacturer
    eep: EEP

    sender: SenderAddress | None = None
    """Not part of the UTE message itself. Will be filled in if created using the from_erp1 class method."""

    destination: DeviceAddress | BroadcastAddress | None = None
    """Not part of the UTE message itself. Is autofilled when creating a response message using the response_for_query class method."""

    manufacturer_id: int | None = None
    """The 11-bit manufacturer ID as received, also of a manufacturer that Manufacturer does not list (manufacturer is then Manufacturer.RESERVED); a response echoes it. None if the message was not decoded from ERP1."""

    @classmethod
    def from_erp1(cls, telegram: ERP1Telegram) -> "UTEMessage":
        if telegram.rorg != RORG.RORG_UTE:
            raise ValueError(f"Invalid RORG for UTE: {telegram.rorg}")

        if len(telegram.telegram_data) < 7:
            raise ValueError(
                f"Invalid data length for UTE: {len(telegram.telegram_data)} bytes but expected 7 bytes"
            )

        communication_during_eep_operation = CommunicationDuringEEPOperation(
            telegram.bitstring_raw_value(0, 1)
        )

        command = CommandIdentifier(telegram.bitstring_raw_value(4, 4))

        teach_in_response_message_expectation: (
            EEPTeachInResponseMessageExpectation | None
        ) = None
        if command == CommandIdentifier.TEACH_IN_QUERY:
            teach_in_response_message_expectation = (
                EEPTeachInResponseMessageExpectation(telegram.bitstring_raw_value(1, 1))
            )

        request_type_value = telegram.bitstring_raw_value(2, 2)
        request_type = (
            UTEQueryRequestType(request_type_value)
            if command == CommandIdentifier.TEACH_IN_QUERY
            else UTEResponseType(request_type_value)
        )

        number_of_channels_to_be_taught_in = telegram.data_byte(5)

        manufacturer_id_lsb = telegram.data_byte(4)
        manufacturer_id_msb = telegram.data_byte(3) & 0b00000111
        manufacturer_id = (manufacturer_id_msb << 8) | manufacturer_id_lsb

        manufacturer = Manufacturer.from_id(manufacturer_id) or Manufacturer.RESERVED

        eep = EEP([telegram.data_byte(0), telegram.data_byte(1), telegram.data_byte(2)])

        return cls(
            communication_during_eep_operation=communication_during_eep_operation,
            teach_in_response_message_expectation=teach_in_response_message_expectation,
            request_type=request_type,
            command=command,
            number_of_channels_to_be_taught_in=number_of_channels_to_be_taught_in,
            manufacturer=manufacturer,
            eep=eep,
            sender=telegram.sender,
            destination=telegram.destination,
            manufacturer_id=manufacturer_id,
        )

    @classmethod
    def response_for_query(
        cls, query: UTEMessage, response_type: UTEResponseType, sender: SenderAddress
    ) -> UTEMessage:
        if query.command != CommandIdentifier.TEACH_IN_QUERY:
            raise ValueError("Could not create response for non-query.")

        return UTEMessage(
            communication_during_eep_operation=query.communication_during_eep_operation,
            teach_in_response_message_expectation=None,
            request_type=response_type,
            command=CommandIdentifier.TEACH_IN_RESPONSE,
            number_of_channels_to_be_taught_in=query.number_of_channels_to_be_taught_in,
            manufacturer=query.manufacturer,
            eep=query.eep,
            sender=sender,
            destination=query.sender,  # send response back to sender of query
            manufacturer_id=query.manufacturer_id,
        )

    def to_erp1(self) -> ERP1Telegram:
        if self.command != CommandIdentifier.TEACH_IN_RESPONSE:
            raise ValueError(
                "Only teach-in response messages can be converted to ERP1 for sending."
            )
        if self.sender is None:
            raise ValueError("A UTE message needs a sender to be sent.")
        manufacturer_id = (
            self.manufacturer_id
            if self.manufacturer_id is not None
            else self.manufacturer.id
        )
        if manufacturer_id is None:
            raise ValueError(
                f"{self.manufacturer} has no EnOcean manufacturer ID to send."
            )

        telegram = ERP1Telegram(
            rorg=RORG.RORG_UTE,
            telegram_data=bytes(7),
            sender=self.sender,
            destination=self.destination,
        )

        # Byte 0: control byte
        telegram.set_bitstring_raw_value(
            0, 1, self.communication_during_eep_operation.value
        )
        # bit 1 is teach_in_response_message_expectation — not applicable for responses, leave 0
        telegram.set_bitstring_raw_value(2, 2, self.request_type.value)
        telegram.set_bitstring_raw_value(4, 4, self.command.value)

        # Byte 1: number of channels
        telegram.set_bitstring_raw_value(8, 8, self.number_of_channels_to_be_taught_in)

        # Byte 2: manufacturer ID LSB
        telegram.set_bitstring_raw_value(16, 8, manufacturer_id & 0xFF)

        # Byte 3: manufacturer ID MSB (lower 3 bits only)
        telegram.set_bitstring_raw_value(24, 8, (manufacturer_id >> 8) & 0x07)

        # Bytes 4-6: EEP (type, func, rorg)
        telegram.set_bitstring_raw_value(32, 8, self.eep.type)
        telegram.set_bitstring_raw_value(40, 8, self.eep.func)
        telegram.set_bitstring_raw_value(48, 8, self.eep.rorg)

        return telegram
