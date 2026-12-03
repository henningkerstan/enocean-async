"""Device-type catalog: known physical devices mapped to EEPs.

Each :class:`DeviceType` entry associates a manufacturer and model name with its
EnOcean Equipment Profile.  Entries with ``manufacturer=None`` are generic
EEP-level entries; they are auto-derived in :mod:`enocean_async.eep` from
:data:`EEP_SPECIFICATIONS` so the catalog always stays in sync with supported
profiles.  Manufacturer-specific entries represent known physical products.

The catalog is assembled in :mod:`enocean_async.eep` as :data:`DEVICE_TYPES`
(a ``dict[str, DeviceType]`` keyed by :attr:`DeviceType.id`) and is exported
from the top-level ``enocean_async`` package.  Integrations (e.g. Home
Assistant) use it to let users choose a device by name rather than entering an
EEP code directly.
"""

from dataclasses import dataclass
from functools import partial

from .id import EEP
from .manufacturer import Manufacturer


@dataclass(frozen=True)
class DeviceType:
    """A known physical device or generic EEP category.

    ``manufacturer=None`` marks a generic entry (any manufacturer implementing
    this EEP).  Manufacturer-specific entries narrow the selection to a single
    known product and are intended for UI/UX.
    """

    manufacturer: Manufacturer | None
    model: str
    eep: EEP
    description: str = ""

    @property
    def id(self) -> str:
        """Stable string identifier for this device type.

        Always ``{NAMESPACE}/{CODE}`` in uppercase:

        - Generic entries use ``EEP`` as the namespace: ``"EEP/A5-02-01"``.
        - Manufacturer-specific EEP entries: ``"ELTAKO/A5-08-01"``.
        - Manufacturer-specific EEP entries with variant: ``"ELTAKO/A5-3F-7F/FSB"``.
        - Named product entries: ``"ELTAKO/FAH65S"``, ``"TRIO_2_SYS/WALL-SWITCH"``.
        """
        if self.manufacturer is not None:
            return f"{self.manufacturer.name}/{self.model.replace(' ', '-')}".upper()
        return self._generic_id(self.eep)

    @staticmethod
    def _generic_id(eep: EEP) -> str:
        """ID of the generic entry for an EEP (see :attr:`id`)."""
        if eep.manufacturer is not None:
            eep_code = f"{eep.rorg:02X}-{eep.func:02X}-{eep.type:02X}"
            key = f"{eep.manufacturer.name}/{eep_code}"
            if eep.variant is not None:
                key = f"{key}/{eep.variant}"
            return key
        return f"EEP/{eep}"

    @classmethod
    def generic(cls, eep: EEP) -> "DeviceType":
        """Return the generic catalog entry for an EEP, e.g. ``"EEP/D2-05-00"``.

        This is the device type to use when only the EEP of a device is known, e.g. after a
        teach-in. It is never a specific product: several products can share an EEP, and
        one of them can only be chosen by its ID, e.g. ``DEVICE_TYPES["NODON/SIN-2-RS-01"]``.

        Raises :exc:`KeyError` if the EEP is not supported.
        """
        from . import DEVICE_TYPES  # the catalog is assembled in enocean_async.eep

        return DEVICE_TYPES[cls._generic_id(eep)]


# ---------------------------------------------------------------------------
# Manufacturer-specific entries
# Generic EEP entries are generated automatically from EEP_SPECIFICATIONS
# (see _build_device_types() below) — do not duplicate them here.
# ---------------------------------------------------------------------------

_Eltako = partial(DeviceType, Manufacturer.ELTAKO)
_NodOn = partial(DeviceType, Manufacturer.NODON)

