# Changelog

All notable changes to this project are recorded here. The project has no git
tags and no version string in `CMakeLists.txt` or `settings.ini`, so the first
release section is unnumbered.

## [Unreleased]

Covers the full history of the project to date: 256 commits on `devel`, from
`be848fe` (2026-08-24, initial F´ project generation) through `5b830fe`
(2026-12-07).

Note on commit references: a merge-forward of the pre-submodule-split line
(`ad15797`, "Merge int-tests into master: supersede the pre-submodule-split
line") left several changes present under two hashes (for example `31c9c10`
and `222796f`, `aa57b0d` and `aff2059`, `685bf88` and `6ae7f87`, `f3a538c`
and `b08aa9e`). Each such change is listed once below, under the hash that
`devel` reaches first. Most of the history was pushed directly to branches;
pull-request numbers are cited only where a squash subject or merge commit
records one.

### Added

#### Bare-metal OSAL port (`Os::Baremetal` on STM32H7)

- STM32H7 OSAL delegates for `Os::Task`, `Os::Mutex`, and `Os::RawTime`
  (`6343f8d`).
- TIM2-backed 1 MHz free-running microsecond clock replacing millisecond
  `HAL_GetTick()` resolution for `Os::RawTime`, with an interrupt-driven
  overflow counter and a race-safe double-read 64-bit assembly (`938fb66`).
- `Os::Queue` bare-metal implementation — a single-threaded, `PRIMASK`-guarded
  fixed-depth FIFO ring buffer — selected by the `stm32h7` platform in place of
  the previously linked no-op `Os_Queue_Stub` (`8a1fd2d`).
- Fixed-pool bootstrap allocator for the initialization-time allocations the
  topology makes before the pool is locked (`072e8d9`).
- C-level heap wrappers (`malloc`, `calloc`, `realloc`, `free`) enforcing the
  zero-dynamic-allocation contract after initialization (`5433d09`).
- DTCM BSS zero-initialization in startup assembly, a `.dtcm_bss` linker
  section, a `PlatformMemory` header, and the STM32H753 memory configuration
  (`5001e69`, `b1a98af`, `f1f6969`).
- `Main.cpp` bare-metal cyclic executive: `HAL_Init()`, topology setup, a
  rate-group `CycleIn` trigger, and `Os::Baremetal::TaskRunner::runAll()`
  cooperative dispatch, with `TaskRunner` registration wired in CMake
  (`fc87574`).

#### STM32 drivers (`lib/fprime-stm32`)

- `Stm32UartDriver`: USART1 DMA TX/RX with interrupt handler, telemetry and
  events (`389202b`, `5f6a714`); `UartDriverConfig` constants (`095359b`);
  `open()` returning `Fw::Success` (`c0769c7`); IRQ-priority parameters
  (`7092aeb`); configurable USART/UART instance (`4247222`); multiple-instance
  support (`33ce818`).
- `Stm32GpioDriver`: initial component (`af2c37b`); `Fw::Direction` enum
  (`8747cf2`); status-returning `open()` (`f336310`); multiple-instance support
  (`06f119a`).
- `STM32Timer`: driver component and topology integration (`1ce5701`,
  `39f70cf`); `Drv` → `Stm32` namespace move (`6cfb455`); user-configurable TIM
  instance (`f36fb52`).
- `Stm32I2cDriver`: initial blocking/polled implementation (`73b2b27`);
  configurable instance and bus speed (`e722f4e`); 400 kHz Fast mode
  (`4317f7d`) and Fast-mode-Plus timing (`b23dd5b`); `PortOpened` event
  (`7cdbb87`); configurable instances (`1de63dd`); multiple-instance support
  (`2f8d579`); host unit tests (`b921d9e`).
- `Stm32SpiDriver`: blocking/polled implementation (`7b95d90`); SPI instances in
  `Stm32Config.hpp` (`a365156`); host unit tests (`7997e57`); SPI5 NSSP mode
  disabled in the CubeMX `.ioc` and `spi.c` (`68c05e4`); GPIO/SPI configuration
  rework (`8b66cd5`); BMP280 SPI driver initialization in the topology
  (`b1b0381`).
