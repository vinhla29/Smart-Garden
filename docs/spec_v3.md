<!-- Ban .md cua BTL_IoT_TuoiCay_DacTa_v3.docx (dac ta phu luc A yeu cau luu vao docs/). Ban goc la file .docx. -->

Hệ thống tưới cây thông minh tự chẩn đoán lỗi
Đặc tả dự án v3 · Môn Internet of Things (HK261) · GVHD: TS. Lê Trọng Nhân · 04/12/2026

# 1. Tóm tắt
Hệ thống gồm 2 node: một YoloUNO (cảm biến, webserver) và một Yolo:Bit (điều khiển bơm, quạt), cùng một IoT Gateway viết bằng Python trên PC và nền tảng CoreIOT. Điểm cốt lõi: sau mỗi lần bơm, hệ thống đối chiếu độ giảm mực nước trong bồn (siêu âm) với độ tăng ẩm đất để biết lần tưới có thành công không, và nếu không thì hỏng ở khâu nào.
Vấn đề thật: bơm hỏng, ống tuột hay bồn cạn làm cây không được tưới trong khi hệ thống vẫn tưởng đã tưới.
Làm được bằng đồ đang có: bộ kit có Yolo:Bit, cộng một YoloUNO.
Đo được: gây lỗi thật, rồi tính precision và recall cho từng loại lỗi.

## Thay đổi so với v2
| Mục | v2 | v3 | Lý do |
|---|---|---|---|
| Node B | YoloUNO | Yolo:Bit | Chỉ mượn được 1 YoloUNO |
| Webserver (T07) | Node B | Node A | Phần chạy trên thiết bị đặt ở YoloUNO |
| OTA (T14) | Cả hai node | Node A | Đề ghi OTA “cho thiết bị”; giữ Node B đơn giản |
| Rủi ro mới | — | Yolo:Bit | Cần thầy đồng ý; phải tự xác định chân |
| Điểm công nghệ | 12.0 | Không đổi tổ hợp mã |



# 2. Ràng buộc và việc cần chốt trước

## 2.1 Ràng buộc từ giảng viên (nhóm ghi lại ở v1)
| Nội dung | Hệ quả thiết kế |
|---|---|
| Trừ lý do đặc biệt mới được dùng board khác YoloUNO | Cảm biến, webserver, OTA đều ở YoloUNO. Yolo:Bit (ESP32 đời đầu) chỉ giữ cơ cấu chấp hành, cần thầy đồng ý |
| Không dùng cảm biến thật thì không có điểm cho phần đó | Không giả lập số liệu trong minh chứng |
| T15 làm theo phương án A | Device Gateway và device con trên CoreIOT; đẩy telemetry lên, chuyển lệnh xuống; không đồng bộ attribute hai chiều |
| Thầy soi lệnh điều khiển từ server xuống | Có nút “Đọc ngay”, thiết bị trả lời liền, quay rõ trong video |
| Cảnh báo một người ôm hết việc | Mỗi thành viên commit bằng tài khoản riêng |



## 2.2 Hỏi thầy và lab trước khi code
Quan trọng nhất: lab chỉ có 1 YoloUNO, nhóm dùng thêm Yolo:Bit làm node chấp hành (nối ESP-NOW) được không?
Nhóm đổi đề tài sang tưới cây tự chẩn đoán lỗi, thầy có cần đăng ký lại không?
Decision tree train từ dữ liệu lỗi thật, chạy trên Gateway, có tính T09 không?
Một web trên Gateway có thêm nhật ký sự kiện được tính cả T10 và N06 không, hay phải là hai giao diện?
Lab có cho mượn YoloUNO và bộ kit suốt 3 tuần, và cho nạp đè firmware Arduino lên Yolo:Bit không?
Nếu thầy không đồng ý câu 1, chuyển sang phương án dự phòng ở mục 9.

# 3. Kiến trúc hệ thống
Hình 1. Kiến trúc: YoloUNO, Yolo:Bit, 1 Gateway, CoreIOT
Hệ thống theo mô hình qua IoT Gateway. Wi-Fi của node chỉ dùng cho ESP-NOW, webserver và tải firmware OTA; số liệu và lệnh của Node B đi qua Node A.
| Device | Device profile | Vai trò |
|---|---|---|
| SI-Gateway | SI_Gateway | Bật cờ Is gateway; một kết nối MQTT duy nhất |
| SI-Sensor | SI_Sensor | Device con đại diện Node A (YoloUNO) |
| SI-Actuator | SI_Actuator | Device con đại diện Node B (Yolo:Bit) |


