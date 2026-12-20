"""
irrigation.py - may trang thai chu ky tuoi, chay o luong rieng (dac ta 6.1). T09, T15

  kiem tra -> do truoc (d0, m0: trung vi 15 mau) -> bom T_pump -> cho 5 s -> do d1
           -> cho ngam T_soak = 60 s -> do m1 -> phan loai -> ghi nhat ky, day ket qua len CoreIOT
RPC water duoc tra loi NGAY (nhan / tu choi kem ly do); ket qua gui sau bang telemetry.
Tuoi theo mL (tank.py): lieu doi ra cac dot bom <= 15 s (lam tron len 0,1 s). Bon da hieu chuan thi so nuoc ra that
voi du kien: ra < 50 % -> LOW_FLOW (nghet ong / bom yeu). Lenh tu RuleChain (src = rule) dung lieu de xuat neu co.
Hai lan loi lien tiep -> khoa tuoi tu dong (src = rule) cho den khi nguoi dung bam "Xoa loi".
"""
from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass, fields

from diagnose import FAULT_CODE, FAULTS

FAULT_LABELS = FAULTS + ("SENSOR_FAULT", "LOW_FLOW")

log = logging.getLogger("irrigation")


@dataclass
class IrrigationConfig:
    t_pump: int = 5           # giay
    settle_s: float = 5.0     # cho mat nuoc yen
    soak_s: float = 60.0      # cho nuoc ngam
    rest_s: float = 300.0     # thoi gian nghi giua 2 chu ky
    n_samples: int = 15
    max_faults: int = 2
    pulse_gap_s: float = 2.0     # nghi giua 2 dot bom khi lieu can hon 15 s
    collect_mode: bool = False   # thu du lieu: bo thoi gian nghi
    time_scale: float = 1.0      # chi dung trong test (< 1 de chay nhanh)
    session: str = ""            # ten buoi thu du lieu (tach tap train / test)
    rule_sec: float = 0.0        # > 0: lenh tu dong (src=rule) bom so giay nay thay cho so giay RuleChain gui

    @classmethod
    def from_dict(cls, d):
        d = d or {}
        return cls(**{f.name: type(f.default)(d[f.name]) for f in fields(cls) if f.name in d})


