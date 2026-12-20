// ota.cpp - task_ota: OTA cho Node A qua HTTP device API cua CoreIOT bang token cua device con SI-Sensor. T14
// 1. GET /api/v1/{token}/attributes?sharedKeys=fw_title,fw_version,...  (moi 60 s hoac khi Gateway bao)
// 2. Khac phien ban -> GET /api/v1/{token}/firmware?title=..&version=..  ghi bang Update, khoi dong lai
// 3. Bao current_fw_title, current_fw_version, fw_state qua POST /api/v1/{token}/telemetry
// Khong bat dau OTA khi dang trong chu ky tuoi (g.busy).
#include <memory>
#include "node_a.h"
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <Update.h>
#include <Preferences.h>
#include <ArduinoJson.h>
#include "mbedtls/sha256.h"

static TaskHandle_t h_ota;
static char st[24] = "IDLE";

const char *ota_state() { return st; }
void ota_check_now() { if (h_ota) xTaskNotifyGive(h_ota); }

static String base() {
    String u = String(COREIOT_HTTPS ? "https://" : "http://") + COREIOT_HOST + ":" + String(COREIOT_PORT);
    return u + "/api/v1/" + SENSOR_TOKEN;
}

// client phai song lau hon HTTPClient (HTTPClient goi client khi huy) -> khai bao unique_ptr TRUOC HTTPClient
static WiFiClient *client() {
    if (COREIOT_HTTPS) { auto *c = new WiFiClientSecure(); c->setInsecure(); return c; }
    return new WiFiClient();
}

static bool post_tm(const String &j) {
    std::unique_ptr<WiFiClient> c(client());
    HTTPClient h;
    bool ok = false;
    if (h.begin(*c, base() + "/telemetry")) {
        h.addHeader("Content-Type", "application/json");
        ok = h.POST(j) == 200;
        h.end();
    }
    return ok;
}

static void state(const char *s, const char *err = nullptr) {
    strncpy(st, s, sizeof(st) - 1);
    slog("[OTA] fw_state = %s %s", s, err ? err : "");
    post_tm(String("{\"fw_state\":\"") + s + "\"" + (err ? String(",\"fw_error\":\"") + err + "\"" : "") + "}");
}

static void current(const char *s) {
    String j = "{\"current_fw_title\":\"" FW_TITLE "\",\"current_fw_version\":\"" FW_VERSION "\"";
    if (s) j += String(",\"fw_state\":\"") + s + "\"";
    post_tm(j + "}");
}

static void hex(const uint8_t *in, char *out) {
    const char *h = "0123456789abcdef";
    for (int i = 0; i < 32; i++) { out[2 * i] = h[in[i] >> 4]; out[2 * i + 1] = h[in[i] & 15]; }
    out[64] = 0;
}

static bool download(const String &title, const String &ver, const String &sum, const String &algo) {
    state("DOWNLOADING");
    std::unique_ptr<WiFiClient> c(client());
    HTTPClient h;
    h.setTimeout(15000);
    if (!h.begin(*c, base() + "/firmware?title=" + title + "&version=" + ver) || h.GET() != 200) {
        h.end(); state("FAILED", "http"); return false;
    }
    int len = h.getSize();
    if (len <= 0 || !Update.begin(len)) { h.end(); state("FAILED", "update_begin"); return false; }
    mbedtls_sha256_context sha;
    mbedtls_sha256_init(&sha);
    mbedtls_sha256_starts(&sha, 0);
    WiFiClient *s = h.getStreamPtr();
    uint8_t buf[1024];
    int got = 0, last = -10;
    uint32_t t0 = millis(), rx = millis();
    while (got < len) {
        size_t a = s->available();
        if (a) {
            int n = s->readBytes(buf, min(a, sizeof(buf)));
            if (n <= 0 || Update.write(buf, n) != (size_t)n) break;
            mbedtls_sha256_update(&sha, buf, n);
            got += n;
            rx = millis();
            int pct = (int)(100LL * got / len);
            if (pct - last >= 10) { slog("[OTA] %d%%", pct); last = pct; }
        } else {
            if (!s->connected() || millis() - rx > 20000) break;
            delay(2);
        }
    }
    h.end();
    uint8_t dg[32];
    mbedtls_sha256_finish(&sha, dg);
    mbedtls_sha256_free(&sha);
    if (got != len) { Update.abort(); state("FAILED", "incomplete"); return false; }
    slog("[OTA] Tai %d byte trong %lu ms", got, (unsigned long)(millis() - t0));
    state("DOWNLOADED");
    if (algo.equalsIgnoreCase("SHA256")) {
        char hx[65];
        hex(dg, hx);
        if (!sum.equalsIgnoreCase(hx)) { Update.abort(); state("FAILED", "checksum"); return false; }
    }
    if (!Update.end(true)) { state("FAILED", Update.errorString()); return false; }
    state("VERIFIED");
    Preferences p;
    p.begin("ota", false);
    p.putString("pending", ver);
    p.end();
    state("UPDATING");
    return true;
}

static void check() {
    if (WiFi.status() != WL_CONNECTED) return;
    if (g.busy) { slog("[OTA] Dang chu ky tuoi -> hoan kiem tra"); return; }
    std::unique_ptr<WiFiClient> c(client());
    HTTPClient h;
    String body;
    int code = -1;
    if (h.begin(*c, base() + "/attributes?sharedKeys=fw_title,fw_version,fw_checksum,fw_checksum_algorithm")) {
        code = h.GET();
        if (code == 200) body = h.getString();
        h.end();
    }
    if (code != 200) { slog("[OTA] Doc attribute loi HTTP %d", code); return; }
    JsonDocument d;
    if (deserializeJson(d, body)) return;
    String title = d["shared"]["fw_title"] | "", ver = d["shared"]["fw_version"] | "";
    String sum = d["shared"]["fw_checksum"] | "", algo = d["shared"]["fw_checksum_algorithm"] | "SHA256";
    if (title.isEmpty() || title != FW_TITLE || ver == FW_VERSION) return;
    slog("[OTA] Ban moi %s: %s -> %s", title.c_str(), FW_VERSION, ver.c_str());
    if (download(title, ver, sum, algo)) { delay(1000); ESP.restart(); }
}

void task_ota(void *) {
    h_ota = xTaskGetCurrentTaskHandle();
    Preferences p;
    p.begin("ota", false);
    String pend = p.getString("pending", "");
    if (pend.length()) p.remove("pending");
    p.end();
    if (pend.length() && pend == FW_VERSION) { strcpy(st, "UPDATED"); slog("[OTA] Cap nhat xong len %s", FW_VERSION); current("UPDATED"); }
    else if (pend.length()) { current(nullptr); state("FAILED", "boot_version"); }
    else current(nullptr);
    for (;;) {
        check();
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(OTA_MS));
    }
}

void ota_begin() {
    if (!strlen(SENSOR_TOKEN) || WiFi.status() != WL_CONNECTED) { slog("[OTA] Chua co token/Wi-Fi -> tat OTA"); return; }
    xTaskCreatePinnedToCore(task_ota, "task_ota", 8192, nullptr, 1, nullptr, 0);
}