Chỉ profile SI_Sensor được gán gói firmware OTA. Tạo relation từ SI-Sensor sang SI-Actuator để RuleChain gửi lệnh đúng thiết bị.

# 4. Phần cứng
| Món | Node | Nguồn | Ghi chú |
|---|---|---|---|
| 1 YoloUNO, cáp USB-C dữ liệu | A | Lab | Đủ cổng Grove cho cả 4 cảm biến |
| 1 Yolo:Bit, mạch mở rộng cổng Grove, cáp USB dữ liệu | B | Kit | ESP32 đời đầu; cấp nguồn riêng qua USB |
| DHT20 (I2C) | A | Kit | Nhiệt độ, độ ẩm không khí |
| Cảm biến ẩm đất (điện trở) | A | Kit | Cổng analog thuộc ADC1; dễ ăn mòn, chỉ cắm vào đất khi test |
| Cảm biến siêu âm | A | Kit | Gắn trên nắp bồn, nhìn thẳng xuống mặt nước |
| Cảm biến ánh sáng | A | Kit | Số liệu hiển thị trên dashboard |
| 2 module relay | B | Kit | Bơm và quạt |
| Bơm chìm mini, ống | B | Kit | Không để chạy khô |
| Quạt mini | B | Kit | Module có cổng Grove thì cắm thẳng; motor 2 dây thì đi qua relay |
| LED RGB | B | Kit | Xanh lá: bình thường; xanh dương: đang bơm; đỏ: lỗi |
| IR receiver, remote | B | Kit | Điều khiển tại chỗ, không tính điểm |
| Nguồn 5 V riêng cho bơm, diode 1N4007 | B | Tự có / mua | Không lấy nguồn bơm từ board |
| Bồn nước, cốc chia vạch, nhiều cốc đất khô | — | Tự mua | Mỗi cốc chỉ dùng được vài chu kỳ trước khi quá ướt |
| Router Wi-Fi 2.4 GHz, PC | — | Có sẵn | Cố định kênh Wi-Fi (1, 6 hoặc 11) |


Lưu ý lắp đặt
Đầu ra của ống phải cao hơn mực nước cao nhất trong bồn. Nếu thấp hơn, nước có thể tiếp tục tự chảy (siphon) sau khi tắt bơm, làm hỏng phép đo và tràn chậu.
Mắc diode song song với mỗi động cơ rời, vạch trên diode quay về cực dương.
Đặt board cao hơn bồn và che kín khỏi nước. Ngắt nguồn trước khi đổi dây.
Trên Yolo:Bit, chưa nối bơm cho đến khi đã thử: relay không nhá lúc cấp nguồn hoặc reset, và đóng chắc khi điều khiển từ cổng mạch mở rộng.
Từ siêu âm đến mặt nước đầy nên cách ít nhất 5 cm.
Ghi lại cổng và chân GPIO thực tế vào docs/wiring.md khi lắp.

# 5. Tính năng và yếu tố công nghệ
| Mã | Tính năng (kiểm chứng được) | Nơi chạy | Công nghệ | Điểm |
|---|---|---|---|---|
| F01 | Đọc DHT20, ẩm đất, ánh sáng, mực bồn mỗi 10 giây; gửi Gateway qua USB serial | Node A | Ngoài danh sách | — |
| F02 | Trao đổi số đo, lệnh, trạng thái qua ESP-NOW; ACK 200 ms, gửi lại tối đa 3 lần, không thực hiện lệnh trùng | A ↔ B | T06 | 1.5 |
| F03 | Webserver tự viết: xem số đo, bật bơm và quạt khi mất Internet | Node A | T07 | 1.0 |
| F04 | Gom dữ liệu, đẩy lên bằng Gateway API; nhận RPC và chuyển đúng node | Gateway | T08 | 1.0 |
| F05 | Phân loại kết quả mỗi chu kỳ tưới thành 4 lớp trong tối đa 90 giây | Gateway | T09 | 1.0 |
| F06 | Giao diện web local giám sát, điều khiển; chạy khi mất CoreIOT | Gateway | T10 | 1.0 |
| F07 | Dashboard theo device profile; nút “Đọc ngay” trả số mới trong 2 giây | CoreIOT | T11 | 1.0 |
| F08 | Tự tưới khi đất khô; tự bật, tắt quạt theo nhiệt độ và độ ẩm | CoreIOT | T12 | 1.0 |
| F09 | Notification khi tưới lỗi, bồn cạn hoặc nhiệt độ trên 38 °C | CoreIOT | T13 | 0.5 |
| F10 | OTA cho Node A, hiển thị phiên bản trước và sau | CoreIOT, node | T14 | 2.0 |
| F11 | Device Gateway và device con phản ánh gateway local: online, telemetry, RPC hai chiều | CoreIOT, Gateway | T15 | 2.0 |
| F12 | Dashboard riêng phát hiện, ghi lại sự kiện lỗi (SQLite), xem lại và xuất CSV | Gateway | N06 | 1.0 |


