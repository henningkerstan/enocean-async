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
- A5-12-04 and A5-12-05 (fridge sensors with weight and egg slots).

## 1. Observables and a stable API

Home Assistant's EnOcean integration turns observables into entities through a table, and offers
a profile only once it can map all of its observables. So the observables come first now, before
more profiles:

- The values of `button_event` get the names of Home Assistant's standard event types for buttons,
  which mean the same: `pressed` becomes `press_start`, `clicked` `single_press`, `double_clicked`
  `multi_press`, `held` `long_press_start` and `released` `long_press_end`. This is a breaking
  change, for 0.25.0.
- Contract tests for all of the API the integration uses, then deprecations instead of breaking
  changes, towards 1.0.

## 2. Documentation

- A generated EEP reference (fields, units, ranges, observables and entities per profile), built
  from the library's own specifications like [SUPPORTED_DEVICES.md](SUPPORTED_DEVICES.md).

## 3. Suggested device types

Propose products and profiles of the catalog for a telegram of an unknown device, so that an
application can offer them instead of asking for an ID and a profile:

- From a teach-in telegram: the products with its profile and manufacturer.
- From a rocker or contact telegram: wall switches and window contacts, the most common first.
- From any other data telegram: nothing, as dozens of profiles fit the same four bytes.

## 4. Recording and playback of real devices

Tests with what real devices send, in its real order and timing, instead of single telegrams:

- A recorder that writes the radio traffic of a real module to a file: telegrams received and
  sent, with time, status and signal strength. It replaces all addresses by made-up ones and
  leaves out keys, so that a recording can be shared.
- Playback of such a file through the gateway on a simulated clock, as a test that compares what
  the gateway reports and sends with what is expected.
- A first set of recordings: covers, wall switches, relays, dimmers and sensors, also with
  telegrams that arrive only through a repeater.

## 5. Profiles that need new observables

These need a short design decision on the new observables first, then the profiles are quick.
Each new observable also needs a mapping in Home Assistant's EnOcean integration. New profiles
follow demand: a contributor with a device, or an observable the integration already maps.

- For the D2-14-5x multisensors and others: particulate matter, noise, CO.

## 6. Larger profiles

- D2-14-30 (smoke detector with air quality).
- D2-06-01 (multisensor window handle, several message types).
- A5-11-02 (controller status).
- More A5-38-08 central commands (setpoint shift, HVAC, fan, blinds), as far as actuators use them.
- The dimming limits of D2-01 (extended command 0xF: set, query and response), with the handler
  choosing a telegram by a second command ID (ECID).
- D2-41-00 (luminaires with status, sensor and maintenance data); needs someone who owns one.

## 7. Secure telegrams (experimental)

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

**Not planned for now**: sending secure telegrams (needs actuator hardware) and ESP2 modules (their protocol does not carry secure telegrams).

## 8. Other large features

- **Telegram chaining**: messages longer than one telegram, receiving and sending.
- **Heating valves** A5-20-04 and A5-20-06, building on the command direction of A5-20-01.
- **Ventilation units and heaters** D2-50 and D2-33-00 (need chaining); needs someone who owns one.

## Documented elsewhere

- FSB61 roller shutters: position from travel time (#12), second motor speed (#13).

## Help wanted

- **Device owners**: bidirectional profiles (actuators, valves, ventilation) are hard to get right
  from the specification alone. If you own such a device and can test, say so in an issue.
- **Secure devices**: if you own a device other than a PTM 215 that sends secure telegrams, it
  could test stage 2 of the secure telegrams.
- **Real telegrams**: captures from real devices make the best test vectors. Remove or replace
  sender IDs you don't want to share, and never share keys.
