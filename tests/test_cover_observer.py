"""Tests for CoverObserver.

Covers:
- Observation with POSITION emitted on every message with a position entity
- Observation with ANGLE emitted when angle entity is present
- _derive_cover_state: open (pos=100), closed (pos=0), opening, closing,
  stopped (no change), None on first message at mid-position
- Watchdog timer fires "stopped" when the next position of a moving cover
  (opening/closing) is overdue, at the pace the cover sends its positions
- Watchdog is cancelled when a new message arrives
- Instructions sent to the cover tell what its next positions mean
- Messages from a different sender are ignored (inherited from Observer)
- message_type.id must be 4; other IDs are silently ignored
"""

import asyncio

import pytest

from enocean_async.address import EURID
from enocean_async.eep.message import EEPMessage, EEPMessageType, ValueWithContext
from enocean_async.semantics.instruction import Instruction
from enocean_async.semantics.instructions.cover import (
    CloseCover,
    CoverLockMode,
    CoverRepositioningMode,
    OpenCover,
    QueryCoverPositionAndAngle,
    SetCoverPositionAndAngle,
    StopCover,
)
from enocean_async.semantics.observable import Observable
from enocean_async.semantics.observation import ObservationSource
from enocean_async.semantics.observers.cover import (
    COVER_ANSWER_TIME,
    COVER_WATCHDOG_MIN_TIMEOUT,
    COVER_WATCHDOG_TIMEOUT,
    CoverObserver,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class Clock:
    """The time of the event loop, which passes only when a test advances it."""

    def __init__(self, now: float) -> None:
        self.now = now

    async def advance(self, seconds: float) -> None:
        """Let time pass, and let the event loop run the timers that are due."""
        self.now += seconds
        # One turn runs a due timer, the next one the callback of what it emits
        for _ in range(3):
            await asyncio.sleep(0)


@pytest.fixture
async def clock(monkeypatch) -> Clock:
    """Replace the clock of the event loop, so that the tests need not wait."""
    loop = asyncio.get_running_loop()
    clock = Clock(loop.time())
    monkeypatch.setattr(loop, "time", lambda: clock.now)
    return clock


def _eurid(s: str = "01:23:45:67") -> EURID:
    return EURID(s)


def _make_msg(
    sender: EURID,
    position: int | None = None,
    angle: int | None = None,
    message_type_id: int = 4,  # D2-05-00 reply
) -> EEPMessage:
    """Build a minimal EEPMessage suitable for CoverObserver.decode()."""
    entities: dict = {}
    if position is not None:
        entities[Observable.POSITION] = ValueWithContext(value=position, unit="%")
    if angle is not None:
        entities[Observable.ANGLE] = ValueWithContext(value=angle, unit="%")
    # CoverObserver only processes messages with message_type.id == 4.
    msg = EEPMessage(
        sender=sender,
        values=entities,
        decoded={
            "dummy": ValueWithContext(value=0)
        },  # non-empty so it passes the `if not message.decoded` guard
        message_type=EEPMessageType(id=message_type_id, description="reply"),
    )
    return msg


def _make_observer(device: EURID, received: list) -> CoverObserver:
    return CoverObserver(device=device, on_observation=received.append)


def _values_for(received: list, observable: Observable):
    return [
        observation.values[observable]
        for observation in received
        if observable in observation.values
    ]


# ---------------------------------------------------------------------------
# Position and angle emission
# ---------------------------------------------------------------------------


class TestCoverObserverEmission:
    """Basic emission of observations for POSITION and ANGLE."""

    async def test_position_observation_emitted(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=50))
        await asyncio.sleep(0)
        assert any(
            Observable.POSITION in observation.values for observation in received
        )

    async def test_position_value_correct(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=75))
        await asyncio.sleep(0)
        pos_values = _values_for(received, Observable.POSITION)
        assert pos_values == [75]

    async def test_angle_observation_emitted(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=50, angle=30))
        await asyncio.sleep(0)
        assert any(Observable.ANGLE in observation.values for observation in received)

    async def test_angle_value_correct(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=50, angle=45))
        await asyncio.sleep(0)
        ang_values = _values_for(received, Observable.ANGLE)
        assert ang_values == [45]

    async def test_no_angle_when_not_in_entities(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=50))  # no angle
        await asyncio.sleep(0)
        assert not any(
            Observable.ANGLE in observation.values for observation in received
        )

    async def test_position_source_is_telegram(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=50))
        await asyncio.sleep(0)
        pos_changes = [
            observation
            for observation in received
            if Observable.POSITION in observation.values
        ]
        assert pos_changes[0].source == ObservationSource.TELEGRAM