class Irrigation:
    def __init__(self, link, diag, store, cfg: IrrigationConfig, on_result=None, on_phase=None, tank=None):
        self.link, self.diag, self.store, self.cfg, self.tank = link, diag, store, cfg, tank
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
        self.d_now = self.soil_now = None   # ban tin data moi nhat (lap ke hoach tuoi theo mL)
        self._manual = False

    # ---------------------------------------------------------------- lenh
    def request(self, sec=None, src="user", ml=None):
        """Kiem tra va bat dau chu ky. Tra ve ngay {"accepted": bool, "reason": ...}.
        sec: so giay bom (0,1..15). ml: luong nuoc (can bon da hieu chuan), uu tien hon sec."""
        plan = None
        if ml is None and src == "rule" and self.tank is not None:
            ml = self.tank.suggest(self.soil_now, self.diag.cfg.m_sat)   # None khi chua hoc du
        if ml is not None:
            plan = self.tank.plan(ml, self.d_now) if self.tank is not None else {"error": "chua_hieu_chuan"}
            if "error" in plan:
                return dict(plan, accepted=False, reason=plan.pop("error"))
            pulses = plan["pulses"]
        else:
            if src == "rule" and self.cfg.rule_sec > 0:
                sec = self.cfg.rule_sec
            sec = float(sec or self.cfg.t_pump)
            if not 0.1 <= sec <= 15:
                return {"accepted": False, "reason": "sec_1_15"}
            sec = int(sec) if sec == int(sec) else round(sec, 1)
            pulses = [sec]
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
            self.phase = "starting"
            self.abort.clear()
            self._manual = False
            self.cycle = {"ts_start": time.time(), "src": src, "t_pump": round(sum(pulses), 1), "pulses": pulses,
                          "n_pulse": len(pulses), "label": self.label, "session": self.cfg.session}
            if plan:
                self.cycle.update(ml_req=plan["ml_req"], ml_plan=plan["ml_plan"])
        threading.Thread(target=self._run, args=(pulses,), daemon=True, name="cycle").start()
        if plan:
            return {"accepted": True, "ml": plan["ml_plan"], "sec": plan["t_total"], "pulses": pulses}
        return {"accepted": True, "sec": pulses[0]}

    def stop(self):
        if self.phase != "idle":
            self.abort.set()
        return self.link.send("stop")

    def clear_fault(self):
        with self.lock:
            self.faults, self.locked, self.lock_code = 0, False, 0
        self.link.send_state(fault=0)
        self.store.add_event("clear_fault", "Nguoi dung xoa khoa loi", device="SI-Actuator")

    def note_tank(self, ok, us_err=False, d=None, soil=None):
        self.tank_ok = bool(ok)
        self.us_err = bool(us_err)
        self.d_now, self.soil_now = d, soil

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

    def _run(self, pulses):
        c = self.cycle
        self.link.send_state(busy=1)
        try:
            self._set_phase("measure0")
            m = self._measure()
            c.update(d0=m.get("dist_mm"), m0=m.get("soil"), d_sd=m.get("dist_sd"))
            pre = self.diag.pre_check(m)
            if pre:
                return self._finish(c, pre[0], "guard", pre[1])
            if self.tank is not None and self.tank.ready:
                if c.get("ml_plan") and c["ml_plan"] > (self.tank.volume(c["d0"]) or 0):
                    return self._finish(c, "TANK_EMPTY", "guard", f"khong du {c['ml_plan']:.0f} mL trong bon")
                c.setdefault("ml_plan", self.tank.expected(pulses))
            self._set_phase("pump")
            for i, t in enumerate(pulses):
                # sec cho firmware cu, ds (0,1 s) cho firmware moi
                ack = self.link.send("water", timeout=3.0, sec=math.ceil(t), ds=int(round(t * 10)))
                if not ack.get("ok"):
                    err = ack.get("err", "no_ack_b")
                    lab = "TANK_EMPTY" if err == "tank_empty" and i == 0 else "INCONCLUSIVE"
                    return self._finish(c, lab, "guard", f"Node B tu choi dot bom {i + 1}: {err}")
                if i == 0:
                    c["t0"] = time.time()
                self._wait(t + (self.cfg.pulse_gap_s if i < len(pulses) - 1 else 0))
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
            if self.tank is not None and self.tank.pts:
                c["ml_real"] = self.tank.delivered(c["d0"], c["d1"])
                exp = c.get("ml_plan")
                v0 = self.tank.volume(c["d0"])
                if exp and v0 is not None and lab in ("NO_FLOW", "EXTERNAL"):
                    dd_exp = self.tank.level(max(0.0, v0 - exp)) - c["d0"]
                    if dd_exp < 1.5 * self.diag.cfg.dd_min:   # "muc khong ha" khong tin duoc
                        lab, by, why = "INCONCLUSIVE", "tank", (f"lieu {exp:.0f} mL chi lam mat nuoc ha ~{dd_exp:.1f} mm "
                                                                f"< 1,5 x nguong {self.diag.cfg.dd_min} mm: tang lieu")
                if lab == "OK" and exp and c["ml_real"] is not None and c["ml_real"] < self.tank.cfg.low_ratio * exp:
                    lab, by, why = "LOW_FLOW", "tank", (f"nuoc ra {c['ml_real']:.0f} mL < "
                                                        f"{self.tank.cfg.low_ratio:.0%} du kien {exp:.0f} mL")
            d1, dmax = c.get("d1"), self.diag.cfg.d_max_mm
            if lab in ("OK", "LOW_FLOW") and d1 is not None and d1 > dmax:   # het nuoc giua chung: Node B tu tat
                lab, by, why = "TANK_EMPTY", "guard", f"bon can giua chung, Node B tat bom: d1 = {d1:.0f} > {dmax:.0f} mm"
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
            if label in FAULT_LABELS:
                self.faults += 1
            elif label == "OK":
                self.faults = 0
            if self.faults >= self.cfg.max_faults and not self.locked:
                self.locked = True
                self.lock_code = FAULT_CODE.get(label, 0)
            c["locked"] = self.locked
            c["id"] = self.store.add_cycle(c)
        if label == "OK" and self.tank is not None and self.tank.pts:
            try:
                self.tank.learn(c, self.diag.cfg.m_sat)
            except Exception:
                log.exception("Hoc luu luong loi")
        with self.lock:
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
