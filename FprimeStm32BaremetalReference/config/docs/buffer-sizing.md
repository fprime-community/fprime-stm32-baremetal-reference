# Buffer and Frame Sizing

Why the communication buffer sizes in this project are what they are, and
what breaks if they change. Builds on the rationale comment already in
[`fprime/ComCfg.fpp`](../fprime/ComCfg.fpp), which is the primary
source for the frame-size decision.

Every constant below is cited to a defining file and symbol, not a line
number, since the latter drift with unrelated edits. Nothing here is a
recommendation; it is a record of the current values and the constraints
that bind them.

## The constants

| Constant | Value | Defined in |
|---|---|---|
| `FW_COM_BUFFER_MAX_SIZE` | 200 | `config/fprime/FpConstants.fpp` |
| `FW_FILE_BUFFER_MAX_SIZE` | 200 | `config/fprime/FpConstants.fpp` |
| `ComCfg.TmFrameFixedSize` | 224 | `config/fprime/ComCfg.fpp` |
| `Svc.Ccsds.TmHeaderSize` | 6 | `lib/fprime/Svc/Ccsds/Types/Types.fpp` |
| `Svc.Ccsds.TmTrailerSize` | 2 | `lib/fprime/Svc/Ccsds/Types/Types.fpp` |
| `Svc.Ccsds.TmDataFieldSize` | 216 (derived) | `lib/fprime/Svc/Ccsds/Types/Types.fpp` |
| `ComCcsdsConfig.Aggregator.aggregationSize` | `= TmDataFieldSize` | `config/fprime/services/ComCcsdsConfig.fpp` |
| `ComCcsdsConfig.Aggregator.enablePacketSpanning` | `false` | `config/fprime/services/ComCcsdsConfig.fpp` |
| `Rfm9X.ManagerCfg.MAX_PAYLOAD_LENGTH` | 255 | `config/fprime-sensors/Rfm9XManagerCfg.fpp` |

Several command/event/telemetry/parameter buffer sizes are derived from
`FW_COM_BUFFER_MAX_SIZE` in `FpConstants.fpp`, so a
change to it propagates across the dictionary.

## Derivation chain

`TmFrameFixedSize` is overridden to 224 from the framework default of 1024
because `RadioReference` sends each TM transfer frame as a single LoRa
packet, and `Rfm9XManager::startTransmit` rejects anything larger than
`MAX_PAYLOAD_LENGTH` (255). 224 ≤ 255 holds with margin.

From 224, the usable data field follows:

```
TmDataFieldSize = TmFrameFixedSize - TmHeaderSize - TmTrailerSize
                = 224 - 6 - 2
                = 216
```

With packet spanning disabled, `Svc::ComAggregator` requires the aggregate
to hold a whole com or file buffer Space Packet plus a minimum idle packet:

```
MIN_NON_SPANNING_AGGREGATION_SIZE
  = max(FW_COM_BUFFER_MAX_SIZE, FW_FILE_BUFFER_MAX_SIZE)
  + SpacePacketHeader::SERIALIZED_SIZE
  + IdlePacket::MIN_SIZE
  = max(200, 200) + 6 + 7
  = 213
```

(`MIN_NON_SPANNING_AGGREGATION_SIZE` is defined in
`lib/fprime/Svc/ComAggregator/ComAggregator.hpp`;
`IdlePacket::MIN_SIZE` is itself `SpacePacketHeader::SERIALIZED_SIZE + 1`,
defined in `lib/fprime/Svc/Ccsds/Utils/IdlePacket.hpp`.)

`ComAggregator::configure()` asserts
`aggregationSize >= MIN_NON_SPANNING_AGGREGATION_SIZE` when spanning is
disabled (`lib/fprime/Svc/ComAggregator/ComAggregator.cpp`). With the
current values that is `216 >= 213` — **3 bytes of slack.**

## The real ceiling is 203, and it is not enforced at build time

Rearranging the constraint for the com buffer, with everything else held
fixed:

```
216 >= FW_COM_BUFFER_MAX_SIZE + 13   ->   FW_COM_BUFFER_MAX_SIZE <= 203
```