Tổng: công nghệ 12.0 điểm, tính theo trần là 8/8; nâng cao 1/1. Dư 4 điểm so với trần để phòng phần làm chưa trọn. T06 chỉ tính được nếu thầy chấp nhận Yolo:Bit. F01 dùng I2C, ADC và siêu âm ngoài danh sách T nên cần mô tả trong phần phân tích hệ thống.
Nếu thiếu thời gian: giữ T14, T15 (kèm T08) trước hết, rồi đến lõi đề tài T09, T06. T13 và T10 có thể hy sinh đầu tiên mà công nghệ vẫn còn 10.5 điểm.

# 6. Lõi đề tài: chẩn đoán lỗi tưới

## 6.1 Một chu kỳ tưới (Gateway điều phối)
Kiểm tra: không có chu kỳ khác đang chạy, đã qua thời gian nghỉ (5 phút, cấu hình được), bồn còn nước.
Đo trước: d0 là trung vị 15 mẫu khoảng cách tới mặt nước (mm); m0 là trung vị ẩm đất (%).
Bơm T_pump = 5 giây.
Chờ 5 giây cho mặt nước yên, đo d1. Δd = d1 − d0 (dương nghĩa là mực giảm).
Chờ nước ngấm T_soak = 60 giây, đo m1. Δm = m1 − m0.
Phân loại, ghi nhật ký, đẩy kết quả lên CoreIOT.

## 6.2 Bốn kết luận
| Mực bồn | Ẩm đất | Nhãn | Ý nghĩa |
|---|---|---|---|
| Giảm | Tăng | OK | Tưới bình thường |
| Không giảm | Không tăng | NO_FLOW | Bơm hoặc relay hỏng, ống tắc |
| Giảm | Không tăng | MISDIRECTED | Ống lệch khỏi chậu, hoặc cảm biến ẩm đất hỏng |
| Không giảm | Tăng | EXTERNAL | Siêu âm kẹt, hoặc có nước vào chậu không qua bơm |



## 6.3 Khi không kết luận và các lớp bảo vệ
INCONCLUSIVE: đất đã gần bão hòa (m0 > 70%), nhiễu siêu âm lớn, hoặc có người bơm tay trong lúc đang đo.
TANK_EMPTY: d0 vượt d_max thì khóa bơm. Chọn d_max sao cho bơm vẫn ngập nước.
SENSOR_FAULT: siêu âm không có tín hiệu phản hồi, hoặc ADC ẩm đất ngoài dải hợp lệ.
Node B (Yolo:Bit) tự bảo vệ, không phụ thuộc Gateway hay Internet: relay tắt khi khởi động; mỗi lệnh bơm tối đa 15 giây rồi tự tắt; bồn cạn hoặc quá 30 giây không có số mực nước thì từ chối bơm.
Hai lần lỗi liên tiếp thì Gateway dừng tưới tự động cho đến khi người dùng bấm “Xóa lỗi”.

