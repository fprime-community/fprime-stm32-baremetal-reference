// ======================================================================
// \title  Main.cpp
// \brief Bare-metal cyclic executive entry point for the RadioReference deployment.
// ======================================================================
#include <fprime-stm32/Allocator/BootstrapAllocator.hpp>
#include <FprimeStm32BaremetalReference/Deployments/RadioReference/Top/RadioReferenceTopology.hpp>
#include <FprimeStm32BaremetalReference/Deployments/RadioReference/Top/RadioReferenceTopologyAc.hpp>

#include <Os/Os.hpp>
#include <fprime-baremetal/Os/TaskRunner/TaskRunner.hpp>
#include <fprime-stm32/Drv/STM32Timer/STM32Timer.hpp>
#include <fprime-stm32/Drv/STM32UartDriver/Stm32UartDriver.hpp>
#include <main.h>
#include <stm32h7_clock.h>
#include <tim2_clock.h>
#include "stm32h7xx_hal.h"

int main() {
    SCB_EnableICache();
    SCB_EnableDCache();

    HAL_Init();

    // Initialize the system clocks, including the HSE->PLL1 480 MHz configuration.
    FprimeStm32_ClockInit();
    Stm32_Tim2ClockInit();

    Os::init();
    Os::Baremetal::TaskRunner& taskRunner = Os::Baremetal::TaskRunner::getSingleton();

    Deployments::TopologyState inputs = {};
    Deployments::setupTopology(inputs);
    Stm32::lockBootstrapAllocator();

    while (true) {
        // Run a cooperative state machine step for each active registered component.
        taskRunner.runAll();

        // Poll the TIM2 CH2 hardware tick source.
        Deployments::timer.poll();

        // Drain the in-flight DMA-mode SPI transfer. Required for
        // Rfm9X::spiDriver, which is opened in TransferMode::DMA so
        // Rfm9XManager can speak Stm32SpiDriver's async contract natively.
        Rfm9X::spiDriver.poll();

        // Drain comDriver's TX ring via DMA
        Deployments::comDriver.poll();
    }
}
