// secrets.example.h - MAU. Chep thanh secrets.h roi dien. secrets.h nam trong .gitignore, KHONG commit token
#pragma once
#define WIFI_SSID "TEN_WIFI_LAB"    // cung router voi Node B
#define WIFI_PASS "MAT_KHAU_WIFI"

// OTA (T14): access token cua device con SI-Sensor tren CoreIOT. De "" neu chua lam OTA
#define COREIOT_HOST  "app.coreiot.io"
#define COREIOT_PORT  80
#define COREIOT_HTTPS false         // true + port 443 neu dung HTTPS (token trong URL HTTP khong ma hoa)
#define SENSOR_TOKEN  ""
