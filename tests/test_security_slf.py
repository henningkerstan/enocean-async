"""SLF parsing against *Security of EnOcean Radio Networks* V4.03, Table 3 and Annex C."""

import pytest

from enocean_async.security import SecurityLevelFormat, SecurityMode

VAES = SecurityMode.VAES_CMAC
CCM = SecurityMode.CCM


@pytest.mark.parametrize(
    ("value", "mode", "mac_size", "rlc_size", "rlc_transmitted_size"),
    [
        # Table 3
        pytest.param(0xF3, VAES, 4, 4, 4, id="F3"),
        pytest.param(0xD3, VAES, 4, 4, 3, id="D3"),
        pytest.param(0xCB, VAES, 3, 4, 3, id="CB"),
        pytest.param(0xAB, VAES, 3, 3, 3, id="AB_ptm_explicit"),
        pytest.param(0x8B, VAES, 3, 3, 0, id="8B"),
        pytest.param(0xF1, CCM, 4, 4, 4, id="F1"),
        pytest.param(0xD1, CCM, 4, 4, 3, id="D1"),
        pytest.param(0x31, CCM, 4, 4, 2, id="31"),
        pytest.param(0x11, CCM, 4, 4, 1, id="11"),
        # Annex C, legacy VAES with 16-bit RLC
        pytest.param(0x4B, VAES, 3, 2, 0, id="4B_ptm_implicit"),
        pytest.param(0x53, VAES, 4, 2, 0, id="53"),
        pytest.param(0x6B, VAES, 3, 2, 2, id="6B"),
        pytest.param(0x73, VAES, 4, 2, 2, id="73"),
        # Annex C, VAES combinations outside Table 3
        pytest.param(0x93, VAES, 4, 3, 0, id="93"),
        pytest.param(0xB3, VAES, 4, 3, 3, id="B3"),
        pytest.param(0xEB, VAES, 3, 4, 4, id="EB"),
    ],
)
def test_supported_values(value, mode, mac_size, rlc_size, rlc_transmitted_size):
    slf = SecurityLevelFormat.from_byte(value)

    assert slf.value == value
    assert slf.mode is mode
    assert slf.mac_size == mac_size
    assert slf.rlc_size == rlc_size
    assert slf.rlc_transmitted_size == rlc_transmitted_size


@pytest.mark.parametrize(
    ("value", "implicit", "reduced", "rolls_over"),
    [
        pytest.param(0x4B, True, False, True, id="4B_ptm_implicit"),
        pytest.param(0xAB, False, False, False, id="AB_ptm_explicit"),
        pytest.param(0x8B, True, False, True, id="24-bit_implicit"),
        pytest.param(0x6B, False, False, True, id="16-bit_explicit"),
        pytest.param(0xCB, False, True, False, id="32-bit_24_transmitted"),
        pytest.param(0x11, False, True, False, id="ccm_8_transmitted"),
        pytest.param(0xF3, False, False, False, id="32-bit_explicit"),
    ],
)
def test_rlc_properties(value, implicit, reduced, rolls_over):
    slf = SecurityLevelFormat.from_byte(value)

    assert slf.implicit_rlc is implicit
    assert slf.reduced_rlc is reduced
    assert slf.rlc_rolls_over is rolls_over


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        pytest.param(0xA8, "not encrypted", id="no_encryption"),
        pytest.param(0xAA, "reserved security mode", id="reserved_mode"),
        pytest.param(0xAF, "reserved security mode", id="rfu_bit_set"),
        pytest.param(0xA3, "no CMAC", id="no_cmac"),
        pytest.param(0xBB, "reserved MAC size", id="reserved_mac_size"),
        pytest.param(0x0B, "no RLC", id="no_rlc"),
        pytest.param(0x2B, "reserved or not defined", id="reserved_rlc_size"),
        pytest.param(0xE9, "4-byte MAC", id="ccm_3_byte_mac"),
        pytest.param(0xB1, "not defined for CCM", id="ccm_24_bit_rlc"),
        pytest.param(0x51, "not defined for CCM", id="ccm_implicit"),
    ],
)
def test_unsupported_values_name_the_reason(value, reason):
    with pytest.raises(ValueError, match=reason):
        SecurityLevelFormat.from_byte(value)


def test_value_must_be_a_byte():
    with pytest.raises(ValueError, match="byte"):
        SecurityLevelFormat.from_byte(0x100)
