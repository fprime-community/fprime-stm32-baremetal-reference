/**
 * \file
 * \brief Project override for Svc::TlmChan hash-table sizing
 *
 * The framework default (TLMCHAN_HASH_BUCKETS = 500) is sized for large
 * multi-hundred-channel deployments and is the single largest static memory
 * consumer in this bare-metal image (~321 KiB of AXI SRAM `.bss` for
 * `CdhCore::tlmSend`, out of a 512 KiB total budget). The current
 * ReferenceDeployment dictionary declares 140 channels from 27 instances.
 *
 * These fixed capacities leave room for additional channels while reducing
 * the memory budget. Recheck them when the deployment dictionary changes.
 */

#ifndef TLMCHANIMPLCFG_HPP_
#define TLMCHANIMPLCFG_HPP_

namespace {

enum {
    // 59 slots, five more than twice the current 27 producing instances.
    TLMCHAN_NUM_TLM_HASH_SLOTS = 59,

    // Only used for 8-bit FwChanIdType; has no effect for this deployment's
    // (wider) channel ID type, kept at the framework default for parity.
    TLMCHAN_HASH_MOD_VALUE = 99,

    // 160 buckets cover 140 dictionary channels with room for 20 more.
    TLMCHAN_HASH_BUCKETS = 160,

    // Allow processing every occupied bucket in one run.
    TLMCHAN_MAX_ENTRIES_PER_RUN = 160,
};

}

#endif /* TLMCHANIMPLCFG_HPP_ */
