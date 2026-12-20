// si_protocol.h - goi tin ESP-NOW dung chung Node A <-> Node B (T06). Dac ta muc 8.2
// Chi de struct va ham thuan o day; callback ESP-NOW viet rieng o moi node (core 2.x va 3.x khac chu ky).
#pragma once
#include <stdint.h>
#include <string.h>
#include <math.h>

enum { PK_DATA = 1, PK_CMD = 2, PK_ACK = 3 };
enum { NODE_A = 1, NODE_B = 2 };
// C_WATER: arg = so giay. C_WATER_DS: arg = phan muoi giay (35 = 3,5 s), de tuoi theo mL
enum { C_NONE = 0, C_WATER = 1, C_STOP = 2, C_FAN_ON = 3, C_FAN_OFF = 4, C_WATER_DS = 5 };
enum { FT_OK = 0, FT_NO_FLOW = 1, FT_MISDIRECTED = 2, FT_EXTERNAL = 3, FT_TANK_EMPTY = 4, FT_SENSOR_FAULT = 5 };
// Ket qua lenh, Node B ghi vao reserved[0] cua goi ACK (theo ma cua Node B YoloUNO)
enum { RS_OK = 0, RS_TANK_EMPTY = 1, RS_NO_LEVEL = 2, RS_BUSY = 3, RS_BAD_ARG = 4 };

// Ten ma ma code Node B (YoloUNO) dang dung
#define SI_DATA     PK_DATA
#define SI_CMD      PK_CMD
#define SI_ACK      PK_ACK
#define CMD_NONE    C_NONE
#define CMD_WATER   C_WATER
#define CMD_STOP    C_STOP
#define CMD_FAN_ON  C_FAN_ON
#define CMD_FAN_OFF C_FAN_OFF
#define CMD_WATER_DS C_WATER_DS
#define RS_EMPTY    RS_TANK_EMPTY
#define RS_STALE    RS_NO_LEVEL
#define RS_BADCMD   RS_BAD_ARG

typedef struct __attribute__((packed)) {
    uint8_t  type;       // 1 DATA, 2 CMD, 3 ACK
    uint8_t  node_id;    // 1 = Node A, 2 = Node B
    uint16_t seq;
    float    soil;       // %
    float    temp;       // do C
    float    hum;        // %RH
    float    light;      // %
    float    dist_mm;    // sieu am -> mat nuoc
    uint8_t  cmd;        // 0 none,1 water,2 stop,3 fan on,4 fan off
    uint8_t  arg;        // so giay bom (C_WATER) hoac phan muoi giay (C_WATER_DS)
    uint8_t  pump_state, fan_state;
    uint8_t  tank_ok;
    uint8_t  fault;      // 0 OK,1 NO_FLOW,2 MISDIRECTED,3 EXTERNAL,4 TANK_EMPTY,5 SENSOR_FAULT
    uint8_t  reserved[2];// [0]: ket qua lenh trong ACK (RS_*)
} si_packet_t;           // 32 byte
static_assert(sizeof(si_packet_t) == 32, "size");

#define ACK_TIMEOUT_MS   200
#define MAX_RETRY        3
#define PUMP_MAX_S       15      // moi lenh bom toi da 15 s
#define LEVEL_TIMEOUT_MS 30000   // qua 30 s khong co so muc nuoc -> tu choi bom

static inline void si_init(si_packet_t *p, uint8_t type, uint8_t node, uint16_t seq) {
    memset(p, 0, sizeof(*p));
    p->type = type;
    p->node_id = node;
    p->seq = seq;
    p->soil = p->temp = p->hum = p->light = p->dist_mm = NAN;
}

static inline bool si_valid(const uint8_t *d, int len) {
    if (len != (int)sizeof(si_packet_t)) return false;
    const si_packet_t *p = (const si_packet_t *)d;
    return p->type >= PK_DATA && p->type <= PK_ACK && (p->node_id == NODE_A || p->node_id == NODE_B);
}

// Ben nhan nho seq lenh gan nhat: lenh trung chi tra ACK, khong bom lan hai
typedef struct { uint16_t last; bool has; } si_dedup_t;

static inline bool si_is_dup(si_dedup_t *d, uint16_t seq) {
    if (d->has && d->last == seq) return true;
    d->has = true;
    d->last = seq;
    return false;
}

// Lop bao ve cua Node B (muc 6.3): co duoc bom khong
static inline uint8_t si_pump_check(uint8_t sec, bool tank_ok, bool has_level, uint32_t now_ms, uint32_t level_ms) {
    if (sec == 0) return RS_BAD_ARG;
    if (!has_level || now_ms - level_ms > LEVEL_TIMEOUT_MS) return RS_NO_LEVEL;
    if (!tank_ok) return RS_TANK_EMPTY;
    return RS_OK;
}

static inline uint8_t si_clamp_sec(uint8_t sec) { return sec > PUMP_MAX_S ? PUMP_MAX_S : sec; }

// Chong chay kho (muc 6.3). Dang bom: Node A do nhanh va gui muc nuoc sang Node B thuong xuyen
#define TANK_FAST_MS 300   // dang bom: do sieu am moi 0,3 s
#define TANK_SEND_MS 500   // dang bom: gui muc nuoc sang Node B moi 0,5 s (doi trang thai thi gui ngay)
#define TANK_CONFIRM 2     // do nhanh 1 mau: 2 lan lien tiep qua nguong moi bao can (song nuoc luc bom)
#define TANK_HYST_MM 3     // da can: mat nuoc phai len lai 3 mm moi tinh la co nuoc (khong nhay qua lai o nguong)

typedef struct { uint8_t over; bool ok; } si_tank_t;   // khoi tao {TANK_CONFIRM, false}: chua do = chua cho bom

// d: khoang cach toi mat nuoc (NAN = mat phan hoi). need: so lan qua nguong lien tiep moi bao can
static inline bool si_tank_step(si_tank_t *t, float d, float d_max, uint8_t need) {
    float lim = t->ok ? d_max : d_max - TANK_HYST_MM;
    if (isnan(d) || d > lim) { if (t->over < 255) t->over++; }
    else t->over = 0;
    t->ok = t->over < need;
    return t->ok;
}

static inline const char *si_reason(uint8_t r) {
    switch (r) {
        case RS_OK: return "ok";
        case RS_TANK_EMPTY: return "tank_empty";
        case RS_NO_LEVEL: return "no_level_data";
        case RS_BUSY: return "busy";
        case RS_BAD_ARG: return "bad_arg";
        default: return "unknown";
    }
}

// Ly do in log cua Node B; r < 0 = Node B khong tra loi
static inline const char *siReason(int r) {
    if (r < 0) return "node_b_khong_tra_loi";
    if (r == RS_OK) return "";
    if (r == RS_EMPTY) return "bon_can";
    if (r == RS_STALE) return "khong_co_so_muc_nuoc";
    if (r == RS_BUSY) return "dang_bom";
    return "lenh_sai";
}
