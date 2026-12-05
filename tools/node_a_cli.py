"""
node_a_cli.py - gui lenh truc tiep toi Node A qua USB khi lap rap, hieu chuan, do dac (TAT Gateway truoc vi cung cong COM).

  python tools/node_a_cli.py COM5 monitor
  python tools/node_a_cli.py COM5 calibrate dry          # que am dat trong dat KHO
  python tools/node_a_cli.py COM5 calibrate wet          # dat vua tuoi bao hoa, cho 1 phut
  python tools/node_a_cli.py COM5 sigma -n 100           # 6.4: 100 mau khi mat nuoc yen -> sigma, 3 sigma
  python tools/node_a_cli.py COM5 readNow
  python tools/node_a_cli.py COM5 water --sec 5 | stop | fan on | fan off   (lenh tay, khong chan doan)
  python tools/node_a_cli.py COM5 bench -n 500 --hz 10 --dist 5    # Chuong 4 #4: mat goi ESP-NOW o 5 m
Ket qua sigma va bench ghi them vao docs/measurements_raw.csv (so do that, ghi ngay khi do).
"""
import argparse
import csv
import json
import os
import time

import serial

HERE = os.path.dirname(os.path.abspath(__file__))
RAW = os.path.join(HERE, "..", "docs", "measurements_raw.csv")


def open_port(port):
    # tat DTR/RTS TRUOC khi mo cong, neu khong YoloUNO bi reset moi lan mo
    s = serial.serial_for_url(port, baudrate=115200, timeout=0.2, do_not_open=True)
    s.dtr = False
    s.rts = False
    s.open()
    return s


def request(s, cmd, timeout, **p):
    cid = int(time.time()) % 100000
    s.write((json.dumps({"t": "cmd", "id": cid, "cmd": cmd, **p}) + "\n").encode())
    end, buf = time.time() + timeout, b""
    while time.time() < end:
        buf += s.read(512)
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            t = line.decode("utf-8", "replace").strip()
            if not t:
                continue
            if t.startswith("{"):
                m = json.loads(t)
                if m.get("id") == cid and m.get("t") in ("ack", "meas", "data"):
                    return m
            else:
                print("  " + t)
    raise TimeoutError(f"Khong co tra loi cho {cmd}")


def save(kind, **kw):
    new = not os.path.exists(RAW)
    with open(RAW, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["time", "kind", "data"])
        w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), kind, json.dumps(kw, ensure_ascii=False)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("port")
    ap.add_argument("cmd", choices=["monitor", "calibrate", "sigma", "readNow", "water", "stop", "fan", "bench"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("-n", type=int, default=100)
    ap.add_argument("--sec", type=int, default=5)
    ap.add_argument("--hz", type=int, default=10)
    ap.add_argument("--dist", type=float, help="khoang cach 2 board (m) khi bench")
    a = ap.parse_args()
    s = open_port(a.port)
    if a.cmd == "monitor":
        buf = b""
        while True:
            buf += s.read(512)
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                print(line.decode("utf-8", "replace").rstrip())
    elif a.cmd == "calibrate":
        print(request(s, "calibrate", 5, point=a.arg))
    elif a.cmd == "sigma":
        m = request(s, "measure", 5 + a.n * 0.2, n=a.n)
        print(m)
        if m.get("dist_sd") is not None:
            print(f"sigma sieu am = {m['dist_sd']:.2f} mm -> dd_min = 3 sigma = {3 * m['dist_sd']:.2f} mm")
        if m.get("soil_sd") is not None:
            print(f"sigma am dat  = {m['soil_sd']:.2f} %  -> dm_min = 3 sigma = {3 * m['soil_sd']:.2f} %")
        save("sigma", **m)
    elif a.cmd == "readNow":
        t0 = time.perf_counter()
        m = request(s, "readNow", 3)
        print(m, f"\n({(time.perf_counter() - t0) * 1000:.0f} ms qua USB)")
    elif a.cmd == "water":
        print(request(s, "water", 3, sec=a.sec))
    elif a.cmd == "stop":
        print(request(s, "stop", 3))
    elif a.cmd == "fan":
        print(request(s, "fan", 3, state=a.arg == "on"))
    elif a.cmd == "bench":
        m = request(s, "bench", a.n / a.hz * 1.5 + 10, n=a.n, hz=a.hz)
        print(m)
        save("espnow_bench", dist_m=a.dist, **m.get("bench", {}))


if __name__ == "__main__":
    main()
