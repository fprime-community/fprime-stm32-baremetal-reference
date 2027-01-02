# F´ Stm32 Baremetal Reference Project

This project is a reference F´ deployment for embedded systems with strict
hardware and memory constraints. `ReferenceDeployment` contains only the basic
F´ components needed to demonstrate a bare-metal flight-software architecture:
static initialization, a cyclic executive, cooperative active components, and a
bounded communication path.

Two deployments are registered and built for `stm32h7`:

- **`ReferenceDeployment`** — the UART ground-link deployment described
  throughout this README. The `ComCcsds` framing subtopology downlinks over
  USART1 DMA; the MPU-6050, BMP280, and Rfm9X subtopologies are all wired in.
- **`RadioReference`** — the same core topology with the framing subtopology's
  `Svc.Com` boundary wired to `Rfm9X.rfm9XManager` instead of the UART driver,
  so command and telemetry travel over the LoRa link. See
  [`FprimeStm32BaremetalReference/Deployments/RadioReference/README.md`](FprimeStm32BaremetalReference/Deployments/RadioReference/README.md).

F´ (F Prime) is a component-driven framework for developing and deploying
spaceflight and other embedded software applications. See the
[F´ website](https://fprime.jpl.nasa.gov).

`lib/fprime-stm32` is a chip-family-portable F´ library (STM32H7 today, other
STM32 families addable without forking it): reusable OSAL delegates, drivers,
and a bootstrap allocator that any consuming project gets "for free," while
everything CubeMX-generated or board-specific (this board's `.ioc` output,
clock/tick-source glue, the linker script) stays owned by this project in
`FprimeStm32BaremetalReference/Hardware/`. See the
[`lib/fprime-stm32` module README](lib/fprime-stm32/README.md) for the full
architecture and the driver-configuration pattern described below. Sensor
components come from the
[`fprime-sensors`](https://github.com/fprime-community/fprime-sensors)
submodule and connect directly to the STM32 drivers' ports: an MPU-6050 IMU on
`Stm32I2cDriver` (I2C1), a BMP280 barometer on `Stm32SpiDriver` (SPI5), and an
Rfm9X LoRa radio on `Stm32SpiDriver` (SPI5) plus `Stm32GpioDriver` for its
chip-select and reset lines.

## Configuring which hardware ports are enabled

Every STM32 driver (`Stm32UartDriver`, `Stm32GpioDriver`, `Stm32I2cDriver`,
`Stm32SpiDriver`, `STM32Timer`) reads
which peripheral instance it's allowed to use from
`Stm32Config.hpp` — a `#define`-per-instance file (e.g. `I2C1_INSTANCE`,
`TIM2_INSTANCE`) that keeps a driver from touching a peripheral your board's
`.ioc` never actually configured. The library ships a default copy at
`lib/fprime-stm32/fprime-stm32/Drv/config/Stm32Config.hpp`; this project overrides it with
its own copy at `FprimeStm32BaremetalReference/config/fprime-stm32/Stm32Config.hpp`
(via `settings.ini`'s `config_directory`) to match this board's real wiring.
When starting a new project from this reference, edit the override copy, not
the library's default. Selecting a disabled instance in a driver's `open()`
call is treated as a build-time mistake and fails a `FW_ASSERT`, not a
runtime condition to recover from — see each sensor's `docs/sdd.md` for the
exact enable-then-select steps.

## Build

The project uses the GNU Arm Embedded toolchain and the `stm32h7` F´ platform,
which `settings.ini` sets as `default_toolchain`. From the project root:

```shell
source fprime-venv/bin/activate
fprime-util generate -f
fprime-util build --all -j"$(nproc)"
```

## ReferenceDeployment

The deployment runs without threads or an operating system. Its main loop:

1. Initializes the hardware platform, the TIM2 scheduling tick, and the RTC.
2. Configures the generated topology.
3. Triggers the configured rate-group schedule.
4. Calls `Os::Baremetal::TaskRunner::runAll()` to execute one cooperative
   dispatch step for every registered active component.

Commands, telemetry, events, and file services are handled by components and
their fixed queues. `Stm32::Stm32RtcDriver` supplies the deployment time;
`RadioReference` continues to use `Svc::OsTime`. `SET_TIME` executes
synchronously and may block the cooperative executive for up to four
one-second HAL waits on an RTC fault, assuming the HAL tick is running. It
must not be called with interrupts masked.

The RTC uses the 32.768 kHz LSE oscillator with prescalers 127 and 255.
Changing an existing RTC clock selection resets the backup domain, including
the calendar and synchronization marker. The current H753 evaluation board
has no installed coin cell, so time is not retained across loss of board power;
LSE alone does not provide backup power. After a cold boot, set the time before
relying on synchronized timestamps. On RTC clock or calendar initialization
failure, startup continues without opening the driver: time reads return
`TB_NONE` and zero. There is no automatic startup alarm; a subsequent
`SET_TIME` is rejected with a `RtcNotInitialized` warning event.

Do not run a command sequence across a `SET_TIME` or
`EPOCHOFFSETUNIXSEC_PRM_SET` operation: either can change or step the time
used by sequence timers. This is an operational restriction, not a runtime
interlock. An epoch offset greater than the RTC's current UTC value clamps
reported seconds to zero, which can prevent relative waits from expiring.
Synchronize the clock and ensure the offset does not exceed RTC UTC before
starting sequences.

CubeMX regeneration can overwrite the project-specific changes outside
`USER CODE` blocks in `Hardware/stm32h753_hal/Core/Src/rtc.c` and
`Core/Inc/rtc.h`. Preserve the status-returning initialization, its
pre-HAL peripheral clock configuration, and the nonfatal failure paths when
regenerating. `fprime-stm32 sync` alone does not restore those changes.

The deployment also initializes the bare-metal MicroFs service with a bounded
configuration. The current MicroFs implementation recognizes `/bin<N>/file<M>`
paths; persistent parameter and file support for the framework's standard paths
remains future work.

### RFM9x radio echo test

With both boards powered off, connect a 915 MHz RFM9x breakout to the STM32
SPI5 signals PF7 (SCK), PF8 (MISO), PF9 (MOSI), PK0 (CS), and PK2 (RST),
plus a suitable 3.3 V supply and common ground. PK0 and PK2 are LCD pins;
do not use the LCD with this wiring. SPI5 is shared with the BMP280 on PF6
chip select. Install a 915 MHz antenna before transmitting and use settings
permitted in your location. See the SAMD reference project's RFM9x instructions
for its separate breakout wiring (its control pin drives EN, not RST).

The STM32 starts at **915 MHz, SF7, 125 kHz, coding rate 4/5, and 13 dBm**,
matching the SAMD echo deployment. The STM32 frequency fallback is configured
in `Components/RadioTest/RadioTest.fpp`; an existing parameter-database value
takes precedence. The other profile values are the Rfm9X manager defaults.
Parameter SET commands can change the running profile; any subsequently loaded
saved values must match the peer. MicroFs is RAM-backed, so settings do not
survive a power cycle.

UART remains the GDS link; the radio carries raw packets, not F Prime frames.
After both radios report `RadioReady`, send `ReferenceDeployment.radioTest.SEND_STRING`
from the STM32 GDS with a nonempty printable ASCII payload of at most 16
characters (the deployment's command-string limit). The SAMD echoes the
payload. The STM32 reports it in `ReferenceDeployment.radioTest.ReplySegment` events, with byte
offset and total length, and returns the receive buffer without transmitting
again. Longer received packets are displayed in 32-byte segments; nonprintable
bytes are displayed as `.`. `PacketsTransmitted`, `PacketsReceived`,
`RadioState`, and warning events help diagnose failures. Wait for the reply
before sending another test packet. A successful command means that the
payload was submitted to the radio, not that RF transmission completed.
The radio's local queue may defer it while busy.

The simulated radio round-trip tests can be run with:

```shell
fprime-venv/bin/fprime-util generate --ut native
fprime-venv/bin/cmake --build build-fprime-automatic-native-ut \
    --target FprimeStm32BaremetalReference_Components_RadioTest_ut_exe
fprime-venv/bin/ctest --test-dir build-fprime-automatic-native-ut --output-on-failure \
    -R '^FprimeStm32BaremetalReference_Components_RadioTest_ut_exe$'
```

These tests do not replace an over-the-air test with the two physical boards.

An external NUCLEO-F401RE gateway sketch (plain CubeMX C, no F´) exists at
[Iva-L/RadioGateway](https://github.com/Iva-L/RadioGateway) as an optional
demo peer for over-the-air experiments. It is **not part of this project or
this release** and is not a deliverable.

The radio's transmit gate uses the most recently read `SignalDetected` bit
and existing holdoffs; it waits for a successful status read after startup,
reset, reconfiguration, or a status-read error. `RxOngoing` alone does not
block a send because it was observed set on an idle receiver. This is a
best-effort check, not a collision-free channel assessment, listen-before-talk
implementation, or regulatory compliance mechanism.

SPI5 retains its idle clock level between transfers, including transactions
for the BMP280 on the shared bus. Supply the radio from a stable source able
to support its transmit current; a power dip can cause a transmit fault.

## Static memory contract

The deployment is designed to avoid dynamic allocation after initialization.
`Os_Baremetal_OverrideNewDelete` routes C++ allocations through a fixed
bootstrap pool during startup. The pool is locked after topology initialization,
so an allocation request during cyclic execution asserts instead of silently
growing an unbounded heap.

The deployment also wraps `malloc`, `calloc`, `realloc`, and `free` at link time.
`malloc` uses the same bootstrap pool to support toolchain allocations that can
occur before `main()`. The other C heap entry points assert when used.

The reference linker script separates CPU-only state from DMA-visible storage:

| Region | Capacity |
| --- | ---: |
| `FLASH` | 2 MiB |
| `AXI_SRAM` | 512 KiB |
| `DTCM_RAM` | 128 KiB |

The figures below were re-measured on **December 8, 2026** :

**`ReferenceDeployment`**

| Region | Used | Capacity | Used % | Free |
| --- | ---: | ---: | ---: | ---: |
| `FLASH` | 800,420 B | 2,097,152 B | 38.2% | 1,296,732 B |
| `AXI_SRAM` | 245,500 B | 524,288 B | 46.8% | 278,788 B |
| `DTCM_RAM` | 8,864 B | 131,072 B | 6.8% | 122,208 B |

**`RadioReference`** (first figures ever recorded for this deployment)

| Region | Used | Capacity | Used % | Free |
| --- | ---: | ---: | ---: | ---: |
| `FLASH` | 716,300 B | 2,097,152 B | 34.2% | 1,380,852 B |
| `AXI_SRAM` | 244,296 B | 524,288 B | 46.6% | 279,992 B |
| `DTCM_RAM` | 8,864 B | 131,072 B | 6.8% | 122,208 B |

`RadioReference` is about 84 KiB smaller in flash, consistent with its leaner
subtopology set — no MPU-6050 or BMP280, and `ComCcsds.FramingSubtopology`
instead of the full `ComCcsds.Subtopology`. `DTCM_RAM` is byte-identical
across both: that region holds only the interrupt-path state and the
stack/heap reservation, neither of which varies with the component set.

The bootstrap pool is now a **verified static figure**, not a carried-over
runtime count. The `staticHeapPool` symbol is present in both ELFs at size
`0x20000` = **131,072 bytes**, matching `FPRIME_STM32_BOOTSTRAP_POOL_SIZE` in
`lib/fprime-stm32/cmake/platform/stm32h7.cmake:9`. It is reserved in `.bss`,
so it accounts for roughly **half of all `AXI_SRAM` usage** in both
deployments — the single largest consumer by a wide margin. How much of it is
actually occupied after topology setup remains a runtime question that needs a
live board to answer.

`baremetal-size` is a console script of the `baremetal-size` package declared
in `lib/fprime-baremetal/setup.py`. It is in no `requirements.txt`; install it
with `pip install -e lib/fprime-baremetal` inside the venv. Note that its
component-size pass currently crashes on `RadioReference`
(`CalledProcessError` from an internal `grep ' B '` that matches nothing), so
the region figures above were taken with `arm-none-eabi-size` directly.

The reduced framework configuration in `config/` keeps queue depths, telemetry
hash tables, command tables, and file catalog capacity proportional to this
deployment's actual component set.

## Validation status

`ReferenceDeployment` has been flashed to and run on the physical
STM32H753XI-EVAL2 board. The complete topology has reached `main()`, completed
setup, and run with cooperative dispatch enabled. Recorded validation includes:

- No assertion, abort, exit, HardFault, BusFault, or fatal-handler hits during
  the endurance runs.
- The on-board LED (PF10), driven exclusively through `Stm32::Stm32GpioDriver`
  (no application code touches `HAL_GPIO_*` directly), confirmed blinking
  end-to-end via a GDS-based integration test rather than manual register
  polling.
- All registered active-component queues created and dispatched successfully.
- The USART1 DMA ground link exercised with command, telemetry, and event
  traffic through `fprime-gds`.
- `Stm32::Stm32I2cDriver` (I2C1, blocking/polled) driving a real MPU-6050 IMU
  through `fprime-sensors`' `MpuImu.ImuManager` component, wired directly to
  the driver's `Drv.I2c` ports with no adapter — accel/gyro telemetry and
  range/error events confirmed streaming correctly through `fprime-gds`.

Detailed board pin mappings, clock initialization, DMA cache requirements,
driver behavior, hardware measurements, and the remaining STM32 soak tests are
documented in [`lib/fprime-stm32/README.md`](lib/fprime-stm32/README.md).

## Further documentation

Project-specific reference material lives next to the code it describes:

- [`FprimeStm32BaremetalReference/Hardware/docs/pin-bus-map.md`](FprimeStm32BaremetalReference/Hardware/docs/pin-bus-map.md)
  — board pin and bus assignments.
- [`FprimeStm32BaremetalReference/Deployments/docs/comms-architecture.md`](FprimeStm32BaremetalReference/Deployments/docs/comms-architecture.md)
  — the communication path shared by both deployments.
- [`FprimeStm32BaremetalReference/config/docs/buffer-sizing.md`](FprimeStm32BaremetalReference/config/docs/buffer-sizing.md)
  — how the reduced framework configuration's queue and buffer sizes were
  chosen.
- [`FprimeStm32BaremetalReference/Deployments/RadioReference/README.md`](FprimeStm32BaremetalReference/Deployments/RadioReference/README.md)
  — the LoRa-ground-link deployment.
- [`CHANGELOG.md`](CHANGELOG.md).

Per-component design documents are the `docs/sdd.md` beside each component, in
this project and in the `lib/fprime-stm32`, `lib/fprime-baremetal`, and
`lib/fprime-sensors` submodules.

## Testing

Validation includes:

- The board RTC initialization can also be tested with host HAL stubs:

  ```shell
  test_bin="$(mktemp)"
  cc -std=c11 -Wall -Wextra -Werror -D__RTC_H__ \
    -include FprimeStm32BaremetalReference/Hardware/test/rtc_init/hal_stub.h \
    -I FprimeStm32BaremetalReference/Hardware/stm32h753_hal/Core/Inc \
    FprimeStm32BaremetalReference/Hardware/stm32h753_hal/Core/Src/rtc.c \
    FprimeStm32BaremetalReference/Hardware/test/rtc_init/test_rtc_init.c \
    -o "$test_bin" && "$test_bin"
  rm "$test_bin"
  ```

- **Host unit tests** (`fprime-util check`, run from a component's own
  directory): every STM32 driver under `lib/fprime-stm32/fprime-stm32/Drv/`
  splits into a hardware-independent implementation and a thin HAL boundary
  that's swapped for a stub on the host, so all six drivers —
  `Stm32GpioDriver`, `Stm32I2cDriver`, `Stm32SpiDriver`, `Stm32UartDriver`,
  `STM32Timer`, and `Stm32RtcDriver` — get GTest coverage without an ARM toolchain. See
  ["Host unit testing"](lib/fprime-stm32/README.md#host-unit-testing-fprime-util-check)
  in `lib/fprime-stm32/README.md` for the pattern.

  A testing build cache must be generated once before `fprime-util check` will
  run, and CI adds `--coverage`:

  ```shell
  source fprime-venv/bin/activate
  fprime-util generate --ut
  cd lib/fprime-stm32/fprime-stm32/Drv/STM32I2cDriver && fprime-util check --coverage
  ```

  `.github/workflows/ci.yml` runs this over seven modules:
  `FprimeStm32BaremetalReference/Components/Led` and all six drivers.
- **Hardware-in-the-loop integration tests** (`pytest` + the F´ GDS
  Integration Test API, against the real board): tests including
  `rtc_integration_tests.py` drive commands over the live ground link and
  assert on the resulting events/telemetry.

For a manually dispatched HIL workflow, the `integration_tests` input selects
space-separated paths from the downloaded `int/` directory, for example
`int/smoke_integration_tests.py int/imu_manager_integration_tests.py`.
Use `int/` to run the full suite. If omitted, the dispatch runs the smoke,
IMU manager, BMP manager, and RTC tests; push, pull request, and scheduled runs
continue to run the full suite. Callers such as `nasa/fprime` can pass this
input in their workflow dispatch.

## Current follow-up work

- Re-verify the bootstrap-pool usage figure live on hardware (it's a runtime
  allocation count, not a static section size, so the host-only
  `baremetal-size` re-measurement above couldn't refresh it).
- Repeat the extended ground-link and GDS soak at the corrected system clock.
- Validate TIM2 rollover, interrupt masking, and long-duration stability.
- Continue hardware-in-the-loop automation for the STM32 target.
- Add persistent file support for the MicroFs-backed services.
- Run the full I2C exit-criterion soak (1,000-iteration read at 400 kHz with
  explicit event evidence for every injected error path — NACK, timeout, bus
  error), not just confirmed-working normal operation.
- Write a `docs/sdd.md` for `Components/RadioTest` and for both deployments'
  `Top` modules; none exists today.
- When adding another `fprime-sensors` family, register only its
  `Types`/`Ports`/`Components` directly in
  `CMakeLists.txt` — don't add the whole library via `library_locations` or
  that family's own top-level `CMakeLists.txt`. Both pull in that family's
  bundled example `Subtopology`, which hardcodes a `Drv.Linux*Driver` type
  that doesn't exist in the fpp model on `stm32h7` and breaks the build. See
  `lib/fprime-stm32/README.md`'s "Adding a sensor" section for the exact
  pattern already used for `MpuImu`.

## Ground data system: `fprime-gds` or `fprime-yamcs`

With the board flashed and running, either ground tool talks to it over the
same live UART link — both read their flags from the `fprime-gds.yml` file
at the project root, so the only difference is which command you run.

`fprime-gds` is F´'s development/test GDS: a single-session developer
console for exercising commands, telemetry, and events while iterating on
hardware and flight software.

```shell
source fprime-venv/bin/activate
fprime-gds
```

`lib/fprime-yamcs` is a submodule of [YAMCS](https://yamcs.org/), a full
mission control system with a persistent telemetry/event archive, alarms,
and multi-user operations support — the ground system this project graduates
to once it needs operations-grade ground support rather than a developer's
test console. It's a drop-in replacement for `fprime-gds` on the
command/telemetry path, including automatic dictionary-to-XTCE conversion
and an F´-flavored severity-colored Events page. See
[`lib/fprime-yamcs/README.md`](lib/fprime-yamcs/README.md) for the full
option set.

```shell
source fprime-venv/bin/activate
fprime-yamcs
```
