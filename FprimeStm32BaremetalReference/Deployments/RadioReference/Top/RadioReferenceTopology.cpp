// ======================================================================
// \title  RadioReferenceTopology.cpp
// \brief cpp file containing the topology instantiation code
// ======================================================================
// Provides access to autocoded functions
#include <FprimeStm32BaremetalReference/Deployments/RadioReference/Top/RadioReferenceTopologyAc.hpp>
#include <fprime-stm32/Allocator/BootstrapAllocator.hpp>
#include <fprime-baremetal/Os/Baremetal/MicroFs/MicroFs.hpp>
#include <Fw/Logger/Logger.hpp>
#include <cstring>

#include "stm32h7xx_hal.h"
// Note: Uncomment when using Svc:TlmPacketizer
//#include <FprimeStm32BaremetalReference/Deployments/RadioReference/Top/RadioReferencePacketsAc.hpp>

// Public functions for use in main program are namespaced with deployment module Deployments
// This is also the namespace where the topology components are instantiated by FPP.
namespace Deployments {

// Fw::Logger::log() is a dead no-op on this platform (Os::Console::Stub);
// bring-up diagnostics below call this instead, straight to the USART1 HAL
// handle MX_USART1_UART_Init() sets up -- this deployment has no F' Com/UART
// component (RF is the Com adapter), so there is no port to route through.
class Stm32UsartLogger : public Fw::Logger {
  protected:
    void writeMessage(const Fw::ConstStringBase& message) override {
        const FwSizeType len = message.length();
        if (len == 0) {
            return;
        }
        Fw::Buffer buffer(reinterpret_cast<U8*>(const_cast<CHAR*>(message.toChar())), len);
        (void)comDriver.send_handlerBase(0, buffer);
    }
};

static Stm32UsartLogger usartLogger;

static void debugLog(const char* message) {
    Fw::Logger::log(message);
}

Svc::RateGroupDriver::DividerSet rateGroupDivisorsSet{{{100, 0}, {200, 0}, {400, 0}, {1, 0}}};
// Divisors against a 10 ms base clock: 1Hz, 0.5Hz, 0.25Hz, 100Hz

// Context tokens for rate group members (unused, set to zero)
Svc::ActiveRateGroup::ContextArray rateGroup_1HzContext(0);
Svc::ActiveRateGroup::ContextArray rateGroup_0_5HzContext(0);
Svc::ActiveRateGroup::ContextArray rateGroup_0_25HzContext(0);
Svc::ActiveRateGroup::ContextArray rateGroup_100HzContext(0);

// Downlink TM transfer frames must fit in one SX1276/8 LoRa packet
// (Rfm9X::ManagerCfg::MAX_PAYLOAD_LENGTH, 255 bytes): a frame larger than
// that is silently rejected by Rfm9XManager::startTransmit as oversized,
// dropping every downlink. Catches a future resize of either constant at
// build time instead of at the radio.
static_assert(static_cast<FwSizeType>(ComCfg::TmFrameFixedSize) <=
                  static_cast<FwSizeType>(Rfm9X::ManagerCfg::MAX_PAYLOAD_LENGTH),
              "ComCfg.TmFrameFixedSize must fit the RFM9X LoRa payload (Rfm9X.ManagerCfg.MAX_PAYLOAD_LENGTH)");

// The TM data field must also stay large enough for ComAggregator to aggregate
// without packet spanning (ComCcsdsConfig sets enablePacketSpanning = false).
// MIN_NON_SPANNING_AGGREGATION_SIZE is derived from FW_COM_BUFFER_MAX_SIZE and
// FW_FILE_BUFFER_MAX_SIZE, so raising either one eventually violates this. The
// current margin is only 3 bytes (216 >= 213), and without this assert the
// failure surfaces as a runtime assert inside ComAggregator::configure() on the
// board rather than at build time. See config/docs/buffer-sizing.md.
static_assert(static_cast<FwSizeType>(Svc::Ccsds::TmDataFieldSize) >=
                  Svc::ComAggregator::MIN_NON_SPANNING_AGGREGATION_SIZE,
              "Svc.Ccsds.TmDataFieldSize is too small for non-spanning aggregation; lower "
              "FW_COM_BUFFER_MAX_SIZE/FW_FILE_BUFFER_MAX_SIZE or raise ComCfg.TmFrameFixedSize");

/**
 * \brief configure/setup components in project-specific way
 *
 * This is a *helper* function which configures/sets up each component requiring project specific input. This includes
 * allocating resources, passing-in arguments, etc. This function may be inlined into the topology setup function if
 * desired, but is extracted here for clarity.
 */
void configureTopology() {
    // Bare-metal MicroFs (RAM-backed) filesystem initialization
    static Os::Baremetal::MicroFs::MicroFsConfig microFsConfig;
    Os::Baremetal::MicroFs::MicroFsSetCfgBins(microFsConfig, 2);
    Os::Baremetal::MicroFs::MicroFsAddBin(microFsConfig, 0, 1024, 2);
    Os::Baremetal::MicroFs::MicroFsAddBin(microFsConfig, 1, 4096, 1);
    Os::Baremetal::MicroFs::MicroFsInit(microFsConfig, 0, Stm32::getBootstrapAllocator());

    // Rate group driver needs a divisor list
    rateGroupDriver.configure(rateGroupDivisorsSet);

    // The timer rate is set to 10000 microseconds (10 ms)
    timer.open(Stm32::TimerInstance::Tim2, 10000);

    // Rate groups require context arrays.
    rateGroup_1Hz.configure(rateGroup_1HzContext);
    rateGroup_0_5Hz.configure(rateGroup_0_5HzContext);
    rateGroup_0_25Hz.configure(rateGroup_0_25HzContext);
    rateGroup_100Hz.configure(rateGroup_100HzContext);

    // Command sequencer needs to allocate memory to hold contents of command sequences
    cmdSeq.allocateBuffer(0, Stm32::getBootstrapAllocator(), 5 * 1024);

    // PrmDb file name must be supplied by the using topology. MicroFs only accepts canonical
    // "/bin<N>/file<M>" paths, so alias the human-readable name onto a bin0 slot.
    Os::Baremetal::MicroFs::registerAlias("PrmDb.dat", "/bin0/file1");
    FileHandling::prmDb.configure("PrmDb.dat");

    // DMA mode, matching ReferenceDeployment's comDriver.open() call.
    (void)comDriver.open(FW_COM_BUFFER_MAX_SIZE, Stm32::UsartInstance::Usart1, 0, 0, 115200);
    Fw::Logger::registerLogger(&usartLogger);
    debugLog("\n[INFO] RadioReference booting -- debug log over USART1 (ST-LINK VCP, 115200 8N1)\n");

    // On-board LED1 (PF10), driven as a push-pull output
    const Fw::Success gpioDriverOpened = gpioDriver.open(Stm32::GpioPort::F, GPIO_PIN_10, Fw::Direction::OUT);
    if (gpioDriverOpened == Fw::Success::FAILURE) {
        debugLog("[ERROR] Failed to open GPIO\n");
    }

    // RFM9X LoRa radio initialization. Shares SPI5 (PF7 SCK, PF8 MISO, PF9 MOSI).
    // PK0 is CS and PK2 is NRESET. DMA mode: Rfm9XManager speaks
    // Stm32SpiDriver's async contract natively (spiWriteReadAsync/
    // spiWriteReadAsyncComplete). CubeMX links SPI5 RX/TX to DMA1 streams 2/3;
    // open() asserts if the DMA linkage is missing.
    const Fw::Success rfm9XSpiOpened =
        Rfm9X::spiDriver.open(Stm32::SpiInstance::Spi5, Stm32::GpioPort::K, GPIO_PIN_0, 100, Stm32::TransferMode::DMA);
    if (rfm9XSpiOpened == Fw::Success::FAILURE) {
        debugLog("[ERROR] Failed to open RFM9X SPI driver\n");
    } else {
        debugLog("[INFO] RFM9X SPI driver opened (SPI5, DMA mode)\n");
    }
    const Fw::Success rfm9XResetOpened = Rfm9X::resetGpio.open(Stm32::GpioPort::K, GPIO_PIN_2, Fw::Direction::OUT);
    if (rfm9XResetOpened == Fw::Success::FAILURE) {
        debugLog("[ERROR] Failed to open RFM9X reset GPIO\n");
    }

    // 10 ms tick period, matching the 100Hz rate group this manager is scheduled on.
    Rfm9X::rfm9XManager.configure(10);
    debugLog("[INFO] Setup complete -- watch for Rfm9XManager's RadioReady/ConfigurationFailed events below\n");
}

void setupTopology(const TopologyState& state) {
    // Autocoded initialization. Function provided by autocoder.
    initComponents(state);
    // Autocoded id setup. Function provided by autocoder.
    setBaseIds();
    // Autocoded connection wiring. Function provided by autocoder.
    connectComponents();
    // Autocoded command registration. Function provided by autocoder.
    regCommands();
    // Autocoded configuration. Function provided by autocoder.
    configComponents(state);
    // Project-specific component configuration. Function provided above. May be inlined, if desired.
    configureTopology();
    // Autocoded parameter read from file. Function provided by autocoder.
    readParameters();
    // Autocoded parameter loading. Function provided by autocoder.
    loadParameters();
    // Autocoded task kick-off (active components). Function provided by autocoder.
    startTasks(state);
}

void startRateGroups() {
    // Blocks until stopRateGroups() is called (e.g. from signal handler)
    // STM32 timer interrupts will drive rate groups in the board main loop.
}

void stopRateGroups() {
    // Timer shutdown is not used by the bare-metal cyclic executive.
}

void teardownTopology(const TopologyState& state) {
    // Autocoded (active component) task clean-up. Functions provided by topology autocoder.
    stopTasks(state);
    freeThreads(state);

    // Resource deallocation
    cmdSeq.deallocateBuffer(Stm32::getBootstrapAllocator());

    tearDownComponents(state);
    deinitComponents(state);
}
};  // namespace Deployments
