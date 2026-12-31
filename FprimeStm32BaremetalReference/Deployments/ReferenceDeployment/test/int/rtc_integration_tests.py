"""! @file rtc_integration_tests.py
@brief Hardware-in-the-loop (HIL) integration tests for Drv::Stm32RtcDriver.
@details Verifies real STM32 RTC hardware behavior over GDS:
  - Setting and reading UTC Unix time via SET_TIME
  - Live tick rate / drift accuracy and sub-second (RTC_SSR) progression
  - Half-second rounding boundary (499,999 us vs 500,000 us)
  - STM32 calendar bounds (2000-01-01 to 2099-12-31) and leap-year rollover
  - Non-zero EpochOffsetUnixSec (Iridium ERA2) forward/inverse math in RAM
  - Rejection of invalid inputs without corrupting the running clock
  - 64-bit overflow guard and underflow clamp to 0

Assumptions for flashless reference deployments (e.g. fprime-baremetal-reference):
  - Parameters live in RAM (MicroFs); tests use PRM_SET only and always restore
    EpochOffsetUnixSec to 0 in teardown without requiring reboot persistence.
  - Because an empty coin cell drops VBAT on power loss, boot-time recovery tests
    are gated behind FPRIME_RTC_MANUAL_RESET=1 so automated runs stay self-contained.

@note Run with:
  pytest <path>/rtc_integration_tests.py \\
      --dictionary <path-to-TopologyDictionary.json>

Optional environment overrides:
  FPRIME_RTC_INSTANCE        Fully qualified RTC instance name (default: Deployments.rtcDriver)
  FPRIME_CMD_DISP            Command dispatcher instance name (default: CdhCore.cmdDisp)
  FPRIME_RTC_TIME_BASE       Expected Fw::TimeBase enum name (default: TB_WORKSTATION_TIME)
  FPRIME_RTC_TICK_WINDOW_SEC Measurement window for drift test (default: 10.0)
  FPRIME_RTC_MAX_DRIFT_SEC   Allowed |device - host| drift in seconds (default: 1.5)
  FPRIME_RTC_MANUAL_RESET    Set to 1 to enable interactive cold-boot / NRST tests
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import os
import time

import pytest


# ---------------------------------------------------------------------------
# Deployment-configurable constants
# ---------------------------------------------------------------------------

RTC = os.environ.get("FPRIME_RTC_INSTANCE", "Deployments.rtcDriver")
CMD_DISP = os.environ.get("FPRIME_CMD_DISP", "CdhCore.cmdDisp")
EXPECTED_TIME_BASE = os.environ.get("FPRIME_RTC_TIME_BASE", "TB_WORKSTATION_TIME")
TICK_WINDOW_SEC = float(os.environ.get("FPRIME_RTC_TICK_WINDOW_SEC", "10.0"))
# 1.5s over 10s catches wrong prescalers or frozen clocks while tolerating LSI RC
# drift + UART/GDS latency. Tighten to ~0.75s when running on LSE/HSE crystals.
MAX_DRIFT_SEC = float(os.environ.get("FPRIME_RTC_MAX_DRIFT_SEC", "1.5"))
RUN_MANUAL_RESET_TESTS = os.environ.get("FPRIME_RTC_MANUAL_RESET", "0") == "1"

# Driver / hardware constants matching Drv::Stm32RtcDriver
MIN_RTC_UNIX_SEC = 946_684_800       # 2000-01-01 00:00:00 UTC
MAX_RTC_UNIX_SEC = 4_102_444_799     # 2099-12-31 23:59:59 UTC
MAX_USECONDS = 999_999
IRIDIUM_ERA2_UNIX_SEC = 1_399_818_235  # 2014-05-11 14:23:55 UTC
DEFAULT_TEST_UNIX_SEC = int(datetime(2026, 12, 31, 17, 22, 0, tzinfo=timezone.utc).timestamp())


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utc_unix(year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc).timestamp())


def _time_to_float(fw_time) -> float:
    return float(fw_time.seconds) + (float(fw_time.useconds) / 1_000_000.0)


def _set_epoch_offset(api, offset_sec: int) -> None:
    api.send_and_assert_command(f"{RTC}.EPOCHOFFSETUNIXSEC_PRM_SET", args=[offset_sec], timeout=5)


@contextmanager
def _temporary_epoch_offset(api, offset_sec: int):
    _set_epoch_offset(api, offset_sec)
    try:
        yield
    finally:
        _set_epoch_offset(api, 0)


def _set_time_and_verify_event(api, seconds: int, useconds: int = 0, timeout: float = 5.0):
    """Send SET_TIME, assert OK, and return the synchronously emitted RtcTimeSet event."""
    api.clear_histories()
    api.send_and_assert_command(f"{RTC}.SET_TIME", args=[seconds, useconds], timeout=timeout)
    # start=0 avoids a race where RtcTimeSet arrives before cmdResponse_out(OK).
    return api.await_event(f"{RTC}.RtcTimeSet", args=[seconds, useconds], start=0, timeout=timeout)


def _read_live_time(api, timeout: float = 5.0):
    """Sample live Fw::Time by triggering CMD_NO_OP and reading NoOpReceived's timestamp."""
    api.clear_histories()
    api.send_and_assert_command(f"{CMD_DISP}.CMD_NO_OP", timeout=timeout)
    evt = api.await_event(f"{CMD_DISP}.NoOpReceived", start=0, timeout=timeout)
    return evt.get_time()


