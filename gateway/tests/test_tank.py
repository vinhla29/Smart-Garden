"""
Test tank.py: bang the tich bon khong tuyen tinh, lam tron lieu tuoi, hoc luu luong, hieu chuan bang bom
(Gateway that + bo mo phong Node A co bon loe len tren). So lieu gia lap, khong dung cho bao cao.
"""
import socket
import threading
import time

import pytest

from tank import Tank, TankConfig, build_table, interp


def flared(d, d_max=150.0, a0=15000.0):
    """Bon loe: giong tools/sim_node_a.py. mL tren muc hut."""
    h = d_max - d
    return a0 * (h + h * h / 160) / 1000


def test_interp_keo_dai_hai_dau():
    pts = [[0, 0], [10, 100]]
    assert interp(pts, 5) == 50 and interp(pts, 20) == 200 and interp(pts, -10) == -100


def test_build_table_bon_khong_tuyen_tinh():
    # bom xa moi buoc dung 100 mL tren bon loe: muc nuoc giam it o tren (rong), nhieu o duoi (hep)
    d_a, ml = 80.0, 600.0
    v = flared(d_a) + ml
    ds = []
    while v > 0:
        lo, hi = 0.0, 150.0                      # tim d cho the tich v (chia doi)
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if flared(mid) > v else (lo, mid)
        ds.append(round(mid, 1))
        v -= 100
    pts, dv = build_table(d_a, ml, ds, 150.0)
    assert abs(dv - 100) < 2
    for d in (60, 80, 100, 130):
        assert abs(interp(pts, d) - flared(d)) < 0.02 * flared(60), d
    assert pts[-1] == [150.0, 0.0]


def test_build_table_loi_khi_muc_khong_ve():
    with pytest.raises(ValueError):
        build_table(80.0, 500, [50.0, 55.0, 60.0], 150.0)


def make_tank(tmp_path, q=20.0, t0=0.5):
    t = Tank(str(tmp_path / "tank.json"), TankConfig(), 150.0)
    t.pts = [[50.0, 1000.0], [150.0, 0.0]]       # bon tru: 10 mL / mm
    t.q, t.t0 = q, t0
    return t


def test_plan_lam_tron_len_va_chia_dot(tmp_path):
    t = make_tank(tmp_path)
    p = t.plan(100, 60.0)                         # 100/20 = 5 s + 0,5 s chet
    assert p["pulses"] == [5.5] and p["ml_plan"] == 100
    p = t.plan(101, 60.0)                         # 5,05 + 0,5 = 5,55 -> lam tron len 5,6 s
    assert p["pulses"] == [5.6] and p["ml_plan"] >= 101
    p = t.plan(400, 60.0)                         # 20 s > 15 s -> 2 dot 10,5 s
    assert p["pulses"] == [10.5, 10.5] and p["ml_plan"] == 400
    assert p["ml_have"] == 900 and p["d_expect"] == 100.0
    assert t.plan(450, 120.0)["error"] == "khong_du_nuoc"
    assert t.plan(600, 60.0)["error"] == "qua_lieu_toi_da"


def test_hoc_luu_luong_va_thoi_gian_chet(tmp_path):
    t = make_tank(tmp_path, q=30.0, t0=0.0)
    for T in (3, 5, 8, 12, 4, 10):               # that: Q = 25 mL/s, t0 = 0,8 s -> mat nuoc giam 2,5*(T-0,8) mm
        d0 = 60.0
        t.learn({"d0": d0, "d1": d0 + 2.5 * (T - 0.8), "pulses": [T], "m0": 30, "m1": 30 + 0.04 * 25 * (T - 0.8)})
    assert abs(t.q - 25) < 0.5 and abs(t.t0 - 0.8) < 0.1
    assert t.suggest(35.0) == 250                 # (45 - 35) / 0,04 % moi mL
    t2 = Tank(str(tmp_path / "tank.json"), TankConfig(), 150.0)   # doc lai tu file
    assert abs(t2.q - t.q) < 1e-9 and len(t2.soil_k) == 6


# ------------------------------------------------- Gateway that + Node A gia lap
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
    s = SimNodeA(period_s=0.5, scale=0.02)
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


def wait_idle(gw, t=20):
    end = time.time() + t
    time.sleep(0.2)
    while time.time() < end and gw.irr.phase != "idle":
        time.sleep(0.05)
    assert gw.irr.phase == "idle"


def test_chua_hieu_chuan_tu_choi_tuoi_theo_ml(rig):
    gw, _ = rig
    r = gw.on_rpc("SI-Actuator", "water", {"ml": 100})
    assert r["accepted"] is False and r["reason"] == "chua_hieu_chuan"


