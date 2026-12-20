// sensors.cpp - task_sense: DHT20 (I2C), am dat + anh sang (ADC), sieu am; loc trung vi; tinh tank_ok (F01)
// Lenh measure (Gateway dung cho chu ky tuoi) va readNow (T15) cung chay trong task nay
#include "node_a.h"
#include <Wire.h>
#include <Preferences.h>

static int dry_mv = SOIL_DRY_MV, wet_mv = SOIL_WET_MV;
static bool dht_ok = false;
static float d_max = D_MAX_MM;                     // muc can, Gateway co the dat nho hon (lenh dmax)
static si_tank_t tk = {TANK_CONFIRM, false};

// ---------- gia lap (chi de thu) ----------
static struct { volatile bool on; float soil, dist, dd, dm, temp; } sim = {false, 30, 80, 0, 0, NAN};

void sim_set(bool on, float soil, float dist, float dd, float dm, float temp) {
    sim.on = on;
    if (!isnan(soil)) sim.soil = soil;
    if (!isnan(dist)) sim.dist = dist;
    sim.dd = dd; sim.dm = dm; sim.temp = temp;
    if (on) slog("[SIM] BAT: soil=%.1f%% d=%.0f mm, moi lan bom: dd=%+.1f mm dm=%+.1f%%", sim.soil, sim.dist, dd, dm);
    else slog("[SIM] TAT, dung lai cam bien that");
}

// bom xong (Node B ACK OK): mo phong muc bon giam (d tang) va dat am len
void sim_pumped() {
    if (!sim.on) return;
    if (sim.dist >= 0) sim.dist += sim.dd;
    sim.soil = constrain(sim.soil + sim.dm, 0.0f, 100.0f);
    slog("[SIM] Sau bom: soil=%.1f%% d=%.0f mm", sim.soil, sim.dist);
}

bool sim_on() { return sim.on; }

static float jitter(float a) { return a * (((int)(esp_random() % 201) - 100) / 100.0f); }   // nhieu +-a

// ---------- sieu am ----------
static float us_once() {
    digitalWrite(PIN_TRIG, LOW);
    delayMicroseconds(3);
    digitalWrite(PIN_TRIG, HIGH);
    delayMicroseconds(10);
    digitalWrite(PIN_TRIG, LOW);
    unsigned long us = pulseIn(PIN_ECHO, HIGH, US_TIMEOUT_US);
    if (us == 0) return NAN;
    return us * 0.1715f;   // 343 m/s, chia 2 chieu -> mm
}

// 1 mau sieu am (ca khi dang gia lap), dung de do nhanh luc bom
static float dist_once() {
    if (sim.on) return sim.dist < 0 ? NAN : sim.dist + jitter(0.5f);
    return us_once();
}

// cap nhat con nuoc / can; doi trang thai thi bao Gateway
static bool tank_upd(float d, uint8_t need) {
    xSemaphoreTake(g_mtx, portMAX_DELAY);
    bool old = g.tank_ok;
    bool ok = si_tank_step(&tk, d, d_max, need);
    g.tank_ok = ok;
    xSemaphoreGive(g_mtx);
    if (ok != old) slog("[TANK] %s: d=%.0f mm, nguong %.0f mm", ok ? "Co nuoc" : "BON CAN -> khoa bom", d, d_max);
    return ok;
}

float tank_dmax() { return d_max; }

// mm <= 0: ve lai D_MAX_MM. Chi nhan muc nong hon D_MAX_MM (lo sai thi chi khoa bom som hon)
void tank_set_dmax(int32_t id, float mm) {
    if (mm > 0 && (mm < 20 || mm > D_MAX_MM)) {
        link_ack(id, false, "dmax_ngoai_khoang", "\"dmax\":" + fnum(d_max, 0) + ",\"d_max_fw\":" + String(D_MAX_MM));
        return;
    }
    d_max = mm > 0 ? mm : D_MAX_MM;
    Preferences p;
    p.begin("tank", false);
    p.putFloat("dmax", d_max);
    p.end();
    slog("[TANK] Nguong bon can = %.0f mm", d_max);
    link_ack(id, true, nullptr, "\"dmax\":" + fnum(d_max, 0));
}

static void sort_f(float *a, int n) {
    for (int i = 1; i < n; i++) {
        float k = a[i];
        int j = i - 1;
        while (j >= 0 && a[j] > k) { a[j + 1] = a[j]; j--; }
        a[j + 1] = k;
    }
}

static float median(float *a, int n) {
    if (n == 0) return NAN;
    sort_f(a, n);
    return (n % 2) ? a[n / 2] : 0.5f * (a[n / 2 - 1] + a[n / 2]);
}

