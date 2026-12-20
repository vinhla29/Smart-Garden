"""
demo_calib.py - Gateway THAT + 2 YoloUNO ao (firmware that): hieu chuan bon, tu tim dau hut, gui muc can xuong Node A,
roi thu tuoi theo mL va lenh bom 15 s khi bon gan can. SO LIEU GIA LAP, KHONG DUNG CHO BAO CAO.
  sh build.sh && ../../.venv/Scripts/python.exe demo_calib.py
"""
import os
import re
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "gateway"))
SPEED, PORT = 5.0, 7713
log = []


def pump_out(p):
    for line in p.stdout:
        line = line.rstrip()
        log.append(line)
        if re.search(r"BON\||TANK|TAT bom|BAT bom|dmax|Gateway", line):
            print("   vboard", line)


def board(cmd):
    vb.stdin.write(cmd + "\n")
    vb.stdin.flush()


def wait_idle(gw, t=60):
    time.sleep(0.5)
    end = time.time() + t
    while time.time() < end and (gw.irr.phase != "idle" or gw.calib.status().get("state") == "drain"):
        time.sleep(0.1)


vb = subprocess.Popen([os.path.join(HERE, "build", "vboard.exe"), "--speed", str(SPEED), "--port", str(PORT),
                       "--level", "60"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
threading.Thread(target=pump_out, args=(vb,), daemon=True).start()
time.sleep(1.0)

from main import Gateway   # noqa: E402

cfg = {"coreiot": {"host": "127.0.0.1", "port": 1, "gateway_token": "x",
                   "devices": {"sensor": "SI-Sensor", "actuator": "SI-Actuator"}},
       "node_a": {"port": f"socket://127.0.0.1:{PORT}"},
       "irrigation": {"time_scale": 1 / SPEED, "rest_s": 0},
       "diagnose": {"model_path": ""}, "tank": {"dose_max_ml": 1000},
       "data_dir": tempfile.mkdtemp()}
gw = Gateway(cfg, start_cloud=False)
gw.start()
end = time.time() + 15
while time.time() < end and gw.irr.d_now is None:
    time.sleep(0.1)
print(f"\n1) Gateway thay Node A ao: d = {gw.irr.d_now} mm, muc can dang dung {gw.tank.d_max:.0f} mm")

print("\n2) Hieu chuan: do 600 mL vao bon, Gateway xa tung buoc 3 s")
r = gw.calib.start()
assert r["ok"], r
board("fill 600")
gw.calib.poured(600)
wait_idle(gw, 120)
st = gw.calib.status()
print(f"   -> {st['state']}: {st['msg']}")
n_calib = len(log)
board("soil 30")                        # nuoc xa khi hieu chuan ra xo, khong vao chau
time.sleep(1.5)
print(f"   Gateway: d_cut = {gw.tank.d_cut}, chan doan dung d_max = {gw.diag.cfg.d_max_mm}")

print("\n3) Do lai 1000 mL, tuoi theo mL")
board("fill 1000")
time.sleep(2.5)
plan = gw.on_rpc("SI-Actuator", "planWater", {"ml": 200})
print(f"   planWater 200 mL: bom {plan.get('pulses')} s")
gw.on_rpc("SI-Actuator", "water", {"ml": 200})
wait_idle(gw)
c = gw.irr.last
print(f"   -> {c['result']}: du kien {c.get('ml_plan')} mL, that {c.get('ml_real')} mL")

print("\n4) Bon gan can (d = 130), lenh bom 15 s")
board("level 130")
time.sleep(2.5)
big = gw.on_rpc("SI-Actuator", "planWater", {"ml": 500})
print(f"   planWater 500 mL: {big.get('error')}")
gw.on_rpc("SI-Actuator", "water", {"sec": 15})
wait_idle(gw)
c = gw.irr.last
print(f"   -> {c['result']}: {c.get('reason')}")
board("stat")
time.sleep(1.0)
gw.stop()
vb.kill()
def dry(lines):
    return sum(float(x) for x in re.findall(r"relay bom TAT .*chay kho ([\d.]+) s", "\n".join(lines)))


print(f"\nChay kho: khi hieu chuan {dry(log[:n_calib]):.1f} s (1 lan, de tim dau hut), sau do {dry(log[n_calib:]):.1f} s")
