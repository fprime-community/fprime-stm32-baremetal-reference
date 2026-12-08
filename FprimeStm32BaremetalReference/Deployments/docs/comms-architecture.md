# Communication Architecture

How the two deployments in this project reach the ground, and why they are
wired differently. Both run on the same STM32H753XI board, from the same
linker script and startup file, under the same bare-metal cyclic executive
(`Os::Baremetal::TaskRunner::runAll()`); only the communication topology
differs.

## References

- [`ReferenceDeployment/Top/topology.fpp`](../ReferenceDeployment/Top/topology.fpp) — `connections Communications`, `connections Rfm9XBuffers`
- [`RadioReference/Top/topology.fpp`](../RadioReference/Top/topology.fpp) — `connections Rfm9XCom`, `connections ComDriverDebugConsole`
- [`lib/fprime/Svc/Subtopologies/ComCcsds/ComCcsds.fpp`](../../../lib/fprime/Svc/Subtopologies/ComCcsds/ComCcsds.fpp) — the imported framing stack and its two variants
- [`Rfm9XManager.fpp`](../../../lib/fprime-sensors/fprime-sensors/Rfm9X/Components/Rfm9XManager/Rfm9XManager.fpp) — `import Svc.Com`, `sync input port run`
- [`config/docs/buffer-sizing.md`](../../config/docs/buffer-sizing.md) — frame and buffer size derivation
- [`Hardware/docs/pin-bus-map.md`](../../Hardware/docs/pin-bus-map.md) — pins, buses, and clocking

## Overview

Both deployments import the CCSDS framing stack, but they attach a different
component to its `Svc.Com` boundary:

- **`ReferenceDeployment`** imports `ComCcsds.Subtopology` — the variant that
  includes a `comStub` instance. UART is the live ground link in both
  directions. The RFM9X radio is also present, but it is wired to the
  `radioTest` component outside the framing stack and carries raw packets.
- **`RadioReference`** imports `ComCcsds.FramingSubtopology` — the variant
  with no `comStub` — and wires `Rfm9X.rfm9XManager` into that boundary
  instead. RF is the live ground link in both directions. UART is reduced to
  a console: its receive path is explicitly discarded.

`Rfm9XManager` can occupy the `Svc.Com` boundary because it `import`s the
`Svc.Com` interface itself (`Rfm9XManager.fpp:102`), the same interface
`Svc.ComStub` provides. Swapping one for the other is a topology-level
change, not a code change.

### `ReferenceDeployment`

```mermaid
graph LR
  GDS[Ground: fprime-gds] <--> |UART 115200 8N1| CD[comDriver<br/>Stm32UartDriver]
  CD <--> CS[ComCcsds.comStub]
  CS <--> FR[ComCcsds framing stack<br/>TmFramer / TcDeframer / ...]
  FR <--> CDH[CdhCore + FileHandling]
  RM[Rfm9X.rfm9XManager] <--> RT[radioTest]
  RT --- NOTE[raw packets:<br/>no frames, no comStatus]
```

### `RadioReference`

```mermaid
graph LR
  RF[Ground: external RF peer] <--> |LoRa 915 MHz| RM[Rfm9X.rfm9XManager]
  RM <--> FR[ComCcsds.FramingSubtopology<br/>no comStub]
  FR <--> CDH[CdhCore + FileHandling]
  CD[comDriver<br/>Stm32UartDriver] --> |RX| DISC[comDriverDiscard<br/>dataOut loops to dataReturnIn]
  LOG[Stm32UsartLogger] --> |TX only| CD
```

## The framing stack

The framing components are the CCSDS set provided by the imported
subtopology: `Svc.Ccsds.TmFramer` (instance name `framer`),
`Svc.Ccsds.TcDeframer`, `Svc.Ccsds.SpacePacketFramer`,
`Svc.Ccsds.SpacePacketDeframer`, `Svc.Ccsds.ApidManager`,
`Svc.FrameAccumulator`, `Svc.ComAggregator` (instance `aggregator`),
`Svc.ComQueue`, `Svc.BufferManager` (instance `commsBufferManager`), and
`fprimeRouter`.

`Svc::Framer` and `Svc::Deframer` are **not** used anywhere in this project —
they have zero occurrences in the tree. Documentation or review comments
referring to them are describing a different (older) F´ framing arrangement.

