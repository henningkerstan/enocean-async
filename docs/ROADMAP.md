# Roadmap

This is what I plan to work on, roughly in order. It is a plan, not a promise: the order changes
when a contributor with a device turns up or a bug needs fixing first.

Want to pick something up? Comment on the matching issue or open one first, so that two people
don't work on the same thing. For new profiles, follow [IMPLEMENT_EEP.md](IMPLEMENT_EEP.md); for
everything else, see [CONTRIBUTING.md](../CONTRIBUTING.md).

## Scope

The library talks to EnOcean radio devices through ESP3 and ESP2 modules (USB sticks, or network
modules through `serialx`). Out of scope:

- The Eltako Series 14 RS485 bus and programming FAM14 memory.
- ERP2 profiles (F6-02-04, F6-04-02, F6-10-01).
- D1 (manufacturer-specific) profiles, unless someone brings a concrete device.
- A5-13-03 to A5-13-06 (date, time, sun position and location from weather stations).

## 1. Toward a stable API (1.0)

- **Gateway tests**: test the error, reconnect, teach-in and sending paths of the gateway through
  the public API. Mostly done.
- **Contract tests** for the API that Home Assistant's EnOcean integration uses (`Gateway`
  methods, `DeviceSpec`, `Observation`, entity types, observable names), so that changes to it
  are deliberate.
- **Deprecations instead of breaking changes** from then on, then 1.0.

## 2. Documentation

- Network modules: document the URLs the gateway accepts (`socket://host:port`, `rfc2217://`,
  `esphome://`).
- State the scope (above) in the README.
- A generated EEP reference (fields, units, ranges, observables and entities per profile), built
  from the library's own specifications like [SUPPORTED_DEVICES.md](SUPPORTED_DEVICES.md).
- A `SECURITY.md` that says how to report a vulnerability.

## 3. Profiles that need no new observables

Sensors whose values map to observables the library already has. Each needs checking field by
field against the EEP and tests; they go in batches by family.

| Family | Profiles |
|---|---|
| Temperature and humidity, CO2 | A5-04-04, A5-09-08, A5-09-09 |
| Occupancy | A5-07-02 |
| Metering | A5-12-04, A5-12-05 |
| Weather | A5-13-07 (wind), A5-13-08 (rain) |
| Contacts and windows | A5-14-01, A5-14-02, A5-14-03, A5-14-04, A5-14-06 |
| Digital inputs | A5-30-02, A5-30-05, A5-30-06 |
| Multisensors, leak | D2-14-00, D2-14-24, D2-14-53, D2-14-54 |
| Switches and buttons | F6-02-03, F6-03-01, F6-03-02 (four rockers), D2-03-0A (single push button) |

## 4. Profiles that need new observables

These need a short design decision on the new observables first, then the profiles are quick.
Each new observable also needs a mapping in Home Assistant's EnOcean integration.

- Observables `smoke`, `key_card` (or a more general one) and `lock_state`.
- F6-05-02 (smoke detector) and F6-04-01 (key card switch).
- A5-14-07 and A5-14-08 (door contact with lock state, with vibration).
- Later, for the D2-14-5x multisensors and others: pressure, particulate matter, noise, CO.

## 5. Larger profiles

- D2-14-30 (smoke detector with air quality).
- D2-06-01 (multisensor window handle, several message types).
- A5-11-02 and A5-11-03 (controller status, blind status).
- More A5-38-08 central commands (setpoint shift, HVAC, fan, blinds), as far as actuators use them.
- D2-41-00 (luminaires with status, sensor and maintenance data); needs someone who owns one.

## 6. Secure telegrams (experimental)

Receive, decrypt and authenticate secure telegrams in software, as an opt-in feature. Devices
without a key behave exactly as today. The detailed plan is in
[SECURE_TELEGRAMS.md](https://github.com/henningkerstan/enocean-async/blob/feature/secure-telegrams/docs/plans/SECURE_TELEGRAMS.md)
on the branch `feature/secure-telegrams`.

**Stage 1: what a PTM 215 switch needs**, tested on real hardware:

- VAES encryption with CMAC authentication, and the rolling code (RLC), both transmitted and not
  transmitted, including replay protection.
- Secure data telegrams (`SEC`, 0x30) and the security teach-in (`SEC_TI`, 0x35) during a learning
  session; alternatively adding a switch with the key from its label.
- The secure rocker profile D2-03-00.

Progress: the security core (security level format, VAES, CMAC, rolling code tracking) is done
and tested on the branch. Next: the secure telegram types in the receive path, then decryption in
the gateway, then the security teach-in.

**Stage 2: parts no available device uses**, tested against the specification's examples only:

- CCM encryption.
- Secure telegrams with an encrypted R-ORG (`SEC_R`, 0x31) and chained secure telegrams
  (`SEC_CDM`, 0x33).
- Keys sent encrypted with a pre-shared key during the security teach-in.
- Secure UTE and 4BS teach-in of devices other than switches.

**Not planned for now**: sending secure telegrams (needs actuator hardware), decryption inside the
module, and ESP2 modules (their protocol does not carry secure telegrams).

## 7. Other large features

- **Telegram chaining**: messages longer than one telegram, receiving and sending.
- **Heating valves** A5-20-04 and A5-20-06, after the command direction of A5-20-01 (#39).
- **Ventilation units and heaters** D2-50 and D2-33-00 (need chaining); needs someone who owns one.

## In progress elsewhere

- Command direction of A5-20-01, valve actuators (#39).
- SIGNAL telegrams: energy level, backup battery and harvester (#46).
- FSB61 roller shutters: position from travel time (#12), second motor speed (#13).

## Help wanted

- **Device owners**: bidirectional profiles (actuators, valves, ventilation) are hard to get right
  from the specification alone. If you own such a device and can test, say so in an issue.
- **Secure devices**: if you own a device other than a PTM 215 that sends secure telegrams, it
  could test stage 2 of the secure telegrams.
- **Real telegrams**: captures from real devices make the best test vectors. Remove or replace
  sender IDs you don't want to share, and never share keys.