So `FW_COM_BUFFER_MAX_SIZE` may be raised to at most **203** without also
raising `TmFrameFixedSize`. Setting it to 204 makes
`MIN_NON_SPANNING_AGGREGATION_SIZE` 217, which fails the
`ComAggregator::configure()` assert at runtime. **This is now caught at build
time** — see the second `static_assert` in the next section. The same applies
to `FW_FILE_BUFFER_MAX_SIZE`, since the floor takes the max of the two.

A figure of "≤240" has circulated for this limit. It is not grounded in
anything in this repository — the string `240` does not appear anywhere in
the project tree — and it is wrong by 37 bytes. Do not use it.

## What *is* enforced at build time

Two `static_assert`s, both in
`RadioReference/Top/RadioReferenceTopology.cpp`. The first guards the LoRa
FIFO constraint:

```
ComCfg::TmFrameFixedSize <= Rfm9X::ManagerCfg::MAX_PAYLOAD_LENGTH   (224 <= 255)
```

The second guards the aggregation floor documented above:

```
Svc::Ccsds::TmDataFieldSize >= Svc::ComAggregator::MIN_NON_SPANNING_AGGREGATION_SIZE
                                                                    (216 >= 213)
```

Without the second assert, raising `FW_COM_BUFFER_MAX_SIZE` from 200 to 204
compiles and links cleanly, then asserts inside
`ComAggregator::configure()` on the board. With it, the build fails with the
comparison reduced to `216 >= 217` and names the constants to lower. The
3-byte margin is thin enough that this is worth catching at compile time.

Both live only in `RadioReference`. That placement is correct:
`ReferenceDeployment`'s radio path is wired straight to `radioTest` and
carries raw packets, not TM frames (see its `topology.fpp`), so neither the radio
payload limit nor the CCSDS aggregation floor constrains it. See
[`Deployments/docs/comms-architecture.md`](../../Deployments/docs/comms-architecture.md).

## The override is build-global

F´ configuration overrides match by file name across the whole CMake
configure, so `ComCfg.fpp` here applies to **both** deployments — not just
the one whose radio motivated the 224-byte choice. `ComCfg.fpp`'s own
comment already flags this, and it is confirmed by the generated dictionaries: both
deployments report a 224-byte TM frame. `ReferenceDeployment`'s UART GDS
link has no 255-byte constraint, but a 224-byte frame does not break it
either.

The practical consequence: any future change to these constants must be
evaluated against both deployments at once. There is no per-deployment
frame size.

## Throughput consequence

With spanning disabled and a 216-byte data field, exactly one 200-byte file
packet fits per frame, and the remainder is idle fill. File downlink
throughput is therefore bounded by frame rate, not by buffer size. Raising
throughput means either enabling `enablePacketSpanning`, or sizing the data
field for N file packets exactly (or with at least a minimum idle packet to
spare) — which for `RadioReference` runs into the 255-byte LoRa payload
limit well before N gets large. `ComCfg.fpp`'s own comment states this
constraint in its own words.

## BufferManager sizes were not shrunk alongside

`ComCcsdsConfig.BuffMgr` (declared in `config/fprime/services/ComCcsdsConfig.fpp`)
still carries:

| Constant | Value |
|---|---|
| `commsBuffSize` | 256 |
| `commsFileBuffSize` | 512 |
| `frameAccumulatorSize` | 1024 |
| `commsBuffCount` | 8 |
| `commsFileBuffCount` | 4 |

`commsBuffSize` (256) and `commsFileBuffSize` (512) were deliberately left
alone when the com and file buffers went from 256/512 down to 200/200 in
commit `5b830fe`. **This is intentional headroom, not an oversight.**

These are pool-allocation sizes that `commsBufferManager` hands out, and
they hold *framed* output rather than raw payloads. A buffer on the
downlink path has to accommodate a complete 224-byte TM transfer frame —
`ComCfg.TmFrameFixedSize`, which already exceeds the 200-byte
`FW_COM_BUFFER_MAX_SIZE` — plus Space Packet and framing overhead. Sizing
`commsBuffSize` down to 200 would therefore break downlink, not save
anything safely. `commsFileBuffSize` keeps equivalent margin for file
traffic.

The cost is bounded and small: `commsBuffCount` is 8 and
`commsFileBuffCount` is 4, so the headroom above the 200-byte payload
figure amounts to roughly 1.7 KiB of `AXI_SRAM` — negligible against the
128 KiB bootstrap pool that dominates this deployment's static footprint
(see the memory tables in the root README).
