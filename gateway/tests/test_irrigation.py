"""Kiem thu may trang thai chu ky tuoi voi Node A gia (khong can phan cung), thoi gian rut ngan."""
import threading
import time

from diagnose import DiagConfig, Diagnoser
from events import EventStore
from irrigation import Irrigation, IrrigationConfig


class FakeLink:
    """Bon 80 mm, dat 30 %. mode: none / no_flow / misdirected / external / tank_low / refuse."""

    def __init__(self, mode="none"):
        self.mode, self.d, self.m, self.states, self.cmds = mode, 80.0, 30.0, [], []
        if mode == "tank_low":
            self.d = 160.0

    def send(self, cmd, timeout=3.0, **p):
        self.cmds.append(cmd)
        if cmd == "measure":
            return {"t": "meas", "dist_mm": self.d, "soil": self.m, "dist_sd": 0.4, "n_ok": 15}
        if cmd == "water":
            if self.mode == "refuse":
                return {"t": "ack", "ok": False, "err": "tank_empty"}
            if self.mode in ("none", "misdirected"):
                self.d += 10
            if self.mode in ("none", "external"):
                self.m += 6
            return {"t": "ack", "ok": True, "pump": 1}
        if cmd == "stop":
            return {"t": "ack", "ok": True, "pump": 0}
        return {"t": "ack", "ok": True}

    def send_state(self, **kw):
        self.states.append(kw)


def make(tmp_path, mode="none", **cfg):
    link = FakeLink(mode)
    c = dict(time_scale=0.001, rest_s=0, n_samples=15)
    c.update(cfg)
    done = []
    ev = threading.Event()

    def on_result(r):
        done.append(r)
        ev.set()

    irr = Irrigation(link, Diagnoser(DiagConfig()), EventStore(str(tmp_path / "e.db")), IrrigationConfig(**c),
                     on_result=on_result)
    return irr, link, done, ev


def run_one(irr, ev, src="user"):
    ev.clear()
    r = irr.request(5, src)
    assert r["accepted"], r
    assert ev.wait(5)
    while irr.phase != "idle":
        time.sleep(0.005)


def test_ok_cycle(tmp_path):
    irr, link, done, ev = make(tmp_path)
    run_one(irr, ev)
    c = done[0]
    assert c["result"] == "OK" and c["by"] == "rule"
    assert c["dd"] == 10 and c["dm"] == 6
    assert link.cmds == ["measure", "water", "measure", "measure"]
    assert link.states[0] == {"busy": 1} and link.states[-1] == {"busy": 0, "fault": 0}


def test_four_labels(tmp_path):
    for mode, lab in [("no_flow", "NO_FLOW"), ("misdirected", "MISDIRECTED"), ("external", "EXTERNAL")]:
        d = tmp_path / mode
        d.mkdir()
        irr, _, done, ev = make(d, mode)
        run_one(irr, ev)
        assert done[0]["result"] == lab


def test_tank_empty_no_pump(tmp_path):
    irr, link, done, ev = make(tmp_path, "tank_low")
    run_one(irr, ev)
    assert done[0]["result"] == "TANK_EMPTY"
    assert "water" not in link.cmds


def test_node_b_refuses(tmp_path):
    irr, _, done, ev = make(tmp_path, "refuse")
    run_one(irr, ev)
    assert done[0]["result"] == "TANK_EMPTY"


def test_lock_after_two_faults_and_clear(tmp_path):
    irr, link, done, ev = make(tmp_path, "no_flow")
    run_one(irr, ev, "rule")
    assert not irr.locked
    run_one(irr, ev, "rule")
    assert irr.locked and link.states[-1]["fault"] == 1
    assert irr.request(5, "rule") == {"accepted": False, "reason": "fault_lock"}
    assert irr.request(5, "user")["accepted"]      # nguoi dung van tuoi tay duoc
    ev.wait(5)
    while irr.phase != "idle":
        time.sleep(0.005)
    irr.clear_fault()
    assert not irr.locked and link.states[-1] == {"fault": 0}


def test_rest_mode_busy(tmp_path):
    irr, _, done, ev = make(tmp_path, rest_s=300)
    run_one(irr, ev)
    r = irr.request(5, "user")
    assert r["accepted"] is False and r["reason"] == "rest"
    irr.cfg.collect_mode = True                    # che do thu du lieu bo thoi gian nghi
    assert irr.request(5, "user")["accepted"]
    assert irr.request(5, "user")["reason"] == "busy"
    ev.wait(5)
    irr.auto = False
    while irr.phase != "idle":
        time.sleep(0.005)
    assert irr.request(5, "rule")["reason"] == "manual_mode"
    irr.note_tank(False)
    assert irr.request(5, "user")["reason"] == "tank_empty"
    irr.note_tank(False, us_err=True)              # sieu am mat phan hoi: khong bao nham bon can
    assert irr.request(5, "user")["accepted"]
    irr.abort.set()


def test_manual_pump_inconclusive(tmp_path):
    irr, _, done, ev = make(tmp_path, soak_s=500)
    ev.clear()
    irr.request(5, "user")
    while irr.phase != "soak":
        time.sleep(0.001)
    irr.note_pump(True, "b")                       # ai do bom tay qua remote / web luc dang do
    assert ev.wait(5)
    assert done[0]["result"] == "INCONCLUSIVE"


def test_stop_aborts(tmp_path):
    irr, link, done, ev = make(tmp_path, soak_s=5000)
    ev.clear()
    irr.request(5, "user")
    while irr.phase != "soak":
        time.sleep(0.001)
    irr.stop()
    assert ev.wait(5)
    assert done[0]["result"] == "INCONCLUSIVE" and "stop" in link.cmds
