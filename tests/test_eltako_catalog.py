"""Tests for the Eltako devices in the catalog and the telegrams Eltako's telegram list gives for them."""

import pytest

from enocean_async import EEP, EURID, Observable
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.handler import EEPHandler
from enocean_async.eep.manufacturer import Manufacturer
from enocean_async.protocol.erp1.fourbs import FourBSTeachInTelegram
from enocean_async.protocol.erp1.rorg import RORG
from enocean_async.protocol.erp1.telegram import ERP1Telegram

SENDER = EURID("01:02:03:04")

# the learn telegrams of the Eltako telegram list, by what the actuator is
SHADING = bytes.fromhex("FFF80D80")
DIMMER_OR_RELAY = bytes.fromhex("E0400D80")

NEW_DEVICES = [
    ("FSB61NP", "A5-3F-7F.ELTAKO.FSB"),
    ("FSB71", "A5-3F-7F.ELTAKO.FSB"),
    ("FJ62", "A5-3F-7F.ELTAKO.FSB"),
    ("FJ62NP", "A5-3F-7F.ELTAKO.FSB"),
    ("FHD60SB", "A5-06-01.ELTAKO"),
    ("FB55EB", "A5-07-01"),
    ("FUD61NP", "A5-38-08.ELTAKO"),
    ("FUD71", "A5-38-08.ELTAKO"),
    ("FUD71L-1200W", "A5-38-08.ELTAKO"),
    ("FD62NP", "A5-38-08.ELTAKO"),
    ("FD62NPN", "A5-38-08.ELTAKO"),
    ("FSG71", "A5-38-08.ELTAKO"),
    ("FL62", "A5-38-08.ELTAKO.FSR"),
    ("FL62NP", "A5-38-08.ELTAKO.FSR"),
    ("FR62", "A5-38-08.ELTAKO.FSR"),
    ("FR62NP", "A5-38-08.ELTAKO.FSR"),
    ("FTR55EHB", "A5-10-06.ELTAKO"),
    ("FTK", "D5-00-01"),
    ("FTKB", "D5-00-01.ELTAKO"),
    ("FFKB", "D5-00-01.ELTAKO"),
    ("FTKE", "F6-10-00.ELTAKO"),
    ("FFTE", "F6-10-00.ELTAKO"),
    ("F2T55EB", "F6-02-01"),
    ("F2ZT55E", "F6-02-01"),
    ("F4T55EB", "F6-02-01"),
    ("FT4F", "F6-02-01"),
    ("FHS2", "F6-02-01"),
    ("FHS4", "F6-02-01"),
    ("FMH2", "F6-02-01"),
    ("FMH2S", "F6-02-01"),
    ("FMH4", "F6-02-01"),
    ("FMH4S", "F6-02-01"),
    ("F1T55E", "F6-01-01"),
    ("F1T80", "F6-01-01"),
    ("FKD", "F6-01-01"),
    ("FMH1W", "F6-01-01"),
    ("FPE-1", "F6-01-01"),
    ("FSM61", "F6-02-01"),
    ("FASM60", "F6-02-01"),
    ("FSMTB", "F6-02-01"),
    ("FZS65", "F6-02-01"),
    ("FKF65", "F6-01-01"),
]

# RPS status bytes: T21 = 1, NU = 1 for a press and NU = 0 for a release
PRESSED = 0x30
RELEASED = 0x20


@pytest.mark.parametrize(("model", "eep"), NEW_DEVICES)
def test_device_is_listed_with_its_profile(model: str, eep: str):
    device_type = DEVICE_TYPES[f"ELTAKO/{model}"]

    assert device_type.manufacturer == Manufacturer.ELTAKO
    assert device_type.eep == EEP(eep)


