# Pin and Bus Map

Every value here is taken from this project's CubeMX output under
`Hardware/stm32h753_hal/` or from the topology `open()` calls that configure
the drivers. Nothing is taken from the board schematic or a datasheet.

Board MCU: STM32H753XI (`Hardware/stm32h753_hal/STM32H753xx_FLASH.ld`,
`startup_stm32h753xx.s`). Both deployments are
`restrict_platforms(stm32h7)` (`*/CMakeLists.txt:10`).

## Pin assignments

| Signal | Pin | Source |
|---|---|---|
| SPI5 SCK | PF7 | `Core/Src/spi.c:100-109` (`GPIO_AF5_SPI5`) |
| SPI5 MISO | PF8 | `Core/Src/spi.c:100-109` |
| SPI5 MOSI | PF9 | `Core/Src/spi.c:100-109` |
| RFM9X chip select | PK0 | `ReferenceDeploymentTopology.cpp:111`, `RadioReferenceTopology.cpp:112`; configured `Core/Src/gpio.c:460-465` |
| RFM9X NRESET | PK2 | `ReferenceDeploymentTopology.cpp:115`, `RadioReferenceTopology.cpp:118`; configured `Core/Src/gpio.c:460-465` |
| BMP280 chip select | PF6 | `ReferenceDeploymentTopology.cpp:91` (`ReferenceDeployment` only) |
| LED1 | PF10 | `LED1_RGB_Pin` (`Core/Inc/main.h:230-231`); opened `ReferenceDeploymentTopology.cpp:83`, `RadioReferenceTopology.cpp:101` |
| USART1 TX | PB14 | `Core/Src/usart.c:100-110` (`GPIO_AF4_USART1`), labelled `RS232_TX_Pin` (`main.h:366-367`) |
| USART1 RX | PB15 | `Core/Src/usart.c:100-110`, labelled `RS_232RX_Pin` (`main.h:338-339`) |

PK0 and PK2 are driven as plain push-pull GPIO outputs
(`GPIO_MODE_OUTPUT_PP`, `gpio.c:459-465`), with PK0 initialized high and
PK2 initialized low (`gpio.c:211`, `:214`).

### PK0/PK2 and the LCD connector

PK0 and PK2 are **not** LTDC-assigned in the current `.ioc`. The LTDC pins
on port K are PK3–PK7, configured with `GPIO_AF14_LTDC` at `gpio.c:249-255`
(`LCD_B4_Pin = GPIO_PIN_3` and `LCD_B7_Pin = GPIO_PIN_6`, `main.h:122-125`).
PK0 and PK2 are ordinary GPIO on the same port as the LCD connector. The
root README's phrasing that they "are LCD pins" is directionally right about
the conflict with the LCD connector but imprecise about the pin assignment.

## SPI5 configuration

From `Core/Src/spi.c:42-63`:

| Setting | Value |
|---|---|
| Mode | `SPI_MODE_MASTER` |
| Direction | `SPI_DIRECTION_2LINES` |
| Data size | `SPI_DATASIZE_8BIT` |
| Clock polarity / phase | `SPI_POLARITY_LOW` + `SPI_PHASE_1EDGE` (SPI mode 0) |
| NSS | `SPI_NSS_SOFT` |
| Baud rate prescaler | `SPI_BAUDRATEPRESCALER_32` |
| First bit | `SPI_FIRSTBIT_MSB` |
| CRC | `SPI_CRCCALCULATION_DISABLE` |
| Master keep IO state | `SPI_MASTER_KEEP_IO_STATE_ENABLE` (`spi.c:62`; re-applied in MspInit at `spi.c:83`) |

Peripheral clock source is `RCC_SPI45CLKSOURCE_D2PCLK1` (`spi.c:89`).

The effective bit rate is **3.75 MHz**, derived from the configured clock tree
rather than measured:

| Stage | Value | Source |
| --- | ---: | --- |
| HSE | 25 MHz | `stm32h7xx_hal_conf.h:109` |
| SYSCLK (PLLM 5 / PLLN 192 / DIVP1 2) | 480 MHz | `stm32h7_clock.c:26-48` |
| HCLK (`RCC_HCLK_DIV2`) | 240 MHz | `stm32h7_clock.c:46` |
| D2PCLK1 / APB1 (`RCC_APB1_DIV2`) | 120 MHz | `stm32h7_clock.c:48` |
| SPI5 (`SPI_BAUDRATEPRESCALER_32`) | **3.75 MHz** | `spi.c:49` |

