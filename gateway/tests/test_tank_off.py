"""Tat do bon / tuoi theo mL (tank: enabled: false): chi tuoi theo giay. So lieu gia lap (SimNodeA)."""
import threading
import time

import pytest

from test_intake import free_port


@pytest.fixture(scope="module")
def gw_off(tmp_path_factory):
    from main import Gateway
    from sim_node_a import SimNodeA
    port = free_port()
    s = SimNodeA(period_s=0.5, scale=0.02)
    threading.Thread(target=s.serve, args=(port,), daemon=True).start()
    time.sleep(0.3)
    cfg = {"coreiot": {"host": "127.0.0.1", "port": 1, "gateway_token": "x",
                       "devices": {"sensor": "SI-Sensor", "actuator": "SI-Actuator"}},
           "node_a": {"port": f"socket://127.0.0.1:{port}"},
           "irrigation": {"time_scale": 0.02, "rest_s": 0, "rule_sec": 3},
           "diagnose": {"model_path": "", "d_max_mm": 140}, "tank": {"enabled": False},
           "data_dir": str(tmp_path_factory.mktemp("data"))}
    gw = Gateway(cfg, start_cloud=False)
    gw.start()
    end = time.time() + 10
    while time.time() < end and s.fw_dmax != 140:
        time.sleep(0.1)
    yield gw, s
    gw.stop()


def test_tat_bon_chi_tuoi_theo_giay(gw_off):
    gw, s = gw_off
    assert s.fw_dmax == 140                                       # Gateway gui muc can cau hinh xuong Node A
    assert gw.on_rpc(gw.dev_a, "water", {"ml": 150})["reason"] == "tuoi_ml_tat"
    assert gw.snapshot()["tank_on"] is False and not gw.snapshot()["tank"]["ready"]
    r = gw.on_rpc(gw.dev_a, "water", {"sec": 9, "src": "rule"})
    assert r["accepted"] and r["sec"] == 3                        # lenh tu dong dung rule_sec
    end = time.time() + 20
    while time.time() < end and gw.irr.phase != "idle":
        time.sleep(0.1)
    assert gw.irr.phase == "idle" and gw.snapshot()["last"]["t_pump"] == 3
