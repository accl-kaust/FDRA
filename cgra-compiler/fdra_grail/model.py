"""FDRA backend value types and validation primitives."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping, Optional, Tuple

from .mapping import FabricError


def object_value(value, where):
    if not isinstance(value, dict):
        raise FabricError(f"{where} must be an object")
    return value


def array_value(value, where):
    if not isinstance(value, list):
        raise FabricError(f"{where} must be an array")
    return value


def int_value(value, where, minimum=None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise FabricError(f"{where} must be an integer")
    if minimum is not None and value < minimum:
        raise FabricError(f"{where} must be >= {minimum}")
    return value


def string_value(value, where):
    if not isinstance(value, str) or not value:
        raise FabricError(f"{where} must be a nonempty string")
    return value


def read_json(path, label):
    path = Path(path)
    try:
        raw = path.read_bytes()
        value = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise FabricError(f"cannot read {label} {path}: {error}") from error
    return path, raw, object_value(value, label)


def fabric_fingerprint(document):
    structural = {key: value for key, value in document.items() if key not in ("meta", "tech")}
    canonical = json.dumps(
        structural, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class NativeFieldClaim:
    instance: int
    config_id: int
    value: int
    lane: Optional[int] = None

    def to_wire(self):
        result = {
            "instance": self.instance,
            "config_id": self.config_id,
            "value": str(self.value),
        }
        if self.lane is not None:
            result["lane"] = self.lane
        return result


@dataclass(frozen=True)
class NativeProgram:
    fabric: str
    adg_sha256: str
    claims: Tuple[NativeFieldClaim, ...]
    host_calls: Tuple[Mapping[str, Any], ...]
    iob_enable_mask: int

    def native_request(self):
        return {
            "schema": "fdra-native-fields/1",
            "fabric": self.fabric,
            "adg_sha256": self.adg_sha256,
            "claims": [claim.to_wire() for claim in self.claims],
            "host_calls": [dict(call) for call in self.host_calls],
            "iob_enable_mask": str(self.iob_enable_mask),
        }


class Deployment:
    """Target deployment buffers keyed by canonical nonnegative memoryId."""

    def __init__(self, buffers=()):
        items = buffers.items() if isinstance(buffers, Mapping) else buffers
        self._buffers = {}
        for memory_id, buffer in items:
            if isinstance(memory_id, bool) or not isinstance(memory_id, int) or memory_id < 0:
                raise FabricError("deployment memory IDs must be nonnegative integers")
            if memory_id in self._buffers:
                raise FabricError(f"duplicate deployment memoryId {memory_id}")
            if buffer is None:
                raise FabricError(f"deployment buffer for memoryId {memory_id} must not be null")
            self._buffers[memory_id] = buffer

    def buffer(self, memory_id):
        if memory_id not in self._buffers:
            raise FabricError(f"deployment has no host buffer for memoryId {memory_id}")
        return self._buffers[memory_id]

    @property
    def keys(self):
        return set(self._buffers)


@dataclass(frozen=True)
class RuntimeTemplate:
    expected_binds: frozenset
    kind: str
    native: Mapping[str, Any]
    optional_binds: frozenset = frozenset()


@dataclass(frozen=True)
class RuntimeInstance:
    node_id: Optional[int]
    templates: Mapping[str, RuntimeTemplate]


class ClaimSet:
    """Merge symbolic native field values while refusing conflicting ownership."""

    def __init__(self):
        self._values = {}
        self._modes = {}

    def add(self, instance, config_id, value, lane=None):
        key = (instance, config_id, lane)
        field = (instance, config_id)
        mode = "full" if lane is None else "lanes"
        previous_mode = self._modes.get(field)
        if previous_mode is not None and previous_mode != mode:
            raise FabricError(
                f"conflicting native field claims for ADG {instance} config {config_id}"
            )
        self._modes[field] = mode
        previous = self._values.get(key)
        if previous is not None and previous != value:
            suffix = "" if lane is None else f" lane {lane}"
            raise FabricError(
                f"conflicting native field for ADG {instance} config {config_id}{suffix}: "
                f"{previous} versus {value}"
            )
        self._values[key] = value

    def finish(self):
        def order(item):
            instance, config_id, lane = item[0]
            return instance, config_id, -1 if lane is None else lane

        return tuple(
            NativeFieldClaim(instance, config_id, value, lane)
            for (instance, config_id, lane), value in sorted(self._values.items(), key=order)
        )
