// vboard.cpp - 2 YoloUNO ao chay firmware THAT cua Node A va Node B tren PC, noi bang ESP-NOW ao,
// cam vao 1 bon nuoc ao (dau hut bom cao hon day). CHI DE THU LOGIC KHI CHUA CO MACH, so lieu la gia lap.
//   Serial Node A -> TCP 127.0.0.1:7712 (Gateway: node_a.port: socket://127.0.0.1:7712), Node B -> man hinh
//   go lenh: {"cmd":"water","sec":15} (gui vao Serial Node A), fill 500, level 130, soil 30, fail, stat, q
#define NOMINMAX
#include <winsock2.h>
#include <windows.h>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <iostream>
#include <map>
#include <mutex>
#include <random>
#include <thread>
#include <vector>
#include "fake/vcore.h"
#include "fake/vesp.h"
#undef Serial
#undef WiFi
#undef digitalWrite
#undef pulseIn
#undef analogReadMilliVolts

using namespace std::chrono;
void a_setup(); void a_loop(); void b_setup(); void b_loop();
extern const int VA_ECHO, VA_SOIL, VA_LIGHT, VB_PUMP, VB_FAN, VB_RELAY_ON;   // pins.h that (vstub_*.cpp)

// ================= thoi gian =================
static double SPEED = 1;
static const steady_clock::time_point T0 = steady_clock::now();
static double now_ms() { return duration<double, std::milli>(steady_clock::now() - T0).count() * SPEED; }
uint32_t millis() { return (uint32_t)now_ms(); }
uint32_t micros() { return (uint32_t)(now_ms() * 1000); }
static steady_clock::time_point real_at(TickType_t t) {
    return steady_clock::now() + duration_cast<steady_clock::duration>(duration<double, std::milli>(t / SPEED));
}
void delay(uint32_t ms) { std::this_thread::sleep_for(duration<double, std::milli>(ms / SPEED)); }
void vTaskDelay(TickType_t t) { delay(t); }

static std::mutex rmtx;
static std::mt19937 rng(1);
uint32_t esp_random() { std::lock_guard<std::mutex> l(rmtx); return rng(); }
static double gauss(double sd) { std::lock_guard<std::mutex> l(rmtx); return std::normal_distribution<double>(0, sd)(rng); }

// ================= FreeRTOS =================
static std::mutex G;
static std::condition_variable CV;
struct VSem { int n, mx; };
struct VQueue { size_t size, len; std::deque<std::vector<uint8_t>> it; std::vector<VQueue *> mem; };

template <class P> static bool wait_for(std::unique_lock<std::mutex> &lk, TickType_t t, P ok) {
    if (t == portMAX_DELAY) { CV.wait(lk, ok); return true; }
    return CV.wait_until(lk, real_at(t), ok);
}
SemaphoreHandle_t xSemaphoreCreateMutex() { return new VSem{1, 1}; }
SemaphoreHandle_t xSemaphoreCreateBinary() { return new VSem{0, 1}; }
BaseType_t xSemaphoreTake(SemaphoreHandle_t s, TickType_t t) {
    std::unique_lock<std::mutex> lk(G);
    if (!wait_for(lk, t, [&] { return s->n > 0; })) return pdFALSE;
    s->n--;
    return pdTRUE;
}
BaseType_t xSemaphoreGive(SemaphoreHandle_t s) {
    { std::lock_guard<std::mutex> l(G); if (s->n < s->mx) s->n++; }
    CV.notify_all();
    return pdTRUE;
}
QueueHandle_t xQueueCreate(UBaseType_t len, UBaseType_t size) { return new VQueue{size, len, {}, {}}; }
BaseType_t xQueueSend(QueueHandle_t q, const void *p, TickType_t t) {
    {
        std::unique_lock<std::mutex> lk(G);
        if (!wait_for(lk, t, [&] { return q->it.size() < q->len; })) return pdFALSE;
        q->it.emplace_back((const uint8_t *)p, (const uint8_t *)p + q->size);
    }
    CV.notify_all();
    return pdTRUE;
}
BaseType_t xQueueOverwrite(QueueHandle_t q, const void *p) {
    { std::lock_guard<std::mutex> l(G); q->it.clear(); q->it.emplace_back((const uint8_t *)p, (const uint8_t *)p + q->size); }
    CV.notify_all();
    return pdTRUE;
}
BaseType_t xQueueReceive(QueueHandle_t q, void *p, TickType_t t) {
    {
        std::unique_lock<std::mutex> lk(G);
        if (!wait_for(lk, t, [&] { return !q->it.empty(); })) return pdFALSE;
        memcpy(p, q->it.front().data(), q->size);
        q->it.pop_front();
    }
    CV.notify_all();
    return pdTRUE;
}
QueueSetHandle_t xQueueCreateSet(UBaseType_t) { return new VQueue{0, 0, {}, {}}; }
BaseType_t xQueueAddToSet(QueueSetMemberHandle_t q, QueueSetHandle_t s) { s->mem.push_back(q); return pdPASS; }
QueueSetMemberHandle_t xQueueSelectFromSet(QueueSetHandle_t s, TickType_t t) {
    std::unique_lock<std::mutex> lk(G);
    VQueue *r = nullptr;
    wait_for(lk, t, [&] { for (auto q : s->mem) if (!q->it.empty()) { r = q; return true; } return false; });
    return r;
}
BaseType_t xTaskCreate(TaskFunction_t f, const char *, uint32_t, void *a, UBaseType_t, TaskHandle_t *) {
    std::thread([f, a] { f(a); }).detach();
    return pdPASS;
}

