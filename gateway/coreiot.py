"""
coreiot.py - MQTT Gateway API hai chieu voi CoreIOT (paho-mqtt 2.x). T08, T15 (phuong an A)

Mot ket noi MQTT duy nhat bang access token cua device SI-Gateway (co "Is gateway"):
  publish   v1/gateway/connect      {"device": "SI-Sensor", "type": "SI_Sensor"}   khai bao device con
  publish   v1/gateway/disconnect   {"device": "SI-Actuator"}                       node mat ket noi
  publish   v1/gateway/telemetry    {"SI-Sensor": [{"ts": ..., "values": {...}}]}
  publish   v1/gateway/attributes   {"SI-Actuator": {"auto_mode": true}}
  subscribe v1/gateway/rpc          {"device": "SI-Actuator", "data": {"id": 3, "method": "water", "params": {...}}}
  publish   v1/gateway/rpc          {"device": "SI-Actuator", "id": 3, "data": <ket qua>}   <- tra loi NGAY
RPC xu ly trong thread pool rieng de khong chan vong lap mang cua paho. Mat ket noi thi telemetry
duoc giu trong hang doi (toi da 1000 ban tin) va gui bu khi noi lai.
"""
from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor

import paho.mqtt.client as mqtt

log = logging.getLogger("coreiot")


class CoreIOTGateway:
    def __init__(self, host: str, port: int, token: str, child_devices: dict[str, str],
                 on_rpc=None, on_attributes=None, on_state=None):
        """child_devices: {tên device con: tên device profile} — CoreIOT tự tạo device con với profile này."""
        self.host, self.port, self.token = host, port, token
        self.children = dict(child_devices)
        self.on_rpc = on_rpc or (lambda device, method, params: {"error": "not implemented"})
        self.on_attributes = on_attributes or (lambda device, data: None)
        self.on_state = on_state or (lambda connected: None)
        self.connected = False
        self._offline = deque(maxlen=1000)
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="rpc")
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                  client_id=f"si-gateway-{uuid.uuid4().hex[:8]}", clean_session=True)
        self.client.username_pw_set(token)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.rpc_log = deque(maxlen=200)

    # -------------------------------------------------------------- vòng đời
    def start(self):
        log.info("Ket noi CoreIOT %s:%d ...", self.host, self.port)
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()

    def stop(self):
        try:
            for d in self.children:
                self._publish("v1/gateway/disconnect", {"device": d}, queue=False)
            self.client.loop_stop()
            self.client.disconnect()
        finally:
            self._pool.shutdown(wait=False)

    # --------------------------------------------------------------- publish
    def connect_device(self, device: str):
        self._publish("v1/gateway/connect", {"device": device, "type": self.children.get(device, "default")},
                      queue=False)

    def disconnect_device(self, device: str):
        self._publish("v1/gateway/disconnect", {"device": device}, queue=False)

    def publish_telemetry(self, device: str, values: dict, ts_ms: int | None = None):
        values = {k: v for k, v in values.items() if v is not None}
        if not values:
            return
        ts_ms = ts_ms or int(time.time() * 1000)
        self._publish("v1/gateway/telemetry", {device: [{"ts": ts_ms, "values": values}]})

    def publish_attributes(self, device: str, attrs: dict):
        attrs = {k: v for k, v in attrs.items() if v is not None}
        if attrs:
            self._publish("v1/gateway/attributes", {device: attrs})

    def _publish(self, topic, payload, queue=True):
        data = json.dumps(payload, separators=(",", ":"))
        with self._lock:
            if self.connected:
                self.client.publish(topic, data, qos=1)
                return True
            if queue:
                self._offline.append((topic, data))
        return False

    # ------------------------------------------------------------- callbacks
    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code != 0:
            log.error("CoreIOT tu choi ket noi: %s (kiem tra gateway_token)", reason_code)
            return
        log.info("Da ket noi CoreIOT")
        client.subscribe([("v1/gateway/rpc", 1), ("v1/gateway/attributes", 1)])
        with self._lock:
            self.connected = True
        for d in self.children:
            self.connect_device(d)
        # Gửi bù dữ liệu tích luỹ khi mất mạng
        with self._lock:
            n = len(self._offline)
            while self._offline:
                topic, data = self._offline.popleft()
                client.publish(topic, data, qos=1)
        if n:
            log.info("Da gui bu %d ban tin tich luy khi mat ket noi", n)
        self._notify_state(True)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        with self._lock:
            was = self.connected
            self.connected = False
        if was:
            log.warning("Mat ket noi CoreIOT (%s) — paho se tu ket noi lai", reason_code)
            self._notify_state(False)

    def _notify_state(self, c):
        try:
            self.on_state(c)
        except Exception:
            log.exception("on_state loi")

    def _on_message(self, client, userdata, msg):
        # Mọi ngoại lệ phải bị chặn ở đây: lỗi lọt ra callback sẽ làm chết luồng mạng của paho
        # (Gateway ngừng nhận RPC mà không báo gì).
        try:
            self._dispatch(msg)
        except Exception:
            log.exception("Loi xu ly ban tin tren %s", msg.topic)

    def _dispatch(self, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            log.warning("Payload khong phai JSON tren %s", msg.topic)
            return
        if not isinstance(payload, dict):
            return
        if msg.topic == "v1/gateway/rpc":
            data = payload.get("data")
            # Bỏ qua bản tin trả lời của chính mình (chỉ gặp với broker thử nghiệm; CoreIOT không gửi lại)
            # — bản trả lời có "data" là kết quả (bool/số/dict không có "method").
            if not isinstance(data, dict) or "method" not in data:
                return
            self._pool.submit(self._handle_rpc, payload.get("device"), data, time.time())
        elif msg.topic == "v1/gateway/attributes":
            device = payload.get("device")
            data = payload.get("data") or {k: v for k, v in payload.items() if k != "device"}
            try:
                self.on_attributes(device, data)
            except Exception:
                log.exception("Xu ly attribute loi")

    def _handle_rpc(self, device, data, t_recv):
        rid, method, params = data.get("id"), data.get("method"), data.get("params")
        log.info("RPC <- %s.%s(%s) id=%s", device, method, json.dumps(params), rid)
        try:
            result = self.on_rpc(device, method, params)
        except Exception as e:   # luôn trả lời để widget không chờ timeout
            log.exception("RPC loi")
            result = {"error": str(e)}
        ms = (time.time() - t_recv) * 1000
        self._publish("v1/gateway/rpc", {"device": device, "id": rid, "data": result}, queue=False)
        log.info("RPC -> %s id=%s ket qua=%s (%.0f ms)", device, rid, json.dumps(result), ms)
        self.rpc_log.append({"ts": t_recv, "device": device, "method": method, "params": params,
                             "result": result, "ms": round(ms, 1)})
