"""Kiem thu nhat ky SQLite va xuat CSV (N06)."""
import csv
import io

from events import EventStore


def test_events_and_export(tmp_path):
    s = EventStore(str(tmp_path / "e.db"))
    s.add_event("tank", "Bon CAN", "fault", "SI-Sensor", {"dist_mm": 160})
    s.add_event("mode", "Che do TAY")
    cid = s.add_cycle({"ts_start": 1.0, "ts_end": 80.0, "src": "rule", "t_pump": 5, "d0": 80, "d1": 90,
                       "m0": 30, "m1": 36, "dd": 10, "dm": 6, "result": "OK", "by": "rule", "reason": "x", "label": ""})
    s.set_label(cid, "OK")
    assert len(s.events()) == 2
    assert [e["kind"] for e in s.events(level="fault")] == ["tank"]
    assert s.cycles()[0]["label"] == "OK"
    buf = io.StringIO()
    assert s.export_csv("cycles", buf) == 1
    rows = list(csv.DictReader(io.StringIO(buf.getvalue())))
    assert rows[0]["result"] == "OK" and float(rows[0]["dd"]) == 10
    buf = io.StringIO()
    assert s.export_csv("events", buf) == 2
