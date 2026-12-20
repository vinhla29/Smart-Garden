// vstub_a.cpp - YoloUNO ao khong chay webserver, OTA cua Node A (can Wi-Fi that)
#include "node_a.h"
void web_begin() {}
void task_web(void *) { for (;;) vTaskDelay(1000); }
void ota_begin() {}
void task_ota(void *) { for (;;) vTaskDelay(1000); }
void ota_check_now() {}
const char *ota_state() { return "virtual"; }
extern const int VA_ECHO = PIN_ECHO, VA_SOIL = PIN_SOIL, VA_LIGHT = PIN_LIGHT;
