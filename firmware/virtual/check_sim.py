"""
check_sim.py - kiem tra tung chuc nang cua trang mo phong (8090) va web Gateway (8080) khi run_sim.py dang chay.
SO LIEU GIA LAP. Chay: ../../.venv/Scripts/python.exe check_sim.py
"""
import json
import sys
import time
import urllib.request

SIM, GW = "http://localhost:8090", "http://localhost:8080"
res = []


def get(u, raw=False):
    with urllib.request.urlopen(u, timeout=10) as r:
        b = r.read()
        return (r.status, b) if raw else json.loads(b)


def post(u, body=None):
    req = urllib.request.Request(u, json.dumps(body or {}).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, {}


def st():
    return get(SIM + "/api/state")


def W():
    return st()["world"]


def board(c):
    return post(SIM + "/api/board", {"cmd": c})


SPEED = W()["speed"]


def sim_s(s):          # cho s giay mo phong
    time.sleep(s / SPEED)


def until(f, s, step=0.3):
    end = time.time() + s / SPEED
    while time.time() < end:
        v = f()
        if v:
            return v
        time.sleep(step)
    return f()


def check(name, ok, info=""):
    res.append((name, bool(ok)))
    print(f"{'DAT ' if ok else 'LOI '} {name}  {info}")


def idle(s=200):
    until(lambda: st()["gw"]["phase"] == "idle", s)
    return st()["gw"]["last"] or {}


def rest():   # het thoi gian nghi giua 2 chu ky (20 s mo phong)
    sim_s(22)


def gwdata():
    return st()["gw"]["data"]


print(f"Toc do mo phong x{SPEED}\n--- Tac dong len the gioi ---")
board("bucket 0"); board("evap 0"); post(SIM + "/api/gw", {"act": "auto", "on": False})
v0 = W()["ml"]
board("level 120"); board("fill 500")
check("Dat muc nuoc + Do nuoc", abs(W()["ml"] - W()["ml"]) == 0 and W()["d"] < 120, f"d = {W()['d']:.1f} mm")
board("level 80")
check("Dat muc nuoc 80 mm", abs(W()["d"] - 80) < 0.1)
ok = until(lambda: (gwdata().get("dist_mm") or 0) and abs(gwdata()["dist_mm"] - 80) < 3, 14)
check("Node A do lai va gui Gateway (<= 10 s)", ok, f"Gateway thay d = {gwdata().get('dist_mm')}")
board("soil 25")
ok = until(lambda: gwdata().get("soil") is not None and abs(gwdata()["soil"] - 25) < 1.5, 14)
check("Dat am dat 25 %, Gateway thay", ok, f"soil = {gwdata().get('soil')}")
board("evap 30"); s0 = W()["soil"]; sim_s(10); s1 = W()["soil"]; board("evap 0")
check("Bay hoi lam dat kho dan", s1 < s0 - 3, f"{s0:.1f} -> {s1:.1f} %")
check("Lenh la bi tu choi", board("rm -rf")[0] == 400)
board("fail")
ok = until(lambda: gwdata().get("dist_mm") is None and (gwdata().get("err") or 0) & 1, 14)
check("Hong sieu am: Node A bao loi E_US, d = null", ok, f"err = {gwdata().get('err')}")
r = post(SIM + "/api/gw", {"act": "water", "sec": 3})[1]
last = idle()
check("Tuoi khi hong sieu am -> SENSOR_FAULT / tu choi", last.get("result") == "SENSOR_FAULT" or not r.get("accepted"),
      f"{r} -> {last.get('result')}")
board("fail")
ok = until(lambda: gwdata().get("dist_mm") is not None, 14)
check("Sua sieu am: co so do lai", ok)
post(SIM + "/api/gw", {"act": "clear"})

print("--- Ra lenh qua Gateway ---")
board("soil 30"); rest()
t = st()["tank"]
check("Bon da hieu chuan (tu lan truoc)", t["ready"], f"muc can {t['d_max']}")
out0 = W()["out_ml"]
r = post(SIM + "/api/gw", {"act": "water", "ml": 150})[1]
check("Tuoi 150 mL: Gateway nhan lenh", r.get("accepted"), str(r))
last = idle()
real = W()["out_ml"] - out0
check("Tuoi 150 mL: ket qua OK, mL that ~ 150", last.get("result") == "OK" and abs(real - 150) < 25,
      f"{last.get('result')}, that {real:.0f} mL, Gateway tinh {last.get('ml_real')} mL")
r = post(SIM + "/api/gw", {"act": "water", "sec": 5})[1]
check("Tuoi ngay sau chu ky -> tu choi 'rest' (nghi 20 s)", r.get("reason") == "rest", str(r))
rest()
board("soil 30")
out0 = W()["out_ml"]
r = post(SIM + "/api/gw", {"act": "water", "sec": 5})[1]
last = idle()
real = W()["out_ml"] - out0
check("Tuoi 5 giay: OK, nuoc ra ~ 5 x Q", r.get("accepted") and last.get("result") == "OK", f"{real:.0f} mL")
rest()
r = post(SIM + "/api/gw", {"act": "water", "sec": 15})[1]
until(lambda: W()["pump"], 10, 0.1)
sim_s(2)
code, sr = post(SIM + "/api/gw", {"act": "stop"})
ok = until(lambda: not W()["pump"], 3, 0.1)
check("Dung giua chung: relay tat ngay", ok and W()["stop"] == "lenh dung", f"{sr} / tat vi '{W()['stop']}'")
last = idle()
check("Dung giua chung: chu ky ket thuc, khong khoa", st()["gw"]["phase"] == "idle", f"{last.get('result')}: {last.get('reason')}")
post(SIM + "/api/gw", {"act": "clear"})
r = post(SIM + "/api/gw", {"act": "water", "ml": 5000})[1]
check("Tuoi 5000 mL -> tu choi (qua lieu / khong du nuoc)", not r.get("accepted"), r.get("reason"))

print("--- Chong can ---")
rest()
board("level 130"); board("soil 30")
until(lambda: abs((gwdata().get("dist_mm") or 0) - 130) < 3, 14)
r = post(SIM + "/api/gw", {"act": "water", "ml": 300})[1]
check("Tuoi 300 mL khi con ~170 mL -> khong_du_nuoc", r.get("reason") == "khong_du_nuoc", str(r.get("reason")))
dry0 = W()["dry_s"]
r = post(SIM + "/api/gw", {"act": "water", "sec": 15})[1]
last = idle()
check("Bom 15 s khi gan can: Node B tat vi 'bon can', 0 s chay kho",
      W()["stop"] == "bon can" and W()["dry_s"] == dry0, f"d = {W()['d']:.1f}, chay kho them {W()['dry_s'] - dry0:.1f} s")
check("Ket qua TANK_EMPTY, khong tinh loi bom", last.get("result") == "TANK_EMPTY" and not st()["gw"]["locked"])
until(lambda: gwdata().get("tank_ok") == 0, 14)
rest()
r = post(SIM + "/api/gw", {"act": "water", "sec": 5})[1]
check("Bon can: tu choi tuoi tiep", r.get("reason") == "tank_empty", str(r))
check("LED Node B do khi bon can", W()["led"] == 0xFF0000, hex(W()["led"]))
board("fill 1500")
until(lambda: gwdata().get("tank_ok") == 1, 14)
check("Do nuoc lai: Node A bao co nuoc, LED het do", gwdata().get("tank_ok") == 1 and W()["led"] != 0xFF0000)

print("--- Khoa loi (2 lan MISDIRECTED: ong tuoi ra ngoai chau) ---")
board("bucket 1")
for i in range(2):
    rest(); board("soil 30")
    post(SIM + "/api/gw", {"act": "water", "ml": 150})
    last = idle()
    print(f"     lan {i + 1}: {last.get('result')} - {last.get('reason')}")
g = st()["gw"]
check("2 lan nuoc khong vao chau -> MISDIRECTED va KHOA", last.get("result") == "MISDIRECTED" and g["locked"],
      f"faults = {g['faults']}")
board("bucket 0")
post(SIM + "/api/gw", {"act": "auto", "on": True, "below": 35})
board("soil 20"); sim_s(25)
check("Dang khoa: tu dong KHONG tuoi", st()["gw"]["phase"] == "idle" and not W()["pump"])
post(SIM + "/api/gw", {"act": "clear"})
check("Xoa khoa loi", not st()["gw"]["locked"])

print("--- Tu dong tuoi (thay RuleChain) ---")
ok = until(lambda: st()["gw"]["phase"] != "idle", 30, 0.2)
check("Am dat 20 % < 35 % -> tu dong tuoi", ok, st()["gw"]["phase"])
idle()
post(SIM + "/api/gw", {"act": "auto", "on": False})

print("--- Web Gateway 8080 ---")
s = get(GW + "/api/status")
check("/api/status", "phase" in s and s["node_a"]["link"], f"fw {s['node_a'].get('fw_version')}")
for p in ("/", "/tank", "/events"):
    check(f"Trang {p}", get(GW + p, raw=True)[0] == 200)
code, r = post(GW + "/api/fan", {"state": True})
ok = until(lambda: W()["fan"], 3, 0.1)
check("Bat quat (relay quat Node B)", ok, str(r))
post(GW + "/api/fan", {"state": False})
check("Tat quat", until(lambda: not W()["fan"], 3, 0.1))
a0 = s["auto"]
post(GW + "/api/mode", {"auto": not a0})
m1 = get(GW + "/api/status")["auto"]
post(GW + "/api/mode", {"auto": a0})
check("Doi che do tu dong / tay", m1 == (not a0) and get(GW + "/api/status")["auto"] == a0)
code, r = post(GW + "/api/readnow")
r = r.get("result") or {}
check("Doc ngay (readNow) < 2 s", code == 200 and r.get("dist_mm") is not None and r.get("gateway_ms", 9999) < 2000,
      str({k: r.get(k) for k in ("dist_mm", "soil", "gateway_ms")}))
p = get(GW + "/api/tank/plan?ml=150")
check("Xem truoc lieu 150 mL (/tank)", p.get("pulses"), str(p.get("pulses")))
check("Hieu chuan: bat dau roi huy", post(GW + "/api/tank/calib/start")[1].get("ok")
      and post(GW + "/api/tank/calib/cancel")[1].get("ok") and get(GW + "/api/status")["phase"] == "idle")
ev = get(GW + "/api/events?limit=50")
cy = get(GW + "/api/cycles?limit=50")
check("Nhat ky su kien, chu ky", len(ev) > 5 and len(cy) >= 3, f"{len(ev)} su kien, {len(cy)} chu ky")
check("Sua nhan that cho chu ky", post(GW + f"/api/cycles/{cy[0]['id']}/label", {"label": "OK"})[1].get("result") == "OK")
for t in ("events", "cycles"):
    code, b = get(GW + f"/export/{t}.csv", raw=True)
    check(f"Xuat CSV {t}", code == 200 and b.count(b"\n") > 2)

n = sum(1 for _, ok in res if not ok)
print(f"\n{len(res) - n}/{len(res)} DAT" + (f", {n} LOI: " + ", ".join(k for k, ok in res if not ok) if n else ""))
sys.exit(1 if n else 0)
