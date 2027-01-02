#ifndef RTC_INIT_HAL_STUB_H
#define RTC_INIT_HAL_STUB_H

#include <stdint.h>

typedef enum { HAL_OK, HAL_ERROR, HAL_TIMEOUT } HAL_StatusTypeDef;
typedef struct {
    uint32_t HourFormat, AsynchPrediv, SynchPrediv, OutPut, OutPutPolarity, OutPutType, OutPutRemap;
} RTC_InitTypeDef;
typedef struct {
    void* Instance;
    RTC_InitTypeDef Init;
} RTC_HandleTypeDef;
typedef struct { uint32_t Hours, Minutes, Seconds, DayLightSaving, StoreOperation; } RTC_TimeTypeDef;
typedef struct { uint32_t WeekDay, Month, Date, Year; } RTC_DateTypeDef;
typedef struct { uint32_t PeriphClockSelection, RTCClockSelection; } RCC_PeriphCLKInitTypeDef;

#define RTC ((void*)1)
#define RTC_HOURFORMAT_24 0U
#define RTC_OUTPUT_DISABLE 0U
#define RTC_OUTPUT_POLARITY_HIGH 0U
#define RTC_OUTPUT_TYPE_OPENDRAIN 0U
#define RTC_OUTPUT_REMAP_NONE 0U
#define RCC_PERIPHCLK_RTC 1U
#define RCC_RTCCLKSOURCE_LSE 2U
#define RTC_BKP_DR0 0U
#define RTC_DAYLIGHTSAVING_NONE 0U
#define RTC_STOREOPERATION_RESET 0U
#define RTC_FORMAT_BCD 0U
#define RTC_WEEKDAY_MONDAY 1U
#define RTC_MONTH_JANUARY 1U
#define __HAL_RCC_RTC_ENABLE() rtc_clock_enable()
#define __HAL_RCC_RTC_DISABLE() rtc_clock_disable()

HAL_StatusTypeDef MX_RTC_Init(void);
void HAL_RTC_MspInit(RTC_HandleTypeDef* handle);
HAL_StatusTypeDef HAL_RCCEx_PeriphCLKConfig(RCC_PeriphCLKInitTypeDef* config);
HAL_StatusTypeDef HAL_RTC_Init(RTC_HandleTypeDef* handle);
uint32_t HAL_RTCEx_BKUPRead(RTC_HandleTypeDef* handle, uint32_t reg);
HAL_StatusTypeDef HAL_RTC_SetTime(RTC_HandleTypeDef* handle, RTC_TimeTypeDef* time, uint32_t format);
HAL_StatusTypeDef HAL_RTC_SetDate(RTC_HandleTypeDef* handle, RTC_DateTypeDef* date, uint32_t format);
void rtc_clock_enable(void);
void rtc_clock_disable(void);

#endif
