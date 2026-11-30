"""VAES and CMAC against the worked examples of *Security of EnOcean Radio Networks* V4.03, Annex A."""

import pytest

from enocean_async.security.crypto import (
    VAES_INIT_VECTOR,
    aes128_encrypt_block,
    cmac,
    vaes,
    vaes_encryption_vectors,
)


def h(text: str) -> bytes:
    return bytes.fromhex(text.replace(" ", ""))


# Annex A.1: PTM switch, SLF 0xAB (VAES, 3-byte MAC, 24-bit RLC transmitted)
A1_KEY = h("8E 02 D4 9A 10 C1 AE 40 45 B5 99 C2 9A 05 A2 7C")
# Annex A.2: 4BS sensor, SLF 0xAB
A2_KEY = h("45 6E 4F 63 65 61 6E 20 47 6D 62 48 2E 31 33 00")
# Annex A.3: VLD multi-sensor, SLF 0xF3 (VAES, 4-byte MAC, 32-bit RLC transmitted)
A3_KEY = h("92 6E 21 44 9E 72 A2 67 3D 85 E0 97 EF 8A 50 CF")

# (key, RLC, plaintext R-ORG || DATA, encryption vector 1, encrypted)
VAES_EXAMPLES = [
    pytest.param(
        A1_KEY,
        h("00 00 38"),
        h("0B"),
        h("29 D6 00 24 78 01 C1 7D 08 D7 0E 73 1D DF 39 E1"),
        h("22"),
        id="A.1.3.1_ptm_data",
    ),
    pytest.param(
        A2_KEY,
        h("C0 FF EE"),
        h("A5 08 27 FF 80"),
        h("9B E2 E3 5D 5F E7 85 86 45 20 05 87 DD 3B 51 5C"),
        h("3E EA C4 A2 DF"),
        id="A.2.3.1_4bs_data",
    ),
    pytest.param(
        A3_KEY,
        h("00 00 F3 91"),
        h("D4 40 FF 0B 00 41 14 D2"),
        h("B0 F8 C2 27 E7 D9 7A 2F 58 7D 1D CF BB 53 5F 57"),
        h("64 B8 3D 2C E7 98 6E FD"),
        id="A.3.3.2.1_ute",
    ),
    pytest.param(
        A3_KEY,
        h("00 00 F3 92"),
        h("D2 A0 DA C0 18 6B EE F2 26 E0"),
        h("A2 59 C7 CA F4 3F 5C 76 FF 83 90 E8 79 A1 A1 EA"),
        h("70 F9 1D 0A EC 54 B2 84 D9 63"),
        id="A.3.4.1.1_vld_data",
    ),
]


@pytest.mark.parametrize(("key", "rlc", "plain", "vector", "encrypted"), VAES_EXAMPLES)
def test_vaes_encryption_vector(key, rlc, plain, vector, encrypted):
    assert vaes_encryption_vectors(key, rlc, 1) == [vector]


@pytest.mark.parametrize(("key", "rlc", "plain", "vector", "encrypted"), VAES_EXAMPLES)
def test_vaes_encrypts(key, rlc, plain, vector, encrypted):
    assert vaes(key, rlc, plain) == encrypted


def test_vaes_longer_than_one_block_chains_the_vectors():
    """§7.1.2, Figure 23: vector n+1 = AES(key, vector n XOR variable init vector).

    Annex A has no example longer than 16 bytes, so the second block is checked against the
    figure's construction.
    """
    rlc = h("00 00 F3 92")
    payload = bytes(range(20))
    variable_iv = bytes(a ^ b for a, b in zip(VAES_INIT_VECTOR, rlc.ljust(16, b"\x00")))
    vector_1 = aes128_encrypt_block(A3_KEY, variable_iv)
    vector_2 = aes128_encrypt_block(
        A3_KEY, bytes(a ^ b for a, b in zip(vector_1, variable_iv))
    )

    expected = bytes(p ^ k for p, k in zip(payload, vector_1 + vector_2[:4]))

    assert vaes_encryption_vectors(A3_KEY, rlc, 2) == [vector_1, vector_2]
    assert vaes(A3_KEY, rlc, payload) == expected
    assert vaes(A3_KEY, rlc, expected) == payload


def test_vaes_rejects_a_wrong_key_size():
    with pytest.raises(ValueError, match="16 bytes"):
        vaes(A1_KEY[:15], h("00 00 38"), h("0B"))


# (key, CMAC input R-ORG-S || encrypted R-ORG/DATA || RLC, full 16-byte CMAC, transmitted MAC)
CMAC_EXAMPLES = [
    pytest.param(
        A1_KEY,
        h("30 22 00 00 38"),
        h("BF 15 03 9F 7E 23 78 82 42 54 7A 65 8E 47 A0 5A"),
        h("BF 15 03"),
        id="A.1.3.2_ptm_data",
    ),
    pytest.param(
        A2_KEY,
        h("31 3E EA C4 A2 DF C0 FF EE"),
        h("EA F2 0E ED 28 67 9F 64 1C 15 B1 0B 93 08 D0 D4"),
        h("EA F2 0E"),
        id="A.2.3.2_4bs_data",
    ),
    pytest.param(
        A3_KEY,
        h("31 64 B8 3D 2C E7 98 6E FD 00 00 F3 91"),
        h("E1 90 62 31 0E 9F 0F 50 54 EB E3 BE E2 2A EA F9"),
        h("E1 90 62 31"),
        id="A.3.3.2.2_ute",
    ),
    pytest.param(
        A3_KEY,
        h("31 70 F9 1D 0A EC 54 B2 84 D9 63 00 00 F3 92"),
        h("04 A9 D4 C3 0F 6A A3 8F 9B 49 FB 0A 41 0F 4F 80"),
        h("04 A9 D4 C3"),
        id="A.3.4.1.2_vld_data",
    ),
]


@pytest.mark.parametrize(("key", "data", "full", "transmitted"), CMAC_EXAMPLES)
def test_cmac(key, data, full, transmitted):
    mac = cmac(key, data)
    assert mac == full
    assert mac[: len(transmitted)] == transmitted