// ================= man hinh =================
static std::mutex pmtx;
static bool verbose = false;
static void say(const char *who, const std::string &s) {
    std::lock_guard<std::mutex> l(pmtx);
    printf("[%7.2f s] %s %s\n", now_ms() / 1000, who, s.c_str());
    fflush(stdout);
}

// ================= bon nuoc ao =================
// dien tich mat nuoc loe len tren: A0 * (1 + h/80), h = mm nuoc tren day. Bom chi hut duoc khi mat nuoc tren dau hut.
static struct World {
    double A0 = 15000, d_bot = 150, d_in = 140;  // sieu am -> day, sieu am -> mat nuoc luc bom bat dau hut khi
    double q = 35, t_dead = 0.4, rise = 0.03;     // mL/s, s nuoc chay het ong, % am dat / mL
    double h = 90, soil = 30, evap = 0.2, d_top = 20;  // evap: % am dat mat moi phut; d_top: mieng bon (tran)
    bool pump = false, fan = false, us_fail = false, bucket = false;   // bucket: ong tuoi dua ra xo (hieu chuan)
    double on_at = 0, off_at = 0, dry_s = 0, dry_start = -1, out_ml = 0, run_ml = 0;
    std::string stop_why;
    uint32_t led = 0;
    double v(double x) const { return A0 * (x + x * x / 160) / 1000; }                   // mL tren day
    double h_of(double ml) const { return 80 * (sqrt(1 + 1000 * ml / (A0 * 40)) - 1); }
    double d() const { return d_bot - h; }
} W;
static std::mutex wmtx;

static void world_tick() {
    double last = now_ms();
    for (;;) {
        std::this_thread::sleep_for(milliseconds(2));
        std::lock_guard<std::mutex> l(wmtx);
        double t = now_ms(), dt = (t - last) / 1000;
        last = t;
        W.soil = std::max(0.0, W.soil - dt * W.evap / 60);
        if (!W.pump || t - W.on_at < W.t_dead * 1000) continue;
        double h_in = W.d_bot - W.d_in;
        if (W.h <= h_in + 1e-6) {                              // mat nuoc o dau hut: bom hut khi
            if (W.dry_start < 0) { W.dry_start = t; say("BON|", "!!! BOM HUT KHI - CHAY KHO (mat nuoc toi dau hut)"); }
            W.dry_s += dt;
            continue;
        }
        double ml = std::min(W.q * dt, W.v(W.h) - W.v(h_in));
        W.h = W.h_of(W.v(W.h) - ml);
        if (W.h < h_in) W.h = h_in;
        W.out_ml += ml;
        W.run_ml += ml;
        if (!W.bucket) W.soil = std::min(95.0, W.soil + W.rise * ml);
    }
}

