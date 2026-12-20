"""
events.py - nhat ky su kien va chu ky tuoi bang SQLite, xuat CSV. N06

Bang events: moi su kien (loi tuoi, bon can, mat ket noi, lenh tay, doi che do...).
Bang cycles: moi chu ky tuoi (d0, d1, m0, m1, delta, ket qua, nhan that khi thu du lieu).
"""
from __future__ import annotations

import csv
import json
import sqlite3
import threading
import time

EVENT_COLS = ["id", "ts", "kind", "level", "device", "msg", "data"]
CYCLE_COLS = ["id", "ts_start", "ts_end", "src", "t_pump", "d0", "d1", "m0", "m1", "dd", "dm", "d_sd",
              "result", "by", "reason", "cycle_s", "label", "session", "ml_req", "ml_plan", "ml_real", "n_pulse"]
NEW_CYCLE_COLS = {"ml_req": "REAL", "ml_plan": "REAL", "ml_real": "REAL", "n_pulse": "INTEGER"}


class EventStore:
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT,"
                            " level TEXT, device TEXT, msg TEXT, data TEXT)")
            self.db.execute("CREATE TABLE IF NOT EXISTS cycles (id INTEGER PRIMARY KEY AUTOINCREMENT, ts_start REAL,"
                            " ts_end REAL, src TEXT, t_pump REAL, d0 REAL, d1 REAL, m0 REAL, m1 REAL, dd REAL, dm REAL,"
                            " d_sd REAL, result TEXT, by TEXT, reason TEXT, cycle_s REAL, label TEXT, session TEXT)")
            have = {r[1] for r in self.db.execute("PRAGMA table_info(cycles)")}
            for col, typ in NEW_CYCLE_COLS.items():   # file events.db cu: them cot tuoi theo mL
                if col not in have:
                    self.db.execute(f"ALTER TABLE cycles ADD COLUMN {col} {typ}")
            self.db.commit()

    def add_event(self, kind, msg, level="info", device=None, data=None, ts=None):
        with self.lock:
            cur = self.db.execute("INSERT INTO events (ts, kind, level, device, msg, data) VALUES (?,?,?,?,?,?)",
                                  (ts or time.time(), kind, level, device, msg,
                                   json.dumps(data, ensure_ascii=False) if data is not None else None))
            self.db.commit()
            return cur.lastrowid

    def add_cycle(self, c: dict):
        cols = [k for k in CYCLE_COLS if k != "id" and k in c]
        with self.lock:
            cur = self.db.execute(f"INSERT INTO cycles ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
                                  [c[k] for k in cols])
            self.db.commit()
            return cur.lastrowid

    def set_label(self, cycle_id, label):
        with self.lock:
            self.db.execute("UPDATE cycles SET label=? WHERE id=?", (label, cycle_id))
            self.db.commit()

    def events(self, limit=200, level=None, kind=None, since=None):
        q, args = "SELECT * FROM events WHERE 1=1", []
        if level:
            q += " AND level=?"
            args.append(level)
        if kind:
            q += " AND kind=?"
            args.append(kind)
        if since:
            q += " AND ts>=?"
            args.append(since)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            return [dict(r) for r in self.db.execute(q, args)]

    def cycles(self, limit=200):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM cycles ORDER BY id DESC LIMIT ?", (limit,))]

    def count(self, table="events", where="1=1"):
        with self.lock:
            return self.db.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}").fetchone()[0]

    def export_csv(self, table, f):
        cols = EVENT_COLS if table == "events" else CYCLE_COLS
        w = csv.writer(f)
        w.writerow(cols + ["time"])
        with self.lock:
            rows = list(self.db.execute(f"SELECT {','.join(cols)} FROM {table} ORDER BY id"))
        for r in rows:
            ts = r["ts"] if table == "events" else r["ts_start"]
            w.writerow(list(r) + [time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts)) if ts else ""])
        return len(rows)
