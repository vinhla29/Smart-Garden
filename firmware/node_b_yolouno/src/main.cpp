// Node B (YoloUNO): chap hanh qua ESP-NOW (T06)
#include <Arduino.h>
#include <WiFi.h>
#include <esp_now.h>
#include <esp_mac.h>
#include <esp_arduino_version.h>
#include <esp_system.h>
#include <Adafruit_NeoPixel.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <freertos/queue.h>
#include "si_protocol.h"
#include "pins.h"
#include "actuator.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#include "secrets.example.h"
#endif

static uint8_t peer[6] = PEER_MAC;
static QueueHandle_t qRx;
static Adafruit_NeoPixel led(1, PIN_RGB, NEO_GRB + NEO_KHZ800);
static volatile uint8_t fault = 0;

// ---------- ESP-NOW ----------
static void handleRaw(const uint8_t *mac, const uint8_t *buf, int len) {
  if (len != sizeof(si_packet_t) || memcmp(mac, peer, 6) != 0) return;
  si_packet_t p;
  memcpy(&p, buf, len);
  xQueueSend(qRx, &p, 0);
}

#if ESP_ARDUINO_VERSION_MAJOR >= 3
static void onRecv(const esp_now_recv_info_t *info, const uint8_t *buf, int len) {
  handleRaw(info->src_addr, buf, len);
}
#else
static void onRecv(const uint8_t *mac, const uint8_t *buf, int len) {
  handleRaw(mac, buf, len);
}
#endif

static void fill(si_packet_t &p, uint8_t type, uint16_t seq) {
  memset(&p, 0, sizeof(p));
  p.type = type;
  p.node_id = NODE_B;
  p.seq = seq;
  p.pump_state = actPump();
  p.fan_state = actFanState();
  p.fault = fault;
}

static void process(const si_packet_t &p) {
  static bool haveLast = false;
  static uint16_t lastSeq;
  static si_packet_t lastAck;

  if (p.node_id != NODE_A) return;
  actLevel(p.tank_ok);
  fault = p.fault;
  if (p.type != SI_CMD) return;

  // lenh trung (do mat ACK): chi tra ACK cu, khong lam lan hai
  if (haveLast && p.seq == lastSeq) {
    esp_now_send(peer, (uint8_t *)&lastAck, sizeof(lastAck));
    return;
  }
  uint8_t r = RS_OK;
  switch (p.cmd) {
    case CMD_NONE:    break;                    // dung de do mat goi
    case CMD_WATER:   r = actPumpOn(p.arg); break;
    case CMD_WATER_DS: r = actPumpMs(p.arg * 100L); break;
    case CMD_STOP:    actPumpOff(); break;
    case CMD_FAN_ON:  actFan(true); break;
    case CMD_FAN_OFF: actFan(false); break;
    default:          r = RS_BADCMD;
  }
  fill(lastAck, SI_ACK, p.seq);
  lastAck.cmd = p.cmd;
  lastAck.reserved[0] = r;
  lastSeq = p.seq;
  haveLast = true;
  esp_now_send(peer, (uint8_t *)&lastAck, sizeof(lastAck));
}

static void taskLink(void *arg) {
  si_packet_t p;
  uint16_t seq = 0;
  uint32_t lastStatus = 0;
  for (;;) {
    if (xQueueReceive(qRx, &p, pdMS_TO_TICKS(100))) process(p);
    if (millis() - lastStatus >= STATUS_MS) {
      lastStatus = millis();
      si_packet_t s;
      fill(s, SI_DATA, ++seq);
      esp_now_send(peer, (uint8_t *)&s, sizeof(s));
    }
  }
}

// ---------- relay va den ----------
static void taskRelay(void *arg) {
  for (;;) {
    actTick();
    vTaskDelay(pdMS_TO_TICKS(50));
  }
}

