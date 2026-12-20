# Cấu hình CoreIOT (T11, T12, T13, T14, T15)

## 1. Device profile và device

| Device | Device profile | Cách tạo |
|---|---|---|
| SI-Gateway | SI_Gateway | Tạo tay, bật cờ **Is gateway**. Lấy access token → `gateway/config.yaml` |
| SI-Sensor | SI_Sensor | Gateway tự tạo khi gửi `v1/gateway/connect` với `type: SI_Sensor` |
| SI-Actuator | SI_Actuator | Như trên, `type: SI_Actuator` |

1. **Tạo trước** 3 device profile `SI_Gateway`, `SI_Sensor`, `SI_Actuator` (để device con nhận đúng profile).
2. Import rule chain `rulechain_si.json` (Rule chains → Import). Đặt làm **Default rule chain** của profile
   `SI_Sensor` và `SI_Actuator`.
3. Chạy Gateway một lần để CoreIOT tạo SI-Sensor, SI-Actuator.
4. Tạo **relation** từ SI-Sensor sang SI-Actuator: SI-Sensor → Relations → Add, hướng *From*, loại `Controls`,
   tới SI-Actuator. RuleChain dùng relation này để đổi originator và đọc trạng thái quạt.
5. SI-Sensor → Attributes → Server attributes → thêm `soil_min` = 35 (đổi ngưỡng tưới từ xa).

Sửa script TBEL trong `scripts/`, chạy `python coreiot/build_rulechain.py` rồi import lại.

## 2. RuleChain `SI Smart Irrigation` (T12, T13)

| Nhánh | Điều kiện | Hành động |
|---|---|---|
| Tưới | `soil < soil_min` (server attribute, mặc định 35) và `tank_ok == 1` | Đổi originator sang SI-Actuator, RPC `water {sec:5, src:"rule"}`. Gateway thay 5 s bằng liều mL đề xuất khi bồn đã hiệu chuẩn và đã học đủ (≥ 3 lần tưới OK) |
| Quạt bật | `temp > 32` hoặc `hum > 85`, và `fan` hiện tại ≠ 1 | RPC `setFan {state:true, src:"rule"}` |
| Quạt tắt | `temp < 30` và `hum < 80`, và `fan` hiện tại ≠ 0 | RPC `setFan {state:false, src:"rule"}` |
| Nhiệt cao | `temp > 38` (xóa khi < 37) | Alarm `HighTemperature` Major |
| Bồn cạn | `tank_ok == 0` | Alarm `TankEmpty` Major |
| Tưới lỗi | `irrigation_result` ∈ {NO_FLOW, MISDIRECTED, EXTERNAL, LOW_FLOW} (xóa khi OK) | Alarm `IrrigationFault` Critical |

RuleChain chỉ gửi lệnh quạt khi trạng thái cần đổi (đọc telemetry `fan` của SI-Actuator qua relation).
Gateway chặn lệnh tưới lặp bằng thời gian nghỉ 5 phút; chế độ tay bỏ qua lệnh `src=rule`.

**Notification (T13):** Notification center → Rules → Add: trigger **Alarm**, alarm types `HighTemperature`,
`TankEmpty`, `IrrigationFault`, severity bất kỳ, kênh Web (+ Email nếu có). Chụp ảnh thông báo nhận được.

## 3. RPC (Gateway trả lời ngay, T15)

| Method | Tham số | Device | Trả về |
|---|---|---|---|
| `readNow` | — | SI-Sensor | Toàn bộ số đo mới trong 2 s |
| `getFwVersion` | — | SI-Sensor | Chuỗi phiên bản |
| `water` | `{"sec":5,"src":"user"\|"rule"}` hoặc `{"ml":150}` | SI-Actuator | `{"accepted":true}` hoặc lý do từ chối (`busy`, `rest`, `tank_empty`, `fault_lock`, `manual_mode`; theo mL thêm `chua_hieu_chuan`, `khong_du_nuoc`, `qua_lieu_toi_da`) |
| `planWater` | `{"ml":150}` | SI-Actuator | Xem trước: số giây, số đợt, mL dự kiến (làm tròn lên), mL còn lại sau tưới |
| `getTank` | — | SI-Actuator | `ml_now`, `pct`, `capacity`, lưu lượng `q`, `t0`, `suggest_ml` |
| `stopPump` | — | SI-Actuator | Trạng thái bơm |
| `setFan` / `setStateFan` | `{"state":true,"src":…}` / `true` | SI-Actuator | Trạng thái quạt |
| `getStateFan`, `getStatePump` | — | SI-Actuator | `true`/`false` (cho widget switch) |
| `setMode` / `setStateMode` | `{"auto":true}` / `true` | SI-Actuator | Chế độ |
| `getStateMode` | — | SI-Actuator | `true` = tự động |
| `clearFault` | — | SI-Actuator | Đã xóa khóa lỗi |

