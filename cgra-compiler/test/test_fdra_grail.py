import copy
import json
import subprocess
from pathlib import Path

import pytest

from fdra_grail import Deployment, FDRADesign, FabricError, MappingPackage


def _operations():
    return {
        "Operations": [
            {"name": "ADD", "commutative": 1, "latency": 1, "accumulative": 0,
             "numOperands": 2, "numRes": 1, "OPC": 1},
            {"name": "ACC", "commutative": 0, "latency": 1, "accumulative": 1,
             "numOperands": 1, "numRes": 1, "OPC": 13},
            {"name": "INPUT", "commutative": 0, "latency": 3, "accumulative": 0,
             "numOperands": 0, "numRes": 1, "OPC": 15},
            {"name": "OUTPUT", "commutative": 0, "latency": 1, "accumulative": 0,
             "numOperands": 1, "numRes": 0, "OPC": 16},
            {"name": "LOAD", "commutative": 0, "latency": 3, "accumulative": 0,
             "numOperands": 1, "numRes": 1, "OPC": 17},
            {"name": "STORE", "commutative": 0, "latency": 1, "accumulative": 0,
             "numOperands": 2, "numRes": 0, "OPC": 18},
        ]
    }


def _gpe_module():
    return {
        "id": 1,
        "type": "GPE",
        "attributes": {
            "operations": ["ADD", "ACC"],
            "num_operands": 2,
            "num_input": 4,
            "num_output": 1,
            "data_width": 32,
            "max_delay": 3,
            "cfg_blk_index": 4,
            "affine_ctrl_reg_cfg_id": {
                "InitVal": 7, "WI": 8, "Latency": 9,
                "Cycles": 10, "Repeats": 11, "SkipFirst": 12,
            },
            "configuration": {
                "0": ["This", 124, 0], "1": ["Const", 31, 0],
                "2": ["ALU", 35, 32], "4": ["RDU", 43, 36],
                "5": ["Muxn", 46, 44], "6": ["Muxn", 49, 47],
                "7": ["InitVal", 81, 50], "8": ["WI", 93, 82],
                "9": ["Latency", 99, 94], "10": ["Cycles", 111, 100],
                "11": ["Repeats", 123, 112], "12": ["SkipFirst", 124, 124],
            },
            "sub_modules": [
                {"id": 1, "type": "Const"}, {"id": 2, "type": "ALU"},
                {"id": 4, "type": "RDU"}, {"id": 5, "type": "Muxn"},
            ],
            "instances": [
                {"id": 0, "type": "This", "module_id": 0},
                {"id": 1, "type": "Const", "module_id": 1},
                {"id": 2, "type": "ALU", "module_id": 2},
                {"id": 4, "type": "RDU", "module_id": 4},
                {"id": 5, "type": "Muxn", "module_id": 5},
                {"id": 6, "type": "Muxn", "module_id": 5},
            ],
            "connections": {
                "0": [0, "This", 0, 5, "Muxn", 0],
                "1": [0, "This", 1, 5, "Muxn", 1],
                "2": [1, "Const", 0, 5, "Muxn", 2],
                "3": [5, "Muxn", 0, 4, "RDU", 0],
                "4": [0, "This", 2, 6, "Muxn", 0],
                "5": [0, "This", 3, 6, "Muxn", 1],
                "6": [1, "Const", 0, 6, "Muxn", 2],
                "7": [6, "Muxn", 0, 4, "RDU", 1],
                "8": [4, "RDU", 0, 2, "ALU", 0],
                "9": [4, "RDU", 1, 2, "ALU", 1],
                "10": [2, "ALU", 0, 0, "This", 0],
            },
        },
    }


