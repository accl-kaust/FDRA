"""Translate generated FDRA ADG/operation JSON into cgra-fabric/1."""

import copy

from .mapping import FabricError
from .model import (
    RuntimeInstance, RuntimeTemplate, array_value, int_value, object_value,
    string_value,
)


CANONICAL_OP = {
    "PASS": "MOVC", "ADD": "ADD", "SUB": "SUB", "MUL": "MUL",
    "UDIV": "DIV", "SHL": "SHL", "LSHR": "LSHR", "ASHR": "ASHR",
    "EQ": "CEQ", "NE": "CNE", "ULT": "CLT", "ULE": "CLE",
    "SEL": "SELECT", "INPUT": "INPUT", "OUTPUT": "OUTPUT",
    "LOAD": "LOAD", "STORE": "STORE",
}
MEMORY_OPS = ("INPUT", "OUTPUT", "LOAD", "STORE")


def pin(name, width):
    return {"id": name, "kind": "pin", "width": width}


def internal(name, capacity=1):
    return {"id": name, "kind": "internal", "cap": capacity}


def use(resource, amount=1):
    return {"res": resource, "n": amount, "at": 0}


def parameter_binds(names):
    return [
        {"name": name, "source": "node_parameter", "parameter": name}
        for name in names
    ]


def template(template_id, role, operation, ins, outs, allocation, **optional):
    result = {
        "id": template_id,
        "role": role,
        "op": operation,
        "ins": [[name, time] for name, time in ins],
        "outs": [[name, time] for name, time in outs],
        "am": allocation,
    }
    for name, value in optional.items():
        if value:
            result[name] = value
    return result


