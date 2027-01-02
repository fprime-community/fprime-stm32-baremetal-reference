#include "hal_stub.h"
#include <assert.h>

static HAL_StatusTypeDef clock_status, init_status, time_status, date_status;
static uint32_t marker;
static unsigned clock_calls, init_calls, read_calls, time_calls, date_calls, enable_calls;

HAL_StatusTypeDef HAL_RCCEx_PeriphCLKConfig(RCC_PeriphCLKInitTypeDef* config) {
    ++clock_calls;
    assert(config->PeriphClockSelection == RCC_PERIPHCLK_RTC);
    assert(config->RTCClockSelection == RCC_RTCCLKSOURCE_LSE);
    return clock_status;
}

HAL_StatusTypeDef HAL_RTC_Init(RTC_HandleTypeDef* handle) {
    ++init_calls;
    assert(handle->Init.AsynchPrediv == 127U && handle->Init.SynchPrediv == 255U);
    HAL_RTC_MspInit(handle);
    return init_status;
}

uint32_t HAL_RTCEx_BKUPRead(RTC_HandleTypeDef* handle, uint32_t reg) {
    assert(handle->Instance == RTC && reg == RTC_BKP_DR0);
    ++read_calls;
    return marker;
}

HAL_StatusTypeDef HAL_RTC_SetTime(RTC_HandleTypeDef* handle, RTC_TimeTypeDef* time, uint32_t format) {
    assert(handle->Instance == RTC && format == RTC_FORMAT_BCD);
    assert(time->Hours == 0U && time->Minutes == 0U && time->Seconds == 0U);
    ++time_calls;
    return time_status;
}

HAL_StatusTypeDef HAL_RTC_SetDate(RTC_HandleTypeDef* handle, RTC_DateTypeDef* date, uint32_t format) {
    assert(handle->Instance == RTC && format == RTC_FORMAT_BCD);
    assert(date->Year == 0U && date->Month == 1U && date->Date == 1U);
    ++date_calls;
    return date_status;
}

void rtc_clock_enable(void) { ++enable_calls; }
void rtc_clock_disable(void) {}

static void reset(void) {
    clock_status = init_status = time_status = date_status = HAL_OK;
    marker = 0U;
    clock_calls = init_calls = read_calls = time_calls = date_calls = enable_calls = 0U;
}

int main(void) {
    reset();
    assert(MX_RTC_Init() == HAL_OK);
    assert(clock_calls == 1U && init_calls == 1U && enable_calls == 1U);
    assert(read_calls == 1U && time_calls == 1U && date_calls == 1U);

    reset();
    marker = 0xA5A55A5AU;
    assert(MX_RTC_Init() == HAL_OK);
    assert(read_calls == 1U && time_calls == 0U && date_calls == 0U);

    reset();
    clock_status = HAL_TIMEOUT;
    assert(MX_RTC_Init() == HAL_TIMEOUT);
    assert(init_calls == 0U && enable_calls == 0U && read_calls == 0U);

    reset();
    init_status = HAL_ERROR;
    assert(MX_RTC_Init() == HAL_ERROR);
    assert(read_calls == 0U && time_calls == 0U && date_calls == 0U);

    reset();
    time_status = HAL_TIMEOUT;
    assert(MX_RTC_Init() == HAL_TIMEOUT);
    assert(time_calls == 1U && date_calls == 0U);

    reset();
    date_status = HAL_ERROR;
    assert(MX_RTC_Init() == HAL_ERROR);
    assert(time_calls == 1U && date_calls == 1U);
    return 0;
}
