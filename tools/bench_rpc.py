"""
bench_rpc.py - do do tre RPC hai chieu THAT qua CoreIOT (Chuong 4 #2, #3): may tinh -> CoreIOT REST -> MQTT ->
Gateway -> Node A (-> ESP-NOW -> Node B) -> tra loi nguoc lai.
  POST /api/auth/login, GET /api/tenant/devices?deviceName=..., POST /api/rpc/twoway/{deviceId}
Mat khau KHONG ghi trong file: script hoi bang getpass hoac doc bien moi truong COREIOT_PASS.
  python tools/bench_rpc.py --user <email> --device SI-Sensor --method readNow -n 20
  python tools/bench_rpc.py --user <email> --device SI-Actuator --method setStateFan --toggle -n 20
Ket qua tung lan ghi vao docs/measurements_rpc.csv; in min / trung binh / p95 / max.
Do tre "bam nut -> relay dong" (#2) van phai quay video 60 fps theo dac ta; so o day la do tre phan mem.
"""
import argparse
import csv
import getpass
import json
import os
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))


def call(base, path, body=None, jwt=None, method=None, timeout=15):
    req = urllib.request.Request(base + path, method=method or ("POST" if body is not None else "GET"))
    req.add_header("Content-Type", "application/json")
    if jwt:
        req.add_header("X-Authorization", "Bearer " + jwt)
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(req, data, timeout=timeout) as r:
        txt = r.read().decode()
        return json.loads(txt) if txt else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://app.coreiot.io")
    ap.add_argument("--user", required=True)
    ap.add_argument("--device", required=True)
    ap.add_argument("--device-id", help="bo qua tra cuu theo ten (dung khi tai khoan khong phai tenant)")
    ap.add_argument("--method", default="readNow")
    ap.add_argument("--params", default="{}", help="JSON, vd true hoac {\"value\":35}")
    ap.add_argument("--toggle", action="store_true", help="dao params true/false moi lan (cho setStateFan)")
    ap.add_argument("-n", type=int, default=20)
    ap.add_argument("--gap", type=float, default=2.0, help="giay giua 2 lan goi")
    a = ap.parse_args()

    pw = os.environ.get("COREIOT_PASS") or getpass.getpass("Mat khau CoreIOT: ")
    jwt = call(a.base, "/api/auth/login", {"username": a.user, "password": pw})["token"]
    dev_id = a.device_id
    if not dev_id:
        d = call(a.base, "/api/tenant/devices?deviceName=" + urllib.parse.quote(a.device), jwt=jwt)
        dev_id = d["id"]["id"]
    print(f"Device {a.device} id={dev_id}")

    params = json.loads(a.params)
    out = os.path.join(HERE, "..", "docs", "measurements_rpc.csv")
    new = not os.path.exists(out)
    f = open(out, "a", newline="", encoding="utf-8")
    w = csv.writer(f)
    if new:
        w.writerow(["time", "device", "method", "params", "ok", "rtt_ms", "response"])
    rtts, fails = [], 0
    for i in range(a.n):
        p = (i % 2 == 0) if a.toggle else params
        t0 = time.perf_counter()
        try:
            resp = call(a.base, f"/api/rpc/twoway/{dev_id}", {"method": a.method, "params": p, "timeout": 5000}, jwt)
            ok = not (isinstance(resp, dict) and "error" in resp)
        except urllib.error.HTTPError as e:
            resp, ok = f"HTTP {e.code}", False
        except Exception as e:
            resp, ok = str(e), False
        ms = (time.perf_counter() - t0) * 1000
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), a.device, a.method, json.dumps(p), int(ok), round(ms, 1),
                    json.dumps(resp, ensure_ascii=False)])
        f.flush()
        print(f"{i + 1:3d}/{a.n} {'OK ' if ok else 'LOI'} {ms:7.1f} ms  {resp}")
        if ok:
            rtts.append(ms)
        else:
            fails += 1
        time.sleep(a.gap)
    f.close()
    if rtts:
        rtts.sort()
        p95 = rtts[min(len(rtts) - 1, int(round(0.95 * (len(rtts) - 1))))]
        print(f"\n{a.method} tren {a.device}: thanh cong {len(rtts)}/{a.n}, min {rtts[0]:.0f} ms, "
              f"TB {statistics.mean(rtts):.0f} ms, p95 {p95:.0f} ms, max {rtts[-1]:.0f} ms")
        print(f"Dat yeu cau < 2 s: {sum(r < 2000 for r in rtts)}/{a.n} lan")
    print(f"Ghi chi tiet vao {out}")


if __name__ == "__main__":
    main()