@pytest.mark.parametrize(
    ("model", "learn_telegram"),
    [
        *((m, SHADING) for m in ("FSB61", "FSB61NP", "FSB71", "FJ62", "FJ62NP")),
        *(
            (m, DIMMER_OR_RELAY)
            for m in (
                *("FUD61NP", "FUD61NPN", "FUD71", "FUD71L-1200W"),
                *("FD62NP", "FD62NPN", "FSG71"),
                *("FSR61", "FLC61NP", "FL62", "FL62NP", "FR62", "FR62NP"),
            )
        ),
    ],
)
def test_actuator_profile_sends_its_learn_telegram(model: str, learn_telegram: bytes):
    spec = EEP_SPECIFICATIONS[DEVICE_TYPES[f"ELTAKO/{model}"].eep]

    assert spec.learn_telegram_payload == learn_telegram


@pytest.mark.parametrize(
    "model",
    [
        *("FSB61", "FAH65S", "FABH65S", "FUD61NPN", "FLD61", "FB65B", "FCO2TS"),
        *("FFG7B", "FTR55ESB", "FT55", "F2T55E", "F4T55E", "FMH8", "FSM60B"),
        *("FWS81", "FNSN55EB", "FSR61", "FSR61NP", "FSR61LN", "FLC61NP"),
    ],
)
def test_earlier_entries_keep_their_ids(model: str):
    assert f"ELTAKO/{model}" in DEVICE_TYPES


def decode_rps(model: str, data: int, status: int) -> dict[str, str]:
    spec = EEP_SPECIFICATIONS[DEVICE_TYPES[f"ELTAKO/{model}"].eep]
    telegram = ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, status)
    return {k: v.value for k, v in EEPHandler(spec).decode(telegram).decoded.items()}


@pytest.mark.parametrize(
    ("model", "data", "button"),
    [
        # FSM61-UC, FASM60-UC: A1 sends "press top rocker", A3 "press bottom rocker" (main
        # catalogue); FSMTB: key right 0x70, key left 0x50; FZS65: pull 0x30 (telegram list)
        *(
            (m, d, b)
            for m in ("FSM61", "FASM60", "FSMTB")
            for d, b in ((0x70, "b0"), (0x50, "b1"))
        ),
        ("FZS65", 0x30, "a0"),
    ],
)
def test_rocker_code_is_a_button_press(model: str, data: int, button: str):
    decoded = decode_rps(model, data, PRESSED)

    assert decoded["R1"] == button
    assert decoded["EB"] == "pressed"


@pytest.mark.parametrize("model", ["FSM61", "FASM60", "FSMTB", "FZS65"])
def test_rocker_release(model: str):
    # contact opened, key in the centre, handle let go: 0x00
    assert decode_rps(model, 0x00, RELEASED)["EB"] == "released"


@pytest.mark.parametrize(
    ("data", "status", "push_button"),
    [
        # FKF65 manual: "Funk-Telegramm nach EEP F6-01-01", 0x10 card in, 0x00 card out
        pytest.param(0x10, PRESSED, "pressed", id="card_inserted"),
        pytest.param(0x00, RELEASED, "released", id="card_removed"),
    ],
)
def test_fkf65_card(data: int, status: int, push_button: str):
    assert decode_rps("FKF65", data, status)["PB"] == push_button


def test_every_eltako_device_has_a_known_profile_and_a_description():
    for device_type in DEVICE_TYPES.values():
        if device_type.manufacturer != Manufacturer.ELTAKO:
            continue
        assert device_type.eep in EEP_SPECIFICATIONS, device_type.id
        assert device_type.description, device_type.id
        assert not device_type.description.startswith("Eltako"), device_type.id


@pytest.mark.parametrize(
    ("data", "lux"),
    [
        # FAH mode of the FHD60SB: DB3 0..100 lx while DB2 = 0x00, else DB2 300..30000 lx;
        # unlike the FAH65S (0x0F), DB0 is 0x09
        pytest.param("32000009", 50.0, id="low_range"),
        pytest.param("00FF0009", 30000.0, id="high_range_top"),
    ],
)
def test_fhd60sb_brightness(data: str, lux: float):
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)
    spec = EEP_SPECIFICATIONS[EEP("A5-06-01", Manufacturer.ELTAKO)]

    message = EEPHandler(spec).decode(telegram)

    assert message.values[Observable.ILLUMINATION].value == pytest.approx(lux)


