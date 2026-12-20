// vcore.h - ESP32 + Arduino + FreeRTOS gia (chi du cho code Node A, Node B) de chay firmware that tren PC.
// Moi file .cpp cua node dich voi -DVNODE=1 (Node A) hoac 2 (Node B): cung 1 chuong trinh, moi node co Serial,
// chan GPIO, ESP-NOW rieng. Thoi gian: millis() chay nhanh VSPEED lan (bien moi truong).
#pragma once
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <cstdarg>
#include <cmath>
#include <string>
#include <algorithm>

#ifndef VNODE
#define VNODE 1
#endif
using std::min;
using std::max;
using std::isnan;

// ---------------- String (kieu Arduino, chi phan firmware dung) ----------------
class String {
public:
    std::string s;
    String() {}
    String(const char *c) : s(c ? c : "") {}
    String(const String &) = default;
    String &operator=(const String &) = default;
    String(const std::string &x) : s(x) {}
    String(char c) : s(1, c) {}
    String(int v) : s(std::to_string(v)) {}
    String(unsigned v) : s(std::to_string(v)) {}
    String(long v) : s(std::to_string(v)) {}
    String(unsigned long v) : s(std::to_string(v)) {}
    String(long long v) : s(std::to_string(v)) {}
    String(double v, int dec = 2) { char b[40]; snprintf(b, sizeof(b), "%.*f", dec, v); s = b; }
    String(float v, int dec = 2) : String((double)v, dec) {}
    const char *c_str() const { return s.c_str(); }
    size_t length() const { return s.size(); }
    char operator[](size_t i) const { return i < s.size() ? s[i] : 0; }
    void trim() {
        size_t a = s.find_first_not_of(" \t\r\n"), b = s.find_last_not_of(" \t\r\n");
        s = a == std::string::npos ? "" : s.substr(a, b - a + 1);
    }
    bool concat(const char *o) { s += o; return true; }      // ArduinoJson ghi ra String
    String &operator+=(const String &o) { s += o.s; return *this; }
    String &operator+=(const char *o) { s += o; return *this; }
    String &operator+=(char c) { s += c; return *this; }
    bool operator==(const char *o) const { return s == o; }
    bool operator==(const String &o) const { return s == o.s; }
    bool operator!=(const char *o) const { return s != o; }
};
inline String operator+(const String &a, const String &b) { return String(a.s + b.s); }
inline String operator+(const char *a, const String &b) { return String(std::string(a) + b.s); }
inline String operator+(const String &a, const char *b) { return String(a.s + b); }

// ---------------- thoi gian, GPIO, ADC ----------------
uint32_t millis();
uint32_t micros();
void delay(uint32_t ms);
inline void delayMicroseconds(uint32_t) {}
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define INPUT 0
#define ADC_11db 3
#define constrain(x, lo, hi) ((x) < (lo) ? (lo) : ((x) > (hi) ? (hi) : (x)))
void v_digitalWrite(int node, int pin, int v);
unsigned long v_pulseIn(int node, int pin, unsigned long timeout);
int v_analogmv(int node, int pin);
inline void pinMode(int, int) {}
#define digitalWrite(p, v) v_digitalWrite(VNODE, p, v)
#define pulseIn(p, lv, t) v_pulseIn(VNODE, p, t)
#define analogReadMilliVolts(p) v_analogmv(VNODE, p)
inline void analogReadResolution(int) {}
inline void analogSetPinAttenuation(int, int) {}
uint32_t esp_random();

// ---------------- Serial: Node A -> cong TCP (Gateway), Node B -> man hinh ----------------
struct VSerial {
    int node;
    std::string rx;
    void begin(long) {}
    void out(const std::string &s);
    void println(const String &s) { out(s.s + "\n"); }
    void println(const char *s) { out(std::string(s) + "\n"); }
    void println() { out("\n"); }
    void print(const String &s) { out(s.s); }
    void print(const char *s) { out(s); }
    int printf(const char *f, ...) __attribute__((format(printf, 2, 3)));
    int available();
    int read();
    void flush() {}
};
VSerial *v_serial(int node);
#define Serial (*v_serial(VNODE))

// ---------------- FreeRTOS ----------------
typedef uint32_t TickType_t;
typedef int BaseType_t;
typedef unsigned UBaseType_t;
#define pdTRUE 1
#define pdFALSE 0
#define pdPASS 1
#define portMAX_DELAY 0xFFFFFFFFu
#define pdMS_TO_TICKS(x) ((TickType_t)(x))
struct VSem;
struct VQueue;
typedef VSem *SemaphoreHandle_t;
typedef VQueue *QueueHandle_t;
typedef VQueue *QueueSetHandle_t;
typedef VQueue *QueueSetMemberHandle_t;
typedef void *TaskHandle_t;
typedef void (*TaskFunction_t)(void *);
SemaphoreHandle_t xSemaphoreCreateMutex();
SemaphoreHandle_t xSemaphoreCreateBinary();
BaseType_t xSemaphoreTake(SemaphoreHandle_t s, TickType_t t);
BaseType_t xSemaphoreGive(SemaphoreHandle_t s);
QueueHandle_t xQueueCreate(UBaseType_t len, UBaseType_t size);
BaseType_t xQueueSend(QueueHandle_t q, const void *item, TickType_t t);
BaseType_t xQueueReceive(QueueHandle_t q, void *item, TickType_t t);
BaseType_t xQueueOverwrite(QueueHandle_t q, const void *item);
QueueSetHandle_t xQueueCreateSet(UBaseType_t len);
BaseType_t xQueueAddToSet(QueueSetMemberHandle_t q, QueueSetHandle_t set);
QueueSetMemberHandle_t xQueueSelectFromSet(QueueSetHandle_t set, TickType_t t);
BaseType_t xTaskCreate(TaskFunction_t f, const char *name, uint32_t stack, void *arg, UBaseType_t prio, TaskHandle_t *h);
inline BaseType_t xTaskCreatePinnedToCore(TaskFunction_t f, const char *n, uint32_t st, void *a, UBaseType_t p,
                                          TaskHandle_t *h, BaseType_t) { return xTaskCreate(f, n, st, a, p, h); }
void vTaskDelay(TickType_t t);

// ---------------- setup/loop rieng tung node ----------------
#if VNODE == 1
#define setup a_setup
#define loop a_loop
#else
#define setup b_setup
#define loop b_loop
#endif
#define ESP_ARDUINO_VERSION_MAJOR 3
