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
EEP code directly.  An entry of a product can also carry config values that
differ from the defaults of its EEP; the gateway applies them when the device
is added.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from .id import EEP
from .manufacturer import Manufacturer


class _ReadOnlyConfig(Mapping[str, Any]):
    """The config values of a catalog entry: a mapping that cannot be changed.

    The entries of the catalog are shared, so changing the config of one must not change what
    every later ``add_device()`` gets. Unlike ``types.MappingProxyType``, it can be copied and
    pickled, as a ``DeviceType`` can.
    """

    __slots__ = ("_values",)

    def __init__(self, values: Mapping[str, Any] | None = None) -> None:
        self._values = dict(values or {})

    def __getitem__(self, key: str) -> Any:
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return repr(self._values)


@dataclass(frozen=True)
class DeviceType:
    """A known physical device or generic EEP category.

    ``manufacturer=None`` marks a generic entry (any manufacturer implementing
    this EEP).  Manufacturer-specific entries narrow the selection to a single
    known product and are intended for UI/UX.

    A product whose operating modes send different EEPs has one entry per mode: the
    entry for its factory setting has ``mode=None``, each other entry names its mode.
    A product that sends a second EEP from a sender ID of its own has an entry for it
    too, named after that EEP; one whose second sender ID sends the same EEP with fewer
    entities has an entry named "second ID".
    """

    manufacturer: Manufacturer | None
    model: str
    eep: EEP
    description: str = ""
    mode: str | None = None
    """Short name of the operating mode this entry describes, e.g. the EEP the product is
    switched to, or the EEP the product sends from a second sender ID, or ``"second ID"`` for
    a second sender ID that sends the same EEP with fewer entities; ``None`` for the factory
    setting. Part of :attr:`id` when set."""
    config: Mapping[str, Any] = field(default_factory=_ReadOnlyConfig, hash=False)
    """Config values of this product that differ from the defaults of its EEP, by the ID of
    the config entity: e.g. ``{"release_timeout": 0}`` for a contact that stays closed. They
    apply when the device is added, unless ``add_device()`` is given other values. Read-only:
    the mapping given is copied."""
    absent_entities: frozenset[str] = frozenset()
    """Entities of its EEP that this product does not have: it never sends a value for them,
    or one that means nothing for it, such as the brightness 0 of a module without a light
    sensor. The gateway leaves them out of the device's spec and passes on no observation of
    them. Any iterable of entity IDs is taken and stored as a frozenset."""

    def __post_init__(self) -> None:
        # frozen dataclass: set the fields once, as copies that cannot be changed; a frozenset
        # also keeps the device type hashable if it is given a set
        object.__setattr__(self, "config", _ReadOnlyConfig(self.config))
        object.__setattr__(self, "absent_entities", frozenset(self.absent_entities))

    @property
    def id(self) -> str:
        """Stable string identifier for this device type.

        Always ``{NAMESPACE}/{CODE}`` in uppercase:

        - Generic entries use ``EEP`` as the namespace: ``"EEP/A5-02-01"``.
        - Manufacturer-specific EEP entries: ``"ELTAKO/A5-08-01"``.
        - Manufacturer-specific EEP entries with variant: ``"ELTAKO/A5-3F-7F/FSB"``.
        - Named product entries: ``"ELTAKO/FAH65S"``, ``"TRIO_2_SYS/WALL-SWITCH"``. A space or
          ``/`` in the model becomes ``-`` (``"ELTAKO/FSR61-8"`` for the FSR61/8), so that a
          ``/`` in the ID only separates its parts.
        - Named product entries in another operating mode: ``"ELTAKO/FFG7B/F6-10-00"``, the
          mode after the model.
        """
        if self.manufacturer is not None:
            model = self.model.replace(" ", "-").replace("/", "-")
            if self.mode is not None:
                model = f"{model}/{self.mode.replace(' ', '-')}"
            return f"{self.manufacturer.name}/{model}".upper()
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
_EnOcean = partial(DeviceType, Manufacturer.ENOCEAN)
_NodOn = partial(DeviceType, Manufacturer.NODON)

