# Teach-In Handling

This document describes the teach-in and teach-out behavior of enocean-async from a user and integrator perspective.

---

## Teach-In Types

| Type | RORG | Carries EEP? | Bidirectional? | Handling |
|------|------|-------------|---------------|---------|
| UTE  | 0xD4 | Yes (RORG + FUNC + TYPE) | Yes (ACK/NAK required) | Auto-response + registration → `NewDeviceCallback` + `DeviceTaughtInCallback` |
| 4BS with profile | 0xA5, LRN=0, LT=1 | Yes (A5-FUNC-TYPE) | Yes (always sent by gateway) | Auto-registration + response → `NewDeviceCallback` + `DeviceTaughtInCallback` |
| 4BS profileless  | 0xA5, LRN=0, LT=0 | No | No | Logged, ignored → `NewDeviceCallback` only |
| 1BS  | 0xD5 | No | No | Logged, ignored → `NewDeviceCallback` only |
| RPS  | 0xF6 | No | No | Not applicable (no teach-in mechanism) |

---

## API

```python
# Fires after successful teach-in and device registration
type DeviceTaughtInCallback = Callable[[DeviceAddress, EEP], None]

gateway.add_device_taught_in_callback(lambda address, eep: ...)

await gateway.start_learning(
    timeout=30,           # session ends automatically after this many seconds
    allow_teach_out=False,# if True, teach-out requests are honored during this session
    sender=None,          # sender for UTE responses; defaults to gateway base ID
    for_device=None,      # if set, only teach-in telegrams from this device address are accepted
)

gateway.stop_learning()   # end session early
```

Both teach-in and teach-out require an active learning session.

### Relationship to `NewDeviceCallback`

- `NewDeviceCallback(eurid)` — fires on the first telegram received from any unknown EURID, before any EEP is known. Only the last `MAX_KNOWN_SENDERS` (4096) unregistered senders are remembered; one that was forgotten fires it again.
- `DeviceTaughtInCallback(address, eep)` — fires only after a successful teach-in, once the device has been registered with its EEP. This is the pairing signal.

For UTE and 4BS-with-profile, both callbacks fire for the same device: `NewDeviceCallback` first (on the teach-in telegram itself), then `DeviceTaughtInCallback` once registration is confirmed.

---

## UTE Teach-In

The gateway only processes UTE teach-in telegrams during an active learning session. Outside of learning mode, UTE messages are still forwarded to raw UTE callbacks but otherwise ignored.

```
Device presses teach button → sends UTE query (TEACH_IN)
    │
    ├─ EEP: the manufacturer's variant if supported, otherwise the generic EEP
    ├─ EEP not supported?
    │   └─ respond NOT_ACCEPTED_EEP_NOT_SUPPORTED
    │
    ├─ device already registered? (re-teach-in)
    │   ├─ reuse previously allocated sender address
    │   ├─ same EEP, or the base EEP of a registered variant → registration unchanged
    │   └─ another EEP → register again with the new EEP (name, sender, the config
    │                    values and the additional entities the new EEP also has are kept),
    │                    fire DeviceTaughtInCallback
    ├─ addressed device (VLD)?
    │   └─ no sender slot needed — BaseID+0 is shared
    └─ sender-addressed?
        └─ allocate next free sender slot (BaseID+1 … +127)
    │
    ├─ respond ACCEPTED_TEACH_IN  (carrying the chosen sender address)
    └─ once the module has sent the response:
        ├─ register device
        └─ fire DeviceTaughtInCallback
```

