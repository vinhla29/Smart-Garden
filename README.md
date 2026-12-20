# Hệ thống tưới cây thông minh tự chẩn đoán lỗi

Bài tập lớn môn Internet of Things (HK261) — GVHD: TS. Lê Trọng Nhân. Đặc tả: [docs/spec_v3.md](docs/spec_v3.md).

Hệ thống có 2 node: **Node A** (YoloUNO: cảm biến, webserver, OTA) và **Node B** (YoloUNO thứ hai: bơm, quạt),
một **IoT Gateway** Python trên PC và nền tảng **CoreIOT**. Sau mỗi lần bơm, Gateway đối chiếu **độ giảm mực
nước trong bồn** (siêu âm) với **độ tăng ẩm đất** để biết lần tưới có thành công không, và nếu không thì hỏng ở khâu nào:

| Mực bồn | Ẩm đất | Kết luận | Ý nghĩa |
|---|---|---|---|
| Giảm | Tăng | `OK` | Tưới bình thường |
| Không giảm | Không tăng | `NO_FLOW` | Bơm hoặc relay hỏng, ống tắc |
| Giảm | Không tăng | `MISDIRECTED` | Ống lệch khỏi chậu, hoặc cảm biến ẩm đất hỏng |
| Không giảm | Tăng | `EXTERNAL` | Siêu âm kẹt, hoặc có nước vào chậu không qua bơm |

Trước khi phân loại, luật bảo vệ xử lý `TANK_EMPTY`, `SENSOR_FAULT`, `INCONCLUSIVE` (đặc tả 6.3).

```
 Node A YoloUNO ──USB serial──> Gateway (PC) ──MQTT Gateway API──> CoreIOT
   DHT20, ẩm đất, ánh sáng, siêu âm   │  chu kỳ tưới, chẩn đoán,      SI-Gateway
   webserver, OTA                     │  SQLite, web Flask             ├ SI-Sensor   (Node A)
        │ ESP-NOW (ACK 200 ms, 3 lần gửi lại)                          └ SI-Actuator (Node B)
 Node B YoloUNO: relay bơm, relay quạt, LED RGB; tự bảo vệ khi mất Node A
```

## Cấu trúc

```
firmware/  node_a_yolouno/  node_b_yolouno/  lib/si_protocol/  tests/  boards/
tools/     node_a_cli.py  bench_rpc.py  bench_latency.py  sim_node_a.py
gateway/   main.py node_link.py coreiot.py irrigation.py diagnose.py events.py web.py config.example.yaml tests/
ai/        collect.py train.py dataset/ model/
coreiot/   build_rulechain.py rulechain_si.json scripts/*.tbel README.md   (dashboard.json: export sau khi dựng)
docs/      spec_v3.md wiring.md measurements.csv LAB_CHECKLIST.md anh-chup/
```

## Tính năng và mã công nghệ

| Mã | Tính năng | Nơi chạy | Code chính | Điểm |
|---|---|---|---|---|
| F01 | Đọc DHT20, ẩm đất, ánh sáng, mực bồn mỗi 10 s; gửi Gateway qua USB serial | Node A | `node_a_yolouno/src/sensors.cpp`, `serial_link.cpp` | — |
| T06 | ESP-NOW: ACK 200 ms, gửi lại tối đa 3 lần, không thực hiện lệnh trùng | A ↔ B | `espnow_a.cpp`, `node_b_yolouno/src/main.cpp`, `lib/si_protocol` | 1.5 |
| T07 | Webserver tự viết trên Node A: xem số đo, bật bơm/quạt khi mất Internet | Node A | `node_a_yolouno/src/web.cpp` | 1.0 |
| T08 | Gom dữ liệu, đẩy lên bằng Gateway API; nhận RPC và chuyển đúng node | Gateway | `gateway/main.py`, `node_link.py`, `coreiot.py` | 1.0 |
| T09 | Phân loại mỗi chu kỳ tưới thành 4 lớp trong ≤ 90 s (luật 3σ / cây quyết định) | Gateway | `irrigation.py`, `diagnose.py`, `ai/train.py` | 1.0 |
| T10 | Web local giám sát, điều khiển; chạy khi mất CoreIOT | Gateway | `gateway/web.py` (`/`) | 1.0 |
| T11 | Dashboard theo device profile; nút "Đọc ngay" trả số mới trong 2 s | CoreIOT | `coreiot/README.md` | 1.0 |
| T12 | Tự tưới khi đất khô; tự bật/tắt quạt theo nhiệt độ, độ ẩm | CoreIOT | `coreiot/rulechain_si.json` | 1.0 |
| T13 | Notification khi tưới lỗi, bồn cạn, nhiệt độ > 38 °C | CoreIOT | alarm trong rule chain + Notification center | 0.5 |
| T14 | OTA cho Node A, hiển thị phiên bản trước/sau | CoreIOT, Node A | `node_a_yolouno/src/ota.cpp` | 2.0 |
| T15 | Device Gateway + device con: online, telemetry, RPC hai chiều | CoreIOT, Gateway | `gateway/coreiot.py`, `main.py` | 2.0 |
| N06 | Dashboard riêng phát hiện, ghi sự kiện lỗi (SQLite), xem lại, xuất CSV | Gateway | `gateway/events.py`, `web.py` (`/events`) | 1.0 |