# ---------------------------------------------------------------------------
# Cover state derivation
# ---------------------------------------------------------------------------


class TestCoverStateDerived:
    """_derive_cover_state encodes direction and boundary conditions."""

    async def test_position_100_emits_open(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=100))
        await asyncio.sleep(0)
        cover_states = _values_for(received, Observable.COVER_STATE)
        assert "open" in cover_states

    async def test_position_zero_emits_closed(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=0))
        await asyncio.sleep(0)
        cover_states = _values_for(received, Observable.COVER_STATE)
        assert "closed" in cover_states

    async def test_increasing_position_emits_opening(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=30))
        await asyncio.sleep(0)
        received.clear()
        observer.observe(_make_msg(device_address, position=50))
        await asyncio.sleep(0)
        cover_states = _values_for(received, Observable.COVER_STATE)
        assert "opening" in cover_states

    async def test_decreasing_position_emits_closing(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=70))
        await asyncio.sleep(0)
        received.clear()
        observer.observe(_make_msg(device_address, position=50))
        await asyncio.sleep(0)
        cover_states = _values_for(received, Observable.COVER_STATE)
        assert "closing" in cover_states

    async def test_no_cover_state_on_first_mid_position_message(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=50))
        await asyncio.sleep(0)
        cover_states = _values_for(received, Observable.COVER_STATE)
        assert "opening" not in cover_states
        assert "closing" not in cover_states

    async def test_unchanged_position_emits_stopped(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=50))
        await asyncio.sleep(0)
        received.clear()
        observer.observe(_make_msg(device_address, position=50))
        await asyncio.sleep(0)
        cover_states = _values_for(received, Observable.COVER_STATE)
        assert "stopped" in cover_states


# ---------------------------------------------------------------------------
# Watchdog timer
# ---------------------------------------------------------------------------