static float stdev(const float *a, int n) {
    if (n < 2) return NAN;
    float m = 0, s = 0;
    for (int i = 0; i < n; i++) m += a[i];
    m /= n;
    for (int i = 0; i < n; i++) s += (a[i] - m) * (a[i] - m);
    return sqrtf(s / (n - 1));
}

// ---------- ADC ----------
static int adc_mv(int pin, int n = 16) {
    long s = 0;
    for (int i = 0; i < n; i++) { s += analogReadMilliVolts(pin); delayMicroseconds(200); }
    return (int)(s / n);
}

static float mv_to_soil(int mv) {
    if (dry_mv == wet_mv) return NAN;
    float p = 100.0f * (dry_mv - mv) / (float)(dry_mv - wet_mv);   // dung cho ca 2 chieu
    return constrain(p, 0.0f, 100.0f);
}

static bool soil_mv_ok(int mv) { return mv < SOIL_MV_MAX && mv > SOIL_MV_MIN; }

void soil_calibrate(int32_t id, const char *point) {
    int mv = adc_mv(PIN_SOIL, 64);
    bool dry = strcmp(point, "dry") == 0;
    if (!dry && strcmp(point, "wet") != 0) { link_ack(id, false, "point_dry_wet"); return; }
    Preferences p;
    p.begin("soil", false);
    if (dry) { dry_mv = mv; p.putInt("dry", mv); }
    else { wet_mv = mv; p.putInt("wet", mv); }
    p.end();
    slog("[SOIL] Hieu chuan %s = %d mV", dry ? "KHO" : "UOT", mv);
    link_ack(id, true, nullptr, "\"dry_mv\":" + String(dry_mv) + ",\"wet_mv\":" + String(wet_mv));
}

// ---------- DHT20 (giao thuc theo datasheet, giong thu vien Lab 3) ----------
static uint8_t crc8(const uint8_t *d, int n) {
    uint8_t c = 0xFF;
    for (int i = 0; i < n; i++) {
        c ^= d[i];
        for (int b = 0; b < 8; b++) c = (c & 0x80) ? (uint8_t)((c << 1) ^ 0x31) : (uint8_t)(c << 1);
    }
    return c;
}

static bool dht_present() {
    Wire.beginTransmission(DHT20_ADDR);
    return Wire.endTransmission() == 0;
}

static bool dht_read(float *t, float *h) {
    Wire.beginTransmission(DHT20_ADDR);
    Wire.write(0xAC); Wire.write(0x33); Wire.write(0x00);
    if (Wire.endTransmission() != 0) return false;
    vTaskDelay(pdMS_TO_TICKS(80));
    uint8_t b[7];
    if (Wire.requestFrom((uint8_t)DHT20_ADDR, (uint8_t)7) != 7) return false;
    for (int i = 0; i < 7; i++) b[i] = Wire.read();
    if ((b[0] & 0x80) || crc8(b, 6) != b[6]) return false;
    uint32_t rh = ((uint32_t)b[1] << 12) | ((uint32_t)b[2] << 4) | (b[3] >> 4);
    uint32_t rt = ((uint32_t)(b[3] & 0x0F) << 16) | ((uint32_t)b[4] << 8) | b[5];
    *h = rh * 100.0f / 1048576.0f;
    *t = rt * 200.0f / 1048576.0f - 50.0f;
    return true;
}

// ---------- doc ----------
static int us_samples(float *buf, int n) {
    int k = 0;
    for (int i = 0; i < n; i++) {
        float d = us_once();
        if (!isnan(d)) buf[k++] = d;
        vTaskDelay(pdMS_TO_TICKS(US_GAP_MS));
    }
    return k;
}

