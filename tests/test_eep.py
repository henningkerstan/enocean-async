import pytest

from enocean_async import DEVICE_TYPES, EEP, DeviceType
from enocean_async.eep import EEP_SPECIFICATIONS
from enocean_async.eep.device_type import _MANUFACTURER_TYPES
from enocean_async.eep.manufacturer import Manufacturer


def test_from_and_to_string():
    assert str(EEP("F6-02-01")) == "F6-02-01"


def test_wrong_string():
    with pytest.raises(ValueError):
        EEP("F6-0201")

    with pytest.raises(ValueError):
        EEP("FZ-06-01")


def test_hash():
    assert EEP("F6-02-01").__hash__() == hash((0xF6, 0x02, 0x01, None, None))


def test_repr():
    # __repr__ delegates to __str__; manufacturer is shown as enum member name.
    id = EEP("F6-02-01", Manufacturer.ENOCEAN)
    assert repr(id) == "F6-02-01.ENOCEAN"


def test_variant_str():
    assert str(EEP("A5-3F-7F.ELTAKO.FSB")) == "A5-3F-7F.ELTAKO.FSB"


def test_variant_kwarg():
    eep = EEP("A5-3F-7F", Manufacturer.ELTAKO, variant="FSB")
    assert str(eep) == "A5-3F-7F.ELTAKO.FSB"
    assert eep.variant == "FSB"


def test_variant_is_uppercased():
    assert EEP("A5-3F-7F.ELTAKO.fsb").variant == "FSB"


def test_variant_equality():
    assert EEP("A5-3F-7F.ELTAKO.FSB") == EEP("A5-3F-7F.ELTAKO.FSB")
    assert EEP("A5-3F-7F.ELTAKO.FSB") != EEP("A5-3F-7F.ELTAKO.FRGBW")
    assert EEP("A5-3F-7F.ELTAKO.FSB") != EEP("A5-3F-7F.ELTAKO")


def test_variant_conflict_raises():
    with pytest.raises(ValueError):
        EEP("A5-3F-7F.ELTAKO.FSB", variant="FRGBW")


@pytest.mark.parametrize(
    "eep",
    ["A5-30-03", "A5-30-03.ELTAKO", "A5-30-03.ELTAKO.FSM60B"],
)
def test_generic_eep_has_neither_manufacturer_nor_variant(eep):
    assert EEP(eep).generic == EEP("A5-30-03")


def test_former_name_of_the_eltako_fsb_profile_is_not_the_profile():
    """The FSB profile was named A5-7F-3F, with FUNC and TYPE swapped; that name is gone."""
    from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS

    current = EEP("A5-3F-7F.ELTAKO.FSB")

    assert EEP("A5-7F-3F.ELTAKO.FSB") != current
    assert EEP("A5-7F-3F.ELTAKO.FSB") not in EEP_SPECIFICATIONS
    assert "ELTAKO/A5-7F-3F/FSB" not in DEVICE_TYPES
    assert EEP_SPECIFICATIONS[current].eep == current
    assert DEVICE_TYPES["ELTAKO/A5-3F-7F/FSB"].eep == current
    assert DEVICE_TYPES["ELTAKO/FSB61"].eep == current


def test_former_import_name_of_the_eltako_fsb_profile_is_gone():
    import enocean_async.eep.a5 as a5

    assert hasattr(a5, "EEP_A5_3F_7F_ELTAKO_FSB")
    assert not hasattr(a5, "EEP_A5_7F_3F_ELTAKO_FSB")


def test_generic_device_type_of_an_eep():
    assert DeviceType.generic(EEP("D2-05-00")) is DEVICE_TYPES["EEP/D2-05-00"]
    assert (
        DeviceType.generic(EEP("A5-3F-7F.ELTAKO.FSB"))
        is DEVICE_TYPES["ELTAKO/A5-3F-7F/FSB"]
    )


def test_generic_device_type_is_never_a_product():
    """The NodOn SIN-2-RS-01 has the EEP D2-05-00, but only its ID selects it."""
    assert DEVICE_TYPES["NODON/SIN-2-RS-01"].eep == EEP("D2-05-00")
    assert DeviceType.generic(EEP("D2-05-00")).manufacturer is None


def test_every_generic_entry_is_found_by_its_eep():
    for device_type in DEVICE_TYPES.values():
        if device_type.manufacturer is None:
            assert DeviceType.generic(device_type.eep) is device_type


def test_generic_device_type_of_an_unsupported_eep():
    with pytest.raises(KeyError):
        DeviceType.generic(EEP("A5-FF-FF"))


def test_device_type_for_eep_is_gone():
    import enocean_async
    import enocean_async.eep

    assert not hasattr(enocean_async, "device_type_for_eep")
    assert not hasattr(enocean_async.eep, "device_type_for_eep")


def test_a_product_id_has_one_slash():
    """A space or "/" in a model becomes "-": ELTAKO/FSR61-8 for the FSR61/8.

    An entry for another operating mode has a second "/", before its mode.
    """
    products = [d for d in DEVICE_TYPES.values() if d.manufacturer is not None]

    assert [
        d.id for d in products if d.id.count("/") != (1 if d.mode is None else 2)
    ] == []
    assert DEVICE_TYPES["ELTAKO/FSR61-8"].model == "FSR61/8"


def test_no_two_catalog_entries_share_an_id():
    """DEVICE_TYPES is keyed by ID: an entry with the ID of another would replace it."""
    assert len(DEVICE_TYPES) == len(EEP_SPECIFICATIONS) + len(_MANUFACTURER_TYPES)