def test_hieu_chuan_bang_bom_roi_tuoi_theo_ml(rig):
    gw, s = rig
    r = gw.calib.start()
    assert r["ok"], r
    assert gw.on_rpc("SI-Actuator", "water", {"sec": 3})["reason"] == "busy"   # dang hieu chuan
    s.v += 600                                    # "nguoi dung" do 600 mL vao bon
    assert gw.calib.poured(600)["ok"]
    end = time.time() + 60
    while time.time() < end and gw.calib.status()["state"] == "drain":
        time.sleep(0.1)
    st = gw.calib.status()
    assert st["state"] == "done", st
    assert gw.irr.phase == "idle"
    t = gw.tank
    print(st["msg"], t.pts[0])
    for d in (t.pts[0][0], 70, 100, 130):         # bang hoc duoc khop hinh bon that (trong vung da do)
        assert abs(t.volume(d) - s.v_of_d(d)) < 0.04 * t.capacity(), (d, t.volume(d), s.v_of_d(d))

    s.v += 1500                                   # xa xong bon gan can: "nguoi dung" do nuoc lai
    s.m = 30.0                                    # nuoc xa ra xo, khong vao chau (bo gia lap cong vao dat)
    time.sleep(1.2)                               # cho ban tin data moi
    plan = gw.on_rpc("SI-Actuator", "planWater", {"ml": 150})
    assert plan.get("ml_plan", 0) >= 150 and len(plan["pulses"]) == 1, plan
    v0 = s.v
    r = gw.on_rpc("SI-Actuator", "water", {"ml": 150})
    assert r["accepted"] and r["ml"] >= 150, r
    wait_idle(gw)
    c = gw.irr.last
    assert c["result"] == "OK" and c["ml_plan"] >= 150, c
    # nhieu sieu am gia lap 0,5 mm (trung vi 15 mau ~0,15 mm) x ~29 mL/mm -> sai so moi lan ~ +-20 mL
    assert abs((v0 - s.v) - c["ml_real"]) < 25, (v0 - s.v, c["ml_real"])
    assert gw.store.cycles(1)[0]["ml_real"] == c["ml_real"]


def test_lieu_nho_khong_ket_luan_nham(rig):
    gw, s = rig
    s.mode = "no_flow"                            # bom hong, lieu 40 mL chi lam mat nuoc ha ~1,4 mm < 4,5 mm
    time.sleep(0.6)
    plan = gw.on_rpc("SI-Actuator", "planWater", {"ml": 40})
    assert plan["dd_expect"] < 4.5 and plan["ml_min_diag"] > 40, plan
    assert gw.on_rpc("SI-Actuator", "water", {"ml": 40})["accepted"]
    wait_idle(gw)
    assert gw.irr.last["result"] == "INCONCLUSIVE" and gw.irr.last["by"] == "tank", gw.irr.last
    s.mode = "none"


def test_lieu_lon_chia_nhieu_dot(rig):
    gw, s = rig
    time.sleep(0.6)
    r = gw.on_rpc("SI-Actuator", "water", {"ml": round(gw.tank.q * 20)})   # can ~20 s bom > 15 s
    assert r["accepted"] and len(r["pulses"]) == 2, r
    wait_idle(gw)
    assert gw.irr.last["result"] == "OK" and gw.irr.last["n_pulse"] == 2


def test_nuoc_ra_it_bao_low_flow(rig):
    gw, s = rig
    s.v += 800                                    # do them nuoc
    s.m = 30.0
    s.mode = "low_flow"                           # ong bi bop: nuoc ra 30 %
    time.sleep(1.2)
    r = gw.on_rpc("SI-Actuator", "water", {"ml": 400})
    assert r["accepted"], r
    wait_idle(gw)
    assert gw.irr.last["result"] == "LOW_FLOW", gw.irr.last
    s.mode = "none"
    gw.irr.clear_fault()


def test_cyl_table_bon_tru():
    from tank import cyl_table, interp
    # do 250 mL: 115.9 -> 48.4 mm (3.70 mL/mm); cac buoc xa khong deu, buoc cuoi khong ha
    pts, dv = cyl_table(115.9, 250, [48.4, 77.7, 101.7, 105.3, 112.3, 133.4, 144.1, 144.1], 139.0)
    area = 250 / (115.9 - 48.4)
    assert len(pts) == 2 and pts[-1] == [139.0, 0.0]
    assert abs(interp(sorted(pts), 100.0) - area * 39.0) < 0.5   # tuyen tinh: bon tru
    assert abs(dv - area * (144.1 - 48.4) / 6) < 0.1               # trung binh 6 buoc co ha