Neither deployment currently produces packetized telemetry: the
`*Packets.fppi` include is commented out in both topologies
(`ReferenceDeployment/Top/topology.fpp:67`,
`RadioReference/Top/topology.fpp:57`) even though both `.fppi` files are
tracked in git.

That is **deliberate**. The packet definitions are staged for a future
`Svc.TlmPacketizer` migration and kept under version control so they stay
in step with the topologies as components come and go. Until the include is
uncommented, telemetry reaches the ground as individual channel updates
through `CdhCore.tlmSend`, not as fixed packets — so do not read the
presence of these files as evidence that packetized telemetry is active.

## `ReferenceDeployment`: UART ground link, radio on the side

`connections Communications` (`topology.fpp:94-106`) wires `comDriver`
(`Stm32.Stm32UartDriver`, `instances.fpp:80`) to `ComCcsds.comStub` in both
directions: `comDriver.$recv` to `comStub.drvReceiveIn` for uplink,
`comStub.drvSendOut` to `comDriver.$send` for downlink, plus
`comDriver.ready` to `comStub.drvConnected` and the buffer
allocate/deallocate pair against `commsBufferManager`. This is the live GDS
link — commands in, telemetry and events out.

The RFM9X is wired separately in `connections Rfm9XBuffers`
(`topology.fpp:147-157`), and it bypasses the framing stack entirely:

- `Rfm9X.rfm9XManager.dataOut -> radioTest.receive`
- `radioTest.transmit -> Rfm9X.rfm9XManager.dataIn`

Payloads on this path are raw packets, not F´ transfer frames. Nothing
connects `rfm9XManager.comStatusOut`, so there is no back-pressure
handshake on the radio path here. The radio in this deployment is an echo
test facility (`radioTest`), not a command or telemetry route.

## `RadioReference`: RF ground link, UART as console

`connections Rfm9XCom` (`topology.fpp:84-97`) wires all five `Svc.Com` ports
between the framing subtopology and the radio manager: `dataOut`/`dataIn` in
each direction, the matching `dataReturnOut`/`dataReturnIn` pair, and
`rfm9XManager.comStatusOut -> ComCcsds.FramingSubtopology.comStatusIn`
(`topology.fpp:90`). RF carries uplink commands and downlink telemetry.
Because `comStatusOut` is wired, the ComQueue retry path is live in this
deployment — see [`buffer-sizing.md`](../../config/docs/buffer-sizing.md)
and the note in `config/fprime-sensors/Rfm9XManagerCfg.fpp`.

UART here is console-only, in one direction:

- **Receive is discarded.** `comDriver.$recv` routes into `comDriverDiscard`
  (a `Svc.ComStub` instance, `instances.fpp:82`), whose `dataOut` loops back
  to its own `dataReturnIn` (`topology.fpp:99-105`). Receive buffers are
  returned to the driver; the data goes nowhere. No command can be uplinked
  over UART in this deployment.
- **Transmit is a bring-up log.** `Fw::Logger::log()` is a dead no-op on
  this platform, so the deployment registers a custom `Stm32UsartLogger`
  (`RadioReferenceTopology.cpp:24-36`, registered at `:97`) that writes
  straight to the USART1 HAL handle. There is no F´ Com component on the
  UART path.

`RadioReference` also declares and opens `gpioDriver` on PF10
(`topology.fpp:37`; opened at `RadioReferenceTopology.cpp:101`), but its
`connections RadioReference` block is empty (`topology.fpp:150-152`) — the
pin is configured as an output and nothing drives it. There is no LED
capability in this deployment.

## Scheduling and the radio poll

Both deployments share the same schedule. TIM2 provides a 10 ms base tick
(`timer.open(Stm32::TimerInstance::Tim2, 10000)`), and `rateGroupDriver`
divides it by `{100, 200, 400, 1}` — 1 Hz, 0.5 Hz, 0.25 Hz, and 100 Hz
(`RadioReferenceTopology.cpp:42-43`, `:79`; same values in
`ReferenceDeploymentTopology.cpp:21-22`, `:60`).

The radio manager is driven from the 100 Hz group
(`RadioReference/Top/topology.fpp:141`,
`ReferenceDeployment/Top/topology.fpp:144`) and is configured with a
matching 10 ms tick (`configure(10)`).

