# Hệ thống tưới cây thông minh tự chẩn đoán lỗi

Bài tập lớn môn **Internet of Things (IoT)**, HK261, Trường ĐH Bách Khoa – ĐHQG-HCM. Lớp L02, GVHD: TS. Lê Trọng Nhân.

| Thành viên | MSSV |
|---|---|
| Đào Ngọc Thanh Tú | 2413841 |
| La Quốc Vinh | 2413963 |
| Nguyễn Đức Hiếu | 2410997 |

Hệ thống gồm 2 node, một **IoT Gateway** viết bằng Python chạy trên PC, và nền tảng **CoreIOT**:
- **Node A** (YoloUNO): đọc cảm biến, chạy webserver, nhận cập nhật OTA.
- **Node B** (YoloUNO thứ hai): điều khiển bơm và quạt.

Sau mỗi lần bơm, Gateway so **độ giảm mực nước trong bồn** (đo bằng siêu âm) với **độ tăng ẩm đất**. Từ đó nó biết lần tưới có thành công không, và nếu không thì hỏng ở khâu nào:

| Mực bồn | Ẩm đất | Kết luận | Ý nghĩa |
|---|---|---|---|
| Giảm | Tăng | `OK` | Tưới bình thường |
| Không giảm | Không tăng | `NO_FLOW` | Bơm hoặc module đóng ngắt hỏng, ống tắc |
| Giảm | Không tăng | `MISDIRECTED` | Ống lệch khỏi chậu, hoặc cảm biến ẩm đất hỏng |
| Không giảm | Tăng | `EXTERNAL` | Siêu âm kẹt, hoặc có nước vào chậu không qua bơm |

Trước khi phân loại, luật bảo vệ đã lọc ra 3 trường hợp: `TANK_EMPTY` (bồn cạn, khóa bơm), `SENSOR_FAULT` (cảm biến lỗi) và `INCONCLUSIVE` (không đủ cơ sở kết luận).

```
 Node A YoloUNO ──USB serial──> Gateway (PC) ──MQTT Gateway API──> CoreIOT
   DHT20, ẩm đất, ánh sáng, siêu âm   │  chu kỳ tưới, chẩn đoán,      SI-Gateway
   webserver, OTA                     │  SQLite, web Flask             ├ SI-Sensor   (Node A)
        │ ESP-NOW (ACK 200 ms, 3 lần gửi lại)                          └ SI-Actuator (Node B)
 Node B YoloUNO: bơm (module USB), quạt mini, LED RGB; tự bảo vệ khi mất Node A
```

## Cấu trúc

```
firmware/  node_a_yolouno/  node_b_yolouno/  lib/si_protocol/  tests/  boards/  virtual/
tools/     node_a_cli.py  bench_rpc.py  bench_latency.py  sim_node_a.py
gateway/   main.py node_link.py coreiot.py irrigation.py diagnose.py events.py web.py config.example.yaml tests/
ai/        collect.py train.py   (dataset/, model/ được tạo khi chạy)
coreiot/   build_rulechain.py rulechain_si.json dashboard.json scripts/*.tbel README.md
docs/      wiring.md measurements.csv LAB_CHECKLIST.md
```

## Tính năng và mã công nghệ

| Mã | Tính năng | Nơi chạy | Code chính | Điểm |
|---|---|---|---|---|
| F01 | Mỗi 10 s đọc DHT20, ẩm đất, ánh sáng, mực bồn; gửi lên Gateway qua USB serial | Node A | `node_a_yolouno/src/sensors.cpp`, `serial_link.cpp` | — |
| T06 | ESP-NOW: chờ ACK 200 ms, gửi lại tối đa 3 lần, không thực hiện lệnh trùng | A ↔ B | `espnow_a.cpp`, `node_b_yolouno/src/main.cpp`, `lib/si_protocol` | 1.5 |
| T07 | Webserver tự viết trên Node A: xem số đo, bật bơm/quạt khi mất Internet | Node A | `node_a_yolouno/src/web.cpp` | 1.0 |
| T08 | Gom dữ liệu, đẩy lên CoreIOT bằng Gateway API; nhận RPC và chuyển đúng node | Gateway | `gateway/main.py`, `node_link.py`, `coreiot.py` | 1.0 |
| T09 | Phân loại mỗi chu kỳ tưới vào 4 lớp trong ≤ 90 s (luật 3σ hoặc cây quyết định) | Gateway | `irrigation.py`, `diagnose.py`, `ai/train.py` | 1.0 |
| T10 | Web local để giám sát, điều khiển; vẫn chạy khi mất kết nối CoreIOT | Gateway | `gateway/web.py` (`/`) | 1.0 |
| T11 | Dashboard theo device profile; nút "Đọc ngay" trả số mới trong 2 s | CoreIOT | `coreiot/dashboard.json`, `coreiot/README.md` | 1.0 |
| T12 | Tự tưới khi đất khô; tự bật/tắt quạt theo nhiệt độ, độ ẩm | CoreIOT | `coreiot/rulechain_si.json` | 1.0 |
| T13 | Gửi notification khi tưới lỗi, bồn cạn, nhiệt độ > 38 °C | CoreIOT | alarm trong rule chain + Notification center | 0.5 |
| T14 | OTA cho Node A, hiển thị phiên bản trước và sau | CoreIOT, Node A | `node_a_yolouno/src/ota.cpp` | 2.0 |
| T15 | Device Gateway và 2 device con: trạng thái online, telemetry, RPC hai chiều | CoreIOT, Gateway | `gateway/coreiot.py`, `main.py` | 2.0 |
| N06 | Dashboard riêng phát hiện và ghi lại sự kiện lỗi (SQLite), xem lại, xuất CSV | Gateway | `gateway/events.py`, `web.py` (`/events`) | 1.0 |

