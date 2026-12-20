"""Kiem thu code ai/train.py voi du lieu TU SINH trong thu muc tam (chi de kiem code, khong phai so lieu bao cao)."""
import csv
import json
import os
import random
import sys

import pytest

pytest.importorskip("sklearn")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "ai"))


def fake_rows(n, session, rng):
    mean = {"OK": (10, 6), "NO_FLOW": (0, 0), "MISDIRECTED": (10, 0), "EXTERNAL": (0, 6)}
    rows = []
    for lab, (dd, dm) in mean.items():
        for _ in range(n):
            rows.append({"session": session, "label": lab, "dd": dd + rng.gauss(0, 1), "dm": dm + rng.gauss(0, 0.7),
                         "t_pump": 5, "d0": 80 + rng.gauss(0, 10), "m0": 30 + rng.gauss(0, 5)})
    return rows


def test_train_xuat_cay_gateway_doc_duoc(tmp_path):
    import train
    from diagnose import TreeModel
    rng = random.Random(0)
    rows = fake_rows(25, "b1", rng) + fake_rows(10, "b2", rng)
    p = tmp_path / "cycles.csv"
    with open(p, "w", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    m_rule, m_tree = train.main(["--data", str(p), "--test-sessions", "b2", "--dd-min", "3", "--dm-min", "2",
                                 "--out", str(tmp_path / "model")])
    assert m_tree["accuracy"] > 0.9 and m_rule["accuracy"] > 0.9
    assert sum(map(sum, m_tree["confusion"])) == 40
    tree = TreeModel.load(tmp_path / "model" / "tree.json")
    assert tree.predict({"dd": 10, "dm": 6, "t_pump": 5, "d0": 80, "m0": 30}) == "OK"
    assert tree.predict({"dd": 0, "dm": 0, "t_pump": 5, "d0": 80, "m0": 30}) == "NO_FLOW"
    assert json.loads((tmp_path / "model" / "metrics.json").read_text())["meta"]["n_test"] == 40
