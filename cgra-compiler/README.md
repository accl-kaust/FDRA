CGRA-Compiler
=======================

CGRA mapping flow including placement and routing, data synchronization, optimization, I/O scheduling, and SoC appliction code generation


## Getting Started

### Dependencies

#### CMake

#### C++-11



### Build

Using the script build.sh
```sh
./build.sh
```

### Run

Using the script run.sh
```sh
./run.sh
```

Change the benchmark file path as you needed.
The generated result files are in the same dirrectory as the benchmark.

## Grail target backend

`fdra_grail.FDRADesign` reads the generated `cgra_adg.json` and
`operations.json` as the architecture authority. It emits the schedulable
GPE/GIB/IOB and shared scratchpad-bank data plane as `cgra-fabric/1`, then
strictly consumes `cgra-mapping/1`. Stable IDs name native ADG instances and
native choices; configuration addresses and bit ranges never enter the fabric
document.

FDRA has one static configuration context. Each native GPE is represented by a
route surface and an execution surface joined by explicit local operand nets;
each IOB similarly separates its input mux/RDU surface from its bank-facing
surface. The surfaces retain stable target-issued IDs but lower to one native
ADG-instance configuration owner, so incompatible mux, delay, ALU, accumulator,
and constant claims collide before packing. GIB routes declare mux choices, and
memory operations claim one of the IOB-accessible scratchpad banks. Accumulator
and affine parameters are explicit `node_parameter` binds:

- memory: `memoryId`, `memorySizeBytes`, `memoryOffsetBytes`,
  `memoryStartOffsetBytes`, `strideNBytes`, `tripN`;
- accumulator: `accInit`, `accInterval`, `accCycles`, `accRepeats`,
  `accSkipFirst`.

Immediate ALU variants identify the literal operand through `immediates`.
Memory templates expose each active affine depth from one through the IOB
maximum using the exact one-hot `affineDepthN` node parameter; lowering validates
the marker and writes zero stride/trip defaults for every inactive native level.
`accCycles` precedes `accInterval` in FDRA `acc_params`; `accSkipFirst` is the
native inverse of source `acc_first`.

Every mapping decision carries its stable DFG `node`; memory transfer records
preserve that identity through target lowering.

All mapping bind values remain decimal strings. `memoryOffsetBytes` is the host
buffer offset; `memoryStartOffsetBytes` is the app-compiler value
`LSstart - memoryOffsetBytes` used for the native scratchpad base. They remain
independent and neither is reconstructed from the affine pattern.
`decision.time` and package `ii` supply native latency and interval timing.
Deployment supplies only an opaque host buffer for each nonnegative `memoryId`:

```json
{"schema":"fdra-deployment/1","buffers":{"0":"input-A","1":"output-B"}}
```

Export, map with Grail, and lower through the shared native packet encoder:

```sh
python3 -m fdra_grail fabric \
  --adg ../cgra-mg/src/main/resources/cgra_adg.json \
  --operations ../cgra-mg/src/main/resources/operations.json \
  --output cgra-fabric.json

python3 -m fdra_grail program \
  --adg ../cgra-mg/src/main/resources/cgra_adg.json \
  --operations ../cgra-mg/src/main/resources/operations.json \
  --mapping cgra-mapping.json --deployment deployment.json \
  --packer build/fdra-native-packer --output native-program.json
```

The output `fdra-native-program/1` contains existing `CfgDataPacket` address/data
words, host load/store records, and the IOB enable mask. The mapping fingerprint,
context count, instance/template IDs, binds, native field overlaps, field widths,
and generated-ADG hash are checked before packets are emitted.




