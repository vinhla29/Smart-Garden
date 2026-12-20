#!/bin/sh
# build.sh - dich firmware THAT cua Node A, Node B thanh 1 chuong trinh PC (YoloUNO ao). Can g++ (MinGW).
#   sh build.sh                 -> build/vboard.exe
#   sh build.sh <src_a> <out>   -> dich Node A tu thu muc khac (vd ban cu de so sanh)
set -e
cd "$(dirname "$0")"
FW=..
SRC_A=${1:-$FW/node_a_yolouno}
OUT=${2:-build/vboard.exe}
JSON=$FW/node_a_yolouno/.pio/libdeps/yolo_uno/ArduinoJson/src
B=build/obj_$(basename "$OUT" .exe)
rm -rf "$B" && mkdir -p "$B/inc_a"
# include Node A khong kem secrets.h that (Wi-Fi, token): dung cfg_a/secrets.h
for f in "$SRC_A"/include/*.h; do [ "$(basename "$f")" = secrets.h ] || cp "$f" "$B/inc_a/"; done
CX="g++ -std=gnu++17 -O1 -w -Ifake -I$FW/lib/si_protocol -DARDUINOJSON_ENABLE_ARDUINO_STRING=1"
for f in main sensors serial_link espnow_a; do
  $CX -DVNODE=1 -I"$B/inc_a" -Icfg_a -I"$JSON" -c "$SRC_A/src/$f.cpp" -o "$B/a_$f.o" &
done
$CX -DVNODE=1 -I"$B/inc_a" -Icfg_a -c vstub_a.cpp -o "$B/a_stub.o" &
for f in main actuator; do
  $CX -DVNODE=2 -Icfg_b -I$FW/node_b_yolouno/include -c $FW/node_b_yolouno/src/$f.cpp -o "$B/b_$f.o" &
done
$CX -DVNODE=2 -I$FW/node_b_yolouno/include -c vstub_b.cpp -o "$B/b_stub.o" &
$CX -c vboard.cpp -o "$B/vboard.o" &
wait
g++ -o "$OUT" "$B"/*.o -lws2_32 -lwinmm -static -pthread
echo "OK: $OUT"