# The Eltako multi sensors send one EEP at a time: D2-14-41 as delivered, another one when it
# is selected by NFC with the app "EnOcean Tool" (Eltako manuals FMS55ESB, 30 055 561 - 1, and
# FMS55SB, 30 000 561 - 1). The app also offers D5-00-01, which the Eltako manuals do not
# name; EnOcean's user manual of the STM 550, to which both refer, lists it. An FMS55ESB set to
# it sends it (captured); the FMS55SB is taken to do the same. By EEP: what the library
# reports for it.
_FMS55_FACTORY_EEP = "D2-14-41"
_FMS55_EEPS = {
    "D2-14-41": "temperature, humidity, illumination, acceleration and magnet contact",
    "D2-14-40": "temperature, humidity, illumination and acceleration",
    "A5-04-01": "temperature (0 to 40 °C) and humidity",
    "A5-04-03": "temperature (-20 to 60 °C) and humidity",
    "A5-02-05": "temperature (0 to 40 °C)",
    "A5-06-02": "illumination (up to 1020 lx)",
    "A5-06-03": "illumination (up to 1000 lx)",
    "A5-14-05": "vibration and supply voltage",
    "D5-00-01": "magnet contact",
}


def _fms55(model: str, name: str) -> list[DeviceType]:
    """The entries of an Eltako multi sensor, one per EEP it can be set to."""
    return [
        _Eltako(model, EEP(eep), f"{name} (factory setting); {reports}")
        if eep == _FMS55_FACTORY_EEP
        else _Eltako(
            model, EEP(eep), f"{name}, set to {eep} by NFC: {reports}", mode=eep
        )
        for eep, reports in _FMS55_EEPS.items()
    ]


# A contact, key card or key switch can stay closed for long, and a hand can stay at a proximity
# sensor, so its button is not counted as released when the release timeout of its EEP has passed
# without a release telegram.
_STAYS_PRESSED: Mapping[str, Any] = {"release_timeout": 0}

# In A5-07-01 these products send 0x08 in data byte 0, "supply voltage not supported"
# (Eltako's telegram list for the motion sensors; telegrams captured from an FBHT55ESB and
# an F4USM61B, the latter with a voltage in data byte 3 that the bit marks as not valid).
_NO_SUPPLY_VOLTAGE = frozenset({"supply_voltage"})

# These send the codes of one rocker only, 0x70 (b0) and 0x50 (b1), as Eltako's telegram list
# gives them; the codes of the other rocker (a0, a1) never come.
_B_ROCKER_ONLY = frozenset({"a0", "a1"})