class TestCoverObserverWatchdog:
    """The async watchdog must fire "stopped" when the next position
    of a moving cover is overdue, and be cancelled when a new update arrives."""

    async def test_watchdog_fires_stopped_after_timeout(self, device_address, clock):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=20))
        observer.observe(_make_msg(device_address, position=40))
        await clock.advance(COVER_WATCHDOG_TIMEOUT + 0.1)
        cover_states = _values_for(received, Observable.COVER_STATE)
        assert "stopped" in cover_states

    async def test_watchdog_source_is_timer(self, device_address, clock):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=20))
        observer.observe(_make_msg(device_address, position=40))
        await clock.advance(COVER_WATCHDOG_TIMEOUT + 0.1)
        timer_events = [
            observation
            for observation in received
            if Observable.COVER_STATE in observation.values
            and observation.source == ObservationSource.TIMER
        ]
        assert len(timer_events) >= 1

    async def test_new_message_cancels_watchdog(self, device_address, clock):
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=20))
        observer.observe(_make_msg(device_address, position=40))
        await clock.advance(COVER_WATCHDOG_TIMEOUT * 0.3)
        observer.observe(_make_msg(device_address, position=60))
        await clock.advance(COVER_WATCHDOG_MIN_TIMEOUT * 0.8)
        timer_stops = [
            observation
            for observation in received
            if Observable.COVER_STATE in observation.values
            and observation.source == ObservationSource.TIMER
        ]
        assert len(timer_stops) == 0

    async def test_no_stopped_between_rare_positions(self, device_address, clock):
        """The NodOn SIN-2-RS-01 sends a position every 10 % of the way, 3.1 s apart."""
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=0))
        for position in range(10, 100, 10):
            await clock.advance(3.1)
            observer.observe(_make_msg(device_address, position=position))
        await clock.advance(3.1)
        observer.observe(_make_msg(device_address, position=100))
        await clock.advance(60)
        assert _values_for(received, Observable.COVER_STATE) == [
            "closed",
            *["opening"] * 9,
            "open",
        ]

    async def test_stopped_when_the_next_position_is_overdue(
        self, device_address, clock
    ):
        """The watchdog waits 1.5 times the interval between the positions."""
        received = []
        observer = _make_observer(device_address, received)
        for position in (0, 10, 20):
            observer.observe(_make_msg(device_address, position=position))
            await clock.advance(4)
        await clock.advance(1.9)
        assert _values_for(received, Observable.COVER_STATE)[-1] == "opening"
        await clock.advance(0.2)
        assert _values_for(received, Observable.COVER_STATE)[-1] == "stopped"

    async def test_first_position_of_a_movement_gets_the_long_timeout(
        self, device_address, clock
    ):
        received = []
        observer = _make_observer(device_address, received)
        for position in (0, 10):
            observer.observe(_make_msg(device_address, position=position))
        await clock.advance(COVER_WATCHDOG_TIMEOUT - 0.1)
        assert _values_for(received, Observable.COVER_STATE)[-1] == "opening"
        await clock.advance(0.2)
        assert _values_for(received, Observable.COVER_STATE)[-1] == "stopped"

    async def test_frequent_positions_get_the_minimum_timeout(
        self, device_address, clock
    ):
        received = []
        observer = _make_observer(device_address, received)
        for position in (20, 22, 24, 26):
            await clock.advance(0.2)
            observer.observe(_make_msg(device_address, position=position))
        await clock.advance(COVER_WATCHDOG_MIN_TIMEOUT - 0.1)
        assert _values_for(received, Observable.COVER_STATE)[-1] == "opening"
        await clock.advance(0.2)
        assert _values_for(received, Observable.COVER_STATE)[-1] == "stopped"

    async def test_early_position_does_not_shorten_the_wait(
        self, device_address, clock
    ):
        """An answer to a query or an instruction comes between the regular positions."""
        received = []
        observer = _make_observer(device_address, received)
        for wait, position in ((0, 0), (3.1, 10), (3.1, 20), (0.2, 21), (2.9, 30)):
            await clock.advance(wait)
            observer.observe(_make_msg(device_address, position=position))
        await clock.advance(3.1)
        assert "stopped" not in _values_for(received, Observable.COVER_STATE)

    async def test_pace_of_the_last_movement_is_forgotten(self, device_address, clock):
        """The next movement may be watched for the first time, or be slower."""
        received = []
        observer = _make_observer(device_address, received)
        for position in (20, 22, 24):
            observer.observe(_make_msg(device_address, position=position))
            await clock.advance(0.2)
        await clock.advance(COVER_WATCHDOG_MIN_TIMEOUT)
        assert _values_for(received, Observable.COVER_STATE)[-1] == "stopped"
        observer.observe(_make_msg(device_address, position=34))
        await clock.advance(COVER_WATCHDOG_TIMEOUT - 0.1)
        assert _values_for(received, Observable.COVER_STATE)[-1] == "opening"


# ---------------------------------------------------------------------------
# Message filtering
# ---------------------------------------------------------------------------