def _assert_no_hal_errors(api) -> None:
    events = api.get_event_test_history().retrieve()
    hal_errors = [
        evt.get_display_text()
        for evt in events
        if evt.get_template().get_full_name() == f"{RTC}.RtcHalError"
    ]
    assert not hal_errors, f"Unexpected RtcHalError event(s): {hal_errors}"


def _assert_rejected_invalid_time(api, seconds: int, useconds: int, timeout: float = 5.0) -> None:
    """Send an out-of-range SET_TIME and assert RtcInvalidTime + VALIDATION_ERROR without RtcTimeSet."""
    api.clear_histories()
    api.send_command(f"{RTC}.SET_TIME", args=[seconds, useconds])

    api.await_event(f"{RTC}.RtcInvalidTime", args=[seconds, useconds], start=0, timeout=timeout)
    err_evt = api.await_event(f"{CMD_DISP}.OpCodeError", start=0, timeout=timeout)
    assert "VALIDATION_ERROR" in err_evt.get_display_text().upper(), (
        f"Expected VALIDATION_ERROR for SET_TIME({seconds}, {useconds}), got: {err_evt.get_display_text()}"
    )

    events = api.get_event_test_history().retrieve()
    unexpected_sets = [
        evt.get_display_text()
        for evt in events
        if evt.get_template().get_full_name() == f"{RTC}.RtcTimeSet"
    ]
    assert not unexpected_sets, f"Invalid SET_TIME unexpectedly emitted RtcTimeSet: {unexpected_sets}"


@pytest.fixture(autouse=True)
def _clean_rtc_hal_guard(fprime_test_api):
    """Clear histories before every test and fail loudly if any RtcHalError fired."""
    fprime_test_api.clear_histories()
    yield
    _assert_no_hal_errors(fprime_test_api)


# ---------------------------------------------------------------------------
# Core functional tests (no flash or coin cell required)
# ---------------------------------------------------------------------------


def test_set_time_updates_clock_and_telemetry(fprime_test_api):
    """SET_TIME syncs the hardware RTC, transitions TimeBase, and publishes telemetry."""
    _set_epoch_offset(fprime_test_api, 0)
    target = DEFAULT_TEST_UNIX_SEC

    evt = _set_time_and_verify_event(fprime_test_api, target, 0)
    t_set = evt.get_time()

    assert t_set.timeBase.val == EXPECTED_TIME_BASE, f"Unexpected TimeBase: {t_set.timeBase.val}"
    assert t_set.seconds == target, f"Expected {target}, got {t_set.seconds}"
    assert 0 <= t_set.useconds <= MAX_USECONDS

    tlm_synced = fprime_test_api.await_telemetry(f"{RTC}.TimeSynced", value=True, start=0, timeout=5)
    tlm_last = fprime_test_api.await_telemetry(f"{RTC}.LastSyncSeconds", value=target, start=0, timeout=5)
    assert tlm_synced.get_val() is True
    assert tlm_last.get_val() == target


