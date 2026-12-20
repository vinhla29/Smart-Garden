"""
Test chong chay kho khi dau hut bom cao hon day bon (bo mo phong Node A, so lieu gia lap, khong dung cho bao cao).
Dau hut o d = 140 mm, day bon 150 mm, D_MAX_MM cua firmware de mac dinh 150 (sau hon dau hut).
"""
import socket
import threading
import time

import pytest

from tank import intake_hit


def test_intake_hit_2_buoc_yeu():
    assert not intake_hit([60, 67, 74, 81, 88, 95])             # xa binh thuong
    assert not intake_hit([60, 67, 74, 81, 88, 89])             # moi 1 buoc yeu (co the la nhieu)
    assert intake_hit([60, 67, 74, 81, 82, 82.5])               # 2 buoc lien tiep gan nhu khong ha
    assert not intake_hit([60, 60.5, 61, 61, 61, 61])           # bom hong tu dau: khong phai dau hut


def pump_alone(d0, fast, dmax):
    from sim_node_a import SimNodeA
    s = SimNodeA(scale=0.05, d_in=140.0)
    s.fast_guard, s.fw_dmax, s.d = fast, dmax, d0
    s._pump_run(15)                                             # 1 lenh bom 15 s, bon gan can
    return s


def test_chay_kho_truoc_va_sau_khi_sua():
    cu = pump_alone(130, False, 150)          # firmware cu: Node B biet bon can tre (goi 10 s), D_MAX_MM sai
    sai = pump_alone(130, True, 150)          # do nhanh nhung nguong sau hon dau hut -> van chay kho
    moi = pump_alone(130, True, 135)          # do nhanh + nguong = dau hut - 5 mm
    print(f"chay kho: cu {cu.dry_s:.1f} s, nguong sai {sai.dry_s:.1f} s, moi {moi.dry_s:.1f} s")
    assert cu.dry_s > 5 and sai.dry_s > 5
    assert moi.dry_s == 0 and 135 < moi.d < 140                 # dung truoc dau hut, nuoc duoi dau hut con lai


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def rig(tmp_path_factory):
    from main import Gateway
    from sim_node_a import SimNodeA
    port = free_port()
    s = SimNodeA(period_s=0.5, scale=0.02, d_in=140.0)
    threading.Thread(target=s.serve, args=(port,), daemon=True).start()
    time.sleep(0.3)
    cfg = {"coreiot": {"host": "127.0.0.1", "port": 1, "gateway_token": "x",
                       "devices": {"sensor": "SI-Sensor", "actuator": "SI-Actuator"}},
           "node_a": {"port": f"socket://127.0.0.1:{port}"},
           "irrigation": {"time_scale": 0.02, "rest_s": 0},
           "diagnose": {"model_path": ""}, "tank": {"dose_max_ml": 1000},
           "data_dir": str(tmp_path_factory.mktemp("data"))}
    gw = Gateway(cfg, start_cloud=False)
    gw.start()
    end = time.time() + 10
    while time.time() < end and gw.irr.d_now is None:
        time.sleep(0.1)
    yield gw, s
    gw.stop()


def test_hieu_chuan_tu_tim_dau_hut(rig):
    gw, s = rig
    assert gw.tank.d_max == 150 and s.fw_dmax == 150
    assert gw.calib.start()["ok"]
    s.v += 600
    assert gw.calib.poured(600)["ok"]
    end = time.time() + 60
    while time.time() < end and gw.calib.status()["state"] == "drain":
        time.sleep(0.1)
    st = gw.calib.status()
    print(st["msg"], f"chay kho khi hieu chuan {s.dry_s:.1f} s")
    assert st["state"] == "done", st
    t = gw.tank
    assert 133 <= t.d_cut <= 137 and t.d_max == t.d_cut           # dau hut 140 - 5 mm
    assert s.dry_s < 8                                            # 2 buoc 3 s hut khi roi dung
    assert t.volume(t.d_max) == 0 and t.volume(139) == 0           # nuoc duoi muc can khong tinh
    for d in (80, 110, 130):                                      # 0 mL tai muc can moi
        want = s.v_of_d(d) - s.v_of_d(t.d_max)
        assert abs(t.volume(d) - want) < 0.04 * t.capacity(), (d, t.volume(d), want)
    end = time.time() + 3
    while time.time() < end and s.fw_dmax != t.d_max:
        time.sleep(0.05)
    assert s.fw_dmax == t.d_max and gw.diag.cfg.d_max_mm == t.d_max   # Node A va chan doan dung muc moi


def test_bom_dung_truoc_dau_hut(rig):
    gw, s = rig
    s.v += 1000
    s.m = 30.0
    s.d = 128.0                                                   # con ~7 mm nuoc tren muc can
    time.sleep(1.2)
    dry, v0 = s.dry_s, s.v
    big = gw.on_rpc("SI-Actuator", "planWater", {"ml": 900})
    assert big.get("error") == "khong_du_nuoc", big                # tuoi theo mL: tu choi truoc khi bom
    r = gw.on_rpc("SI-Actuator", "water", {"sec": 15})             # lenh theo giay: bom cho toi khi can
    assert r["accepted"], r
    end = time.time() + 20
    time.sleep(0.3)
    while time.time() < end and gw.irr.phase != "idle":
        time.sleep(0.05)
    print(f"dung o d = {s.d:.1f} mm, xa {v0 - s.v:.0f} mL, chay kho {s.dry_s - dry:.1f} s, ket qua {gw.irr.last['result']}")
    assert s.dry_s - dry == 0 and gw.tank.d_max < s.d < 140       # dung truoc dau hut
    assert gw.irr.last["result"] == "TANK_EMPTY" and gw.irr.faults == 0, gw.irr.last   # khong tinh la loi bom
    time.sleep(1.2)
    v1 = s.v
    gw.on_rpc("SI-Actuator", "water", {"sec": 5})
    time.sleep(1.0)
    assert s.v == v1 and s.dry_s - dry == 0                       # bon can: khong bom nua
