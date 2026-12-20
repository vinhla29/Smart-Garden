"""Kiem thu luat bao ve va bang 4 ket luan (dac ta 6.2, 6.3)."""
import json

import pytest

from diagnose import DiagConfig, Diagnoser, TreeModel, rule

CFG = DiagConfig(d_max_mm=150, m_sat=70, dd_min=3, dm_min=2, d_sd_max=5, min_ok=8)


@pytest.mark.parametrize("dd,dm,lab", [(10, 6, "OK"), (0.5, 0.2, "NO_FLOW"), (10, 0.5, "MISDIRECTED"),
                                       (0.3, 6, "EXTERNAL"), (3, 2, "OK"), (2.9, 1.9, "NO_FLOW")])
def test_rule_table(dd, dm, lab):
    assert rule(dd, dm, 3, 2) == lab


def test_pre_check():
    d = Diagnoser(CFG)
    assert d.pre_check({"dist_mm": 80, "soil": 30, "n_ok": 15}) is None
    assert d.pre_check({"dist_mm": 160, "soil": 30, "n_ok": 15})[0] == "TANK_EMPTY"
    assert d.pre_check({"dist_mm": None, "soil": 30, "n_ok": 0})[0] == "SENSOR_FAULT"
    assert d.pre_check({"dist_mm": 80, "soil": 30, "n_ok": 3})[0] == "SENSOR_FAULT"
    assert d.pre_check({"dist_mm": 80, "soil": None, "n_ok": 15})[0] == "SENSOR_FAULT"


def base(**kw):
    c = {"d0": 80, "d1": 90, "m0": 30, "m1": 36, "t_pump": 5, "d_sd": 0.5, "manual": False}
    c.update(kw)
    return c


def test_classify_guards_before_model():
    d = Diagnoser(CFG)
    assert d.classify(base())[:2] == ("OK", "rule")
    assert d.classify(base(d1=None))[0] == "SENSOR_FAULT"
    assert d.classify(base(m1=None))[0] == "SENSOR_FAULT"
    assert d.classify(base(manual=True))[0] == "INCONCLUSIVE"
    assert d.classify(base(m0=75, m1=80))[0] == "INCONCLUSIVE"
    assert d.classify(base(d_sd=8))[0] == "INCONCLUSIVE"
    assert d.classify(base(d1=80.5, m1=30.2))[0] == "NO_FLOW"


def test_tree_json(tmp_path):
    # cay tay: dd <= 4 ? (dm <= 3 ? NO_FLOW : EXTERNAL) : (dm <= 3 ? MISDIRECTED : OK)
    tree = {"features": ["dd", "dm", "t_pump", "d0", "m0"], "nodes": [
        {"f": 0, "t": 4.0, "l": 1, "r": 4},
        {"f": 1, "t": 3.0, "l": 2, "r": 3}, {"f": -1, "label": "NO_FLOW"}, {"f": -1, "label": "EXTERNAL"},
        {"f": 1, "t": 3.0, "l": 5, "r": 6}, {"f": -1, "label": "MISDIRECTED"}, {"f": -1, "label": "OK"}]}
    p = tmp_path / "tree.json"
    p.write_text(json.dumps(tree))
    m = TreeModel.load(p)
    assert m.predict({"dd": 10, "dm": 5, "t_pump": 5, "d0": 80, "m0": 30}) == "OK"
    assert m.predict({"dd": 1, "dm": 5, "t_pump": 5, "d0": 80, "m0": 30}) == "EXTERNAL"
    d = Diagnoser(DiagConfig(model_path=str(p)))
    lab, by, _ = d.classify(base(d1=90, m1=30.5))
    assert (lab, by) == ("MISDIRECTED", "tree")
