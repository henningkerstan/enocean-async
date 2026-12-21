"""Recognise telegrams that arrive twice: own telegrams echoed by a repeater, and repeated copies."""

import time

from ..esp3.packet import ESP3Packet
from .telegram import ERP1Telegram, RepeaterCount


class _FingerprintCache:
    """Fingerprints of recent telegrams, each kept for ``ttl`` seconds, at most ``max_size``."""

    def __init__(self, ttl: float, max_size: int) -> None:
        self.ttl = ttl
        self.max_size = max_size
        self.__entries: list[tuple[bytes, float]] = []

    def add(self, fingerprint: bytes) -> None:
        """Remember a fingerprint; expired entries are dropped, and the oldest one when full."""
        now = time.monotonic()
        cutoff = now - self.ttl
        self.__entries = [(fp, ts) for fp, ts in self.__entries if ts > cutoff]
        if len(self.__entries) >= self.max_size:
            self.__entries.pop(0)
        self.__entries.append((fingerprint, now))

    def __contains__(self, fingerprint: object) -> bool:
        cutoff = time.monotonic() - self.ttl
        return any(fp == fingerprint and ts > cutoff for fp, ts in self.__entries)


class DuplicateFilter:
    """Recognises received telegrams that the gateway has already sent or processed.

    - **Own echo:** a repeater sends our own telegram back to us. Its fingerprint is RORG, data and
      sender, the ESP3 data of the sent telegram without its status byte.
    - **Repeated copy:** a repeater relays a telegram that we have already received as the original.
      Its fingerprint adds the status byte without the repeater count, as two RPS telegrams may
      differ in the T21 and NU bits of the status only.

    Both are remembered for 2 seconds; the number of telegrams remembered is bounded, as telegrams
    are untrusted input.
    """

    def __init__(self) -> None:
        self.__sent = _FingerprintCache(ttl=2.0, max_size=32)
        self.__received = _FingerprintCache(ttl=2.0, max_size=64)

    @staticmethod
    def __fingerprint(erp1: ERP1Telegram) -> bytes:
        return bytes([erp1.rorg]) + erp1.telegram_data + bytes(erp1.sender.bytelist)

    @classmethod
    def __repeat_fingerprint(cls, erp1: ERP1Telegram) -> bytes:
        return cls.__fingerprint(erp1) + bytes([erp1.status & 0xF0])

    def remember_sent(self, packet: ESP3Packet) -> None:
        """Remember a sent RADIO_ERP1 packet, to recognise its echo."""
        self.__sent.add(packet.data[:-1])

    def is_own_echo(self, erp1: ERP1Telegram) -> bool:
        """Whether the telegram is one we sent recently, echoed back by a repeater."""
        return self.__fingerprint(erp1) in self.__sent

    def is_repeated_copy(self, erp1: ERP1Telegram) -> bool:
        """Whether the telegram is a repeated copy of one we received recently.

        An original (not repeated, or not to be repeated) is never a copy; it is remembered, so
        that its repeated copies are recognised.
        """
        fingerprint = self.__repeat_fingerprint(erp1)
        if erp1.repeater_count in (
            RepeaterCount.Original,
            RepeaterCount.ShallNotBeRepeated,
        ):
            self.__received.add(fingerprint)
            return False
        return fingerprint in self.__received