void v_digitalWrite(int node, int pin, int val) {
    if (node != 2) return;
    bool on = val == VB_RELAY_ON;
    std::lock_guard<std::mutex> l(wmtx);
    if (pin == VB_FAN) W.fan = on;
    if (pin != VB_PUMP || on == W.pump) return;
    W.pump = on;
    char b[200];
    if (on) {
        W.on_at = now_ms(); W.run_ml = 0; W.dry_start = -1;
        snprintf(b, sizeof(b), "relay bom BAT, mat nuoc d = %.1f mm (dau hut %.0f, day %.0f)", W.d(), W.d_in, W.d_bot);
    } else {
        W.off_at = now_ms();
        double dry = W.dry_start < 0 ? 0 : (W.off_at - W.dry_start) / 1000;
        snprintf(b, sizeof(b), "relay bom TAT sau %.1f s: ra %.0f mL, d = %.1f mm, chay kho %.1f s, nuoc chet duoi dau hut %.0f mL",
                 (W.off_at - W.on_at) / 1000, W.run_ml, W.d(), dry, W.v(std::min(W.h, W.d_bot - W.d_in)));
    }
    say("BON|", b);
}

unsigned long v_pulseIn(int node, int pin, unsigned long) {
    if (node != 1 || pin != VA_ECHO) return 0;
    std::lock_guard<std::mutex> l(wmtx);
    if (W.us_fail) return 0;
    double d = W.d() + gauss(0.7) + (W.pump ? gauss(1.2) : 0);   // dang bom: mat nuoc gon song
    return (unsigned long)(d / 0.1715);
}

int v_analogmv(int node, int pin) {
    if (node != 1) return 0;
    std::lock_guard<std::mutex> l(wmtx);
    if (pin == VA_SOIL) return (int)(W.soil / 100 * 1900 + gauss(4));   // que 2 dau: uot mV tang
    if (pin == VA_LIGHT) return 1800;
    return 0;
}

void v_led(int, uint32_t c) { W.led = c; }

// ================= NVS, I2C =================
static std::map<std::string, double> nvs;
static std::mutex nmtx;
int Preferences::getInt(const char *k, int d) { std::lock_guard<std::mutex> l(nmtx); auto i = nvs.find(ns + k); return i == nvs.end() ? d : (int)i->second; }
void Preferences::putInt(const char *k, int v) { std::lock_guard<std::mutex> l(nmtx); nvs[ns + k] = v; }
float Preferences::getFloat(const char *k, float d) { std::lock_guard<std::mutex> l(nmtx); auto i = nvs.find(ns + k); return i == nvs.end() ? d : (float)i->second; }
void Preferences::putFloat(const char *k, float v) { std::lock_guard<std::mutex> l(nmtx); nvs[ns + k] = v; }

TwoWire Wire;
uint8_t TwoWire::requestFrom(uint8_t, uint8_t n) {
    uint32_t rh = (uint32_t)(0.65 * 1048576), t = (uint32_t)((28.0 + 50) / 200 * 1048576);
    buf[0] = 0x1C; buf[1] = rh >> 12; buf[2] = rh >> 4; buf[3] = ((rh & 0xF) << 4) | (t >> 16); buf[4] = t >> 8; buf[5] = t;
    uint8_t c = 0xFF;
    for (int i = 0; i < 6; i++) { c ^= buf[i]; for (int b = 0; b < 8; b++) c = (c & 0x80) ? (uint8_t)((c << 1) ^ 0x31) : (uint8_t)(c << 1); }
    buf[6] = c;
    pos = 0;
    return n;
}