class ADGModel:
    """Validated structural view over the target generator's emitted ADG."""

    def __init__(self, adg, operations):
        self.adg = adg
        self.width = int_value(adg.get("data_width"), "ADG.data_width", 1)
        self.operations = self._operations(operations)
        self.modules = self._modules()
        self.nodes, self.iob_by_index = self._instances()
        self.top_connections = self.connections(adg, "ADG.connections")

    @staticmethod
    def _operations(document):
        result = {}
        for index, raw in enumerate(array_value(document.get("Operations"), "operations.Operations")):
            where = f"operations.Operations[{index}]"
            entry = object_value(raw, where)
            name = string_value(entry.get("name"), f"{where}.name").upper()
            if name in result:
                raise FabricError(f"duplicate operation {name}")
            for field in ("commutative", "latency", "accumulative", "numOperands", "numRes", "OPC"):
                int_value(entry.get(field), f"{where}.{field}", 0)
            result[name] = copy.deepcopy(entry)
        if not result:
            raise FabricError("operations.Operations must not be empty")
        return result

    def _modules(self):
        result = {}
        for index, raw in enumerate(array_value(self.adg.get("sub_modules"), "ADG.sub_modules")):
            where = f"ADG.sub_modules[{index}]"
            module = object_value(raw, where)
            module_id = int_value(module.get("id"), f"{where}.id", 0)
            kind = string_value(module.get("type"), f"{where}.type")
            if kind not in ("GPE", "GIB", "IOB"):
                raise FabricError(f"unsupported top-level ADG module type {kind}")
            if module_id in result:
                raise FabricError(f"duplicate ADG module id {module_id}")
            object_value(module.get("attributes"), f"{where}.attributes")
            result[module_id] = copy.deepcopy(module)
        return result

    def _instances(self):
        nodes = {}
        iobs = {}
        saw_boundary = False
        for index, raw in enumerate(array_value(self.adg.get("instances"), "ADG.instances")):
            where = f"ADG.instances[{index}]"
            entry = object_value(raw, where)
            node_id = int_value(entry.get("id"), f"{where}.id", 0)
            if entry.get("type") == "This":
                if saw_boundary or entry != {"id": 0, "type": "This"}:
                    raise FabricError("ADG top boundary must be the unique bare This instance 0")
                saw_boundary = True
                continue
            module_id = int_value(entry.get("module_id"), f"{where}.module_id", 0)
            if node_id in nodes:
                raise FabricError(f"duplicate ADG instance id {node_id}")
            if module_id not in self.modules:
                raise FabricError(f"ADG instance {node_id} references unknown module {module_id}")
            if entry.get("type") != self.modules[module_id]["type"]:
                raise FabricError(f"ADG instance {node_id} type conflicts with module {module_id}")
            nodes[node_id] = copy.deepcopy(entry)
            if entry["type"] == "IOB":
                iob_index = int_value(entry.get("iob_index"), f"{where}.iob_index", 0)
                if iob_index in iobs:
                    raise FabricError(f"duplicate IOB index {iob_index}")
                iobs[iob_index] = node_id
        if not saw_boundary:
            raise FabricError("ADG instances omit the required bare This boundary")
        return nodes, iobs

    @staticmethod
    def connections(container, where):
        source = object_value(container.get("connections"), where)
        try:
            items = sorted(source.items(), key=lambda item: int(item[0]))
        except ValueError as error:
            raise FabricError(f"{where} keys must be decimal IDs") from error
        result = []
        for key, raw in items:
            value = array_value(raw, f"{where}.{key}")
            if len(value) != 6:
                raise FabricError(f"{where}.{key} must have six fields")
            result.append((
                int_value(value[0], f"{where}.{key}[0]", 0),
                string_value(value[1], f"{where}.{key}[1]"),
                int_value(value[2], f"{where}.{key}[2]", 0),
                int_value(value[3], f"{where}.{key}[3]", 0),
                string_value(value[4], f"{where}.{key}[4]"),
                int_value(value[5], f"{where}.{key}[5]", 0),
            ))
        return result

    @staticmethod
    def submodule_types(attrs, where):
        result = {0: "This"}
        for index, raw in enumerate(array_value(attrs.get("instances"), f"{where}.instances")):
            entry = object_value(raw, f"{where}.instances[{index}]")
            node_id = int_value(entry.get("id"), f"{where}.instances[{index}].id", 0)
            kind = string_value(entry.get("type"), f"{where}.instances[{index}].type")
            previous = result.get(node_id)
            if previous is not None and previous != kind:
                raise FabricError(f"{where} submodule {node_id} has conflicting types")
            result[node_id] = kind
        return result

    @staticmethod
    def configuration(attrs, where):
        result = {}
        for key, raw in object_value(attrs.get("configuration"), f"{where}.configuration").items():
            try:
                config_id = int(key)
            except ValueError as error:
                raise FabricError(f"{where}.configuration key {key!r} is not decimal") from error
            value = array_value(raw, f"{where}.configuration.{key}")
            if len(value) != 3:
                raise FabricError(f"{where}.configuration.{key} must have three fields")
            name = string_value(value[0], f"{where}.configuration.{key}[0]")
            high = int_value(value[1], f"{where}.configuration.{key}[1]", 0)
            low = int_value(value[2], f"{where}.configuration.{key}[2]", 0)
            if high < low:
                raise FabricError(f"{where}.configuration.{key} has high < low")
            result[config_id] = name, high, low
        return result

    def view(self, node_id):
        instance = self.nodes[node_id]
        module = self.modules[instance["module_id"]]
        attrs = copy.deepcopy(module["attributes"])
        for field in ("cfg_blk_index", "max_delay", "track_reged", "iob_index"):
            if field in instance:
                attrs[field] = instance[field]
        where = f"ADG module {module['id']} for instance {node_id}"
        types = self.submodule_types(attrs, where)
        links = self.connections(attrs, f"{where}.connections")
        config = self.configuration(attrs, where)
        return instance, module, attrs, types, links, config

    @staticmethod
    def operand_network(attrs, types, links, where):
        external_mux = {}
        mux_operand = {}
        const_mux = {}
        for src, src_type, src_port, dst, _, dst_port in links:
            if src == 0 and src_type == "This" and types.get(dst) == "Muxn":
                external_mux[src_port] = dst, dst_port
            if types.get(src) == "Muxn" and types.get(dst) in ("RDU", "ALU", "IOController"):
                mux_operand[src] = dst_port
            if types.get(src) == "Const" and types.get(dst) == "Muxn":
                const_mux[dst] = dst_port
        result = {}
        for external, (mux, selection) in external_mux.items():
            if mux not in mux_operand:
                raise FabricError(f"{where} input {external} mux does not reach an operand")
            result[external] = mux_operand[mux], mux, selection
        count = int_value(attrs.get("num_input"), f"{where}.num_input", 0)
        if set(result) != set(range(count)):
            raise FabricError(f"{where} does not resolve every external input through a native mux")
        return result, const_mux


