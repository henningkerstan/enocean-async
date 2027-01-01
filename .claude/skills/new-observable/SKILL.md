---
name: new-observable
description: Decide whether a profile field needs a new Observable and define it so that it fits Home Assistant's entity model (platform, device class, unit, state class, meaning of True, enum values). Use before adding or changing a member of Observable in enocean_async/semantics/observable.py, and when a profile field has no fitting observable.
---

Define a new observable, or decide against one, so that it maps one-to-one onto an entity of Home Assistant. The main criterion: a Home Assistant integration must be able to turn the observable into an entity without code of its own per observable, only with a table from observable to platform, device class, unit and state class.

The argument names the profile field or the quantity: $ARGUMENTS

Rules for the whole task:
- Propose first, implement after approval: a new observable is public API, and a released one cannot be renamed or change its unit or meaning without a breaking change.
- Check every Home Assistant fact against a checkout of home-assistant/core (`homeassistant/components/sensor/const.py`, `binary_sensor/const.py`, `event/__init__.py`), not from memory.
- Report only what needs a decision or could be wrong.

Steps:

1. **Look for an existing observable.**
   - Read `enocean_async/semantics/observable.py`. Reuse one only if the quantity, the unit and the meaning are the same: `angle` (slat angle of a cover, %) is not a wind direction (°); `energy_level` (reported in SIGNAL telegrams) is not a battery level of a profile.
   - Several fields of one telegram with the same quantity (the three axes of an acceleration, average and maximum wind speed, sun intensity of three directions) share one observable, with one entity per field: `pass_through_factory(observable, entity=..., value_field=...)` reads `field_values`, since `values` has no single value for a shared observable.
   - A value that only counts under a condition (sensor available, ID of a VOC) is computed (`computed_observables`), not a new observable.
   - Decide against an observable when the profile leaves the meaning to the device's manual (e.g. a 4-step energy storage status, digital inputs), or when the field only describes the telegram (LRN bit, telegram type, message ID): decode it without an observable.

2. **Choose the Home Assistant entity it becomes.** The kind of the observable follows from it:

   | Home Assistant entity | ValueKind | Notes |
   |---|---|---|
   | `sensor` with a numeric state | `SCALAR` | a measured or counted value |
   | `binary_sensor` | `BINARY` | two states |
   | `sensor` with `device_class: enum` | `ENUM` | a lasting state from a fixed set (window state, fan stage) |
   | `event` | `ENUM` | something that happens and has no lasting state (button events); the values are the `event_types` |

   A state that the device can also be told to change (switch state, dimmer output, cover position, set point) is an observable too, but the entity (`switch`, `light`, `cover`, `climate`, `number`) comes from the observable together with the device's actions; check that the observable fits that platform's state attribute (e.g. a cover position in % with 100 = open).

3. **Fit it to the device class.**
   - **Sensor:** pick the `SensorDeviceClass` whose meaning fits, and a unit from its entry in `DEVICE_CLASS_UNITS`. Prefer the unit the profile gives; convert only when Home Assistant does not accept it (mph → m/s, klx → lx). One unit per observable, for every profile that uses it. Name the state class it needs (`measurement`, `measurement_angle` for angles, `total` / `total_increasing` for meter readings and counters) in the comment, as the integration needs it and the library does not declare it.
   - No device class fits: a plain sensor with a unit (or none) is fine; say so in the proposal.
   - **Binary sensor:** pick the `BinarySensorDeviceClass`, and make True what Home Assistant calls "on" for it, as its comment in `binary_sensor/const.py` says. Examples: `battery` on = low, `moisture` on = wet, `smoke` on = smoke detected, `opening` / `window` / `door` on = open, `occupancy` on = occupied, `problem` on = problem, `lock` on = **unlocked**. Write the meaning of True in a comment next to the member (`# True = ...`).
   - **Enum and event:** the values are lowercase `[a-z0-9_]` (Home Assistant's translation keys), listed exhaustively in `possible_values`, in English, independent of the profile's texts. A profile value that fits none of them gives no value. Adding a value later is not a breaking change, but every entity of the observable then lists it (e.g. all `event` entities of `button_event` would offer `double_clicked`); weigh that.

4. **Name it.**
   - snake_case. A sensor takes the name of its device class where there is one (`wind_direction`), otherwise the name of the quantity (`night_setback`). A binary sensor takes a name that says what True means (`water_detected`, `battery_low`), not the device class (`moisture`, `battery`).
   - Never rename a released observable to follow Home Assistant (e.g. `illumination` stays, although the device class is `illuminance`).

5. **Propose** to the maintainer in a short table, and wait for the decision:

   | Observable | Kind | Unit | Home Assistant entity | Device class | State class | True / values | Profiles |
   |---|---|---|---|---|---|---|---|

   With the mapping from the profile's raw values (scale, reserved and error values, which give no value), and what was decided against and why.

6. **Implement** (after approval):
   - Add the member in the fitting section of `observable.py`, with a comment for the meaning of True, the reference point (e.g. `0 = north`) or what the enum values mean.
   - Set `observable` (and `true_values` / `false_values` for a binary one) on the fields, or list it in `computed_observables`; add the entities (entity ID = observable name, unless several fields share it). Observers are needed only in special cases, see `docs/IMPLEMENT_EEP.md` §10.
   - Tests: values at the ends of the scale, reserved and error values (no value), and for a binary observable both states and the values that mean neither.
   - Changelog: under "New features", "the new observable `name` (unit, meaning)" in the entry of the profile that brings it.
   - Commit only after the maintainer has seen the diff; the pre-commit hook regenerates `docs/SUPPORTED_DEVICES.md`.
