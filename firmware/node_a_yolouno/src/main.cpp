// main.cpp - Node A (YoloUNO): cam bien, Gateway, ESP-NOW, web, OTA. F01 T06 T07 T14
#include "node_a.h"
#include <WiFi.h>
#include <esp_wifi.h>

State g;
SemaphoreHandle_t g_mtx;
QueueHandle_t q_out, q_req, q_cmd, q_web;

static void wifi_begin() {
    WiFi.mode(WIFI_AP_STA);
    WiFi.setSleep(false);   // ESP-NOW chay cung webserver
    if (strcmp(WIFI_SSID, "TEN_WIFI_LAB") != 0) {
        WiFi.begin(WIFI_SSID, WIFI_PASS);
        for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
    }
    if (WiFi.status() == WL_CONNECTED) {
        WiFi.setAutoReconnect(true);
        WiFi.softAP(AP_SSID, AP_PASS, WiFi.channel());
        slog("[WIFI] IP %s kenh %d (Node B phai cung kenh)", WiFi.localIP().toString().c_str(), WiFi.channel());
    } else {
        WiFi.disconnect();
        WiFi.softAP(AP_SSID, AP_PASS, WIFI_FALLBACK_CH);
        esp_wifi_set_channel(WIFI_FALLBACK_CH, WIFI_SECOND_CHAN_NONE);
        slog("[WIFI] Khong vao duoc Wi-Fi -> AP %s kenh %d", AP_SSID, WIFI_FALLBACK_CH);
    }
}

void setup() {
    Serial.begin(115200);
    delay(1500);
    link_begin();
    slog("=== %s v%s ===", FW_TITLE, FW_VERSION);
    pinMode(PIN_LED, OUTPUT);
    g_mtx = xSemaphoreCreateMutex();
    g.r.soil = g.r.temp = g.r.hum = g.r.light = g.r.dist_mm = NAN;
    q_out = xQueueCreate(8, sizeof(Out));
    q_req = xQueueCreate(4, sizeof(SenseReq));
    q_cmd = xQueueCreate(8, sizeof(BCmd));
    q_web = xQueueCreate(1, sizeof(BRes));

    wifi_begin();
    sensors_begin();
    espnow_begin();
    web_begin();

    xTaskCreatePinnedToCore(task_sense, "task_sense", 4096, nullptr, 2, nullptr, 1);
    xTaskCreatePinnedToCore(task_serial, "task_serial", 6144, nullptr, 2, nullptr, 1);
    xTaskCreatePinnedToCore(task_espnow, "task_espnow", 4096, nullptr, 3, nullptr, 1);
    xTaskCreatePinnedToCore(task_web, "task_web", 6144, nullptr, 1, nullptr, 1);
    ota_begin();
}

void loop() {
    digitalWrite(PIN_LED, (millis() / 500) % 2);   // nhay = dang chay
    vTaskDelay(pdMS_TO_TICKS(100));
}
