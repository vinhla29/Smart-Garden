"""
collect.py - xuat cac chu ky tuoi da gan nhan that tu SQLite cua Gateway ra ai/dataset/cycles.csv. T09

Cach thu (dac ta 6.5): tren web Gateway chon "Nhan that" + "Buoi", bat che do thu, gay loi THAT theo bang
(rut nguon bom, chuyen ong sang coc khac, dat vat duoi sieu am, ...) roi bam "Tuoi 5 s". Moi nhan >= 25 chu ky
de train, them >= 10 chu ky moi nhan o BUOI KHAC de test.
  python ai/collect.py --db gateway/data/events.db
"""
import argparse
import csv
import os
import sqlite3

HERE = os.path.dirname(os.path.abspath(__file__))
LABELS = ("OK", "NO_FLOW", "MISDIRECTED", "EXTERNAL")
COLS = ["id", "ts_start", "session", "label", "dd", "dm", "t_pump", "d0", "m0", "d_sd", "result", "by"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.path.join(HERE, "..", "gateway", "data", "events.db"))
    ap.add_argument("--out", default=os.path.join(HERE, "dataset", "cycles.csv"))
    a = ap.parse_args()
    db = sqlite3.connect(a.db)
    db.row_factory = sqlite3.Row
    rows = [dict(r) for r in db.execute(
        "SELECT * FROM cycles WHERE label IN (?,?,?,?) AND dd IS NOT NULL AND dm IS NOT NULL ORDER BY id", LABELS)]
    # chu ky bi luat bao ve chan (INCONCLUSIVE, TANK_EMPTY, SENSOR_FAULT) khong dua vao mo hinh (dac ta 6.5)
    rows = [r for r in rows if r["result"] in LABELS]
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"Da ghi {len(rows)} chu ky -> {a.out}")
    cnt = {}
    for r in rows:
        cnt.setdefault(r["session"] or "-", {}).setdefault(r["label"], 0)
        cnt[r["session"] or "-"][r["label"]] += 1
    for s, c in cnt.items():
        print(f"  buoi {s}: " + ", ".join(f"{k}={c.get(k, 0)}" for k in LABELS))


if __name__ == "__main__":
    main()