def test_tick_rate_and_monotonicity(fprime_test_api):
    """Hardware RTC advances at ~1 Hz relative to host monotonic clock (catches bad prescalers)."""
    _set_epoch_offset(fprime_test_api, 0)
    _set_time_and_verify_event(fprime_test_api, DEFAULT_TEST_UNIX_SEC, 0)

    h0_start = time.monotonic()
    d0 = _read_live_time(fprime_test_api)
    h0 = 0.5 * (h0_start + time.monotonic())

    time.sleep(TICK_WINDOW_SEC)

    h1_start = time.monotonic()
    d1 = _read_live_time(fprime_test_api)
    h1 = 0.5 * (h1_start + time.monotonic())

    elapsed_host = h1 - h0
    elapsed_device = _time_to_float(d1) - _time_to_float(d0)

    assert d0.timeBase.val == EXPECTED_TIME_BASE
    assert d1.timeBase.val == EXPECTED_TIME_BASE
    assert elapsed_device > 0.0, f"RTC appears frozen: d0={d0.seconds}.{d0.useconds:06d}, d1={d1.seconds}.{d1.useconds:06d}"
    assert abs(elapsed_device - elapsed_host) <= MAX_DRIFT_SEC, (
        f"RTC drift out of bounds: device={elapsed_device:.3f}s vs host={elapsed_host:.3f}s "
        f"(limit +/-{MAX_DRIFT_SEC:.3f}s). Check RTC clock source and PREDIV_A/PREDIV_S."
    )


def test_subsecond_ssr_progression(fprime_test_api):
    """Sub-second field (RTC_SSR -> useconds) stays in [0, 999999], advances monotonically, and changes."""
    _set_epoch_offset(fprime_test_api, 0)
    _set_time_and_verify_event(fprime_test_api, DEFAULT_TEST_UNIX_SEC, 0)

    samples = []
    for _ in range(6):
        samples.append(_read_live_time(fprime_test_api))
        time.sleep(0.25)

    floats = [_time_to_float(s) for s in samples]
    usecs = [s.useconds for s in samples]

    for s in samples:
        assert s.timeBase.val == EXPECTED_TIME_BASE
        assert 0 <= s.useconds <= MAX_USECONDS, f"Out-of-range useconds: {s.useconds}"

    for prev, curr in zip(floats, floats[1:]):
        assert curr >= prev, f"Non-monotonic RTC timestamp: {prev:.6f} -> {curr:.6f}"

    assert floats[-1] > floats[0], f"RTC did not advance across sub-second samples: {floats}"
    assert any(u > 0 for u in usecs), f"All useconds readings were 0 (RTC_SSR stuck?): {usecs}"
    assert len(set(usecs)) >= 3, f"Sub-second resolution appears frozen: {usecs}"


def test_half_second_rounding_boundary(fprime_test_api):
    """useconds < 500000 keeps seconds; useconds >= 500000 rounds up by +1s; LastSyncSeconds stays raw."""
    _set_epoch_offset(fprime_test_api, 0)
    base_sec = DEFAULT_TEST_UNIX_SEC

    evt_down = _set_time_and_verify_event(fprime_test_api, base_sec, 499_999)
    assert evt_down.get_time().seconds == base_sec
    tlm_down = fprime_test_api.await_telemetry(f"{RTC}.LastSyncSeconds", value=base_sec, start=0, timeout=5)
    assert tlm_down.get_val() == base_sec

    evt_up = _set_time_and_verify_event(fprime_test_api, base_sec, 500_000)
    assert evt_up.get_time().seconds == base_sec + 1
    tlm_up = fprime_test_api.await_telemetry(f"{RTC}.LastSyncSeconds", value=base_sec, start=0, timeout=5)
    assert tlm_up.get_val() == base_sec


def test_boundary_min_and_max_dates(fprime_test_api):
    """STM32 RTC hardware accepts exact 2000-01-01 00:00:00 and 2099-12-31 23:59:59 boundaries."""
    _set_epoch_offset(fprime_test_api, 0)

    evt_min = _set_time_and_verify_event(fprime_test_api, MIN_RTC_UNIX_SEC, 0)
    assert evt_min.get_time().seconds == MIN_RTC_UNIX_SEC

    evt_max = _set_time_and_verify_event(fprime_test_api, MAX_RTC_UNIX_SEC, 0)
    assert evt_max.get_time().seconds == MAX_RTC_UNIX_SEC


