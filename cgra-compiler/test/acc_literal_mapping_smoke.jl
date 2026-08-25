using Grail

length(ARGS) == 3 || error(
    "usage: acc_literal_mapping_smoke.jl <fabric.json> <testaffine.json> <mapping.json>"
)

source = Grail.import_fdra_dfg(ARGS[2])
accumulator = Grail.get_node(source, :ACC31)
literal = Grail.get_node(source, :CONST34)
Grail.literal_integer(Grail.literal(literal)) == -1 || error("CONST34 is not -1")
edge = only(
    edge for edge in Grail.edges(source) if
    edge.src_node === :CONST34 && edge.dst_node === :ACC31
)
edge.dst_port === :lhs || error("CONST34 does not feed ACC31's native operand")

builder = DFGBuilder("fdra-testaffine-acc-literal")
add_node!(
    builder, :CONST34, :CONST; outputs=[:out], literal=Grail.literal(literal)
)
add_node!(
    builder, :ACC31, :ACC;
    inputs=[:lhs, :rhs],
    outputs=[:out],
    parameters=collect(Grail.node_parameters(accumulator)),
)
add_edge!(builder, :CONST34, :out, :ACC31, :lhs)
add_edge!(builder, :ACC31, :out, :ACC31, :rhs; distance=1)

result = map_cgra(
    Mapper(:greedy; name="fdra-testaffine-acc-literal", schedule=:asap),
    load_fabric(ARGS[1]),
    build(builder),
    1;
    ii_range=1:1,
)
result.status === :success || error("ACC literal mapping failed: $(result.status)")
package = emit_mapping(result.mapping::Mapping)
decision = only(package.decisions)
decision.node === :ACC31 || error("mapped $(decision.node), expected ACC31")
decision.template == "exec/ACC/imm0" || error(
    "ACC31 used $(decision.template), expected input-specific ACC immediate"
)
decision.binds[:constValue] == -1 || error("CONST34 literal changed during mapping")
decision.binds[:accInit] == 15 || error("ACC initialization was aliased to the literal")
decision.binds[:accCycles] == 16 || error("ACC cycle count changed during mapping")
decision.binds[:accInterval] == 6 || error("ACC interval changed during mapping")
decision.binds[:accRepeats] == 4 || error("ACC repeat count changed during mapping")
decision.binds[:accSkipFirst] == 1 || error("ACC first-sample policy changed during mapping")
write_mapping(package, ARGS[3])
