# Đấu nối phần cứng

> Ghi lại cổng và chân GPIO **thực tế** vào file này khi lắp (đặc tả mục 4). Chân chỉ sửa trong `pins.h`, không sửa code.
> ESP32 **không chịu 5 V** ở chân GPIO. Cảm biến analog cấp **3V3**.

## Sơ đồ tổng thể

```
 Node A - YoloUNO (cảm biến, web, OTA)                    Node B - YoloUNO (chấp hành)
 DHT20 ─I2C   ẩm đất ─A1-A0   ánh sáng ─A3-A2            relay bơm ─D3-D4── bơm chìm (nguồn 5 V riêng)
 siêu âm ─D4-D3 trên nắp bồn                             relay quạt ─D5-D6── quạt mini   LED RGB có sẵn
          │ USB serial                 <──── ESP-NOW (cùng Wi-Fi, cùng kênh) ────>
          v
  PC: gateway/main.py ── MQTT Gateway API ──> CoreIOT (SI-Gateway, SI-Sensor, SI-Actuator)
```

Số GPIO của cổng D theo variant `yolo_uno` của OhStem (ghi trong `firmware/node_b_yolouno/include/pins.h`):
D3 = GPIO6, D4 = GPIO7, D5 = GPIO8, D7 = GPIO10. Cổng analog A0 = GPIO1, A1 = GPIO2, A2 = GPIO3, A3 = GPIO4.
Mỗi cổng 4 chân có 2 dây tín hiệu, và **hai cổng analog cạnh nhau dùng chung một đường** (A1-A0 và A2-A1 cùng có A1).

## Node A — YoloUNO (`firmware/node_a_yolouno/include/pins.h`)

| Linh kiện (kit) | Cổng trên shield | GPIO | Trong `pins.h` | Ghi chú |
|---|---|---|---|---|
| DHT20 | cổng I2C (đỏ) | SDA 11 / SCL 12 | `PIN_SDA 11`, `PIN_SCL 12` | I2C 0x38, giống Lab 3 `Wire.begin(11, 12)` |
| Cảm biến ẩm đất (2 que) | A1-A0 (vàng) | GPIO1 | `PIN_SOIL 1` | ADC1. Que khô ra 0 mV, ướt thì mV **tăng** |
| Cảm biến ánh sáng OhStem | A3-A2 (vàng) | GPIO3 | `PIN_LIGHT 3` | ADC1. mV **giảm** khi sáng |
| Cảm biến siêu âm | D4-D3 (trắng) | TRIG 6 / ECHO 7 | `PIN_TRIG 6`, `PIN_ECHO 7` | Xem lưu ý ECHO bên dưới |
| Cáp USB-C dữ liệu | | | | Gateway đọc/ghi JSON qua cổng COM |

Đã kiểm trên board thật (05/12/2026): quét từng cặp chân cho siêu âm, rút/cắm cảm biến và che/chiếu đèn cho ánh sáng.

- **Chỉ cắm vào cổng I2C (đỏ) các module I2C.** Bốn cổng I2C chung 2 dây SDA/SCL: cắm cảm biến analog vào đó sẽ kéo
  SDA xuống thấp, quét I2C ra địa chỉ giả và DHT20 mất.
- **Không cắm ánh sáng vào A2-A1 khi đất đang ở A1-A0.** Hai cổng chung đường A1, module ánh sáng làm lệch số đo đất
  (đo được: GPIO1 nhảy từ ~1710 lên ~2180 mV khi cắm module ánh sáng vào A2-A1).
- **ECHO 5 V:** đo chân ECHO bằng đồng hồ khi có vật trước cảm biến. Nếu lên 5 V thì thêm cầu chia
  1 kΩ (nối tiếp) + 2 kΩ (xuống GND) trước GPIO7, hoặc cấp cảm biến 3V3 nếu module chạy được ở 3V3.
- Siêu âm gắn trên nắp bồn, nhìn thẳng xuống mặt nước; **cách mặt nước đầy ít nhất 5 cm**. Vật quá gần cho số cố định ~30 mm.
- Chỉ dùng chân ADC1 (GPIO1–10): ADC2 không đọc được khi bật Wi-Fi.
- Que đất 2 đầu: khô và rút dây đều ra 0 mV, nên firmware **không phát hiện được rút dây que đất**
  (`SOIL_MV_MIN = -1` trong `config.h`). Chỉ ADC chạm 3,15 V mới báo lỗi đất.

## Node B — YoloUNO (`firmware/node_b_yolouno/include/pins.h`)

| Linh kiện | Cổng trên shield | GPIO | Trong `pins.h` | Ghi chú |
|---|---|---|---|---|
| Relay bơm | D3-D4 (tín hiệu ở D3) | 6 | `PIN_PUMP 6` | |
| Relay quạt | D5-D6 (tín hiệu ở D5) | 8 | `PIN_FAN 8` | |
| LED RGB | có sẵn trên board | 45 | `PIN_RGB 45` | NeoPixel 1 bóng |

- `RELAY_ON HIGH`. Relay kích mức thấp thì đổi hai dòng `RELAY_ON` / `RELAY_OFF` trong `pins.h`.
- **Tránh D9 (GPIO18) cho relay**: chân này có thể lên mức cao lúc cấp nguồn.
- Đèn: xanh dương = đang bơm; đỏ = lỗi, bồn cạn hoặc mất số mực nước; xanh lá = bình thường.
- Remote IR (đặc tả 7.2) **chưa làm** trên Node B YoloUNO.

Lớp bảo vệ của Node B, không phụ thuộc Gateway hay Internet (đã thử trên mạch 05/12/2026):

