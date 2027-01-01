"""The slat angle of blinds, as A5-38-08 (command 7) and A5-11-03 carry it.

Both give the angle in degrees, −180° to 180°, as a sign bit and the angle in 2° steps, and leave
the blind's range to the blind. ``Observable.ANGLE`` is in percent: the config entities
``start_angle`` and ``end_angle`` give the angles at 0 % and 100 %. They are the angles of the
profiles, which say only that negative angles lie towards the fully shut position, not Home
Assistant's tilt_start_angle/tilt_end_angle (slat inclination, 0° = open).
"""

from ...semantics.entity import Entity, EntityCategory, NumberRange
from ...semantics.types import DeviceConfig

START_ANGLE = Entity(
    id="start_angle",
    config_spec=NumberRange(
        min_value=-180.0, max_value=180.0, step=2.0, unit="°", default=0.0
    ),
    category=EntityCategory.CONFIG,
)
"""Config entity: the slat angle at ``Observable.ANGLE`` 0 %, by default 0°."""

END_ANGLE = Entity(
    id="end_angle",
    config_spec=NumberRange(
        min_value=-180.0, max_value=180.0, step=2.0, unit="°", default=90.0
    ),
    category=EntityCategory.CONFIG,
)
"""Config entity: the slat angle at ``Observable.ANGLE`` 100 %, by default 90°."""


def angle_range(config: DeviceConfig) -> tuple[float, float] | None:
    """The slat angles (°) at ``Observable.ANGLE`` 0 % and 100 %, from the config entities
    ``start_angle`` and ``end_angle``; ``None`` if they are equal, so that there is no scale."""
    start = float(config.get("start_angle", 0.0))
    end = float(config.get("end_angle", 90.0))
    return None if start == end else (start, end)


def angle_percent(degrees: float, config: DeviceConfig) -> int | None:
    """Scale a slat angle in degrees linearly to whole percents, from ``start_angle`` (0 %) to
    ``end_angle`` (100 %). An angle outside that range, or equal ``start_angle`` and
    ``end_angle``, give ``None``."""
    scale = angle_range(config)
    if scale is None:
        return None
    start, end = scale
    percent = (degrees - start) * 100.0 / (end - start)
    if not 0.0 <= percent <= 100.0:
        return None
    return round(percent)
