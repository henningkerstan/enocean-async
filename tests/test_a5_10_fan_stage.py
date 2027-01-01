"""Tests for the fan stage of A5-10 room operating panels, and the fan speed of D2-20-02."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.value_kind import ValueKind

SENDER = EURID("01:02:03:04")
DATA_TELEGRAM = 0x08  # LRN bit (DB0.3) set


def decode(eep: str, data: bytes) -> dict:
    telegram = ERP1Telegram(RORG.RORG_4BS, data, SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


def test_fan_stage_is_a_named_set():
    assert Observable.FAN_STAGE.kind == ValueKind.ENUM
    assert Observable.FAN_STAGE.possible_values == [
        "auto",
        "off",
        "0",
        "1",
        "2",
        "3",
        "4",
        "5",
    ]


@pytest.mark.parametrize(
    ("fan", "stage"),
    [
        (255, "auto"),
        (210, "auto"),
        (209, "0"),
        (190, "0"),
        (189, "1"),
        (165, "1"),
        (164, "2"),
        (145, "2"),
        (144, "3"),
        (0, "3"),
    ],
)
def test_turn_switch_for_fan_speed(fan: int, stage: str):
    """A5-10-01: an 8-bit turn switch, whose value ranges are stages."""
    values = decode("A5-10-01", bytes([fan, 0x80, 0x80, DATA_TELEGRAM]))

    assert values[Observable.FAN_STAGE] == stage
    assert Observable.FAN_SPEED not in values


@pytest.mark.parametrize(
    ("fan", "stage"),
    [(0, "auto"), (1, "0"), (4, "3"), (6, "5"), (7, "off")],
)
def test_fan_speed_with_eight_steps(fan: int, stage: str):
    """A5-10-18: FAN in DB0.6...DB0.4."""
    values = decode("A5-10-18", bytes([0x00, 0x80, 0x80, fan << 4 | DATA_TELEGRAM]))

    assert values[Observable.FAN_STAGE] == stage


@pytest.mark.parametrize(("fan", "stage"), [(0, "auto"), (1, "0"), (4, "3")])
def test_fan_speed_with_five_steps(fan: int, stage: str):
    """A5-10-22: FAN in DB0.7...DB0.5, where 'Speed 0 / OFF' is one step."""
    values = decode("A5-10-22", bytes([0x80, 0x80, 0x80, fan << 5 | DATA_TELEGRAM]))

    assert values[Observable.FAN_STAGE] == stage


@pytest.mark.parametrize("fan", [5, 6, 7])
def test_reserved_fan_speed_gives_no_fan_stage(fan: int):
    values = decode("A5-10-22", bytes([0x80, 0x80, 0x80, fan << 5 | DATA_TELEGRAM]))

    assert Observable.FAN_STAGE not in values


@pytest.mark.parametrize(("flag", "reported"), [(0x10, True), (0x00, False)])
def test_fan_speed_flag(flag: int, reported: bool):
    """A5-10-1F: the fan speed flag (DB0.4) says whether the fan speed is present."""
    values = decode("A5-10-1F", bytes([170, 0x80, 0x80, flag | DATA_TELEGRAM]))

    assert (Observable.FAN_STAGE in values) == reported


def test_entity_of_a_room_operating_panel_is_the_fan_stage():
    entities = {e.id for e in EEP_SPECIFICATIONS[EEP("A5-10-01")].entities}

    assert "fan_stage" in entities
    assert "fan_speed" not in entities


def test_fan_speed_of_a_fan_is_reported_in_percent():
    """D2-20-02 fan status: message ID 1 in DB3.6...DB3.0, fan speed 0...100 % in DB0."""
    telegram = ERP1Telegram(RORG.RORG_VLD, bytes([0x01, 0x00, 0x00, 60]), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP("D2-20-02")]).decode(telegram)

    assert message.values[Observable.FAN_SPEED].value == 60
    assert message.values[Observable.FAN_SPEED].unit == "%"
    assert Observable.FAN_SPEED.unit == "%"


def test_every_fan_speed_text_has_a_fan_stage():
    from enocean_async.eep.a5 import a5_10

    texts = {
        *a5_10._FAN8_ENUM.values(),
        *a5_10._FAN3_ENUM.values(),
        *a5_10._FAN3_2223_ENUM.values(),
    }
    assert texts == set(a5_10._FAN_STAGE_OF_TEXT)
    assert set(a5_10._FAN_STAGE_OF_TEXT.values()) <= set(
        Observable.FAN_STAGE.possible_values
    )


@pytest.mark.parametrize(
    ("eep", "stages"),
    [
        pytest.param("A5-10-01", ["auto", "0", "1", "2", "3"], id="8_bit"),
        pytest.param("A5-10-1F", ["auto", "0", "1", "2", "3"], id="8_bit_1f"),
        pytest.param(
            "A5-10-18",
            ["auto", "off", "0", "1", "2", "3", "4", "5"],
            id="3_bit",
        ),
        # "Speed 0 / Off" is stage 0; 5 to 7 are reserved
        pytest.param("A5-10-22", ["auto", "0", "1", "2", "3"], id="3_bit_22"),
    ],
)
def test_fan_stage_entity_offers_the_stages_of_its_panel(eep: str, stages: list):
    entities = {e.id: e for e in EEP_SPECIFICATIONS[EEP(eep)].entities}

    assert entities["fan_stage"].possible_values(Observable.FAN_STAGE) == stages


def _panels_with_fan_stage():
    return [
        pytest.param(eep, id=str(eep))
        for eep, spec in EEP_SPECIFICATIONS.items()
        if (eep.rorg, eep.func) == (0xA5, 0x10)
        and any(Observable.FAN_STAGE in e.observables for e in spec.entities)
    ]


@pytest.mark.parametrize("eep", _panels_with_fan_stage())
def test_every_fan_stage_entity_declares_what_its_field_can_give(eep):
    from enocean_async.eep.a5 import a5_10

    spec = EEP_SPECIFICATIONS[eep]
    fan = next(f for f in spec.telegrams[0].datafields if f.id == "FAN")
    entity = next(e for e in spec.entities if Observable.FAN_STAGE in e.observables)

    assert entity.possible_enum_values[Observable.FAN_STAGE] == {
        a5_10._FAN_STAGE_OF_TEXT[text] for text in fan.range_enum.values()
    }