The device waits for the response, so the gateway registers it only once the module has sent the response; if it cannot be sent (e.g. at the module's duty cycle limit), nothing changes, as for the device. A sender slot promised in a response is not given to another device meanwhile, and a device that repeats its query before the response is out gets the same one. A teach-in that expects no response is applied at once.

---

## UTE Teach-Out

Teach-out is only possible via UTE, and only during an active learning session started with `allow_teach_out=True`. Two request types trigger the teach-out path:

- `TEACH_IN_DELETION` — the device asks to be taught out.
- `TEACH_IN_OR_DELETION_OF_TEACH_IN` — toggle: the device doesn't know whether it is taught in and asks the gateway to decide.

```
TEACH_IN_OR_DELETION_OF_TEACH_IN:
    ├─ device is registered → treat as teach-out (see below)
    └─ device is not registered → treat as teach-in (normal path above)

TEACH_IN_DELETION  (or teach-out path from toggle):
    ├─ teach-out not allowed?
    │   └─ respond NOT_ACCEPTED_GENERAL_REASON
    ├─ device not registered?
    │   └─ respond NOT_ACCEPTED_GENERAL_REASON
    └─ device registered + teach-out allowed:
        ├─ respond ACCEPTED_DELETION_OF_TEACH_IN
        └─ once the module has sent the response: deregister device
```

For the toggle case, sending `ACCEPTED_TEACH_IN` when the device is already registered would be wrong — the device would believe it had just been taught in again. The gateway NAKs instead.

### Symmetric model

Teach-out requires the same active learning session as teach-in. This is a deliberate security choice:

| | Symmetric (implemented) | Asymmetric (not implemented) |
|---|---|---|
| Security | Higher — a rogue telegram cannot teach a device out | Lower — any `TEACH_IN_DELETION` could teach a device out |
| UX | User must start a session with `allow_teach_out=True` to teach a device out | Pressing the device button always teaches it out |

---

## 4BS Teach-In

4BS teach-in is bidirectional — the gateway always sends a response. The `learn_status` field (bit 27 of DB0) guards against processing loopback: if `learn_status=RESPONSE` (1), the telegram is a response from another gateway and is discarded. All `QUERY` (0) telegrams are processed and acknowledged — devices that do not require a response simply ignore it.

```
Device sends 4BS teach-in telegram (LRN=0)
    │
    ├─ not in learning mode → discard (no response)
    ├─ learn_status == RESPONSE → discard (gateway only processes queries)
    ├─ profileless (no EEP in telegram) → log + discard (no response)
    │
    ├─ device already registered with same EEP? (re-teach-in)
    │   ├─ no sender yet (e.g. added from a configuration)? → give it one first:
    │   │   its own slot if it is sender-addressed, otherwise the learning sender
    │   └─ respond ACCEPTED / SENDER_ID_STORED, from the device's sender
    │
    ├─ device already registered with different EEP? (EEP change)
    │   ├─ check new EEP is supported
    │   │   └─ if not → log + discard (no response)
    │   ├─ update device EEP in registry
    │   └─ respond ACCEPTED / SENDER_ID_STORED
    │
    ├─ EEP not supported → log + discard (no response)
    │
    ├─ addressed device? → no sender slot needed (use BaseID+0)
    └─ sender-addressed? → allocate next free sender slot (BaseID+1…+127)
    │
    ├─ register device
    ├─ respond ACCEPTED / SENDER_ID_STORED
    └─ fire DeviceTaughtInCallback
```

Unlike UTE, the device is registered at once, also if the response cannot be sent: a sensor sends the same query as a bidirectional device and never listens, so the gateway cannot tell whether the device waits for the response.

A re-teach-in that gives a registered device its sender reports it by no callback: an application that stores the sender slot reads it from the device's config (`sender_slot`) afterwards.

The response echoes the EEP (FUNC, TYPE, manufacturer) back to the device with result bits indicating EEP support (`FourBSEEPResult`) and whether the sender ID was stored (`FourBSTeachInResult`).

---

## Sender Address Allocation

EnOcean devices fall into two categories from the gateway's sending perspective:

| Category | Examples | How device filters commands |
|---|---|---|
| **Destination-addressed** (VLD) | D2-xx | By destination address field — multiple devices share the same sender (BaseID+0) |
| **Sender-addressed** | A5-38, A5-20 | Learns the gateway's sender address at teach-in; ignores all other senders |

The gateway has 128 available sender addresses:

```
BaseID+0        →  shared sender for all addressed devices
BaseID+1…+127   →  one dedicated slot per sender-addressed device
```

The used slots are derived on demand from the live device registry, plus the slots promised in UTE responses the module has not sent yet. The lowest free offset is always assigned to a new device.

Rules:
- **New teach-in**: assign the lowest free slot.
- **Re-teach-in** of a known device: reuse the existing slot — no reallocation.
- **Device removal**: the slot is freed automatically.
- **Pool exhaustion** (> 127 sender-addressed devices): the device gets the learning sender (the base ID unless another one was chosen for the session), with a warning.

### Devices the gateway teaches itself in at

Some sender-addressed devices (e.g. Eltako actuators) are added with `add_device()`, and the gateway then teaches itself in at them with their learn telegram. Added without a sender (`sender_slot` `"auto"`), such a device has no sender slot yet: the learn telegram assigns it the lowest free slot, and the device keeps it. Until then, commands to it are sent from the default sender (BaseID+0), without assigning it, so that a device that learned BaseID+0 from an earlier version keeps working.

The learn telegram is a 4BS teach-in telegram as the EEP specification defines it (LRN bit 0), sent by the gateway: with EEP and manufacturer ID (the specification's Variation 2) for the Eltako relays, dimmers and shutters, e.g. `E0 40 0D 80` for A5-38-08 with Eltako's manufacturer ID `0x00D`, and without them (Variation 1) for the FSUD, `02 00 00 00`. The device in learn mode stores the sender of the telegram.

`Gateway.teach_in()` teaches the gateway in at the device: it sends the same learn telegram and waits for the device's answer, for a profile with `acknowledges_teach_in` (the Eltako relays and dimmers; for the shutters it is not known, so it only sends the learn telegram). Put the device into learn mode first; then:

```python
result = await gateway.teach_in(address, timeout=5.0)
# ACKNOWLEDGED, REJECTED, NO_ANSWER; SENT for a profile without an answer;
# NOT_SENT at once if the module answered the learn telegram with an error
```

| Answer of the device, from its own address | Result |
|---|---|
| 4BS acknowledgement: DB3..DB1 = the lower 24 bits of the sender it learned, DB0 = `0x08` | `ACKNOWLEDGED` |
| MSC teach-in status of Eltako: `FE 03 04 00` "ID learned" (ESP3 modules only) | `ACKNOWLEDGED` |
| MSC teach-in status of Eltako: `FE FC 01 00` "teach-in not accepted" (ESP3 modules only) | `REJECTED` |
| none within the timeout, or the gateway stopped, or the device was removed or changed its EEP | `NO_ANSWER` |

A stock Eltako FAM-USB speaking ESP2 does not pass MSC telegrams; the 4BS acknowledgement arrives with both. "ID learned" does not say which sender was learned: if the device learns another transmitter during the wait (e.g. a pushbutton pressed in learn mode), the teach-in counts as acknowledged. While a teach-in of a device waits, another one of the same device is refused.

A device remembers every sender it has learned. A device that is taught in again with its own slot still reacts to the sender it learned before, e.g. BaseID+0, and so to commands for other devices sent from it. Delete the old sender from the device: Eltako actuators do this with the rotary switch set to `CLR` and a telegram from the sender to delete (see the device's manual).

### Persistence

Sender-addressed devices must have their sender address persisted by the caller and restored on startup:

```python
gateway.add_device(
    address=EURID(stored["eurid"]),
    device_type=DEVICE_TYPES[stored["device_type_id"]],  # DeviceType.id, keeps a chosen product
    sender=BaseAddress(stored["sender"]) if stored["sender"] else None,  # None for addressed devices
)
```

Persisting the full address (not a bare offset) avoids ambiguity if the base ID ever changes. After a `SendLearnTelegram` has assigned a slot, read it from `gateway.sender_slots` (the address whose list contains the device) and persist it; otherwise the device has no slot again after a restart, and commands go to it from BaseID+0, which it has not learned.
