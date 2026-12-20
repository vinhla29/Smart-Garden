// espnow_a.cpp - task_espnow: gui so do/lenh sang Node B, cho ACK 200 ms, gui lai toi da 3 lan; nhan trang thai Node B. T06
#include "node_a.h"
#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>

static const uint8_t BC[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
static uint8_t b_mac[6] = NODE_B_MAC;
static bool b_known = false;
static SemaphoreHandle_t ack_sem;
static volatile uint16_t wait_seq = 0;
static si_packet_t ack_pkt;
static QueueHandle_t q_b;     // goi DATA tu Node B
static uint16_t seq = 0;
static QueueSetHandle_t q_set;   // tao truoc khi cac task chay: queue con hang thi khong them vao set duoc

static void add_peer(const uint8_t *mac) {
    if (esp_now_is_peer_exist(mac)) return;
    esp_now_peer_info_t pi = {};
    memcpy(pi.peer_addr, mac, 6);
    pi.channel = 0;
    pi.ifidx = WIFI_IF_STA;
    esp_now_add_peer(&pi);
}

#if ESP_ARDUINO_VERSION_MAJOR >= 3
static void on_recv(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
    const uint8_t *mac = info->src_addr;
#else
static void on_recv(const uint8_t *mac, const uint8_t *data, int len) {
#endif
    if (!si_valid(data, len)) return;
    const si_packet_t *p = (const si_packet_t *)data;
    if (p->node_id != NODE_B) return;
    if (!b_known) { memcpy(b_mac, mac, 6); }
    if (p->type == PK_ACK && p->seq == wait_seq) {
        memcpy(&ack_pkt, p, sizeof(ack_pkt));
        xSemaphoreGive(ack_sem);
    } else if (p->type == PK_DATA) {
        xQueueSend(q_b, p, 0);
    }
}

static void learn_b() {
    if (b_known) return;
    add_peer(b_mac);
    b_known = true;
    slog("[ESPNOW] Node B = %02X:%02X:%02X:%02X:%02X:%02X", b_mac[0], b_mac[1], b_mac[2], b_mac[3], b_mac[4], b_mac[5]);
}

uint8_t pkt_fault() {
    if (g.gw_fault) return g.gw_fault;
    if (g.r.err & (E_US | E_SOIL)) return FT_SENSOR_FAULT;
    if (!g.tank_ok) return FT_TANK_EMPTY;
    return FT_OK;
}

static void fill(si_packet_t &p) {
    xSemaphoreTake(g_mtx, portMAX_DELAY);
    p.soil = g.r.soil; p.temp = g.r.temp; p.hum = g.r.hum; p.light = g.r.light; p.dist_mm = g.r.dist_mm;
    p.tank_ok = g.tank_ok;
    p.pump_state = g.pump; p.fan_state = g.fan;
    p.fault = pkt_fault();
    xSemaphoreGive(g_mtx);
}

static void b_seen(bool pump, bool fan, const char *src) {
    xSemaphoreTake(g_mtx, portMAX_DELAY);
    bool ch = g.pump != pump || g.fan != fan || !g.link_b;
    g.pump = pump; g.fan = fan; g.link_b = true; g.b_ms = millis();
    xSemaphoreGive(g_mtx);
    if (ch) link_send("{\"t\":\"act\",\"pump\":" + String(pump) + ",\"fan\":" + String(fan) + ",\"link_b\":1,\"src\":\"" + src + "\"}");
}

// gui lenh, cho ACK cung seq; tries = 1 + so lan gui lai
static bool send_cmd(si_packet_t &p, int retries, bool log) {
    const uint8_t *dst = b_known ? b_mac : BC;
    for (int i = 0; i <= retries; i++) {
        if (i && log) slog("[ESPNOW] Gui lai lan %d seq=%u cmd=%u", i, p.seq, p.cmd);
        xSemaphoreTake(ack_sem, 0);
        wait_seq = p.seq;
        esp_now_send(dst, (uint8_t *)&p, sizeof(p));
        if (xSemaphoreTake(ack_sem, pdMS_TO_TICKS(ACK_TIMEOUT_MS)) == pdTRUE) { learn_b(); return true; }
    }
    if (log) slog("[ESPNOW] KHONG co ACK seq=%u sau %d lan gui lai", p.seq, retries);
    return false;
}

static void bench(const BCmd &c) {
    uint32_t ok = 0, gap = 1000 / max<uint16_t>(c.hz, 1);
    slog("[ESPNOW] Bench %u goi, %u goi/s, khong gui lai", c.n, c.hz);
    for (uint16_t i = 0; i < c.n; i++) {
        uint32_t t0 = millis();
        si_packet_t p;
        si_init(&p, PK_CMD, NODE_A, ++seq);
        fill(p);
        if (send_cmd(p, 0, false)) ok++;
        uint32_t dt = millis() - t0;
        if (dt < gap) vTaskDelay(pdMS_TO_TICKS(gap - dt));
    }
    float loss = 100.0f * (c.n - ok) / max<uint16_t>(c.n, 1);
    link_ack(c.id, true, nullptr, "\"bench\":{\"n\":" + String(c.n) + ",\"acked\":" + String(ok) + ",\"loss_pct\":" + String(loss, 2) + "}");
}

static void do_cmd(const BCmd &c) {
    if (c.src == SRC_BENCH) { bench(c); return; }
    si_packet_t p;
    si_init(&p, PK_CMD, NODE_A, ++seq);
    fill(p);
    p.cmd = c.cmd;
    p.arg = c.arg;
    bool ok = send_cmd(p, MAX_RETRY, true);
    BRes r = {ok, ok ? ack_pkt.reserved[0] : (uint8_t)RS_OK, ok && ack_pkt.pump_state, ok && ack_pkt.fan_state};
    if (ok) b_seen(ack_pkt.pump_state, ack_pkt.fan_state, "ack");
    bool done = ok && r.res == RS_OK;
    if (done && (c.cmd == C_WATER || c.cmd == C_WATER_DS)) sim_pumped();
    if (c.src == SRC_WEB) { xQueueOverwrite(q_web, &r); return; }
    if (!ok) link_ack(c.id, false, "no_ack_b");
    else link_ack(c.id, done, done ? nullptr : si_reason(r.res),
                  "\"pump\":" + String(r.pump ? 1 : 0) + ",\"fan\":" + String(r.fan ? 1 : 0));
}

void espnow_begin() {
    ack_sem = xSemaphoreCreateBinary();
    q_b = xQueueCreate(8, sizeof(si_packet_t));
    q_set = xQueueCreateSet(16);
    xQueueAddToSet(q_cmd, q_set);
    xQueueAddToSet(q_b, q_set);
    seq = esp_random();   // seq ngau nhien: A khoi dong lai khong trung seq cu ma Node B con nho
    if (esp_now_init() != ESP_OK) { slog("[ESPNOW] Khoi tao THAT BAI"); return; }
    esp_now_register_recv_cb(on_recv);
    add_peer(BC);
    static const uint8_t zero[6] = {0};
    if (memcmp(b_mac, zero, 6) != 0) { add_peer(b_mac); b_known = true; }
    uint8_t ch; wifi_second_chan_t sc;
    esp_wifi_get_channel(&ch, &sc);
    slog("[ESPNOW] MAC Node A = %s, kenh %u", WiFi.macAddress().c_str(), ch);
}

void task_espnow(void *) {
    uint32_t next = millis() + 2000;
    bool sent_ok = false;
    for (;;) {
        int32_t w = (int32_t)(next - millis());
        QueueSetMemberHandle_t q = xQueueSelectFromSet(q_set, pdMS_TO_TICKS(w > 100 ? 100 : (w > 0 ? w : 0)));
        if (q == q_cmd) {
            BCmd c;
            if (xQueueReceive(q_cmd, &c, 0)) do_cmd(c);
        } else if (q == q_b) {
            si_packet_t d;
            if (xQueueReceive(q_b, &d, 0)) { learn_b(); b_seen(d.pump_state, d.fan_state, "b"); }
        }
        xSemaphoreTake(g_mtx, portMAX_DELAY);
        bool lost = g.link_b && millis() - g.b_ms > LINK_B_MS;
        if (lost) g.link_b = false;
        bool pump = g.pump, fan = g.fan, ok = g.tank_ok;
        xSemaphoreGive(g_mtx);
        // DATA dinh ky 10 s; dang bom 0,5 s; con nuoc <-> can thi gui ngay (Node B tat bom)
        if (pump && (int32_t)(next - millis()) > TANK_SEND_MS) next = millis() + TANK_SEND_MS;
        if ((int32_t)(millis() - next) >= 0 || ok != sent_ok) {
            si_packet_t p;
            si_init(&p, PK_DATA, NODE_A, ++seq);
            fill(p);
            esp_now_send(b_known ? b_mac : BC, (uint8_t *)&p, sizeof(p));
            sent_ok = ok;
            next = millis() + (pump ? TANK_SEND_MS : ESPNOW_MS);
        }
        if (lost) {
            slog("[ESPNOW] Mat lien lac Node B (> %d s)", LINK_B_MS / 1000);
            link_send("{\"t\":\"act\",\"pump\":" + String(pump) + ",\"fan\":" + String(fan) + ",\"link_b\":0,\"src\":\"timeout\"}");
        }
    }
}