## 6.4 Hiệu chuẩn trước khi đặt ngưỡng
Ẩm đất: lấy 2 điểm (đất khô, đất bão hòa) để quy giá trị ADC về 0–100%.
Siêu âm: đo 100 mẫu khi mặt nước yên, tính độ lệch chuẩn σ; ngưỡng giảm mực tối thiểu là 3σ. Làm tương tự cho ẩm đất.
Bơm: chạy 5 lần, hứng vào cốc chia vạch để tính lưu lượng Q.
Chọn bồn: Δh = Q × T_pump / A phải đủ lớn so với 3σ, nên đạt từ 10 mm. Ví dụ giả định: Q = 20 mL/s, 5 giây là 100 mL; hộp đáy 10 × 10 cm cho Δh = 10 mm.

## 6.5 AI trên Gateway (T09)
Mô hình DecisionTreeClassifier (scikit-learn, max_depth = 3). Đầu vào: Δd, Δm, T_pump, d0, m0. Đầu ra: 4 nhãn ở mục 6.2. Các trường hợp ở mục 6.3 xử lý bằng luật trước khi đưa vào mô hình. Khi chưa đủ dữ liệu, Gateway chạy bằng ngưỡng 3σ.
| Nhãn | Cách gây lỗi thật để thu dữ liệu |
|---|---|
| OK | Đất khô, hệ thống để nguyên |
| NO_FLOW | Rút giắc nguồn bơm, hoặc bóp kín ống |
| MISDIRECTED | Chuyển đầu ống sang cốc khác, hoặc rút cảm biến khỏi đất |
| EXTERNAL | Đặt vật cố định dưới siêu âm (trên mặt nước), hoặc rút bơm rồi rót tay vào chậu |


Thu ít nhất 25 chu kỳ mỗi nhãn để train, và thêm 10 chu kỳ mỗi nhãn ở buổi khác để test. Báo cáo ma trận nhầm lẫn của cả luật ngưỡng và cây quyết định. Về bản chất cây học hai ngưỡng trên Δd và Δm; cần nói rõ điều này khi vấn đáp, giá trị của nó là ngưỡng lấy từ dữ liệu đo thật.
Khi thu dữ liệu, bật chế độ thu thập để bỏ thời gian nghỉ 5 phút. Nhãn OK và EXTERNAL làm đất ướt dần, nên chuẩn bị sẵn đất khô để thay.

# 7. Hiện thực từng phần

## 7.1 Node A — YoloUNO
| Task FreeRTOS | Chu kỳ | Việc |
|---|---|---|
| task_sense | 10 s | Đọc cảm biến, lọc trung vị, tính tank_ok, đưa vào queue |
| task_serial | theo sự kiện | Gửi số đo lên Gateway; nhận lệnh measure, readNow, lệnh chấp hành |
| task_espnow | 10 s và theo lệnh | Gửi số đo, lệnh sang Node B, chờ ACK; nhận trạng thái Node B |
| task_web | theo yêu cầu | Webserver tự viết, phát triển từ mainserver.cpp của buổi 7 |
| task_ota | 60 s | Kiểm tra phiên bản firmware |


Dùng queue giữa các task và semaphore bảo vệ dữ liệu dùng chung (kiến thức buổi 3 và buổi 6, đưa vào báo cáo).
| Route | Việc |
|---|---|
| GET / | Trang HTML hiển thị số đo, trạng thái bơm và quạt; tự làm mới mỗi 5 giây |
| GET /api/status | Trả JSON trạng thái |
| POST /api/pump | {"sec":5} — chuyển lệnh sang Node B, trả kết quả theo ACK |
| POST /api/stop | Dừng bơm ngay |
| POST /api/fan | {"state":true} |


Demo T07: rút đường Internet của router (cổng WAN) nhưng giữ Wi-Fi nội bộ, cho thấy CoreIOT không điều khiển được nữa, rồi bật bơm từ webserver của Node A; lệnh đi tiếp sang Yolo:Bit qua ESP-NOW. Lệnh bơm tay không đi qua chẩn đoán, chỉ ghi nhật ký.

## 7.2 Node B — Yolo:Bit
| Phần | Việc |
|---|---|
| task_relay | Đóng ngắt bơm, quạt; bộ đếm tự tắt; từ chối bơm theo mục 6.3 |
| task_espnow | Nhận lệnh, trả ACK; gửi trạng thái mỗi 5 giây |
| task_ir | Điều khiển bằng remote, vẫn qua lớp bảo vệ |
| Đèn trạng thái | Module LED RGB của kit; dùng ma trận 5×5 nếu xác định được chân |


