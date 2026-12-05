// web.cpp - task_web: webserver tu viet tren Node A, phat trien tu mainserver.cpp (buoi 7). T07
// Xem so do, bat bom/quat khi mat Internet. Lenh di tiep sang Node B qua ESP-NOW, tra ket qua theo ACK.
// Lenh bom tay KHONG qua chan doan, chi bao Gateway ghi nhat ky.
#include "node_a.h"
#include <WiFi.h>
#include <WebServer.h>
#include <ArduinoJson.h>

static WebServer server(80);

static const char PAGE[] PROGMEM = R"HTML(<!DOCTYPE html>
<html lang="vi"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tuoi cay - Node A</title>
<style>
body{font-family:Segoe UI,Arial,sans-serif;background:#eef4f0;margin:0;color:#1d2b22}
header{background:#1e6b45;color:#fff;padding:12px 16px}header h1{margin:0;font-size:1.2em}
.w{max-width:480px;margin:14px auto;padding:0 12px}
.c{background:#fff;border-radius:10px;box-shadow:0 2px 6px rgba(0,0,0,.08);padding:14px;margin-bottom:12px}
.r{display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px solid #eef}.r:last-child{border:0}
b.on{color:#1e6b45}b.off{color:#888}b.bad{color:#c0392b}
button{border:0;border-radius:8px;padding:10px 14px;font-size:1em;margin:4px 4px 0 0;cursor:pointer;background:#cfd8dc}
.p{background:#1e6b45;color:#fff}#m{font-size:.9em;color:#555}
</style></head><body>
<header><h1>Tưới cây — Node A (YoloUNO)</h1><small id="fw"></small></header>
<div class="w">
<div class="c">
<div class="r"><span>Ẩm đất</span><b id="soil">--</b></div>
<div class="r"><span>Nhiệt độ / độ ẩm</span><b id="th">--</b></div>
<div class="r"><span>Ánh sáng</span><b id="light">--</b></div>
<div class="r"><span>Khoảng cách tới mặt nước</span><b id="dist">--</b></div>
<div class="r"><span>Bồn</span><b id="tank">--</b></div>
</div>
<div class="c">
<div class="r"><span>Bơm</span><b id="pump">--</b></div>
<div class="r"><span>Quạt</span><b id="fan">--</b></div>
<div class="r"><span>Liên lạc Node B</span><b id="lb">--</b></div>
<button class="p" onclick="pump()">Bơm 5 giây</button><button onclick="post('/api/stop',{})">Dừng bơm</button>
<button onclick="post('/api/fan',{state:true})">Bật quạt</button><button onclick="post('/api/fan',{state:false})">Tắt quạt</button>
<p id="m"></p></div>
<div class="c"><div class="r"><span>Wi-Fi</span><b id="wifi">--</b></div><div class="r"><span>OTA</span><b id="ota">--</b></div></div>
<small>Tự làm mới mỗi 5 giây</small></div>
<script>
const $=i=>document.getElementById(i);
const f=(v,u)=>v===null?'--':v.toFixed(1)+u;
const ob=(e,v)=>{e.textContent=v?'BẬT':'TẮT';e.className=v?'on':'off'};
async function load(){try{const s=await (await fetch('/api/status')).json();
$('soil').textContent=f(s.soil,' %');$('th').textContent=f(s.temp,' °C')+' / '+f(s.hum,' %');
$('light').textContent=f(s.light,' %');$('dist').textContent=f(s.dist_mm,' mm');
$('tank').textContent=s.tank_ok?'Còn nước':'CẠN / lỗi siêu âm';$('tank').className=s.tank_ok?'on':'bad';
ob($('pump'),s.pump);ob($('fan'),s.fan);$('lb').textContent=s.link_b?'OK':'MẤT';$('lb').className=s.link_b?'on':'bad';
$('wifi').textContent=s.wifi;$('ota').textContent=s.ota;$('fw').textContent=s.fw+' · uptime '+s.up+' s';
}catch(e){$('m').textContent='Không đọc được trạng thái'}}
async function post(u,b){$('m').textContent='Đang gửi...';try{const r=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});
const j=await r.json();$('m').textContent=j.ok?'Node B đã nhận (ACK)':('Lỗi: '+j.err);}catch(e){$('m').textContent='Lệnh thất bại'}load();}
function pump(){post('/api/pump',{sec:5})}
load();setInterval(load,5000);
</script></body></html>)HTML";

static void reply(int code, JsonDocument &d) {
    String s;
    serializeJson(d, s);
    server.send(code, "application/json", s);
}

static void put(JsonDocument &d, const char *k, float v) {
    if (isnan(v)) d[k] = nullptr; else d[k] = roundf(v * 10) / 10.0f;
}

static void status() {
    xSemaphoreTake(g_mtx, portMAX_DELAY);
    State s = g;
    xSemaphoreGive(g_mtx);
    JsonDocument d;
    put(d, "soil", s.r.soil); put(d, "temp", s.r.temp); put(d, "hum", s.r.hum);
    put(d, "light", s.r.light); put(d, "dist_mm", s.r.dist_mm);
    d["tank_ok"] = s.r.tank_ok; d["err"] = s.r.err;
    d["pump"] = s.pump; d["fan"] = s.fan; d["link_b"] = s.link_b;
    d["wifi"] = WiFi.status() == WL_CONNECTED ? WiFi.localIP().toString() : String("AP ") + WiFi.softAPIP().toString();
    d["ota"] = ota_state();
    d["fw"] = FW_TITLE " v" FW_VERSION;
    d["up"] = millis() / 1000;
    reply(200, d);
}

// gui lenh sang task_espnow, cho ket qua ACK (toi da 3 lan gui lai ~ 0.8 s)
static void to_b(uint8_t cmd, uint8_t arg, const char *name) {
    BRes r;
    xQueueReset(q_web);
    BCmd c = {cmd, arg, SRC_WEB, -1, 0, 0};
    JsonDocument d;
    if (xQueueSend(q_cmd, &c, pdMS_TO_TICKS(100)) != pdTRUE || xQueueReceive(q_web, &r, pdMS_TO_TICKS(1500)) != pdTRUE) {
        d["ok"] = false; d["err"] = "timeout";
    } else if (!r.ok) {
        d["ok"] = false; d["err"] = "no_ack_b";
    } else {
        d["ok"] = r.res == RS_OK; d["pump"] = r.pump; d["fan"] = r.fan;
        if (r.res != RS_OK) d["err"] = si_reason(r.res);
    }
    // bao Gateway ghi nhat ky lenh tay
    link_send("{\"t\":\"manual\",\"src\":\"web\",\"cmd\":\"" + String(name) + "\",\"arg\":" + String(arg) +
              ",\"ok\":" + String((bool)d["ok"] ? "true" : "false") + "}");
    reply(200, d);
}

static bool body(JsonDocument &in) { return !deserializeJson(in, server.arg("plain")); }

void web_begin() {
    server.on("/", HTTP_GET, []() { server.send_P(200, "text/html; charset=utf-8", PAGE); });
    server.on("/api/status", HTTP_GET, status);
    server.on("/api/pump", HTTP_POST, []() {
        JsonDocument in;
        int sec = body(in) ? (int)(in["sec"] | 5) : 5;
        to_b(C_WATER, (uint8_t)constrain(sec, 1, PUMP_MAX_S), "water");
    });
    server.on("/api/stop", HTTP_POST, []() { to_b(C_STOP, 0, "stop"); });
    server.on("/api/fan", HTTP_POST, []() {
        JsonDocument in;
        if (!body(in) || !in["state"].is<bool>()) { server.send(400, "application/json", "{\"ok\":false,\"err\":\"body {state:bool}\"}"); return; }
        bool on = in["state"];
        to_b(on ? C_FAN_ON : C_FAN_OFF, 0, on ? "fan_on" : "fan_off");
    });
    server.onNotFound([]() { server.send(404, "text/plain", "Not found"); });
    server.begin();
    slog("[WEB] Webserver cong 80");
}

void task_web(void *) {
    for (;;) {
        server.handleClient();
        vTaskDelay(pdMS_TO_TICKS(2));
    }
}