The prescaler was selected for the **BMP280**, which is the binding constraint
on this bus; the SX1276/8 tolerates the resulting rate with margin. Note this
is a computed figure — nothing in the repository records a scope-verified line
frequency, and the division chain above is the only grounding for it.

### Chip select must be a software-driven GPIO

SPI5 is configured with `NSS = SPI_NSS_SOFT` (`spi.c:48`), and hardware NSS
pulsing is disabled (`NSSPMode = SPI_NSS_PULSE_DISABLE`, `spi.c:55`). Every
device on this bus is selected by a GPIO that the driver toggles around the
transfer: `Stm32SpiDriver::open()` takes the CS port and pin as arguments
(`ReferenceDeploymentTopology.cpp:91`, `:111`), and the driver asserts and
releases it itself around each transfer
(`Stm32SpiDriverCommon.cpp:82-84`).

This is a hardware-integration requirement, not a preference: **CS must be
wired to a free GPIO, not to the SPI peripheral's hardware NSS pin.** It is
what makes more than one device per bus possible — two `Stm32SpiDriver`
instances on the same `SpiInstance` with different CS GPIOs is the supported
multi-device pattern (`config/fprime-sensors/Rfm9XSubtopologyConfig.fpp:6-10`).

## Clock tree

From `Hardware/config/src/stm32h7_clock.c:22-48`:

- Oscillator: HSE (`RCC_OSCILLATORTYPE_HSE`), 25 MHz per
  `HSE_VALUE (25000000UL)` in `Core/Inc/stm32h7xx_hal_conf.h:109` and
  `RCC.HSE_VALUE=25000000` in `stm32h753_hal.ioc:1053`
- PLL1: `PLLM = 5`, `PLLN = 192`, `PLLP = 2` (also `PLLQ = 2`, `PLLR = 2`)
- SYSCLK source: PLL1, `SYSCLKDivider = RCC_SYSCLK_DIV1`
- AHB: `RCC_HCLK_DIV2`
- APB1/APB2/APB3/APB4: `DIV2`

`Main.cpp` calls `FprimeStm32_ClockInit()` then `Stm32_Tim2ClockInit()`
before `Os::init()` (`RadioReference/Main.cpp:25-26`).

## DMA and interrupts

Streams, from `Core/Src/spi.c` and `Core/Src/usart.c`, with handlers in
`Core/Src/stm32h7xx_it.c`:

| Peripheral | Stream | Handler |
|---|---|---|
| USART1 TX | `DMA1_Stream0` | `stm32h7xx_it.c:210-215` |
| USART1 RX | `DMA1_Stream1` | `stm32h7xx_it.c:224-229` |
| SPI5 RX | `DMA1_Stream2` | `stm32h7xx_it.c:238-243` |
| SPI5 TX | `DMA1_Stream3` | `stm32h7xx_it.c:252-257` |

Other handlers present: `TIM2_IRQHandler` (`:266`), `USART1_IRQHandler`
(`:280`), `SPI5_IRQHandler` (`:294`). NVIC priority for all four DMA
streams is `(0, 0)` (`Core/Src/dma.c:47-56`).

There are **no** `EXTI*_IRQHandler` functions in `stm32h7xx_it.c`. The only
EXTI line configured in the `.ioc` is PI8 / `MFX_IRQOUT`
(`stm32h753_hal.ioc:880-883`, `SH.GPXTI8.0=GPIO_EXTI8` at `:1220`), the
board's I2C expander; it is pre-existing and has no generated handler. The
RFM9X is polled, not interrupt-driven — see
[`Deployments/docs/comms-architecture.md`](../../Deployments/docs/comms-architecture.md).

## USART1

115200 8N1, grounded in three places that must agree:

- `Core/Src/usart.c:44-47` — `BaudRate = 115200`,
  `UART_WORDLENGTH_8B`, `UART_STOPBITS_1`, `UART_PARITY_NONE`
  (also `UART_MODE_TX_RX`, no hardware flow control)
