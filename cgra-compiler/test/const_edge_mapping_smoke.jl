using Grail

length(ARGS) == 2 || error("usage: const_edge_mapping_smoke.jl <fabric.json> <mapping.json>")

builder = DFGBuilder("fdra-const-edge")
add_node!(
    builder, :literal, :CONST; outputs=[:out], literal=Grail.IntegerLiteral("-7")
)
add_node!(builder, :move, :MOVC; inputs=[:in], outputs=[:out])
add_edge!(builder, :literal, :out, :move, :in)
dfg = build(builder)

result = map_cgra(
    Mapper(:greedy; name="fdra-const-edge", schedule=:asap),
    load_fabric(ARGS[1]), dfg, 1;
    ii_range=1:1,
)
result.status === :success || error("CONST-edge mapping failed: $(result.status)")
package = emit_mapping(result.mapping::Mapping)
bound = only(
    decision for decision in package.decisions if haskey(decision.binds, :constValue)
)
bound.node === :move || error("literal bind belongs to $(bound.node), expected move")
bound.binds[:constValue] == -7 || error("literal value changed during mapping")
occursin("/imm0", bound.template) || error(
    "literal used $(bound.template), expected the input-specific imm0 template"
)
write_mapping(package, ARGS[2])