# --- operating modes: one entry per mode, the factory setting without a mode in its ID ---

A5_04_SENSORS = ("FFT55EB", "FFT60SB", "FTFB", "FTFSB")
MULTI_SENSORS = ("FMS55ESB", "FMS55SB")
MULTI_SENSOR_NFC_EEPS = (
    *("D2-14-40", "A5-04-01", "A5-04-03", "A5-02-05"),
    *("A5-06-02", "A5-06-03", "A5-14-05"),
)


@pytest.mark.parametrize(
    ("device_type_id", "eep"),
    [
        # FFG7B manual: A5-14-09 as delivered, F6-10-00 after the magnet
        ("ELTAKO/FFG7B", "A5-14-09"),
        ("ELTAKO/FFG7B/F6-10-00", "F6-10-00.ELTAKO"),
        # FSM60B manual: A5-30-03 on jumper position 3 (factory setting), A5-30-01 on 4
        ("ELTAKO/FSM60B", "A5-30-03.ELTAKO.FSM60B"),
        ("ELTAKO/FSM60B/A5-30-01", "A5-30-01.ELTAKO.FSM60B"),
        # the four manuals: A5-04-02 as delivered, A5-04-03 by jumper or slide switch
        *((f"ELTAKO/{model}", "A5-04-02") for model in A5_04_SENSORS),
        *((f"ELTAKO/{model}/A5-04-03", "A5-04-03") for model in A5_04_SENSORS),
        # telegram list, page T-11: brightness (FAH) and twilight switch (TF) from two IDs
        ("ELTAKO/FHD60SB", "A5-06-01.ELTAKO"),
        ("ELTAKO/FHD60SB/A5-38-08", "A5-38-08.ELTAKO.TF"),
        # F4USM61B manual: mode 1 (factory setting), rocker codes from one ID; modes 3, 4 and 8
        ("ELTAKO/F4USM61B", "F6-02-01"),
        ("ELTAKO/F4USM61B/A5-08-01", "A5-08-01.ELTAKO"),
        ("ELTAKO/F4USM61B/D5-00-01", "D5-00-01"),
        ("ELTAKO/F4USM61B/A5-07-01", "A5-07-01"),
        # the two manuals: D2-14-41 as delivered, one of seven other EEPs selected by NFC
        *((f"ELTAKO/{model}", "D2-14-41") for model in MULTI_SENSORS),
        *(
            (f"ELTAKO/{model}/{eep}", eep)
            for model in MULTI_SENSORS
            for eep in MULTI_SENSOR_NFC_EEPS
        ),
    ],
)
def test_operating_mode_entry(device_type_id: str, eep: str):
    assert DEVICE_TYPES[device_type_id].eep == EEP(eep)


@pytest.mark.parametrize(
    ("data", "state"),
    [
        # FFG7B manual, telegrams after switching to F6-10-00
        pytest.param(0xF0, "closed", id="closed"),
        pytest.param(0xE0, "open", id="open"),
        pytest.param(0xD0, "tilted", id="tilted"),
    ],
)
def test_ffg7b_window_handle_mode(data: int, state: str):
    spec = EEP_SPECIFICATIONS[DEVICE_TYPES["ELTAKO/FFG7B/F6-10-00"].eep]
    telegram = ERP1Telegram(RORG.RORG_RPS, bytes([data]), SENDER, PRESSED)

    message = EEPHandler(spec).decode(telegram)

    assert message.values[Observable.WINDOW_STATE].value == state


