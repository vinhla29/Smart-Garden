// Chan va thong so cua Node B (YoloUNO)
#pragma once

// So GPIO theo variant yolo_uno trong goi board OhStem 3.1.3
// Cam khac cong thi sua o day (D3=6 D5=8 D7=10)
// Tranh D9 (GPIO18) cho relay: chan nay co the nhay muc cao luc cap nguon
#define PIN_PUMP  6      // cam relay bom vao cong D3-D4 (tin hieu o D3)
#define PIN_FAN   8      // cam relay/quat vao cong D5-D6 (tin hieu o D5)
#define PIN_RGB   45     // den RGB co san tren YoloUNO

#define RELAY_ON  HIGH   // relay kich muc thap thi doi cho 2 dong nay
#define RELAY_OFF LOW

#define PUMP_MAX_S        15
#define LEVEL_TIMEOUT_MS  30000
#define STATUS_MS         5000