- Driver `Stub` files made configurable (`410a35b`) and `restrict_platforms`
  added for the STM32H7 family (`279de07`).

#### Rfm9X LoRa radio

- Rfm9X integration and sensor-driver work, including the `RadioTest`
  component and its simulated round-trip unit tests (`ec84deb`, PR #38).
- `RadioReference` deployment — a second registered STM32H7 deployment whose
  `ComCcsds.FramingSubtopology` boundary is wired to `Rfm9X.rfm9XManager`
  rather than to the UART ground link — plus configuration updates (`5b830fe`,
  PR #39).
- The upstream `Rfm9X` component this depends on lands in `lib/fprime-sensors`
  at `e6e8897` (PR #28 of that repository).

#### Deployments and project layout

- `ReferenceDeployment` module (`e86af34`).
- Namespace settled on `FprimeStm32BaremetalReference` (`164a0a8`, `aa57b0d`).
- `Deployments/` CMake wiring (`64c8c4a`), with a file-ordering fix
  (`31c9c10`).
- `config/` moved to the project root and then under the top namespace
  (`55bcda4`, `0494cdd`).
- MPU-6050 IMU wired through the `MpuImu` sensor subtopology (`c1d5a46`) and
  BMP280 wired into the `ReferenceDeployment` topology (`35d89ad`).

#### Hardware-in-the-loop CI

- Initial `ci.yml` and `format.yml` workflows (`d3b54dc`), later extended with
  host unit tests and coverage collection (`658f37e`, `f2ebdee`).
- Initial `hil.yml` HIL workflow (`6e4f891`), moved to the self-hosted
  `baremetal` runner (`85012cb`).
- Integration tests for the BMP280, the MPU-6050, and a smoke suite
  (`451d35d`), with pytest configuration (`a088c9b`).
- GPIO fault-injection and thermal test suites, and a redesign of `hil.yml`
  around a remote dispatcher with a `hil-hardware` approval environment
  (`256e246`, PR #32).
- `integration_tests` workflow input for selecting test paths under `int/`
  (`54b9646`, PR #34).
- Dynamic sensor-response modeling in the thermal integration tests
  (`971dad4`, PR #37).
- Registration of this repository for `nasa/fprime` external CI dispatch, via
  the `stm32-baremetal` entry in `.github/actions/ext-ci/manifest.json` and a
  line in `docs/user-manual/framework/supported-platforms.md` — upstream commit
  `99cbdbd490`, PR nasa/fprime#6378, 2026-11-12.

#### Ground data system

- `fprime-gds.yml` configuration file at the project root (`ae8b2d8`).
- YAMCS as an alternative ground data system via the `lib/fprime-yamcs`
  submodule (`89f1924`, PR #30), with runtime data and cache directories
  ignored (`5538649`).

### Changed

- `lib/fprime-stm32` extracted into its own library directory and later into a
  submodule (`b811ac9`, `f387a00`).
- `./cmake` moved into `lib/fprime-stm32` (`53510af`).
- Vendor HAL libraries moved into their own namespace and then removed from the
  STM32 library (`ca3d44b`, `95a95c2`).
- UART, Timer, and GPIO drivers refactored to split a hardware-independent
  implementation from a thin HAL boundary, eliminating the STM HAL/CMSIS
  dependency so `fprime-util check` builds natively on the host (`7449ce7`,
  `7967a39`, `29391e3`).
- Driver availability checked from CMake (`4c4f5d7`).
- `fprime-stm32-cli` tool and its CMake wiring added (`faa824e`, `7d5409b`)
  with CMake-wiring unit tests (`2d968de`).
- F´ framework updated to 4.4.1 (`944343e`) and then to `devel` (`9a88b37`,
  PR #35).
- Python virtual environment set up for F´ tool installation (`611dce0`).
- `settings.ini`: `default_platform` renamed to `default_toolchain` (`b07a5cd`).
- `Svc.ChronoTime` replaced with `Svc.OsTime` as the deployment time source;
  the instance was renamed `chronoTime` → `osTime` (`01ccd83`).

### Fixed

Twelve distinct root-caused defects are recorded in this history. The
descriptions below come from the hardware-bring-up records in the then-current
`Checklist.md`, which was later moved out of the repository (`1c4483b`).

First boot, 2026-08-31 (`8a1fd2d`):

1. Premature `malloc()` before `main()` — libstdc++'s exception-handling
   emergency pool calls raw `malloc(1088)` from a global constructor during
   `__libc_init_array()`, before the bootstrap allocator is locked. The old
   `__wrap_malloc` asserted unconditionally, so startup reached `_exit`.
   `__wrap_malloc` now forwards to the bootstrap pool during the pre-lock
   window and asserts only afterwards.
2. `Os::Queue` never implemented for bare-metal — the `stm32h7` platform chose
   `Os_Queue_Stub`, so every queued component's `Os::Queue::create()` silently
   failed and `Svc::CommandDispatcher::init()` asserted. Fixed by implementing
   `Os_Queue_Stm32` and selecting it from the platform file.

ISR linking, allocator sizing, and time source, 2026-09-01 (`fa528e5`):

3. Real ISR handlers silently discarded by the linker — the startup file's weak
   `Default_Handler` aliases satisfied every vector before `ld` searched
   `libFprimeStm32.a`, so the strong handler definitions in `stm32h7xx_it.c`
   were never extracted. `-Wl,-u` did not help, because object files precede
   archives on the generated link line.
4. Recursive fatal-assert loop from a skipped `setupTopology()` — an
   uninitialized `EventManager` queue asserted, and the assert adapter tried to
   log that assertion through the same queue, recursing to `abort()`. Fixed by
   re-enabling `setupTopology()` in `Main.cpp`.
5. Bootstrap allocator pool exhaustion — the 16 KiB static pool could not hold
   the full topology's queue and buffer allocations; `STATIC_HEAP_POOL_SIZE`
   was raised to 96 KiB.
6. `Svc::ChronoTime` relies on an unimplemented clock —
   `std::chrono::system_clock::now()` has no real-time-clock backing on
   bare-metal newlib and returned an out-of-range `useconds`, asserting in
   `Fw::Time::set()`. Fixed by switching the topology to `Svc.OsTime`, which is
   driven by the TIM2-backed `Os::RawTime` delegate.

MicroFs and `TaskRunner`, 2026-09-02 (`fa528e5`):

7. `Os::Baremetal::MicroFs` never initialized — `Svc::SystemResources`'
   periodic `Os::FileSystem::getFreeSpace("/")` hard-asserted because
   `MicroFsInit()` is not called by the framework and had not been called
   anywhere in the project.
8. A framework defect in `Os::Baremetal::TaskRunner::addTask()` — the new task
   was written to the tail and then a swap-based sort ran from index 0,
   duplicating some table entries and dropping others. A GDB dump of
   `m_task_table` showed 18 entries with six components duplicated and seven
   missing entirely: `CdhCore::tlmSend`, `CdhCore::events`,
   `DataProducts::dpMgr`/`dpWriter`/`dpBufferAccumulator`, and
   `FileHandling::fileManager`/`prmDb`. `CdhCore::tlmSend`'s never-drained
   queue surfaced as an `Os::QueueInterface::FULL` assert in
   `Svc::TlmChanComponentBase::Run_handlerBase`. Fixed with an O(n)
   shift-based insertion so every task is retained exactly once and the table
   stays sorted by descending priority.

USART1 DMA bring-up, 2026-09-02 (`c757202`):

9. D-cache maintenance against an uninitialized cache — an imprecise BusFault
   inside `Stm32::CleanDCacheForDma`'s `DCCMVAC` loop; `SCB->CCR` showed both
   caches disabled and never invalidated since power-on, so clean-by-address
   wrote lines with undefined reset tags back to arbitrary addresses. Fixed by
   enabling both caches at the top of `main()`.
10. Rate groups running 1000x too fast — `RateGroupDriver` divisors are
    relative to the `CycleIn` rate, and `Main.cpp` ticked `CycleIn` every 1 ms
    while the divisors `{1, 2, 4}` assumed a 1 Hz base. Fixed with a 10 ms base
    tick and divisors `{100, 200, 400}`; a 1 ms base is unusable because
    `RateGroupDriver::configure()` asserts that the product of the divisors
    fits `FwSizeType`.
11. `comQueue` too shallow for one `TlmChan` dispatch — `Svc::TlmChan::Run`
    emits one `PktSend` per changed channel in a single dispatch and the
    cooperative executive cannot drain `comQueue` mid-burst;
    `comStatusIn` has no `drop` specifier and asserted. Fixed by raising
    `ComCcsdsConfig.QueueSizes.comQueue` from 16 to 144 and pinning
    `TLMCHAN_MAX_ENTRIES_PER_RUN` to 128, with `STATIC_HEAP_POOL_SIZE` going
    96 → 128 KiB to absorb the growth.
12. TX watchdog shorter than the on-wire time — the driver used a fixed 10 ms
    transaction timeout, but a 1024-byte transfer at 115200 baud 8N1 needs
    ~89 ms, so healthy transfers were aborted mid-flight. Fixed with a
    per-transfer watchdog computed from transfer length and configured baud.

Release-engineering fixes in this section:

- `CMakePresets.json`: the `stm32h7` and `stm32h7-debug` presets pointed
  `CMAKE_TOOLCHAIN_FILE` at `${sourceDir}/cmake/toolchain/stm32h7.cmake`, a
  path that has not existed since `53510af` moved `cmake/` into
  `lib/fprime-stm32`. The presets were never updated, so neither ever
  configured — `build-fprime-stm32h7/CMakeCache.txt` records the missing path
  and the directory contains no `build.ninja`. Both presets now point at
  `lib/fprime-stm32/cmake/toolchain/stm32h7.cmake`. The matching
  `platform/stm32h7.cmake` needs no preset entry: F´ discovers platform files
  by glob over `lib/*/cmake/platform/` (`lib/fprime/cmake/platform/platform.cmake`).
- `.github/workflows/format.yml`: the workflow triggered only on `main` and
  `master`, while all development is on `devel` (137 commits ahead of
  `master`), so `fprime-util format --check` never ran on any project change.
  Retargeted to `devel`.
- `.github/workflows/hil.yml`: the header comment named a dispatching workflow
  `ext-fprime-stm32-baremetal-reference.yml` in `nasa/fprime`. No such file
  exists upstream; dispatch goes through the generic `external-ci.yml` and the
  `stm32-baremetal` entry in `.github/actions/ext-ci/manifest.json`. Comment
  corrected; no workflow logic changed.

### Deprecated

- `.github/workflows/ci.yml` is superseded by `hil.yml`'s
  `cross-compilation` job, which performs the same `stm32h7` cross-build and
  runs six host unit-test modules with `--coverage` (`Components/Led` plus all
  five STM32 drivers) where `ci.yml` runs four (no `STM32I2cDriver`, no
  `STM32SpiDriver`). `ci.yml` also still triggers only on `main`/`master`, so
  it does not run. It is retained pending a decision.

### Known gaps

- No component in this repository has a `docs/checklist.md`; the F´ Component
  Development Checklist close-out pass has been deferred and is not done.
- `Components/RadioTest` has unit tests but no `docs/sdd.md`, and neither
  deployment's `Top` module has one.
- The memory-budget table in `README.md` is dated 2026-09-14 and predates the
  Rfm9X work (`ec84deb`, `5b830fe`). `baremetal-size` is not installed in
  `fprime-venv` and the package declaring it (`lib/fprime-baremetal/setup.py`)
  is in no requirements file, so the figures could not be refreshed.
- All five submodules are pinned to branch heads or post-tag commits; none is
  on a tag. See `RELEASE_CHECKLIST.md`.
