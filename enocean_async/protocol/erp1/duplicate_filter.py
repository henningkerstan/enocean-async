"""Recognise telegrams that arrive twice: own telegrams echoed by a repeater, and repeated copies."""

from collections.abc import Callable
import time

from ..esp3.packet import ESP3Packet
from .telegram import ERP1Telegram, RepeaterCount

_REMEMBERED = 2.0
"""How long a telegram is remembered, in seconds."""

_COPY_DELAY = 0.15
"""How long copies of a telegram may be on their way, in seconds.

A received telegram is remembered for only this time once its sender has sent a different one, or if
it was itself received through a repeater.

It is a compromise, based on recordings of real devices: a repeater took up to 0.12 seconds to
send a telegram again, and two quick presses of the same button were only 0.16 seconds apart.
"""


class _FingerprintCache:
    """Fingerprints of recent telegrams, at most ``max_size``, each kept for a time of its own."""

    def __init__(self, max_size: int) -> None:
        self.max_size = max_size
        self.__entries: list[tuple[bytes, float, float]] = []
        """Tuples of fingerprint, time added and time of expiry."""

    def add(self, fingerprint: bytes, ttl: float) -> None:
        """Remember a fingerprint for ``ttl`` seconds.

        Expired entries are dropped, and the oldest one if the cache is full.
        """
        now = time.monotonic()
        self.__entries = [entry for entry in self.__entries if entry[2] > now]
        if len(self.__entries) >= self.max_size:
            self.__entries.pop(0)
        self.__entries.append((fingerprint, now, now + ttl))

    def shorten_ttl(self, ttl: float, applies_to: Callable[[bytes], bool]) -> None:
        """Let some fingerprints expire earlier: ``ttl`` seconds after they were added.

        ``applies_to`` tells for each fingerprint whether it is one of them.
        """
        self.__entries = [
            (fp, added, min(expires, added + ttl) if applies_to(fp) else expires)
            for fp, added, expires in self.__entries
        ]

    def __contains__(self, fingerprint: object) -> bool:
        now = time.monotonic()
        return any(
            fp == fingerprint and expires > now for fp, _, expires in self.__entries
        )


class DuplicateFilter:
    """Recognises received telegrams that the gateway has already sent or processed.

    A repeater receives a telegram and sends it again, with a higher repeater count in the status
    byte. So the gateway may receive:

    - **its own echo:** a telegram that the gateway itself has sent. It is recognised by RORG, data
      and sender.
    - **a repeated copy:** a telegram that the gateway has already received, directly from the
      device or through another repeater. It is recognised by RORG, data, sender and the status
      without the repeater count: two RPS telegrams may differ only in the status bits T21 and NU.

    Telegrams are remembered for 2 seconds. The number remembered is limited, so that a flood of
    telegrams cannot fill the memory.

    **Quick successive clicks:** each press of the same button is the same telegram. If the second
    one arrives only through a repeater, it looks like a copy of the first. What tells them apart is
    the release in between. So once a device has sent a different telegram, its earlier ones are
    remembered for only 0.15 seconds, which is enough for copies that are still on their way. The
    same goes for the releases, which are all the same telegram, too.

    **Several repeaters:** if the gateway does not hear the device itself, the first repeated
    telegram counts, and those of the other repeaters are its copies. It is remembered for only 0.15
    seconds as well: the next one may already be the next click.
    """

    def __init__(self) -> None:
        self.__sent = _FingerprintCache(max_size=32)
        self.__received = _FingerprintCache(max_size=64)

    @staticmethod
    def __fingerprint(erp1: ERP1Telegram) -> bytes:
        return bytes([erp1.rorg]) + erp1.telegram_data + bytes(erp1.sender.bytelist)

    @classmethod
    def __repeat_fingerprint(cls, erp1: ERP1Telegram) -> bytes:
        return cls.__fingerprint(erp1) + bytes([erp1.status & 0xF0])

    @staticmethod
    def __sender(repeat_fingerprint: bytes) -> bytes:
        """Read the sender from a repeat fingerprint: the 4 bytes before the status byte."""
        return repeat_fingerprint[-5:-1]

    def remember_sent(self, packet: ESP3Packet) -> None:
        """Remember a sent RADIO_ERP1 packet, to recognise its echo."""
        self.__sent.add(packet.data[:-1], _REMEMBERED)

    def is_own_echo(self, erp1: ERP1Telegram) -> bool:
        """Whether the telegram is one we sent recently, echoed back by a repeater."""
        return self.__fingerprint(erp1) in self.__sent

    def is_repeated_copy(self, erp1: ERP1Telegram) -> bool:
        """Whether the telegram is a repeated copy of one we received recently.

        A telegram that comes directly from the device is never a copy. Each telegram that is no
        copy is remembered, to recognise its copies.
        """
        fingerprint = self.__repeat_fingerprint(erp1)
        is_original = erp1.repeater_count in (
            RepeaterCount.Original,
            RepeaterCount.ShallNotBeRepeated,
        )
        if not is_original and fingerprint in self.__received:
            return True

        # The telegram is new, e.g. the release of a button. If the device now sends an earlier
        # telegram again, e.g. for a second press, that is no copy: forget the earlier ones soon.
        sender = self.__sender(fingerprint)
        self.__received.shorten_ttl(
            _COPY_DELAY,
            lambda other: other != fingerprint and self.__sender(other) == sender,
        )
        self.__received.add(fingerprint, _REMEMBERED if is_original else _COPY_DELAY)
        return False
