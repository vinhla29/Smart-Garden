"""
sim_node_a.py - mo phong Node A qua TCP de phat trien Gateway khi chua co board. CHI DE PHAT TRIEN VA TEST.
So lieu o day la gia, KHONG dung lam minh chung trong bao cao (dac ta 2.1).

  python tools/sim_node_a.py --port 7700        roi trong config.yaml: node_a.port: socket://127.0.0.1:7700
Gay loi gia: gui {"t":"cmd","id":1,"cmd":"simFault","mode":"no_flow|misdirected|external|us_fail|none"}
"""
from __future__ import annotations

import argparse
import json
import random
import socket
import threading
import time


class SimNodeA:
    def __init__(self, period_s=10.0, scale=1.0, seed=1):
        self.period_s, self.scale = period_s, scale
        self.rng = random.Random(seed)
        self.d, self.m = 80.0, 30.0          # mm toi mat nuoc, % am dat
        self.d_max = 150.0
        self.flow = 2.0                       # mm/s muc giam khi bom
        self.rise = 1.2                       # %/s am dat tang khi bom
        self.mode = "none"
        self.pump = self.fan = 0
        self.link_b = 1
        self.seq = 0
        self.conn = None
        self.wlock = threading.Lock()
        self.pump_ev = threading.Event()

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
        return int(d is not None and d <= self.d_max)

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
        steps = int(sec * 10)
        for _ in range(steps):
            if self.pump_ev.wait(0.1 * self.scale):
                break
            if self.mode in ("none", "misdirected"):
                self.d += self.flow * 0.1
            if self.mode in ("none", "external"):
                self.m += self.rise * 0.1
        self.pump = 0
        self.pump_ev.clear()
        self.send({"t": "act", "pump": 0, "fan": self.fan, "link_b": 1, "src": "b"})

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
            sec = min(int(m.get("sec", 5)), 15)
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
        elif cmd == "hello":
            self.send({"t": "hello", "fw_title": "SI-Sensor", "fw_version": "sim"})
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
            self.send({"t": "hello", "fw_title": "SI-Sensor", "fw_version": "sim"})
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
    a = ap.parse_args()
    print(f"[SIM] Node A gia lap tai socket://127.0.0.1:{a.port} (CHI DE PHAT TRIEN)")
    SimNodeA(a.period, a.scale).serve(a.port)
