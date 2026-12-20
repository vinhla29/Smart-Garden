"""
bench_latency.py - Chuong 4 #1: tre cam bien -> dashboard. Chay tren CHINH may Gateway (cung dong ho).
Gateway dong dau ts = luc nhan mau tu Node A; script nay dang ky WebSocket telemetry cua CoreIOT (cung kenh
dashboard dung) va ghi thoi diem nhan. Tre = luc nhan qua WebSocket - ts.
  pip install websocket-client
  python tools/bench_latency.py --user <email> --device SI-Sensor -n 30
Ket qua ghi vao docs/measurements_latency.csv.
"""
import argparse
import csv
import getpass
import json
import os
import statistics
import time
import urllib.parse
import urllib.request

import websocket

HERE = os.path.dirname(os.path.abspath(__file__))


def rest(base, path, body=None, jwt=None):
    req = urllib.request.Request(base + path, method="POST" if body is not None else "GET")
    req.add_header("Content-Type", "application/json")
    if jwt:
        req.add_header("X-Authorization", "Bearer " + jwt)
    with urllib.request.urlopen(req, json.dumps(body).encode() if body is not None else None, timeout=15) as r:
        return json.loads(r.read().decode())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://app.coreiot.io")
    ap.add_argument("--user", required=True)
    ap.add_argument("--device", default="SI-Sensor")
    ap.add_argument("--key", default="soil")
    ap.add_argument("-n", type=int, default=30)
    a = ap.parse_args()
    pw = os.environ.get("COREIOT_PASS") or getpass.getpass("Mat khau CoreIOT: ")
    jwt = rest(a.base, "/api/auth/login", {"username": a.user, "password": pw})["token"]
    dev = rest(a.base, "/api/tenant/devices?deviceName=" + urllib.parse.quote(a.device), jwt=jwt)["id"]["id"]
    ws_url = a.base.replace("https://", "wss://").replace("http://", "ws://") + "/api/ws/plugins/telemetry?token=" + jwt
    ws = websocket.create_connection(ws_url, timeout=60)
    ws.send(json.dumps({"tsSubCmds": [{"entityType": "DEVICE", "entityId": dev, "scope": "LATEST_TELEMETRY",
                                       "keys": a.key, "cmdId": 1}]}))
    out = os.path.join(HERE, "..", "docs", "measurements_latency.csv")
    new = not os.path.exists(out)
    f = open(out, "a", newline="", encoding="utf-8")
    w = csv.writer(f)
    if new:
        w.writerow(["time", "device", "key", "ts_gateway_ms", "recv_ms", "delay_ms"])
    delays, first = [], True
    while len(delays) < a.n:
        msg = json.loads(ws.recv())
        recv = int(time.time() * 1000)
        pts = (msg.get("data") or {}).get(a.key)
        if not pts:
            continue
        if first:          # ban tin dau la gia tri cu (snapshot) -> bo
            first = False
            continue
        ts = int(pts[0][0])
        d = recv - ts
        delays.append(d)
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), a.device, a.key, ts, recv, d])
        f.flush()
        print(f"{len(delays):3d}/{a.n}  tre {d} ms")
    f.close()
    print(f"\nTB {statistics.mean(delays):.0f} ms, min {min(delays)} ms, max {max(delays)} ms; "
          f"< 3 s: {sum(x < 3000 for x in delays)}/{len(delays)}")


if __name__ == "__main__":
    main()
