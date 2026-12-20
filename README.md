[README.md](https://github.com/user-attachments/files/36607512/README.md)
# Smart Garden – Hệ thống tưới cây thông minh tự chẩn đoán lỗi

Bài tập lớn môn **Internet of Things (IoT)**, HK261, Trường ĐH Bách Khoa – ĐHQG-HCM.
Lớp L02 · GVHD: TS. Lê Trọng Nhân

| Thành viên | MSSV |
|---|---|
| Đào Ngọc Thanh Tú | 2413841 |
| La Quốc Vinh | 2413963 |
| Nguyễn Đức Hiếu | 2410997 |

Hệ thống tự tưới cây theo ẩm đất, rồi **tự kiểm tra xem lần tưới có thành công không**. Nếu không thành công, hệ thống cho biết lỗi nằm ở khâu nào: bơm, ống, bồn hay cảm biến. Cách làm là đo hai đại lượng độc lập ở hai đầu chuỗi tưới: mực nước trong bồn phải giảm (đo bằng siêu âm) và ẩm đất phải tăng. Không cần đồng hồ lưu lượng, chỉ dùng linh kiện có sẵn trong kit.

| Mực bồn | Ẩm đất | Kết luận | Ý nghĩa |
|---|---|---|---|
| Giảm | Tăng | `OK` | Tưới bình thường |
| Không giảm | Không tăng | `NO_FLOW` | Bơm hoặc module đóng ngắt hỏng, ống tắc |
| Giảm | Không tăng | `MISDIRECTED` | Ống lệch khỏi chậu, hoặc cảm biến ẩm đất hỏng |
| Không giảm | Tăng | `EXTERNAL` | Siêu âm kẹt, hoặc nước vào chậu không qua bơm |

Ngoài 4 nhãn trên, luật bảo vệ còn trả `TANK_EMPTY` (bồn cạn, khóa bơm), `SENSOR_FAULT` và `INCONCLUSIVE`.

## Kiến trúc

```
 Node A (YoloUNO)                 Node B (YoloUNO)
 DHT20, ẩm đất, ánh sáng,  ESP-NOW  bơm (module USB), quạt,
 siêu âm, webserver, OTA  <------>  LED RGB, lớp bảo vệ
        |
        | USB serial (JSON)
        v
 IoT Gateway (Python, PC) --MQTT Gateway API--> CoreIOT (app.coreiot.io)
 điều phối chu kỳ tưới,                         SI-Gateway
 chẩn đoán, web :8080, SQLite                   ├── SI-Sensor   (Node A, nhận OTA)
                                                └── SI-Actuator (Node B)
```

- **Telemetry:** cảm biến → Node A → USB → Gateway → `v1/gateway/telemetry` → dashboard và rule chain.
- **Điều khiển:** dashboard hoặc rule chain → `v1/gateway/rpc` → Gateway → Node A → ESP-NOW → Node B.
- **OTA:** Node A tự gọi HTTP device API của CoreIOT bằng token của SI-Sensor.

## Nội dung repo

> Mã nguồn đầy đủ của nhóm (gồm Node B, Gateway, AI) nằm ở **https://github.com/thanhtu988/IOT**. Repo này chứa phần **CoreIOT**, **firmware Node A** và bộ **YoloUNO ảo**.

```
Smart-Garden/
├── coreiot/
│   ├── build_rulechain.py      # sinh rule chain "SI Smart Irrigation"
│   ├── rulechain_si.json       # file import vào CoreIOT
│   └── dashboard.json          # dashboard "SI - Tưới cây thông minh" (export)
├── firmware/
│   ├── boards/yolo_uno.json    # định nghĩa board cho PlatformIO
│   ├── lib/si_protocol/        # struct gói ESP-NOW 32 byte dùng chung 2 node
│   ├── node_a_yolouno/         # Node A: cảm biến, ESP-NOW, webserver, OTA
│   ├── tests/test_protocol.cpp # test giao thức chạy trên PC
│   └── virtual/                # YoloUNO ảo: chạy firmware thật trên PC (chỉ để phát triển)
└── tools/node_a_cli.py         # gửi lệnh trực tiếp tới Node A qua USB (hiệu chuẩn ẩm đất, đo σ, ...)
```

## Tính năng và yếu tố công nghệ

| Mã | Tính năng | Thành phần |
|---|---|---|
| T06 | ESP-NOW A ↔ B: ACK 200 ms, gửi lại tối đa 3 lần, chống lệnh trùng theo `seq` | Node A, Node B |
| T07 | Webserver tự viết trên Node A (`/`, `/api/status`, `/api/pump`, `/api/stop`, `/api/fan`), điểm phát dự phòng `SI-NodeA` | Node A |
| T08 | Gateway gom dữ liệu, nhận RPC từ CoreIOT, chuyển đúng node | Gateway |
| T09 | Chẩn đoán chu kỳ tưới trên Gateway (luật 3σ; cây quyết định khi đủ dữ liệu) | Gateway |
| T10 | Web giám sát, điều khiển trên Gateway (cổng 8080) | Gateway |
| T11 | Device profile và dashboard CoreIOT, nút "Đọc ngay" | CoreIOT |
| T12 | Rule chain: tự tưới khi ẩm đất < `soil_min` (35 %), tự bật/tắt quạt theo nhiệt độ, độ ẩm | CoreIOT |
| T13 | Alarm HighTemperature, TankEmpty, IrrigationFault và gửi email | CoreIOT |
| T14 | OTA firmware cho Node A từ CoreIOT | CoreIOT, Node A |
| T15 | SI-Gateway và hai device con phản ánh Gateway local | CoreIOT, Gateway |
| N06 | Trang nhật ký sự kiện riêng (`/events`), lưu SQLite, xuất CSV | Gateway |

## Phần cứng Node A

| Linh kiện | Cổng shield | GPIO |
|---|---|---|
| DHT20 | I2C | SDA 11, SCL 12 (địa chỉ 0x38) |
| Ẩm đất (2 que) | A1-A0 | 1 (ADC1) |
| Ánh sáng | A3-A2 | 3 (ADC1) |
| Siêu âm | D4-D3 | TRIG 6, ECHO 7 |

Node B: bơm cắm cổng `USB_OUTPUT1` của module 2 cổng USB OhStem ở D3-D4 (GPIO6); quạt mini ở D5-D6 (GPIO8); LED RGB trên board (GPIO45).

Chỉ dùng chân ADC1, vì ADC2 không đọc được khi bật Wi-Fi.

## Cài đặt

### 1. CoreIOT
1. Tạo 3 device profile: `SI_Gateway`, `SI_Sensor`, `SI_Actuator`. Tạo device `SI-Gateway` và bật **Is gateway**. Hai device con sẽ được Gateway tự tạo khi kết nối.
2. Vào **Rule chains → Import** để nạp `coreiot/rulechain_si.json`, rồi đặt rule chain này làm mặc định cho `SI_Sensor` và `SI_Actuator`. Nếu muốn sửa rule chain thì sửa `build_rulechain.py` rồi chạy `python coreiot/build_rulechain.py` để sinh lại file JSON.
3. Vào **Dashboards → Import** để nạp `coreiot/dashboard.json`, rồi chỉnh lại alias trỏ tới device của mình.
4. Tạo notification rule cho 3 alarm HighTemperature, TankEmpty, IrrigationFault.
5. Tạo relation **Controls** từ SI-Sensor sang SI-Actuator.

### 2. Node A (PlatformIO)
```bash
cd firmware/node_a_yolouno
cp include/secrets.example.h include/secrets.h   # điền Wi-Fi và access token của SI-Sensor
pio run -t upload && pio device monitor
```
- Khai báo MAC của Node B ở `NODE_B_MAC` trong `include/config.h`.
- Node A và Node B phải vào **cùng một Wi-Fi** để chung kênh. Log hai bên phải in cùng số `kenh N`.
- Mức bồn cạn là `D_MAX_MM` trong `config.h`. Hãy đo lại trên bồn thật sao cho bơm vẫn ngập nước khi bồn ở mức cạn.
- Hiệu chuẩn ẩm đất bằng lệnh sau. Nhớ tắt Gateway trước, vì Gateway và lệnh này dùng chung cổng COM.
  ```bash
  python tools/node_a_cli.py COM5 calibrate dry   # que trong đất khô
  python tools/node_a_cli.py COM5 calibrate wet   # đất tưới bão hòa
  ```

### 3. Cập nhật OTA (T14)
1. Đổi `FW_VERSION` trong `config.h`, rồi build ra file `.bin`.
2. Trên CoreIOT, vào **OTA updates**, tạo gói với tiêu đề `SI-Sensor`, phiên bản mới, profile `SI_Sensor`, rồi tải file `.bin` lên.
3. **Gán gói vào device profile `SI_Sensor`** (ô Firmware). Nếu chỉ thêm gói vào kho thì thiết bị không cập nhật.
4. Node A hỏi CoreIOT mỗi 60 s. Thiết bị sẽ báo lần lượt `fw_state` DOWNLOADING → DOWNLOADED → VERIFIED → UPDATING → UPDATED.

### 4. Test giao thức trên PC
```bash
cd firmware/tests
g++ -std=c++17 -I../lib/si_protocol test_protocol.cpp -o t && ./t
```

### 5. YoloUNO ảo (không cần mạch)
`firmware/virtual/` biên dịch firmware thật của Node A và Node B thành một chương trình chạy trên PC (cần g++ MinGW). Cách dùng chi tiết nằm ở đầu file `run_sim.py`.

Bộ này cần thư mục `firmware/node_b_yolouno/` và `gateway/` (lấy từ repo nhóm). **Số liệu từ YoloUNO ảo là giả lập**, chỉ dùng để thử logic. Không dùng chúng cho báo cáo, và không chạy với `--cloud` trên tài khoản CoreIOT thật.

## Kết quả trên mạch thật (19/12/2026)

- **OTA:** thành công 2/2 lần, 1.0.0 → 1.1.0 mất 72 s, 1.1.0 → 1.2.0 mất 80 s (tính từ lúc gán gói đến UPDATED).
- **Chẩn đoán:** mỗi chu kỳ tưới cho kết quả sau 72,1–72,5 s (mục tiêu ≤ 90 s). Đã ghi nhận được OK, NO_FLOW, MISDIRECTED, INCONCLUSIVE và TANK_EMPTY.
- **Thời gian Gateway xử lý RPC:** `readNow` 534–619 ms, `setStateFan` khoảng 240 ms (mục tiêu < 2 s).
- **Khi mất Internet:** web Gateway và webserver Node A vẫn điều khiển quạt qua ESP-NOW được.

Chi tiết và video minh chứng nằm trong báo cáo của nhóm.

## Bảo mật

`secrets.h` và `gateway/config.yaml` chứa mật khẩu Wi-Fi và access token, nên đã được đưa vào `.gitignore`. Repo chỉ giữ file mẫu `secrets.example.h`. **Không commit token**, kể cả file `.bin` đã build, vì token nằm sẵn bên trong.
