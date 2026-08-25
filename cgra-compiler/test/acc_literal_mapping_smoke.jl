using Grail

length(ARGS) == 3 || error(
    "usage: acc_literal_mapping_smoke.jl <fabric.json> <testaffine.json> <mapping.json>"
)

dfg = Grail.import_fdra_dfg(ARGS[2])
literal = Grail.get_node(dfg, :CONST34)
Grail.literal_integer(Grail.literal(literal)) == -1 || error("CONST34 is not -1")
edge = only(
    edge for edge in Grail.edges(dfg) if
    edge.src_node === :CONST34 && edge.dst_node === :ACC31
)
edge.dst_port === :lhs || error("CONST34 does not feed ACC31's native operand")

result = map_cgra(
    Mapper(
        :anneal;
        name="fdra-complete-testaffine",
        schedule=:asap,
        swap_factor=50,
        restarts=10,
    ),
    load_fabric(ARGS[1]),
    dfg,
    1;
    ii_range=1:1,
)
result.status === :success || error("complete testaffine mapping failed: $(result.status)")
package = emit_mapping(result.mapping::Mapping)
mapped_nodes = Set(decision.node for decision in package.decisions)
for node in Grail.node_ids(dfg)
    node in (:CONST34, :CONST54) && continue
    node in mapped_nodes || error("complete mapping omitted $node")
end
decision = only(
    decision for decision in package.decisions if
    decision.node === :ACC31 && decision.template == "exec/ACC/imm0"
)
decision.binds[:constValue] == -1 || error("CONST34 literal changed during mapping")
decision.binds[:accInit] == 15 || error("ACC initialization was aliased to the literal")
decision.binds[:accCycles] == 16 || error("ACC cycle count changed during mapping")
decision.binds[:accInterval] == 6 || error("ACC interval changed during mapping")
decision.binds[:accRepeats] == 4 || error("ACC repeat count changed during mapping")
decision.binds[:accSkipFirst] == 1 || error("ACC first-sample policy changed during mapping")
write_mapping(package, ARGS[3])