_MANUFACTURER_TYPES: list[DeviceType] = [
    # Eltako
    _Eltako(
        "FSB61",
        EEP("A5-3F-7F.ELTAKO.FSB"),
        "Eltako FSB roller-shutter / blind actuator (FSB14, FSB61, FSB71)",
    ),
    _Eltako(
        "FAH65S",
        EEP("A5-06-01", Manufacturer.ELTAKO),
        "Wireless outdoor brightness sensor",
    ),
    _Eltako(
        "FABH65S",
        EEP("A5-08-01", Manufacturer.ELTAKO),
        "Wireless outdoor occupancy and brightness sensor",
    ),
    _Eltako(
        "FABH130",
        EEP("F6-02-01.ELTAKO.FABH130"),
        "Wireless outdoor motion/brightness sensor; reports motion as set on the device (brightness threshold, follow-up time), not the brightness",
    ),
    _Eltako("FUD61NPN", EEP("A5-38-08.ELTAKO"), "Wireless universal dimmer 230V"),
    _Eltako("FLD61", EEP("A5-38-08.ELTAKO"), "PWM LED dimmer 12–36 V DC, up to 4 A"),
    _Eltako(
        "FSUD",
        EEP("A5-38-08.ELTAKO.FSUD"),
        "Wireless actuator socket universal dimmer switch",
    ),
    *(
        _Eltako(
            model,
            EEP("A5-38-08.ELTAKO.FSR"),
            "Wireless actuator impulse switch with integrated relay function",
        )
        for model in ("FSR61", "FSR61NP", "FSR61LN", "FSR61/8")
    ),
    _Eltako(
        "FLC61NP", EEP("A5-38-08.ELTAKO.FSR"), "Wireless actuator light controller"
    ),
    _Eltako("FB65B", EEP("A5-07-01"), "Wireless motion sensor"),
    _Eltako(
        "FCO2TS",
        EEP("A5-09-04"),
        "Wireless CO2 table sensor with temperature and humidity",
    ),
    _Eltako(
        "FFG7B",
        EEP("A5-14-09"),
        "Wireless window handle sensor (delivery state; not switched to F6-10-00)",
    ),
    _Eltako(
        "mTronic",
        EEP("A5-14-0A"),
        "Wireless window multisensor in the rebate with battery; its burglary alarm is reported as vibration",
    ),
    _Eltako(
        "FTR55ESB",
        EEP("A5-10-06", Manufacturer.ELTAKO),
        "Wireless temperature controller with hand wheel (operating mode FHK)",
    ),
    _Eltako("FT55", EEP("F6-02-01"), "Battery-less wireless wall switch"),
    _Eltako(
        "F2T55E",
        EEP("F6-02-01"),
        "Battery-less wireless pushbutton with one rocker (also F2T55EOR, without frame)",
    ),
    _Eltako(
        "F4T55E",
        EEP("F6-02-01"),
        "Battery-less wireless pushbutton with two rockers (also F4T55EOR, without frame)",
    ),
    _Eltako(
        "FMH8",
        EEP("F6-02-01"),
        "Battery-less mini hand-held transmitter with 8 buttons; two radio modules with a sender ID each (buttons 1–4 and 5–8), to be added as two devices",
    ),
    _Eltako(
        "FSM60B",
        EEP("A5-30-03.ELTAKO.FSM60B"),
        "Wireless transmitter module for the water probe FWS60 (factory setting)",
    ),
    _Eltako(
        "FWS81",
        EEP("F6-05-01", Manufacturer.ELTAKO),
        "Battery-less wireless water sensor",
    ),
    _Eltako(
        "FNSN55EB",
        EEP("F6-01-01"),
        "Wireless 1-way proximity sensor; sends like a push button when a hand approaches and is removed",
    ),
    # Hoppe
    DeviceType(
        Manufacturer.HOPPE, "SecuSignal", EEP("F6-10-00"), "Wireless window handle"
    ),
    # Jung
    DeviceType(Manufacturer.JUNG, "ENO", EEP("F6-02-01"), "Wireless wall switch"),
    # NodOn
    _NodOn("PIR-2-1-01", EEP("A5-07-03"), "Motion sensor"),
    _NodOn("SDO-2-1-05", EEP("D5-00-01"), "Door/window contact sensor"),
    _NodOn("SIN-2-1-01", EEP("D2-01-0F"), "Single channel relay switch"),
    _NodOn("SIN-2-2-01", EEP("D2-01-12"), "Dual channel relay switch"),
    _NodOn("SIN-2-RS-01", EEP("D2-05-00"), "Roller shutter controller"),
    _NodOn("STP-2-1-05", EEP("A5-02-05"), "Temperature sensor 0.0 - 40.0 °C"),
    # Omnio
    DeviceType(
        Manufacturer.OMNIO, "WS-CH-102", EEP("F6-02-01"), "Wireless wall switch"
    ),
    # Permundo
    DeviceType(
        Manufacturer.PERMUNDO,
        "PSC234",
        EEP("D2-01-09"),
        "Wireless switch with power monitor",
    ),
    # Trio 2 Sys
    DeviceType(
        Manufacturer.TRIO_2_SYS, "Wall Switch", EEP("F6-02-01"), "Wireless wall switch"
    ),
]