- `ReferenceDeploymentTopology.cpp:32` — `BAUD_RATE = 115200`, passed to
  `comDriver.open()` at `:75-77`
- `RadioReferenceTopology.cpp:96` — `comDriver.open(..., 115200)`

Peripheral clock source is `RCC_USART16CLKSOURCE_D2PCLK2` (`usart.c:90`).

USART1 reaches the host through the **STLINK-V3E virtual COM port via CN23**, so
`/dev/ttyACM0` (root `fprime-gds.yml:13`) enumerates from the ST-LINK itself —
no external USB-serial adapter is involved. The log string at
`RadioReferenceTopology.cpp:98` is therefore correct.

Be aware that the CubeMX project labels PB14/PB15 as
`RS232_TX [ST3241EBPR_T2IN]` and `RS_232RX [ST3241EBPR_R3OUT]`
(`stm32h753_hal.ioc:388-397`), naming inherited from the board template. Those
labels describe an RS-232 transceiver path that this configuration does not
use; do not treat them as the active wiring.

## SPI5 is a shared bus in `ReferenceDeployment`

In `ReferenceDeployment` two driver instances share SPI5:

| Device | CS | Transfer mode | Scheduled |
|---|---|---|---|
| BMP280 (`Bmp280.bmpDriver`) | PF6 | `POLLED` | `bmpManager.run` at 1 Hz (`topology.fpp:128`) |
| RFM9X (`Rfm9X.spiDriver`) | PK0 | `DMA` | `rfm9XManager.run` at 100 Hz (`topology.fpp:144`) |

`RadioReference` opens only the RFM9X on SPI5, so the bus is not shared
there.

### How the sharing is actually arbitrated

There is **no cross-instance lock.** `Stm32SpiDriver::lock()` is the
autocoder-generated per-instance guarded-port mutex
(`m_guardedPortMutex`, `Stm32SpiDriverComponentAc.hpp:476`, `:619`); it
serializes calls into one component instance and does not exclude the
sibling instance on the same peripheral. The only thing either path checks
about the other is `hwIsBusy()`, and the two paths react to it differently:

- **DMA path rejects.** `spiWriteReadAsync_handler` returns
  `SPI_OTHER_ERR` immediately if `hwIsBusy()`
  (`Stm32SpiDriverCommon.cpp:131-134`).
- **POLLED path waits, then proceeds anyway.** `SpiWriteRead_handler`
  busy-waits on `hwIsBusy()` up to `m_timeoutMs`, then `break`s out of the
  wait loop and performs the transfer regardless
  (`Stm32SpiDriverCommon.cpp:68-80`, falling through to `:82`). The
  timeout is 100 ms as opened by both deployments
  (`ReferenceDeploymentTopology.cpp:91-92`, `:111`); the driver's own
  default is 10 ms (`Stm32SpiDriverCommon.cpp:26`).

The real protection is cooperative scheduling, not mutual exclusion: each
manager performs one bounded SPI step per `run` call, the BMP280 at 1 Hz and
the radio at 100 Hz, under a single-threaded cyclic executive that drains
in-flight DMA via `poll()` each pass (`ReferenceDeployment/Main.cpp:43-53`).

### Status of the polled timeout path: accepted risk

The timeout-then-proceed branch (`Stm32SpiDriverCommon.cpp:68-80`) is **not
claimed to be unreachable**. It is an accepted risk with a known trigger and a
known failure mode:

| | |
| --- | --- |
| **Trigger** | An RFM9X DMA transfer stalls for longer than the BMP280 driver's 100 ms timeout. |
| **Effect** | The busy-wait expires, `break`s, and the BMP280 transfer proceeds on a bus that is still active — two chip selects may be asserted at once, corrupting both transfers. |
| **Mitigation** | None in software. No cross-instance lock exists; `hwIsBusy()` is the only interlock, and on this path its result is advisory. |
| **Why accepted** | The cooperative schedule above makes a 100 ms stall improbable, and the consequence is corrupted sensor/radio data rather than a safety event. |

If this bus ever carries a third device, or either manager gains an unbounded
SPI step, revisit this — the cooperative-scheduling argument is what keeps the
window closed, and it is a property of the current topology, not of the driver.