def test_leap_day_rollover_2024(fprime_test_api):
    """Hardware BCD calendar rolls 2024-02-28 23:59:58 -> 2024-02-29 00:00:xx (not March 1)."""
    _set_epoch_offset(fprime_test_api, 0)
    before_leap = _utc_unix(2024, 2, 28, 23, 59, 58)

    _set_time_and_verify_event(fprime_test_api, before_leap, 0)
    time.sleep(3.0)
    live = _read_live_time(fprime_test_api)
    dt = datetime.fromtimestamp(live.seconds, tz=timezone.utc)

    assert (dt.year, dt.month, dt.day) == (2024, 2, 29), f"Expected 2024-02-29, got {dt.isoformat()}"
    assert dt.hour == 0 and dt.minute == 0 and 0 <= dt.second <= 10, f"Unexpected rollover time: {dt.isoformat()}"


def test_non_leap_year_rollover_2025(fprime_test_api):
    """Hardware BCD calendar rolls 2025-02-28 23:59:58 -> 2025-03-01 00:00:xx."""
    _set_epoch_offset(fprime_test_api, 0)
    before_march = _utc_unix(2025, 2, 28, 23, 59, 58)

    _set_time_and_verify_event(fprime_test_api, before_march, 0)
    time.sleep(3.0)
    live = _read_live_time(fprime_test_api)
    dt = datetime.fromtimestamp(live.seconds, tz=timezone.utc)

    assert (dt.year, dt.month, dt.day) == (2025, 3, 1), f"Expected 2025-03-01, got {dt.isoformat()}"
    assert dt.hour == 0 and dt.minute == 0 and 0 <= dt.second <= 10, f"Unexpected rollover time: {dt.isoformat()}"


def test_epoch_offset_iridium_era2_round_trip(fprime_test_api):
    """EpochOffsetUnixSec stores real UTC in hardware while reporting epoch-relative Fw::Time."""
    target_utc = DEFAULT_TEST_UNIX_SEC
    era2_rel = target_utc - IRIDIUM_ERA2_UNIX_SEC  # 398,919,485 s

    with _temporary_epoch_offset(fprime_test_api, IRIDIUM_ERA2_UNIX_SEC):
        # 1) Setting 0 relative to ERA2 must store 2014-05-11 14:23:55 UTC in hardware.
        evt_zero = _set_time_and_verify_event(fprime_test_api, 0, 0)
        assert evt_zero.get_time().seconds == 0

    # With EpochOffsetUnixSec restored to 0, hardware must report raw ERA2 Unix seconds.
    raw_after_zero = _read_live_time(fprime_test_api)
    assert IRIDIUM_ERA2_UNIX_SEC <= raw_after_zero.seconds <= IRIDIUM_ERA2_UNIX_SEC + 15, (
        f"Hardware RTC did not store UTC for ERA2 origin: got {raw_after_zero.seconds}"
    )

    # 2) Setting an ERA2-relative offset must yield exact UTC once offset returns to 0.
    with _temporary_epoch_offset(fprime_test_api, IRIDIUM_ERA2_UNIX_SEC):
        evt_rel = _set_time_and_verify_event(fprime_test_api, era2_rel, 0)
        assert evt_rel.get_time().seconds == era2_rel
        tlm_last = fprime_test_api.await_telemetry(f"{RTC}.LastSyncSeconds", value=era2_rel, start=0, timeout=5)
        assert tlm_last.get_val() == era2_rel

    raw_after_rel = _read_live_time(fprime_test_api)
    assert target_utc <= raw_after_rel.seconds <= target_utc + 15, (
        f"Expected raw UTC ~{target_utc}, got {raw_after_rel.seconds}"
    )


def test_underflow_clamps_to_zero(fprime_test_api):
    """When hardware UTC < EpochOffsetUnixSec, reported seconds clamp to 0 instead of wrapping."""
    _set_epoch_offset(fprime_test_api, 0)
    _set_time_and_verify_event(fprime_test_api, MIN_RTC_UNIX_SEC, 0)  # year 2000

    with _temporary_epoch_offset(fprime_test_api, IRIDIUM_ERA2_UNIX_SEC):  # year 2014 > 2000
        live = _read_live_time(fprime_test_api)
        assert live.seconds == 0, f"Expected underflow clamp to 0, got {live.seconds}"