Tổng điểm công nghệ 12.0 (trần 8/8), nâng cao 1/1.

## Chạy

**Firmware** (PlatformIO):
```
cd firmware/node_b_yolouno && cp include/secrets.example.h include/secrets.h   # cùng Wi-Fi với Node A, PEER_MAC = MAC Node A
pio run -t upload
cd ../node_a_yolouno && cp include/secrets.example.h include/secrets.h        # điền Wi-Fi, token SI-Sensor
pio run -t upload && pio device monitor
```
- Mỗi lần chỉ cắm một board để nạp. MAC của Node B khai ở `NODE_B_MAC` trong `node_a_yolouno/include/config.h`.
- Hai node phải vào cùng một Wi-Fi để chạy cùng kênh. Kiểm tra: log của cả hai phải in cùng số `kenh N`.
- Trên Windows nên build bằng VS Code hoặc PowerShell. Nếu build từ Git Bash, platform pioarduino của Node A sẽ báo lỗi `MSys/Mingw is not supported`.

**Thử khi chưa có đất, bồn nước:** Node A có lệnh giả lập số đo đất và mực bồn, gửi qua serial:
```
{"t":"cmd","id":1,"cmd":"sim","soil":30,"dist_mm":80,"dd":12,"dm":8}   # mỗi lần bơm OK: d +12 mm, đất +8 %
{"t":"cmd","id":2,"cmd":"sim","dist_mm":-1}                            # siêu âm mất phản hồi
{"t":"cmd","id":3,"cmd":"sim","on":false}                              # về cảm biến thật
```
Khi đang giả lập, bản tin có thêm trường `"sim":1`. **Không dùng số liệu này làm số liệu báo cáo.**

**Gateway:**
```
cd gateway && pip install -r requirements.txt
cp config.example.yaml config.yaml          # điền gateway_token, cổng COM
python main.py -c config.yaml               # web: http://localhost:8080, nhật ký: /events
```
Đóng serial monitor trước khi chạy Gateway, để nhả cổng COM. Thứ tự bật: cấp nguồn Node B → cắm Node A vào PC → chạy Gateway.

Chưa có board thì chạy `python tools/sim_node_a.py` và đặt `node_a.port: socket://127.0.0.1:7700` trong `config.yaml`. Bộ mô phỏng **chỉ để phát triển**, số liệu của nó không dùng làm minh chứng.

**AI:**
1. Chạy `python ai/collect.py`.
2. Chạy `python ai/train.py --test-sessions b3 --dd-min <3σ> --dm-min <3σ>`.
3. Khởi động lại Gateway, nó sẽ tự dùng `ai/model/tree.json`.

Chưa có mô hình thì Gateway chẩn đoán bằng ngưỡng 3σ.

**CoreIOT:** xem [coreiot/README.md](coreiot/README.md). Rule chain được sinh từ các script TBEL trong `coreiot/scripts/`. Sửa script xong thì chạy `python coreiot/build_rulechain.py` rồi import lại `rulechain_si.json`.

**OTA:**
1. Đổi `FW_VERSION` trong `config.h`, build ra file `.bin`.
2. Trên CoreIOT, vào **OTA updates** tạo gói tiêu đề `SI-Sensor`, profile `SI_Sensor`, rồi tải file `.bin` lên.
3. **Gán gói cho device profile `SI_Sensor`**. Nếu chỉ thêm gói vào kho, thiết bị sẽ không cập nhật.

**Đấu nối, hiệu chuẩn:** [docs/wiring.md](docs/wiring.md).

## Kiểm thử trên PC (không cần phần cứng)

```
cd firmware/tests && g++ -std=c++17 -I../lib/si_protocol test_protocol.cpp -o t && ./t     # 0 loi
cd gateway && python -m pytest -q tests                                                   # 26 passed
cd firmware/node_a_yolouno && pio run ; cd ../node_b_yolouno && pio run                  # build cả hai node
```
Test Gateway kiểm tra các phần sau:
- Bảng 4 kết luận và các luật bảo vệ.
- Máy trạng thái của chu kỳ tưới: khóa sau 2 lần lỗi, nghỉ 5 phút, chế độ tay, có người bơm tay khi đang đo, dừng giữa chừng.
- Lưu SQLite và xuất CSV.
- Huấn luyện và xuất cây quyết định.
- Test tích hợp với broker MQTT local (amqtt) và bộ mô phỏng Node A: `readNow` trả về trong < 2 s; lệnh `water` được trả lời ngay, kết quả chẩn đoán gửi sau; khi mất Node B thì Gateway báo disconnect.
  Test tích hợp cần cài thêm amqtt: `pip install amqtt pytest`.

`firmware/virtual/` biên dịch firmware thật của hai node thành chương trình chạy trên PC (YoloUNO ảo) để thử logic. Số liệu từ đây là giả lập.

Số đo cho Chương 4 phải lấy trên phần cứng và CoreIOT thật, ghi vào [docs/measurements.csv](docs/measurements.csv).

## Quy ước nhóm

- Mỗi thành viên commit bằng tài khoản riêng.
- Không commit token: `secrets.h` và `config.yaml` đã nằm trong `.gitignore`.
- Chân cắm thật ghi vào `pins.h` và `docs/wiring.md`, không đoán chân.
- Phạm vi dùng công cụ AI được ghi trong phụ lục báo cáo.
