import asyncio
from collections.abc import Coroutine, Iterable, Sequence
from dataclasses import dataclass, replace
import logging
import time
from typing import Any, Callable, cast
from warnings import deprecated

import serialx

from enocean_async.semantics.instructions.learning import LearningToggle

from .address import EURID, BaseAddress, DeviceAddress, SenderAddress
from .device import Device
from .eep import EEP_SPECIFICATIONS
from .eep.device_type import DeviceType
from .eep.handler import EEPHandler
from .eep.id import EEP
from .eep.message import EEPMessage
from .eep.profile import EEPSpecification
from .learning_session import LearningSession
from .protocol.erp1.duplicate_filter import DuplicateFilter
from .protocol.erp1.fourbs import (
    FourBSLearnStatus,
    FourBSLearnType,
    FourBSTeachInResult,
    FourBSTeachInTelegram,
)
from .protocol.erp1.gateway_teach_in import GatewayTeachInResult, teach_in_answer
from .protocol.erp1.signal import SignalMessage
from .protocol.erp1.telegram import RORG, ERP1Telegram
from .protocol.erp1.ute import (
    EEPTeachInResponseMessageExpectation,
    UTEMessage,
    UTEQueryRequestType,
    UTEResponseType,
)
from .protocol.esp2.protocol import EnOceanSerialProtocol2
from .protocol.esp3.common_command import CommonCommandTelegram
from .protocol.esp3.packet import ESP3Packet, ESP3PacketType
from .protocol.esp3.protocol import EnOceanSerialProtocol3
from .protocol.esp3.response import ResponseCode, ResponseTelegram
from .protocol.serial_protocol import SerialProtocol
from .protocol.version import VersionIdentifier, VersionInfo
from .semantics.action import Action
from .semantics.device_spec import DeviceSpec
from .semantics.entity import Entity, EntityCategory, EnumOptions, NumberRange
from .semantics.instruction import Instruction
from .semantics.instructions.learn_telegram import LearnTelegram
from .semantics.observable import Observable
from .semantics.observation import Observation, ObservationCallback, ObservationSource
from .semantics.observers.metadata import MetaDataObserver
from .semantics.observers.observer import Observer
from .semantics.signal import SIGNAL_ENTITIES, signal_reading

MAX_KNOWN_SENDERS = 4096
"""Senders that are not registered devices and are remembered as seen. Any radio telegram can name a new sender, so the number must have a limit; the one seen first is forgotten first."""

_PORT_RELEASE_TIMEOUT = 1.0
"""Seconds to wait for the serial port to be released after closing the connection. A port whose pending output cannot be sent is only released by the operating system much later."""
_RECONNECT_FIRST_DELAY = 2.0
"""Seconds before the first attempt to reconnect; each further attempt waits twice as long."""
_RECONNECT_MAX_DELAY = 300.0
"""The longest wait between two attempts to reconnect, in seconds."""

_METADATA_ENTITIES = [
    Entity(
        id="rssi",
        observables=frozenset({Observable.RSSI}),
        category=EntityCategory.DIAGNOSTIC,
    ),
    Entity(
        id="last_seen",
        observables=frozenset({Observable.LAST_SEEN}),
        category=EntityCategory.DIAGNOSTIC,
    ),
    Entity(
        id="telegram_count",
        observables=frozenset({Observable.TELEGRAM_COUNT}),
        category=EntityCategory.DIAGNOSTIC,
    ),
]

_METADATA_ENTITY_IDS = frozenset(entity.id for entity in _METADATA_ENTITIES)

_GATEWAY_SOURCE_OBSERVABLES = frozenset(
    {
        Observable.CONNECTION_STATUS,
        Observable.LEARNING_ACTIVE,
        Observable.LEARNING_REMAINING,
    }
)

_SENDER_CONFIG_KEYS = frozenset({"learning_sender", "default_sender"})
"""Gateway config keys whose value is a sender slot string."""


_GATEWAY_BASE_ENTITIES: list[Entity] = [
    Entity(
        id="connection_status",
        observables=frozenset({Observable.CONNECTION_STATUS}),
        category=EntityCategory.DIAGNOSTIC,
    ),
    Entity(
        id="telegrams_received",
        observables=frozenset({Observable.TELEGRAMS_RECEIVED}),
        category=EntityCategory.DIAGNOSTIC,
    ),
    Entity(
        id="telegrams_sent",
        observables=frozenset({Observable.TELEGRAMS_SENT}),
        category=EntityCategory.DIAGNOSTIC,
    ),
    Entity(
        id="learning_active",
        observables=frozenset({Observable.LEARNING_ACTIVE}),
        category=EntityCategory.DIAGNOSTIC,
    ),
    Entity(
        id="learning_remaining",
        observables=frozenset({Observable.LEARNING_REMAINING}),
        category=EntityCategory.DIAGNOSTIC,
    ),
    Entity(
        id="learning_toggle",
        actions=frozenset({Action.LEARNING_TOGGLE}),
        category=EntityCategory.CONFIG,
    ),
    Entity(
        id="learning_timeout",
        config_spec=EnumOptions(options=("30", "60", "120", "300"), default="30"),
        category=EntityCategory.CONFIG,
    ),
]


@dataclass
class SendResult:
    """Result of sending a packet to the EnOcean module."""

    response: ResponseTelegram | None
    """Response of the module; ``None`` if it did not answer within 500 ms, or if nothing was sent
    (also when an instruction is kept as a device's answer, see ``EEPSpecification.listens_only_after_sending``)."""

    duration_ms: float | None
    """Time from sending to the response (or to the timeout) in ms; ``None`` if nothing was sent:
    because the gateway is not connected, or because an instruction is kept as a device's answer."""

    @property
    def confirmed(self) -> bool:
        """Whether the module answered that it took the telegram (``ResponseCode.OK``)."""
        return (
            self.response is not None and self.response.return_code is ResponseCode.OK
        )

    @property
    def refused(self) -> bool:
        """Whether the module answered with an error, so that the telegram was not sent.

        False without a response: a module that did not answer in time may have sent it.
        """
        return (
            self.response is not None
            and self.response.return_code is not ResponseCode.OK
        )


@dataclass
class _TeachInWait:
    """A teach-in sent with ``Gateway.teach_in()`` that waits for the device's answer."""

    sender: SenderAddress | None
    """The sender given to ``teach_in()``; ``None`` for the device's sender."""

    answer: asyncio.Future[GatewayTeachInResult]


@dataclass
class _KeptInstruction:
    """An instruction kept as the answer for a device that listens only right after it has sent
    (``EEPSpecification.listens_only_after_sending``)."""

    instruction: Instruction
    sender: SenderAddress | None
    """The sender given to ``send_instruction()``; ``None`` for the device's sender at the time."""

    in_flight: bool = False
    """Whether an answer built from it is queued or being sent. Until it is out, further telegrams
    of the device get none of their own: any telegram naming the device as sender would queue
    another."""


def _config_value_error(entity: Entity, value: Any) -> str | None:
    """Why a value is not valid for a config entity; ``None`` if it is valid."""
    spec = entity.config_spec
    if isinstance(spec, NumberRange):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return f"{entity.id!r} must be a number, got {value!r}"
        if not spec.min_value <= value <= spec.max_value:
            return f"{entity.id!r} must be between {spec.min_value} and {spec.max_value}, got {value!r}"
    elif isinstance(spec, EnumOptions) and value not in spec.options:
        options = spec.options
        # the sender choices have 130 options: name the first and the last ones only
        shown = (
            ", ".join(options)
            if len(options) <= 10
            else f"{', '.join(options[:4])}, …, {', '.join(options[-2:])}"
        )
        return f"{entity.id!r} must be one of {shown}, got {value!r}"
    return None


def _base_id_offsets(base_id: BaseAddress) -> range:
    """Offsets of the sender addresses a base ID provides: 0–127.

    The highest base ID FF:FF:FF:80 provides only 0–126, because FF:FF:FF:80 + 127 is the broadcast address.
    """
    return range(0, min(128, 0xFFFFFFFF - int(base_id)))


def _sender_to_slot_string(
    sender: SenderAddress | None, base_id: BaseAddress | None
) -> str:
    """Convert a concrete sender address to the ``sender_slot`` config string."""
    if sender is None or base_id is None:
        return "auto"
    if isinstance(sender, EURID):
        return "eurid"
    offset = int(sender) - int(base_id)
    if offset in _base_id_offsets(base_id):
        return str(offset)
    return "auto"


# callback types
type ESP3Callback = Callable[[ESP3Packet], None]
type ERP1Callback = Callable[[ERP1Telegram], None]
type EEPMessageCallback = Callable[[EEPMessage], None]
type UTECallback = Callable[[UTEMessage], None]
type SignalCallback = Callable[[SignalMessage], None]
type ResponseCallback = Callable[[ResponseTelegram], None]
type NewDeviceCallback = Callable[[DeviceAddress], None]
type ParsingFailedCallback = Callable[[str], None]


type DeviceTaughtInCallback = Callable[[DeviceAddress, EEP], None]
type DeviceEntityAddedCallback = Callable[[DeviceAddress, Entity, Observation], None]


@dataclass
class CallbackWithFilter:
    callback: Callable
    sender_filter: SenderAddress | None = None


@dataclass
class ERP1CallbackWithFilter(CallbackWithFilter):
    callback: ERP1Callback


@dataclass
class EEPCallbackWithFilter(CallbackWithFilter):
    callback: EEPMessageCallback


class BaseIDChangeError(Exception):
    pass