| Bảo vệ | Hành vi |
|---|---|
| Khởi động | Tắt relay bơm và quạt trước mọi việc khác |
| Mỗi lệnh bơm | Tối đa 15 s rồi tự tắt (lệnh 40 s chỉ chạy 15 s) |
| Đang bơm | Từ chối lệnh bơm mới (`busy`) |
| Bồn cạn (`tank_ok = 0`) | Từ chối bơm; đang bơm thì tắt |
| Quá 30 s không có gói của Node A | Từ chối bơm, tắt bơm **và tắt quạt** |

## Nguồn và an toàn (đặc tả mục 4)

- Bơm và quạt lấy **nguồn 5 V riêng**, không lấy từ board. Motor kéo dòng lớn có thể làm board sụt áp và khởi động lại:
  khi đó monitor Node B in `Ly do khoi dong: 9 (SUT AP (brownout))`.
- **Diode 1N4007 song song với mỗi động cơ rời** (bơm, quạt 2 dây), vạch trên diode quay về cực dương.
- **Đầu ra của ống cao hơn mực nước cao nhất trong bồn**, nếu không nước tự chảy (siphon) sau khi tắt bơm,
  làm hỏng phép đo và tràn chậu.
- Đặt board cao hơn bồn và che kín khỏi nước. Ngắt nguồn trước khi đổi dây.
- Bơm không để chạy khô quá vài giây khi thử. Rút dây bơm nếu chưa có nước: relay và log vẫn đủ để thử logic.

## Wi-Fi, kênh và MAC

- Hai node vào **cùng một Wi-Fi 2.4 GHz** (SSID, mật khẩu trong `secrets.h` của từng node, không commit).
  Đổi mật khẩu Wi-Fi thì sửa cả hai file và nạp lại cả hai node.
- Log khởi động: Node A in `[WIFI] IP ... kenh N`, Node B in `WiFi OK, kenh N`. **Hai số phải bằng nhau.**
  Node A không vào được Wi-Fi thì tự về kênh 1, khi đó hai node không nói chuyện được.
  Điểm phát khởi động lại có thể đổi kênh: bấm RST cả hai board.
- Node A gửi thẳng tới `NODE_B_MAC` (`node_a_yolouno/include/config.h`).
  Node B chỉ nhận gói từ `PEER_MAC` (`node_b_yolouno/include/secrets.h`); để toàn 0 thì Node B không bật ESP-NOW.

| Board | MAC | Cổng COM | Kênh khi thử (19/12/2026) |
|---|---|---|---|
| Node A YoloUNO | A4:CB:8F:F1:10:38 | COM14 | 11 |
| Node B YoloUNO | F0:F5:BD:45:1B:74 | COM15 | 11 |

Đổi board thì sửa `NODE_B_MAC` (Node A `config.h`) và `PEER_MAC` (Node B `secrets.h`). MAC xem bằng `pio device list` (cột `SER=`).

## Hiệu chuẩn trước khi đặt ngưỡng (đặc tả 6.4)

Tắt Gateway và monitor VS Code (cùng cổng COM), rồi chạy bằng Python của PlatformIO (có sẵn `pyserial`):

```
C:\Users\<ten>\.platformio\penv\Scripts\python.exe tools/node_a_cli.py COM7 calibrate dry   # que trong đất khô
C:\Users\<ten>\.platformio\penv\Scripts\python.exe tools/node_a_cli.py COM7 calibrate wet   # đất bão hòa, chờ 1 phút
C:\Users\<ten>\.platformio\penv\Scripts\python.exe tools/node_a_cli.py COM7 sigma -n 100    # mặt nước yên: sigma siêu âm
```

1. **Ẩm đất:** 2 điểm khô / bão hòa, lưu NVS. Mốc tạm hiện tại: khô 0 mV (que ngoài không khí), ướt 1894 mV
   (que nhúng nước). **Đo lại bằng đất trong chậu** trước khi lấy số liệu Chương 4.
2. **Ánh sáng:** mốc tạm `LIGHT_DARK_MV 2700`, `LIGHT_BRIGHT_MV 1000` trong `config.h`; đo lại mức tối và sáng nơi đặt chậu.
3. **Siêu âm:** 100 mẫu khi mặt nước yên → σ; `diagnose.dd_min` = 3σ. Làm tương tự cho ẩm đất → `dm_min`.
4. **Bồn và bơm:** web Gateway `/tank` → "Hiệu chuẩn bồn" (đưa ống ra xô, đổ một lượng nước đã biết, nhập số mL).
   Gateway tự lập bảng thể tích theo mực nước và lưu lượng Q, không cần đo kích thước bồn. Kiểm tra lại một lần bằng
   cốc chia vạch: `water --sec 5` hứng nước, so với `5 × Q`. Ghi cả hai số vào `measurements.csv`.
5. **Chọn bồn:** Δh = Q × T_pump / A phải đủ lớn so với 3σ, nên ≥ 10 mm.
6. **d_max:** khoảng cách lúc nước còn vừa đủ ngập bơm → `D_MAX_MM` (Node A) và `diagnose.d_max_mm` (Gateway).
   Hiệu chuẩn bồn (bước 4) tự tìm mức đầu hút và gửi mức cạn = đầu hút − 5 mm xuống Node A, nên `D_MAX_MM` chỉ cần
   là giới hạn an toàn (≥ mức đầu hút, ví dụ khoảng cách tới đáy bồn). Kiểm tra trên bồn thật: nhìn ống hút lúc
   mặt nước gần đầu hút, ghi khoảng cách lúc bơm bắt đầu hút khí và mức cạn Gateway tìm được vào `measurements.csv`.

Ghi mọi số đo vào `docs/measurements.csv` ngay khi đo. Số đo giả lập (bản tin có `"sim":1`) không ghi vào đây.