The cyclic executive in `Main.cpp` calls `taskRunner.runAll()` and then
polls the hardware sources: `timer.poll()`, `Rfm9X::spiDriver.poll()`, and
`comDriver.poll()` (`RadioReference/Main.cpp:40-48`; `ReferenceDeployment`
additionally polls the BMP280 and IMU drivers,
`ReferenceDeployment/Main.cpp:43-53`).

### The radio is polled, not interrupt-driven

`Rfm9XManager.fpp` declares no interrupt input port — its only scheduling
input is `sync input port run: Svc.Sched` (`Rfm9XManager.fpp:137`). There
is no DIO0 external-interrupt path in this project:
`Hardware/stm32h753_hal/Core/Src/stm32h7xx_it.c` declares **zero**
`EXTI*_IRQHandler` functions. `DIO0` appears in the library only as a
register mapping written to the radio (`Rfm9XHelpers.cpp:122`, `:140`,
`:152`), telling the chip which event drives its own output pin; the MCU
never reads that pin. The only EXTI line in the board `.ioc` is PI8
(`MFX_IRQOUT`, the board's I2C expander), and it has no generated handler.

Polling is sufficient here for a reason that is a property of the radio,
not of the software: **the SX1276 is half-duplex.** A node cannot receive
while it is transmitting its own downlink. This was observed on the
external demo gateway (see below), whose source records that uplink
commands sent back-to-back land inside the flight side's transmit windows
and are physically missed — confirmed by live register inspection, where
`RxDone` never fires for the colliding packets rather than the packets
failing CRC. Polling faster, or adding a DIO0 interrupt, cannot recover
those packets, because the receive front-end is not listening during
transmit. The mitigation is pacing on the sending side, not faster
notification on the receiving side.

## Off nominal

- **Oversized downlink frame (`RadioReference`).** A TM frame larger than
  the radio's payload limit is rejected outright by
  `Rfm9XManager::startTransmit`, which would silently drop every downlink.
  This is caught at build time by a `static_assert` in
  `RadioReferenceTopology.cpp:56-58` asserting
  `ComCfg::TmFrameFixedSize <= Rfm9X::ManagerCfg::MAX_PAYLOAD_LENGTH`
  (224 ≤ 255). `ReferenceDeployment` has no equivalent assert and needs
  none — its radio path does not carry frames.
- **Uplink lost during downlink (`RadioReference`).** Half-duplex, as
  above. Not detectable or recoverable on the flight side; the radio never
  reports a receive event for a packet that arrived while it was
  transmitting.
- **UART uplink in `RadioReference`.** Silently discarded by design. A
  command sent over UART to this deployment produces no response and no
  error — the only symptom is nothing happening.
- **Driver open failures.** Each `open()` call in `configureTopology()` is
  checked and logs an `[ERROR]` line, but the deployment continues
  regardless (`RadioReferenceTopology.cpp:102-121`,
  `ReferenceDeploymentTopology.cpp:78-118`). A failed radio SPI open in
  `RadioReference` therefore yields a running board with no ground link at
  all, visible only on the USART1 console.
- **Radio bring-up status.** `Rfm9XManager` reports progress as telemetry
  and emits `RadioReady` / `ConfigurationFailed` events
  (`RadioReferenceTopology.cpp:125`). In `RadioReference` these arrive over
  RF, so a radio that never configures cannot report that fact over its own
  link; the USART1 console is the fallback.

## External ground gateway (demo only, not part of this release)

`RadioReference` needs an RF peer on the ground. The one used for
demonstration is an external, separate project:
[`github.com/Iva-L/RadioGateway`](https://github.com/Iva-L/RadioGateway).
It is a plain STM32CubeMX C project targeting a NUCLEO-F401RE
(`Mcu.UserName=STM32F401RETx`, `board=NUCLEO-F401RE` in its
`RadioGateway.ioc`) with no F´ involvement. It bridges USB-serial (USART2,
idle-line DMA receive) to an RFM9X, and paces uplink transmits with
`UPLINK_MIN_GAP_MS 600U` (`Core/Src/main.c:51`) for the half-duplex reason
described above.

**This gateway is a demo aid and is explicitly not a deliverable of this
release.** It is not vendored here, not built by this project, and not
required by any test in this repository. It is listed only so that someone
reproducing the `RadioReference` demo knows an RF counterpart is needed and
where the one that was used lives.
