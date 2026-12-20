// config.h - cau hinh Node A (T06 T07 T14)
#pragma once

// Demo OTA: doi FW_VERSION thanh "1.1.0", build, upload .bin len CoreIOT, gan cho profile SI_Sensor
#define FW_TITLE   "SI-Sensor"
#define FW_VERSION "1.0.0"

#define SENSE_MS     10000   // task_sense
#define ESPNOW_MS    10000   // gui so do sang Node B
#define LINK_B_MS    15000   // qua 15 s khong nghe Node B -> link_b = 0
#define OTA_MS       60000

// Sieu am: khoang cach toi mat nuoc (mm). Lon hon D_MAX_MM = bon can -> khoa bom.
// Chon D_MAX_MM sao cho bom van ngap nuoc (dac ta 6.3). Do lai tren bon that.
// Gateway hieu chuan bon tim duoc muc dau hut thi gui lenh dmax (chi nhan gia tri NHO hon D_MAX_MM, luu NVS)
#define D_MAX_MM     150
#define US_SAMPLES   5        // so mau moi lan doc thuong (lay trung vi)
#define US_GAP_MS    60       // cach nhau giua 2 lan phat
#define US_TIMEOUT_US 30000   // ~5 m; qua thoi gian nay = khong co phan hoi

// Am dat: hieu chuan 2 diem (lenh calibrate dry/wet, luu NVS)
#define SOIL_DRY_MV  0      // que 2 dau cua kit: kho 0 mV, uot mV TANG (do 05/12: nhung nuoc 1894 mV)
#define SOIL_WET_MV  1900   // moc tam cho board moi chua hieu chuan; hieu chuan lai bang dat trong chau
#define SOIL_MV_MAX  3150     // >= nguong nay: dinh VCC -> ADC ngoai dai
#define SOIL_MV_MIN  -1       // que 2 dau: kho = 0 mV la hop le, nen khong phat hien duoc rut day (xem docs/wiring.md)
// Anh sang: mV GIAM khi sang. Gia tri tam do 1 lan (toi ~2700, den pin sat ~1350), can hieu chuan lai
#define LIGHT_DARK_MV   2700
#define LIGHT_BRIGHT_MV 1000

#define DHT20_ADDR   0x38

// MAC Node B (YoloUNO). Toan 0 -> broadcast roi tu hoc tu goi Node B gui ve
#define NODE_B_MAC {0xF0, 0xF5, 0xBD, 0x45, 0x1B, 0x74}   // Node B YoloUNO (COM15)
#define WIFI_FALLBACK_CH 1

// AP du phong de vao webserver khi router hong han (demo T07 chi rut WAN nen thuong khong can)
#define AP_SSID "SI-NodeA"
#define AP_PASS "tuoicay123"
