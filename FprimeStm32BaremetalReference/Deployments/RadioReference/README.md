# RadioReference

A full bare-metal F´ deployment for the same STM32H753XI board as
`ReferenceDeployment`, differing in one respect: **the RFM9X LoRa radio
replaces UART as the `Svc.Com` adapter.** RF carries both uplink commands
and downlink telemetry. UART is reduced to a one-way bring-up console.

This is not a ground gateway. It is flight-side software, using the same
linker script, startup file, and `TaskRunner::runAll()` cyclic executive,
and it is `restrict_platforms(stm32h7)` (`CMakeLists.txt:10`) — a native
`fprime-util generate` silently excludes it.

## Build

The platform name is a **positional** argument to `fprime-util`. From the
project root:

```shell
source fprime-venv/bin/activate
fprime-util generate stm32h7
fprime-util build stm32h7
```

`settings.ini` sets `default_toolchain: stm32h7`, so the bare forms work
too. There is no `--toolchain` option, and `--target stm32h7` is not how the
platform is selected.

The build directory is `build-fprime-automatic-stm32h7/`; installed
artifacts land under `build-artifacts/stm32h7/RadioReference/`.

## Flashing

The board must be flashed before the GDS can talk to it. **Developers should
use STM32CubeProgrammer**, connecting over the on-board STLINK-V3E:

```shell
STM32_Programmer_CLI --connect port=SWD \
  --download build-artifacts/stm32h7/RadioReference/bin/RadioReference \
  --verify --start
```

The HIL workflow uses OpenOCD (`.github/workflows/hil.yml:189-191`), which
is **CI-specific**. Note that the workflow pins
`DEPLOYMENT: ReferenceDeployment` (`hil.yml:50`), so **CI has never flashed
or exercised this deployment** — the equivalent OpenOCD line below is
untested here:

```shell
openocd -f interface/stlink.cfg -f target/stm32h7x.cfg \
  -c "program ./build-artifacts/stm32h7/RadioReference/bin/RadioReference verify reset exit"
```

## Running the GDS

`fprime-gds` does **not** launch the application binary for this project —
the root `fprime-gds.yml` sets `no-app` (`fprime-gds.yml:10-11`) because the
board is pre-flashed.

Use the `fprime-gds.yml` **in this directory** — not the root one, which
hardcodes `ReferenceDeployment`'s dictionary (`fprime-gds.yml:9`) and would
attach the wrong dictionary to this topology. Run from the **project root**
so the relative dictionary path resolves:

```shell
source fprime-venv/bin/activate
fprime-gds --config FprimeStm32BaremetalReference/Deployments/RadioReference/fprime-gds.yml
```

It supplies this deployment's own dictionary, `no-app`, and the serial
settings for the ground-side bridge.

**The GDS does not attach to this board.** This deployment's `Svc.Com`
boundary is wired to `Rfm9X.rfm9XManager`, so command and telemetry travel
over RF; the board's own USART1 carries only the debug console, and its
uplink is discarded (see below). The GDS therefore attaches to the
**ground-side bridge** that converts USB-serial to RF, which presents its
own serial device to the host — `/dev/ttyACM1` in the shipped config, versus
`/dev/ttyACM0` for this board's ST-LINK. Override `--uart-device` if USB
enumeration puts the bridge elsewhere.