// ================= ESP-NOW ao =================
static const uint8_t BCAST[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static v_recv_cb cbs[3];
static std::vector<std::vector<uint8_t>> peers[3];
static double loss = 0;
struct Air { int from; uint8_t dst[6]; std::vector<uint8_t> d; double at; };
static std::deque<Air> air;
static std::mutex amtx;

static std::vector<uint8_t> mac_of(int node) {     // MAC cua node = MAC ma node kia khai bao la peer
    std::lock_guard<std::mutex> l(amtx);
    for (auto &p : peers[3 - node]) if (memcmp(p.data(), BCAST, 6)) return p;
    return {0x02, 0, 0, 0, 0, (uint8_t)node};
}
esp_err_t v_now_reg(int node, v_recv_cb cb) { cbs[node] = cb; return ESP_OK; }
esp_err_t v_now_add(int node, const uint8_t *m) { std::lock_guard<std::mutex> l(amtx); peers[node].emplace_back(m, m + 6); return ESP_OK; }
bool v_now_has(int node, const uint8_t *m) {
    std::lock_guard<std::mutex> l(amtx);
    for (auto &p : peers[node]) if (!memcmp(p.data(), m, 6)) return true;
    return false;
}
esp_err_t v_now_send(int node, const uint8_t *mac, const uint8_t *d, size_t n) {
    Air a{node, {}, std::vector<uint8_t>(d, d + n), now_ms() + 2};
    memcpy(a.dst, mac, 6);
    std::lock_guard<std::mutex> l(amtx);
    air.push_back(a);
    return ESP_OK;
}
void v_read_mac(int node, uint8_t *m) { auto x = mac_of(node); memcpy(m, x.data(), 6); }

static void radio() {
    for (;;) {
        std::this_thread::sleep_for(milliseconds(1));
        std::vector<Air> go;
        {
            std::lock_guard<std::mutex> l(amtx);
            while (!air.empty() && air.front().at <= now_ms()) { go.push_back(air.front()); air.pop_front(); }
        }
        for (auto &a : go) {
            int to = 3 - a.from;
            auto me = mac_of(to), src = mac_of(a.from);
            if (memcmp(a.dst, BCAST, 6) && memcmp(a.dst, me.data(), 6)) continue;   // sai dia chi
            if (loss > 0 && (esp_random() % 10000) < loss * 100) continue;
            esp_now_recv_info_t info{src.data(), a.dst, nullptr};
            if (cbs[to]) cbs[to](&info, a.d.data(), (int)a.d.size());
        }
    }
}

// ================= Wi-Fi, Serial =================
static VWiFi wifis[3] = {{0}, {1}, {2}};
VWiFi &v_wifi(int node) { return wifis[node]; }
String VWiFi::macAddress() {
    auto m = mac_of(node);
    char b[20];
    snprintf(b, sizeof(b), "%02X:%02X:%02X:%02X:%02X:%02X", m[0], m[1], m[2], m[3], m[4], m[5]);
    return String(b);
}

static VSerial sers[3] = {{0, {}}, {1, {}}, {2, {}}};
static std::string line_buf[3];
static std::mutex smtx;
static SOCKET client = INVALID_SOCKET;
static std::string last_b;

VSerial *v_serial(int node) { return &sers[node]; }
static void on_line(int node, const std::string &s) {
    if (node == 1) {
        if (!verbose && s.find("\"t\":\"data\"") != std::string::npos) return;
        say("A  |", s);
    } else {
        if (s.rfind("TAT bom (", 0) == 0) { std::lock_guard<std::mutex> l(wmtx); W.stop_why = s.substr(9, s.size() - 10); }
        if (s.rfind("Node B MAC", 0) == 0 && s == last_b) return;
        if (s.rfind("Node B MAC", 0) == 0) last_b = s;
        say("  B|", s);
    }
}
void VSerial::out(const std::string &s) {
    std::vector<std::string> lines;
    {
        std::lock_guard<std::mutex> l(smtx);
        if (node == 1 && client != INVALID_SOCKET) send(client, s.data(), (int)s.size(), 0);
        for (char c : s) {
            if (c == '\n') { lines.push_back(line_buf[node]); line_buf[node].clear(); }
            else if (c != '\r') line_buf[node] += c;
        }
    }
    for (auto &x : lines) on_line(node, x);
}
int VSerial::printf(const char *f, ...) {
    char b[512];
    va_list ap;
    va_start(ap, f);
    int n = vsnprintf(b, sizeof(b), f, ap);
    va_end(ap);
    out(b);
    return n;
}
int VSerial::available() { std::lock_guard<std::mutex> l(smtx); return (int)rx.size(); }
int VSerial::read() {
    std::lock_guard<std::mutex> l(smtx);
    if (rx.empty()) return -1;
    int c = (uint8_t)rx[0];
    rx.erase(0, 1);
    return c;
}
static void to_a(const std::string &s) { std::lock_guard<std::mutex> l(smtx); sers[1].rx += s + "\n"; }

static void tcp_server(int port) {
    SOCKET srv = socket(AF_INET, SOCK_STREAM, 0);
    BOOL yes = TRUE;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, (const char *)&yes, sizeof(yes));
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_port = htons((u_short)port);
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (bind(srv, (sockaddr *)&a, sizeof(a)) || listen(srv, 1)) { say("SYS|", "khong mo duoc cong TCP"); return; }
    for (;;) {
        SOCKET c = accept(srv, nullptr, nullptr);
        if (c == INVALID_SOCKET) continue;
        { std::lock_guard<std::mutex> l(smtx); client = c; }
        say("SYS|", "Gateway da ket noi Serial Node A");
        char b[512];
        int n;
        while ((n = recv(c, b, sizeof(b), 0)) > 0) { std::lock_guard<std::mutex> l(smtx); sers[1].rx.append(b, n); }
        { std::lock_guard<std::mutex> l(smtx); client = INVALID_SOCKET; }
        closesocket(c);
        say("SYS|", "Gateway ngat ket noi");
    }
}