@pytest.mark.parametrize(
    "bad_seconds,bad_useconds,label",
    [
        (DEFAULT_TEST_UNIX_SEC, 1_000_000, "useconds_over_999999"),
        (MIN_RTC_UNIX_SEC - 1, 0, "before_2000"),
        (MAX_RTC_UNIX_SEC + 1, 0, "after_2099"),
        (MAX_RTC_UNIX_SEC, 500_000, "rounding_past_2099"),
    ],
)
def test_invalid_time_rejected_without_corrupting_clock(fprime_test_api, bad_seconds, bad_useconds, label):
    """Out-of-range inputs return VALIDATION_ERROR + RtcInvalidTime and leave the running clock intact."""
    _set_epoch_offset(fprime_test_api, 0)
    _set_time_and_verify_event(fprime_test_api, DEFAULT_TEST_UNIX_SEC, 0)

    _assert_rejected_invalid_time(fprime_test_api, bad_seconds, bad_useconds)

    live = _read_live_time(fprime_test_api)
    assert live.timeBase.val == EXPECTED_TIME_BASE, f"[{label}] TimeBase corrupted: {live.timeBase.val}"
    assert DEFAULT_TEST_UNIX_SEC <= live.seconds <= DEFAULT_TEST_UNIX_SEC + 15, (
        f"[{label}] Running RTC corrupted after rejected SET_TIME: {live.seconds}"
    )


def test_epoch_addition_64bit_overflow_rejected(fprime_test_api):
    """Catches U32 wrap bugs: 2e9 + 3.5e9 = 5.5e9 (>2099), whereas mod 2^32 wraps to 2008."""
    _set_epoch_offset(fprime_test_api, 0)
    _set_time_and_verify_event(fprime_test_api, DEFAULT_TEST_UNIX_SEC, 0)

    with _temporary_epoch_offset(fprime_test_api, 2_000_000_000):
        _assert_rejected_invalid_time(fprime_test_api, 3_500_000_000, 0)

    live = _read_live_time(fprime_test_api)
    assert DEFAULT_TEST_UNIX_SEC <= live.seconds <= DEFAULT_TEST_UNIX_SEC + 15


def test_restore_host_utc_wall_clock(fprime_test_api):
    """Leave the target synced to current host UTC at the end of the suite."""
    _set_epoch_offset(fprime_test_api, 0)
    now_utc = int(time.time())
    evt = _set_time_and_verify_event(fprime_test_api, now_utc, 0)
    assert evt.get_time().seconds == now_utc


# ---------------------------------------------------------------------------
# Opt-in manual hardware reset tests (FPRIME_RTC_MANUAL_RESET=1)
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not RUN_MANUAL_RESET_TESTS,
    reason="Interactive test: set FPRIME_RTC_MANUAL_RESET=1 to verify NRST backup retention.",
)
def test_manual_nrst_preserves_rtc_without_coincell(fprime_test_api):
    """
    On STM32, pressing NRST keeps VDD alive so the backup domain (RTC_BKP_DR0 +
    running counter) survives even when the coin cell is empty. Parameters in
    MicroFs (RAM) reset to EpochOffsetUnixSec=0.
    """
    _set_epoch_offset(fprime_test_api, 0)
    target = DEFAULT_TEST_UNIX_SEC
    _set_time_and_verify_event(fprime_test_api, target, 0)

    fprime_test_api.clear_histories()
    print("\n[ACTION] Press and release the board NRST button now (do NOT unplug power)...")
    recovered = fprime_test_api.await_event(f"{RTC}.RtcRecoveredFromBackup", start=0, timeout=30)
    assert recovered is not None

    live = _read_live_time(fprime_test_api)
    assert live.timeBase.val == EXPECTED_TIME_BASE
    assert target <= live.seconds <= target + 60, f"RTC time lost across NRST: {live.seconds}"
    tlm_synced = fprime_test_api.await_telemetry(f"{RTC}.TimeSynced", value=True, start=0, timeout=5)
    assert tlm_synced.get_val() is True