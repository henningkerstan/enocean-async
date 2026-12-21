"""The entity IDs of every device type, compared with tests/entity_ids.json.

An integration builds the unique IDs of its entities from them (Home Assistant: device address and
entity ID), so a renamed or removed entity ID orphans the entity there. This test makes such a
change deliberate: it fails on any difference to the snapshot, and lists what was removed and what
was added.

After a deliberate change (a new profile or device type, a new entity, or a breaking rename noted
in the changelog), update the snapshot:

    UPDATE_ENTITY_IDS=1 python -m pytest tests/test_entity_ids.py
"""

import json
import os
from pathlib import Path

from fake_esp3 import FakeESP3Module, install
import pytest

from enocean_async import EURID, Gateway, SerialProtocol
from enocean_async.eep import DEVICE_TYPES
from enocean_async.semantics.signal import SIGNAL_ENTITIES

SNAPSHOT = Path(__file__).parent / "entity_ids.json"
DEVICE = EURID("01:02:03:04")


@pytest.fixture
def module(monkeypatch: pytest.MonkeyPatch) -> FakeESP3Module:
    return install(monkeypatch)


@pytest.fixture
async def gateway(module: FakeESP3Module):
    gateway = Gateway(port="/dev/null", protocol=SerialProtocol("esp3"))
    await gateway.start()
    yield gateway
    await gateway.stop()


def _entity_ids(gateway: Gateway) -> dict[str, dict[str, list[str]]]:
    """The entity IDs of a device of each type, with every entity SIGNAL telegrams can add."""
    result: dict[str, dict[str, list[str]]] = {}
    for device_type_id, device_type in sorted(DEVICE_TYPES.items()):
        gateway.add_device(DEVICE, device_type, signal_entities=SIGNAL_ENTITIES.keys())
        spec = gateway.device_spec(DEVICE)
        gateway.remove_device(DEVICE)
        assert spec is not None, device_type_id
        ids = {"entities": sorted(entity.id for entity in spec.entities)}
        if spec.gateway_entities:
            ids["gateway_entities"] = sorted(e.id for e in spec.gateway_entities)
        result[device_type_id] = ids
    return result


def _dumps(snapshot: dict[str, dict[str, list[str]]]) -> str:
    """JSON with one line per device type, so that a diff shows the device types that changed."""
    lines = [
        f"  {json.dumps(device_type_id)}: {json.dumps(kinds)}"
        for device_type_id, kinds in snapshot.items()
    ]
    return "{\n" + ",\n".join(lines) + "\n}\n"


def _flatten(snapshot: dict[str, dict[str, list[str]]]) -> set[str]:
    return {
        f"{device_type_id}: {kind} {entity_id}"
        for device_type_id, kinds in snapshot.items()
        for kind, entity_ids in kinds.items()
        for entity_id in entity_ids
    }


async def test_entity_ids_match_the_snapshot(gateway: Gateway) -> None:
    current = _entity_ids(gateway)
    if os.environ.get("UPDATE_ENTITY_IDS"):
        SNAPSHOT.write_text(_dumps(current), encoding="utf-8")
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))

    removed = sorted(_flatten(snapshot) - _flatten(current))
    added = sorted(_flatten(current) - _flatten(snapshot))
    removed_types = sorted(snapshot.keys() - current.keys())
    added_types = sorted(current.keys() - snapshot.keys())
    assert not (removed or added or removed_types or added_types), (
        "The entity IDs differ from tests/entity_ids.json.\n"
        f"Removed device types (breaking): {removed_types}\n"
        f"Removed entity IDs (breaking): {removed}\n"
        f"Added device types: {added_types}\n"
        f"Added entity IDs: {added}\n"
        "If the change is deliberate, update the snapshot: "
        "UPDATE_ENTITY_IDS=1 python -m pytest tests/test_entity_ids.py"
    )