Tổng công nghệ 12.0 (trần 8/8), nâng cao 1/1. Node B đổi từ Yolo:Bit sang YoloUNO thứ hai; đặc tả v3 vẫn ghi Yolo:Bit.

## Chạy

**Firmware** (PlatformIO):
```
cd firmware/node_a_yolouno && cp include/secrets.example.h include/secrets.h   # điền Wi-Fi, token SI-Sensor
pio run -t upload && pio device monitor
cd ../node_b_yolouno && cp include/secrets.example.h include/secrets.h        # cùng Wi-Fi, PEER_MAC = MAC Node A
pio run -t upload
```
Hai node phải cùng Wi-Fi để cùng kênh (log in `kenh N` ở cả hai). Trên Windows nên build bằng VS Code hoặc PowerShell:
từ Git Bash, platform pioarduino của Node A báo lỗi `MSys/Mingw is not supported`.

**Thử khi chưa có đất, bồn nước:** Node A có lệnh giả lập số đo đất và mực bồn (gửi qua serial):
```
{"t":"cmd","id":1,"cmd":"sim","soil":30,"dist_mm":80,"dd":12,"dm":8}   # mỗi lần bơm OK: d +12 mm, đất +8 %
{"t":"cmd","id":2,"cmd":"sim","dist_mm":-1}                            # siêu âm mất phản hồi
{"t":"cmd","id":3,"cmd":"sim","on":false}                              # về cảm biến thật
```
Bản tin khi giả lập có `"sim":1`. **Không dùng làm số liệu báo cáo.**
**Gateway:**
```
cd gateway && pip install -r requirements.txt
cp config.example.yaml config.yaml          # điền gateway_token, cổng COM
python main.py -c config.yaml               # web: http://localhost:8080, nhật ký: /events
```
Chưa có board: `python tools/sim_node_a.py` và đặt `node_a.port: socket://127.0.0.1:7700`.
Bộ mô phỏng **chỉ để phát triển**, số liệu của nó không dùng làm minh chứng.

**AI:** `python ai/collect.py` → `python ai/train.py --test-sessions b3 --dd-min <3σ> --dm-min <3σ>` → Gateway tự dùng
`ai/model/tree.json` khi khởi động lại. Chưa có mô hình thì Gateway chạy bằng ngưỡng 3σ.

**CoreIOT:** xem [coreiot/README.md](coreiot/README.md). **Đấu nối, hiệu chuẩn:** [docs/wiring.md](docs/wiring.md).

## Kiểm thử trên PC (không cần phần cứng)

```
cd firmware/tests && g++ -std=c++17 -I../lib/si_protocol test_protocol.cpp -o t && ./t     # 0 loi
cd gateway && python -m pytest -q tests                                                   # 25 passed, 1 skipped
cd firmware/node_a_yolouno && pio run ; cd ../node_b_yolouno && pio run                  # build cả hai node
```
Test Gateway gồm: bảng 4 kết luận và luật bảo vệ, máy trạng thái chu kỳ tưới (khóa sau 2 lỗi, nghỉ 5 phút,
chế độ tay, bơm tay khi đang đo, dừng giữa chừng), SQLite + CSV, train/xuất cây quyết định, và test tích hợp với
broker MQTT local (amqtt) + bộ mô phỏng Node A (readNow < 2 s, water trả lời ngay, kết quả gửi sau, mất Node B → disconnect).
Số đo Chương 4 phải lấy trên phần cứng và CoreIOT thật: [docs/measurements.csv](docs/measurements.csv).

## Quy ước nhóm

- Mỗi thành viên commit bằng tài khoản riêng; nhánh `feat/node-a`, `feat/node-b`, `feat/gateway`, gộp vào `main` bằng pull request.
- Không commit token: `secrets.h`, `config.yaml` nằm trong `.gitignore`.
- Chân cắm thật ghi vào `pins.h` và `docs/wiring.md`; không đoán chân.
- Phạm vi dùng công cụ AI ghi trong phụ lục báo cáo.