// xanh duong: dang bom; do: loi / bon can / mat ket noi; xanh la: binh thuong
static void taskLed(void *arg) {
  uint32_t old = 0xFFFFFFFF;
  for (;;) {
    uint32_t c;
    if (actPump())                  c = led.Color(0, 0, 255);
    else if (fault || actTankBad()) c = led.Color(255, 0, 0);
    else                            c = led.Color(0, 255, 0);
    if (c != old) {
      led.fill(c);
      led.show();
      old = c;
    }
    vTaskDelay(pdMS_TO_TICKS(200));
  }
}

// chan doan: ly do khoi dong lai, mat Wi-Fi (Wi-Fi mat thi radio do kenh -> ESP-NOW dut)
static const char *resetName(esp_reset_reason_t r) {
  switch (r) {
    case ESP_RST_POWERON:  return "cap nguon";
    case ESP_RST_SW:       return "phan mem";
    case ESP_RST_PANIC:    return "loi chuong trinh (panic)";
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_WDT:      return "watchdog";
    case ESP_RST_BROWNOUT: return "SUT AP (brownout)";
    default:               return "khac";
  }
}

static void onWifi(WiFiEvent_t e, WiFiEventInfo_t info) {
  if (e == ARDUINO_EVENT_WIFI_STA_DISCONNECTED)
    Serial.printf("MAT WiFi, ly do %d\n", info.wifi_sta_disconnected.reason);
  else if (e == ARDUINO_EVENT_WIFI_STA_GOT_IP)
    Serial.printf("Vao lai WiFi, kenh %d\n", (int)WiFi.channel());
}

static void linkInit() {
  const uint8_t zero[6] = {0};
  if (memcmp(peer, zero, 6) == 0) {
    Serial.println("CHUA khai bao PEER_MAC trong secrets.h");
    return;
  }
  if (esp_now_init() != ESP_OK) {
    Serial.println("ESP-NOW loi khoi tao");
    return;
  }
  esp_now_register_recv_cb(onRecv);
  esp_now_peer_info_t info = {};
  memcpy(info.peer_addr, peer, 6);
  info.channel = 0;
  info.encrypt = false;
  if (esp_now_add_peer(&info) != ESP_OK) {
    Serial.println("ESP-NOW khong them duoc peer");
    return;
  }
  xTaskCreate(taskLink, "espnow", 4096, NULL, 3, NULL);
}

void setup() {
  actInit();                          // viec dau tien: tat relay
  Serial.begin(115200);
  delay(500);
  esp_reset_reason_t rr = esp_reset_reason();
  Serial.printf("Ly do khoi dong: %d (%s)\n", (int)rr, resetName(rr));
  qRx = xQueueCreate(8, sizeof(si_packet_t));
  led.begin();
  led.setBrightness(30);

  WiFi.mode(WIFI_STA);                // vao cung router de cung kenh voi Node A
  WiFi.onEvent(onWifi);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  WiFi.setSleep(false);
  for (int i = 0; i < 30 && WiFi.status() != WL_CONNECTED; i++) delay(500);

  uint8_t mac[6];
  esp_read_mac(mac, ESP_MAC_WIFI_STA);
  Serial.printf("Node B MAC %02X:%02X:%02X:%02X:%02X:%02X\n",
                mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  if (WiFi.status() == WL_CONNECTED) Serial.printf("WiFi OK, kenh %d\n", (int)WiFi.channel());
  else Serial.println("Chua vao duoc WiFi, ESP-NOW co the khong thong");

  linkInit();
  xTaskCreate(taskRelay, "relay", 2048, NULL, 4, NULL);
  xTaskCreate(taskLed,   "led",   2048, NULL, 1, NULL);
}

// in lai MAC va kenh, phong khi mo serial monitor tre
void loop() {
  uint8_t mac[6];
  esp_read_mac(mac, ESP_MAC_WIFI_STA);
  Serial.printf("Node B MAC %02X:%02X:%02X:%02X:%02X:%02X, kenh %d\n",
                mac[0], mac[1], mac[2], mac[3], mac[4], mac[5], (int)WiFi.channel());
  vTaskDelay(pdMS_TO_TICKS(10000));
}
