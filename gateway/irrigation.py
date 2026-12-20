"""
irrigation.py - may trang thai chu ky tuoi, chay o luong rieng (dac ta 6.1). T09, T15

  kiem tra -> do truoc (d0, m0: trung vi 15 mau) -> bom T_pump -> cho 5 s -> do d1
           -> cho ngam T_soak = 60 s -> do m1 -> phan loai -> ghi nhat ky, day ket qua len CoreIOT
RPC water duoc tra loi NGAY (nhan / tu choi kem ly do); ket qua gui sau bang telemetry.
Hai lan loi lien tiep -> khoa tuoi tu dong (src = rule) cho den khi nguoi dung bam "Xoa loi".
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, fields

from diagnose import FAULT_CODE, FAULTS

log = logging.getLogger("irrigation")


@dataclass
class IrrigationConfig:
    t_pump: int = 5           # giay
    settle_s: float = 5.0     # cho mat nuoc yen
    soak_s: float = 60.0      # cho nuoc ngam
    rest_s: float = 300.0     # thoi gian nghi giua 2 chu ky
    n_samples: int = 15
    max_faults: int = 2
    collect_mode: bool = False   # thu du lieu: bo thoi gian nghi
    time_scale: float = 1.0      # chi dung trong test (< 1 de chay nhanh)
    session: str = ""            # ten buoi thu du lieu (tach tap train / test)

    @classmethod
    def from_dict(cls, d):
        d = d or {}
        return cls(**{f.name: type(f.default)(d[f.name]) for f in fields(cls) if f.name in d})


class Irrigation:
    def __init__(self, link, diag, store, cfg: IrrigationConfig, on_result=None, on_phase=None):
        self.link, self.diag, self.store, self.cfg = link, diag, store, cfg
        self.on_result = on_result or (lambda c: None)
        self.on_phase = on_phase or (lambda p: None)
        self.lock = threading.Lock()
        self.abort = threading.Event()
        self.phase = "idle"
        self.cycle = None
        self.last = None              # ket qua chu ky gan nhat
        self.last_end = 0.0
        self.faults = 0
        self.locked = False
        self.lock_code = 0
        self.auto = True
        self.tank_ok = True
        self.us_err = False           # sieu am mat phan hoi: tank_ok = 0 nhung KHONG phai bon can
        self.label = ""               # nhan that khi thu du lieu (OK/NO_FLOW/...)
        self._manual = False

    # ---------------------------------------------------------------- lenh
    def request(self, sec=None, src="user"):
        """Kiem tra va bat dau chu ky. Tra ve ngay {"accepted": bool, "reason": ...}."""
        sec = int(sec or self.cfg.t_pump)
        with self.lock:
            if src == "rule" and not self.auto:
                return {"accepted": False, "reason": "manual_mode"}
            if src == "rule" and self.locked:
                return {"accepted": False, "reason": "fault_lock"}
            if self.phase != "idle":
                return {"accepted": False, "reason": "busy", "phase": self.phase}
            left = self.cfg.rest_s - (time.time() - self.last_end)
            if self.last_end and left > 0 and not self.cfg.collect_mode:
                return {"accepted": False, "reason": "rest", "rest_left_s": round(left)}
            if not self.tank_ok and not self.us_err:   # loi sieu am: de chu ky do va bao SENSOR_FAULT
                return {"accepted": False, "reason": "tank_empty"}
            if not 1 <= sec <= 15:
                return {"accepted": False, "reason": "sec_1_15"}
            self.phase = "starting"
            self.abort.clear()
            self._manual = False
            self.cycle = {"ts_start": time.time(), "src": src, "t_pump": sec, "label": self.label,
                          "session": self.cfg.session}
        threading.Thread(target=self._run, args=(sec,), daemon=True, name="cycle").start()
        return {"accepted": True, "sec": sec}

    def stop(self):
        if self.phase != "idle":
            self.abort.set()
        return self.link.send("stop")

    def clear_fault(self):
        with self.lock:
            self.faults, self.locked, self.lock_code = 0, False, 0
        self.link.send_state(fault=0)
        self.store.add_event("clear_fault", "Nguoi dung xoa khoa loi", device="SI-Actuator")

    def note_tank(self, ok, us_err=False):
        self.tank_ok = bool(ok)
        self.us_err = bool(us_err)

    def note_pump(self, on, src):
        """Bom bat ma khong phai do chu ky nay -> co bom tay trong luc do."""
        if on and self.phase not in ("idle", "starting", "pump"):
            self._manual = True

    def note_manual(self):
        if self.phase != "idle":
            self._manual = True

    # -------------------------------------------------------------- chu ky
    def _set_phase(self, p):
        self.phase = p
        try:
            self.on_phase(p)
        except Exception:
            log.exception("on_phase loi")

    def _wait(self, s):
        if self.abort.wait(s * self.cfg.time_scale):
            raise InterruptedError("dung bom giua chu ky")

    def _measure(self):
        tmo = 3.0 + self.cfg.n_samples * 0.15
        return self.link.send("measure", timeout=tmo, n=self.cfg.n_samples)

    def _run(self, sec):
        c = self.cycle
        self.link.send_state(busy=1)
        try:
            self._set_phase("measure0")
            m = self._measure()
            c.update(d0=m.get("dist_mm"), m0=m.get("soil"), d_sd=m.get("dist_sd"))
            pre = self.diag.pre_check(m)
            if pre:
                return self._finish(c, pre[0], "guard", pre[1])
            self._set_phase("pump")
            ack = self.link.send("water", timeout=3.0, sec=sec)
            if not ack.get("ok"):
                err = ack.get("err", "no_ack_b")
                lab = "TANK_EMPTY" if err == "tank_empty" else "INCONCLUSIVE"
                return self._finish(c, lab, "guard", f"Node B tu choi bom: {err}")
            c["t0"] = time.time()
            self._wait(sec)
            self._set_phase("settle")
            self._wait(self.cfg.settle_s)
            self._set_phase("measure1")
            m1 = self._measure()
            c.update(d1=m1.get("dist_mm"), d_sd=max(c.get("d_sd") or 0, m1.get("dist_sd") or 0))
            self._set_phase("soak")
            self._wait(self.cfg.soak_s)
            self._set_phase("measure2")
            m2 = self._measure()
            c["m1"] = m2.get("soil")
            c["manual"] = self._manual
            lab, by, why = self.diag.classify(c)
            return self._finish(c, lab, by, why)
        except InterruptedError as e:
            return self._finish(c, "INCONCLUSIVE", "guard", str(e))
        except (TimeoutError, ConnectionError) as e:
            return self._finish(c, "INCONCLUSIVE", "guard", f"loi lien lac Node A: {e}")
        except Exception as e:   # khong de luong chet ma phase ket o trang thai ban
            log.exception("Chu ky loi")
            return self._finish(c, "INCONCLUSIVE", "guard", f"loi: {e}")

    def _finish(self, c, label, by, reason):
        now = time.time()
        d0, d1, m0, m1 = c.get("d0"), c.get("d1"), c.get("m0"), c.get("m1")
        c.update(result=label, by=by, reason=reason, ts_end=now,
                 dd=None if d0 is None or d1 is None else round(d1 - d0, 2),
                 dm=None if m0 is None or m1 is None else round(m1 - m0, 2),
                 cycle_s=round((now - c.get("t0", c["ts_start"])) / max(self.cfg.time_scale, 1e-9), 1))
        with self.lock:
            if label in FAULTS or label == "SENSOR_FAULT":
                self.faults += 1
            elif label == "OK":
                self.faults = 0
            if self.faults >= self.cfg.max_faults and not self.locked:
                self.locked = True
                self.lock_code = FAULT_CODE.get(label, 0)
            c["locked"] = self.locked
            c["id"] = self.store.add_cycle(c)
            self.last = dict(c)
            self.last_end = now
            self.phase = "idle"
        log.info("Chu ky #%s: %s (%s) %s", c["id"], label, by, reason)
        self.link.send_state(busy=0, fault=self.lock_code if self.locked else 0)
        try:
            self.on_phase("idle")
            self.on_result(dict(c))
        except Exception:
            log.exception("on_result loi")
        return label
