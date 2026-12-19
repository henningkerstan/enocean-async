# Security policy

## Supported versions

Security fixes go into the latest release only. While the library is at 0.x, update to the latest release to get them.

## Reporting a vulnerability

Please do not open a public issue. Report it privately through GitHub instead: [report a vulnerability](https://github.com/henningkerstan/enocean-async/security/advisories/new) (tab "Security" → "Report a vulnerability").

Describe what an attacker can do and how, ideally with the telegrams or serial data that trigger it. Use made-up device IDs, and never include keys of real devices.

## What counts

Telegrams received over the radio and data from the serial port are untrusted: anyone within radio range can send telegrams. Reports like these are welcome:

- a telegram or serial data that makes the library raise, hang or grow without bound (devices, tasks, timers, logs), or corrupts its state;
- a telegram from a sender that is not registered which the library acts upon, or a command sent to another device than intended;
- keys or other secrets that appear in log messages, `repr` or exceptions.

Not a vulnerability of the library: EnOcean telegrams without the secure mode are neither encrypted nor authenticated, so they can be read, forged and replayed by anyone within range. That is a property of the radio protocol.

Problems in Home Assistant's EnOcean integration go to [Home Assistant's security policy](https://www.home-assistant.io/security/).
