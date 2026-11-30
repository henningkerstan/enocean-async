"""RLC tracking against *Security of EnOcean Radio Networks* V4.03, §6.3 and Annex C.1."""

import pytest

from enocean_async.security import RLC_WINDOW, SecurityLevelFormat
from enocean_async.security.rlc import next_rlc, rlc_candidates, rlc_to_bytes

PTM_EXPLICIT = SecurityLevelFormat.from_byte(0xAB)  # 24-bit RLC, transmitted
PTM_IMPLICIT = SecurityLevelFormat.from_byte(0x4B)  # 16-bit RLC, implicit, rolls over
IMPLICIT_24 = SecurityLevelFormat.from_byte(0x8B)
EXPLICIT_16 = SecurityLevelFormat.from_byte(0x6B)
EXPLICIT_32 = SecurityLevelFormat.from_byte(0xF3)
CCM_REDUCED_8 = SecurityLevelFormat.from_byte(0x11)


def candidates(slf, lowest, transmitted, window=RLC_WINDOW):
    return list(rlc_candidates(slf, lowest, transmitted, window))


def test_rlc_bytes_have_the_internal_size():
    assert rlc_to_bytes(0x38, PTM_EXPLICIT) == bytes.fromhex("000038")
    assert rlc_to_bytes(0x38, PTM_IMPLICIT) == bytes.fromhex("0038")
    assert rlc_to_bytes(0xF392, EXPLICIT_32) == bytes.fromhex("0000F392")


# Explicit (full) RLC, §6.3.2


def test_explicit_rlc_at_or_above_rlc_r_is_tried():
    assert candidates(PTM_EXPLICIT, 0x37, 0x37) == [0x37]
    assert candidates(PTM_EXPLICIT, 0x37, 0x38) == [0x38]
    assert candidates(PTM_EXPLICIT, 0x37, 0x123456) == [0x123456]


def test_explicit_rlc_below_rlc_r_is_a_replay():
    assert candidates(PTM_EXPLICIT, 0x38, 0x37) == []
    assert candidates(PTM_EXPLICIT, 0x38, 0) == []


def test_explicit_rlc_advances_by_one():
    assert next_rlc(PTM_EXPLICIT, 0x38) == 0x39


def test_explicit_rlc_does_not_roll_over():
    """Annex C.1: a 24-bit explicit RLC does not roll over; once used up, nothing is accepted."""
    used_up = next_rlc(PTM_EXPLICIT, 0xFFFFFF)

    assert used_up == 0x1000000
    assert candidates(PTM_EXPLICIT, used_up, 0xFFFFFF) == []
    assert candidates(PTM_EXPLICIT, used_up, 0) == []


# Implicit RLC with window, §6.3.3.3


def test_implicit_rlc_tries_the_window():
    assert candidates(PTM_IMPLICIT, 0x0100, None) == list(range(0x0100, 0x0100 + 128))


def test_implicit_rlc_window_can_be_smaller():
    assert candidates(IMPLICIT_24, 5, None, window=3) == [5, 6, 7]


def test_16_bit_implicit_rlc_rolls_over():
    assert candidates(PTM_IMPLICIT, 0xFFFE, None, window=4) == [
        0xFFFE,
        0xFFFF,
        0x0000,
        0x0001,
    ]
    assert next_rlc(PTM_IMPLICIT, 0xFFFF) == 0


def test_24_bit_implicit_rlc_rolls_over():
    assert candidates(IMPLICIT_24, 0xFFFFFF, None, window=2) == [0xFFFFFF, 0]
    assert next_rlc(IMPLICIT_24, 0xFFFFFF) == 0


# Legacy 16-bit explicit RLC, Annex C.1: rolls over, window


def test_16_bit_explicit_rlc_within_the_window():
    assert candidates(EXPLICIT_16, 0x1000, 0x1000) == [0x1000]
    assert candidates(EXPLICIT_16, 0x1000, 0x107F) == [0x107F]


def test_16_bit_explicit_rlc_outside_the_window():
    assert candidates(EXPLICIT_16, 0x1000, 0x1080) == []
    assert candidates(EXPLICIT_16, 0x1000, 0x0FFF) == []


def test_16_bit_explicit_rlc_across_the_rollover():
    assert candidates(EXPLICIT_16, 0xFFF0, 0x0005) == [0x0005]
    assert next_rlc(EXPLICIT_16, 0xFFFF) == 0


# Reduced RLC, §6.3.3.2


def test_reduced_rlc_example_1():
    """RLC_R 0x010203F0, received 0xF2 → 0x010203F2, new RLC_R 0x010203F3."""
    assert candidates(CCM_REDUCED_8, 0x010203F0, 0xF2) == [0x010203F2]
    assert next_rlc(CCM_REDUCED_8, 0x010203F2) == 0x010203F3


def test_reduced_rlc_example_2():
    """RLC_R 0x010203F2, received 0x01 → 0x01020401, new RLC_R 0x01020402."""
    assert candidates(CCM_REDUCED_8, 0x010203F2, 0x01) == [0x01020401]
    assert next_rlc(CCM_REDUCED_8, 0x01020401) == 0x01020402


def test_reduced_rlc_equal_to_the_stored_part():
    assert candidates(CCM_REDUCED_8, 0x010203F2, 0xF2) == [0x010203F2]


def test_reduced_rlc_beyond_32_bits_is_not_tried():
    assert candidates(CCM_REDUCED_8, 0xFFFFFFF0, 0x01) == []


# Invalid input


def test_transmitted_rlc_is_required_unless_implicit():
    with pytest.raises(ValueError, match="transmitted RLC"):
        candidates(PTM_EXPLICIT, 0, None)
    with pytest.raises(ValueError, match="transmitted RLC"):
        candidates(PTM_IMPLICIT, 0, 5)


def test_transmitted_rlc_must_fit_its_size():
    with pytest.raises(ValueError, match="does not fit"):
        candidates(CCM_REDUCED_8, 0, 0x100)


def test_rlc_r_must_fit_the_rlc_size():
    with pytest.raises(ValueError, match="does not fit"):
        candidates(PTM_IMPLICIT, 0x10000, None)