The only bridge exercised so far is the external
[NUCLEO-F401RE gateway](https://github.com/Iva-L/RadioGateway), a demo peer
that is **not part of this project or this release**.

## Subtopologies

This deployment imports **five** subtopologies (`Top/topology.fpp:19-23`):

- **CdhCore** — command dispatch, events, telemetry, health
- **ComCcsds.FramingSubtopology** — the CCSDS framing stack **without** a
  `comStub`, leaving the `Svc.Com` boundary open for the radio
- **DataProducts** — data product cataloging, writing, and buffering
- **FileHandling** — file uplink/downlink, parameter database
- **Rfm9X** — RFM9X LoRa radio manager, SPI driver, and reset GPIO

No sensor subtopologies (no MpuImu, no Bmp280), so SPI5 is not shared in
this deployment.

## The radio as the `Svc.Com` adapter

`connections Rfm9XCom` (`Top/topology.fpp:84-97`) wires all five `Svc.Com`
ports between the framing subtopology and `Rfm9X.rfm9XManager`: the
`dataOut`/`dataIn` pair in each direction, the matching
`dataReturnOut`/`dataReturnIn` pair, and
`rfm9XManager.comStatusOut -> ComCcsds.FramingSubtopology.comStatusIn`
(`:90`).

`Rfm9XManager` can stand in for `Svc.ComStub` because it imports the
`Svc.Com` interface itself (`Rfm9XManager.fpp:102`). The swap is a topology
change only.

Because `comStatusOut` is wired here, the ComQueue back-pressure/retry path
is live — unlike in `ReferenceDeployment`, where the radio path leaves it
unconnected. This distinction matters for
`Rfm9X.ManagerCfg.PENDING_TX_DEPTH`; see
`config/fprime-sensors/Rfm9XManagerCfg.fpp`.

## UART is console-only

- **Receive is discarded.** `comDriver.$recv` routes into
  `comDriverDiscard` — a `Svc.ComStub` instance
  (`Top/instances.fpp:82`) whose `dataOut` loops directly back to its own
  `dataReturnIn` (`Top/topology.fpp:99-105`). Receive buffers are returned
  to the driver and the data is dropped. **No command can be uplinked over
  UART in this deployment.**
- **Transmit is a bring-up log.** `Fw::Logger::log()` is a dead no-op on
  this platform, so the topology registers a custom `Stm32UsartLogger`
  (`Top/RadioReferenceTopology.cpp:24-36`, registered at `:97`) writing
  straight to the USART1 HAL handle at 115200 8N1 (`:96`). There is no F´
  Com component on the UART path.

Watch this console for `Rfm9XManager`'s `RadioReady` /
`ConfigurationFailed` events during bring-up (`:125`) — if the radio never
configures, it cannot report that over its own link.

## Scheduling

TIM2 produces a 10 ms base tick (`Top/RadioReferenceTopology.cpp:79`),
divided by `rateGroupDriver` into 1 Hz, 0.5 Hz, 0.25 Hz, and 100 Hz
(divisors `{100, 200, 400, 1}`, `:42-43`). The radio manager runs on the
100 Hz group (`Top/topology.fpp:141`) with a matching 10 ms tick
(`configure(10)`, `:124`).

The radio is **polled, not interrupt-driven.** There is no DIO0 external
interrupt in this project. That is adequate because the SX1276 is
half-duplex — the receiver is not listening during transmit, so faster
notification cannot recover a packet that arrived mid-downlink. The full
reasoning is in
[`../docs/comms-architecture.md`](../docs/comms-architecture.md).

`Main.cpp` is a cyclic executive: `taskRunner.runAll()`, then
`timer.poll()`, `Rfm9X::spiDriver.poll()`, and `comDriver.poll()`
(`Main.cpp:35-49`).

## Ground peer (demo only)

This deployment needs an RF counterpart on the ground. The one used for
demonstration is an external project,
[`github.com/Iva-L/RadioGateway`](https://github.com/Iva-L/RadioGateway) —
a plain STM32CubeMX C project on a NUCLEO-F401RE with no F´ involvement,
bridging USB-serial to an RFM9X.

**It is a demo aid and explicitly not part of this release.** It is not
vendored here, not built by this project, and not required by any test in
this repository.

## Notes

- `gpioDriver` is declared and opened on PF10
  (`Top/topology.fpp:37`, `Top/RadioReferenceTopology.cpp:101`) but
  **nothing is connected to it** — the `connections RadioReference` block
  is empty (`Top/topology.fpp:150-152`). There is no LED capability here.
- `TopologyState::uartDevice` and `TopologyState::baudRate`
  (`Top/RadioReferenceTopologyDefs.hpp:66-67`) are dead — `Main.cpp`
  passes `{}` and the baud rate is hardcoded. Not configuration.
- Telemetry packetization is off: the `RadioReferencePackets.fppi` include
  is commented out (`Top/topology.fpp:57`).
- A `static_assert` in `Top/RadioReferenceTopology.cpp:56-58` enforces that
  a TM frame fits one LoRa packet (224 ≤ 255). Full derivation:
  [`../../config/docs/buffer-sizing.md`](../../config/docs/buffer-sizing.md).
- Pins, buses, and clocking:
  [`../../Hardware/docs/pin-bus-map.md`](../../Hardware/docs/pin-bus-map.md).
