"""
Test tich hop end-to-end KHONG can phan cung / Internet (chi kiem tra code truoc khi len lab):
  broker MQTT local (amqtt, dong vai CoreIOT) <-> Gateway <-> bo mo phong Node A (TCP)
Kiem tra: khai bao SI-Sensor/SI-Actuator, telemetry dung Gateway API, RPC readNow < 2 s, water tra loi ngay
roi ket qua chu ky gui sau bang telemetry, setFan, mat Node B -> disconnect SI-Actuator, web va /events.
So do that cho Chuong 4 phai lay tren CoreIOT that voi phan cung that.
"""
import asyncio
import json
import os
import socket
import sys
import threading
import time

import paho.mqtt.client as mqtt
import pytest

HERE = os.path.dirname(__file__)



amqtt_broker = pytest.importorskip("amqtt.broker")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def broker():
    port = free_port()
    loop = asyncio.new_event_loop()
    cfg = {"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{port}"}},
           "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}}}
    b = amqtt_broker.Broker(cfg, loop=loop)
    ready = threading.Event()

    def run():
        asyncio.set_event_loop(loop)
        loop.run_until_complete(b.start())
        ready.set()
        loop.run_forever()

    threading.Thread(target=run, daemon=True).start()
    assert ready.wait(10)
    yield port
    asyncio.run_coroutine_threadsafe(b.shutdown(), loop).result(10)
    loop.call_soon_threadsafe(loop.stop)



@pytest.fixture(scope="module")
def sim():
    from sim_node_a import SimNodeA
    port = free_port()
    s = SimNodeA(period_s=1.0, scale=0.02)
    threading.Thread(target=s.serve, args=(port,), daemon=True).start()
    time.sleep(0.3)
    return s, port


@pytest.fixture(scope="module")
def gateway(broker, sim, cloud, tmp_path_factory):
    from main import Gateway
    _, sim_port = sim
    cfg = {"coreiot": {"host": "127.0.0.1", "port": broker, "gateway_token": "test",
                       "devices": {"sensor": "SI-Sensor", "actuator": "SI-Actuator"}},
           "node_a": {"port": f"socket://127.0.0.1:{sim_port}", "cmd_timeout_s": 3, "readnow_timeout_s": 2},
           "irrigation": {"time_scale": 0.02, "rest_s": 0},
           "diagnose": {"model_path": ""},
           "data_dir": str(tmp_path_factory.mktemp("data"))}
    gw = Gateway(cfg)
    gw.start()
    end = time.time() + 10
    while time.time() < end and not (gw.cloud.connected and gw.link.connected):
        time.sleep(0.1)
    assert gw.cloud.connected and gw.link.connected
    time.sleep(1.5)
    yield gw
    gw.stop()


@pytest.fixture(scope="module")
def cloud(broker):
    """Client đóng vai server CoreIOT: gửi RPC xuống gateway, nhận telemetry/trả lời."""
    msgs, lock = [], threading.Lock()
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="fake-coreiot")

    def on_msg(cl, u, m):
        with lock:
            msgs.append((time.time(), m.topic, json.loads(m.payload)))

    c.on_message = on_msg
    c.connect("127.0.0.1", broker)
    c.subscribe("v1/gateway/#", qos=1)
    c.loop_start()
    time.sleep(0.3)
    yield c, msgs, lock
    c.loop_stop()
    c.disconnect()


def wait_for(msgs, lock, pred, timeout=5.0, since=0.0):
    end = time.time() + timeout
    while time.time() < end:
        with lock:
            for m in msgs:
                if m[0] >= since and pred(m):
                    return m
        time.sleep(0.02)
    return None


def rpc(cloud, device, method, params, rid, timeout=5.0):
    c, msgs, lock = cloud
    t0 = time.time()
    c.publish("v1/gateway/rpc", json.dumps({"device": device, "data": {"id": rid, "method": method, "params": params}}))
    # Bản tin yêu cầu có id nằm trong "data"; bản trả lời của Gateway có "id" ở cấp ngoài cùng
    m = wait_for(msgs, lock, lambda m: m[1] == "v1/gateway/rpc" and m[2].get("id") == rid
                 and m[2].get("device") == device, timeout, since=t0)
    assert m is not None, f"Khong co tra loi RPC {method}"
    return m[2]["data"], (m[0] - t0) * 1000




def test_device_con_va_telemetry(gateway, cloud):
    _, msgs, lock = cloud
    con = wait_for(msgs, lock, lambda m: m[1] == "v1/gateway/connect" and m[2]["device"] == "SI-Sensor")
    assert con and con[2]["type"] == "SI_Sensor"
    tel = wait_for(msgs, lock, lambda m: m[1] == "v1/gateway/telemetry" and "SI-Sensor" in m[2])
    v = tel[2]["SI-Sensor"][0]["values"]
    assert {"soil", "temp", "hum", "light", "dist_mm", "tank_ok"} <= set(v)
    assert isinstance(tel[2]["SI-Sensor"][0]["ts"], int)
    act = wait_for(msgs, lock, lambda m: m[1] == "v1/gateway/telemetry" and "SI-Actuator" in m[2]
                   and "pump" in m[2]["SI-Actuator"][0]["values"])
    assert act[2]["SI-Actuator"][0]["values"]["link_b"] == 1