class FabricComposer:
    def __init__(self, model):
        self.m = model

    @staticmethod
    def delay_use(operand, delay):
        result = [use(f"mux{operand}"), use(f"rdu{operand}")]
        if delay:
            result.append(use("rdu_budget", delay))
        return result

    def gpe(self, node_id):
        instance, module, attrs, types, links, _ = self.m.view(node_id)
        where = f"GPE {node_id}"
        operands, constant_inputs = self.m.operand_network(attrs, types, links, where)
        alus = [node for node, kind in types.items() if kind == "ALU"]
        rdus = [node for node, kind in types.items() if kind == "RDU"]
        constants = [node for node, kind in types.items() if kind == "Const"]
        if len(alus) != 1 or len(rdus) != 1 or len(constants) > 1:
            raise FabricError(f"{where} requires one ALU, one RDU, and at most one Const")
        alu, rdu = alus[0], rdus[0]
        n_in = int_value(attrs.get("num_input"), f"{where}.num_input", 0)
        n_out = int_value(attrs.get("num_output"), f"{where}.num_output", 1)
        n_op = int_value(attrs.get("num_operands"), f"{where}.num_operands", 1)
        max_delay = int_value(attrs.get("max_delay", 0), f"{where}.max_delay", 0)
        route_resources = (
            [pin(f"in{i}", self.m.width) for i in range(n_in)]
            + [pin(f"op{i}", self.m.width) for i in range(n_op)]
            + [internal(f"mux{i}") for i in range(n_op)]
            + [internal(f"rdu{i}") for i in range(n_op)]
            + [internal("rdu_budget", max(1, max_delay))]
        )
        exec_resources = (
            [pin(f"op{i}", self.m.width) for i in range(n_op)]
            + [pin(f"out{i}", self.m.width) for i in range(n_out)]
            + [internal("alu"), internal("accumulator")]
        )
        route_templates, route_runtime = [], {}
        exec_templates, exec_runtime = [], {}
        for external, (operand, mux, selection) in sorted(operands.items()):
            for delay in range(max_delay + 1):
                name = f"route/op{operand}/in{external}/d{delay}"
                route_templates.append(template(
                    name, "route", "ROUTE", [(f"in{external}", 0)],
                    [(f"op{operand}", delay)], self.delay_use(operand, delay),
                ))
                route_runtime[name] = RuntimeTemplate(frozenset(), "gpe_route", {
                    "mux": mux, "selection": selection, "rdu": rdu,
                    "operand": operand, "delay": delay,
                })
        operations = [
            string_value(value, f"{where}.operations").upper()
            for value in array_value(attrs.get("operations"), f"{where}.operations")
        ]
        for native_name in operations:
            if native_name == "ACC":
                continue
            if native_name not in self.m.operations or native_name not in CANONICAL_OP:
                raise FabricError(f"{where} declares unsupported operation {native_name}")
            operation = self.m.operations[native_name]
            count = operation["numOperands"]
            if count > n_op:
                raise FabricError(f"{where} cannot route {native_name}'s operands")
            pins = [f"op{i}" for i in range(count)]
            name = f"exec/{native_name}"
            sym = [pins] if operation["commutative"] and len(pins) > 1 else []
            exec_templates.append(template(
                name, "exec", CANONICAL_OP[native_name], [(p, 0) for p in pins],
                [("out0", operation["latency"])], [use("alu")], sym=sym,
            ))
            exec_runtime[name] = RuntimeTemplate(frozenset(), "gpe_exec", {
                "alu": alu, "opcode": operation["OPC"],
            })
            if constants:
                for operand in range(count):
                    muxes = {mux for op, mux, _ in operands.values() if op == operand}
                    if len(muxes) != 1:
                        raise FabricError(f"{where} operand {operand} does not have one mux")
                    mux = next(iter(muxes))
                    if mux not in constant_inputs:
                        continue
                    bind = "constValue"
                    immediate = f"exec/{native_name}/imm{operand}"
                    exec_templates.append(template(
                        immediate, "exec", CANONICAL_OP[native_name],
                        [(p, 0) for p in pins], [("out0", operation["latency"])],
                        [use("alu")],
                        immediates=[{"input": f"op{operand}", "bind": bind}],
                    ))
                    exec_runtime[immediate] = RuntimeTemplate(
                        frozenset(), "gpe_immediate", {
                            "alu": alu, "opcode": operation["OPC"], "const": constants[0],
                            "bind": bind, "mux": mux, "selection": constant_inputs[mux],
                            "rdu": rdu, "operand": operand,
                        }, frozenset((bind,)),
                    )
        if "ACC" in operations:
            operation = self.m.operations.get("ACC")
            if operation is None:
                raise FabricError(f"{where} declares ACC absent from operations.json")
            control = object_value(
                attrs.get("affine_ctrl_reg_cfg_id"), f"{where}.affine_ctrl_reg_cfg_id",
            )
            fields = {
                field: int_value(control.get(field), f"{where}.affine_ctrl_reg_cfg_id.{field}", 0)
                for field in ("InitVal", "WI", "Latency", "Cycles", "Repeats", "SkipFirst")
            }
            binds = ("accInit", "accInterval", "accCycles", "accRepeats", "accSkipFirst")
            exec_templates.append(template(
                "exec/ACC", "exec", "ACC", [("op0", 0), ("out0", 0)],
                [("out0", operation["latency"])], [use("alu"), use("accumulator")],
                binds=parameter_binds(binds), attrs={"semantic": "fdra-accumulator"},
            ))
            exec_runtime["exec/ACC"] = RuntimeTemplate(frozenset(binds), "gpe_acc", {
                "alu": alu, "opcode": operation["OPC"], "fields": fields,
            })
            if constants:
                muxes = {mux for operand, mux, _ in operands.values() if operand == 0}
                if len(muxes) == 1:
                    mux = next(iter(muxes))
                    if mux in constant_inputs:
                        exec_templates.append(template(
                            "exec/ACC/imm0", "exec", "ACC",
                            [("op0", 0), ("out0", 0)],
                            [("out0", operation["latency"])],
                            [use("alu"), use("accumulator")],
                            binds=parameter_binds(binds),
                            immediates=[{"input": "op0", "bind": "constValue"}],
                            attrs={"semantic": "fdra-accumulator"},
                        ))
                        exec_runtime["exec/ACC/imm0"] = RuntimeTemplate(
                            frozenset(binds), "gpe_acc_immediate", {
                                "alu": alu, "opcode": operation["OPC"], "fields": fields,
                                "const": constants[0], "bind": "constValue",
                                "mux": mux, "selection": constant_inputs[mux],
                                "rdu": rdu, "operand": 0,
                            }, frozenset(("constValue",)),
                        )
        route_type = f"fdra.GPE.route.m{module['id']}.d{max_delay}"
        exec_type = f"fdra.GPE.exec.m{module['id']}"
        route_wire = {
            "resources": route_resources,
            "templates": route_templates,
            "attrs": {"class": "GPE_ROUTE", "module_id": module["id"]},
        }
        exec_wire = {
            "resources": exec_resources,
            "templates": exec_templates,
            "attrs": {"class": "GPE_EXEC", "module_id": module["id"]},
        }
        return (
            (route_type, route_wire, RuntimeInstance(node_id, route_runtime)),
            (exec_type, exec_wire, RuntimeInstance(node_id, exec_runtime)),
        )

    def gib(self, node_id):
        _, module, attrs, types, links, _ = self.m.view(node_id)
        where = f"GIB {node_id}"
        n_in = int_value(attrs.get("num_input"), f"{where}.num_input", 0)
        n_out = int_value(attrs.get("num_output"), f"{where}.num_output", 0)
        registered = {}
        for output in range(n_out):
            destinations = [
                dst for src, _, port, dst, _, _ in self.m.top_connections
                if src == node_id and port == output
            ]
            registered[output] = bool(attrs.get("track_reged", False)) and any(
                self.m.nodes.get(dst, {}).get("type") == "GIB" for dst in destinations
            )
        routes = []
        for src, src_type, src_port, dst, dst_type, dst_port in links:
            if dst != 0 or dst_type != "This":
                continue
            if src == 0 and src_type == "This":
                routes.append((src_port, dst_port, 0, None, None))
            elif types.get(src) == "Muxn":
                delay = int(registered[dst_port])
                for upstream, upstream_type, upstream_port, mux, _, selection in links:
                    if mux == src and upstream == 0 and upstream_type == "This":
                        routes.append((upstream_port, dst_port, delay, src, selection))
            else:
                raise FabricError(f"{where} output {dst_port} is not driven by This or Muxn")
        resources = (
            [pin(f"in{i}", self.m.width) for i in range(n_in)]
            + [pin(f"out{i}", self.m.width) for i in range(n_out)]
            + [internal(f"select{i}") for i in range(n_out)]
        )
        templates, runtime = [], {}
        for source, output, delay, mux, selection in sorted(routes):
            name = f"route/in{source}/out{output}"
            templates.append(template(
                name, "route", "ROUTE", [(f"in{source}", 0)],
                [(f"out{output}", delay)], [use(f"select{output}")], hop_weight=1,
            ))
            runtime[name] = RuntimeTemplate(frozenset(), "gib_route", {
                "mux": mux, "selection": selection,
            })
        if not templates:
            raise FabricError(f"{where} has no routable input/output pair")
        code = "".join("1" if registered[i] else "0" for i in range(n_out))
        type_id = f"fdra.GIB.m{module['id']}.r{code}"
        wire = {"resources": resources, "templates": templates,
                "attrs": {"class": "GIB", "module_id": module["id"]}}
        return type_id, wire, RuntimeInstance(node_id, runtime)

    def iob(self, node_id, banks):
        instance, module, attrs, types, links, _ = self.m.view(node_id)
        where = f"IOB {node_id}"
        operands, _ = self.m.operand_network(attrs, types, links, where)
        rdus = [node for node, kind in types.items() if kind == "RDU"]
        if len(rdus) > 1:
            raise FabricError(f"{where} has multiple RDUs")
        rdu = rdus[0] if rdus else None
        n_in = int_value(attrs.get("num_input"), f"{where}.num_input", 0)
        n_out = int_value(attrs.get("num_output"), f"{where}.num_output", 1)
        n_op = int_value(attrs.get("num_operands"), f"{where}.num_operands", 1)
        max_delay = int_value(attrs.get("max_delay", 0), f"{where}.max_delay", 0)
        route_resources = (
            [pin(f"in{i}", self.m.width) for i in range(n_in)]
            + [pin(f"op{i}", self.m.width) for i in range(n_op)]
            + [internal(f"mux{i}") for i in range(n_op)]
            + [internal(f"rdu{i}") for i in range(n_op)]
            + [internal("rdu_budget", max(1, max_delay))]
        )
        fabric_resources = (
            [pin(f"op{i}", self.m.width) for i in range(n_op)]
            + [pin(f"out{i}", self.m.width) for i in range(n_out)]
            + [pin(f"bank_in{bank}", self.m.width) for bank in banks]
            + [pin(f"bank_out{bank}_op{operand}", self.m.width)
               for bank in banks for operand in range(n_op)]
            + [internal(f"banklink{i}") for i in range(n_op)]
            + [internal("bankout")]
        )
        route_templates, route_runtime = [], {}
        fabric_templates, fabric_runtime = [], {}
        for external, (operand, mux, selection) in sorted(operands.items()):
            delays = range(max_delay + 1) if rdu is not None else range(1)
            for delay in delays:
                name = f"route/op{operand}/in{external}/d{delay}"
                route_templates.append(template(
                    name, "route", "ROUTE", [(f"in{external}", 0)],
                    [(f"op{operand}", delay)], self.delay_use(operand, delay),
                ))
                route_runtime[name] = RuntimeTemplate(frozenset(), "iob_operand_route", {
                    "mux": mux, "selection": selection, "rdu": rdu,
                    "operand": operand, "delay": delay,
                })
        for bank in banks:
            name = f"route/bank{bank}/out0"
            fabric_templates.append(template(
                name, "route", "ROUTE", [(f"bank_in{bank}", 0)],
                [("out0", 0)], [use("bankout")],
            ))
            fabric_runtime[name] = RuntimeTemplate(frozenset(), "iob_bank_output", {})
            for operand in range(n_op):
                name = f"route/op{operand}/bank{bank}"
                fabric_templates.append(template(
                    name, "route", "ROUTE", [(f"op{operand}", 0)],
                    [(f"bank_out{bank}_op{operand}", 0)], [use(f"banklink{operand}")],
                ))
                fabric_runtime[name] = RuntimeTemplate(frozenset(), "iob_bank_input", {})
        route_type = f"fdra.IOB.route.m{module['id']}.d{max_delay}"
        fabric_type = f"fdra.IOB.fabric.i{node_id}"
        route_wire = {
            "resources": route_resources,
            "templates": route_templates,
            "attrs": {"class": "IOB_ROUTE", "module_id": module["id"]},
        }
        fabric_wire = {
            "resources": fabric_resources,
            "templates": fabric_templates,
            "attrs": {
                "class": "IOB_FABRIC", "module_id": module["id"],
                "iob_index": instance["iob_index"],
            },
        }
        return (
            (route_type, route_wire, RuntimeInstance(node_id, route_runtime)),
            (fabric_type, fabric_wire, RuntimeInstance(node_id, fabric_runtime)),
        )

    @staticmethod
    def memory_names(levels):
        names = [
            "memoryId", "memorySizeBytes", "memoryOffsetBytes", "memoryStartOffsetBytes",
        ]
        for level in range(levels):
            names.extend((f"stride{level}Bytes", f"trip{level}"))
        return tuple(names)

    def banks(self, iob_banks):
        inverse = {}
        for iob, banks in iob_banks.items():
            for bank in banks:
                inverse.setdefault(bank, []).append(iob)
        result = []
        modes = object_value(self.m.adg.get("iob_mode_names"), "ADG.iob_mode_names")
        for bank, iobs in sorted(inverse.items()):
            iobs.sort()
            resources, templates, runtime = [internal("bank")], [], {}
            for iob in iobs:
                instance, _, attrs, _, _, _ = self.m.view(iob)
                levels = int_value(attrs.get("ag_nest_levels"), f"IOB {iob}.ag_nest_levels", 1)
                cfg_source = object_value(
                    attrs.get("io_controller_cfg_id"), f"IOB {iob}.io_controller_cfg_id",
                )
                required_cfg = {"BaseAddr", "II", "Latency", "IsStore"}
                for level in range(levels):
                    required_cfg.update((f"Stride{level}", f"Cycles{level}"))
                if set(cfg_source) not in (required_cfg, required_cfg | {"UseAddr"}):
                    raise FabricError(
                        f"IOB {iob}.io_controller_cfg_id has unsupported or missing fields"
                    )
                cfg = {
                    name: int_value(value, f"IOB {iob}.io_controller_cfg_id.{name}", 0)
                    for name, value in cfg_source.items()
                }
                mode = int_value(attrs.get("iob_mode"), f"IOB {iob}.iob_mode", 0)
                mode_name = string_value(modes.get(str(mode)), f"ADG.iob_mode_names.{mode}")
                if mode_name == "FIFO_MODE":
                    allowed = ("INPUT", "OUTPUT")
                elif mode_name == "SRAM_MODE":
                    allowed = MEMORY_OPS
                else:
                    raise FabricError(f"unsupported IOB mode {mode_name}")
                n_op = int_value(attrs.get("num_operands"), f"IOB {iob}.num_operands", 1)
                resources.extend(pin(f"from_iob{iob}_op{operand}", self.m.width)
                                 for operand in range(n_op))
                resources.append(pin(f"to_iob{iob}", self.m.width))
                for operation_name in allowed:
                    operation = self.m.operations.get(operation_name)
                    if operation is None:
                        raise FabricError(f"operations.json omits required {operation_name}")
                    count = operation["numOperands"]
                    if count > n_op:
                        raise FabricError(f"IOB {iob} lacks operands for {operation_name}")
                    ins = [(f"from_iob{iob}_op{operand}", 0) for operand in range(count)]
                    outs = [] if operation["numRes"] == 0 else [
                        (f"to_iob{iob}", operation["latency"])
                    ]
                    for depth in range(1, levels + 1):
                        names = self.memory_names(depth)
                        binds = [
                            {
                                "name": "affineDepth", "source": "node_parameter",
                                "parameter": f"affineDepth{depth}",
                            },
                            *parameter_binds(names),
                        ]
                        name = f"exec/{operation_name}/iob{iob}/d{depth}"
                        templates.append(template(
                            name, "exec", CANONICAL_OP[operation_name], ins, outs, [use("bank")],
                            binds=binds,
                            attrs={
                                "semantic": "fdra-affine-memory",
                                "iob": iob, "active_depth": depth,
                            },
                        ))
                        runtime[name] = RuntimeTemplate(
                            frozenset(("affineDepth", *names)), "memory", {
                                "operation": operation_name, "iob": iob,
                                "iob_index": instance["iob_index"], "bank": bank,
                                "banks": tuple(iob_banks[iob]), "active_levels": depth,
                                "max_levels": levels, "cfg": cfg,
                            },
                        )
            type_id = "fdra.SPADBank." + ".".join(str(iob) for iob in iobs)
            result.append((
                bank, type_id,
                {"resources": resources, "templates": templates,
                 "attrs": {"class": "SPAD_BANK", "connected_iobs": iobs}},
                RuntimeInstance(None, runtime), iobs,
            ))
        return result

    def compose(self):
        raw_banks = object_value(self.m.adg.get("iob_to_spad_banks"), "ADG.iob_to_spad_banks")
        iob_banks = {}
        for index_text, raw in raw_banks.items():
            try:
                index = int(index_text)
            except ValueError as error:
                raise FabricError(f"IOB index {index_text!r} is not decimal") from error
            if index not in self.m.iob_by_index:
                raise FabricError(f"iob_to_spad_banks names absent IOB index {index}")
            banks = tuple(int_value(value, f"iob_to_spad_banks.{index}", 0)
                          for value in array_value(raw, f"iob_to_spad_banks.{index}"))
            if not banks or len(set(banks)) != len(banks):
                raise FabricError(f"iob_to_spad_banks.{index} must contain unique banks")
            iob_banks[self.m.iob_by_index[index]] = banks
        for node_id, instance in self.m.nodes.items():
            if instance["type"] == "IOB" and node_id not in iob_banks:
                raise FabricError(f"IOB {node_id} has no scratchpad-bank declaration")

        types, instances, runtime, nets = {}, [], {}, {}
        for node_id, instance in sorted(self.m.nodes.items()):
            attributes = {
                "node_id": node_id,
                "module_id": instance["module_id"],
                "x": instance.get("x", 0),
                "y": instance.get("y", 0),
            }
            if instance["type"] == "GPE":
                route, execute = self.gpe(node_id)
                for suffix, surface, fabric_class in (
                    ("route", route, "GPE_ROUTE"),
                    ("exec", execute, "GPE_EXEC"),
                ):
                    type_id, wire, owner = surface
                    if type_id in types and types[type_id] != wire:
                        raise FabricError(
                            f"type id {type_id} does not uniquely identify its structure"
                        )
                    types[type_id] = wire
                    instance_id = f"adg.{node_id}.{suffix}"
                    instances.append({
                        "id": instance_id,
                        "type": type_id,
                        "attrs": dict(attributes, **{"class": fabric_class}),
                    })
                    runtime[instance_id] = owner
                _, _, attrs, _, _, _ = self.m.view(node_id)
                for operand in range(attrs["num_operands"]):
                    pins = sorted((
                        f"adg.{node_id}.route.op{operand}",
                        f"adg.{node_id}.exec.op{operand}",
                    ))
                    nets.setdefault(tuple(pins), {"w": self.m.width, "pins": pins})
                continue
            if instance["type"] == "IOB":
                route, fabric = self.iob(node_id, iob_banks[node_id])
                for suffix, surface, fabric_class in (
                    ("route", route, "IOB_ROUTE"),
                    ("fabric", fabric, "IOB_FABRIC"),
                ):
                    type_id, wire, owner = surface
                    if type_id in types and types[type_id] != wire:
                        raise FabricError(
                            f"type id {type_id} does not uniquely identify its structure"
                        )
                    types[type_id] = wire
                    instance_id = f"adg.{node_id}.{suffix}"
                    instances.append({
                        "id": instance_id,
                        "type": type_id,
                        "attrs": dict(attributes, **{"class": fabric_class}),
                    })
                    runtime[instance_id] = owner
                _, _, attrs, _, _, _ = self.m.view(node_id)
                for operand in range(attrs["num_operands"]):
                    pins = sorted((
                        f"adg.{node_id}.route.op{operand}",
                        f"adg.{node_id}.fabric.op{operand}",
                    ))
                    nets.setdefault(tuple(pins), {"w": self.m.width, "pins": pins})
                continue
            type_id, wire, owner = self.gib(node_id)
            if type_id in types and types[type_id] != wire:
                raise FabricError(f"type id {type_id} does not uniquely identify its structure")
            types[type_id] = wire
            instance_id = f"adg.{node_id}"
            instances.append({
                "id": instance_id,
                "type": type_id,
                "attrs": dict(attributes, **{"class": instance["type"]}),
            })
            runtime[instance_id] = owner
        top_nets = {}
        for src, src_type, src_port, dst, dst_type, dst_port in self.m.top_connections:
            if src not in self.m.nodes or dst not in self.m.nodes:
                raise FabricError(f"top-level connection names unknown ADG node {src}->{dst}")
            if self.m.nodes[src]["type"] != src_type or self.m.nodes[dst]["type"] != dst_type:
                raise FabricError(f"top-level connection {src}->{dst} type mismatch")
            if src_type == "GPE":
                source_surface = f"adg.{src}.exec"
            elif src_type == "IOB":
                source_surface = f"adg.{src}.fabric"
            else:
                source_surface = f"adg.{src}"
            target_surface = (
                f"adg.{dst}.route" if dst_type in ("GPE", "IOB") else f"adg.{dst}"
            )
            source_pin = f"{source_surface}.out{src_port}"
            top_nets.setdefault(source_pin, [source_pin]).append(
                f"{target_surface}.in{dst_port}"
            )
        for pins in top_nets.values():
            nets.setdefault(tuple(pins), {"w": self.m.width, "pins": pins})
        for bank, type_id, wire, owner, iobs in self.banks(iob_banks):
            if type_id in types and types[type_id] != wire:
                raise FabricError(f"bank type id {type_id} is not structural")
            types[type_id] = wire
            instance_id = f"spad.bank{bank}"
            instances.append({"id": instance_id, "type": type_id,
                              "attrs": {"class": "SPAD_BANK", "bank": bank}})
            runtime[instance_id] = owner
            for iob in iobs:
                pins = [
                    f"{instance_id}.to_iob{iob}", f"adg.{iob}.fabric.bank_in{bank}",
                ]
                nets.setdefault(tuple(pins), {"w": self.m.width, "pins": pins})
                _, _, attrs, _, _, _ = self.m.view(iob)
                for operand in range(attrs["num_operands"]):
                    pins = [
                        f"adg.{iob}.fabric.bank_out{bank}_op{operand}",
                        f"{instance_id}.from_iob{iob}_op{operand}",
                    ]
                    nets.setdefault(tuple(pins), {"w": self.m.width, "pins": pins})
        return dict(sorted(types.items())), sorted(instances, key=lambda item: item["id"]), \
            sorted(nets.values(), key=lambda item: tuple(item["pins"])), runtime