def _iob_module():
    return {
        "id": 2,
        "type": "IOB",
        "attributes": {
            "num_operands": 2, "num_input": 4, "num_output": 1,
            "ag_nest_levels": 3, "data_width": 32, "iob_mode": 1,
            "max_delay": 3, "cfg_blk_index": 7,
            "io_controller_cfg_id": {
                "BaseAddr": 5, "Stride0": 6, "Cycles0": 7,
                "Stride1": 8, "Cycles1": 9, "Stride2": 10,
                "Cycles2": 11, "II": 12, "Latency": 13,
                "IsStore": 14, "UseAddr": 15,
            },
            "configuration": {
                "0": ["This", 102, 0], "2": ["RDU", 100, 97],
                "3": ["Muxn", 101, 101], "4": ["Muxn", 102, 102],
                "5": ["BaseAddr", 12, 0], "6": ["Stride0", 25, 13],
                "7": ["Cycles0", 37, 26], "8": ["Stride1", 50, 38],
                "9": ["Cycles1", 62, 51], "10": ["Stride2", 75, 63],
                "11": ["Cycles2", 87, 76], "12": ["II", 88, 88],
                "13": ["Latency", 94, 89], "14": ["IsStore", 95, 95],
                "15": ["UseAddr", 96, 96],
            },
            "sub_modules": [
                {"id": 1, "type": "IOController"},
                {"id": 2, "type": "RDU"}, {"id": 3, "type": "Muxn"},
            ],
            "instances": [
                {"id": 0, "type": "This", "module_id": 0},
                {"id": 1, "type": "IOController", "module_id": 1},
                {"id": 2, "type": "RDU", "module_id": 2},
                {"id": 3, "type": "Muxn", "module_id": 3},
                {"id": 4, "type": "Muxn", "module_id": 3},
            ],
            "connections": {
                "0": [1, "IOController", 0, 0, "This", 0],
                "1": [0, "This", 0, 3, "Muxn", 0],
                "2": [0, "This", 1, 3, "Muxn", 1],
                "3": [3, "Muxn", 0, 2, "RDU", 0],
                "4": [0, "This", 2, 4, "Muxn", 0],
                "5": [0, "This", 3, 4, "Muxn", 1],
                "6": [4, "Muxn", 0, 2, "RDU", 1],
                "7": [2, "RDU", 0, 1, "IOController", 0],
                "8": [2, "RDU", 1, 1, "IOController", 1],
            },
        },
    }


def _adg():
    return {
        "connection_format": ["src_id", "src_type", "src_out_idx", "dst_id", "dst_type", "dst_in_idx"],
        "data_width": 32, "cfg_data_width": 32, "cfg_addr_width": 10,
        "cfg_blk_offset": 2, "cfg_spad_data_width": 128, "cfg_spad_size": 2048,
        "iob_spad_bank_size": 8192, "iob_mode_names": {"0": "FIFO_MODE", "1": "SRAM_MODE"},
        "iob_to_spad_banks": {"0": [0]},
        "sub_modules": [_gpe_module(), _iob_module()],
        "instances": [
            {"id": 10, "type": "GPE", "module_id": 1, "x": 2, "y": 1,
             "cfg_blk_index": 4, "max_delay": 3},
            {"id": 20, "type": "IOB", "module_id": 2, "x": 0, "y": 1,
             "cfg_blk_index": 7, "max_delay": 3, "iob_index": 0},
            {"id": 0, "type": "This"},
        ],
        "connections": {
            "0": [20, "IOB", 0, 10, "GPE", 0],
            "1": [20, "IOB", 0, 10, "GPE", 1],
        },
    }


def _write_design(tmp_path):
    adg_path = tmp_path / "cgra_adg.json"
    operations_path = tmp_path / "operations.json"
    adg_path.write_text(json.dumps(_adg()), encoding="utf-8")
    operations_path.write_text(json.dumps(_operations()), encoding="utf-8")
    return FDRADesign(adg_path, operations_path)


def _real_design():
    root = Path(__file__).parents[2]
    resources = root / "cgra-mg" / "src" / "main" / "resources"
    return FDRADesign(resources / "cgra_adg.json", resources / "operations.json")

def _mapping(design, decisions, io=()):
    committed = []
    for index, decision in enumerate(decisions):
        item = dict(decision)
        item.setdefault("node", f"dfg.{index}")
        committed.append(item)
    return {
        "schema": "cgra-mapping/1", "fabric": design.fingerprint,
        "ii": 1, "contexts": 1, "decisions": committed, "io": list(io),
        "provenance": {"generator": "Grail.emit_mapping/1", "dfg": "fixture"},
    }


