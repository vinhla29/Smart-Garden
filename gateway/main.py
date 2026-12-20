"""
main.py - IoT Gateway he thong tuoi cay: khoi tao, ghep cac thanh phan. T08, T15

  Node A --USB serial--> NodeLink --> Gateway --> CoreIOT (MQTT Gateway API: SI-Sensor, SI-Actuator)
                                         |--> Irrigation (chu ky tuoi) --> Diagnoser (luat + cay quyet dinh)
                                         |--> Tank (bang the tich bon, tuoi theo mL, hieu chuan bang bom)
                                         |--> EventStore (SQLite) --> web Flask (cong 8080)
  CoreIOT RPC --> on_rpc() --> NodeLink --> Node A --ESP-NOW--> Node B (bom, quat)

Chay:  python main.py -c config.yaml
"""
from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import threading
import time

import yaml

from coreiot import CoreIOTGateway
from diagnose import DiagConfig, Diagnoser
from events import EventStore
from irrigation import Irrigation, IrrigationConfig
from node_link import NodeLink
from tank import Calibrator, Tank, TankConfig

log = logging.getLogger("gateway")
SENSOR_KEYS = ("soil", "temp", "hum", "light", "dist_mm", "tank_ok", "soil_mv", "err")


def to_bool(p, key="state"):
    """Widget switch gui true/false; widget nut co the gui {"state": true} hoac {"value": true}."""
    if isinstance(p, dict):
        p = p.get(key, p.get("value", p.get("auto")))
    if isinstance(p, str):
        return p.strip().lower() in ("1", "true", "on", "yes")
    return bool(p)


