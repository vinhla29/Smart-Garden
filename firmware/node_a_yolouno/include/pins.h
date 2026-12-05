// pins.h - chan YoloUNO cua Node A (giong bo tri Arduino Nano ESP32). Kiem tra nhan tren board truoc khi cam
#pragma once

#define PIN_SOIL   1    // A0 = GPIO1, cam bien am dat (ADC1; ADC2 khong doc duoc khi bat Wi-Fi)
#define PIN_LIGHT  3    // cong A3-A2 = GPIO3 (do tren board that: mV giam khi sang)
#define PIN_TRIG   6    // GPIO6, sieu am TRIG (do tren board that, probe quet cap chan)
#define PIN_ECHO   7    // GPIO7, sieu am ECHO (module phai ra muc 3.3 V, xem docs/wiring.md)
#define PIN_SDA    11   // DHT20 I2C, giong Lab 3: Wire.begin(11, 12)
#define PIN_SCL    12
#define PIN_LED    48   // LED tren board