Viết bằng Arduino trong PlatformIO, môi trường riêng cho ESP32 đời đầu (thử board = esp32dev). Nạp Arduino sẽ ghi đè firmware OhStem: xin phép lab và hỏi cách khôi phục trước.
Xác định chân. Đặc tả này chưa có bảng cổng P → GPIO của Yolo:Bit. Xin bảng chân từ lab hoặc OhStem. Nếu không có, cắm một relay (chưa nối tải) vào cổng cần dò, nạp đoạn dưới, mở Serial và ghi số đang in lúc relay kêu. Không bấm nút A, B khi đang dò.
```
// do_chan.ino
int ds[] = {2,4,5,12,13,14,15,18,19,21,22,23,25,26,27,32,33};
void setup() { Serial.begin(115200); }
void loop() {
for (int p : ds) {
Serial.println(p);
pinMode(p, OUTPUT);
digitalWrite(p, HIGH); delay(2000);
digitalWrite(p, LOW);  delay(1000);
pinMode(p, INPUT);
}
}
```
Ghi kết quả vào docs/wiring.md và để các số chân trong pins.h, tách khỏi phần logic. Nếu không nạp được Arduino: giữ firmware OhStem, thử lệnh import espnow trong REPL; chạy được thì viết Node B bằng MicroPython và đọc gói tin bằng struct.

## 7.3 IoT Gateway
| File | Việc |
|---|---|
| main.py | Khởi tạo, ghép các thành phần |
| node_link.py | Đọc, ghi serial với Node A |
| coreiot.py | MQTT Gateway API hai chiều (paho-mqtt 2.x) |
| irrigation.py | Máy trạng thái của chu kỳ tưới |
| diagnose.py | Luật bảo vệ và mô hình phân loại |
| events.py | Nhật ký sự kiện bằng SQLite, xuất CSV |
| web.py | Flask: trạng thái, điều khiển, lịch sử sự kiện |


Chu kỳ tưới dài hơn 1 phút nên chạy ở luồng riêng. RPC được trả lời ngay (nhận hay từ chối, kèm lý do), không đợi chẩn đoán xong; kết quả gửi sau bằng telemetry.

## 7.4 CoreIOT
Dashboard một trang, ba khối: Hiện trạng (nhiệt độ, độ ẩm, ẩm đất, mực bồn, bơm, quạt, kết quả tưới gần nhất); Lịch sử (ẩm đất và mực bồn trên cùng biểu đồ thời gian); Điều khiển (Tưới 5 s, Dừng, Quạt, chế độ tự động, Đọc ngay, Xóa lỗi, bảng alarm).
| Nhánh RuleChain | Điều kiện (giá trị khởi điểm) | Hành động |
|---|---|---|
| Tưới | soil < soil_min (35%) và bồn còn nước | Change originator sang SI-Actuator, RPC water |
| Quạt bật | T > 32 °C hoặc RH > 85% | RPC setFan true |
| Quạt tắt | T < 30 °C và RH < 80% | RPC setFan false |
| Nhiệt cao | T > 38 °C | Alarm Major, notification |
| Tưới lỗi | irrigation_result là NO_FLOW, MISDIRECTED hoặc EXTERNAL | Alarm Critical, notification |
| Bồn cạn | tank_ok = false | Alarm Major, notification |


soil_min đặt làm server attribute để đổi ngưỡng từ xa. RuleChain chỉ gửi lệnh quạt khi trạng thái cần đổi. Gateway chặn lệnh tưới lặp bằng thời gian nghỉ.

## 7.5 OTA (T14) cho Node A — thử ngay tuần 1
Gateway API không có topic firmware cho device con, nên Node A tự tải qua HTTP bằng access token của device con SI-Sensor:
Build file .bin, upload vào OTA updates, gán cho profile SI_Sensor.
Node A đọc GET /api/v1/{token}/attributes?sharedKeys=fw_title,fw_version.
Nếu khác phiên bản đang chạy: tải GET /api/v1/{token}/firmware?title=…&version=…, ghi bằng HTTPUpdate, khởi động lại.
Báo current_fw_title, current_fw_version, fw_state = UPDATED qua POST /api/v1/{token}/telemetry.
Không bắt đầu OTA khi đang trong chu kỳ tưới. Cách này chưa được kiểm chứng trên CoreIOT. Nếu device con không tải được bằng token riêng, hỏi thầy ngay. Minh chứng: log serial và ảnh CoreIOT trước, sau cập nhật. Token trong URL HTTP không được mã hóa; ghi vào phần hạn chế hoặc dùng HTTPS.