static Reading read_all(int32_t id) {
    Reading r = {};
    r.id = id;
    r.err = 0;
    float buf[US_SAMPLES];
    int k = us_samples(buf, US_SAMPLES);
    r.dist_mm = median(buf, k);
    if (isnan(r.dist_mm)) r.err |= E_US;

    r.soil_mv = adc_mv(PIN_SOIL, 32);
    r.soil = mv_to_soil(r.soil_mv);
    if (dry_mv == wet_mv) r.err |= E_UNCAL;
    if (!soil_mv_ok(r.soil_mv)) { r.err |= E_SOIL; r.soil = NAN; }

    r.light = constrain(100.0f * (LIGHT_DARK_MV - adc_mv(PIN_LIGHT)) / (LIGHT_DARK_MV - LIGHT_BRIGHT_MV), 0.0f, 100.0f);

    r.temp = r.hum = NAN;
    if (!dht_ok) dht_ok = dht_present();
    if (!dht_ok || !dht_read(&r.temp, &r.hum)) { r.err |= E_DHT; r.temp = r.hum = NAN; }

    if (sim.on) {
        r.err &= ~(E_US | E_SOIL | E_UNCAL);
        r.dist_mm = sim.dist < 0 ? NAN : sim.dist + jitter(0.5f);
        if (isnan(r.dist_mm)) r.err |= E_US;
        r.soil = sim.soil + jitter(0.3f);
        if (!isnan(sim.temp)) r.temp = sim.temp;
    }
    r.tank_ok = tank_upd(r.dist_mm, 1);   // trung vi 5 mau: 1 lan la du
    return r;
}

static Meas measure(int32_t id, int n) {
    Meas m = {};
    m.id = id;
    m.n = n = constrain(n, 1, 100);
    float *d = new float[n], *s = new float[n];
    int ks = 0;
    m.n_ok = 0;
    for (int i = 0; i < n; i++) {
        float x = us_once();
        if (!isnan(x)) d[m.n_ok++] = x;
        int mv = adc_mv(PIN_SOIL, 8);
        if (soil_mv_ok(mv)) s[ks++] = mv_to_soil(mv);
        vTaskDelay(pdMS_TO_TICKS(US_GAP_MS));
    }
    if (sim.on) {   // thay mau that bang mau gia lap co nhieu nho
        m.n_ok = sim.dist < 0 ? 0 : n;
        for (int i = 0; i < m.n_ok; i++) d[i] = sim.dist + jitter(0.5f);
        ks = n;
        for (int i = 0; i < ks; i++) s[i] = sim.soil + jitter(0.3f);
    }
    m.dist_sd = stdev(d, m.n_ok);
    m.dist_mm = median(d, m.n_ok);
    m.soil_sd = stdev(s, ks);
    m.soil = median(s, ks);
    delete[] d;
    delete[] s;
    slog("[MEAS] %d mau: d=%.1f mm (sd %.2f, %d ok) soil=%.1f%% (sd %.2f)", n, m.dist_mm, m.dist_sd, m.n_ok, m.soil, m.soil_sd);
    return m;
}

void sensors_begin() {
    pinMode(PIN_TRIG, OUTPUT);
    digitalWrite(PIN_TRIG, LOW);
    pinMode(PIN_ECHO, INPUT);
    analogReadResolution(12);
    analogSetPinAttenuation(PIN_SOIL, ADC_11db);
    analogSetPinAttenuation(PIN_LIGHT, ADC_11db);
    Preferences p;
    p.begin("soil", true);
    dry_mv = p.getInt("dry", SOIL_DRY_MV);
    wet_mv = p.getInt("wet", SOIL_WET_MV);
    p.end();
    p.begin("tank", true);
    d_max = p.getFloat("dmax", D_MAX_MM);
    p.end();
    if (d_max > D_MAX_MM) d_max = D_MAX_MM;
    Wire.begin(PIN_SDA, PIN_SCL, 100000);
    dht_ok = dht_present();
    slog("[SENSE] am dat kho=%d uot=%d mV, DHT20 %s, bon can khi d > %.0f mm", dry_mv, wet_mv, dht_ok ? "OK" : "KHONG thay", d_max);
}

void task_sense(void *) {
    for (;;) {
        Out o = {};
        o.kind = 0;
        o.r = read_all(-1);
        xQueueSend(q_out, &o, pdMS_TO_TICKS(100));
        // cho het chu ky, hoac co lenh readNow / measure. Dang bom: do muc nuoc moi 0,3 s
        uint32_t t0 = millis();
        SenseReq rq;
        while (millis() - t0 < SENSE_MS) {
            uint32_t left = SENSE_MS - (millis() - t0);
            if (xQueueReceive(q_req, &rq, pdMS_TO_TICKS(min<uint32_t>(left, TANK_FAST_MS))) != pdTRUE) {
                xSemaphoreTake(g_mtx, portMAX_DELAY);
                bool pump = g.pump;
                xSemaphoreGive(g_mtx);
                if (pump) tank_upd(dist_once(), TANK_CONFIRM);
                continue;
            }
            Out x = {};
            if (rq.kind == 1) { x.kind = 0; x.r = read_all(rq.id); }
            else { x.kind = 1; x.m = measure(rq.id, rq.n); }
            xQueueSend(q_out, &x, pdMS_TO_TICKS(100));
        }
    }
}
