"""FDRA architecture boundary: fabric export and symbolic native lowering."""

import copy
import hashlib
import json
from pathlib import Path
from typing import Mapping

from .architecture import ADGModel, FabricComposer
from .mapping import FabricError, MappingPackage
from .model import (
    ClaimSet, Deployment, NativeProgram, fabric_fingerprint, int_value, read_json,
)


class FDRADesign:
    """Single authority for one generated FDRA ADG and operations document."""

    def __init__(self, adg_path, operations_path):
        self.adg_path, adg_raw, adg = read_json(adg_path, "FDRA ADG")
        self.operations_path, operations_raw, operations = read_json(
            operations_path, "FDRA operations",
        )
        self.adg_sha256 = hashlib.sha256(adg_raw).hexdigest()
        self.operations_sha256 = hashlib.sha256(operations_raw).hexdigest()
        self._model = ADGModel(adg, operations)
        types, instances, nets, self._runtime = FabricComposer(self._model).compose()
        self._contexts = 1
        self._document = {
            "schema": "cgra-fabric/1",
            "meta": {
                "generator": "FDRA fdra_grail",
                "name": "fdra-generated-adg",
                "context_count": self._contexts,
                "data_width": self._model.width,
                "adg_sha256": self.adg_sha256,
                "operations_sha256": self.operations_sha256,
            },
            "types": types,
            "instances": instances,
            "nets": nets,
            "attrs": {"context_count": self._contexts, "data_width": self._model.width},
        }
        self.fingerprint = fabric_fingerprint(self._document)
        self._document["meta"]["fingerprint"] = self.fingerprint

    def fabric_document(self):
        return copy.deepcopy(self._document)

    def write_fabric(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self._document, indent=2, sort_keys=True) + "\n", encoding="utf-8",
        )
        return path

    def lower_mapping(self, mapping, deployment=None):
        if isinstance(mapping, MappingPackage):
            package = mapping
        elif isinstance(mapping, Mapping):
            package = MappingPackage.from_dict(dict(mapping))
        else:
            package = MappingPackage.read(mapping)
        if package.fabric != self.fingerprint:
            raise FabricError(
                f"mapping fabric {package.fabric} does not match FDRA design {self.fingerprint}"
            )
        if package.contexts != self._contexts:
            raise FabricError(
                f"mapping declares {package.contexts} contexts; FDRA design has {self._contexts}"
            )
        if package.ii != 1:
            raise FabricError("FDRA native configuration is static and requires ii=1")
        deployment = deployment if isinstance(deployment, Deployment) else Deployment(deployment or ())
        used_memory_ids = set()
        used_banks = set()
        used_iobs = set()
        claims = ClaimSet()
        host_calls = []
        iob_enable_mask = 0

        for decision in package.decisions:
            owner = self._runtime.get(decision.instance)
            if owner is None:
                raise FabricError(f"mapping decision names unknown instance {decision.instance}")
            target = owner.templates.get(decision.template)
            if target is None:
                raise FabricError(
                    f"instance {decision.instance} has no template {decision.template}"
                )
            supplied_binds = set(decision.binds)
            required_binds = set(target.expected_binds)
            allowed_binds = required_binds | set(target.optional_binds)
            if not required_binds <= supplied_binds <= allowed_binds:
                raise FabricError(
                    f"{decision.instance}.{decision.template} requires binds "
                    f"{sorted(required_binds)} and permits {sorted(target.optional_binds)}, "
                    f"got {sorted(supplied_binds)}"
                )
            native = target.native
            node_id = owner.node_id
            if target.kind == "gpe_route":
                claims.add(node_id, native["mux"], native["selection"])
                claims.add(node_id, native["rdu"], native["delay"], native["operand"])
            elif target.kind == "gpe_exec":
                claims.add(node_id, native["alu"], native["opcode"])
            elif target.kind == "gpe_immediate":
                claims.add(node_id, native["alu"], native["opcode"])
                if native["bind"] in decision.binds:
                    claims.add(node_id, native["mux"], native["selection"])
                    claims.add(node_id, native["rdu"], 0, native["operand"])
                    claims.add(node_id, native["const"], decision.binds[native["bind"]])
            elif target.kind == "gpe_acc_immediate":
                if native["bind"] in decision.binds:
                    claims.add(node_id, native["mux"], native["selection"])
                    claims.add(node_id, native["rdu"], 0, native["operand"])
                    claims.add(node_id, native["const"], decision.binds[native["bind"]])
                self._lower_accumulator(package, decision, owner, target, claims)
            elif target.kind == "gpe_acc":
                self._lower_accumulator(package, decision, owner, target, claims)
            elif target.kind == "gib_route":
                if native["mux"] is not None:
                    claims.add(node_id, native["mux"], native["selection"])
            elif target.kind == "iob_operand_route":
                claims.add(node_id, native["mux"], native["selection"])
                if native["rdu"] is not None:
                    claims.add(node_id, native["rdu"], native["delay"], native["operand"])
            elif target.kind in ("iob_bank_output", "iob_bank_input"):
                continue
            elif target.kind == "memory":
                bank = native["bank"]
                iob = native["iob"]
                if bank in used_banks or iob in used_iobs:
                    raise FabricError(
                        f"memory decision {decision.node} reuses FDRA bank {bank} or IOB {iob}"
                    )
                used_banks.add(bank)
                used_iobs.add(iob)
                iob_enable_mask |= 1 << native["iob_index"]
                self._lower_memory(
                    package, decision, target, deployment, used_memory_ids,
                    claims, host_calls,
                )
            else:
                raise FabricError(f"unsupported target template kind {target.kind}")

        unused = deployment.keys - used_memory_ids
        if unused:
            raise FabricError(f"deployment has unused memory IDs {sorted(unused)}")
        return NativeProgram(
            self.fingerprint, self.adg_sha256, claims.finish(), tuple(host_calls),
            iob_enable_mask,
        )

    @staticmethod
    def _lower_accumulator(package, decision, owner, target, claims):
        values = decision.binds
        if values["accInterval"] <= 0 or values["accCycles"] <= 0 or values["accRepeats"] <= 0:
            raise FabricError("accInterval, accCycles, and accRepeats must be positive")
        if values["accSkipFirst"] not in (0, 1):
            raise FabricError("accSkipFirst must be 0 or 1")
        native = target.native
        fields = native["fields"]
        claims.add(owner.node_id, native["alu"], native["opcode"])
        claims.add(owner.node_id, fields["InitVal"], values["accInit"])
        claims.add(owner.node_id, fields["WI"], values["accInterval"] * package.ii)
        claims.add(owner.node_id, fields["Latency"], decision.time)
        claims.add(owner.node_id, fields["Cycles"], values["accCycles"])
        claims.add(owner.node_id, fields["Repeats"], values["accRepeats"])
        claims.add(owner.node_id, fields["SkipFirst"], values["accSkipFirst"])

    def _lower_memory(
        self, package, decision, target, deployment, used_memory_ids, claims, host_calls,
    ):
        native = target.native
        values = decision.binds
        memory_id = values["memoryId"]
        size = values["memorySizeBytes"]
        if values["affineDepth"] != 1:
            raise FabricError("affineDepth marker must be 1")
        offset = values["memoryOffsetBytes"]
        start_offset = values["memoryStartOffsetBytes"]
        # The app compiler emits this phase separately as LSstart - host offset.
        if memory_id < 0 or offset < 0 or start_offset < 0 or size <= 0:
            raise FabricError(
                "memoryId/memory offsets must be nonnegative and memorySizeBytes positive"
            )
        data_bytes, remainder = divmod(self._model.width, 8)
        if remainder:
            raise FabricError("FDRA data_width must be byte-addressable")
        bank_size = int_value(
            self._model.adg.get("iob_spad_bank_size"), "ADG.iob_spad_bank_size", 1,
        )
        if bank_size % data_bytes:
            raise FabricError("IOB scratchpad bank size is not data-width aligned")
        if size > bank_size:
            raise FabricError(
                f"memorySizeBytes {size} exceeds scratchpad bank size {bank_size}"
            )

        cfg = native["cfg"]
        iob_id = native["iob"]
        if start_offset % data_bytes:
            raise FabricError("memoryStartOffsetBytes must be aligned to the ADG data width")
        for level in range(native["max_levels"]):
            if level < native["active_levels"]:
                stride = values[f"stride{level}Bytes"]
                trip = values[f"trip{level}"]
                if stride % data_bytes:
                    raise FabricError(
                        f"stride{level}Bytes must be aligned to the ADG data width"
                    )
                if trip < 0:
                    raise FabricError(f"trip{level} must be nonnegative")
            else:
                stride = 0
                trip = 0
            claims.add(iob_id, cfg[f"Stride{level}"], stride // data_bytes)
            claims.add(iob_id, cfg[f"Cycles{level}"], trip)
        relative_bank = native["bank"] - min(native["banks"])
        base_words = relative_bank * (bank_size // data_bytes) + start_offset // data_bytes
        claims.add(iob_id, cfg["BaseAddr"], base_words)
        claims.add(iob_id, cfg["II"], package.ii)
        claims.add(iob_id, cfg["Latency"], decision.time)
        operation = native["operation"]
        claims.add(iob_id, cfg["IsStore"], int(operation in ("OUTPUT", "STORE")))
        if "UseAddr" in cfg:
            claims.add(iob_id, cfg["UseAddr"], int(operation in ("LOAD", "STORE")))

        buffer = deployment.buffer(memory_id)
        used_memory_ids.add(memory_id)
        host_calls.append({
            "node": decision.node,
            "kind": "store_data" if operation in ("OUTPUT", "STORE") else "load_data",
            "buffer": buffer,
            "buffer_offset_bytes": offset,
            "spad_address_bytes": native["bank"] * bank_size,
            "size_bytes": size,
            "iob": native["iob_index"],
            "bank": native["bank"],
        })