static void stat() {
    std::lock_guard<std::mutex> l(wmtx);
    char b[240];
    snprintf(b, sizeof(b), "d = %.1f mm, nuoc tren dau hut %.0f mL, nuoc chet %.0f mL, am dat %.1f %%, bom %s, quat %s, "
             "LED B #%06X, tong chay kho %.1f s",
             W.d(), std::max(0.0, W.v(W.h) - W.v(W.d_bot - W.d_in)), W.v(std::min(W.h, W.d_bot - W.d_in)), W.soil,
             W.pump ? "BAT" : "tat", W.fan ? "BAT" : "tat", W.led, W.dry_s);
    say("BON|", b);
}

// 1 dong trang thai bon cho trang mo phong (run_sim.py), goi khi dang giu wmtx
static void json_state() {
    double h_in = W.d_bot - W.d_in, t = now_ms();
    std::lock_guard<std::mutex> l(pmtx);
    printf("@W {\"t\":%.2f,\"speed\":%.1f,\"d\":%.2f,\"d_in\":%.1f,\"d_bot\":%.1f,\"d_top\":%.1f,\"A0\":%.0f,"
           "\"ml\":%.1f,\"dead\":%.1f,\"full\":%.1f,\"soil\":%.2f,\"evap\":%.2f,\"pump\":%d,\"fan\":%d,\"bucket\":%d,"
           "\"us_fail\":%d,\"led\":%u,\"dry_now\":%d,\"dry_s\":%.2f,\"out_ml\":%.1f,\"stop\":\"%s\"}\n",
           t / 1000, SPEED, W.d(), W.d_in, W.d_bot, W.d_top, W.A0, std::max(0.0, W.v(W.h) - W.v(h_in)),
           W.v(std::min(W.h, h_in)), W.v(W.d_bot - W.d_top) - W.v(h_in), W.soil, W.evap, W.pump, W.fan, W.bucket,
           W.us_fail, W.led, W.pump && W.dry_start >= 0, W.dry_s, W.out_ml, W.stop_why.c_str());
    fflush(stdout);
}

static void console() {
    std::string s;
    while (std::getline(std::cin, s)) {
        if (s.empty()) continue;
        if (s[0] == '{') { to_a(s); continue; }
        double x = 0;
        char cmd[16] = {0};
        sscanf(s.c_str(), "%15s %lf", cmd, &x);
        std::string c = cmd;
        if (c == "q") exit(0);
        std::lock_guard<std::mutex> l(wmtx);
        if (c == "json") { json_state(); continue; }
        if (c == "fill") W.h = std::min(W.d_bot - W.d_top, W.h_of(W.v(W.h) + x));
        else if (c == "level") W.h = W.d_bot - std::max(W.d_top, std::min(W.d_bot, x));
        else if (c == "soil") W.soil = x;
        else if (c == "evap") W.evap = x;
        else if (c == "bucket") W.bucket = x != 0;
        else if (c == "fail") W.us_fail = !W.us_fail;
        else if (c != "stat") { say("SYS|", "lenh: {json Node A} | fill mL | level d_mm | soil % | evap %/phut | bucket 0/1 | fail | stat | q"); continue; }
        wmtx.unlock();
        stat();
        wmtx.lock();
    }
}

