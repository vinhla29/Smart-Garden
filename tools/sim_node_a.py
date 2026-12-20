"""
sim_node_a.py - mo phong Node A qua TCP de phat trien Gateway khi chua co board. CHI DE PHAT TRIEN VA TEST.
So lieu o day la gia, KHONG dung lam minh chung trong bao cao (dac ta 2.1).

  python tools/sim_node_a.py --port 7700        roi trong config.yaml: node_a.port: socket://127.0.0.1:7700
Gay loi gia: gui {"t":"cmd","id":1,"cmd":"simFault","mode":"no_flow|misdirected|external|low_flow|us_fail|none"}
Bon gia lap loe len tren (the tich khong tuyen tinh theo chieu cao) de thu hieu chuan bon cua tank.py.
Dau hut bom o d_in, day bon sau hon 10 mm: mat nuoc toi dau hut thi bom hut khi (chay kho), nuoc duoi dau hut con lai.
Bao ve chay kho giong firmware: dang bom do 0,3 s/lan, 2 lan lien tiep d > dmax thi Node B tat bom.
"""
from __future__ import annotations

import argparse
import json
import random
import socket
import threading
import time


class SimNodeA:
    def __init__(self, period_s=10.0, scale=1.0, seed=1, d_in=150.0):
        self.period_s, self.scale = period_s, scale
        self.rng = random.Random(seed)
        self.d_max = 150.0                    # goc toa do hinh bon (v = 0 tai day)
        self.d_in = d_in                      # mat nuoc o day thi bom bat dau hut khi
        self.d_bot = d_in + 10                # day bon
        self.fw_dmax = 150.0                  # nguong bon can cua Node A (D_MAX_MM, lenh dmax)
        self.fast_guard = True                # False = firmware cu: Node B chi biet bon can qua goi 10 s
        self.dry_s = 0.0                      # tong giay bom chay kho
        # Bon loe len tren (khong tuyen tinh): dien tich mat nuoc = A0 * (1 + h/80), h = mm tren muc hut
        self.A0 = 15000.0                     # mm2 o muc hut (150 cm2)
        self.q = 40.0                         # mL/s bom ra
        self.t_dead = 0.4                     # s nuoc chay het ong
        self.rise = 0.03                      # % am dat / mL
        self.v = self.v_of_d(80.0)            # mL tren muc hut
        self.m = 30.0                         # % am dat
        self.mode = "none"
        self.pump = self.fan = 0
        self.link_b = 1
        self.seq = 0
        self.conn = None
        self.wlock = threading.Lock()
        self.pump_ev = threading.Event()

    # ------------------------------------------------------- hinh bon
    def v_of_d(self, d):
        h = self.d_max - d
        return self.A0 * (h + h * h / 160) / 1000 if h > 0 else self.A0 * h / 1000

    def d_of_v(self, v):
        if v <= 0:
            return self.d_max - 1000 * v / self.A0
        return self.d_max - 80 * ((1 + 1000 * v / (self.A0 * 40)) ** 0.5 - 1)

    @property
    def d(self):
        return self.d_of_v(self.v)

    @d.setter
    def d(self, val):
        self.v = self.v_of_d(val)

    # ------------------------------------------------------------ do
    def dist(self):
        if self.mode == "us_fail":
            return None
        if self.mode == "external":
            return 40.0 + self.rng.gauss(0, 0.3)   # vat chan duoi sieu am
        return self.d + self.rng.gauss(0, 0.5)

    def soil(self):
        return max(0.0, min(100.0, self.m + self.rng.gauss(0, 0.3)))

    def tank_ok(self):
        d = self.dist()
        return int(d is not None and d <= self.fw_dmax)

    def data(self, cid=None):
        self.seq += 1
        d = self.dist()
        msg = {"t": "data", "seq": self.seq, "soil": round(self.soil(), 1), "temp": 29.5, "hum": 70.0, "light": 55,
               "dist_mm": None if d is None else round(d), "tank_ok": self.tank_ok(), "pump": self.pump,
               "fan": self.fan, "link_b": self.link_b, "soil_mv": 1900, "err": 0 if d is not None else 1}
        if cid is not None:
            msg["id"] = cid
        return msg

    # --------------------------------------------------------- bom
    def _pump_run(self, sec):
        self.pump = 1
        self.send({"t": "act", "pump": 1, "fan": self.fan, "link_b": 1, "src": "ack"})
        t_start, done, chk, over, why = time.perf_counter(), 0.0, 0.0, 0, "b"
        while done < sec:   # tinh theo thoi gian that da troi (Windows ngu toi thieu ~15 ms)
            if self.pump_ev.wait(0.005):
                break
            now = min(sec, (time.perf_counter() - t_start) / self.scale)
            ml = self.q * (max(now, self.t_dead) - max(done, self.t_dead))
            if self.d >= self.d_in - 0.05:          # mat nuoc toi dau hut: bom hut khi
                self.dry_s += now - done
                ml = 0.0
            done = now
            if self.mode == "low_flow":
                ml *= 0.3
            if self.mode in ("none", "misdirected", "low_flow"):
                ml = min(ml, max(0.0, self.v - self.v_of_d(self.d_in)))   # khong hut duoc nuoc duoi dau hut
                self.v -= ml
            if self.mode in ("none", "external", "low_flow"):
                self.m += self.rise * ml
            if self.fast_guard and now - chk >= 0.3:  # Node A do nhanh, Node B tat khi 2 lan qua nguong
                chk = now
                d = self.dist()
                over = over + 1 if d is None or d > self.fw_dmax else 0
                if over >= 2:
                    why = "bon_can"
                    break
        self.pump = 0
        self.pump_ev.clear()
        self.send({"t": "act", "pump": 0, "fan": self.fan, "link_b": 1, "src": why})

    # ------------------------------------------------------ giao tiep
    def send(self, obj):
        if not self.conn:
            return
        try:
            with self.wlock:
                self.conn.sendall((json.dumps(obj) + "\n").encode())
        except OSError:
            self.conn = None

    def send_raw(self, line):
        if self.conn:
            try:
                with self.wlock:
                    self.conn.sendall((line + "\n").encode())
            except OSError:
                self.conn = None

    def handle(self, m):
        if m.get("t") == "state":
            return
        cid, cmd = m.get("id"), m.get("cmd")
        if cmd == "readNow":
            time.sleep(0.5 * self.scale)
            self.send(self.data(cid))
        elif cmd == "measure":
            n = int(m.get("n", 15))
            time.sleep(n * 0.07 * self.scale)
            ds = [x for x in (self.dist() for _ in range(n)) if x is not None]
            ss = sorted(self.soil() for _ in range(n))
            ds.sort()
            sd = (sum((x - sum(ds) / len(ds)) ** 2 for x in ds) / (len(ds) - 1)) ** 0.5 if len(ds) > 1 else None
            self.send({"t": "meas", "id": cid, "dist_mm": round(ds[len(ds) // 2], 1) if ds else None,
                       "soil": round(ss[n // 2], 1), "dist_sd": None if sd is None else round(sd, 2),
                       "soil_sd": 0.3, "n": n, "n_ok": len(ds)})
        elif cmd == "water":
            if not self.link_b:
                return
            time.sleep(0.02 * self.scale)
            if not self.tank_ok():
                self.send({"t": "ack", "id": cid, "ok": False, "err": "tank_empty", "pump": 0, "fan": self.fan})
                return
            sec = min(m["ds"] / 10 if "ds" in m else int(m.get("sec", 5)), 15)
            self.send({"t": "ack", "id": cid, "ok": True, "pump": 1, "fan": self.fan})
            threading.Thread(target=self._pump_run, args=(sec,), daemon=True).start()
        elif cmd == "stop":
            self.pump_ev.set()
            self.send({"t": "ack", "id": cid, "ok": True, "pump": 0, "fan": self.fan})
        elif cmd == "fan":
            if not self.link_b:
                return
            ch = self.fan != int(bool(m.get("state")))
            self.fan = int(bool(m.get("state")))
            self.send({"t": "ack", "id": cid, "ok": True, "pump": self.pump, "fan": self.fan})
            if ch:   # giong firmware: trang thai Node B doi -> dong "act"
                self.send({"t": "act", "pump": self.pump, "fan": self.fan, "link_b": 1, "src": "ack"})
        elif cmd == "simFault":
            self.mode = m.get("mode", "none")
            if "link_b" in m:
                self.link_b = int(m["link_b"])
                self.send({"t": "act", "pump": self.pump, "fan": self.fan, "link_b": self.link_b, "src": "timeout"})
            if "d" in m:
                self.d = float(m["d"])
            if "m" in m:
                self.m = float(m["m"])
            self.send({"t": "ack", "id": cid, "ok": True})
        elif cmd == "dmax":   # giong firmware: chi nhan muc nong hon D_MAX_MM
            mm = float(m.get("mm", 0))
            if mm > 0 and not 20 <= mm <= 150:
                self.send({"t": "ack", "id": cid, "ok": False, "err": "dmax_ngoai_khoang", "dmax": self.fw_dmax})
                return
            self.fw_dmax = mm if mm > 0 else 150.0
            self.send({"t": "ack", "id": cid, "ok": True, "dmax": self.fw_dmax})
        elif cmd == "hello":
            self.send({"t": "hello", "fw_title": "SI-Sensor", "fw_version": "sim", "dmax": self.fw_dmax})
            self.send({"t": "ack", "id": cid, "ok": True})
        else:
            self.send({"t": "ack", "id": cid, "ok": False, "err": "unknown_cmd"})

    def _periodic(self):
        while True:
            if self.conn:
                self.send(self.data())
                self.send_raw("[SIM] dong log khong phai JSON, Gateway ghi vao node_a.log")
            time.sleep(self.period_s)

    def serve(self, port):
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(1)
        threading.Thread(target=self._periodic, daemon=True).start()
        while True:
            c, _ = srv.accept()
            self.conn = c
            self.send({"t": "hello", "fw_title": "SI-Sensor", "fw_version": "sim", "dmax": self.fw_dmax})
            buf = b""
            try:
                while True:
                    ch = c.recv(1024)
                    if not ch:
                        break
                    buf += ch
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        line = line.strip()
                        if line.startswith(b"{"):
                            threading.Thread(target=self.handle, args=(json.loads(line),), daemon=True).start()
            except OSError:
                pass
            self.conn = None


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=7700)
    ap.add_argument("--period", type=float, default=10.0)
    ap.add_argument("--scale", type=float, default=1.0, help="< 1 de bom/do nhanh hon")
    ap.add_argument("--intake", type=float, default=150.0, help="d (mm) cua dau hut bom")
    a = ap.parse_args()
    print(f"[SIM] Node A gia lap tai socket://127.0.0.1:{a.port} (CHI DE PHAT TRIEN)")
    SimNodeA(a.period, a.scale, d_in=a.intake).serve(a.port)