Bồn đã hiệu chuẩn (trang `/tank` của web Gateway): SI-Sensor gửi thêm `water_ml` (mL còn trên mức hút) và `water_pct`.

Kết quả chu kỳ tưới gửi sau bằng telemetry SI-Actuator: `irrigation_result`, `delta_d_mm`, `delta_soil`, `ml_plan`, `ml_real`,
`cycle_s`, `diag_by` (`rule` / `tree` / `guard`), `fault_lock`, `phase`.

## 4. Dashboard (T11) — một trang, ba khối

Tạo dashboard, thêm **alias** `Sensor` = SI-Sensor, `Actuator` = SI-Actuator (dashboard theo device profile:
alias kiểu *Device type* SI_Sensor / SI_Actuator).

| Khối | Widget | Nguồn |
|---|---|---|
| Hiện trạng | Card / Digital gauge: nhiệt độ `temp`, độ ẩm `hum`, ẩm đất `soil`, mực bồn `dist_mm`, `tank_ok` | Sensor |
| | LED indicator: bơm `pump`, quạt `fan`; Card: kết quả tưới gần nhất `irrigation_result`, `delta_d_mm`, `delta_soil`, `ml_plan` / `ml_real` | Actuator |
| | Gauge / liquid level: nước trong bồn `water_ml`, `water_pct` | Sensor |
| Lịch sử | Time series chart: `soil` và `dist_mm` trên cùng biểu đồ (2 trục) | Sensor |
| Điều khiển | Nút RPC **Tưới 5 s**: `water` `{"sec":5,"src":"user"}`; **Tưới 150 mL**: `water` `{"ml":150}`; **Dừng**: `stopPump`; **Xóa lỗi**: `clearFault` | Actuator |
| | Switch **Quạt**: set `setStateFan`, get `getStateFan`; switch **Tự động**: `setStateMode` / `getStateMode` | Actuator |
| | Nút **Đọc ngay**: `readNow` (two-way, hiển thị kết quả) | Sensor |
| | Alarms table | cả hai |

Sau khi dựng xong: Export dashboard → lưu `coreiot/dashboard.json` vào repo. Chụp ảnh ở chế độ **view**, che token
bằng khối đặc.

## 5. OTA cho Node A (T14) — thử ngay tuần 1

Gateway API không có topic firmware cho device con, nên Node A tự tải qua HTTP bằng **access token của device con
SI-Sensor** (Devices → SI-Sensor → Copy access token → `SENSOR_TOKEN` trong `secrets.h`).

1. Build bản mới: đổi `FW_VERSION` trong `config.h` thành `1.1.0`, `pio run`; file ở `.pio/build/yolo_uno/firmware.bin`.
2. OTA updates → Add package: title `SI-Sensor`, version `1.1.0`, profile `SI_Sensor`, checksum SHA256, upload `.bin`.
3. Device profile `SI_Sensor` → Firmware = gói vừa tạo (chỉ profile SI_Sensor được gán OTA).
4. Node A kiểm tra mỗi 60 s (`GET /api/v1/{token}/attributes?sharedKeys=fw_title,fw_version`), tải
   `GET /api/v1/{token}/firmware?title=…&version=…`, ghi bằng `Update`, khởi động lại, báo `fw_state = UPDATED`
   qua `POST /api/v1/{token}/telemetry`. Không bắt đầu OTA khi đang trong chu kỳ tưới.
5. Minh chứng: log serial (`[OTA] 10% ... fw_state = UPDATED`) và ảnh CoreIOT trước/sau (`current_fw_version`).

Cách này chưa được kiểm chứng trên CoreIOT. Nếu device con không tải được bằng token riêng, hỏi thầy ngay.
Token trong URL HTTP không được mã hóa: ghi vào phần hạn chế, hoặc đặt `COREIOT_HTTPS true` + port 443.