def _claim_tuples(program):
    return {
        (claim.instance, claim.config_id, claim.lane, claim.value)
        for claim in program.claims
    }


def test_arithmetic_routes_lower_to_native_operation_mux_and_rdu_fields(tmp_path):
    design = _write_design(tmp_path)
    fabric = design.fabric_document()
    assert fabric["schema"] == "cgra-fabric/1"
    assert fabric["meta"]["context_count"] == 1
    assert fabric["meta"]["fingerprint"] == design.fingerprint
    assert {item["id"] for item in fabric["instances"]} >= {
        "adg.10.route", "adg.10.exec", "adg.20.route", "adg.20.fabric",
        "spad.bank0",
    }
    acc_template = next(
        item
        for fabric_type in fabric["types"].values()
        for item in fabric_type["templates"]
        if item["id"] == "exec/ACC"
    )
    assert acc_template["binds"][0] == {
        "name": "accInit", "source": "node_parameter", "parameter": "accInit",
    }
    assert acc_template["op"] == "ACC"
    assert ["out0", 0] in acc_template["ins"]
    literal_template = next(
        item
        for fabric_type in fabric["types"].values()
        for item in fabric_type["templates"]
        if item["id"] == "exec/ADD/imm1"
    )
    assert "binds" not in literal_template
    assert literal_template["immediates"] == [
        {"input": "op1", "bind": "constValue"},
    ]
    assert {
        tuple(net["pins"])
        for net in fabric["nets"]
        if set(net["pins"]) == {"adg.10.route.op0", "adg.10.exec.op0"}
    } == {("adg.10.exec.op0", "adg.10.route.op0")}
    assert any(
        set(net["pins"]) == {"adg.20.route.op0", "adg.20.fabric.op0"}
        for net in fabric["nets"]
    )

    package = _mapping(design, [
        {"instance": "adg.10.route", "template": "route/op0/in0/d2", "time": 0},
        {"instance": "adg.10.route", "template": "route/op1/in2/d0", "time": 2},
        {"instance": "adg.10.exec", "template": "exec/ADD", "time": 2},
    ])
    program = design.lower_mapping(package)

    assert _claim_tuples(program) == {
        (10, 5, None, 0), (10, 4, 0, 2),
        (10, 6, None, 0), (10, 4, 1, 0),
        (10, 2, None, 1),
    }
    assert program.host_calls == ()

    immediate = design.lower_mapping(_mapping(design, [{
        "instance": "adg.10.exec", "template": "exec/ADD/imm1", "time": 0,
        "binds": {"constValue": "-3"},
    }]))
    assert _claim_tuples(immediate) == {
        (10, 1, None, -3), (10, 2, None, 1),
        (10, 4, 1, 0), (10, 6, None, 2),
    }

    routed_immediate = design.lower_mapping(_mapping(design, [
        {"instance": "adg.10.route", "template": "route/op0/in0/d0", "time": 0},
        {"instance": "adg.10.route", "template": "route/op1/in2/d0", "time": 0},
        {"instance": "adg.10.exec", "template": "exec/ADD/imm0", "time": 0},
    ]))
    assert _claim_tuples(routed_immediate) == {
        (10, 5, None, 0), (10, 4, 0, 0),
        (10, 6, None, 0), (10, 4, 1, 0),
        (10, 2, None, 1),
    }



def test_accumulator_literal_uses_native_const_path_without_aliasing_acc_init(tmp_path):
    design = _write_design(tmp_path)
    acc_immediate = next(
        item
        for fabric_type in design.fabric_document()["types"].values()
        for item in fabric_type["templates"]
        if item["id"] == "exec/ACC/imm0"
    )
    assert acc_immediate["op"] == "ACC"
    assert acc_immediate["immediates"] == [{"input": "op0", "bind": "constValue"}]
    assert all(bind["name"] != "constValue" for bind in acc_immediate["binds"])
    program = design.lower_mapping(_mapping(design, [{
        "instance": "adg.10.exec", "template": "exec/ACC/imm0", "time": 5,
        "binds": {
            "constValue": "-1", "accInit": "15", "accInterval": "6",
            "accCycles": "16", "accRepeats": "4", "accSkipFirst": "1",
        },
    }]))
    assert _claim_tuples(program) == {
        (10, 1, None, -1), (10, 2, None, 13), (10, 4, 0, 0),
        (10, 5, None, 2), (10, 7, None, 15), (10, 8, None, 6),
        (10, 9, None, 5), (10, 10, None, 16), (10, 11, None, 4),
        (10, 12, None, 1),
    }