// ================= kich ban tu dong =================
static int scenario(double dmax, int sec, double t_end) {
    std::this_thread::sleep_for(duration<double>(6 / SPEED));            // 2 node khoi dong, Node B co so muc nuoc
    int id = 1;
    if (dmax > 0) {
        say("SYS|", "Gateway gui muc can moi cho Node A");
        to_a("{\"t\":\"cmd\",\"id\":" + std::to_string(id++) + ",\"cmd\":\"dmax\",\"mm\":" + std::to_string((int)dmax) + "}");
        std::this_thread::sleep_for(duration<double>(1 / SPEED));
    }
    stat();
    say("SYS|", "Gateway ra lenh bom " + std::to_string(sec) + " s (lenh theo giay, khong biet trong bon con bao nhieu)");
    to_a("{\"t\":\"cmd\",\"id\":" + std::to_string(id++) + ",\"cmd\":\"water\",\"sec\":" + std::to_string(sec) + "}");
    double t0 = now_ms();
    for (;;) {
        std::this_thread::sleep_for(milliseconds(20));
        std::lock_guard<std::mutex> l(wmtx);
        if (!W.pump && W.off_at > t0 && now_ms() - W.off_at > 3000) break;
        if (now_ms() - t0 > t_end * 1000) break;
    }
    std::this_thread::sleep_for(duration<double>(1 / SPEED));
    stat();
    std::lock_guard<std::mutex> l(wmtx);
    printf("\n===== KET QUA: bom chay %.1f s, chay kho %.1f s, dung vi \"%s\", con %.0f mL nuoc chet duoi dau hut =====\n",
           (W.off_at - W.on_at) / 1000, W.dry_s, W.stop_why.c_str(), W.v(std::min(W.h, W.d_bot - W.d_in)));
    fflush(stdout);
    return W.dry_s > 0.05 ? 1 : 0;
}

int main(int argc, char **argv) {
    int port = 7712, sec = 15;
    double dmax = 0, level = 60;
    std::string sc;
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        auto nx = [&] { return i + 1 < argc ? atof(argv[++i]) : 0.0; };
        if (a == "--port") port = (int)nx();
        else if (a == "--speed") SPEED = std::max(0.1, nx());
        else if (a == "--level") level = nx();
        else if (a == "--intake") W.d_in = nx();
        else if (a == "--bottom") W.d_bot = nx();
        else if (a == "--loss") loss = nx();
        else if (a == "--dmax") dmax = nx();
        else if (a == "--sec") sec = (int)nx();
        else if (a == "--scenario" && i + 1 < argc) sc = argv[++i];
        else if (a == "-v") verbose = true;
        else { printf("vboard [--port 7712] [--speed 1] [--level 60] [--intake 140] [--bottom 150] [--loss %%] "
                      "[--scenario dry [--dmax mm] [--sec 15]] [-v]\n"); return 2; }
    }
    W.h = W.d_bot - level;
    timeBeginPeriod(1);
    WSADATA wd;
    WSAStartup(MAKEWORD(2, 2), &wd);
    printf("YoloUNO ao: Node A + Node B chay firmware that, bon ao dau hut d = %.0f mm, day d = %.0f mm, toc do x%.1f\n"
           "SO LIEU GIA LAP - KHONG DUNG CHO BAO CAO\n\n", W.d_in, W.d_bot, SPEED);
    std::thread(world_tick).detach();
    std::thread(radio).detach();
    std::thread([] { b_setup(); for (;;) b_loop(); }).detach();
    std::thread([] { a_setup(); for (;;) a_loop(); }).detach();
    if (!sc.empty()) {
        int r = scenario(dmax, sec, 60);
        fflush(stdout);
        _exit(r);
    }
    std::thread(tcp_server, port).detach();
    say("SYS|", "Serial Node A: socket://127.0.0.1:" + std::to_string(port) + " | go 'stat', 'fill 500', '{\"cmd\":\"water\",\"sec\":5}'");
    console();
    return 0;
}
