# ReferenceDeployment

The project's primary bare-metal deployment for the STM32H753XI board. UART
is the live ground link in both directions; an RFM9X LoRa radio is also
present as an echo-test facility on a separate, unframed path.

This deployment is `restrict_platforms(stm32h7)` (declared in `CMakeLists.txt`) — a
native `fprime-util generate` silently excludes it.

## Build

The platform name is a **positional** argument to `fprime-util`. From the
project root:

```shell
source fprime-venv/bin/activate
fprime-util generate stm32h7
fprime-util build stm32h7
```

`settings.ini` sets `default_toolchain: stm32h7`, so the bare `fprime-util
generate` / `fprime-util build` forms also work. There is no `--toolchain`
option, and `--target stm32h7` is not how the platform is selected.

The build directory is `build-fprime-automatic-stm32h7/`; installed
artifacts land under `build-artifacts/stm32h7/ReferenceDeployment/`.

## Flashing

The board must be flashed before the GDS can talk to it. **Developers should
use STM32CubeProgrammer**, connecting over the on-board STLINK-V3E:

```shell
STM32_Programmer_CLI --connect port=SWD \
  --download build-artifacts/stm32h7/ReferenceDeployment/bin/ReferenceDeployment \
  --verify --start
```

The HIL workflow instead uses OpenOCD (its "Flash board via OpenOCD/ST-Link"
step in `.github/workflows/hil.yml`), which is **CI-specific** — that
runner has OpenOCD and the ST-Link udev rules pre-provisioned:

```shell
openocd -f interface/stlink.cfg -f target/stm32h7x.cfg \
  -c "program ./build-artifacts/stm32h7/ReferenceDeployment/bin/ReferenceDeployment verify reset exit"
```

Either tool programs the same ELF; use CubeProgrammer locally and treat the
OpenOCD line as documentation of what CI does.

## Running the GDS

`fprime-gds` does **not** launch the application binary for this project.
The root `fprime-gds.yml` sets `no-app` because the
board is already flashed and running; the GDS only attaches to the serial
link.

Run it from the **project root** so the relative dictionary path resolves.
Either config works for this deployment — the root `fprime-gds.yml` already
points at this deployment's dictionary, and the one in this directory is now
populated with the same settings:

```shell
source fprime-venv/bin/activate
fprime-gds
# or, explicitly:
fprime-gds --config FprimeStm32BaremetalReference/Deployments/ReferenceDeployment/fprime-gds.yml
```

Both supply the cross-compiled dictionary, `no-app`, and the UART settings
(`/dev/ttyACM0` at 115200). `fprime-yamcs` reads the same file and is a
drop-in alternative; see the root README.

## Subtopologies

This deployment imports **seven** subtopologies (declared in `Top/topology.fpp`):

- **CdhCore** — command dispatch, events, telemetry, health
- **ComCcsds** (`ComCcsds.Subtopology`, the variant that includes a
  `comStub`) — CCSDS framing, routing, and the communication queue
- **FileHandling** — file uplink/downlink, parameter database
- **DataProducts** — data product cataloging, writing, and buffering
- **MpuImu** — MPU-6050 IMU manager (I2C)
- **Bmp280** — BMP280 pressure/temperature sensor (SPI5, PF6 chip select)
- **Rfm9X** — RFM9X LoRa radio manager, SPI driver, and reset GPIO

## Communication paths

Two independent paths, which is the detail most easily misread:

1. **UART — the live GDS link.** `connections Communications`
   in `Top/topology.fpp` wires `comDriver`
   (`Stm32.Stm32UartDriver`) to `ComCcsds.comStub` in both directions.
   Commands arrive here and telemetry, events, and files leave here.
   115200 8N1 (set in `Top/ReferenceDeploymentTopology.cpp`).

2. **RFM9X — raw packets, bypassing framing.** `connections Rfm9XBuffers`
   in `Top/topology.fpp` wires `Rfm9X.rfm9XManager` **directly to
   `radioTest`** — `rfm9XManager.dataOut -> radioTest.receive` and
   `radioTest.transmit -> rfm9XManager.dataIn`. No F´ frames, no framing
   stack, and `comStatusOut` is left unwired. This path is the echo test
   described in the root README, not a command or telemetry route.

Contrast with `RadioReference`, where the radio replaces UART at the
`Svc.Com` boundary. Both topologies are described side by side in
[`../docs/comms-architecture.md`](../docs/comms-architecture.md).

## Scheduling

TIM2 produces a 10 ms base tick (set up in `Top/ReferenceDeploymentTopology.cpp`),
divided by `rateGroupDriver` into 1 Hz, 0.5 Hz, 0.25 Hz, and 100 Hz
(divisors `{100, 200, 400, 1}`). The radio manager runs on the
100 Hz group (wired in `Top/topology.fpp`) and is polled, not interrupt-driven —
there is no DIO0 interrupt anywhere in this project.

`Main.cpp` is a cyclic executive: `taskRunner.runAll()` followed by
`timer.poll()`, `comDriver.poll()`, and the sensor/radio SPI/I2C `poll()`
calls. No threads, no OS.

## Notes

- `TopologyState::uartDevice` and `TopologyState::baudRate`
  (`Top/ReferenceDeploymentTopologyDefs.hpp`) are **not** configuration
  inputs — `Main.cpp` passes `{}` and the baud rate is a compile-time
  constant in the topology. Do not treat them as knobs.
- Telemetry packetization is off: the `ReferenceDeploymentPackets.fppi`
  include is commented out in `Top/topology.fpp`.
- Buffer and frame sizes are build-global across both deployments; see
  [`../../config/docs/buffer-sizing.md`](../../config/docs/buffer-sizing.md).
- Pins, buses, SPI5 sharing, and clocking:
  [`../../Hardware/docs/pin-bus-map.md`](../../Hardware/docs/pin-bus-map.md).