def test_readnow_duoi_2s(gateway, cloud):
    data, ms = rpc(cloud, "SI-Sensor", "readNow", {}, 201)
    assert data["soil"] is not None and data["dist_mm"] is not None, data
    assert ms < 2000, ms
    data, _ = rpc(cloud, "SI-Sensor", "getFwVersion", {}, 202)
    assert data == "SI-Sensor sim"


def test_water_tra_loi_ngay_ket_qua_gui_sau(gateway, cloud, sim):
    _, msgs, lock = cloud
    t0 = time.time()
    data, ms = rpc(cloud, "SI-Actuator", "water", {"sec": 5, "src": "rule"}, 301)
    assert data == {"accepted": True, "sec": 5} and ms < 1000, (data, ms)
    data, _ = rpc(cloud, "SI-Actuator", "water", {"sec": 5, "src": "user"}, 302)
    assert data["accepted"] is False and data["reason"] == "busy"
    res = wait_for(msgs, lock, lambda m: m[1] == "v1/gateway/telemetry" and "SI-Actuator" in m[2]
                   and "irrigation_result" in m[2]["SI-Actuator"][0]["values"], timeout=15, since=t0)
    assert res, "khong co ket qua chu ky"
    v = res[2]["SI-Actuator"][0]["values"]
    assert v["irrigation_result"] == "OK" and v["delta_d_mm"] > 3 and v["delta_soil"] > 2, v
    assert gateway.store.cycles()[0]["result"] == "OK"


def test_no_flow_va_khoa_loi(gateway, cloud, sim):
    s, _ = sim
    s.mode = "no_flow"
    for rid in (401, 402):
        t0 = time.time()
        data, _ = rpc(cloud, "SI-Actuator", "water", {"sec": 5, "src": "rule"}, rid)
        assert data["accepted"], data
        end = time.time() + 15
        while time.time() < end and (gateway.irr.phase != "idle" or not gateway.irr.last
                                     or gateway.irr.last["ts_start"] < t0):
            time.sleep(0.05)
        assert gateway.irr.last["result"] == "NO_FLOW"
    assert gateway.irr.locked
    data, _ = rpc(cloud, "SI-Actuator", "water", {"sec": 5, "src": "rule"}, 403)
    assert data == {"accepted": False, "reason": "fault_lock"}
    assert any(e["kind"] == "fault_lock" for e in gateway.store.events(level="fault"))
    data, _ = rpc(cloud, "SI-Actuator", "clearFault", None, 404)
    assert data == {"fault_lock": False} and not gateway.irr.locked
    s.mode = "none"


def test_fan_mode(gateway, cloud, sim):
    data, ms = rpc(cloud, "SI-Actuator", "setStateFan", True, 501)
    assert data is True and sim[0].fan == 1 and ms < 2000
    assert rpc(cloud, "SI-Actuator", "getStateFan", None, 502)[0] is True
    assert rpc(cloud, "SI-Actuator", "setMode", {"auto": False}, 503)[0] == {"auto": False}
    data, _ = rpc(cloud, "SI-Actuator", "setFan", {"state": False, "src": "rule"}, 504)
    assert data == {"accepted": False, "reason": "manual_mode"} and sim[0].fan == 1
    assert rpc(cloud, "SI-Actuator", "setStateMode", True, 505)[0] is True
    assert rpc(cloud, "SI-Actuator", "khongCo", None, 506)[0]["error"].startswith("unknown")


def test_mat_node_b_bao_disconnect(gateway, cloud, sim):
    _, msgs, lock = cloud
    t0 = time.time()
    sim[0].handle({"cmd": "simFault", "id": 0, "mode": "none", "link_b": 0})
    m = wait_for(msgs, lock, lambda m: m[1] == "v1/gateway/disconnect" and m[2]["device"] == "SI-Actuator",
                 timeout=5, since=t0)
    assert m
    sim[0].handle({"cmd": "simFault", "id": 0, "mode": "none", "link_b": 1})
    assert wait_for(msgs, lock, lambda m: m[1] == "v1/gateway/connect" and m[2]["device"] == "SI-Actuator",
                    timeout=5, since=t0)


def test_web_va_nhat_ky(gateway, sim):
    from web import create_app
    c = create_app(gateway).test_client()
    assert "Tưới cây".encode() in c.get("/").data
    assert "Nhật ký".encode() in c.get("/events").data
    s = c.get("/api/status").get_json()
    assert s["node_a"]["link"] and s["data"]["soil"] is not None
    assert c.post("/api/readnow").get_json()["result"]["dist_mm"] is not None
    assert c.post("/api/collect", json={"label": "NO_FLOW", "session": "b1", "collect": True}).status_code == 200
    assert gateway.irr.label == "NO_FLOW" and gateway.irr.cfg.collect_mode
    assert c.post("/api/collect", json={"label": "xx"}).status_code == 400
    ev = c.get("/api/events?level=fault").get_json()
    assert all(e["level"] == "fault" for e in ev) and ev
    r = c.get("/export/cycles.csv")
    assert r.status_code == 200 and b"result" in r.data and b"NO_FLOW" in r.data
    cid = gateway.store.cycles()[0]["id"]
    assert c.post(f"/api/cycles/{cid}/label", json={"label": "OK"}).status_code == 200
