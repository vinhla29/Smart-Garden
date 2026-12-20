"""
diagnose.py - luat bao ve va mo hinh phan loai ket qua chu ky tuoi. T09 (dac ta muc 6)

Dau vao: dd = d1 - d0 (mm, duong = muc bon giam), dm = m1 - m0 (% am dat), t_pump, d0, m0.
Bon nhan: OK, NO_FLOW, MISDIRECTED, EXTERNAL. Cac truong hop muc 6.3 (TANK_EMPTY, SENSOR_FAULT,
INCONCLUSIVE) xu ly bang luat TRUOC khi dua vao mo hinh.
Mo hinh: DecisionTreeClassifier (max_depth 3) train trong ai/train.py, xuat ra JSON; Gateway tu duyet cay
(khong can scikit-learn luc chay). Chua co mo hinh -> dung nguong 3 sigma (dd_min, dm_min).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, fields

LABELS = ("OK", "NO_FLOW", "MISDIRECTED", "EXTERNAL")
FAULTS = ("NO_FLOW", "MISDIRECTED", "EXTERNAL")
FEATURES = ("dd", "dm", "t_pump", "d0", "m0")
# ma loi gui xuong Node B (byte fault cua goi ESP-NOW)
# LOW_FLOW: nuoc ra < 50 % du kien theo bang the tich bon (irrigation.py, tank.py)
FAULT_CODE = {"OK": 0, "NO_FLOW": 1, "MISDIRECTED": 2, "EXTERNAL": 3, "TANK_EMPTY": 4, "SENSOR_FAULT": 5, "LOW_FLOW": 6}


@dataclass
class DiagConfig:
    d_max_mm: float = 150.0   # d0 > d_max -> TANK_EMPTY (bom van phai ngap nuoc)
    m_sat: float = 70.0       # m0 > 70 % -> dat gan bao hoa -> INCONCLUSIVE
    dd_min: float = 3.0       # = 3 sigma sieu am do khi mat nuoc yen (hieu chuan 6.4)
    dm_min: float = 2.0       # = 3 sigma am dat
    d_sd_max: float = 5.0     # do lech chuan 15 mau > nguong -> nhieu sieu am lon -> INCONCLUSIVE
    min_ok: int = 8           # it hon 8/15 mau sieu am co phan hoi -> SENSOR_FAULT
    model_path: str = ""

    @classmethod
    def from_dict(cls, d):
        d = d or {}
        return cls(**{f.name: type(f.default)(d[f.name]) for f in fields(cls) if f.name in d})


def rule(dd, dm, dd_min, dm_min):
    """Bang 6.2: muc bon giam? x am dat tang?"""
    drop, rise = dd >= dd_min, dm >= dm_min
    if drop and rise:
        return "OK"
    if not drop and not rise:
        return "NO_FLOW"
    if drop:
        return "MISDIRECTED"
    return "EXTERNAL"


class TreeModel:
    """Cay quyet dinh xuat tu sklearn: nodes[i] = {"f": chi so dac trung (-1 la la), "t": nguong, "l", "r", "label"}."""

    def __init__(self, data):
        self.features = data["features"]
        self.nodes = data["nodes"]
        self.meta = data.get("meta", {})

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls(json.load(f))

    def predict(self, x: dict):
        i = 0
        while self.nodes[i]["f"] >= 0:
            n = self.nodes[i]
            i = n["l"] if x[self.features[n["f"]]] <= n["t"] else n["r"]
        return self.nodes[i]["label"]


class Diagnoser:
    def __init__(self, cfg: DiagConfig):
        self.cfg = cfg
        self.model = None
        if cfg.model_path and os.path.exists(cfg.model_path):
            self.model = TreeModel.load(cfg.model_path)

    def pre_check(self, m):
        """Truoc khi bom. m = ban tin meas. Tra ve (nhan, ly do) hoac None neu duoc bom."""
        if m is None or m.get("dist_mm") is None or (m.get("n_ok") or 0) < self.cfg.min_ok:
            return "SENSOR_FAULT", "sieu am khong co phan hoi"
        if m.get("soil") is None:
            return "SENSOR_FAULT", "ADC am dat ngoai dai"
        if m["dist_mm"] > self.cfg.d_max_mm:
            return "TANK_EMPTY", f"d0 = {m['dist_mm']:.0f} mm > d_max {self.cfg.d_max_mm:.0f} mm"
        return None

    def classify(self, c: dict):
        """c: d0, d1, m0, m1, t_pump, d_sd, manual. Tra ve (nhan, by, ly do)."""
        if c.get("d1") is None:
            return "SENSOR_FAULT", "guard", "sieu am mat phan hoi sau khi bom"
        if c.get("m1") is None:
            return "SENSOR_FAULT", "guard", "ADC am dat ngoai dai sau khi bom"
        if c.get("manual"):
            return "INCONCLUSIVE", "guard", "co bom tay trong luc dang do"
        if c["m0"] > self.cfg.m_sat:
            return "INCONCLUSIVE", "guard", f"dat gan bao hoa (m0 = {c['m0']:.0f} %)"
        if (c.get("d_sd") or 0) > self.cfg.d_sd_max:
            return "INCONCLUSIVE", "guard", f"nhieu sieu am lon (sd = {c['d_sd']:.1f} mm)"
        x = {"dd": c["d1"] - c["d0"], "dm": c["m1"] - c["m0"], "t_pump": c["t_pump"], "d0": c["d0"], "m0": c["m0"]}
        if self.model:
            return self.model.predict(x), "tree", f"dd={x['dd']:.1f} mm, dm={x['dm']:.1f} %"
        lab = rule(x["dd"], x["dm"], self.cfg.dd_min, self.cfg.dm_min)
        return lab, "rule", f"dd={x['dd']:.1f} mm (nguong {self.cfg.dd_min}), dm={x['dm']:.1f} % (nguong {self.cfg.dm_min})"
