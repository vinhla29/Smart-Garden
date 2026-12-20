// node_a.h - khai bao chung Node A. Queue giua cac task + mutex bao ve g (buoi 3, buoi 6)
#pragma once
#include <Arduino.h>
#include "pins.h"
#include "config.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif
#include "si_protocol.h"

// bit loi cam bien
#define E_US    1   // sieu am khong co phan hoi
#define E_SOIL  2   // ADC am dat ngoai dai
#define E_DHT   4   // DHT20 loi
#define E_UNCAL 8   // chua hieu chuan am dat

struct Reading {
    float soil, temp, hum, light, dist_mm;
    int soil_mv;
    uint8_t err;
    bool tank_ok;
    int32_t id;          // id lenh readNow, -1 la doc dinh ky
};

struct Meas {            // ket qua lenh measure
    int32_t id;
    float dist_mm, dist_sd, soil, soil_sd;
    int n, n_ok;
};

struct Out { uint8_t kind; Reading r; Meas m; };     // task_sense -> task_serial (0 data, 1 meas)
struct SenseReq { uint8_t kind; int32_t id; int n; }; // task_serial -> task_sense (1 readNow, 2 measure)

enum { SRC_SERIAL = 0, SRC_WEB = 1, SRC_BENCH = 2 };
struct BCmd { uint8_t cmd, arg, src; int32_t id; uint16_t n, hz; };   // -> task_espnow
struct BRes { bool ok; uint8_t res; bool pump, fan; };              // task_espnow -> web

struct State {
    Reading r;
    bool pump, fan, link_b;
    uint32_t b_ms;
    bool tank_ok;        // con nuoc tren muc hut (task_sense cap nhat, dang bom thi 0,3 s/lan)
    uint8_t gw_fault;    // khoa loi tu Gateway (ma FT_*)
    bool busy;           // dang trong chu ky tuoi -> khong OTA
};

extern State g;
extern SemaphoreHandle_t g_mtx;
extern QueueHandle_t q_out, q_req, q_cmd, q_web;

// serial_link.cpp
void slog(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
void link_send(const String &s);
void link_ack(int32_t id, bool ok, const char *err = nullptr, const String &extra = "");
void link_begin();
void task_serial(void *);
String fnum(float v, int d = 1);

// sensors.cpp
void sensors_begin();
void task_sense(void *);
void soil_calibrate(int32_t id, const char *point);
void tank_set_dmax(int32_t id, float mm);
float tank_dmax();
// gia lap so do de thu khi chua co dat, bon nuoc. Ban tin co "sim":1, KHONG dung lam so lieu bao cao
void sim_set(bool on, float soil, float dist, float dd, float dm, float temp);
void sim_pumped();
bool sim_on();

// espnow_a.cpp
void espnow_begin();
void task_espnow(void *);
uint8_t pkt_fault();

// web.cpp
void web_begin();
void task_web(void *);

// ota.cpp
void ota_begin();
void task_ota(void *);
void ota_check_now();
const char *ota_state();
