// serial_link.cpp - task_serial: USB serial Node A <-> Gateway, moi dong mot JSON (dac ta 8.1). F01, T08
// Dong khong bat dau bang '{' la log debug, Gateway bo qua
#include "node_a.h"
#include <ArduinoJson.h>
#include <stdarg.h>
#include <WiFi.h>

static SemaphoreHandle_t out_mtx;
static uint32_t seq = 0;

String fnum(float v, int d) {
    if (isnan(v)) return "null";
    if (v == 0) v = 0;   // bo dau tru cua -0
    char b[24];
    snprintf(b, sizeof(b), "%.*f", d, v);
    return String(b);
}

void slog(const char *fmt, ...) {
    char buf[256];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    link_send(buf);
}

void link_send(const String &s) {
    if (out_mtx) xSemaphoreTake(out_mtx, portMAX_DELAY);
    Serial.println(s);
    if (out_mtx) xSemaphoreGive(out_mtx);
}

void link_ack(int32_t id, bool ok, const char *err, const String &extra) {
    String j = "{\"t\":\"ack\",\"id\":" + String(id) + ",\"ok\":" + (ok ? "true" : "false");
    if (err) j += ",\"err\":\"" + String(err) + "\"";
    if (extra.length()) j += "," + extra;
    link_send(j + "}");
}

void link_begin() { out_mtx = xSemaphoreCreateMutex(); }

static void send_hello() {
    link_send("{\"t\":\"hello\",\"fw_title\":\"" FW_TITLE "\",\"fw_version\":\"" FW_VERSION "\",\"mac\":\"" +
              WiFi.macAddress() + "\",\"dmax\":" + fnum(tank_dmax(), 0) + "}");
}

static void send_data(const Reading &r) {
    xSemaphoreTake(g_mtx, portMAX_DELAY);
    g.r = r;
    bool pump = g.pump, fan = g.fan, lb = g.link_b;
    xSemaphoreGive(g_mtx);
    String j = "{\"t\":\"data\",\"seq\":" + String(++seq);
    if (r.id >= 0) j += ",\"id\":" + String(r.id);
    j += ",\"soil\":" + fnum(r.soil) + ",\"temp\":" + fnum(r.temp) + ",\"hum\":" + fnum(r.hum) +
         ",\"light\":" + fnum(r.light, 0) + ",\"dist_mm\":" + fnum(r.dist_mm, 0) + ",\"tank_ok\":" + String(r.tank_ok ? 1 : 0) +
         ",\"pump\":" + String(pump ? 1 : 0) + ",\"fan\":" + String(fan ? 1 : 0) + ",\"link_b\":" + String(lb ? 1 : 0) +
         ",\"soil_mv\":" + String(r.soil_mv) + ",\"err\":" + String(r.err) + (sim_on() ? ",\"sim\":1}" : "}");
    link_send(j);
}

static void send_meas(const Meas &m) {
    link_send("{\"t\":\"meas\",\"id\":" + String(m.id) + ",\"dist_mm\":" + fnum(m.dist_mm) + ",\"soil\":" + fnum(m.soil) +
              ",\"dist_sd\":" + fnum(m.dist_sd, 2) + ",\"soil_sd\":" + fnum(m.soil_sd, 2) + ",\"n\":" + String(m.n) +
              ",\"n_ok\":" + String(m.n_ok) + (sim_on() ? ",\"sim\":1}" : "}"));
}

static void to_b(int32_t id, uint8_t cmd, uint8_t arg) {
    BCmd c = {cmd, arg, SRC_SERIAL, id, 0, 0};
    if (xQueueSend(q_cmd, &c, pdMS_TO_TICKS(50)) != pdTRUE) link_ack(id, false, "queue_full");
}

static void handle(const String &line) {
    JsonDocument in;
    if (deserializeJson(in, line)) { slog("[LINK] JSON loi: %s", line.c_str()); return; }
    String t = in["t"] | "cmd";
    if (t == "state") {   // Gateway bao khoa loi / dang trong chu ky tuoi
        xSemaphoreTake(g_mtx, portMAX_DELAY);
        if (in["fault"].is<int>()) g.gw_fault = in["fault"];
        if (in["busy"].is<int>()) g.busy = (int)in["busy"] != 0;
        xSemaphoreGive(g_mtx);
        return;
    }
    int32_t id = in["id"] | -1;
    String cmd = in["cmd"] | "";
    if (cmd == "water" && in["ds"].is<int>())   // {"cmd":"water","ds":35} = 3,5 s
        to_b(id, C_WATER_DS, (uint8_t)constrain((int)in["ds"], 1, PUMP_MAX_S * 10));
    else if (cmd == "water") to_b(id, C_WATER, (uint8_t)constrain((int)(in["sec"] | 5), 1, 255));
    else if (cmd == "stop") to_b(id, C_STOP, 0);
    else if (cmd == "fan") to_b(id, (in["state"] | false) ? C_FAN_ON : C_FAN_OFF, 0);
    else if (cmd == "readNow" || cmd == "measure") {
        SenseReq rq = {(uint8_t)(cmd == "readNow" ? 1 : 2), id, in["n"] | 15};
        if (xQueueSend(q_req, &rq, pdMS_TO_TICKS(50)) != pdTRUE) link_ack(id, false, "busy");
    } else if (cmd == "calibrate") soil_calibrate(id, in["point"] | "");
    else if (cmd == "dmax") tank_set_dmax(id, in["mm"] | 0.0f);   // {"cmd":"dmax","mm":135}; 0 = ve D_MAX_MM
    else if (cmd == "sim") {   // {"cmd":"sim","on":true,"soil":30,"dist_mm":80,"dd":12,"dm":8}; dist_mm -1 = mat phan hoi
        sim_set(in["on"] | true, in["soil"] | NAN, in["dist_mm"] | NAN, in["dd"] | 0.0f, in["dm"] | 0.0f, in["temp"] | NAN);
        link_ack(id, true);
    }
    else if (cmd == "otaCheck") { ota_check_now(); link_ack(id, true); }
    else if (cmd == "bench") {   // do mat goi ESP-NOW (Chuong 4 #4)
        BCmd c = {C_NONE, 0, SRC_BENCH, id, (uint16_t)(in["n"] | 500), (uint16_t)(in["hz"] | 10)};
        xQueueSend(q_cmd, &c, pdMS_TO_TICKS(50));
    } else if (cmd == "hello") { send_hello(); link_ack(id, true); }
    else link_ack(id, false, "unknown_cmd");
}

void task_serial(void *) {
    send_hello();
    String line;
    uint32_t hello_ms = millis();
    for (;;) {
        while (Serial.available()) {
            char ch = (char)Serial.read();
            if (ch == '\n' || ch == '\r') {
                line.trim();
                if (line.length() && line[0] == '{') handle(line);
                line = "";
            } else if (line.length() < 300) line += ch;
        }
        Out o;
        while (xQueueReceive(q_out, &o, 0) == pdTRUE) {
            if (o.kind == 0) send_data(o.r);
            else send_meas(o.m);
        }
        if (millis() - hello_ms > 60000) { send_hello(); hello_ms = millis(); }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
