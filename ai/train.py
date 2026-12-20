"""
train.py - train DecisionTreeClassifier (max_depth = 3) phan loai ket qua chu ky tuoi; so voi luat nguong 3 sigma. T09

  python ai/train.py --data ai/dataset/cycles.csv --test-sessions b3 --dd-min 3.0 --dm-min 2.0
Tap test = cac chu ky o buoi trong --test-sessions (thu o buoi KHAC). Dau vao: dd, dm, t_pump, d0, m0.
Ket qua: model/tree.json (Gateway doc), model/tree.txt (cac nguong cay hoc duoc), model/metrics.json
(ma tran nham lan, precision, recall cua ca luat lan cay tren tap test).
Ve ban chat cay hoc hai nguong tren dd va dm; gia tri cua no la nguong lay tu du lieu do that.
"""
import argparse
import csv
import json
import os
import sys

import numpy as np
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.tree import DecisionTreeClassifier, export_text

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "gateway"))
from diagnose import FEATURES, LABELS, rule  # noqa: E402

MIN_TRAIN, MIN_TEST = 25, 10


def load(path):
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in FEATURES:
            r[k] = float(r[k])
    return rows


def report(name, y, p):
    cm = confusion_matrix(y, p, labels=list(LABELS))
    pr, rc, f1, sup = precision_recall_fscore_support(y, p, labels=list(LABELS), zero_division=0)
    acc = float(np.mean(np.array(y) == np.array(p))) if y else 0.0
    print(f"\n== {name}: accuracy {acc:.3f} tren {len(y)} chu ky")
    print("thuc \\ du doan " + " ".join(f"{x[:6]:>7}" for x in LABELS))
    for lab, row in zip(LABELS, cm):
        print(f"{lab:>14} " + " ".join(f"{v:>7}" for v in row))
    for lab, a, b in zip(LABELS, pr, rc):
        print(f"  {lab:12} precision {a:.3f}  recall {b:.3f}")
    return {"accuracy": acc, "confusion": cm.tolist(), "labels": list(LABELS),
            "precision": dict(zip(LABELS, map(float, pr))), "recall": dict(zip(LABELS, map(float, rc))),
            "support": dict(zip(LABELS, map(int, sup)))}


def tree_to_json(clf):
    t = clf.tree_
    nodes = []
    for i in range(t.node_count):
        if t.children_left[i] == -1:
            nodes.append({"f": -1, "label": str(clf.classes_[int(np.argmax(t.value[i][0]))])})
        else:
            nodes.append({"f": int(t.feature[i]), "t": float(t.threshold[i]),
                          "l": int(t.children_left[i]), "r": int(t.children_right[i])})
    return {"features": list(FEATURES), "nodes": nodes}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=os.path.join(HERE, "dataset", "cycles.csv"))
    ap.add_argument("--test-sessions", required=True, help="cac buoi dung lam tap test, cach nhau dau phay")
    ap.add_argument("--dd-min", type=float, required=True, help="3 sigma sieu am (mm) tu hieu chuan")
    ap.add_argument("--dm-min", type=float, required=True, help="3 sigma am dat (%%) tu hieu chuan")
    ap.add_argument("--out", default=os.path.join(HERE, "model"))
    a = ap.parse_args(argv)

    rows = load(a.data)
    test_s = {s.strip() for s in a.test_sessions.split(",")}
    tr = [r for r in rows if r["session"] not in test_s]
    te = [r for r in rows if r["session"] in test_s]
    for name, part, need in (("train", tr, MIN_TRAIN), ("test", te, MIN_TEST)):
        cnt = {k: sum(r["label"] == k for r in part) for k in LABELS}
        print(f"{name}: {cnt}")
        if min(cnt.values()) < need:
            print(f"  CANH BAO: dac ta yeu cau >= {need} chu ky moi nhan cho tap {name}")
    if not tr or not te:
        raise SystemExit("Thieu du lieu train hoac test")

    X = lambda part: np.array([[r[k] for k in FEATURES] for r in part])
    y = lambda part: [r["label"] for r in part]
    clf = DecisionTreeClassifier(max_depth=3, random_state=0).fit(X(tr), y(tr))
    txt = export_text(clf, feature_names=list(FEATURES))
    print("\nCay quyet dinh:\n" + txt)

    m_rule = report("Luat nguong 3 sigma", y(te), [rule(r["dd"], r["dm"], a.dd_min, a.dm_min) for r in te])
    m_tree = report("Cay quyet dinh", y(te), list(clf.predict(X(te))))

    os.makedirs(a.out, exist_ok=True)
    tj = tree_to_json(clf)
    tj["meta"] = {"n_train": len(tr), "n_test": len(te), "test_sessions": sorted(test_s),
                  "train_accuracy": float(clf.score(X(tr), y(tr)))}
    with open(os.path.join(a.out, "tree.json"), "w", encoding="utf-8") as f:
        json.dump(tj, f, indent=1)
    with open(os.path.join(a.out, "tree.txt"), "w", encoding="utf-8") as f:
        f.write(txt)
    with open(os.path.join(a.out, "metrics.json"), "w", encoding="utf-8") as f:
        json.dump({"rule": dict(m_rule, dd_min=a.dd_min, dm_min=a.dm_min), "tree": m_tree, "meta": tj["meta"]}, f, indent=1)
    print(f"\nDa ghi {a.out}/tree.json, tree.txt, metrics.json")
    return m_rule, m_tree


if __name__ == "__main__":
    main()
