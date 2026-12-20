// Dong ngat bom, quat va cac lop bao ve
#pragma once
#include <Arduino.h>

void    actInit();
void    actLevel(bool tankOk);   // goi moi khi co so muc nuoc moi
uint8_t actPumpOn(int sec);      // tra ve RS_*
uint8_t actPumpMs(long ms);      // bom theo ms (lenh C_WATER_DS)
void    actPumpOff();
void    actFan(bool on);
void    actTick();               // tu tat bom
bool    actPump();
bool    actFanState();
bool    actTankBad();            // bon can hoac mat so muc nuoc