def test_live_instance20_uses_instance_delay_limit_with_module_layout(tmp_path):
    design = _real_design()
    fabric = design.fabric_document()
    instance = next(
        item for item in fabric["instances"] if item["id"] == "adg.20.route"
    )
    templates = fabric["types"][instance["type"]]["templates"]
    assert any(item["id"] == "route/op0/in0/d4" for item in templates)
    assert not any(item["id"].endswith("/d5") for item in templates)
    program = design.lower_mapping(_mapping(design, [{
        "instance": "adg.20.route", "template": "route/op0/in0/d4", "time": 0,
    }]))
    assert _claim_tuples(program) == {
        (20, 4, 0, 4), (20, 5, None, 1),
    }
    request_path = tmp_path / "instance20-fields.json"
    output_path = tmp_path / "instance20-program.json"
    request_path.write_text(json.dumps(program.native_request()), encoding="utf-8")
    packer = Path(__file__).parents[1] / "build" / "fdra-native-packer"
    result = subprocess.run(
        [str(packer), str(design.adg_path), str(request_path), str(output_path)],
        check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    assert result.returncode == 0, result.stderr
    native = json.loads(output_path.read_text(encoding="utf-8"))
    packet = next(item for item in native["packets"] if item["address"] == 81)
    assert packet["data"] == [0x1040]


def test_live_direct_registered_gib_passthroughs_remain_combinational():
    design = _real_design()
    fabric = design.fabric_document()

    def route(instance_id, template_id):
        instance = next(item for item in fabric["instances"] if item["id"] == instance_id)
        return next(
            item for item in fabric["types"][instance["type"]]["templates"]
            if item["id"] == template_id
        )

    assert route("adg.64", "route/in0/out1")["outs"] == [["out1", 0]]
    assert route("adg.72", "route/in1/out0")["outs"] == [["out0", 0]]
    program = design.lower_mapping(_mapping(design, [
        {"instance": "adg.64", "template": "route/in0/out1", "time": 0},
        {"instance": "adg.72", "template": "route/in1/out0", "time": 0},
    ]))
    assert program.claims == ()

def test_affine_load_preserves_words_trips_direction_sharing_and_host_transfer(tmp_path):
    design = _write_design(tmp_path)
    memory_template = next(
        item
        for fabric_type in design.fabric_document()["types"].values()
        for item in fabric_type["templates"]
        if item["id"] == "exec/LOAD/iob20/d3"
    )
    assert next(
        bind for bind in memory_template["binds"]
        if bind["name"] == "memoryStartOffsetBytes"
    ) == {
        "name": "memoryStartOffsetBytes", "source": "node_parameter",
        "parameter": "memoryStartOffsetBytes",
    }
    depth_one = next(
        item
        for fabric_type in design.fabric_document()["types"].values()
        for item in fabric_type["templates"]
        if item["id"] == "exec/LOAD/iob20/d1"
    )
    assert depth_one["binds"][0] == {
        "name": "affineDepth", "source": "node_parameter", "parameter": "affineDepth1",
    }
    assert [bind["name"] for bind in depth_one["binds"][1:]] == [
        "memoryId", "memorySizeBytes", "memoryOffsetBytes", "memoryStartOffsetBytes",
        "stride0Bytes", "trip0",
    ]
    decision = {
        "instance": "spad.bank0", "template": "exec/LOAD/iob20/d3", "time": 6,
        "binds": {
            "affineDepth": "1",
            "memoryId": "0", "memorySizeBytes": "64", "memoryOffsetBytes": "12",
            "memoryStartOffsetBytes": "8",
            "stride0Bytes": "16", "trip0": "4",
            "stride1Bytes": "-4", "trip1": "3",
            "stride2Bytes": "0", "trip2": "0",
        },
    }
    package = _mapping(design, [decision])
    deployment = Deployment({0: "buffer-A"})
    program = design.lower_mapping(package, deployment=deployment)

    assert _claim_tuples(program) == {
        (20, 5, None, 2), (20, 6, None, 4), (20, 7, None, 4),
        (20, 8, None, -1), (20, 9, None, 3), (20, 10, None, 0),
        (20, 11, None, 0), (20, 12, None, 1), (20, 13, None, 6),
        (20, 14, None, 0), (20, 15, None, 1),
    }
    assert program.iob_enable_mask == 1
    assert program.host_calls == ({
        "node": "dfg.0", "kind": "load_data", "buffer": "buffer-A",
        "buffer_offset_bytes": 12, "spad_address_bytes": 0,
        "size_bytes": 64, "iob": 0, "bank": 0,
    },)

    reused = _mapping(design, [decision, decision])
    with pytest.raises(FabricError, match="reuses FDRA bank 0 or IOB 20"):
        design.lower_mapping(reused, deployment=deployment)

    bad_depth = copy.deepcopy(decision)
    bad_depth["binds"]["affineDepth"] = "2"
    with pytest.raises(FabricError, match="affineDepth marker must be 1"):
        design.lower_mapping(_mapping(design, [bad_depth]), deployment=deployment)

@pytest.mark.parametrize(
    "benchmark,depth", [("fft", 1), ("conv2d_3x3", 2), ("fir", 2)],
)
def test_bundled_affine_shapes_select_only_their_exact_depth(tmp_path, benchmark, depth):
    source = (
        Path(__file__).parents[2] / "benchmarks" / "test4" / benchmark / "affine.json"
    )
    document = json.loads(source.read_text(encoding="utf-8"))
    shapes = {
        len(node["pattern"].split(",")) // 2
        for node in document["objects"]
        if "pattern" in node
    }
    assert shapes == {depth}
    design = _write_design(tmp_path)
    memory_template = next(
        item
        for fabric_type in design.fabric_document()["types"].values()
        for item in fabric_type["templates"]
        if item["id"] == f"exec/LOAD/iob20/d{depth}"
    )
    depth_bind = next(bind for bind in memory_template["binds"] if bind["name"] == "affineDepth")
    assert depth_bind["parameter"] == f"affineDepth{depth}"


@pytest.mark.parametrize(
    "offset,start,strides,trips,expected_words",
    [
        (0, 0, (4,), (1024,), 0),
        (0, 28, (-16, 20), (2, 1017), 7),
        (0, 0, (512, -3580, -3708), (8, 32, 32), 0),
        (16, 12, (0, 4), (2, 1017), 3),
        (0, 4, (4, 12), (30, 30), 1),
        (0, 4, (12, 4), (30, 30), 1),
        (0, 128, (4, 12), (30, 30), 32),
    ],
    ids=["fft-d1", "fir-negative-d2", "gemm-mixed-d3", "fir-output-d2",
         "ordered-d2", "reordered-d2", "conv2d-d2"],
)
def test_native_packets_match_source_start_offsets_independent_of_pattern_order(
    tmp_path, offset, start, strides, trips, expected_words,
):
    design = _write_design(tmp_path)
    binds = {
        "memoryId": "0", "memorySizeBytes": "4096",
        "memoryOffsetBytes": str(offset), "memoryStartOffsetBytes": str(start),
        "affineDepth": "1",
    }
    for level, (stride, trip) in enumerate(zip(strides, trips)):
        binds[f"stride{level}Bytes"] = str(stride)
        binds[f"trip{level}"] = str(trip)
    package = _mapping(design, [{
        "instance": "spad.bank0",
        "template": f"exec/LOAD/iob20/d{len(strides)}", "time": 0,
        "binds": binds,
    }])
    program = design.lower_mapping(package, deployment=Deployment({0: "buffer"}))
    claim_values = {
        (claim.config_id, claim.lane): claim.value for claim in program.claims
    }
    for level in range(len(strides), 3):
        assert claim_values[((6, 8, 10)[level], None)] == 0
        assert claim_values[((7, 9, 11)[level], None)] == 0
    request_path = tmp_path / "native-fields.json"
    output_path = tmp_path / "native-program.json"
    request_path.write_text(
        json.dumps(program.native_request()),
        encoding="utf-8",
    )
    packer = Path(__file__).parents[1] / "build" / "fdra-native-packer"
    result = subprocess.run(
        [str(packer), str(design.adg_path), str(request_path), str(output_path)],
        check=False, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    assert result.returncode == 0, result.stderr
    native = json.loads(output_path.read_text(encoding="utf-8"))
    packet = next(item for item in native["packets"] if item["address"] == 28)
    assert packet["data"][0] & 0x1FFF == expected_words
    transfer = next(call for call in native["host_calls"] if call["kind"] == "load_data")
    assert transfer["buffer_offset_bytes"] == offset


def test_accumulator_binds_lower_without_reconstructing_the_dfg(tmp_path):
    design = _write_design(tmp_path)
    package = _mapping(design, [{
        "instance": "adg.10.exec", "template": "exec/ACC", "time": 5,
        "binds": {
            "accInit": "15", "accInterval": "6", "accCycles": "16",
            "accRepeats": "4", "accSkipFirst": "1",
        },
    }])
    program = design.lower_mapping(package)

    assert _claim_tuples(program) == {
        (10, 2, None, 13), (10, 7, None, 15), (10, 8, None, 6),
        (10, 9, None, 5), (10, 10, None, 16), (10, 11, None, 4),
        (10, 12, None, 1),
    }

    fir = design.lower_mapping(_mapping(design, [{
        "instance": "adg.10.exec", "template": "exec/ACC", "time": 0,
        "binds": {
            "accInit": "0", "accInterval": "1", "accCycles": "2",
            "accRepeats": "1017", "accSkipFirst": "0",
        },
    }]))
    assert _claim_tuples(fir) == {
        (10, 2, None, 13), (10, 7, None, 0), (10, 8, None, 1),
        (10, 9, None, 0), (10, 10, None, 2), (10, 11, None, 1017),
        (10, 12, None, 0),
    }


def test_mapping_reader_rejects_malformed_packages_fingerprints_and_missing_binds(tmp_path):
    design = _write_design(tmp_path)
    valid = _mapping(design, [{
        "instance": "adg.10.exec", "template": "exec/ACC", "time": 0,
        "binds": {"accInit": "0", "accInterval": "1", "accCycles": "4",
                  "accRepeats": "1", "accSkipFirst": "0"},
    }])

    malformed = copy.deepcopy(valid)
    malformed["unexpected"] = True
    with pytest.raises(FabricError, match="keys must be exactly"):
        MappingPackage.from_dict(malformed)

    missing_node = copy.deepcopy(valid)
    del missing_node["decisions"][0]["node"]
    with pytest.raises(FabricError, match="unsupported or missing fields"):
        MappingPackage.from_dict(missing_node)

    wrong_fabric = copy.deepcopy(valid)
    wrong_fabric["fabric"] = "sha256:" + "0" * 64
    with pytest.raises(FabricError, match="does not match"):
        design.lower_mapping(wrong_fabric)

    missing_bind = copy.deepcopy(valid)
    del missing_bind["decisions"][0]["binds"]["accCycles"]
    with pytest.raises(FabricError, match="requires binds"):
        design.lower_mapping(missing_bind)


def test_native_field_conflicts_fail_before_packet_encoding(tmp_path):
    design = _write_design(tmp_path)
    package = _mapping(design, [
        {"instance": "adg.10.route", "template": "route/op0/in0/d1", "time": 0},
        {"instance": "adg.10.route", "template": "route/op0/in1/d2", "time": 0},
        {"instance": "adg.10.exec", "template": "exec/ADD", "time": 2},
    ])
    with pytest.raises(FabricError, match="conflicting native field"):
        design.lower_mapping(package)