_MANUFACTURER_TYPES: list[DeviceType] = [
    # Eltako: models without colour or voltage suffix, descriptions in Eltako's wording, and
    # each device checked against Eltako's telegram list "Inhalte der Eltako-Funktelegramme",
    # its main catalogue or the device's manual and/or actual device hardware
    # --- shading actuators
    _Eltako(
        "FSB61",
        EEP("A5-3F-7F.ELTAKO.FSB"),
        "Wireless actuator without N-connection for shading elements and roller shutters",
    ),
    _Eltako(
        "FSB61NP",
        EEP("A5-3F-7F.ELTAKO.FSB"),
        "Wireless actuator for shading elements and roller shutters",
    ),
    _Eltako(
        "FSB71",
        EEP("A5-3F-7F.ELTAKO.FSB"),
        "Wireless actuator for shading elements and roller shutters, 230V",
    ),
    _Eltako(
        "FJ62",
        EEP("A5-3F-7F.ELTAKO.FSB"),
        "Wireless shading element and roller shutter actuator; 12-36V DC",
    ),
    _Eltako(
        "FJ62NP",
        EEP("A5-3F-7F.ELTAKO.FSB"),
        "Wireless shading element and roller shutter actuator, 1+1 NO contact 4A",
    ),
    # --- brightness and motion
    _Eltako(
        "FAH65S",
        EEP("A5-06-01", Manufacturer.ELTAKO),
        "Wireless outdoor brightness sensor",
    ),
    _Eltako(
        "FHD60SB",
        EEP("A5-06-01", Manufacturer.ELTAKO),
        "Wireless brightness twilight sensor indoors and outdoors with solar cells and battery, brightness; its twilight switch is sent at the same time from a second sender ID",
    ),
    _Eltako(
        "FHD60SB",
        EEP("A5-38-08.ELTAKO.TF"),
        "Wireless brightness twilight sensor indoors and outdoors with solar cells and battery, twilight switch (on when dark), sent at the same time as the brightness from a second sender ID",
        mode="A5-38-08",
    ),
    _Eltako(
        "FABH65S",
        EEP("A5-08-01", Manufacturer.ELTAKO),
        "Wireless outdoor motion/brightness sensor",
    ),
    _Eltako(
        "FB65B",
        EEP("A5-07-01"),
        "Wireless motion sensor",
        absent_entities=_NO_SUPPLY_VOLTAGE,
    ),
    _Eltako(
        "FB55EB",
        EEP("A5-07-01"),
        "Wireless motion sensor in E-Design55",
        absent_entities=_NO_SUPPLY_VOLTAGE,
    ),
    _Eltako(
        "FBHT55ESB",
        EEP("A5-08-01.ELTAKO.FBHT55ESB"),
        "Wireless motion brightness temperature sensor in E-Design55 with solar cells and battery (protocol A5-08-01 FBH, the factory setting, or A5-08-01 EnOcean)",
    ),
    _Eltako(
        "FBHT55ESB",
        EEP("A5-07-01"),
        "Wireless motion brightness temperature sensor in E-Design55 with solar cells and battery, protocol A5-07-01 TF set in its menu (motion only)",
        mode="A5-07-01",
        absent_entities=_NO_SUPPLY_VOLTAGE,
    ),
    _Eltako(
        "FABH130",
        EEP("F6-02-01.ELTAKO.FABH130"),
        "Wireless outdoor motion/brightness sensor; reports motion as set on the device (brightness threshold, follow-up time), not the brightness",
    ),
    # --- dimmers
    _Eltako(
        "FUD61NP",
        EEP("A5-38-08.ELTAKO"),
        "Wireless actuator universal dimmer switch without N",
    ),
    _Eltako(
        "FUD61NPN", EEP("A5-38-08.ELTAKO"), "Wireless actuator universal dimmer switch"
    ),
    _Eltako(
        "FUD71", EEP("A5-38-08.ELTAKO"), "Wireless actuator universal dimmer switch"
    ),
    _Eltako(
        "FUD71L/1200W",
        EEP("A5-38-08.ELTAKO"),
        "Wireless actuator universal dimmer switch",
    ),
    _Eltako(
        "FD62NP",
        EEP("A5-38-08.ELTAKO"),
        "Wireless universal dimming actuator without N terminal",
    ),
    _Eltako("FD62NPN", EEP("A5-38-08.ELTAKO"), "Wireless universal dimming actuator"),
    _Eltako(
        "FSG71",
        EEP("A5-38-08.ELTAKO"),
        "Wireless actuator dimmer switch controller; 1-10V",
    ),
    _Eltako(
        "FLD61",
        EEP("A5-38-08.ELTAKO"),
        "Wireless actuator PWM LED dimmer switch, 12-36V DC up to 4A",
    ),
    _Eltako(
        "FSUD",
        EEP("A5-38-08.ELTAKO.FSUD"),
        "Wireless actuator socket universal dimmer switch",
    ),
    # --- switching relays
    *(
        _Eltako(
            model,
            EEP("A5-38-08.ELTAKO.FSR"),
            "Wireless actuator impulse switch with integrated relay function",
        )
        for model in ("FSR61", "FSR61NP", "FSR61LN", "FSR61/8")
    ),
    *(
        _Eltako(
            model,
            EEP("A5-38-08.ELTAKO.FSR"),
            "Wireless light actuator, 1 NO contact 10A",
        )
        for model in ("FL62", "FL62NP")
    ),
    _Eltako(
        "FR62", EEP("A5-38-08.ELTAKO.FSR"), "Wireless relay actuator, 1 contact 10A"
    ),
    _Eltako(
        "FR62NP",
        EEP("A5-38-08.ELTAKO.FSR"),
        "Wireless relay actuator, 1 NO/NC contact 10A",
    ),
    _Eltako(
        "FLC61NP", EEP("A5-38-08.ELTAKO.FSR"), "Wireless actuator light controller"
    ),
    # --- climate
    _Eltako(
        "FCO2TS",
        EEP("A5-09-04"),
        "Wireless CO2 table sensor with temperature and humidity",
    ),
    _Eltako(
        "FLGTF55E",
        EEP("A5-09-0C"),
        "Wireless air quality+temperature+humidity sensor in E-Design55; temperature and humidity come from a second sender ID (A5-04-02), to be added as a second device",
        # it sends the total VOC in ppb only (data byte 0 0x0A), never in μg/m³
        absent_entities=frozenset({"tvoc_mass"}),
    ),
    _Eltako(
        "FLT58",
        EEP("A5-09-05"),
        "Wireless air quality desktop sensor + temperature and humidity; temperature and humidity come from a second sender ID (A5-04-02), to be added as a second device",
        # it sends the VOC index (VOC ID 27), never the total VOC (VOC ID 0): Eltako's
        # telegram list and a capture
        absent_entities=frozenset({"tvoc"}),
    ),
    _Eltako(
        "FFT55EB",
        EEP("A5-04-02"),
        "Wireless humidity temperature sensor in E-Design55 (factory setting)",
    ),
    _Eltako(
        "FFT55EB",
        EEP("A5-04-03"),
        "Wireless humidity temperature sensor in E-Design55, jumper on both pins (A5-04-03)",
        mode="A5-04-03",
    ),
    _Eltako(
        "FFT60SB",
        EEP("A5-04-02"),
        "Wireless humidity temperature sensor indoors and outdoors with solar cell and battery (factory setting)",
    ),
    _Eltako(
        "FFT60SB",
        EEP("A5-04-03"),
        "Wireless humidity temperature sensor indoors and outdoors with solar cell and battery, slide switch set to A5-04-03",
        mode="A5-04-03",
    ),
    _Eltako(
        "FTFB",
        EEP("A5-04-02"),
        "Wireless temperature+humidity sensor (factory setting)",
    ),
    _Eltako(
        "FTFB",
        EEP("A5-04-03"),
        "Wireless temperature+humidity sensor, jumper on both pins (A5-04-03)",
        mode="A5-04-03",
    ),
    _Eltako(
        "FTFSB",
        EEP("A5-04-02"),
        "Wireless temperature+humidity sensor with solar cell and battery (factory setting)",
    ),
    _Eltako(
        "FTFSB",
        EEP("A5-04-03"),
        "Wireless temperature+humidity sensor with solar cell and battery, set to A5-04-03 with the slide switch, or in the menu on devices from production week 14/25",
        mode="A5-04-03",
    ),
    _Eltako(
        "FTR55ESB",
        EEP("A5-10-06", Manufacturer.ELTAKO),
        "Wireless temperature controller in E-Design55 (operating mode FHK)",
    ),
    _Eltako(
        "FTR55EHB",
        EEP("A5-10-06", Manufacturer.ELTAKO),
        "Wireless temperature controller 55x55mm with hand wheel and battery in E-Design55 (operating mode FHK)",
    ),
    # Its manual (devices from production week 02/23) has a night temperature of its own, 8 to
    # 40°C, not a setback of 0 to 5 K: until it is known what data byte 3 carries, it is left out.
    _Eltako(
        "FTAF55ED",
        EEP("A5-10-06.ELTAKO.FTAF"),
        "Wireless temperature controller Air+Floor in E-Design55",
        absent_entities=frozenset({"night_setback"}),
    ),
    # Older models that the telegram list names with the same telegram; no manual tells whether
    # they confirm a contact, so they are given none.
    _Eltako(
        "FTAF55D",
        EEP("A5-10-06.ELTAKO.FTAF"),
        "Wireless temperature controller Air+Floor",
        absent_entities=frozenset({"heating"}),
    ),
    _Eltako(
        "FTAF65D",
        EEP("A5-10-06.ELTAKO.FTAF"),
        "Wireless temperature controller Air+Floor",
        absent_entities=frozenset({"heating"}),
    ),
    _Eltako(
        "FTR65HS",
        EEP("A5-10-06.ELTAKO.FTAF"),
        "Wireless temperature controller",
        absent_entities=frozenset({"heating"}),
    ),
    # it teaches in with the manufacturer ID 0x062, not Eltako's 0x00D (captured): a teach-in
    # gives it the generic A5-20-01, and one of a valve added as this product keeps the product
    _Eltako(
        "FKS-SV",
        EEP("A5-20-01"),
        "Wireless small actuator Smart Valve for radiators, without battery and wire",
    ),
    # --- windows and doors
    _Eltako(
        "FFG7B",
        EEP("A5-14-09"),
        "Wireless window handle sensor (factory setting)",
    ),
    _Eltako(
        "FFG7B",
        EEP("F6-10-00", Manufacturer.ELTAKO),
        "Wireless window handle sensor, set to window handle telegrams (F6-10-00), with or without cyclic sending: with the magnet, or with the button on devices from production week 14/25",
        mode="F6-10-00",
    ),
    _Eltako("FTK", EEP("D5-00-01"), "Wireless window/door contact with solar cell"),
    _Eltako(
        "FTKB",
        EEP("D5-00-01", Manufacturer.ELTAKO),
        "Wireless window/door contact with solar cell and battery",
    ),
    _Eltako(
        "FFKB",
        EEP("D5-00-01", Manufacturer.ELTAKO),
        "Wireless window/door contact",
    ),
    _Eltako(
        "FTKE",
        EEP("F6-10-00", Manufacturer.ELTAKO),
        "Wireless window/door contact with energy generator",
    ),
    _Eltako(
        "FFTE", EEP("F6-10-00", Manufacturer.ELTAKO), "Wireless window/door contact"
    ),
    _Eltako(
        "mTronic",
        EEP("A5-14-0A"),
        "Wireless window multisensor in the rebate with battery; its burglary alarm is reported as vibration",
    ),
    # --- pushbuttons and hand-held transmitters, rocker (F6-02-01)
    _Eltako(
        "FT55", EEP("F6-02-01"), "Wireless pushbutton 55x55mm without battery and wire"
    ),
    _Eltako(
        "FT55EL",
        EEP("F6-02-01"),
        "Wireless 2- or 4-way pushbutton Finland, without frame, elko",
    ),
    _Eltako(
        "FT55ES",
        EEP("F6-02-01"),
        "Wireless 2- or 4-way pushbutton Sweden, without frame, exxact",
    ),
    _Eltako(
        "FT55R",
        EEP("F6-02-01"),
        "Wireless 4-way pushbutton 55x55mm for Busch Jäger Reflex and Duro cover frames",
    ),
    _Eltako(
        "FT55RS",
        EEP("F6-02-01"),
        "Wireless 2- or 4-way pushbutton Sweden, without frame, jussi",
    ),
    _Eltako(
        "FMT55/2",
        EEP("F6-02-01"),
        "Wireless 2-way mini pushbutton without battery or wire, with rocker",
        absent_entities=_B_ROCKER_ONLY,
    ),
    _Eltako(
        "FMT55/4",
        EEP("F6-02-01"),
        "Wireless mini pushbutton without battery or wire, with double rocker",
    ),
    _Eltako(
        "F2T55E",
        EEP("F6-02-01"),
        "Wireless 2-way pushbutton in E-Design55 (also F2T55EOR, without frame)",
        absent_entities=_B_ROCKER_ONLY,
    ),
    _Eltako(
        "F2T55EB",
        EEP("F6-02-01"),
        "Wireless 2-way pushbutton with battery in E-Design55",
        absent_entities=_B_ROCKER_ONLY,
    ),
    _Eltako(
        "F2ZT55E",
        EEP("F6-02-01"),
        "Wireless 2-way central control pushbutton in E-Design55",
        absent_entities=_B_ROCKER_ONLY,
    ),
    _Eltako(
        "F4T55E",
        EEP("F6-02-01"),
        "Wireless 4-way pushbutton in E-Design55 (also F4T55EOR, without frame)",
    ),
    _Eltako(
        "F4T55EB",
        EEP("F6-02-01"),
        "Wireless 4-way pushbutton with battery in E-Design55",
    ),
    _Eltako(
        "F4PT55E",
        EEP("F6-02-01"),
        "Wireless 4-way profile pushbutton in E-Design55",
    ),
    _Eltako(
        "F6T55EB",
        EEP("F6-02-01"),
        "Wireless 6-way pushbutton without wire; two rockers on one sender ID, buttons a0, a1, b0 and b1; the third rocker on a second sender ID, to be added as a second device with its own entry",
    ),
    _Eltako(
        "F6T55EB",
        EEP("F6-02-01"),
        "Wireless 6-way pushbutton without wire, its second sender ID: the third rocker, buttons b0 and b1",
        mode="second ID",
        # the second sender ID sends 0x70 and 0x50 only: Eltako's telegram list and a capture
        absent_entities=frozenset({"a0", "a1"}),
    ),
    _Eltako(
        "FT4F", EEP("F6-02-01"), "Wireless flat pushbutton without battery or wire"
    ),
    _Eltako(
        "FT4B",
        EEP("F6-02-01"),
        "Wireless 2- or 4-way pushbutton 45x45mm Belgium, without frame, niko, without battery and wire",
    ),
    _Eltako(
        "FT4BI",
        EEP("F6-02-01"),
        "Wireless 2- or 4-way pushbutton 43x43mm, without frame, without battery and wire, bticino",
    ),
    _Eltako(
        "FT4BO",
        EEP("F6-02-01"),
        "Wireless 2- or 4-way pushbutton 43x43mm, without frame, without battery and wire, bticino Light Now",
    ),
    _Eltako(
        "FT4CH",
        EEP("F6-02-01"),
        "Wireless 2- or 4-way pushbutton without battery or wire, without frame, Swiss design",
    ),
    _Eltako(
        "FT4CH+2P",
        EEP("F6-02-01"),
        "Wireless 2- or 4-way pushbutton without battery or wire, without frame, Swiss design, rocker and double rocker laser engraved with arrows",
    ),
    _Eltako(
        "FTE215",
        EEP("F6-02-01"),
        "Wireless pushbutton insert EnOcean, encryptable, with mounting plate and attachment frame",
    ),
    _Eltako(
        "FTE215B",
        EEP("F6-02-01"),
        "Wireless pushbutton insert with 4-channel pushbutton module, with battery",
    ),
    _Eltako(
        "FHS2",
        EEP("F6-02-01"),
        "Wireless 2-way handheld transmitter without battery or wire, with rocker",
        absent_entities=_B_ROCKER_ONLY,
    ),
    _Eltako(
        "FHS4",
        EEP("F6-02-01"),
        "Wireless 4-way handheld transmitter without battery or wire, with double rocker",
    ),
    _Eltako(
        "FHS8",
        EEP("F6-02-01"),
        "Wireless handheld transmitter, 2 double rockers; two radio modules with a sender ID each, one per double rocker, to be added as two devices",
    ),
    _Eltako(
        "FHS8B",
        EEP("F6-02-01"),
        "Wireless handheld transmitter with battery, 2 double rockers; two radio modules with a sender ID each, one per double rocker, to be added as two devices",
    ),
    _Eltako(
        "FMH2",
        EEP("F6-02-01"),
        "Wireless 2-way mini handheld transmitter laser engraved 0+I, without battery or wire",
        absent_entities=_B_ROCKER_ONLY,
    ),
    _Eltako(
        "FMH2S",
        EEP("F6-02-01"),
        "Wireless 2-way mini handheld transmitter for key ring laser engraved 0+I, without battery or wire",
        absent_entities=_B_ROCKER_ONLY,
    ),
    _Eltako(
        "FMH4",
        EEP("F6-02-01"),
        "Wireless 4-way mini handheld transmitter, laser engraved 1+2+3+4, without battery or wire",
    ),
    _Eltako(
        "FMH4S",
        EEP("F6-02-01"),
        "Wireless mini handheld transmitter for key ring, laser engraved 1+2+3+4, without battery or wire",
    ),
    _Eltako(
        "FMH8",
        EEP("F6-02-01"),
        "Wireless 8-way mini handheld transmitter, laser engraved 1+2+3+4+5+6+7+8, without battery or wire; two radio modules with a sender ID each (buttons 1–4 and 5–8), to be added as two devices",
    ),
    _Eltako(
        "FF8",
        EEP("F6-02-01"),
        "Wireless 8-way remote control with 2 double rockers, without battery or wire; two radio modules with a sender ID each, one per double rocker, to be added as two devices; the modules are turned by 90°, so the upper rocker of each is buttons b0 and b1, the lower a0 and a1, with b0 and a0 on the left",
        # its manual: the modules are turned by 90° to the left, so the upper rocker half is the
        # right rocker of a pushbutton (0x70, 0x50); the telegram list gives the unturned codes
    ),
    # --- switches and transmitter modules that send the rocker codes (F6-02-01)
    _Eltako(
        "FS55E",
        EEP("F6-02-01"),
        "Wireless switch without battery or wire in E-Design55; top is button b0, bottom button b1, with no release telegram",
        absent_entities=_B_ROCKER_ONLY,
        # its rocker stays where it is put: one press_start per switching, never a single or long press
        config={"hold_threshold": 0, "release_timeout": 0},
    ),
    _Eltako(
        "FSM61",
        EEP("F6-02-01"),
        "Wireless 2-fold transmitter module; input A1 is button b0, input A3 button b1, opening the contact releases it",
        config=_STAYS_PRESSED,
        absent_entities=_B_ROCKER_ONLY,
    ),
    _Eltako(
        "FASM60",
        EEP("F6-02-01"),
        "Wireless outdoor transmitter module 2 channels; input A1 is button b0, input A3 button b1, opening the contact releases it",
        config=_STAYS_PRESSED,
        absent_entities=_B_ROCKER_ONLY,
    ),
    _Eltako(
        "FSMTB",
        EEP("F6-02-01"),
        "Wireless transmitter module for key switches and industrial pushbuttons, with battery; key right is button b0, key left button b1, the centre position releases it",
        config=_STAYS_PRESSED,
        absent_entities=_B_ROCKER_ONLY,
    ),
    _Eltako(
        "FZS65",
        EEP("F6-02-01"),
        "Wireless pull switch in E-Design65; pulling the handle is button a0, letting go releases it",
        # it sends 0x30 (pull) and 0x00 (let go) only: button a0
        absent_entities=frozenset({"a1", "b0", "b1"}),
    ),
    _Eltako(
        "F4USM61B",
        EEP("F6-02-01"),
        "Wireless 4-way universal transmitter module (factory setting); inputs E1 to E4 are buttons b0, b1, a0 and a1, opening a contact releases it",
        config=_STAYS_PRESSED,
    ),
    _Eltako(
        "F4USM61B",
        EEP("A5-08-01", Manufacturer.ELTAKO),
        "Wireless 4-way universal transmitter module, jumper 2 (mode 3): motion detector contacts on E1 and E3, each sent from its own sender ID and added as a device; the brightness is always 0",
        mode="A5-08-01",
        # a module without a light sensor: the brightness was 0 throughout a capture
        absent_entities=frozenset({"illumination"}),
    ),
    _Eltako(
        "F4USM61B",
        EEP("D5-00-01"),
        "Wireless 4-way universal transmitter module, jumper 3 (mode 4): window/door contacts on E1 and E3, each sent from its own sender ID and added as a device",
        mode="D5-00-01",
    ),
    _Eltako(
        "F4USM61B",
        EEP("A5-07-01"),
        "Wireless 4-way universal transmitter module, jumpers 1, 2 and 3 (mode 8): motion detector contacts on E1 and E3, each sent from its own sender ID and added as a device; motion every 60 s while a contact is closed, no telegram for the end of a motion",
        mode="A5-07-01",
        absent_entities=_NO_SUPPLY_VOLTAGE,
    ),
    # --- pushbuttons and sensors without rocker (F6-01-01)
    _Eltako("F1T55E", EEP("F6-01-01"), "Wireless 1-way pushbutton in E-Design55"),
    _Eltako(
        "F1T80", EEP("F6-01-01"), "Wireless 1-way pushbutton without battery or wire"
    ),
    _Eltako("FKD", EEP("F6-01-01"), "Wireless bell pushbutton without battery or wire"),
    _Eltako(
        "FMH1W",
        EEP("F6-01-01"),
        "Wireless mini handheld transmitter, waterproof, without battery or wire",
    ),
    _Eltako(
        "FPE-1",
        EEP("F6-01-01"),
        "Wireless position switch without battery or wire",
        config=_STAYS_PRESSED,
    ),
    _Eltako(
        "FKF65",
        EEP("F6-01-01"),
        "Key card switch in E-Design65; inserting a card presses the push button, removing it releases it",
        config=_STAYS_PRESSED,
    ),
    _Eltako(
        "FNSN55EB",
        EEP("F6-01-01"),
        "Wireless 1-way proximity sensor with NanoPower technology in E-Design55; sends like a push button when a hand approaches and is removed",
        config=_STAYS_PRESSED,
    ),
    # --- energy meters (A5-12-01)
    _Eltako(
        "FASWZ-16A",
        EEP("A5-12-01.ELTAKO.FASWZ"),
        "Wireless outdoor socket bidirectional energy meter",
    ),
    _Eltako(
        "FSS12",
        EEP("A5-12-01.ELTAKO"),
        "Wireless energy meter transmitter module",
    ),
    _Eltako(
        "FWZ12-65A",
        EEP("A5-12-01.ELTAKO"),
        "Wireless single-phase energy meter",
    ),
    # --- water
    _Eltako(
        "FSM60B",
        EEP("A5-30-03.ELTAKO.FSM60B"),
        "Transmitter module with batteries; for the water probe FWS60 (factory setting)",
    ),
    _Eltako(
        "FSM60B",
        EEP("A5-30-01.ELTAKO.FSM60B"),
        "Transmitter module with batteries; for the water probe FWS60, jumper on position 4 (reports the battery)",
        mode="A5-30-01",
    ),
    _Eltako(
        "FSM60B",
        EEP("F6-02-01.ELTAKO.FSM60B"),
        "Transmitter module with batteries; for the water probe FWS60, jumper on position 1 or 2 (pushbutton telegrams): water is sent at once, dry only with the module's next telegram; its LRN button also sends the water code",
        mode="F6-02-01",
    ),
    _Eltako(
        "FWS81",
        EEP("F6-05-01", Manufacturer.ELTAKO),
        "Wireless water sensor with swelling discs",
    ),
    # --- signal generators
    _Eltako(
        "FSSG",
        EEP("F6-02-01.ELTAKO.FSSG"),
        "Wireless socket signal generator with confirmation telegrams of its alarm readiness and relay state",
    ),
    # --- weather
    _Eltako(
        "FWS61",
        EEP("A5-13-01", Manufacturer.ELTAKO),
        "Wireless weather data transmitter module",
    ),
    # --- multi sensors
    *_fms55("FMS55ESB", "Wireless multi sensor in E-Design55"),
    *_fms55("FMS55SB", "Wireless multi sensor"),
    # EnOcean
    _EnOcean(
        "STM550",
        EEP("D2-14-41"),
        "Indoor multisensor with temperature, humidity, illumination, XYZ acceleration and window contact",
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
