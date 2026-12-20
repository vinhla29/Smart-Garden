// vesp.h - Wi-Fi, ESP-NOW, NVS, I2C, LED RGB gia cho YoloUNO ao
#pragma once
#include "vcore.h"

typedef int esp_err_t;
#define ESP_OK 0
#define ESP_FAIL -1

// ---------------- Wi-Fi ----------------
enum { WIFI_STA = 1, WIFI_AP = 2, WIFI_AP_STA = 3 };
enum { WL_CONNECTED = 3, WL_DISCONNECTED = 6 };
typedef int WiFiEvent_t;
struct WiFiEventInfo_t { struct { int reason; } wifi_sta_disconnected; };
#define ARDUINO_EVENT_WIFI_STA_DISCONNECTED 1
#define ARDUINO_EVENT_WIFI_STA_GOT_IP 2
typedef int wifi_interface_t;
#define WIFI_IF_STA 0
typedef int wifi_second_chan_t;
#define WIFI_SECOND_CHAN_NONE 0
struct IPAddress {
    int last;
    String toString() const { return String("10.0.0.") + String(last); }
};
struct VWiFi {
    int node;
    bool mode(int) { return true; }
    void setSleep(bool) {}
    void begin(const char *, const char *) {}
    int status() { return WL_CONNECTED; }
    String macAddress();
    IPAddress localIP() { return {10 + node}; }
    int channel() { return 6; }
    bool softAP(const char *, const char *, int = 1) { return true; }
    void disconnect() {}
    void setAutoReconnect(bool) {}
    void onEvent(void (*)(WiFiEvent_t, WiFiEventInfo_t)) {}
};
VWiFi &v_wifi(int node);
#define WiFi v_wifi(VNODE)
inline esp_err_t esp_wifi_get_channel(uint8_t *ch, wifi_second_chan_t *sc) { *ch = 6; *sc = 0; return ESP_OK; }
inline esp_err_t esp_wifi_set_channel(uint8_t, wifi_second_chan_t) { return ESP_OK; }

// ---------------- ESP-NOW (song radio ao giua 2 node) ----------------
struct esp_now_peer_info_t { uint8_t peer_addr[6]; uint8_t channel; wifi_interface_t ifidx; bool encrypt; };
struct esp_now_recv_info_t { const uint8_t *src_addr; const uint8_t *des_addr; void *rx_ctrl; };
typedef void (*v_recv_cb)(const esp_now_recv_info_t *, const uint8_t *, int);
esp_err_t v_now_reg(int node, v_recv_cb cb);
esp_err_t v_now_send(int node, const uint8_t *mac, const uint8_t *d, size_t n);
esp_err_t v_now_add(int node, const uint8_t *mac);
bool v_now_has(int node, const uint8_t *mac);
void v_read_mac(int node, uint8_t *mac);
inline esp_err_t esp_now_init() { return ESP_OK; }
#define esp_now_register_recv_cb(cb) v_now_reg(VNODE, cb)
#define esp_now_send(m, d, n) v_now_send(VNODE, m, d, n)
#define esp_now_add_peer(pi) v_now_add(VNODE, (pi)->peer_addr)
#define esp_now_is_peer_exist(m) v_now_has(VNODE, m)
#define ESP_MAC_WIFI_STA 0
#define esp_read_mac(m, t) v_read_mac(VNODE, m)

typedef enum { ESP_RST_UNKNOWN, ESP_RST_POWERON, ESP_RST_EXT, ESP_RST_SW, ESP_RST_PANIC, ESP_RST_INT_WDT,
               ESP_RST_TASK_WDT, ESP_RST_WDT, ESP_RST_DEEPSLEEP, ESP_RST_BROWNOUT } esp_reset_reason_t;
inline esp_reset_reason_t esp_reset_reason() { return ESP_RST_POWERON; }

// ---------------- NVS (Preferences), luu trong bo nho ----------------
class Preferences {
    std::string ns;
public:
    bool begin(const char *name, bool = false) { ns = std::to_string(VNODE) + "/" + name + "/"; return true; }
    void end() {}
    int getInt(const char *k, int def);
    void putInt(const char *k, int v);
    float getFloat(const char *k, float def);
    void putFloat(const char *k, float v);
};

// ---------------- I2C: DHT20 ao (28 do C, 65 %) ----------------
class TwoWire {
    uint8_t buf[7];
    int pos = 0;
public:
    void begin(int, int, uint32_t) {}
    void beginTransmission(uint8_t) {}
    void write(uint8_t) {}
    uint8_t endTransmission() { return 0; }
    uint8_t requestFrom(uint8_t addr, uint8_t n);
    int read() { return pos < 7 ? buf[pos++] : 0; }
};
extern TwoWire Wire;

// ---------------- LED RGB tren Node B ----------------
#define NEO_GRB 0
#define NEO_KHZ800 0
void v_led(int node, uint32_t c);
class Adafruit_NeoPixel {
    uint32_t c = 0;
public:
    Adafruit_NeoPixel(int, int, int) {}
    void begin() {}
    void setBrightness(int) {}
    void fill(uint32_t x) { c = x; }
    void show() { v_led(VNODE, c); }
    static uint32_t Color(uint8_t r, uint8_t g, uint8_t b) { return ((uint32_t)r << 16) | ((uint32_t)g << 8) | b; }
};