class Gateway:
    def __init__(self, cfg, start_cloud=True):
        self.cfg = cfg
        ci = cfg["coreiot"]
        self.dev_s = ci["devices"]["sensor"]
        self.dev_a = ci["devices"]["actuator"]
        na = cfg["node_a"]
        self.cmd_timeout = float(na.get("cmd_timeout_s", 3.0))
        self.readnow_timeout = float(na.get("readnow_timeout_s", 2.0))
        self.lock = threading.RLock()
        self.data = {}             # ban tin data moi nhat
        self.act = {"pump": None, "fan": None, "link_b": 0}
        self.info = {}             # hello cua Node A
        self.last_rx = 0.0
        self.log_tail = []

        d = os.path.join(os.path.dirname(os.path.abspath(__file__)), cfg.get("data_dir", "data"))
        os.makedirs(d, exist_ok=True)
        self.data_dir = d
        self.store = EventStore(os.path.join(d, "events.db"))
        self.node_log = open(os.path.join(d, "node_a.log"), "a", encoding="utf-8")
        self.rx_csv = open(os.path.join(d, "rx_log.csv"), "a", newline="", encoding="utf-8")
        self.rx_w = csv.writer(self.rx_csv)
        self.rpc_csv = open(os.path.join(d, "rpc_log.csv"), "a", newline="", encoding="utf-8")
        self.rpc_w = csv.writer(self.rpc_csv)

        self.link = NodeLink(na["port"], int(na.get("baud", 115200)), on_message=self.on_msg,
                             on_log=self.on_log, on_state=self.on_link)
        dcfg = DiagConfig.from_dict(cfg.get("diagnose"))
        if dcfg.model_path and not os.path.isabs(dcfg.model_path):
            dcfg.model_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), dcfg.model_path)
        self.diag = Diagnoser(dcfg)
        tk = cfg.get("tank") or {}
        self.tank_on = bool(tk.get("enabled", True))   # false: bo do the tich bon va tuoi theo mL, chi tuoi theo giay
        self.tank = Tank(os.path.join(d, "tank.json") if self.tank_on else None,
                         TankConfig.from_dict({k: v for k, v in tk.items() if k != "enabled"}), dcfg.d_max_mm, dcfg.dd_min)
        dcfg.d_max_mm = self.tank.d_max   # muc dau hut da hieu chuan (neu co)
        self.irr = Irrigation(self.link, self.diag, self.store, IrrigationConfig.from_dict(cfg.get("irrigation")),
                              on_result=self.on_result, on_phase=self.on_phase, tank=self.tank if self.tank_on else None)
        self.calib = Calibrator(self.tank, self.link, self.irr,
                                on_event=lambda kind, msg, level="info": self.event(kind, msg, level, self.dev_a),
                                on_dmax=self._set_dmax)
        prof = ci.get("profiles") or {}
        self.cloud = CoreIOTGateway(ci["host"], int(ci.get("port", 1883)), ci["gateway_token"],
                                    {self.dev_s: prof.get("sensor", "SI_Sensor"),
                                     self.dev_a: prof.get("actuator", "SI_Actuator")},
                                    on_rpc=self.on_rpc, on_state=self.on_cloud)
        self.start_cloud = start_cloud
        log.info("Chan doan: %s", "cay quyet dinh " + dcfg.model_path if self.diag.model else "nguong 3 sigma")

    def start(self):
        self.link.start()
        if self.start_cloud:
            self.cloud.start()
        threading.Thread(target=self._watchdog, daemon=True, name="watchdog").start()

    def stop(self):
        self.link.stop()
        if self.start_cloud:
            self.cloud.stop()

    def _set_dmax(self, d):
        """Muc can moi (dau hut): Gateway chan doan theo muc nay, Node A khoa bom theo muc nay."""
        self.diag.cfg.d_max_mm = d

        def send():
            try:
                a = self.link.send("dmax", timeout=3.0, mm=d)
                if not a.get("ok"):
                    log.warning("Node A khong nhan dmax %.0f: %s", d, a.get("err"))
            except (TimeoutError, ConnectionError) as e:
                log.warning("Khong gui duoc dmax: %s", e)
        threading.Thread(target=send, daemon=True).start()

    def event(self, kind, msg, level="info", device=None, data=None):
        log.info("[EVENT] %s %s", kind, msg)
        self.store.add_event(kind, msg, level, device, data)

    # ------------------------------------------------------------ Node A
    def on_log(self, line):
        self.node_log.write(time.strftime("%H:%M:%S ") + line + "\n")
        self.node_log.flush()
        with self.lock:
            self.log_tail.append(line)
            del self.log_tail[:-40]

    def on_link(self, connected):
        self.event("node_a_link", "Node A " + ("ket noi" if connected else "MAT ket noi USB"),
                   "info" if connected else "warn", self.dev_s)
        if connected:
            self.cloud.connect_device(self.dev_s)
            threading.Thread(target=self._ask_hello, daemon=True).start()
        else:
            self.cloud.disconnect_device(self.dev_s)
            self.cloud.disconnect_device(self.dev_a)

    def _ask_hello(self):
        """Hoi phien ban firmware ngay khi mo cong (khong cho dong hello 60 s/lan)."""
        time.sleep(0.5)
        try:
            self.link.send("hello", timeout=2.0)
        except (TimeoutError, ConnectionError, OSError):
            pass

    def on_msg(self, m):
        self.last_rx = time.time()
        t = m.get("t")
        if t == "data":
            self._on_data(m)
        elif t == "act":
            self._on_act(m)
        elif t == "manual":
            self.irr.note_manual()
            self.event("manual", f"Lenh tay tu {m.get('src')}: {m.get('cmd')} {m.get('arg') or ''} -> "
                       f"{'ok' if m.get('ok') else 'loi'}", "info", self.dev_a, m)
        elif t == "hello":
            with self.lock:
                self.info = {k: m.get(k) for k in ("fw_title", "fw_version", "mac", "dmax")}
            want = self.tank.d_max if self.tank_on else self.diag.cfg.d_max_mm
            if (self.tank.d_cut or not self.tank_on) and m.get("dmax") is not None and abs(m["dmax"] - want) > 0.5:
                self._set_dmax(want)   # Node A moi nap / xoa NVS / doi config: gui lai muc can
            self.cloud.publish_attributes(self.dev_s, {"fw_title_running": m.get("fw_title"),
                                                       "fw_version_running": m.get("fw_version")})
        elif t == "ack" and "bench" in m:
            self.event("espnow_bench", json.dumps(m["bench"]), "info", self.dev_a, m["bench"])

    def _on_data(self, m):
        now = time.time()
        ts = int(now * 1000)
        self.rx_w.writerow([m.get("seq"), ts])
        self.rx_csv.flush()
        with self.lock:
            prev_tank = self.data.get("tank_ok")
            prev_err = self.data.get("err") or 0
            self.data = dict(m, ts=now)
        self.irr.note_tank(m.get("tank_ok"), bool((m.get("err") or 0) & 1), m.get("dist_mm"), m.get("soil"))
        vals = {k: m.get(k) for k in SENSOR_KEYS}
        v = self.tank.volume(m.get("dist_mm"))
        if v is not None:   # bon da hieu chuan: so mL con lai tren muc hut
            vals.update(water_ml=round(v), water_pct=round(100 * v / self.tank.capacity()))
        self.cloud.publish_telemetry(self.dev_s, vals, ts)
        # loi sieu am cung lam tank_ok = 0: khong bao nham "bon can" (da co su kien loi cam bien ben duoi)
        if prev_tank is not None and prev_tank != m.get("tank_ok") and not ((m.get("err") or 0) | prev_err) & 1:
            self.event("tank", "Bon CAN (khoa bom)" if not m.get("tank_ok") else "Bon co nuoc lai",
                       "fault" if not m.get("tank_ok") else "info", self.dev_s, {"dist_mm": m.get("dist_mm")})
        err = m.get("err") or 0
        if (err & 3) != (prev_err & 3):
            self.event("sensor", f"Loi cam bien err={err}" if err & 3 else "Cam bien binh thuong lai",
                       "fault" if err & 3 else "info", self.dev_s, {"err": err})
        self._on_act({"pump": m.get("pump"), "fan": m.get("fan"), "link_b": m.get("link_b"), "src": "data"})

    def _on_act(self, m):
        with self.lock:
            prev = dict(self.act)
            self.act = {"pump": int(bool(m.get("pump"))), "fan": int(bool(m.get("fan"))),
                        "link_b": int(bool(m.get("link_b")))}
        if self.act["pump"] and not prev.get("pump"):
            self.irr.note_pump(True, m.get("src"))
        if self.act["link_b"] != prev.get("link_b"):
            if self.act["link_b"]:
                self.cloud.connect_device(self.dev_a)
                self.event("node_b", "Node B ket noi lai", "info", self.dev_a)
            else:
                self.cloud.disconnect_device(self.dev_a)
                self.event("node_b", "Node B MAT ket noi (ESP-NOW > 15 s)", "warn", self.dev_a)
        if self.act["link_b"] and (self.act != prev or m.get("src") == "data"):
            self.cloud.publish_telemetry(self.dev_a, self._act_values())

    def _act_values(self):
        return {"pump": self.act["pump"], "fan": self.act["fan"], "link_b": self.act["link_b"],
                "auto_mode": int(self.irr.auto), "fault_lock": int(self.irr.locked), "phase": self.irr.phase}

    # --------------------------------------------------------- chu ky tuoi
    def on_phase(self, p):
        self.cloud.publish_telemetry(self.dev_a, {"phase": p})

    def on_result(self, c):
        lab = c["result"]
        vals = {"irrigation_result": lab, "delta_d_mm": c.get("dd"), "delta_soil": c.get("dm"),
                "d0": c.get("d0"), "m0": c.get("m0"), "cycle_s": c.get("cycle_s"), "diag_by": c.get("by"),
                "fault_lock": int(c.get("locked")), "phase": "idle",
                "ml_plan": c.get("ml_plan"), "ml_real": c.get("ml_real")}
        self.cloud.publish_telemetry(self.dev_a, vals)
        level = "info" if lab == "OK" else ("warn" if lab == "INCONCLUSIVE" else "fault")
        self.event("cycle", f"Chu ky #{c['id']} ({c['src']}): {lab} - {c['reason']}", level, self.dev_a,
                   {k: c.get(k) for k in ("id", "dd", "dm", "d0", "m0", "by")})
        if c.get("locked") and lab != "OK":
            self.event("fault_lock", "Hai lan loi lien tiep -> dung tuoi tu dong, cho 'Xoa loi'", "fault", self.dev_a)

    # ---------------------------------------------------------------- RPC
    def on_rpc(self, device, method, params):
        t0 = time.time()
        try:
            r = self._rpc(device, method or "", params)
        except TimeoutError as e:
            r = {"error": "timeout", "detail": str(e)}
        except ConnectionError as e:
            r = {"error": "node_a_offline", "detail": str(e)}
        except (ValueError, TypeError) as e:
            r = {"error": "bad_params", "detail": str(e)}
        self.rpc_w.writerow([int(t0 * 1000), device, method, json.dumps(params), json.dumps(r),
                             round((time.time() - t0) * 1000, 1)])
        self.rpc_csv.flush()
        return r

    def _rpc(self, device, method, params):
        m = method.lower()
        p = params if isinstance(params, dict) else {}
        if m == "readnow":
            if device == self.dev_a:
                with self.lock:
                    return dict(self.act, phase=self.irr.phase, last_result=(self.irr.last or {}).get("result"))
            t0 = time.time()
            d = self.link.send("readNow", timeout=self.readnow_timeout)
            out = {k: d.get(k) for k in SENSOR_KEYS}
            out["gateway_ms"] = round((time.time() - t0) * 1000)
            return out
        if m == "getfwversion":
            with self.lock:
                return f"{self.info.get('fw_title')} {self.info.get('fw_version')}"
        if m in ("water", "planwater", "gettank") and not self.tank_on and p.get("ml") is not None:
            return {"accepted": False, "reason": "tuoi_ml_tat"}
        if m == "water":   # {"sec": 5} hoac {"ml": 150} (bon da hieu chuan)
            r = self.irr.request(p.get("sec"), p.get("src", "user"), p.get("ml"))
            if not r["accepted"] and not (p.get("src") == "rule" and r["reason"] in ("busy", "rest")):
                self.event("water_reject", f"Tu choi tuoi ({p.get('src', 'user')}): {r['reason']}", "info", self.dev_a, r)
            return r
        if m == "planwater":   # xem truoc: {"ml": 150} -> so giay, so dot, mL con lai
            return self.tank.plan(float(p.get("ml", 0)), self.irr.d_now)
        if m == "gettank":
            with self.lock:
                d = self.data.get("dist_mm")
            s = self.tank.summary(d, self.data.get("soil"))
            return {k: s[k] for k in ("ready", "ml_now", "pct", "capacity", "q", "t0", "suggest_ml")}
        if m == "stoppump":
            ack = self.irr.stop()
            return {"pump": int(bool(ack.get("pump"))), "ok": bool(ack.get("ok"))}
        if m in ("setfan", "setstatefan"):
            on = to_bool(params)
            if p.get("src") == "rule" and not self.irr.auto:
                return {"accepted": False, "reason": "manual_mode"}
            ack = self.link.send("fan", timeout=self.cmd_timeout, state=on)
            if not ack.get("ok"):
                return {"error": ack.get("err", "fan_failed")}
            self._on_act({"pump": ack.get("pump"), "fan": ack.get("fan"), "link_b": 1, "src": "ack"})
            return bool(ack.get("fan"))
        if m in ("getfan", "getstatefan"):
            return bool(self.act.get("fan"))
        if m == "getstatepump":
            return bool(self.act.get("pump"))
        if m in ("setmode", "setstatemode"):
            self.irr.auto = to_bool(params, "auto")
            self.cloud.publish_attributes(self.dev_a, {"auto_mode": self.irr.auto})
            self.cloud.publish_telemetry(self.dev_a, {"auto_mode": int(self.irr.auto)})
            self.event("mode", "Che do " + ("TU DONG" if self.irr.auto else "TAY"), "info", self.dev_a)
            return {"auto": self.irr.auto} if m == "setmode" else self.irr.auto
        if m in ("getmode", "getstatemode"):
            return self.irr.auto
        if m == "clearfault":
            self.irr.clear_fault()
            self.cloud.publish_telemetry(self.dev_a, {"fault_lock": 0})
            return {"fault_lock": False}
        if m == "otacheck":
            return {"ok": bool(self.link.send("otaCheck", timeout=self.cmd_timeout).get("ok"))}
        return {"error": f"unknown method {method}"}

    def on_cloud(self, connected):
        self.event("coreiot", "CoreIOT " + ("ket noi" if connected else "MAT ket noi"),
                   "info" if connected else "warn")
        if connected and not self.act.get("link_b"):
            self.cloud.disconnect_device(self.dev_a)

    def _watchdog(self):
        """Node A con mo cong nhung im lang > 60 s (treo) -> bao offline."""
        silent = False
        while True:
            time.sleep(5)
            q = self.link.connected and self.last_rx and time.time() - self.last_rx > 60
            if q and not silent:
                self.event("node_a_silent", "Node A im lang > 60 s", "warn", self.dev_s)
                self.cloud.disconnect_device(self.dev_s)
            elif silent and not q:
                self.cloud.connect_device(self.dev_s)
            silent = bool(q)

    def snapshot(self):
        with self.lock:
            return {"now": time.time(), "coreiot": self.cloud.connected,
                    "node_a": {"link": self.link.connected, **self.info,
                               "age_s": round(time.time() - self.last_rx, 1) if self.last_rx else None},
                    "data": self.data, "act": self.act, "phase": self.irr.phase, "auto": self.irr.auto,
                    "locked": self.irr.locked, "faults": self.irr.faults, "last": self.irr.last,
                    "collect": self.irr.cfg.collect_mode, "label": self.irr.label, "session": self.irr.cfg.session,
                    "diag": "tree" if self.diag.model else "rule", "rpc": list(self.cloud.rpc_log)[-8:],
                    "tank": self.tank.summary(self.data.get("dist_mm"), self.data.get("soil")), "tank_on": self.tank_on,
                    "calib": self.calib.status(),
                    "log": self.log_tail[-20:]}


def main():
    ap = argparse.ArgumentParser(description="IoT Gateway tuoi cay")
    ap.add_argument("-c", "--config", default="config.yaml")
    ap.add_argument("--no-cloud", action="store_true", help="khong ket noi CoreIOT (thu local)")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S")
    with open(a.config, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if "DAN_TOKEN" in str(cfg["coreiot"].get("gateway_token")) and not a.no_cloud:
        raise SystemExit("Chua dien gateway_token trong config.yaml")
    gw = Gateway(cfg, start_cloud=not a.no_cloud)
    gw.start()
    from web import create_app
    w = cfg.get("web", {})
    log.info("Web local: http://localhost:%s  (nhat ky: /events)", w.get("port", 8080))
    create_app(gw).run(host=w.get("host", "0.0.0.0"), port=int(w.get("port", 8080)), threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
