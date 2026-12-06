"""Tests for the device type catalog: IDs, operating modes and the products of each variant."""

from collections import defaultdict

import pytest

from enocean_async import EEP
from enocean_async.eep import DEVICE_TYPES, EEP_SPECIFICATIONS
from enocean_async.eep.device_type import _MANUFACTURER_TYPES, DeviceType
from enocean_async.eep.manufacturer import Manufacturer

HANDLE = EEP("F6-10-00", Manufacturer.ELTAKO)


@pytest.mark.parametrize(
    ("mode", "device_type_id"),
    [
        pytest.param(None, "ELTAKO/FFG7B", id="factory_setting"),
        pytest.param("F6-10-00", "ELTAKO/FFG7B/F6-10-00", id="other_mode"),
    ],
)
def test_mode_is_part_of_the_id_only_when_set(mode: str | None, device_type_id: str):
    device_type = DeviceType(Manufacturer.ELTAKO, "FFG7B", HANDLE, mode=mode)

    assert device_type.id == device_type_id


def test_a_product_has_one_entry_per_mode():
    entries = defaultdict(list)
    for device_type in _MANUFACTURER_TYPES:
        entries[(device_type.manufacturer, device_type.model)].append(device_type)

    for product, modes in entries.items():
        # one factory setting, and each mode sends its own EEP
        assert [m.mode for m in modes].count(None) == 1, product
        assert len({m.eep for m in modes}) == len(modes), product


def test_every_manufacturer_variant_has_a_product():
    """A user interface can then offer a manufacturer's variant through its products."""
    product_eeps = {device_type.eep for device_type in _MANUFACTURER_TYPES}

    without = sorted(
        str(eep)
        for eep in EEP_SPECIFICATIONS
        if eep.manufacturer is not None and eep not in product_eeps
    )

    assert without == []
