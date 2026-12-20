"""Tests for the day/night switch of the A5-10 room operating panels: a mode, True = day."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram
from enocean_async.semantics.entity import EntityType

SENDER = EURID("01:02:03:04")

# the profiles with SLSW in DB0.0: 0 = Position I / Night / Off, 1 = Position O / Day / On
DAY_NIGHT_PROFILES = [
    "A5-10-02",
    "A5-10-06",
    "A5-10-09",
    "A5-10-0D",
    "A5-10-11",
    "A5-10-14",
]


@pytest.mark.parametrize("eep", DAY_NIGHT_PROFILES)
@pytest.mark.parametrize(("db0", "day"), [(0x09, True), (0x08, False)])
def test_slide_switch_is_day_or_night(eep: str, db0: int, day: bool):
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(f"000000{db0:02X}"), SENDER)
    message = EEPHandler(EEP_SPECIFICATIONS[EEP(eep)]).decode(telegram)

    assert message.values[Observable.DAY_NIGHT].value is day


@pytest.mark.parametrize("eep", DAY_NIGHT_PROFILES)
def test_day_night_entity_is_a_binary_sensor(eep: str):
    entities = {e.id: e for e in EEP_SPECIFICATIONS[EEP(eep)].entities}

    assert entities["day_night"].observables == {Observable.DAY_NIGHT}
    assert entities["day_night"].entity_type == EntityType.BINARY