@pytest.mark.parametrize(
    ("data", "button"),
    [
        # F4USM61B manual, mode 1: E1 0x70, E2 0x50, E3 0x30, E4 0x10
        pytest.param(0x70, "b0", id="E1"),
        pytest.param(0x50, "b1", id="E2"),
        pytest.param(0x30, "a0", id="E3"),
        pytest.param(0x10, "a1", id="E4"),
    ],
)
def test_f4usm61b_inputs(data: int, button: str):
    assert decode_rps("F4USM61B", data, PRESSED)["R1"] == button


# --- F4USM61B, captured from a device on 2026-12-07 ---------------------------------------

# Mode 1 sent from base ID + 1, modes 3, 4 and 8 E1 from base ID + 1 and E3 from base ID + 2;
# the battery teach-in came from the module's chip ID. All with status 0x00, except the
# rocker codes of mode 1.


def f4usm61b_values(mode: str, rorg: RORG, data: str) -> dict:
    spec = EEP_SPECIFICATIONS[DEVICE_TYPES[f"ELTAKO/F4USM61B/{mode}"].eep]
    telegram = ERP1Telegram(rorg, bytes.fromhex(data), SENDER)
    message = EEPHandler(spec).decode(telegram)
    return {observable: value.value for observable, value in message.values.items()}


def test_captured_release_of_an_f4usm61b():
    # mode 1: opening a contact sent 0x00 with status 0x20; the presses are tested above
    assert decode_rps("F4USM61B", 0x00, RELEASED)["EB"] == "released"


@pytest.mark.parametrize(
    ("data", "voltage", "motion"),
    [
        pytest.param("9500000D", 2.98, True, id="closed_motion"),
        pytest.param("9600000F", 3.0, False, id="open_no_motion"),
    ],
)
def test_captured_mode_3_of_an_f4usm61b(data: str, voltage: float, motion: bool):
    decoded = f4usm61b_values("A5-08-01", RORG.RORG_4BS, data)

    assert decoded[Observable.VOLTAGE] == pytest.approx(voltage)
    assert decoded[Observable.ILLUMINATION] == 0
    assert decoded[Observable.MOTION] is motion


@pytest.mark.parametrize(
    ("data", "is_open"),
    [pytest.param("09", False, id="closed"), pytest.param("08", True, id="open")],
)
def test_captured_mode_4_of_an_f4usm61b(data: str, is_open: bool):
    decoded = f4usm61b_values("D5-00-01", RORG.RORG_1BS, data)

    assert decoded == {Observable.CONTACT_STATE: is_open}


@pytest.mark.parametrize(
    "data",
    [
        pytest.param("9600FF08", id="E1_captured"),
        pytest.param("9500FF08", id="E1_captured_lower_voltage"),
        # E2 and E4 send 0xC8 (semi-automatic) by the manual; not captured
        pytest.param("9600C808", id="E2_manual"),
    ],
)
def test_captured_mode_8_of_an_f4usm61b_is_motion_only(data: str):
    # data byte 0 0x08: the voltage in data byte 3 is not marked as valid, so not reported
    assert f4usm61b_values("A5-07-01", RORG.RORG_4BS, data) == {Observable.MOTION: True}


def test_captured_mode_4_teach_in_of_an_f4usm61b_is_a_learn_telegram():
    assert ERP1Telegram(RORG.RORG_1BS, bytes.fromhex("00"), SENDER).is_learning_telegram


@pytest.mark.parametrize(
    ("data", "eep"),
    [
        pytest.param("20080D85", EEP("A5-08-01", Manufacturer.ELTAKO), id="mode_3"),
        pytest.param("1C080D80", EEP("A5-07-01", Manufacturer.ELTAKO), id="battery"),
    ],
)
def test_captured_teach_in_of_an_f4usm61b(data: str, eep: EEP):
    telegram = ERP1Telegram(RORG.RORG_4BS, bytes.fromhex(data), SENDER)

    assert FourBSTeachInTelegram.from_erp1(telegram).eep == eep