class Gateway:
    """EnOcean gateway that connects to a serial port and processes incoming ESP3 packets.

    A module which speaks ESP2 can be connected as well: its packets are translated to and from ESP3 at the serial layer, so everything else works on ESP3 packets."""

    def __init__(
        self,
        port: str,
        baudrate: int | None = None,
        protocol: SerialProtocol = SerialProtocol.ESP3,
    ) -> None:
        """Create an instance of an EnOcean gateway that connects to the supplied port and processes incoming packets.

        Args:
            port: The serial port of the EnOcean module, or the URL of a module reachable over the network, which serialx opens (e.g. ``socket://`` or ``rfc2217://``). Secrets in the URL's query (``key``, ``password``, ``noise_psk``) are left out of log messages and exceptions.
            baudrate: The baudrate of the serial connection. Defaults to the baudrate the serial protocol specifies (57600 for ESP3, 9600 for ESP2).
            protocol: The serial protocol the EnOcean module speaks. Defaults to ESP3.
        """
        # logging
        self._logger = logging.getLogger(__name__)
        from enocean_async import __version__

        # serial connection, transport and protocol parameters
        self.__port: str = port
        self.__redacted_port: str = serialx.redact_uri(port)
        """The port for log messages and exceptions: a URL's secrets replaced."""

        self._logger.info(
            f"enocean-async v{__version__} Gateway init on {self.__redacted_port}."
        )
        self.__serial_protocol: SerialProtocol = SerialProtocol(protocol)
        self.__baudrate: int = (
            baudrate
            if baudrate is not None
            else self.__serial_protocol.default_baudrate
        )
        self.__transport: serialx.SerialTransport | None = None
        self.__protocol: EnOceanSerialProtocol2 | EnOceanSerialProtocol3 | None = None

        # cached information about the connected module (to avoid unnecessary requests for information that doesn't change)
        self.__version_info: VersionInfo | None = None
        self.__base_id_remaining_write_cycles: int | None = None
        self.__base_id: BaseAddress | None = None

        # device and EEP management
        # insertion-ordered and bounded (MAX_KNOWN_SENDERS): senders come from unauthenticated radio telegrams
        self.__known_senders: dict[SenderAddress, None] = {}
        self.__eep_handlers: dict[EEP, EEPHandler] = {}
        self.__devices: dict[DeviceAddress, Device] = {}
        # senders promised in a UTE teach-in response that the module has not sent yet, by device:
        # the device is registered only once the response is out, and its slot is not given away meanwhile
        self.__pending_ute_senders: dict[DeviceAddress, SenderAddress] = {}
        # instructions kept as the answer for devices that listen only right after they have sent
        # (listens_only_after_sending), by device
        self.__kept_instructions: dict[DeviceAddress, _KeptInstruction] = {}
        # teach-ins that wait for the device's answer (teach_in()), by device
        self.__teach_in_waits: dict[DeviceAddress, _TeachInWait] = {}
        self.__observation_callbacks: list[ObservationCallback] = []

        # callbacks
        self.__esp3_receive_callbacks: list[ESP3Callback] = []
        self.__erp1_receive_callbacks: list[ERP1CallbackWithFilter] = []
        self.__ute_receive_callbacks: list[UTECallback] = []
        self.__signal_receive_callbacks: list[SignalCallback] = []
        self.__eep_receive_callbacks: list[EEPCallbackWithFilter] = []
        self.__parsing_failed_callbacks: list[ParsingFailedCallback] = []
        self.__response_callbacks: list[ResponseCallback] = []
        self.__new_device_callbacks: list[NewDeviceCallback] = []
        self.__device_taught_in_callbacks: list[DeviceTaughtInCallback] = []
        self.__device_entity_added_callbacks: list[DeviceEntityAddedCallback] = []
        self.__esp3_send_callbacks: list[ESP3Callback] = []

        # send handling
        self.__send_lock: asyncio.Lock = asyncio.Lock()
        self.__send_future: asyncio.Future | None = None

        # the running learning session, if any
        self.__learning_session: LearningSession | None = None

        # gateway config (in-memory; integration re-applies at startup)
        self.config: dict[str, Any] = {
            "learning_timeout": "30",
            "learning_sender": "auto",
            "default_sender": "auto",
        }

        # gateway device counters (ERP1 only; not reset on reconnect)
        self.__erp1_received: int = 0
        self.__erp1_sent: int = 0
        self.__connection_status: str = "disconnected"

        # auto-reconnect
        self.__reconnect_task: asyncio.Task | None = None
        self.__stopped: bool = False

        # background tasks (teach-in response sends); tracked for clean cancellation on stop()
        self.__background_tasks: set[asyncio.Task] = set()

        # own telegrams echoed back and repeated copies relayed by repeaters are dropped
        self.__duplicate_filter = DuplicateFilter()

        self.auto_reconnect: bool = True
        """If True (default), automatically attempt to reconnect when the connection is lost. Set to False to disable reconnection entirely."""

    # ------------------------------------------------------------------
    # callback registration
    # ------------------------------------------------------------------
    def add_esp3_received_callback(self, cb: ESP3Callback) -> None:
        """Add a callback that will be called for every received ESP3 packet.

        This is a low-level callback that will be called for every ESP3 packet as they are received from the serial port, before any parsing or processing. This can be useful for debugging or for implementing custom processing of ESP3 packets that is not covered by the built-in functionality of the Gateway class."""
        self.__esp3_receive_callbacks.append(cb)

    def add_esp3_send_callback(self, cb: ESP3Callback) -> None:
        """Add a callback that will be called for every ESP3 packet that is sent to the EnOcean module.

        This can be useful for debugging or for implementing custom logging of sent packets."""
        self.__esp3_send_callbacks.append(cb)

    def add_device_taught_in_callback(self, cb: DeviceTaughtInCallback) -> None:
        """Add a callback fired after a device is successfully taught in and auto-registered.

        The callback receives the device address and its EEP.
        It fires for UTE and 4BS-with-profile teach-ins that carry a complete EEP.
        It also fires if a re-teach-in (UTE or 4BS) changed the EEP of a registered device.
        For a UTE teach-in that expects a response, the device is registered, and the callback
        fires, only once the module has sent the response.
        """
        self.__device_taught_in_callbacks.append(cb)

    def add_new_device_callback(self, cb: NewDeviceCallback) -> None:
        """Add a callback that will be called for every newly detected EURID from incoming ERP1 telegrams.

        BaseAddress senders (other controllers/gateways) are silently tracked but do not trigger this callback.
        Only the last `MAX_KNOWN_SENDERS` senders that are not registered devices are remembered: one that was forgotten and sends again is reported as new again.
        This can be useful for implementing custom handling of new devices."""
        self.__new_device_callbacks.append(cb)

    def add_erp1_received_callback(
        self, cb: ERP1Callback, sender_filter: SenderAddress | None = None
    ) -> None:
        """Add a callback that will be called for every received ERP1 telegram. If sender_filter is provided, the callback will only be called for telegrams that have a sender address matching the filter.

        This is a semi-high-level callback that will be called for every received ERP1 telegram after parsing and basic processing, but before any EEP-specific decoding. This can be useful for handling ERP1 telegrams in a custom way, for example by implementing custom decoding for specific RORGs or by handling telegrams from unknown devices."""
        self.__erp1_receive_callbacks.append(ERP1CallbackWithFilter(cb, sender_filter))

    def add_eep_message_received_callback(
        self, cb: EEPMessageCallback, sender_filter: SenderAddress | None = None
    ) -> None:
        """Add a callback that will be called for every received ERP1 telegram that could successfully be decoded as an EEP message. If sender_filter is provided, the callback will only be called for messages that have a sender address matching the filter.

        This is a high-level callback that will be called for every received EEP message after parsing, basic processing, and EEP-specific decoding. Prerequisite for this callback to be called for a message are:
        - the sender address of the message is known (by adding it to this gateway as known-device along with its eep), and
        - there is an EEPHandler capable of handling the eep of the sender device."""
        self.__eep_receive_callbacks.append(EEPCallbackWithFilter(cb, sender_filter))

    def add_ute_received_callback(self, cb: UTECallback) -> None:
        self.__ute_receive_callbacks.append(cb)

    def add_signal_received_callback(self, cb: SignalCallback) -> None:
        """Add a callback that will be called for every received SIGNAL telegram, from any sender."""
        self.__signal_receive_callbacks.append(cb)

    def add_device_entity_added_callback(self, cb: DeviceEntityAddedCallback) -> None:
        """Add a callback fired when a registered device gets an entity it did not have when it was added.

        That happens the first time a device reports a reading in a SIGNAL telegram, e.g. its
        energy level (no EEP says whether a device sends one), or the first time it reports an
        optional entity of its EEP, e.g. a further channel of a meter (``ch2_counter``). The
        callback receives the device address, the entity and the reading that made it known;
        ``device_spec(address)`` includes the entity from then on. The same reading is emitted as
        an Observation right after, in the same iteration of the event loop: an application that
        sets its entity up later takes the reading from this callback. Hand the ID of the entity
        to ``add_device(additional_entities=...)`` the next time, so that the device has it from the
        start.
        """
        self.__device_entity_added_callbacks.append(cb)

    def add_parsing_failed_callback(self, cb: ParsingFailedCallback) -> None:
        self.__parsing_failed_callbacks.append(cb)

    def add_response_callback(self, cb: ResponseCallback) -> None:
        self.__response_callbacks.append(cb)

    def add_observation_callback(self, cb: ObservationCallback) -> None:
        """Add a callback that is called for every Observation emitted by a device observer.

        The current gateway connection status is replayed immediately to the new subscriber
        (if the base ID is already known), so callers do not need to register before
        ``start()`` to receive the initial state.
        """
        self.__observation_callbacks.append(cb)
        if (device_address := self.device_address) is not None:
            try:
                loop = asyncio.get_running_loop()
                loop.call_soon(
                    cb,
                    Observation(
                        device=device_address,
                        entity="connection_status",
                        values={Observable.CONNECTION_STATUS: self.__connection_status},
                        timestamp=time.time(),
                        source=ObservationSource.GATEWAY,
                    ),
                )
            except RuntimeError:
                self._logger.debug(
                    "No running event loop when registering observation callback; connection status will be delivered on next state change."
                )

    # ------------------------------------------------------------------
    # start and stop
    # ------------------------------------------------------------------
    def __create_protocol(self) -> EnOceanSerialProtocol2 | EnOceanSerialProtocol3:
        """Create the serial protocol instance matching the module's serial protocol."""
        if self.__serial_protocol is SerialProtocol.ESP2:
            return EnOceanSerialProtocol2(self)
        return EnOceanSerialProtocol3(self)

    def __disconnect(self) -> None:
        self.__stopped = True
        if self.__transport is not None:
            self.__transport.close()
            self.__transport = None
            self._logger.info(
                f"Serial connection to EnOcean module on {self.__redacted_port} closed"
            )

    async def __disconnect_and_wait(self) -> None:
        """Close the serial connection and wait until the serial port is released.

        The transport closes the port in the background. Without waiting, opening the same port again right away (e.g. to try another serial protocol) can find it still in use.
        """
        transport = self.__transport
        self.__disconnect()
        if transport is None:
            return
        try:
            async with asyncio.timeout(_PORT_RELEASE_TIMEOUT):
                # shielded, so that giving up does not cancel the transport's own close
                await asyncio.shield(transport.wait_closed())
        except TimeoutError:
            self._logger.debug(
                f"Serial port {self.__redacted_port} was not released within {_PORT_RELEASE_TIMEOUT} s."
            )

    async def start(self, auto_reconnect: bool = True) -> None:
        """Open the serial connection to the EnOcean module and start processing incoming packets.

        Args:
            auto_reconnect: If True (default), automatically attempt to reconnect when the
                            connection is lost. Set to False to disable reconnection entirely.
        """
        self.__stopped = False
        self.auto_reconnect = auto_reconnect
        loop = asyncio.get_running_loop()

        # 1. connect to the serial port and set up the protocol
        try:
            (
                self.__transport,
                protocol,
            ) = await serialx.create_serial_connection(
                loop,
                self.__create_protocol,
                self.__port,
                baudrate=self.__baudrate,
                # serialx defaults to low latency on Linux, which makes an FTDI-based module
                # be polled every 1 ms instead of every 16 ms; EnOcean's traffic does not need it
                low_latency=False,
            )
            # the protocol is the one __create_protocol made
            self.__protocol = cast(
                EnOceanSerialProtocol2 | EnOceanSerialProtocol3, protocol
            )

            self._logger.info(
                f"Successfully connected to EnOcean module on {self.__redacted_port} at baudrate {self.__baudrate}"
            )
        except Exception as e:
            self._logger.warning(
                f"Failed to connect to EnOcean module on {self.__redacted_port} at baudrate {self.__baudrate}: {e}."
            )
            self.__disconnect()
            raise ConnectionError(
                f"Failed to connect to EnOcean module on {self.__redacted_port} at baudrate {self.__baudrate}: {e}"
            ) from e

        # 2. read the base ID, also if it is known from an earlier start: a module must answer, and
        # it may be another one than before; if this fails, the connection is likely unusable and we
        # close it immediately instead of leaving it open in a broken state
        try:
            base_id, remaining_write_cycles = await self.__read_base_id()
        except Exception as e:
            self._logger.warning(
                f"Failed to fetch base ID from EnOcean module on {self.__redacted_port}: {e}. Connection will be closed."
            )
            await self.__disconnect_and_wait()
            raise ConnectionError(
                f"Failed to fetch base ID from EnOcean module on {self.__redacted_port}: {e}"
            ) from e

        # 3. read the version info (as the base ID); if this fails, the connection is likely unusable and we close it immediately instead of leaving it open in a broken state
        try:
            version_info = await self.__read_version_info()
        except Exception as e:
            self._logger.warning(
                f"Failed to fetch version info from EnOcean module on {self.__redacted_port}: {e}. Connection will be closed."
            )
            await self.__disconnect_and_wait()
            raise ConnectionError(
                f"Failed to fetch version info from EnOcean module on {self.__redacted_port}: {e}"
            ) from e

        if self.__base_id is not None and base_id != self.__base_id:
            self._logger.warning(
                f"The EnOcean module on {self.__redacted_port} has another base ID than before ({self.__base_id} → {base_id}), e.g. another module: "
                "the sender slots of the devices belong to the old base ID, so the module refuses to send from them."
            )
        self.__base_id = base_id
        if remaining_write_cycles is not None:
            self.__base_id_remaining_write_cycles = remaining_write_cycles
        self.__version_info = version_info

        self.__set_connection_status("connected")

    async def stop(self) -> None:
        """Stop the gateway. This closes the serial connection to the EnOcean module, waits until the serial port is released and stops all background tasks and the observers of the devices, so that none of their timers reports afterwards. The devices stay registered: the gateway can be started again."""
        self.__stopped = True
        self.stop_learning()
        self.__stop_observers()

        # if a reconnect task is running, cancel it and wait for it to finish to avoid racing with the cleanup logic below
        if self.__reconnect_task is not None:
            self.__reconnect_task.cancel()
            try:
                await self.__reconnect_task
            except asyncio.CancelledError, Exception:
                pass
            self.__reconnect_task = None

        # Re-assert: start() unconditionally resets __stopped = False, so if it
        # ran inside __try_to_reconnect during the await above, the flag is wrong.
        self.__stopped = True

        # cancel any background tasks (e.g. pending teach-in response sends) to avoid them running after the connection is closed and trying to send on a closed transport; wait for them to finish to ensure clean shutdown
        for task in self.__background_tasks:
            task.cancel()
        await asyncio.gather(*self.__background_tasks, return_exceptions=True)
        self.__background_tasks.clear()

        if self.__send_future is not None and not self.__send_future.done():
            # the send gets no response, as on a timeout; cancelling would cancel the caller instead
            self.__send_future.set_result(None)
        for address in list(self.__teach_in_waits):
            self.__end_teach_in_wait(address)

        await self.__disconnect_and_wait()

        # again, for the timers a telegram started while the port was still open
        self.__stop_observers()

    def __stop_observers(self) -> None:
        """Stop the observers of all devices: their timers end and report nothing any more."""
        for device in self.__devices.values():
            for observer in device.observers:
                observer.stop()

    def is_valid_sender(self, sender: SenderAddress) -> bool:
        """Return ``True`` if *sender* is a valid sender for this gateway.

        Valid senders are the gateway's EURID (if the module has one) and any
        ``BaseAddress`` in the range ``base_id … base_id+127`` (``+126`` for the base ID
        FF:FF:FF:80). Returns ``False`` if the gateway's base ID or EURID is not yet
        cached (before ``start()``).
        """
        if self.eurid is not None and sender == self.eurid:
            return True
        if isinstance(sender, BaseAddress) and self.base_id is not None:
            offset = int(sender) - int(self.base_id)
            return offset in _base_id_offsets(self.base_id)
        return False

    @property
    def sender_slots(self) -> dict[SenderAddress, list[DeviceAddress]]:
        """Return every valid sender address mapped to the list of devices using it.

        Keys are the gateway EURID and BaseID+0…+127 (+126 for the base ID FF:FF:FF:80).
        An empty list means the address is unoccupied.  Normally each BaseID+n slot
        holds at most one device, but ``list`` handles manual duplicates gracefully.

        Useful for building a sender-address selection UI: present each address with
        an indication of whether it is already in use and, if so, by which device.
        Pass the chosen ``BaseAddress`` as ``sender_id`` to `start_learning`
        to override automatic allocation (the gateway EURID is a technically valid
        but poor choice as a learning sender).

        Returns an empty dict if the gateway's base ID or version info is not yet
        cached (before ``start()``). A module which does not report its EURID (ESP2) has no EURID key.
        """
        if self.base_id is None or self.__version_info is None:
            return {}
        base_number = int(self.base_id)

        # Group registered devices by their assigned sender address
        occupied: dict[SenderAddress, list[DeviceAddress]] = {}
        for device in self.__devices.values():
            if device.sender is not None:
                occupied.setdefault(device.sender, []).append(device.address)

        senders: list[SenderAddress] = [
            BaseAddress(base_number + i) for i in _base_id_offsets(self.base_id)
        ]
        if self.eurid is not None:
            senders.insert(0, self.eurid)
        return {s: occupied.get(s, []) for s in senders}

    async def start_learning(
        self,
        timeout: int = 30,
        allow_teach_out: bool = False,
        sender_id: SenderAddress | None = None,
        for_device: DeviceAddress | None = None,
    ) -> None:
        """Start learning mode for pairing new EnOcean devices.

        This method enables the gateway to learn new device configurations. When learning mode
        is active, the gateway will accept teach-in telegrams from EnOcean devices. The learning
        session will automatically terminate after the specified timeout period.

        Args:
            timeout: Duration in seconds before learning mode automatically stops. Defaults to 30.
            allow_teach_out: If True, teach-out requests are honored during this session.
                Defaults to False.
            sender_id: Sender address used in UTE responses. Defaults to the gateway's base ID.
            for_device: If set, only accept teach-in telegrams from this specific EURID.
                All other teach-in telegrams are ignored during the learning window.
        """

        base_id = self.base_id
        if base_id is None:
            raise RuntimeError(
                "Cannot start learning mode: gateway's base ID is not set. Ensure the gateway is properly connected and configured."
            )

        if sender_id is not None and not self.is_valid_sender(sender_id):
            raise ValueError(
                f"Invalid sender_id {sender_id} for learning mode. Must be a valid sender address for this gateway."
            )

        if self.__learning_session is not None:
            self.__learning_session.cancel_timers()
        session = LearningSession(
            sender=sender_id if sender_id is not None else base_id,
            allow_teach_out=allow_teach_out,
            focus_device=for_device,
            deadline=time.monotonic() + timeout,
        )
        self.__learning_session = session

        if sender_id is not None:
            sender_info = f"Manually selected sender {session.sender}"
        else:
            next_sender = self.__next_free_sender()
            if next_sender is not None:
                sender_info = (
                    f"Gateway selected sender {base_id} (base ID) for destination-addressed devices and "
                    f"{next_sender} (base ID + {int(next_sender) - int(base_id)}) for sender-addressed devices"
                )
            else:
                sender_info = f"Gateway selected sender {base_id} (base ID), but no sender-addressed slots are available; consider freeing up sender-addressed slots"
        focus_info = f" Focused on {for_device}." if for_device else ""
        self._logger.info(
            f"Learning mode started.{focus_info} {sender_info}. Learning mode will timeout after {timeout} seconds."
        )
        session.timeout_handle = asyncio.get_running_loop().call_later(
            timeout, self.stop_learning
        )
        self.__emit_gateway_observation(
            "learning_active", Observable.LEARNING_ACTIVE, True
        )
        self.__emit_gateway_observation(
            "learning_remaining", Observable.LEARNING_REMAINING, timeout
        )
        session.tick_handle = asyncio.get_running_loop().call_later(
            1, self.__tick_learning_remaining
        )

    def stop_learning(self) -> None:
        """Stop learning mode."""
        if self.__learning_session is None:
            return
        self.__learning_session.cancel_timers()
        self.__learning_session = None
        self._logger.info("Learning mode stopped.")
        self.__emit_gateway_observation(
            "learning_active", Observable.LEARNING_ACTIVE, False
        )
        self.__emit_gateway_observation(
            "learning_remaining", Observable.LEARNING_REMAINING, 0
        )

    def __tick_learning_remaining(self) -> None:
        session = self.__learning_session
        if session is None:
            return
        remaining = max(0, round(session.deadline - time.monotonic()))
        self.__emit_gateway_observation(
            "learning_remaining", Observable.LEARNING_REMAINING, remaining
        )
        if remaining > 0:
            session.tick_handle = asyncio.get_running_loop().call_later(
                1, self.__tick_learning_remaining
            )
        else:
            session.tick_handle = None

    # ------------------------------------------------------------------
    # sending instructions and receiving responses
    # ------------------------------------------------------------------
    async def send_esp3_packet(self, packet: ESP3Packet) -> SendResult:
        """Send an ESP3 packet to the EnOcean module and wait up to 500ms for a response (as per ESP3 specification).

        It can be called from several coroutines at once (not from several threads); the sends are serialized using an internal lock, and each call waits for its response before the next send proceeds. The method returns a SendResult object containing the received response (if any) and the duration in milliseconds between sending the request and receiving the response.

        Raises:
            ValueError: If the packet cannot be expressed in the serial protocol of the connected module (e.g. a VLD telegram for an ESP2 module).
        """

        if not self.__transport or not self.__protocol:
            self._logger.warning(
                "Cannot send: gateway is not connected to an EnOcean module."
            )
            return SendResult(None, None)

        # serialize first: a packet the module's serial protocol cannot express raises here, before anything is sent
        frame = self.__protocol.serialize(packet)

        async with self.__send_lock:
            self.__send_future = asyncio.get_running_loop().create_future()

            try:
                self._logger.debug(
                    f"Sending ESP3 packet: {packet}. Waiting for response..."
                )
                start = time.perf_counter()

                # send the frame
                self.__transport.write(frame)
                if packet.packet_type == ESP3PacketType.RADIO_ERP1:
                    self.__duplicate_filter.remember_sent(packet)
                    # counted only once actually written: a packet which cannot be serialized or a missing connection must not count
                    self.__erp1_sent += 1
                    self.__emit_gateway_observation(
                        "telegrams_sent", Observable.TELEGRAMS_SENT, self.__erp1_sent
                    )
                self.__emit(self.__esp3_send_callbacks, packet)

                try:
                    response: ResponseTelegram | None = await asyncio.wait_for(
                        self.__send_future, timeout=0.5
                    )
                except TimeoutError:
                    end = time.perf_counter()
                    self._logger.debug(
                        f"No response to sent packet within 500ms. Duration: {(end - start) * 1000:.2f} ms"
                    )
                    return SendResult(None, (end - start) * 1000)

                # stop the timer and calculate duration
                end = time.perf_counter()

                self._logger.debug(
                    f"Received response to sent packet: {response}. Duration: {(end - start) * 1000:.2f} ms"
                )

                return SendResult(response, (end - start) * 1000)

            finally:
                self.__send_future = None

    async def send_instruction(
        self,
        destination: DeviceAddress,
        instruction: Instruction,
        sender: SenderAddress | None = None,
    ) -> SendResult:
        """Send a typed instruction to a registered device.

        Args:
            destination: The device's address (must have been registered via add_device()).
                         Used to look up the correct EEP; not necessarily the RF destination.
            instruction: A typed Instruction instance (e.g. CoverSetPositionAndAngle, CentralDim).
            sender: Sender address to use. If None, uses the device's registered sender
                    or falls back to the gateway's base ID.

        Returns:
            SendResult with the response and duration. For a device that listens only right after
            it has sent (``EEPSpecification.listens_only_after_sending``), nothing is sent at once: the
            instruction is kept and sent as the answer to each of the device's telegrams; the result
            then has neither a response nor a duration. The instruction is kept in memory only: after
            a restart of the gateway it has to be sent again. A sender given here stays with the
            kept instruction, also if the device is taught another sender later.

        The instruction's ``entity_id`` is either ``""``, for the device as a whole (e.g. all channels
        of a D2-01 actuator), or the ID of one of the device's entities in ``device_spec()`` that
        takes the instruction's action (e.g. ``"ch2_switch"`` for ``SetSwitchOutput``).

        Raises:
            ValueError: If the device is unknown, no entity of the device takes the instruction's
                action, the ``entity_id`` is not one of the device's entities or that entity does
                not take the action, or the instruction is not valid for the device (e.g. a position
                that its profile cannot keep). Nothing is sent then.
            ConnectionError: If not connected to the EnOcean module, e.g. while reconnecting.
                Nothing is sent then, and no sender slot is allocated.
        """
        device = self.__devices.get(destination)
        if device is None:
            raise ValueError(f"Unknown device {destination}: call add_device() first")
        explicit_sender = sender

        eep_id = device.eep

        if eep_id not in self.__eep_handlers:
            raise ValueError(f"No EEP handler loaded for {eep_id}")

        spec = EEP_SPECIFICATIONS[eep_id]
        self.__check_target(device, spec, instruction)

        if not self.is_connected:
            raise ConnectionError(
                f"Cannot send {instruction.action} to {destination}: not connected to the EnOcean module"
            )

        # LEARN_TELEGRAM bypasses the encoder path entirely — the fixed payload is sent directly.
        if instruction.action == Action.LEARN_TELEGRAM:
            if spec.learn_telegram_payload is None:
                raise ValueError(f"EEP {eep_id} has no learn_telegram_payload defined")
            # Resolve sender before building the telegram.
            # For sender-addressed EEPs (uses_addressed_sending=False) with no assigned slot,
            # allocate the next free BaseID+n slot so the Eltako device learns a unique sender.
            if sender is None:
                if device.sender:
                    sender = device.sender
                elif not spec.uses_addressed_sending:
                    sender = self.__next_free_sender()
                    if sender is None:
                        self._logger.warning(
                            f"LEARN_TELEGRAM for {destination}: no free sender slots; falling back to default sender."
                        )
                        sender = self.__resolve_default_sender()
                    if sender is not None:
                        self.__assign_sender(device, sender)
                else:
                    sender = self.__resolve_default_sender()
                    if sender is not None:
                        self.__assign_sender(device, sender)
            if sender is None:
                raise ValueError(
                    "Could not determine sender address; pass sender= explicitly or connect first"
                )
            erp1 = ERP1Telegram(
                rorg=RORG.RORG_4BS,
                telegram_data=spec.learn_telegram_payload,
                sender=sender,
                destination=None,
            )
            result = await self.send_esp3_packet(erp1.to_esp3())
            self._logger.info(
                f"Sent learn telegram {spec.learn_telegram_payload.hex()} "
                f"to {destination} from sender {sender}."
            )
            return result

        if instruction.action not in spec.encoders:
            raise ValueError(
                f"Instruction '{instruction.action}' is not supported for EEP {eep_id}"
            )

        # Resolve sender: explicit > device sender > default sender
        if sender is None:
            if device.sender:
                sender = device.sender
            else:
                sender = self.__resolve_default_sender()
                # Backfill: device was registered before base ID was available. Not for a
                # sender-addressed device: it keeps no sender until it is taught in, see add_device().
                if sender is not None and spec.uses_addressed_sending:
                    self.__assign_sender(device, sender)
                    self._logger.debug(
                        f"Device {destination} did not have a sender configured; using default sender {sender}."
                    )
        if sender is None:
            raise ValueError(
                "Could not determine sender address; pass sender= explicitly or connect first"
            )

        message: EEPMessage = spec.encoders[instruction.action](
            instruction, device.config
        )
        message.sender = sender
        # Only set a device-specific destination for addressed EEPs (e.g. VLD/D2), and for an
        # answer, which goes to the one device that has just sent.
        if spec.uses_addressed_sending or spec.listens_only_after_sending:
            message.destination = destination

        erp1 = self.__eep_handlers[eep_id].encode(message)
        if spec.listens_only_after_sending:
            # Encoded above to refuse a wrong instruction now; encoded again for each answer, with
            # the device's sender at that time.
            # a copy, so that a later change to the caller's instruction does not change the kept one;
            # a kept instruction is updated, not replaced, so that it keeps an answer in flight
            kept = self.__kept_instructions.get(destination)
            if kept is None:
                self.__kept_instructions[destination] = _KeptInstruction(
                    replace(instruction), explicit_sender
                )
            else:
                kept.instruction, kept.sender = replace(instruction), explicit_sender
            self._logger.info(
                f"Kept {instruction.action} for {destination}; it is sent as the answer to the "
                "device's next telegram."
            )
            return SendResult(response=None, duration_ms=None)

        # The observers get the instruction first: the device may answer before the module confirms
        # the telegram.
        observers = list(device.observers)
        for observer in observers:
            observer.notify_instruction(instruction)
        sent = False
        try:
            result = await self.send_esp3_packet(erp1.to_esp3())
            sent = result.duration_ms is not None and not result.refused
        finally:
            for observer in observers:
                observer.notify_instruction_result(instruction, sent)
        return result

    @deprecated(
        "send_command() is deprecated and will be removed in 1.0; use send_instruction() instead"
    )
    async def send_command(
        self,
        destination: DeviceAddress,
        command: Instruction,
        sender: SenderAddress | None = None,
    ) -> SendResult:
        """Old name of ``send_instruction()``."""
        return await self.send_instruction(destination, command, sender)

    @staticmethod
    def __check_target(
        device: Device, spec: EEPSpecification, instruction: Instruction
    ) -> None:
        """Refuse an instruction that no entity of the device takes, or whose ``entity_id`` names no
        entity of the device that takes it.

        The device's entities are those of its EEP, without those its product does not have, and
        the optional ones it has reported.

        Raises:
            ValueError: As described.
        """
        reported = [
            e for e in spec.optional_entities if e.id in device.additional_entities
        ]
        entities = [
            e
            for e in [*spec.entities, *reported]
            if e.id not in device.device_type.absent_entities
        ]
        if not any(instruction.action in entity.actions for entity in entities):
            raise ValueError(
                f"No entity of device {device.address} ({device.eep}) takes {instruction.action}"
            )
        if not instruction.entity_id:
            return
        entity = next((e for e in entities if e.id == instruction.entity_id), None)
        if entity is None:
            raise ValueError(
                f"Device {device.address} has no entity {instruction.entity_id!r}"
            )
        if instruction.action not in entity.actions:
            raise ValueError(
                f"Entity {instruction.entity_id!r} of device {device.address} does not take "
                f"{instruction.action}"
            )

    async def teach_in(
        self,
        address: DeviceAddress,
        sender: SenderAddress | None = None,
        timeout: float = 5.0,
    ) -> GatewayTeachInResult:
        """Teach the gateway in at a registered device with its learn telegram, and wait for its answer.

        Put the device into learn mode first (an Eltako actuator: its rotary switch to LRN). The
        gateway is taught in at the device, not the device at the gateway: it needs no learning
        mode of the gateway, and ``DeviceTaughtInCallback`` does not fire. The learn telegram is sent
        as ``send_instruction(address, LearnTelegram(), sender)`` sends it, so the device gets its sender
        slot the same way. A device whose profile acknowledges the learn telegram
        (``EEPSpecification.acknowledges_teach_in``) answers from its own address, see
        ``protocol/erp1/gateway_teach_in.py``.

        Args:
            address: The device's address (must have been registered via add_device()).
            sender: Sender address to teach; ``None`` for the device's sender, as with send_instruction().
            timeout: Seconds to wait for the device's answer.

        Returns:
            ``ACKNOWLEDGED`` or ``REJECTED`` by the device's answer; ``NO_ANSWER`` if none came within
            *timeout*, or if the gateway stopped or the device was removed meanwhile; ``SENT`` for a
            profile without an answer, right after sending; ``NOT_SENT`` at once if the module
            answered the learn telegram with an error.

        Raises:
            ValueError: As send_instruction(), e.g. for an unknown device or a profile without a learn
                telegram.
            ConnectionError: If not connected to the EnOcean module.
            RuntimeError: If a teach-in of the device is already waiting for its answer.
        """
        device = self.__devices.get(address)
        spec = EEP_SPECIFICATIONS.get(device.eep) if device is not None else None
        if spec is None or not spec.acknowledges_teach_in:
            # send_instruction() refuses an unknown device or EEP
            sent = await self.send_instruction(address, LearnTelegram(), sender)
            result = (
                GatewayTeachInResult.NOT_SENT
                if sent.refused
                else GatewayTeachInResult.SENT
            )
        else:
            result = await self.__teach_in_and_wait(address, sender, timeout)

        if result is GatewayTeachInResult.NOT_SENT:
            self._logger.warning(
                f"Teach-in of {address}: the module refused to send the learn telegram."
            )
        else:
            self._logger.info(f"Teach-in of {address}: {result}.")
        return result

    async def __teach_in_and_wait(
        self, address: DeviceAddress, sender: SenderAddress | None, timeout: float
    ) -> GatewayTeachInResult:
        """Send the learn telegram of a device that answers it, and wait for the answer."""
        if address in self.__teach_in_waits:
            raise RuntimeError(
                f"A teach-in of {address} is already waiting for its answer"
            )

        # waiting before sending, so that an answer that comes before the module's response to
        # the learn telegram is not missed
        wait = _TeachInWait(sender, asyncio.get_running_loop().create_future())
        self.__teach_in_waits[address] = wait
        try:
            sent = await self.send_instruction(address, LearnTelegram(), sender)
            if sent.refused:
                return GatewayTeachInResult.NOT_SENT
            try:
                async with asyncio.timeout(timeout):
                    return await wait.answer
            except TimeoutError:
                return GatewayTeachInResult.NO_ANSWER
        finally:
            if self.__teach_in_waits.get(address) is wait:
                del self.__teach_in_waits[address]

    def __end_teach_in_wait(self, address: DeviceAddress) -> None:
        """End a teach-in of the device that waits for its answer: it gets none."""
        wait = self.__teach_in_waits.get(address)
        if wait is not None and not wait.answer.done():
            wait.answer.set_result(GatewayTeachInResult.NO_ANSWER)

    def connection_made(self) -> None:
        # Intentional no-op. EnOceanSerialProtocol3.connection_made() forwards here after
        # storing the transport. Actual post-connect setup (fetch_base_id, fetch_version_info)
        # runs in start() once create_serial_connection() returns — do not add init logic here
        # as it would race with start()'s await chain.
        pass

    def connection_lost(self, exc: Exception | None) -> None:
        """Handle loss of connection to the EnOcean module; clean up state and, if auto_reconnect is enabled, start trying to reconnect."""
        self.__transport = None
        self.stop_learning()
        if self.__stopped:
            return
        if not self.auto_reconnect:
            self._logger.error(
                "Connection to EnOcean module lost and auto-reconnect is disabled. You must manually call start() to reconnect."
            )
            self.__set_connection_status("disconnected")
            return
        self._logger.warning(
            "Connection to EnOcean module lost, attempting to reconnect ..."
        )
        self.__set_connection_status("disconnected")
        self.__set_connection_status("reconnecting")
        if self.__reconnect_task is not None:
            self.__reconnect_task.cancel()
        self.__reconnect_task = asyncio.create_task(self.__try_to_reconnect())

    async def __try_to_reconnect(self) -> None:
        """Attempt to reconnect with exponential backoff until successful or stop() is called."""
        delay = _RECONNECT_FIRST_DELAY
        max_delay = _RECONNECT_MAX_DELAY
        attempt = 1
        while True:
            await asyncio.sleep(delay)
            delay = min(delay * 2, max_delay)

            try:
                self._logger.info(
                    f"Trying to reconnect to EnOcean module (attempt #{attempt}, next delay {delay:.0f}s)"
                )
                await self.start()
                self._logger.info("Reconnect successful")
                return
            except Exception:
                self._logger.debug(
                    f"Reconnection attempt #{attempt} failed, retrying in {delay:.0f}s."
                )

            attempt += 1

    # ------------------------------------------------------------------
    # device registry
    # ------------------------------------------------------------------
    def add_device(
        self,
        address: DeviceAddress,
        device_type: DeviceType,
        sender: SenderAddress | None = None,
        name: str | None = None,
        config: dict[str, Any] | None = None,
        additional_entities: Iterable[str] | None = None,
    ) -> None:
        """Register a device with its DeviceType (EEP + optional manufacturer/model).

        The address is the device's own EURID or, for a device another gateway speaks for (e.g. an actuator on a wired bus whose telegrams the bus gateway sends), a base address of that gateway.

        This allows the gateway to recognize incoming messages from this device and decode them according to the registered EEP (if a handler for that EEP is found).

        Args:
            config: Per-device configuration values keyed by entity ID (e.g. ``{"min_brightness": 20.0}``).
                    Missing keys are filled from the config of the product (``DeviceType.config``), then from
                    the EEP spec's entity ``config_spec.default`` values.
            additional_entities: IDs of the entities the device got in an earlier run because it
                    reported them (e.g. ``["energy_level", "ch2_counter"]``, see
                    ``add_device_entity_added_callback()``), so that it has them from the start. An
                    ID this version does not know is ignored.
        """
        if address in self.__devices:
            raise ValueError(f"Device {address} is already registered.")

        eep = device_type.eep
        spec = EEP_SPECIFICATIONS.get(eep)

        requested_additional_entities = set(additional_entities or ())
        known_additional_entities = SIGNAL_ENTITIES.keys() | {
            entity.id for entity in (spec.optional_entities if spec else [])
        }
        if unknown := requested_additional_entities - known_additional_entities:
            # e.g. stored by a version which knew more of them: the device is still added
            self._logger.warning(
                f"Device {address}: unknown additional entities {sorted(unknown)}; ignoring them."
            )

        if sender is None and spec is not None and not spec.uses_addressed_sending:
            # A sender-addressed device reacts to every telegram from a sender it has learned, so it
            # gets a sender slot of its own when the gateway teaches it in (LearnTelegram). Until then
            # it sends from the default sender, which a device taught in by an earlier version learned.
            self._logger.debug(
                f"No sender provided when adding sender-addressed device {address}; "
                "it gets its own sender slot when taught in."
            )
        elif sender is None:
            sender = self.__resolve_default_sender()
            if sender is None:
                self._logger.debug(
                    f"No sender provided when adding device {address} and base ID not yet fetched; "
                    "sender will be set on first send."
                )
            else:
                self._logger.debug(
                    f"No sender provided when adding device {address}; using default sender {sender}."
                )

        device = Device(
            address=address,
            device_type=device_type,
            name=name or str(address),
            sender=sender,
            additional_entities=requested_additional_entities
            & known_additional_entities,
        )
        self.__devices[address] = device
        self._logger.info(
            f"Added device with address {address}, EEP {eep} and sender {sender}"
        )

        # get the EEP handler for this EEP
        if eep not in self.__eep_handlers:
            if eep not in EEP_SPECIFICATIONS:
                self._logger.warning(
                    f"EEP {eep} is not supported. Messages from device {address} will not be decoded."
                )
                return
            self.__eep_handlers[eep] = EEPHandler(EEP_SPECIFICATIONS[eep])
            self._logger.info(f"Loaded EEP handler for previously unused EEP {eep}")
        else:
            self._logger.debug(f"Reusing existing EEP handler for EEP {eep}.")

        eep_spec = EEP_SPECIFICATIONS[eep]

        # populate device config: EEP defaults first, then the values of the product, then caller overrides
        device.config = {
            e.id: e.config_spec.default
            for e in eep_spec.entities
            if e.config_spec is not None and e.config_spec.default is not None
        }
        config_entities = {
            e.id: e for e in eep_spec.entities if e.config_spec is not None
        }
        for values in (device_type.config, config or {}):
            for key, value in values.items():
                entity = config_entities.get(key)
                error = _config_value_error(entity, value) if entity else None
                if error is not None:
                    # e.g. a stored value from a version with another valid range: the device is still added
                    self._logger.warning(
                        f"Device {address}: {error}; using the default {device.config.get(key)!r}."
                    )
                    continue
                device.config[key] = value

        # seed sender_slot from the assigned sender address
        device.config["sender_slot"] = _sender_to_slot_string(
            device.sender, self.__base_id
        )

        # build observer list from EEP observers
        if not eep_spec.observers:
            self._logger.debug(
                f"EEP {eep} has no observers; Observation processing unavailable for device {address}."
            )
            return

        cb = self.__on_observation
        observers: list[Observer] = [
            MetaDataObserver(device_address=address, on_observation=cb)
        ]
        for factory in eep_spec.observers:
            observers.append(factory(address, cb))

        device.observers = observers
        for observer in observers:
            observer.apply_config(device.config)
        self._logger.debug(
            f"Initialized device {address} with {len(device.observers)} observers"
        )

    def __change_device_type(self, device: Device, device_type: DeviceType) -> Device:
        """Register a device again with another device type, e.g. after a re-teach-in with another EEP.

        The observers and config defaults depend on the EEP, so the device is set up anew as by
        ``add_device()``. It keeps its name, its sender, the config values which the new EEP
        also has, and the entities it got because it reported them, as far as the new EEP has them.
        """
        new_spec = EEP_SPECIFICATIONS.get(device_type.eep)
        config_ids = (
            {e.id for e in new_spec.entities if e.config_spec is not None}
            if new_spec is not None
            else set()
        )
        kept_config = {k: v for k, v in device.config.items() if k in config_ids}
        optional_ids = {
            e.id for e in (new_spec.optional_entities if new_spec is not None else [])
        }
        kept_additional = {
            e
            for e in device.additional_entities
            if e in SIGNAL_ENTITIES or e in optional_ids
        }

        for observer in device.observers:
            observer.stop()
        del self.__devices[device.address]
        self.__kept_instructions.pop(device.address, None)
        self.__end_teach_in_wait(device.address)

        self.add_device(
            device.address,
            device_type,
            sender=device.sender,
            name=device.name,
            config=kept_config or None,
            additional_entities=kept_additional,
        )
        return self.__devices[device.address]

    def set_device_config(
        self, address: DeviceAddress, entity_id: str, value: Any
    ) -> None:
        """Update a single per-device config value (e.g. ``"min_brightness"``, ``"max_brightness"``).

        *entity_id* must be one of the config entities ``device_spec()`` gives the device, and
        *value* one of its options or within its range. For ``entity_id == "sender_slot"``, also
        updates ``device.sender`` and validates that the requested slot is not already taken by
        another registered device.

        Raises:
            ValueError: If the device is not registered, has no such config entity, the value is
                not valid for the config entity (outside its range or not one of its options),
                or the sender slot is already in use. The config is then unchanged.
        """
        device = self.__devices.get(address)
        if device is None:
            raise ValueError(f"Unknown device {address}")
        spec = self.device_spec(address)
        # a device whose EEP the library does not know has no device spec, but a sender slot
        entities = spec.entities if spec is not None else [self.__sender_slot_entity()]
        entity = next(
            (e for e in entities if e.id == entity_id and e.config_spec is not None),
            None,
        )
        if entity is None:
            raise ValueError(f"Device {address} has no config entity {entity_id!r}")
        if entity_id == "sender_slot" and isinstance(value, str):
            # for its clearer message, e.g. why an ESP2 module has no "eurid"
            self.__check_sender_slot_value(entity_id, value)
        error = _config_value_error(entity, value)
        if error is not None:
            raise ValueError(f"Device {address}: {error}")
        if entity_id == "sender_slot":
            new_sender = self.__resolve_sender_slot(value)
            if new_sender is not None and new_sender != self.base_id:
                for other in self.__devices.values():
                    if other.address != address and other.sender == new_sender:
                        raise ValueError(
                            f"Sender slot {value!r} is already used by device {other.address}"
                        )
            device.sender = new_sender
            self._logger.debug(
                f"Device {address}: sender_slot changed to {value!r} → sender={new_sender}"
            )
        device.config[entity_id] = value
        for observer in device.observers:
            observer.apply_config(device.config)

    @property
    def __has_eurid_sender(self) -> bool:
        """Whether the module can send with its EURID. An ESP2 module does not report its EURID, so it has no ``"eurid"`` sender slot."""
        return self.__serial_protocol is not SerialProtocol.ESP2

    def __sender_options(self) -> EnumOptions:
        """Sender slot choices: ``"auto"``, the offsets of the base ID and, for a module which
        reports its EURID, ``"eurid"``.

        The offsets are ``"0"``–``"127"``, ``"0"``–``"126"`` for the base ID FF:FF:FF:80, and
        ``"0"``–``"127"`` before the base ID is known (before ``start()``).
        """
        offsets = (
            _base_id_offsets(self.__base_id)
            if self.__base_id is not None
            else range(128)
        )
        options = ("auto", *(str(offset) for offset in offsets))
        if self.__has_eurid_sender:
            options += ("eurid",)
        return EnumOptions(options=options, default="auto")

    def __sender_slot_entity(self) -> Entity:
        """The ``sender_slot`` config entity every device gets."""
        return Entity(
            id="sender_slot",
            config_spec=self.__sender_options(),
            category=EntityCategory.CONFIG,
        )

    def __check_sender_slot_value(self, key: str, value: str) -> None:
        """Reject a sender slot the module does not have.

        Raises:
            ValueError: If *value* is ``"eurid"`` and the module does not report its EURID (ESP2),
                or if it is the offset 127 and the base ID is FF:FF:FF:80 (its address would be the
                broadcast address).
        """
        if value == "eurid" and not self.__has_eurid_sender:
            raise ValueError(
                f"{key!r} cannot be 'eurid': an {self.__serial_protocol.upper()} module does not report its EURID. Use 'auto' or a base ID offset ('0'–'127')."
            )
        if self.__base_id is not None and value.isdecimal():
            offsets = _base_id_offsets(self.__base_id)
            if int(value) not in offsets:
                raise ValueError(
                    f"{key!r} cannot be {value!r}: the base ID {self.__base_id} has the offsets 0–{offsets[-1]}."
                )

    def __resolve_sender_slot(self, value: str) -> SenderAddress | None:
        """Resolve a ``sender_slot`` string to a concrete sender address.

        Returns ``None`` when the slot is ``"auto"``, base_id is not available or the module
        does not have the slot.
        """
        if value == "auto":
            return None
        if value == "eurid":
            return self.eurid
        if self.__base_id is not None and value.isdecimal():
            offset = int(value)
            if offset in _base_id_offsets(self.__base_id):
                return BaseAddress(int(self.__base_id) + offset)
        return None

    def __resolve_default_sender(self) -> SenderAddress | None:
        """Resolve the gateway ``default_sender`` config value to a concrete sender address.

        ``"auto"`` maps to BaseID+0 (same as the historical hardcoded default).
        Returns ``None`` when the base ID is not yet available.
        """
        value = self.config.get("default_sender", "auto")
        if value == "auto":
            return self.__base_id
        resolved = self.__resolve_sender_slot(value)
        return resolved if resolved is not None else self.__base_id

    def __on_observation(self, observation: Observation) -> None:
        """Internal callback forwarding observer Observations to registered callbacks.

        Only an observation of one of the device's entities in ``device_spec()`` is emitted. An
        observation of an entity that the device's product does not have is dropped, and so is
        one of an entity the device does not have at all, e.g. of a channel beyond those of a
        D2-01 actuator, which an observer derives from the telegram. The first observation of an
        optional entity of the EEP adds the entity to the device: the entity-added callbacks get
        it before the observation is emitted.
        """
        device = self.__devices.get(observation.device)
        if device is None:
            self.__emit(self.__observation_callbacks, observation)
            return
        if observation.entity in device.device_type.absent_entities:
            return
        spec = EEP_SPECIFICATIONS.get(device.eep)
        if spec is not None and observation.entity not in device.additional_entities:
            entity = next(
                (e for e in spec.optional_entities if e.id == observation.entity), None
            )
            if entity is not None:
                self.__add_reported_entity(device, entity, observation)
        if not self.__has_entity(device, observation.entity):
            self._logger.debug(
                f"Device {device.address} has no entity {observation.entity!r}; "
                f"dropping the observation {observation.values}."
            )
            return
        self.__emit(self.__observation_callbacks, observation)

    @staticmethod
    def __has_entity(device: Device, entity_id: str) -> bool:
        """Whether *entity_id* is one of the device's entities that report values: of its EEP,
        added because it reported them, or the metadata entities. The product's absent entities
        are checked before."""
        if entity_id in device.additional_entities or entity_id in _METADATA_ENTITY_IDS:
            return True
        spec = EEP_SPECIFICATIONS.get(device.eep)
        return spec is not None and any(e.id == entity_id for e in spec.entities)

    def __add_reported_entity(
        self, device: Device, entity: Entity, observation: Observation
    ) -> None:
        """Add an entity a device has reported for the first time, and tell the callbacks.

        The entity-added callbacks get it before the observation is emitted.
        """
        device.additional_entities.add(entity.id)
        self._logger.info(
            f"Device {device.address} reports its {entity.id}; added the entity."
        )
        self.__emit(
            self.__device_entity_added_callbacks, device.address, entity, observation
        )

    def __emit_gateway_observation(
        self, entity: str, observable: Observable, value: object
    ) -> None:
        """Emit a gateway-device observation if the address of the gateway device is known."""
        device_address = self.device_address
        if device_address is None:
            return
        source = (
            ObservationSource.GATEWAY
            if observable in _GATEWAY_SOURCE_OBSERVABLES
            else ObservationSource.TELEGRAM
        )
        self.__emit(
            self.__observation_callbacks,
            Observation(
                device=device_address,
                entity=entity,
                values={observable: value},
                timestamp=time.time(),
                source=source,
            ),
        )

    def __set_connection_status(self, status: str) -> None:
        """Set the connection status (``is_connected`` depends on it) and emit it."""
        self.__connection_status = status
        self.__emit_gateway_observation(
            "connection_status", Observable.CONNECTION_STATUS, status
        )

    @property
    def is_connected(self) -> bool:
        """True if the gateway is currently connected to the EnOcean module."""
        return self.__transport is not None and self.__connection_status == "connected"

    @property
    def gateway_entities(self) -> list[Entity]:
        """Entities exposed by the gateway device itself.

        The sender choices offer the offsets of the base ID (``"0"``–``"126"`` for the base ID
        FF:FF:FF:80), and ``"eurid"`` only for a module which reports its EURID (not ESP2).
        """
        sender_options = self.__sender_options()
        return [
            *_GATEWAY_BASE_ENTITIES,
            Entity(
                id="learning_sender",
                config_spec=sender_options,
                category=EntityCategory.CONFIG,
            ),
            Entity(
                id="default_sender",
                config_spec=sender_options,
                category=EntityCategory.CONFIG,
            ),
        ]

    def set_gateway_config(self, key: str, value: str) -> None:
        """Update a gateway config value.

        Args:
            key: One of the config entities of ``gateway_entities`` (``"learning_timeout"``,
                ``"learning_sender"``, ``"default_sender"``).
            value: One of the entity's options.

        Raises:
            ValueError: If the gateway has no such config entity, or the value is not one of its
                options, e.g. ``"eurid"`` as a sender for a module which does not report its EURID
                (ESP2), or ``"127"`` for the base ID FF:FF:FF:80. The config is then unchanged.
        """
        entity = next(
            (
                e
                for e in self.gateway_entities
                if e.id == key and e.config_spec is not None
            ),
            None,
        )
        if entity is None:
            raise ValueError(f"The gateway has no config entity {key!r}")
        if key in _SENDER_CONFIG_KEYS and isinstance(value, str):
            # for its clearer message, e.g. why an ESP2 module has no "eurid"
            self.__check_sender_slot_value(key, value)
        error = _config_value_error(entity, value)
        if error is not None:
            raise ValueError(f"Gateway: {error}")
        self.config[key] = value

    async def send_gateway_instruction(self, instruction: Instruction) -> None:
        """Send an instruction to the gateway itself (not to a registered device).

        Args:
            instruction: A typed Instruction. Currently only ``LearningToggle()`` is supported.

        Raises:
            ValueError: If the instruction's action is not supported, or the learning sender is set
                to a slot or the EURID which the module has not reported yet (before ``start()``).
            RuntimeError: If learning is started with the learning sender ``"auto"`` before
                ``start()``, as ``start_learning()`` needs the base ID.
        """
        if isinstance(instruction, LearningToggle):
            if self.__learning_session is not None:
                self.stop_learning()
            else:
                timeout = int(self.config.get("learning_timeout", 30))
                sender_cfg = self.config.get("learning_sender", "auto")
                sender: SenderAddress | None
                if sender_cfg == "auto":
                    sender = None
                elif sender_cfg == "eurid":
                    self.__check_sender_slot_value("learning_sender", sender_cfg)
                    if self.eurid is None:
                        raise ValueError(
                            "Cannot start learning: gateway EURID not yet available."
                        )
                    sender = self.eurid
                else:
                    if self.base_id is None:
                        raise ValueError(
                            "Cannot start learning: gateway base ID not yet available."
                        )
                    # e.g. "127", set before the module reported the base ID FF:FF:FF:80
                    self.__check_sender_slot_value("learning_sender", sender_cfg)
                    sender = self.__resolve_sender_slot(sender_cfg)
                focus = instruction.for_device
                await self.start_learning(
                    timeout=timeout, sender_id=sender, for_device=focus
                )
        else:
            raise ValueError(
                f"Gateway instruction '{instruction.action}' is not supported."
            )

    @deprecated(
        "gateway_command() is deprecated and will be removed in 1.0; "
        "use send_gateway_instruction() instead"
    )
    async def gateway_command(self, command: Instruction) -> None:
        """Old name of ``send_gateway_instruction()``."""
        await self.send_gateway_instruction(command)

    def learning_sender_options(
        self, for_device: DeviceAddress | None = None
    ) -> list[tuple[str, SenderAddress | None, list[DeviceAddress]]]:
        """Return sender slot options for the ``learning_sender`` config entity.

        Each entry is ``(value, address, devices)`` where:

        - ``value`` — slot key: ``"auto"``, ``"0"``–``"127"``, or ``"eurid"``
        - ``address`` — resolved :class:`BaseAddress` or :class:`EURID` for that
          slot, or ``None`` for ``"auto"``
        - ``devices`` — list of :class:`EURID` for devices currently using that
          sender slot; empty list if unoccupied

        Slots occupied by other devices are excluded — only free slots and the slot
        already assigned to ``for_device`` (if provided) are included.

        Returns ``[("auto", None, [])]`` before ``start()`` (base ID not yet known).
        A module which does not report its EURID (ESP2) has no ``"eurid"`` slot.
        """
        result: list[tuple[str, SenderAddress | None, list[DeviceAddress]]] = [
            ("auto", None, [])
        ]

        # Slot 0 (BaseID+0) is for destination-addressed devices only;
        # omit it when for_device is a known sender-addressed device.
        spec = (
            EEP_SPECIFICATIONS.get(self.__devices[for_device].eep)
            if for_device is not None and for_device in self.__devices
            else None
        )
        sender_addressed = spec is not None and not spec.uses_addressed_sending

        # sender_slots lists the EURID first; it is an unusual choice, so it comes last here
        slots = sorted(self.sender_slots.items(), key=lambda s: isinstance(s[0], EURID))
        for sender, devices in slots:
            value = _sender_to_slot_string(sender, self.base_id)
            if value == "0" and sender_addressed:
                continue
            # for_device=None: show all slots; otherwise only free + own slot
            if for_device is None or not devices or for_device in devices:
                result.append((value, sender, devices))
        return result

    def remove_device(self, address: DeviceAddress) -> None:
        """Deregister a device by its sender address (EURID). This removes the device from the registry of known devices, so that incoming messages from this address will no longer be recognized as coming from a known device and will not be decoded as EEP messages."""
        if address in self.__devices:
            for observer in self.__devices[address].observers:
                observer.stop()
            del self.__devices[address]
            self.__kept_instructions.pop(address, None)
            self.__end_teach_in_wait(address)
            self.__known_senders.pop(address, None)
            self._logger.info(f"Removed device with address {address}")
        else:
            self._logger.warning(
                f"Tried to remove device with address {address}, but it was not found in the registry of known devices."
            )

    def device_spec(self, address: DeviceAddress) -> DeviceSpec | None:
        """Return a DeviceSpec for a registered device, or None if not found.

        The DeviceSpec describes what observables and actions the device supports,
        allowing integrations (e.g. Home Assistant) to create entities at setup time
        without waiting for the first incoming telegram. Only the entities for what a device
        reports in SIGNAL telegrams and the optional entities of its EEP (e.g. the further
        channels of a meter) can come later, see ``add_device_entity_added_callback()``.
        """
        device = self.__devices.get(address)
        if device is None:
            return None
        spec = EEP_SPECIFICATIONS.get(device.eep)
        if spec is None:
            return None
        sender_slot_entity = self.__sender_slot_entity()
        signal_readings = [
            entity
            for entity_id, entity in SIGNAL_ENTITIES.items()
            if entity_id in device.additional_entities
        ]
        extra_device = signal_readings + list(_METADATA_ENTITIES) + [sender_slot_entity]
        # the optional entities of the EEP that the device has reported, like the others of the EEP
        reported = [
            e for e in spec.optional_entities if e.id in device.additional_entities
        ]
        # a config entity tells the value the device starts with, which its product can set
        product_config = device.device_type.config
        entities = [
            replace(
                entity,
                config_spec=replace(
                    entity.config_spec, default=product_config[entity.id]
                ),
            )
            if entity.config_spec is not None
            and entity.id in product_config
            and _config_value_error(entity, product_config[entity.id]) is None
            else entity
            for entity in [*spec.entities, *reported]
            # an entity of the EEP that its product does not have is no entity of the device
            if entity.id not in device.device_type.absent_entities
        ]
        return DeviceSpec(
            device_type=device.device_type,
            entities=entities + extra_device,
        )

    @property
    def device_specs(self) -> dict[DeviceAddress, DeviceSpec]:
        """Return a DeviceSpec for every registered device, keyed by address.
        Devices whose EEP is not in the registry are silently skipped.
        """
        result: dict[DeviceAddress, DeviceSpec] = {}
        for address in self.__devices:
            ds = self.device_spec(address)
            if ds is not None:
                result[address] = ds
        return result

    # ------------------------------------------------------------------
    # Gateway properties and methods
    # ------------------------------------------------------------------
    @property
    def base_id(self) -> BaseAddress | None:
        """The cached base ID of the connected EnOcean module, or ``None`` before ``start()``."""
        return self.__base_id

    async def fetch_base_id(self) -> BaseAddress:
        """Fetch and cache the base ID from the module. Returns the cached value immediately if already known."""
        if self.__base_id is not None:
            return self.__base_id

        base_id, remaining_write_cycles = await self.__read_base_id()
        self.__base_id = base_id
        if remaining_write_cycles is not None:
            self.__base_id_remaining_write_cycles = remaining_write_cycles
        return base_id

    async def __read_base_id(self) -> tuple[BaseAddress, int | None]:
        """Read the base ID and its remaining write cycles (None if not reported) from the module, without caching them."""
        if self.__transport is None:
            raise ConnectionError("Not connected to EnOcean module")

        cmd = CommonCommandTelegram.CO_RD_IDBASE()
        result: SendResult = await self.send_esp3_packet(cmd.to_esp3_packet())
        response = result.response

        if response is None:
            raise ConnectionError(
                "fetch_base_id: no response from EnOcean module (timeout)."
            )
        if response.return_code != ResponseCode.OK:
            raise ConnectionError(
                f"fetch_base_id: module returned error code {response.return_code.name}."
            )
        if len(response.response_data) < 4:
            raise ConnectionError(
                f"fetch_base_id: response data too short ({len(response.response_data)} bytes)."
            )

        remaining_write_cycles = (
            response.optional_data[0] if len(response.optional_data) >= 1 else None
        )
        return BaseAddress(response.response_data[:4]), remaining_write_cycles

    async def change_base_id(
        self, new_base_id: BaseAddress, safety_flag: int = 0
    ) -> BaseAddress | None:
        """Change the base ID of the connected EnOcean module and return the new base ID, as read back from the module.

        A module allows only a few changes (see ``base_id_remaining_write_cycles``). To prevent accidental changes, the safety flag must be 0x7B.

        The devices that send from a slot of the old base ID move to the same slot of the new one, as the module refuses to send from the old addresses. A device knows only the senders it has learned, so each of them has to be taught in again; a warning names them.

        Raises:
            ValueError: If the safety flag is not 0x7B, or the new base ID is the current one.
            ConnectionError: If the gateway is not connected to the module.
            BaseIDChangeError: If the module is an ESP2 module, refuses the change, or reports another base ID afterwards.
        """

        if safety_flag != 0x7B:
            raise ValueError(
                "Invalid safety flag. To change the base ID, you must provide a safety flag of 0x7B to confirm that you understand the consequences of this action."
            )

        if self.__serial_protocol is SerialProtocol.ESP2:
            raise BaseIDChangeError(
                "Changing the base ID is not supported for ESP2 modules."
            )

        if self.__transport is None:
            raise ConnectionError("Not connected to EnOcean module")

        base_id_before_change = (
            await self.fetch_base_id()
        )  # populate cache if not yet done

        if new_base_id == base_id_before_change:
            raise ValueError("New base ID is the same as the current base ID")

        # send WR ID base id request
        cmd = CommonCommandTelegram.CO_WR_IDBASE(new_base_id)
        send_result = await self.send_esp3_packet(cmd.to_esp3_packet())
        response = send_result.response

        # check response for errors; if we got a response, but it indicates an error, we can be pretty sure that the base ID change failed, so we can raise an exception with the error message
        if response is not None and response.return_code != ResponseCode.OK:
            match response.return_code:
                case ResponseCode.NOT_SUPPORTED:
                    raise BaseIDChangeError(
                        "Base ID change is not supported by this module"
                    )
                case ResponseCode.BASEID_OUT_OF_RANGE:
                    raise BaseIDChangeError(
                        "Base ID change failed: provided base ID is out of allowed range (must be in range FF:80:00:00 to FF:FF:FF:80)"
                    )
                case ResponseCode.BASEID_MAX_REACHED:
                    raise BaseIDChangeError(
                        "Base ID change failed: maximum number of allowed base ID changes has been reached"
                    )
                case _:
                    raise BaseIDChangeError(
                        f"Base ID change failed with error code: {response.return_code.name} ({response.return_code.value})"
                    )

        # now either we got a successful response, or no response at all (timeout). In both cases, we should check if the base ID was actually changed by reading it again, because the module might have accepted the command but failed to send a response.
        self.__base_id = None  # reset cached base ID to force re-fetching it
        self.__base_id_remaining_write_cycles = (
            None  # reset cached remaining write cycles as well
        )
        reported_base_id = await self.fetch_base_id()
        if reported_base_id == new_base_id:
            self.__move_senders_to_base_id(base_id_before_change, new_base_id)
            return reported_base_id
        elif reported_base_id == base_id_before_change:
            raise BaseIDChangeError(
                "Base ID change failed: after sending the command, the base ID of the module is still the same as before"
            )
        else:
            raise BaseIDChangeError(
                f"Base ID change failed: after sending the command, the module reports a different base ID ({reported_base_id}) than the one we tried to set ({new_base_id}) and the one that was set before ({base_id_before_change}), which is very unexpected and likely indicates a communication error or a bug in the module's firmware."
            )

    def __move_senders_to_base_id(
        self, old_base_id: BaseAddress, new_base_id: BaseAddress
    ) -> None:
        """Move the devices' senders from slots of the old base ID to the same slots of the new one."""
        old_offsets = _base_id_offsets(old_base_id)
        new_offsets = _base_id_offsets(new_base_id)
        moved: list[str] = []
        for device in self.__devices.values():
            if not isinstance(device.sender, BaseAddress):
                continue
            offset = int(device.sender) - int(old_base_id)
            if offset not in old_offsets:
                continue  # not a slot of this module (e.g. set by hand)
            if offset in new_offsets:
                device.sender = BaseAddress(int(new_base_id) + offset)
            else:
                # offset 127 does not exist for the base ID FF:FF:FF:80: the default sender then
                device.sender = None
            device.config["sender_slot"] = _sender_to_slot_string(
                device.sender, new_base_id
            )
            moved.append(f"{device.address} ({device.sender or 'default sender'})")
        # a sender given to send_instruction() for an instruction kept as a device's answer moves too;
        # without a counterpart, the answer goes out from the device's sender
        for kept in self.__kept_instructions.values():
            if not isinstance(kept.sender, BaseAddress):
                continue
            offset = int(kept.sender) - int(old_base_id)
            if offset not in old_offsets:
                continue
            kept.sender = (
                BaseAddress(int(new_base_id) + offset)
                if offset in new_offsets
                else None
            )
        if moved:
            self._logger.warning(
                f"Base ID changed from {old_base_id} to {new_base_id}: the senders of {len(moved)} device(s) moved to the new base ID; "
                f"teach them in again, as they only know the old senders: {', '.join(moved)}."
            )

    @property
    def version_info(self) -> VersionInfo | None:
        """The cached version information of the connected EnOcean module, or ``None`` before ``start()``."""
        return self.__version_info

    async def fetch_version_info(self) -> VersionInfo:
        """Fetch and cache version info from the module. Returns the cached value immediately if already known."""
        if self.__version_info is not None:
            return self.__version_info

        self.__version_info = await self.__read_version_info()
        return self.__version_info

    async def __read_version_info(self) -> VersionInfo:
        """Read the version info from the module, without caching it."""
        if self.__transport is None:
            raise ConnectionError("Not connected to EnOcean module")

        cmd = CommonCommandTelegram.CO_RD_VERSION()
        send_result = await self.send_esp3_packet(cmd.to_esp3_packet())
        response = send_result.response

        if response is None:
            raise ConnectionError(
                "fetch_version_info: no response from EnOcean module (timeout)."
            )
        if response.return_code != ResponseCode.OK:
            raise ConnectionError(
                f"fetch_version_info: module returned error code {response.return_code.name}."
            )
        if self.__serial_protocol is SerialProtocol.ESP2:
            # an ESP2 module reports its application and API version only, not its EURID
            if len(response.response_data) < 8:
                raise ConnectionError(
                    f"fetch_version_info: response data too short ({len(response.response_data)} bytes)."
                )

            return VersionInfo(
                app_version=VersionIdentifier(*response.response_data[0:4]),
                api_version=VersionIdentifier(*response.response_data[4:8]),
                eurid=None,
                device_version=0,
                app_description="",
            )

        if len(response.response_data) < 32:
            raise ConnectionError(
                f"fetch_version_info: response data too short ({len(response.response_data)} bytes)."
            )

        return VersionInfo(
            app_version=VersionIdentifier(
                main=response.response_data[0],
                beta=response.response_data[1],
                alpha=response.response_data[2],
                build=response.response_data[3],
            ),
            api_version=VersionIdentifier(
                main=response.response_data[4],
                beta=response.response_data[5],
                alpha=response.response_data[6],
                build=response.response_data[7],
            ),
            eurid=EURID(response.response_data[8:12]),
            device_version=response.response_data[12],
            # a byte that is no ASCII character becomes U+FFFD: the description is for display
            # only, and a module with such a byte must still start
            app_description=response.response_data[16:32]
            .decode("ascii", errors="replace")
            .rstrip("\x00"),
        )

    @property
    def base_id_remaining_write_cycles(self) -> int | None:
        """The cached remaining base ID write cycles, or ``None`` before ``fetch_base_id()`` / ``start()``."""
        return self.__base_id_remaining_write_cycles

    @property
    def eurid(self) -> EURID | None:
        """The cached EURID of the connected EnOcean module, or ``None`` before ``start()``. Always ``None`` for a module which does not report its EURID (ESP2)."""
        return self.__version_info.eurid if self.__version_info else None

    @property
    def device_address(self) -> SenderAddress | None:
        """The address that identifies the gateway itself, e.g. as ``device`` of its own observations, or ``None`` before ``start()``.

        This is the EURID of the connected EnOcean module or, for a module which does not report its EURID (ESP2), its base ID.
        """
        if self.__version_info is None:
            return None
        if self.__version_info.eurid is not None:
            return self.__version_info.eurid
        return self.__base_id

    @property
    def serial_protocol(self) -> SerialProtocol:
        """The serial protocol the connected EnOcean module speaks."""
        return self.__serial_protocol

    # ------------------------------------------------------------------
    # Internal packet processing
    # ------------------------------------------------------------------
    def process_esp3_packet(self, packet: ESP3Packet) -> None:
        """Process a received ESP3 packet. This includes emitting the raw packet to registered callbacks and further processing based on packet type."""
        self.__emit(self.__esp3_receive_callbacks, packet)

        self._logger.debug(f"Received ESP3 packet: {packet}")

        # handle packet based on type; currently we only process RESPONSE and RADIO_ERP1 packets, other types are ignored
        if packet.packet_type == ESP3PacketType.RESPONSE:
            response: ResponseTelegram
            try:
                response = ResponseTelegram.from_esp3_packet(packet)
            except Exception as e:
                self._logger.debug(
                    f"Failed to parse ESP3 RESPONSE packet: {packet}. Ignoring packet. Error: {e}"
                )
                return
            self.__process_response(response)
            return

        if packet.packet_type != ESP3PacketType.RADIO_ERP1:
            self._logger.debug(
                f"Received ESP3 packet of type {packet.packet_type.name}, which is currently not processed by the gateway. Ignoring packet."
            )
            return

        self.__process_erp1_packet(packet)

    def __process_erp1_packet(self, packet: ESP3Packet) -> None:
        """Parse ESP3 RADIO_ERP1 packet into ERP1 telegram and process it."""
        try:
            erp1 = ERP1Telegram.from_esp3(packet)
        except Exception as e:
            self._logger.debug(
                f"Failed to parse ESP3 packet to ERP1 telegram: {packet}. Ignoring packet. Error: {e}"
            )
            return

        self.__process_erp1_telegram(erp1)

    def __create_tracked_task(self, coro: Coroutine[Any, Any, object]) -> None:
        """Schedule a coroutine as a background task, tracking it for cancellation on stop()."""
        task = asyncio.get_running_loop().create_task(coro)
        self.__background_tasks.add(task)

        def _on_done(t: asyncio.Task) -> None:
            self.__background_tasks.discard(t)
            if not t.cancelled() and t.exception() is not None:
                self._logger.error(
                    "Background task raised an exception", exc_info=t.exception()
                )

        task.add_done_callback(_on_done)

    def __emit(self, callbacks: list[Callable], *args: object) -> None:
        """Emit arguments to all registered callbacks of the given type."""
        loop = asyncio.get_running_loop()
        for cb in callbacks:
            loop.call_soon(cb, *args)

    def __emit_with_sender_filter(
        self,
        callbacks: Sequence[CallbackWithFilter],
        sender: SenderAddress | None,
        obj: object,
    ) -> None:
        """Emit an object to all registered callbacks of the given type that have a sender filter matching the sender address."""
        loop = asyncio.get_running_loop()
        for cb in callbacks:
            if cb.sender_filter is None or cb.sender_filter == sender:
                loop.call_soon(cb.callback, obj)

    def __is_sender_known(self, sender: SenderAddress) -> bool:
        """Check if the sender address is known (i.e. if we have an EEP ID for it)."""
        return sender in self.__devices or sender in self.__known_senders

    def __process_response(self, response: ResponseTelegram) -> None:
        """Process a received RESPONSE packet. If we are currently awaiting a response, try to parse it and store it for the send() method to retrieve."""
        self.__emit(self.__response_callbacks, response)
        self._logger.debug(f"Processing received RESPONSE packet: {response}")

        if self.__send_future and not self.__send_future.done():
            self.__send_future.set_result(response)

    def __process_erp1_telegram(self, erp1: ERP1Telegram) -> None:
        """Process a received ERP1 telegram. This includes emitting it to registered callbacks and further processing based on RORG and learning bit."""
        if self.__duplicate_filter.is_own_echo(erp1):
            self._logger.debug(
                f"Received own packet echoed back by repeater; dropping: {erp1}"
            )
            return

        if self.__duplicate_filter.is_repeated_copy(erp1):
            self._logger.debug(
                f"Received repeated copy of already-processed telegram; dropping: {erp1}"
            )
            return

        self.__erp1_received += 1
        self.__emit_gateway_observation(
            "telegrams_received", Observable.TELEGRAMS_RECEIVED, self.__erp1_received
        )
        # emit the raw telegram
        self.__emit_with_sender_filter(self.__erp1_receive_callbacks, erp1.sender, erp1)
        self._logger.debug(f"ESP3 packet successfully decoded to ERP1 telegram: {erp1}")

        # check if sender is known; if not, track it and notify callbacks (EURIDs only)
        if not self.__is_sender_known(erp1.sender):
            self.__known_senders[erp1.sender] = None
            if len(self.__known_senders) > MAX_KNOWN_SENDERS:
                # forget the sender seen first; if it sends again, it is new again
                del self.__known_senders[next(iter(self.__known_senders))]
            if isinstance(erp1.sender, EURID):
                self.__emit(self.__new_device_callbacks, erp1.sender)
                self._logger.info(
                    f"New device detected with sender address: {erp1.sender}"
                )
            else:
                self._logger.debug(f"New non-EURID sender observed: {erp1.sender}")

        # a SIGNAL telegram belongs to no EEP: it is what a device tells about itself
        if erp1.rorg == RORG.RORG_SIGNAL:
            self.__handle_signal_telegram(erp1)
            return

        # if it's a UTE telegram, try to parse to UTE message; if parsing fails, ignore the packet and return;
        if erp1.rorg == RORG.RORG_UTE:
            try:
                ute_message = UTEMessage.from_erp1(erp1)
            except Exception as e:
                self._logger.debug(
                    f"Failed to parse ERP1 telegram to UTE message: {erp1}. Ignoring packet. Error: {e}"
                )
                return

            self.__handle_ute_message(ute_message)
            return

        # 1BS teach-in: no EEP info available; NewDeviceCallback already fired above
        if erp1.rorg == RORG.RORG_1BS and erp1.is_learning_telegram:
            self._logger.debug(
                f"1BS teach-in from {erp1.sender}: no EEP info in telegram; cannot auto-register."
            )
            return

        if erp1.rorg == RORG.RORG_4BS and erp1.is_learning_telegram:
            self.__handle_4bs_teach_in_telegram(erp1)
            return

        self.__process_eep_telegram(erp1)

    def __handle_signal_telegram(self, erp1: ERP1Telegram) -> None:
        """Report what a device tells about itself in a SIGNAL telegram, e.g. its energy level.

        No EEP says whether a device sends such a reading. A registered device therefore gets the
        entity for it the first time it reports it: the callbacks for an added entity are told,
        then the reading follows as an Observation.
        """
        message = SignalMessage.from_erp1(erp1)
        self.__emit(self.__signal_receive_callbacks, message)

        device = self.__devices.get(erp1.sender)
        if device is None:
            return

        reading = signal_reading(message)
        # a device with an EEP this library does not know has no device spec to add an entity to
        if reading is not None and device.eep in EEP_SPECIFICATIONS:
            observable, value = reading
            entity_id = observable.value
            observation = Observation(
                device=device.address,
                entity=entity_id,
                values={observable: value},
                timestamp=time.time(),
                source=ObservationSource.TELEGRAM,
            )
            if entity_id not in device.additional_entities:
                self.__add_reported_entity(
                    device, SIGNAL_ENTITIES[entity_id], observation
                )
            self.__emit(self.__observation_callbacks, observation)

        # it is a telegram of the device like any other: signal strength, last seen and
        # telegram count follow from it. No EEP declares this RORG, so nothing else is decoded
        self.__process_eep_telegram(erp1)

    def __check_teach_in_answer(self, device: Device, erp1: ERP1Telegram) -> None:
        """If *erp1* answers the teach-in of *device* that is waiting, hand it the answer.

        The telegram is decoded afterwards like any other of the device, so that it counts for
        last seen and the signal strength.
        """
        wait = self.__teach_in_waits[device.address]
        sender = wait.sender if wait.sender is not None else device.sender
        if wait.answer.done() or sender is None:
            return
        result = teach_in_answer(erp1, sender)
        if result is not None:
            wait.answer.set_result(result)

    def __process_eep_telegram(self, erp1: ERP1Telegram) -> None:
        """Decode an ERP1 telegram with the EEP of its sender.

        Only a registered sender is decoded: a telegram from another sender to a registered device
        (e.g. a command of another controller) is not what the device reports, so it is left to the
        ERP1 callbacks.
        """
        sender_device = self.__devices.get(erp1.sender)
        if sender_device is None:
            msg = f"Failed to decode ERP1 telegram to EEP message: sender {erp1.sender} is unknown."
            self._logger.debug(msg)
            self.__emit(self.__parsing_failed_callbacks, msg)
            return
        eep_id = sender_device.eep
        device_config = sender_device.config

        if erp1.sender in self.__teach_in_waits:
            self.__check_teach_in_answer(sender_device, erp1)

        # Answer first: the device listens only for a moment after it has sent. The answer is
        # scheduled before the telegram is decoded, so a telegram that cannot be decoded is
        # answered too.
        kept = self.__kept_instructions.get(erp1.sender)
        if kept is not None and not kept.in_flight and erp1.rorg == RORG(eep_id.rorg):
            answer = self.__encode_answer(sender_device, kept)
            if answer is not None:
                kept.in_flight = True
                self.__create_tracked_task(self.__send_answer(kept, answer))

        if eep_id not in self.__eep_handlers:
            self._logger.debug(
                f"Failed to decode ERP1 telegram to EEP message: No EEP handler for {eep_id}."
            )
            self.__emit(
                self.__parsing_failed_callbacks,
                f"Failed to decode ERP1 telegram to EEP message: No EEP handler for {eep_id}.",
            )
            return

        try:
            eep_message = self.__eep_handlers[eep_id](erp1, device_config)
        except Exception as e:
            self._logger.debug(f"Failed to decode ERP1 telegram to EEP message: {e}")
            self.__emit(
                self.__parsing_failed_callbacks,
                f"Failed to decode ERP1 telegram to EEP message: {e}",
            )
            return

        self.__emit_with_sender_filter(
            self.__eep_receive_callbacks, eep_message.sender, eep_message
        )
        self._logger.debug(
            f"ERP1 telegram successfully decoded to EEP message: {eep_message}"
        )
        for observer in sender_device.observers:
            try:
                observer.decode(eep_message)
            except Exception as e:
                self._logger.debug(
                    f"Failed to decode EEP message {eep_message} using observer {observer}: {e}"
                )
                self.__emit(
                    self.__parsing_failed_callbacks,
                    f"Failed to decode EEP message {eep_message} using observer {observer}: {e}",
                )

    async def __send_telegram(
        self, telegram: ERP1Telegram | UTEMessage | FourBSTeachInTelegram, what: str
    ) -> bool:
        """Send a telegram the gateway sends of its own (a response or an answer).

        Returns whether the module sent it. A failure is logged, not raised: no caller waits
        for it, and the device behaves as if it had not received the telegram.
        """
        try:
            erp1 = (
                telegram if isinstance(telegram, ERP1Telegram) else telegram.to_erp1()
            )
            send_result = await self.send_esp3_packet(erp1.to_esp3())
        except Exception as e:
            self._logger.warning(f"Failed to send {what}: {e}")
            return False
        if not send_result.confirmed:
            self._logger.warning(f"Failed to send {what}. Send result: {send_result}")
            return False
        return True

    async def __send_ute_response(self, response: UTEMessage) -> bool:
        """Send a UTE teach-in response; return whether the module sent it."""
        self._logger.debug(f"Sending UTE response: {response}")
        if not await self.__send_telegram(response, "UTE response"):
            return False

        action = (
            "teach-out"
            if response.request_type == UTEResponseType.ACCEPTED_DELETION_OF_TEACH_IN
            else "teach-in"
        )
        self._logger.info(
            f"Successfully confirmed bidirectional UTE {action} for device {response.destination} with EEP {response.eep}."
        )
        return True

    async def __confirm_ute(
        self,
        response: UTEMessage,
        on_sent: Callable[[], None],
        device_address: DeviceAddress | None = None,
    ) -> None:
        """Send a UTE response and apply what it confirms only once the module has sent it.

        If the response cannot be sent, the device keeps its state, as the device itself does
        without the response. device_address releases the sender promised to it.
        """
        try:
            if await self.__send_ute_response(response):
                on_sent()
        finally:
            if device_address is not None:
                self.__pending_ute_senders.pop(device_address, None)

    def __encode_answer(
        self, device: Device, kept: _KeptInstruction
    ) -> ERP1Telegram | None:
        """Encode a kept instruction as the answer to a device, from its sender at this time."""
        instruction = kept.instruction
        sender = kept.sender or device.sender or self.__resolve_default_sender()
        if sender is None:
            self._logger.warning(
                f"No sender for the answer to {device.address}; not answered."
            )
            return None
        try:
            message = EEP_SPECIFICATIONS[device.eep].encoders[instruction.action](
                instruction, device.config
            )
            message.sender = sender
            message.destination = device.address
            return self.__eep_handlers[device.eep].encode(message)
        except (KeyError, ValueError) as e:
            self._logger.warning(
                f"Failed to encode the answer to {device.address}: {e}"
            )
            return None

    async def __send_answer(self, kept: _KeptInstruction, answer: ERP1Telegram) -> None:
        """Send the answer built from the kept instruction to a device that has just sent a telegram.

        While it is queued or being sent, further telegrams of the device get no answer of their
        own: the device listens after each of its telegrams, and one answer is enough. The task
        holds the kept instruction itself, not the device's address, so that it never clears the flag
        of another one (e.g. of the device removed and added again meanwhile).
        """
        try:
            if not await self.__send_telegram(
                answer, f"the answer to {answer.destination}"
            ):
                return
            self._logger.debug(
                f"Sent the answer {answer.telegram_data.hex()} to {answer.destination}."
            )
        finally:
            kept.in_flight = False

    def __send_4bs_response(
        self, query: FourBSTeachInTelegram, sender: SenderAddress
    ) -> None:
        """Confirm a 4BS teach-in query with the sender the device is to learn, in the background."""
        self.__create_tracked_task(
            self.__send_4bs_teach_in_response(
                FourBSTeachInTelegram.response_for_query(
                    query, FourBSTeachInResult.SENDER_ID_STORED, sender
                )
            )
        )

    async def __send_4bs_teach_in_response(
        self, response: FourBSTeachInTelegram
    ) -> None:
        if not await self.__send_telegram(response, "4BS teach-in response"):
            return

        result = (
            "accepted"
            if response.learn_result == FourBSTeachInResult.SENDER_ID_STORED
            else "not accepted"
        )
        self._logger.info(
            f"Successfully sent bidirectional 4BS teach-in response ({result}) with EEP {response.eep}."
        )

    def __handle_ute_message(self, ute: UTEMessage) -> None:
        self.__emit(self.__ute_receive_callbacks, ute)

        # ignore messages when not in learning mode — teach-out also requires an active session
        session = self.__learning_session
        if session is None:
            self._logger.debug(
                f"UTE message from {ute.sender} received but not in learning mode; ignoring."
            )
            return

        # ignore responses
        if isinstance(ute.request_type, UTEResponseType):
            return

        request_type = ute.request_type
        response_expected = (
            ute.teach_in_response_message_expectation
            == EEPTeachInResponseMessageExpectation.RESPONSE_EXPECTED
        )
        device_address = ute.sender
        if device_address is None:  # always set when decoded from ERP1
            return

        # focused learning: only accept telegrams from the targeted device
        if not session.accepts(device_address):
            self._logger.debug(
                f"Focused learning: ignoring UTE message from {device_address} "
                f"(expected {session.focus_device})."
            )
            return

        # an ESP2 module cannot send the response (ESP2 has no UTE telegram): the device would
        # wait for it, so it is neither taught in nor taught out here
        if response_expected and self.__serial_protocol is SerialProtocol.ESP2:
            self._logger.warning(
                f"UTE message from {device_address} (EEP {ute.eep}) expects a response, which an ESP2 module cannot send; ignoring it. Teaching this device in or out needs an ESP3 module."
            )
            return

        match request_type:
            case UTEQueryRequestType.TEACH_IN:
                self._logger.info(f"UTE teach-in query from {device_address}.")
                self.__handle_ute_teach_in(
                    session, ute, device_address, response_expected
                )

            case UTEQueryRequestType.TEACH_IN_OR_DELETION_OF_TEACH_IN:
                if device_address in self.__devices:
                    self._logger.info(
                        f"UTE teach-in or deletion-of-teach-in from {device_address}: device registered → treating as teach-out."
                    )
                    self.__handle_ute_teach_out(
                        session, ute, device_address, response_expected
                    )
                else:
                    self._logger.info(
                        f"UTE teach-in or deletion-of-teach-in from {device_address}: device not registered → treating as teach-in."
                    )
                    self.__handle_ute_teach_in(
                        session, ute, device_address, response_expected
                    )

            case UTEQueryRequestType.TEACH_IN_DELETION:
                self._logger.info(
                    f"UTE explicit teach-out request from {device_address}."
                )
                self.__handle_ute_teach_out(
                    session, ute, device_address, response_expected
                )

    @staticmethod
    def __supported_eep(eep: EEP) -> EEP | None:
        """The EEP a teach-in with this EEP gives a device: the manufacturer's variant if the
        library has it, otherwise the generic EEP; ``None`` if neither is supported."""
        for candidate in (eep, eep.generic):
            if candidate in EEP_SPECIFICATIONS:
                return candidate
        return None

    @staticmethod
    def __teach_in_matches(registered: EEP, taught_in: EEP) -> bool:
        """Whether a teach-in with an EEP agrees with the EEP a device is registered with.

        A variant is never carried on the wire: a teach-in with the same RORG, FUNC and TYPE
        does not contradict the variant the device was registered with.
        """
        if registered == taught_in:
            return True
        return (
            registered.variant is not None and registered.generic == taught_in.generic
        )

    def __handle_ute_teach_in(
        self,
        session: LearningSession,
        ute: UTEMessage,
        device_address: DeviceAddress,
        response_expected: bool,
    ) -> None:
        eep = self.__supported_eep(
            EEP([ute.eep.rorg, ute.eep.func, ute.eep.type], ute.manufacturer)
        )
        if eep is None:
            self._logger.info(
                f"UTE teach-in from {device_address}: EEP {ute.eep} not supported."
            )
            if response_expected:
                self.__create_tracked_task(
                    self.__send_ute_response(
                        UTEMessage.response_for_query(
                            ute,
                            UTEResponseType.NOT_ACCEPTED_EEP_NOT_SUPPORTED,
                            sender=session.sender,
                        )
                    )
                )
            return

        spec = EEP_SPECIFICATIONS[eep]
        # Re-teach-in of a known device: reuse existing sender slot
        existing = self.__devices.get(device_address)
        pending = self.__pending_ute_senders.get(device_address)
        sender: SenderAddress
        if existing is not None:
            self._logger.info(
                f"UTE re-teach-in from {device_address}: device already registered; reusing sender slot."
            )
            sender = existing.sender or session.sender
        elif pending is not None:
            # the device repeated its query before the response was sent: promise the same sender
            sender = pending
        else:
            sender = self.__teach_in_sender(session, spec, device_address)

        def register() -> None:
            self.__register_ute_teach_in(device_address, eep, sender)

        if not response_expected:
            register()
            return
        self.__pending_ute_senders[device_address] = sender
        self.__create_tracked_task(
            self.__confirm_ute(
                UTEMessage.response_for_query(
                    ute, UTEResponseType.ACCEPTED_TEACH_IN, sender=sender
                ),
                register,
                device_address,
            )
        )

    def __register_ute_teach_in(
        self, device_address: DeviceAddress, eep: EEP, sender: SenderAddress
    ) -> None:
        """Register a device taught in by UTE, or change its EEP if it is registered with another one."""
        existing = self.__devices.get(device_address)
        if existing is None:
            self.add_device(
                address=device_address,
                device_type=DeviceType.generic(eep),
                sender=sender,
            )
            self._logger.info(
                f"UTE teach-in from {device_address}: successfully registered with EEP {eep}."
            )
            self.__emit(self.__device_taught_in_callbacks, device_address, eep)
        elif not self.__teach_in_matches(existing.eep, eep):
            self.__change_device_type(existing, DeviceType.generic(eep))
            self._logger.info(
                f"UTE re-teach-in from {device_address}: updated EEP of existing device registration from {existing.eep} to {eep}."
            )
            self.__emit(self.__device_taught_in_callbacks, device_address, eep)

    def __handle_ute_teach_out(
        self,
        session: LearningSession,
        ute: UTEMessage,
        device_address: DeviceAddress,
        response_expected: bool,
    ) -> None:
        if not session.allow_teach_out:
            refusal = "teach-out not allowed in this learning session"
        elif device_address not in self.__devices:
            refusal = "device not registered"
        else:
            refusal = None
        if refusal is not None:
            self._logger.info(
                f"UTE teach-out from {device_address}: {refusal}; rejecting."
            )
            if response_expected:
                self.__create_tracked_task(
                    self.__send_ute_response(
                        UTEMessage.response_for_query(
                            ute,
                            UTEResponseType.NOT_ACCEPTED_GENERAL_REASON,
                            sender=session.sender,
                        )
                    )
                )
            return

        def remove() -> None:
            if device_address in self.__devices:
                self.remove_device(device_address)
                self._logger.info(
                    f"UTE teach-out from {device_address}: device successfully removed."
                )

        if not response_expected:
            remove()
            return
        self.__create_tracked_task(
            self.__confirm_ute(
                UTEMessage.response_for_query(
                    ute,
                    UTEResponseType.ACCEPTED_DELETION_OF_TEACH_IN,
                    sender=session.sender,
                ),
                remove,
            )
        )

    def __next_free_sender(self) -> BaseAddress | None:
        """The lowest sender address BaseID+1…+127 that no device uses, nor a pending teach-in.

        ``None`` if all are used, or before ``start()``, as the base ID is not known yet.
        """
        if self.__base_id is None:
            return None
        senders = [device.sender for device in self.__devices.values()]
        senders += self.__pending_ute_senders.values()
        used = {
            int(sender) - int(self.__base_id)
            for sender in senders
            if isinstance(sender, BaseAddress)
        }
        offsets = _base_id_offsets(self.__base_id)
        offset = next((o for o in offsets[1:] if o not in used), None)
        return None if offset is None else BaseAddress(int(self.__base_id) + offset)

    def __assign_sender(self, device: Device, sender: SenderAddress) -> None:
        """Give the device a sender, and set its ``sender_slot`` config to it."""
        device.sender = sender
        device.config["sender_slot"] = _sender_to_slot_string(sender, self.__base_id)

    def __teach_in_sender(
        self,
        session: LearningSession,
        spec: EEPSpecification | None,
        address: DeviceAddress,
    ) -> SenderAddress:
        """The sender a device learns at its teach-in: a slot of its own if it is sender-addressed."""
        if spec is not None and not spec.uses_addressed_sending:
            sender = self.__next_free_sender()
            if sender is not None:
                return sender
            self._logger.warning(
                f"Teach-in from {address}: no sender slots available; falling back to base ID."
            )
        return session.sender

    def __handle_4bs_teach_in_telegram(self, erp1: ERP1Telegram) -> None:
        session = self.__learning_session
        if session is None:
            self._logger.debug(
                "4BS teach-in telegram received but not in learning mode; ignoring telegram."
            )
            return

        # focused learning: only accept telegrams from the targeted device
        if not session.accepts(erp1.sender):
            self._logger.debug(
                f"Focused learning: ignoring 4BS teach-in from {erp1.sender} "
                f"(expected {session.focus_device})."
            )
            return

        try:
            teach_in_telegram = FourBSTeachInTelegram.from_erp1(erp1)
        except ValueError as e:
            self._logger.warning(f"Failed to parse 4BS teach-in telegram: {e}")
            return

        if teach_in_telegram.learn_status != FourBSLearnStatus.QUERY:
            self._logger.debug(
                "Received 4BS learn telegram which is not QUERY; ignoring telegram."
            )
            return

        if (
            teach_in_telegram.learn_type
            == FourBSLearnType.TELEGRAM_WITHOUT_EEP_AND_NO_MANUFACTURER
        ):
            self._logger.info(
                f"4BS profileless teach-in from {erp1.sender}; "
                "cannot auto-register without EEP."
            )
            return

        # an EEP supported in neither form can still match the variant a device is registered
        # with (e.g. A5-3F-7F of an Eltako FSB), so it is kept for the check below
        eep = teach_in_telegram.eep
        if eep is not None:
            eep = self.__supported_eep(eep) or eep

        existing = self.__devices.get(erp1.sender)
        if existing is not None:
            self._logger.info(
                f"4BS re-teach-in from {erp1.sender}: device already registered; checking if EEP matches."
            )
            if eep is not None and self.__teach_in_matches(existing.eep, eep):
                # a device added before (e.g. from a configuration) without a sender of its own gets
                # one now, so that it learns the sender the gateway uses for it
                if existing.sender is None:
                    self.__assign_sender(
                        existing,
                        self.__teach_in_sender(
                            session, EEP_SPECIFICATIONS.get(existing.eep), erp1.sender
                        ),
                    )
                self._logger.info(
                    f"4BS re-teach-in from {erp1.sender}: received EEP {teach_in_telegram.eep} matches existing registration ({existing.eep}); registration unchanged."
                )
                # confirm it as a new teach-in: a bidirectional device waits for the response
                self.__send_4bs_response(
                    teach_in_telegram, existing.sender or session.sender
                )
                return

            self._logger.info(
                f"4BS re-teach-in from {erp1.sender}: device previously registered with different EEP {existing.eep}; taught-in EEP is {teach_in_telegram.eep} - checking if that is available."
            )

        if eep is None or eep not in EEP_SPECIFICATIONS:
            self._logger.info(
                f"4BS teach-in from {erp1.sender}: EEP {teach_in_telegram.eep} not supported; ignoring."
            )
            return

        spec = EEP_SPECIFICATIONS[eep]

        if existing is not None:
            existing = self.__change_device_type(existing, DeviceType.generic(eep))
            self._logger.info(
                f"4BS re-teach-in from {erp1.sender}: updated EEP of existing device registration to {eep}."
            )

            self.__send_4bs_response(
                teach_in_telegram, existing.sender or session.sender
            )
            self.__emit(self.__device_taught_in_callbacks, erp1.sender, eep)
            return

        # unlike UTE, a 4BS teach-in query does not say whether the device waits for the response
        # (a sensor sends the same query and never listens), so the device is registered at once
        sender = self.__teach_in_sender(session, spec, erp1.sender)
        self.add_device(
            address=erp1.sender, device_type=DeviceType.generic(eep), sender=sender
        )
        self._logger.info(
            f"4BS teach-in from {erp1.sender}: successfully registered with EEP {eep} using sender slot {sender}."
        )
        self.__send_4bs_response(teach_in_telegram, sender)
        self.__emit(self.__device_taught_in_callbacks, erp1.sender, eep)
