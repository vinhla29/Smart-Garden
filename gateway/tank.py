"""
tank.py - luong nuoc trong bon tu so sieu am, hieu chuan bang chinh bom, tuoi theo mL.

Bang the tich: cac diem (d_mm, mL nuoc nam tren muc hut d_max). Bon hinh gi cung dung (tru, hop, xo loe, chai...):
giua 2 diem noi suy tuyen tinh. Chi can nuoc cang nhieu thi mat nuoc cang cao.

Hieu chuan - nguoi dung chi nhap so mL do vao bon:
  1. dua dau ong tuoi ra xo, bam Bat dau      -> do d_a
  2. do X mL vao bon, nhap X                   -> do d_b
  3. Gateway bom xa tung buoc step_s giay, cho mat nuoc yen, do d_1, d_2 ... den gan d_max
     Dau hut cao hon day bon: toi muc dau hut bom hut khi, 2 buoc lien tiep mat nuoc gan nhu khong ha
     -> dung, lay muc do tru margin_mm lam muc can moi (d_cut), gui xuong Node A (lenh dmax)
  Luu luong bom gan nhu khong doi -> moi buoc ra cung mot luong. Muc nuoc ve lai d_a sau k_a buoc (so le)
  -> X mL = k_a buoc -> moi buoc = X / k_a mL -> V(d_k) = (K - k) * X / k_a.
Sau moi chu ky tuoi OK: nuoc ra that = V(d0) - V(d1) -> hoc lai luu luong Q va thoi gian chet t0
(nuoc chay het ong): ml = Q * (T - n * t0), T tong giay bom, n so dot bom.
Hoc dat: moi mL lam am dat tang bao nhieu % -> de xuat lieu tuoi de dat soil_target.
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from dataclasses import dataclass, fields

log = logging.getLogger("tank")
PUMP_MAX_S = 15.0            # Node B tu tat sau 15 s moi lenh (si_protocol.h)


@dataclass
class TankConfig:
    step_s: float = 3.0         # moi buoc xa khi hieu chuan
    settle_s: float = 4.0       # cho mat nuoc yen sau moi buoc
    max_steps: int = 300
    min_pour_mm: float = 5.0    # nuoc do vao phai lam mat nuoc len it nhat 5 mm
    near_mm: float = 3.0        # xa den khi cach d_max 3 mm
    dose_max_ml: float = 500.0  # mot lan tuoi toi da
    dose_min_ml: float = 20.0
    soil_target: float = 45.0   # % am dat muon dat khi de xuat lieu
    low_ratio: float = 0.5      # nuoc ra < 50 % du kien -> LOW_FLOW
    weak_ratio: float = 0.3     # buoc xa ha mat nuoc < 30 % buoc binh thuong = bom dang hut khi
    margin_mm: float = 5.0      # muc can = muc dau hut - 5 mm (xoay nuoc lam bom hut khi som)
    shape: str = "auto"         # "cylinder": bon thang dung, dien tich deu (khong tin tung buoc xa)

    @classmethod
    def from_dict(cls, d):
        d = d or {}
        return cls(**{f.name: type(f.default)(d[f.name]) for f in fields(cls) if f.name in d})


def interp(pts, x):
    """pts = [[x, y]] x tang dan. Noi suy tuyen tinh, ngoai khoang thi keo dai doan dau / cuoi."""
    if len(pts) == 1:
        return pts[0][1]
    i = 1
    while i < len(pts) - 1 and x > pts[i][0]:
        i += 1
    (x0, y0), (x1, y1) = pts[i - 1], pts[i]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0)


def intake_hit(ds, ratio=0.3):
    """2 buoc cuoi ha mat nuoc < ratio * buoc binh thuong (trung vi 3 buoc truoc) -> mat nuoc da toi dau hut."""
    dd = [b - a for a, b in zip(ds, ds[1:])]
    if len(dd) < 5:
        return False
    ref = sorted(dd[-5:-2])[1]
    return ref >= 1.0 and dd[-1] < ratio * ref and dd[-2] < ratio * ref


def build_table(d_a, ml, ds, d_max):
    """ds[0] = d_b (sau khi do X mL), ds[k] = muc sau buoc xa thu k. Tra ve (diem [[d, mL]], mL moi buoc)."""
    ds = list(ds)
    for k in range(1, len(ds)):          # mat nuoc chi di xuong: bo nhieu lam muc "len lai"
        ds[k] = max(ds[k], ds[k - 1])
    k_a = None
    for k in range(1, len(ds)):
        if ds[k] >= d_a:
            lo, hi = ds[k - 1], ds[k]
            k_a = k - 1 + ((d_a - lo) / (hi - lo) if hi > lo else 1.0)
            break
    if not k_a:
        raise ValueError("muc nuoc chua ve lai muc truoc khi do nuoc")
    dv = ml / k_a
    K = len(ds) - 1
    groups = []                          # gop cac lan do cung muc (sieu am phan giai ~1 mm)
    for k, d in enumerate(ds):
        if groups and d - groups[-1][0][0] < 0.5:
            groups[-1].append((d, (K - k) * dv))
        else:
            groups.append([(d, (K - k) * dv)])
    pts = [[sum(p[0] for p in g) / len(g), sum(p[1] for p in g) / len(g)] for g in groups]
    if len(pts) < 2:
        raise ValueError("muc nuoc khong doi khi bom")
    off = interp(pts, d_max)             # dua ve 0 mL tai muc hut d_max
    pts = [[round(d, 1), round(v - off, 1)] for d, v in pts if d < d_max - 0.5] + [[float(d_max), 0.0]]
    return pts, dv


def cyl_table(d_a, ml, ds, d_end):
    """Bon tru: dien tich = mL do vao / do dang mat nuoc. mL moi buoc = trung binh ca qua trinh xa."""
    area = ml / (d_a - ds[0])                      # mL/mm
    k = max((i for i in range(1, len(ds)) if ds[i] > ds[i - 1] + 0.5), default=0)   # bo cac buoc cuoi khong ha
    if k == 0:
        raise ValueError("muc nuoc khong doi khi bom")
    dv = area * (ds[k] - ds[0]) / k
    return [[round(ds[0], 1), round(area * (d_end - ds[0]), 1)], [float(d_end), 0.0]], dv


class Tank:
    def __init__(self, path, cfg: TankConfig, d_max, dd_min=3.0):
        self.path, self.cfg, self.d_cfg, self.dd_min = path, cfg, float(d_max), float(dd_min)
        self.d_cut = None    # muc can tim duoc khi hieu chuan (dau hut cao hon day)
        self.lock = threading.Lock()
        self.pts = []        # [[d_mm, mL]] d tang dan; pts[0] = muc day khi hieu chuan
        self.q = None        # mL/s
        self.t0 = 0.0        # s
        self.runs = []       # [[T, n, mL that]] cac chu ky OK
        self.soil_k = []     # % am dat / mL
        self.calib = {}
        self.load()

    # ---------------------------------------------------------------- luu
    def load(self):
        if not self.path or not os.path.exists(self.path):
            return
        with open(self.path, encoding="utf-8") as f:
            s = json.load(f)
        self.pts, self.q, self.t0 = s.get("points", []), s.get("q"), s.get("t0", 0.0)
        self.runs, self.soil_k, self.calib = s.get("runs", []), s.get("soil_k", []), s.get("calib", {})
        self.d_cut = s.get("d_cut")

    def save(self):
        if not self.path:
            return
        s = {"points": self.pts, "q": self.q, "t0": self.t0, "runs": self.runs[-30:],
             "soil_k": self.soil_k[-20:], "calib": self.calib, "d_cut": self.d_cut}
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, self.path)

    # ------------------------------------------------------------ the tich
    @property
    def d_max(self):
        """Muc can dang dung: d_max_mm trong config, hoac muc dau hut tim duoc neu nong hon."""
        return min(self.d_cfg, self.d_cut) if self.d_cut else self.d_cfg

    @property
    def ready(self):
        return len(self.pts) >= 2 and bool(self.q)

    def volume(self, d):
        """mL nuoc tren muc hut, None neu chua hieu chuan / khong co so do."""
        if len(self.pts) < 2 or d is None:
            return None
        return max(0.0, interp(self.pts, float(d)))

    def level(self, v):
        """Nguoc lai: mL -> khoang cach toi mat nuoc."""
        inv = sorted([p[1], p[0]] for p in self.pts)
        return interp(inv, v)

    def capacity(self):
        return self.pts[0][1] if self.pts else None

    def ml_per_mm(self, d):
        """1 mm mat nuoc o muc d ung voi bao nhieu mL (bon phinh to thi so lon -> kem chinh xac hon)."""
        if len(self.pts) < 2 or d is None:
            return None
        return abs(self.volume(d - 0.5) - self.volume(d + 0.5)) if d + 0.5 < self.d_max else None

    def delivered(self, d0, d1):
        v0, v1 = self.volume(d0), self.volume(d1)
        return None if v0 is None or v1 is None else round(v0 - v1, 1)

    def expected(self, pulses):
        if not self.ready:
            return None
        return round(sum(self.q * max(0.0, t - self.t0) for t in pulses), 1)

    def profile(self):
        """Cho hinh 3D: [[d_tren, d_duoi, dien tich mat nuoc mm2]] tu tren xuong."""
        out = []
        for (d0, v0), (d1, v1) in zip(self.pts, self.pts[1:]):
            out.append([d0, d1, round(1000 * (v0 - v1) / (d1 - d0))])
        return out

    # -------------------------------------------------------------- tuoi
    def plan(self, ml, d_now):
        """Doi mL -> cac dot bom (moi dot <= 15 s), lam tron len 0,1 s nen mL du kien >= mL yeu cau."""
        if not self.ready:
            return {"error": "chua_hieu_chuan"}
        ml = float(ml)
        if ml <= 0:
            return {"error": "ml_khong_hop_le"}
        if ml > self.cfg.dose_max_ml:
            return {"error": "qua_lieu_toi_da", "max_ml": self.cfg.dose_max_ml}
        have = self.volume(d_now)
        if have is None:
            return {"error": "khong_co_so_muc"}
        q, t0 = self.q, self.t0
        need = ml / q
        n = max(1, math.ceil(need / (PUMP_MAX_S - t0) - 1e-9))
        t = min(PUMP_MAX_S, math.ceil((need / n + t0) * 10 - 1e-6) / 10)
        ml_plan = round(n * q * (t - t0), 1)
        if ml_plan > have:
            return {"error": "khong_du_nuoc", "ml_have": round(have)}
        d_exp = self.level(have - ml_plan)
        # lieu nho o cho bon rong: mat nuoc ha it hon 1,5 x nguong 3 sigma -> chan doan khong chac
        ml_diag = have - self.volume(min(self.d_max, float(d_now) + 1.5 * self.dd_min))
        return {"ml_req": ml, "ml_plan": ml_plan, "pulses": [t] * n, "t_total": round(n * t, 1),
                "ml_have": round(have), "ml_after": round(have - ml_plan),
                "d_now": round(float(d_now), 1), "d_expect": round(d_exp, 1),
                "dd_expect": round(d_exp - float(d_now), 1), "ml_min_diag": math.ceil(ml_diag),
                "doses_left": int(have // ml_plan), "step_ml": round(q * 0.1, 1)}

    def suggest(self, soil_now, m_sat=70.0):
        """Lieu de dat soil_target, None khi chua hoc du (it nhat 3 chu ky OK)."""
        if not self.ready or len(self.soil_k) < 3 or soil_now is None:
            return None
        k = sorted(self.soil_k)[len(self.soil_k) // 2]
        if k <= 0 or soil_now >= min(self.cfg.soil_target, m_sat):
            return None
        ml = (self.cfg.soil_target - soil_now) / k
        return round(min(self.cfg.dose_max_ml, max(self.cfg.dose_min_ml, ml)))

    # ---------------------------------------------------------------- hoc
    def set_calibration(self, pts, dv, step_s, info, d_cut=None):
        with self.lock:
            if d_cut:
                self.d_cut = float(d_cut)
            self.pts = pts
            self.q, self.t0 = dv / step_s, 0.0
            self.runs = []
            self.calib = dict(info, dv_step=round(dv, 2), step_s=step_s, ts=time.time())
            self._fit()
            self.save()

    def learn(self, c, m_sat=70.0):
        """Chu ky OK: c co d0, d1, m0, m1, pulses."""
        ml = self.delivered(c.get("d0"), c.get("d1"))
        pulses = c.get("pulses") or []
        if ml is None or ml <= 0 or not pulses:
            return
        with self.lock:
            self.runs = (self.runs + [[round(sum(pulses), 2), len(pulses), ml]])[-30:]
            self._fit()
            if c.get("m0") is not None and c.get("m1") is not None and c["m0"] < m_sat and ml >= 5:
                self.soil_k = (self.soil_k + [round((c["m1"] - c["m0"]) / ml, 5)])[-20:]
            self.save()

    def _fit(self):
        """ml = Q*T - a*n (a = Q*t0), binh phuong toi thieu. Moi lenh cung ti le T/n -> chi hoc Q, giu t0."""
        rows = list(self.runs)
        if self.calib.get("dv_step"):
            rows += [[self.calib["step_s"], 1, self.calib["dv_step"]]] * 3
        if not rows:
            return
        stt = sum(T * T for T, n, m in rows)
        stn = sum(T * n for T, n, m in rows)
        snn = sum(n * n for T, n, m in rows)
        stm = sum(T * m for T, n, m in rows)
        snm = sum(n * m for T, n, m in rows)
        det = stt * snn - stn * stn
        per = [T / n for T, n, m in self.runs]
        # t0 chi tach duoc khi co du chu ky voi thoi gian bom khac nhau (it diem thi nhieu sieu am lam lech)
        if len(self.runs) >= 4 and max(per) - min(per) >= 2 and det > 1e-6 * stt * snn:
            q = (snn * stm - stn * snm) / det
            a = (stn * stm - stt * snm) / det
            if q > 0 and 0 <= a / q <= 3:
                self.q, self.t0 = q, a / q
                return
        t0 = min(3.0, max(0.0, self.t0))
        den = sum((T - n * t0) ** 2 for T, n, m in rows)
        if den > 0:
            self.q = max(1e-3, sum(m * (T - n * t0) for T, n, m in rows) / den)
            self.t0 = t0

    def summary(self, d_now=None, soil_now=None):
        v = self.volume(d_now)
        cap = self.capacity()
        return {"ready": self.ready, "points": self.pts, "profile": self.profile(), "d_max": self.d_max,
                "d_cut": self.d_cut,
                "q": None if self.q is None else round(self.q, 2), "t0": round(self.t0, 2), "runs": len(self.runs),
                "capacity": cap, "d_now": d_now, "ml_now": None if v is None else round(v),
                "pct": None if v is None or not cap else round(100 * v / cap),
                "ml_per_mm": None if d_now is None else self.ml_per_mm(d_now),
                "soil_k": len(self.soil_k), "suggest_ml": self.suggest(soil_now),
                "soil_target": self.cfg.soil_target, "calib": self.calib}


class Calibrator:
    """Hieu chuan bon bang chinh bom. Giu irr.phase = "calib" trong luc chay de chan chu ky tuoi."""

    def __init__(self, tank: Tank, link, irr, on_event=None, on_dmax=None):
        self.tank, self.link, self.irr = tank, link, irr
        self.on_event = on_event or (lambda kind, msg, level="info": None)
        self.on_dmax = on_dmax or (lambda d: None)
        self.abort = threading.Event()
        self.st = {"state": "idle"}

    def status(self):
        return dict(self.st)

    def _measure(self):
        m = self.link.send("measure", timeout=6.0, n=15)
        return m.get("dist_mm")

    def _wait(self, s):
        if self.abort.wait(s * self.irr.cfg.time_scale):
            raise InterruptedError("da huy")

    def _release(self):
        with self.irr.lock:
            if self.irr.phase == "calib":
                self.irr.phase = "idle"
        self.link.send_state(busy=0)

    def start(self):
        with self.irr.lock:
            if self.irr.phase != "idle":
                return {"ok": False, "error": "busy", "phase": self.irr.phase}
            self.irr.phase = "calib"
        self.abort.clear()
        self.link.send_state(busy=1)
        try:
            d_a = self._measure()
        except (TimeoutError, ConnectionError) as e:
            self._release()
            return {"ok": False, "error": f"Node A: {e}"}
        if d_a is None:
            self._release()
            return {"ok": False, "error": "sieu am khong co phan hoi"}
        if d_a > self.tank.d_max - self.tank.cfg.min_pour_mm:
            self._release()
            return {"ok": False, "error": "duoi_muc_hut", "d": d_a,
                    "msg": "Mat nuoc dang o duoi muc hut cua bom: do them it nuoc (khong can dem) roi bam lai"}
        self.st = {"state": "pour", "d_a": d_a, "ts": time.time()}
        return {"ok": True, "d_a": d_a}

    def poured(self, ml):
        if self.st.get("state") != "pour":
            return {"ok": False, "error": "chua_bat_dau"}
        try:
            ml = float(ml)
        except (TypeError, ValueError):
            return {"ok": False, "error": "ml_khong_hop_le"}
        if not 10 <= ml <= 100000:
            return {"ok": False, "error": "ml_khong_hop_le"}
        self.st.update(state="drain", ml=ml, step=0, ds=[], msg="cho mat nuoc yen")
        threading.Thread(target=self._drain, args=(ml,), daemon=True, name="calib").start()
        return {"ok": True}

    def cancel(self):
        if self.st.get("state") == "pour":
            self.st = {"state": "idle", "msg": "da huy"}
            self._release()
        elif self.st.get("state") == "drain":
            self.abort.set()
            try:
                self.link.send("stop", timeout=3.0)
            except (TimeoutError, ConnectionError):
                pass
        return {"ok": True}

    def _drain(self, ml):
        cfg, d_max, st = self.tank.cfg, self.tank.d_max, self.st
        d_cut = None
        try:
            self._wait(cfg.settle_s + 2)
            d_b = self._measure()
            if d_b is None:
                raise RuntimeError("sieu am khong co phan hoi")
            rise = st["d_a"] - d_b
            if rise < cfg.min_pour_mm:
                raise RuntimeError(f"mat nuoc chi len {rise:.1f} mm, can it nhat {cfg.min_pour_mm:.0f} mm: do nhieu nuoc hon")
            ds = [d_b]
            st.update(d_b=d_b, ds=ds, msg="dang xa")
            ds_arg = int(round(cfg.step_s * 10))
            while True:
                if len(ds) > cfg.max_steps:
                    raise RuntimeError("qua nhieu buoc")
                ack = self.link.send("water", timeout=3.0, sec=math.ceil(cfg.step_s), ds=ds_arg)
                if not ack.get("ok"):
                    if ack.get("err") == "tank_empty":
                        break
                    raise RuntimeError(f"Node B tu choi bom: {ack.get('err')}")
                self._wait(cfg.step_s + cfg.settle_s)
                d = self._measure()
                if d is None:
                    d = self._measure()
                if d is None:
                    raise RuntimeError("sieu am mat phan hoi khi dang xa")
                ds.append(d)
                st.update(step=len(ds) - 1, d=d)
                if d >= d_max - cfg.near_mm:
                    break
                if intake_hit(ds, cfg.weak_ratio):   # bom hut khi: mat nuoc da toi dau hut
                    d_cut = round(min(d_max, d - cfg.margin_mm), 1)
                    break
                if len(ds) > 6 and max(ds[-6:]) - ds[-6] < 1.0:
                    raise RuntimeError("5 buoc lien tiep muc nuoc khong giam: kiem tra bom, ong")
            good = ds[:-2] if d_cut else ds          # 2 buoc hut khi ra it nuoc: khong dung de tinh bang
            make = cyl_table if cfg.shape == "cylinder" else build_table
            pts, dv = make(st["d_a"], ml, good, d_cut or d_max)
            self.tank.set_calibration(pts, dv, cfg.step_s,
                                      {"ml": ml, "d_a": st["d_a"], "d_b": d_b, "steps": len(ds) - 1, "ds": ds,
                                       "intake": None if not d_cut else round(ds[-1], 1)}, d_cut=d_cut)
            msg = ""
            if d_cut:
                msg = f", dau hut o d = {ds[-1]:.0f} mm -> bon can khi d > {d_cut:.0f} mm"
                self.on_dmax(self.tank.d_max)
            end = {"state": "done", "msg": f"xong: {len(good) - 1} buoc, moi buoc {dv:.1f} mL, "
                   f"Q = {self.tank.q:.1f} mL/s, day bon = {pts[0][1]:.0f} mL" + msg}
        except InterruptedError:
            end = {"state": "error", "msg": "da huy"}
        except (TimeoutError, ConnectionError) as e:
            end = {"state": "error", "msg": f"loi lien lac Node A: {e}"}
        except (RuntimeError, ValueError) as e:
            end = {"state": "error", "msg": str(e)}
        except Exception as e:   # khong de phase ket o "calib"
            log.exception("Hieu chuan loi")
            end = {"state": "error", "msg": f"loi: {e}"}
        self._release()          # nha phase truoc khi bao xong
        st.update(end)
        ok = end["state"] == "done"
        self.on_event("tank_calib", "Hieu chuan bon " + ("" if ok else "loi: ") + end["msg"], "info" if ok else "warn")