# 8. Giao thức và định dạng gói tin
Chốt phần này trước khi ba người code song song.

## 8.1 Serial Node A ↔ Gateway
115200 baud, mỗi dòng một JSON. Dòng không bắt đầu bằng { là log debug, Gateway bỏ qua.
```
A→G {"t":"data","seq":12,"soil":41.5,"temp":29.8,"hum":70.2,"light":55,
"dist_mm":84,"tank_ok":1,"pump":0,"fan":0,"link_b":1}
G→A {"t":"cmd","id":7,"cmd":"water","sec":5}
A→G {"t":"ack","id":7,"ok":true,"pump":1}
G→A {"t":"cmd","id":8,"cmd":"measure","n":15}
A→G {"t":"meas","id":8,"dist_mm":84.0,"soil":41.5}
G→A {"t":"cmd","id":9,"cmd":"readNow"}    (A trả ngay một dòng "data")
G→A {"t":"state","fault":1}
```

## 8.2 ESP-NOW
```
typedef struct __attribute__((packed)) {
uint8_t  type;       // 1 DATA, 2 CMD, 3 ACK
uint8_t  node_id;    // 1 = YoloUNO, 2 = Yolo:Bit
uint16_t seq;
float    soil;       // %
float    temp;       // do C
float    hum;        // %RH
float    light;      // %
float    dist_mm;    // sieu am -> mat nuoc
uint8_t  cmd;        // 0 none,1 water,2 stop,3 fan on,4 fan off
uint8_t  arg;        // so giay bom
uint8_t  pump_state, fan_state;
uint8_t  tank_ok;
uint8_t  fault;      // 0 OK,1 NO_FLOW,2 MISDIRECTED,3 EXTERNAL,
uint8_t  reserved[2];//   4 TANK_EMPTY,5 SENSOR_FAULT
} si_packet_t;         // 32 byte
static_assert(sizeof(si_packet_t) == 32, "size");
```
Bên gửi lệnh chờ ACK cùng seq trong 200 ms, gửi lại tối đa 3 lần, log mỗi lần gửi lại.
Bên nhận nhớ seq lệnh gần nhất: lệnh trùng thì chỉ trả ACK, không bơm lần hai.
Hai node nối cùng một router; khi thêm peer đặt channel = 0 (kênh hiện tại). Gọi WiFi.setSleep(false) và test ESP-NOW cùng lúc với webserver.
Ghi địa chỉ MAC của hai board vào file cấu hình.
Node B gửi DATA (trạng thái bơm, quạt) mỗi 5 giây. Quá 15 giây không nhận được thì Node A đặt link_b = 0 và Gateway báo SI-Actuator mất kết nối.
Hai board có thể chạy hai bản Arduino core khác nhau, và hàm callback nhận của ESP-NOW khác chữ ký giữa core 2.x và 3.x. Chỉ để struct chung trong lib/si_protocol, callback viết riêng.

## 8.3 MQTT và RPC
| Topic | Dùng để |
|---|---|
| v1/gateway/connect | Khai báo SI-Sensor, SI-Actuator lúc khởi động |
| v1/gateway/disconnect | Báo node mất kết nối |
| v1/gateway/telemetry | Số đo, trạng thái, kết quả chu kỳ (irrigation_result, delta_d_mm, delta_soil) |
| v1/gateway/attributes | Phiên bản firmware, chế độ tự động |
| v1/gateway/rpc | Subscribe để nhận lệnh; publish {"device":…,"id":…,"data":…} để trả lời |


| Method | Tham số | Device | Trả về |
|---|---|---|---|
| readNow | — | Sensor | Toàn bộ số đo mới, trong 2 giây |
| water | {"sec":5,"src":"user|rule"} | Actuator | Nhận hoặc lý do từ chối |
| stopPump | — | Actuator | Trạng thái bơm |
| setFan | {"state":true,"src":…} | Actuator | Trạng thái quạt |
| setMode | {"auto":true} | Actuator | Chế độ. Chế độ tay thì bỏ qua lệnh src=rule |
| clearFault | — | Actuator | Đã xóa khóa lỗi |
| getFwVersion | — | Sensor | Chuỗi phiên bản |



# 9. Phương án dự phòng
| Tình huống | Cách làm | Điểm CN | Lưu ý |
|---|---|---|---|
| Thầy không đồng ý Yolo:Bit | Một YoloUNO gộp cảm biến, chấp hành, web, serial, OTA; bỏ ESP-NOW | 10.5 | Có thể bị xem là chưa “nhiều thiết bị cùng hoạt động”; hỏi rõ thầy |
| Mượn thêm được YoloUNO | Chuyển firmware Node B sang YoloUNO | 12.0 | Chỉ đổi pins.h và cấu hình board |


Cả hai trường hợp vẫn vượt trần 8 điểm. Vì vậy tách firmware thành module (sensor, actuator, web, link, ota) ngay từ đầu.

# 10. Đo đạc và thử nghiệm (Chương 4)
| # | Chỉ số | Cách đo | Số lần | Mục tiêu |
|---|---|---|---|---|
| 1 | Trễ cảm biến → dashboard | So thời điểm Gateway nhận mẫu với thời điểm dashboard nhận | 30 | < 3 s |
| 2 | Trễ điều khiển (setFan) | Quay video 60 fps từ lúc bấm đến lúc relay đóng | 20 | < 2 s |
| 3 | Đáp ứng readNow | Từ lúc bấm đến lúc số mới hiện | 20 | < 2 s |
| 4 | Mất gói ESP-NOW | Chế độ test 10 gói/s, 500 gói tại 1, 5, 10, 20 m; đếm lần gửi đầu bị mất | 4 × 500 | < 2% ở 10 m |
| 5 | Nhiễu siêu âm | Mặt nước yên, tính σ | 100 | Ghi nhận |
| 6 | Lưu lượng bơm | Cốc chia vạch | 5 | Ghi nhận |
| 7 | Chẩn đoán lỗi | Precision, recall từng nhãn trên tập test; so luật với cây | ≥ 10/nhãn | > 90% |
| 8 | Thời gian chẩn đoán | Từ lúc bơm đến lúc có kết quả | cùng #7 | ≤ 90 s |
| 9 | Khóa bơm khi bồn cạn | Hạ nước dưới ngưỡng, gửi lệnh bơm | 10 | 10/10 từ chối |
| 10 | Thời gian OTA | Từ lúc assign đến UPDATED | 5 | Ghi nhận |
| 11 | Chạy liên tục | 8 giờ; đếm mất kết nối và tự phục hồi | 1 | Không can thiệp tay |
| 12 | Relay lúc khởi động Node B | Cấp nguồn lại và reset, quan sát relay bơm | 20 | 0 lần nhá |


Mỗi phép đo ghi trung bình, nhỏ nhất, lớn nhất vào docs/measurements.csv ngay khi đo. Kịch bản bắt buộc thử: mất Internet; ngắt nguồn Node B (Gateway báo offline); rút siêu âm (báo SENSOR_FAULT, không treo); làm ấm DHT20 quá 38 °C để kiểm tra notification.

# 11. Chia việc, lộ trình, nộp bài

## 11.1 Cấu trúc repo
```
smart-irrigation-iot/
firmware/   node_a_yolouno/  node_b_yolobit/  lib/si_protocol/
tools/do_chan/
gateway/    main.py node_link.py coreiot.py irrigation.py
diagnose.py events.py web.py config.example.yaml
ai/         collect.py train.py dataset/
coreiot/    dashboard.json rulechain.json
docs/       wiring.md measurements.csv anh-chup/
README.md
```

## 11.2 Chia việc (3 người)
|  | Phụ trách | Mã | Điểm |
|---|---|---|---|
| A | Firmware Node A (serial, ESP-NOW phía A, OTA); dashboard CoreIOT | T06, T11, T14 | 4.5 |
| B | Firmware Yolo:Bit (relay, bảo vệ, ESP-NOW phía B, LED, IR); webserver trên Node A; RuleChain, notification; web Flask | T07, T10, T12, T13 | 3.5 |
| C | Gateway API, RPC, chu kỳ tưới, chẩn đoán, nhật ký; hàm đo và lọc siêu âm, ẩm đất trên Node A | T08, T09, T15, N06 | 4.0 + 1 |


Chỉ có một YoloUNO nên A và B chia lịch dùng board; webserver để file riêng. Tuần đầu A hỗ trợ B làm ESP-NOW. Nhánh feat/node-a, feat/node-b, feat/gateway, gộp vào main bằng pull request; commit đều theo ngày. Nếu nhóm chỉ có 2 người, chia phần của B cho A và C.

## 11.3 Lộ trình 3 tuần
| Tuần | Việc |
|---|---|
| 1 (04–10/12) | Hỏi thầy. Thử ba rủi ro lớn nhất: nạp Arduino và tìm chân trên Yolo:Bit; ESP-NOW giữa hai board cùng lúc với Wi-Fi; OTA qua HTTP. Hiệu chuẩn, đo siêu âm và bơm. Tạo device, dashboard. Gateway API và RPC (dữ liệu giả chỉ để phát triển). Viết Chương 1–2 |
| 2 (11–17/12) | Hoàn chỉnh hai node; chu kỳ tưới đầu cuối; RuleChain, notification; webserver, web Flask; quay thử đoạn RPC |
| 3 (18–24/12) | Thu dữ liệu lỗi, train, test (khoảng 140 chu kỳ, dành 5 giờ); đo Chương 4; demo OTA; video; báo cáo |


Thông báo chỉ ghi nộp tuần 16: kiểm tra ngày giờ chính xác trên LMS và co lộ trình nếu cần. Nếu dư thời gian mới làm T04, T05 từ cùng bộ dữ liệu.

## 11.4 Trước khi nộp
Báo cáo PDF [Mã lớp]_[Mã nhóm]_BaoCaoIoT.pdf theo file mẫu, đủ 6 phần, ít nhất 5 tài liệu tham khảo.
Bảng tự đánh giá yếu tố công nghệ (nên ghi mốc thời gian video cho từng mã) và bảng phân công.
GitHub public hoặc cấp quyền cho thầy; README; lịch sử commit của cả nhóm; không có token, mật khẩu.
Video 5–10 phút quay từng tính năng đã đăng ký, có đoạn readNow và OTA trước, sau.
Export dashboard, RuleChain dạng JSON.
Ghi rõ phạm vi sử dụng công cụ AI trong báo cáo (bản đặc tả này có AI hỗ trợ soạn).

# Phụ lục A. Prompt dán cho Claude Code
Lưu bản .md của đặc tả này vào docs/ của repo trước.
```
Tôi làm BTL môn IoT (HCMUT, HK261). Đọc file đặc tả trong docs/
và dựng khung repo đúng theo đó.
- Làm theo thứ tự: gateway, node_b_yolobit, node_a_yolouno.
- Python: paho-mqtt 2.x (mqtt.CallbackAPIVersion.VERSION2).
- Firmware: PlatformIO, Arduino. Node A: board yolo_uno
(lấy từ nhanksd85/YoloUNO_PlatformIO). Node B: Yolo:Bit,
ESP32 đời đầu, môi trường riêng, chân khai báo trong pins.h.
- Code đơn giản kiểu sinh viên, bám ví dụ của môn, tên biến ngắn,
ít comment. Đầu mỗi file một dòng ghi file phục vụ mã T nào.
- Không commit token: config.example.yaml, secrets.example.h,
file thật cho vào .gitignore.
- Chân/cổng cắm, loại quạt, access token: hỏi tôi, không tự đoán.
```

# Phụ lục B. Tài liệu kỹ thuật để bắt đầu
ThingsBoard, OTA updates: https://thingsboard.io/docs/user-guide/ota-updates/
ThingsBoard, HTTP device API: https://thingsboard.io/docs/reference/http-api/getting-connected/
ThingsBoard, MQTT Gateway API (bản Edge): https://thingsboard.io/docs/edge/reference/gateway-mqtt-api/
Espressif, ESP-NOW (ESP32-S3): https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-reference/network/esp_now.html
OhStem, Yolo UNO: https://ohstem.vn/san-pham/yolo-uno/
OhStem, giới thiệu Yolo:Bit: https://ohstem.vn/hoc-lap-trinh-iot-voi-mach-yolobit/
Chương 1 cần thêm tài liệu về bài toán tưới tự động và phát hiện lỗi; nhóm tự tìm và đọc trước khi trích dẫn.