class TestCoverObserverFiltering:
    """Messages from wrong sender or wrong message_type.id are ignored."""

    def test_ignores_message_from_other_sender(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        other = _eurid("AA:BB:CC:DD")
        observer.observe(_make_msg(other, position=50))
        assert len(received) == 0

    def test_ignores_message_with_wrong_type_id(self, device_address):
        received = []
        observer = _make_observer(device_address, received)
        msg = _make_msg(device_address, position=50, message_type_id=1)
        observer.observe(msg)
        assert len(received) == 0


class TestCoverObserverWatchdogAtAnEndPosition:
    """A cover that has reached an end position must not be reported as stopped after it."""

    async def test_no_stopped_after_closed(self, device_address, clock):
        received = []
        observer = _make_observer(device_address, received)
        for position in (50, 20, 0):
            observer.observe(_make_msg(device_address, position=position))
        await clock.advance(COVER_WATCHDOG_TIMEOUT + 0.1)
        assert _values_for(received, Observable.COVER_STATE) == ["closing", "closed"]

    async def test_no_stopped_after_open(self, device_address, clock):
        received = []
        observer = _make_observer(device_address, received)
        for position in (50, 80, 100):
            observer.observe(_make_msg(device_address, position=position))
        await clock.advance(COVER_WATCHDOG_TIMEOUT + 0.1)
        assert _values_for(received, Observable.COVER_STATE) == ["opening", "open"]

    async def test_stopped_still_reported_when_the_cover_stops_on_the_way(
        self, device_address, clock
    ):
        received = []
        observer = _make_observer(device_address, received)
        for position in (50, 20):
            observer.observe(_make_msg(device_address, position=position))
        await clock.advance(COVER_WATCHDOG_TIMEOUT + 0.1)
        assert _values_for(received, Observable.COVER_STATE) == ["closing", "stopped"]


class TestCoverObserverStop:
    """An observer is stopped with its device or its gateway; a gateway can start again."""

    async def test_no_stopped_after_stop(self, device_address, clock):
        received = []
        observer = _make_observer(device_address, received)
        for position in (50, 20):
            observer.observe(_make_msg(device_address, position=position))
        observer.stop()
        await clock.advance(COVER_WATCHDOG_TIMEOUT + 0.1)
        assert _values_for(received, Observable.COVER_STATE) == ["closing"]

    async def test_movement_after_stop_is_watched_again(self, device_address, clock):
        received = []
        observer = _make_observer(device_address, received)
        for position in (50, 20):
            observer.observe(_make_msg(device_address, position=position))
        observer.stop()
        for position in (60, 70):
            observer.observe(_make_msg(device_address, position=position))
        await clock.advance(COVER_WATCHDOG_TIMEOUT + 0.1)
        assert _values_for(received, Observable.COVER_STATE) == [
            "closing",
            "opening",
            "stopped",
        ]

    async def test_first_position_after_stop_is_no_movement(
        self, device_address, clock
    ):
        """The cover may have moved while stopped: the old position says nothing."""
        received = []
        observer = _make_observer(device_address, received)
        observer.observe(_make_msg(device_address, position=20))
        observer.stop()
        observer.observe(_make_msg(device_address, position=60))
        await clock.advance(COVER_WATCHDOG_TIMEOUT + 0.1)
        assert _values_for(received, Observable.COVER_STATE) == []
        assert _values_for(received, Observable.POSITION) == [20, 60]


# ---------------------------------------------------------------------------
# Instructions sent to the cover
# ---------------------------------------------------------------------------


def _send(observer: CoverObserver, instruction: Instruction, sent: bool = True) -> None:
    """Send an instruction, as the gateway tells the observer."""
    observer.notify_instruction(instruction)
    observer.notify_instruction_result(instruction, sent)


class TestCoverCommands:
    """The instructions tell what the next positions of the cover mean."""

    @pytest.fixture
    def received(self) -> list:
        return []

    @pytest.fixture
    def observer(self, device_address, received) -> CoverObserver:
        return _make_observer(device_address, received)

    @pytest.fixture
    def report(self, device_address, clock, observer, received):
        """Let time pass and the cover send a position; gives the state reported for it."""

        async def _report(position: int, after: float = 0.0) -> str | None:
            await clock.advance(after)
            received.clear()
            observer.observe(_make_msg(device_address, position=position))
            await asyncio.sleep(0)
            return received[-1].values.get(Observable.COVER_STATE)

        return _report

    @pytest.mark.parametrize(
        ("position", "instruction", "state"),
        [
            (50, OpenCover(), "opening"),
            (50, CloseCover(), "closing"),
            (0, OpenCover(), "opening"),
            (100, CloseCover(), "closing"),
            (100, OpenCover(), "open"),
            (0, CloseCover(), "closed"),
            (50, SetCoverPositionAndAngle(position=70), "opening"),
            (50, SetCoverPositionAndAngle(position=20), "closing"),
            (50, SetCoverPositionAndAngle(position=50), "stopped"),
            (50, SetCoverPositionAndAngle(angle=20), "stopped"),
            # The cover moves to an end position first, or is locked
            (
                50,
                SetCoverPositionAndAngle(
                    position=70, repositioning_mode=CoverRepositioningMode.DOWN_FIRST
                ),
                "stopped",
            ),
            (
                50,
                SetCoverPositionAndAngle(position=70, lock_mode=CoverLockMode.BLOCKAGE),
                "stopped",
            ),
            (50, QueryCoverPositionAndAngle(), "stopped"),
            (50, OpenCover(entity="cover"), "opening"),
            (50, OpenCover(entity="ch2_cover"), "stopped"),
        ],
    )
    async def test_answer_to_a_command(
        self, observer, report, position, instruction, state
    ):
        await report(position)
        _send(observer, instruction)
        assert await report(position, after=0.08) == state

    async def test_first_position_ever_answers_a_command(self, observer, report):
        _send(observer, OpenCover())
        assert await report(50, after=0.08) == "opening"

    async def test_answer_before_the_command_is_confirmed(self, observer, report):
        await report(50)
        instruction = OpenCover()
        observer.notify_instruction(instruction)
        assert await report(50, after=0.02) == "opening"
        observer.notify_instruction_result(instruction, True)
        assert await report(60, after=3) == "opening"

    async def test_nothing_is_reported_without_an_answer(
        self, observer, report, received, clock
    ):
        """An observation tells what the cover reported, not what it was told."""
        await report(50)
        received.clear()
        _send(observer, OpenCover())
        await clock.advance(60)
        assert received == []

    @pytest.mark.parametrize(
        ("position", "instruction", "state"),
        [
            (50, OpenCover(), "stopped"),
            (0, OpenCover(), "closed"),
            (100, CloseCover(), "open"),
        ],
    )
    async def test_cover_that_does_not_move(
        self, observer, report, received, clock, position, instruction, state
    ):
        await report(position)
        _send(observer, instruction)
        await report(position, after=0.08)
        received.clear()
        await clock.advance(COVER_WATCHDOG_TIMEOUT - 0.1)
        assert received == []
        await clock.advance(0.2)
        assert _values_for(received, Observable.COVER_STATE) == [state]

    async def test_answer_does_not_count_for_the_pace(
        self, observer, report, received, clock
    ):
        """From 71 % the first position comes 0.3 s after the answer, the next 3 s later."""
        await report(71)
        _send(observer, CloseCover())
        assert await report(71, after=0.08) == "closing"
        assert await report(70, after=0.3) == "closing"
        for position in (60, 50, 40):
            assert await report(position, after=3) == "closing"
            assert len(received) == 1
        received.clear()
        await clock.advance(4.6)
        assert _values_for(received, Observable.COVER_STATE) == ["stopped"]

    async def test_movement_ends_at_the_target(self, observer, report, received, clock):
        await report(20)
        _send(observer, SetCoverPositionAndAngle(position=45))
        for after, position in ((0.08, 20), (3, 30), (3, 40)):
            assert await report(position, after=after) == "opening"
        assert await report(45, after=1.5) == "stopped"
        received.clear()
        await clock.advance(60)
        assert received == []
        # Then moved by a wall switch, also through the old target
        assert await report(40) == "closing"
        assert await report(45, after=3) == "opening"

    async def test_moved_the_other_way_by_a_wall_switch(self, observer, report):
        """The target of the instruction does not hold any more."""
        await report(20)
        _send(observer, SetCoverPositionAndAngle(position=30))
        assert await report(20, after=0.08) == "opening"
        assert await report(10, after=3) == "closing"
        assert await report(20, after=3) == "opening"
        assert await report(30, after=3) == "opening"

    async def test_turned_around_on_the_way(self, observer, report):
        """The answer has another position than the last one, but the new direction."""
        await report(80)
        assert await report(70, after=3) == "closing"
        _send(observer, OpenCover())
        assert await report(66, after=0.08) == "opening"
        assert await report(70, after=2.5) == "opening"

    async def test_stop_before_the_first_position_on_the_way(
        self, observer, report, received, clock
    ):
        """The answer has a changed position, but the cover stands still."""
        await report(74)
        _send(observer, CloseCover())
        assert await report(74, after=0.06) == "closing"
        await clock.advance(1.2)
        _send(observer, StopCover())
        assert await report(71, after=0.07) == "stopped"
        received.clear()
        await clock.advance(60)
        assert received == []

    async def test_stop_at_an_end_position(self, observer, report):
        await report(3)
        _send(observer, StopCover())
        assert await report(0, after=0.07) == "closed"

    async def test_stop_without_an_answer(self, observer, report, received, clock):
        await report(50)
        await report(60, after=3)
        received.clear()
        _send(observer, StopCover())
        await clock.advance(COVER_ANSWER_TIME - 0.1)
        assert received == []
        await clock.advance(0.2)
        assert _values_for(received, Observable.COVER_STATE) == ["stopped"]
        assert received[0].source is ObservationSource.TIMER
        await clock.advance(60)
        assert len(received) == 1

    async def test_stop_of_a_cover_at_rest(self, observer, report, received, clock):
        await report(50)
        received.clear()
        _send(observer, StopCover())
        await clock.advance(60)
        assert received == []

    async def test_movement_right_after_a_stop(self, observer, report, received, clock):
        await report(50)
        await report(60, after=3)
        _send(observer, StopCover())
        await clock.advance(0.5)
        _send(observer, OpenCover())
        assert await report(62, after=0.08) == "opening"
        received.clear()
        await clock.advance(COVER_ANSWER_TIME + 0.1)
        assert received == []

    async def test_movement_some_time_after_a_stop(self, observer, report):
        """Moved by a wall switch: no answer to the stop any more."""
        await report(50)
        _send(observer, StopCover())
        assert await report(50, after=0.07) == "stopped"
        assert await report(60, after=COVER_ANSWER_TIME + 0.1) == "opening"

    async def test_command_that_is_not_sent(self, observer, report):
        await report(50)
        _send(observer, OpenCover(), sent=False)
        assert await report(50, after=0.08) == "stopped"

    async def test_stop_that_is_not_sent(self, observer, report, received, clock):
        """The cover still moves, to the target it had."""
        await report(20)
        _send(observer, SetCoverPositionAndAngle(position=40))
        await report(20, after=0.08)
        await report(30, after=3)
        _send(observer, StopCover(), sent=False)
        received.clear()
        await clock.advance(COVER_ANSWER_TIME + 0.1)
        assert received == []
        assert await report(40, after=0.9) == "stopped"

    async def test_result_of_a_replaced_command(self, observer, report):
        """Two instructions at once: the later one counts, whatever becomes of the first."""
        await report(50)
        first, second = CloseCover(), OpenCover()
        observer.notify_instruction(first)
        observer.notify_instruction(second)
        observer.notify_instruction_result(first, False)
        observer.notify_instruction_result(second, True)
        assert await report(50, after=0.08) == "opening"

    async def test_observer_stopped_while_sending(
        self, observer, report, received, clock
    ):
        """The device was removed: no timer may start any more."""
        await report(50)
        await report(60, after=3)
        instruction = StopCover()
        observer.notify_instruction(instruction)
        observer.stop()
        received.clear()
        observer.notify_instruction_result(instruction, True)
        await clock.advance(60)
        assert received == []
