"""
run_sim.py - chay CA HE THONG khi chua co mach: 2 YoloUNO ao (firmware that) + Gateway that + trang quan sat.
SO LIEU GIA LAP, KHONG DUNG CHO BAO CAO.
  ../../.venv/Scripts/python.exe run_sim.py [--speed 1] [--cloud]
  -> http://localhost:8090  trang mo phong (bon ao, bom, dat, log tung node)
  -> http://localhost:8080  web Gateway (/tank bon 3D + hieu chuan, /events nhat ky)
--cloud: Gateway noi CoreIOT bang gateway/config.yaml (so lieu gia se hien tren dashboard CoreIOT).
"""
import argparse
import atexit
import collections
import json
import logging
import os
import subprocess
import sys
import threading
import time

import yaml
from flask import Flask, jsonify, request

HERE = os.path.dirname(os.path.abspath(__file__))
GW_DIR = os.path.normpath(os.path.join(HERE, "..", "..", "gateway"))
sys.path.insert(0, GW_DIR)

ap = argparse.ArgumentParser()
ap.add_argument("--speed", type=float, default=1.0, help="thoi gian chay nhanh hon x lan")
ap.add_argument("--cloud", action="store_true", help="noi CoreIOT that (gateway/config.yaml)")
ap.add_argument("--port", type=int, default=8090)
ap.add_argument("--level", type=float, default=60, help="mat nuoc luc dau, mm tu sieu am")
ap.add_argument("--data", default="data/sim", help="thu muc du lieu Gateway (trong gateway/); doi ten = bat dau lai tu dau")
a = ap.parse_args()

exe = os.path.join(HERE, "build", "vboard.exe")
if not os.path.exists(exe):
    raise SystemExit("Chua co build/vboard.exe: chay 'sh build.sh' trong firmware/virtual truoc")

# ---------------------------------------------------------------- YoloUNO ao
logs = {k: collections.deque(maxlen=80) for k in ("A", "B", "BON", "GW")}
world = {}
vb = subprocess.Popen([exe, "--speed", str(a.speed), "--port", "7712", "--level", str(a.level)],
                      stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1, encoding="utf-8")
atexit.register(vb.kill)
vlock = threading.Lock()


def board(cmd):
    with vlock:
        vb.stdin.write(cmd + "\n")
        vb.stdin.flush()


def read_board():
    for line in vb.stdout:
        line = line.rstrip()
        if line.startswith("@W "):
            world.update(json.loads(line[3:]))
            continue
        if "] " not in line or "|" not in line:
            continue
        t, rest = line.split("] ", 1)
        who, msg = rest.split("|", 1)
        who = who.strip() or "B"
        if '"t":"data"' in msg:
            continue
        logs.get(who if who in logs else "BON").append(f"{t.strip('[ ')} {msg.strip()}")


def poll_board():
    while vb.poll() is None:
        board("json")
        time.sleep(0.3)


threading.Thread(target=read_board, daemon=True).start()
threading.Thread(target=poll_board, daemon=True).start()
time.sleep(1.0)

# ---------------------------------------------------------------- Gateway that
from main import Gateway   # noqa: E402
from web import create_app   # noqa: E402


class Keep(logging.Handler):
    def emit(self, r):
        logs["GW"].append(time.strftime("%H:%M:%S ") + r.getMessage())


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s", datefmt="%H:%M:%S")
logging.getLogger().addHandler(Keep())
logging.getLogger("werkzeug").setLevel(logging.WARNING)

with open(os.path.join(GW_DIR, "config.example.yaml"), encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
if a.cloud:
    with open(os.path.join(GW_DIR, "config.yaml"), encoding="utf-8") as f:
        cfg["coreiot"] = yaml.safe_load(f)["coreiot"]
    print("CANH BAO: so lieu gia lap se gui len CoreIOT that")
cfg["node_a"]["port"] = "socket://127.0.0.1:7712"
cfg["irrigation"].update(time_scale=1 / a.speed, rest_s=20 / a.speed)   # mo phong: nghi 20 s thay 5 phut
cfg["data_dir"] = a.data                                                 # tach khoi du lieu that
gw = Gateway(cfg, start_cloud=a.cloud)
gw.start()
w = cfg.get("web", {})
threading.Thread(target=lambda: create_app(gw).run(host="127.0.0.1", port=int(w.get("port", 8080)), threaded=True,
                                                   use_reloader=False), daemon=True).start()

# ------------------------------------------------- tu dong tuoi (thay RuleChain CoreIOT khi chay local)
auto = {"on": False, "below": 35.0}


def rule():
    while True:
        time.sleep(5 / a.speed)
        s = gw.data.get("soil")
        if auto["on"] and s is not None and s < auto["below"] and gw.irr.phase == "idle":
            r = gw.irr.request(src="rule")
            logs["GW"].append(time.strftime("%H:%M:%S ") + f"[LUAT] am dat {s:.1f} % < {auto['below']:.0f} % -> tuoi: {r}")


threading.Thread(target=rule, daemon=True).start()

# ---------------------------------------------------------------- trang mo phong
app = Flask(__name__)


@app.get("/")
def page():
    return PAGE


@app.get("/api/state")
def state():
    s = gw.snapshot()
    return jsonify(world=world, logs={k: list(v)[-40:] for k, v in logs.items()}, auto=auto,
                   gw={k: s[k] for k in ("phase", "last", "locked", "faults", "data", "act", "calib", "coreiot")},
                   tank={k: s["tank"].get(k) for k in ("ready", "d_max", "d_cut", "ml_now", "capacity", "q")})


@app.post("/api/board")
def api_board():
    c = (request.json or {}).get("cmd", "")
    if c.split(" ")[0] not in ("fill", "level", "soil", "evap", "bucket", "fail"):
        return jsonify(ok=False), 400
    board(c)
    return jsonify(ok=True)


@app.post("/api/gw")
def api_gw():
    j = request.json or {}
    act = j.get("act")
    if act == "water":
        p = {"ml": float(j["ml"])} if j.get("ml") else {"sec": float(j.get("sec") or 5)}
        return jsonify(gw.on_rpc(gw.dev_a, "water", p))
    if act == "stop":
        return jsonify(gw.on_rpc(gw.dev_a, "stopPump", {}))
    if act == "auto":
        auto["on"] = bool(j.get("on"))
        auto["below"] = float(j.get("below") or 35)
        return jsonify(auto)
    if act == "clear":
        gw.irr.clear_fault()
        return jsonify(ok=True)
    return jsonify(ok=False), 400


PAGE = r"""<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Mô phỏng hệ thống tưới</title>
<style>
body{font-family:system-ui,Segoe UI,sans-serif;margin:0;background:#f4f6f8;color:#1d2733}
header{background:#1d2733;color:#fff;padding:10px 16px;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
header b{font-size:17px} header a{color:#9cd2ff} .warn{background:#b3261e;color:#fff;padding:2px 8px;border-radius:4px;font-size:12px}
main{display:grid;grid-template-columns:440px 1fr;gap:12px;padding:12px}
.card{background:#fff;border-radius:8px;padding:12px;box-shadow:0 1px 3px #0002}
h3{margin:0 0 8px;font-size:14px;text-transform:uppercase;color:#56606b;letter-spacing:.04em}
table{border-collapse:collapse;width:100%;font-size:14px} td{padding:3px 4px;border-bottom:1px solid #eef}
td:last-child{text-align:right;font-variant-numeric:tabular-nums;font-weight:600}
.row{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin:6px 0} input[type=number]{width:72px}
button{padding:5px 10px;border:1px solid #9aa;border-radius:5px;background:#fff;cursor:pointer} button:hover{background:#e8f1fb}
button.go{background:#1565c0;color:#fff;border-color:#1565c0} button.red{background:#b3261e;color:#fff;border-color:#b3261e}
.logs{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;grid-column:1/3}
pre{margin:0;height:260px;overflow:auto;font-size:11.5px;background:#0f1720;color:#cfe3f5;padding:6px;border-radius:6px;white-space:pre-wrap}
.ok{color:#1b7f3b}.bad{color:#b3261e}
#side{display:grid;grid-template-columns:1fr 1fr;gap:12px;align-content:start}
@media (max-width:1100px){main{grid-template-columns:1fr}.logs{grid-column:auto;grid-template-columns:1fr 1fr}#side{grid-template-columns:1fr}}
</style></head><body>
<header><b>Mô phỏng toàn hệ thống</b><span class="warn">SỐ LIỆU GIẢ LẬP — KHÔNG DÙNG CHO BÁO CÁO</span>
<span>Node A + Node B: firmware thật trên YoloUNO ảo · Gateway thật</span>
<a href="http://localhost:8080" target="_blank">Web Gateway</a><a href="http://localhost:8080/tank" target="_blank">Bồn 3D + hiệu chuẩn</a>
<a href="http://localhost:8080/events" target="_blank">Nhật ký</a><span id="clk"></span></header>
<main>
<div class="card"><h3>Thế giới thật (ảo)</h3><canvas id="cv" width="416" height="430"></canvas></div>
<div id="side">
 <div class="card"><h3>Số đo thật của bồn</h3><table id="tw"></table></div>
 <div class="card"><h3>Gateway thấy gì</h3><table id="tg"></table></div>
 <div class="card"><h3>Tác động lên thế giới</h3>
  <div class="row">Đổ nước <input id="fm" type="number" value="500"> mL <button onclick="B('fill '+v('fm'))">Đổ</button></div>
  <div class="row">Đặt mực nước d = <input id="lv" type="number" value="130"> mm <button onclick="B('level '+v('lv'))">Đặt</button></div>
  <div class="row">Ẩm đất <input id="so" type="number" value="25"> % <button onclick="B('soil '+v('so'))">Đặt</button>
   Bay hơi <input id="ev" type="number" value="2" step="0.5"> %/phút <button onclick="B('evap '+v('ev'))">Đặt</button></div>
  <div class="row"><label><input type="checkbox" id="bk" onchange="B('bucket '+(this.checked?1:0))"> Ống tưới đưa ra xô (khi hiệu chuẩn)</label>
   <button onclick="B('fail')">Hỏng / sửa siêu âm</button></div>
 </div>
 <div class="card"><h3>Ra lệnh qua Gateway</h3>
  <div class="row">Tưới <input id="ml" type="number" value="150"> mL <button class="go" onclick="G({act:'water',ml:v('ml')})">Tưới mL</button></div>
  <div class="row">Bơm <input id="sec" type="number" value="15"> giây <button class="go" onclick="G({act:'water',sec:v('sec')})">Tưới giây</button>
   <button class="red" onclick="G({act:'stop'})">Dừng</button> <button onclick="G({act:'clear'})">Xóa khóa lỗi</button></div>
  <div class="row"><label><input type="checkbox" id="au" onchange="G({act:'auto',on:this.checked,below:v('ab')})"> Tự động tưới khi ẩm đất &lt;</label>
   <input id="ab" type="number" value="35"> % <small>(thay RuleChain CoreIOT)</small></div>
  <div id="res" style="font-size:13px;color:#56606b"></div>
 </div>
</div>
<div class="logs">
 <div><h3>Node A (Serial)</h3><pre id="lA"></pre></div><div><h3>Node B (Serial)</h3><pre id="lB"></pre></div>
 <div><h3>Bồn / relay</h3><pre id="lBON"></pre></div><div><h3>Gateway</h3><pre id="lGW"></pre></div>
</div></main>
<script>
const $=id=>document.getElementById(id), v=id=>$(id).value;
const post=(u,b)=>fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)}).then(r=>r.json());
function B(c){post('/api/board',{cmd:c})}
function G(b){post('/api/gw',b).then(r=>$('res').textContent='→ '+JSON.stringify(r))}
const f=(x,d=0,u='')=>x==null?'—':(+x).toFixed(d)+u;
const PH={idle:'rảnh',measure0:'đo trước',pump:'đang bơm',settle:'chờ yên',measure1:'đo mực nước',soak:'chờ ngấm',measure2:'đo ẩm đất',calib:'hiệu chuẩn'};
let S=null;
function rows(id,r){$(id).innerHTML=r.map(([a,b])=>`<tr><td>${a}</td><td>${b}</td></tr>`).join('')}
function draw(){
 if(!S||!S.world.d)return; const W=S.world,c=$('cv').getContext('2d'); c.clearRect(0,0,416,430);
 const y0=40,sy=2.3,Y=d=>y0+d*sy,cx=130,half=d=>Math.sqrt(W.A0*(1+Math.max(0,W.d_bot-d)/80))/2*0.75;
 // bon
 const poly=(d1,d2,col)=>{c.beginPath();const n=30;for(let i=0;i<=n;i++){const d=d1+(d2-d1)*i/n;c.lineTo(cx-half(d),Y(d))}
  for(let i=n;i>=0;i--){const d=d1+(d2-d1)*i/n;c.lineTo(cx+half(d),Y(d))}c.closePath();c.fillStyle=col;c.fill()};
 const dw=Math.min(W.d,W.d_bot); poly(Math.max(dw,W.d_in),W.d_bot,'#5b7a99'); if(dw<W.d_in)poly(dw,W.d_in,'#4aa3ff');
 c.strokeStyle='#333';c.lineWidth=2;c.beginPath();c.moveTo(cx-half(W.d_top),Y(W.d_top));for(let d=W.d_top;d<=W.d_bot;d+=2)c.lineTo(cx-half(d),Y(d));
 c.lineTo(cx+half(W.d_bot),Y(W.d_bot));for(let d=W.d_bot;d>=W.d_top;d-=2)c.lineTo(cx+half(d),Y(d));c.stroke();
 // sieu am
 c.fillStyle='#333';c.fillRect(cx-30,y0-26,60,18);c.fillStyle='#fff';c.font='11px sans-serif';c.fillText('HC-SR04',cx-24,y0-13);
 c.setLineDash([3,4]);c.strokeStyle=W.us_fail?'#b3261e':'#888';c.beginPath();c.moveTo(cx,y0-8);c.lineTo(cx,Y(W.d));c.stroke();c.setLineDash([]);
 c.font='12px sans-serif';const tx=W.us_fail?'siêu âm HỎNG':'d = '+W.d.toFixed(1)+' mm';c.fillStyle='#fffc';c.fillRect(cx+4,Y(W.d)-20,c.measureText(tx).width+4,15);c.fillStyle='#1d2733';c.fillText(tx,cx+6,Y(W.d)-8);
 // dau hut, muc can
 c.strokeStyle='#b3261e';c.setLineDash([6,4]);c.beginPath();c.moveTo(cx-half(W.d_in)-6,Y(W.d_in));c.lineTo(cx+half(W.d_in)+6,Y(W.d_in));c.stroke();
 c.fillStyle='#b3261e';c.fillText('đầu hút '+W.d_in+' mm',8,Y(W.d_in)+4);
 const dm=S.tank.d_max; if(dm){c.strokeStyle='#e08a00';c.beginPath();c.moveTo(cx-half(dm)-6,Y(dm));c.lineTo(cx+half(dm)+6,Y(dm));c.stroke();
  c.fillStyle='#e08a00';c.fillText('mức cạn '+dm.toFixed(0)+' mm',8,Y(dm)-4)} c.setLineDash([]);
 c.fillStyle='#5b7a99';c.fillText('nước chết '+W.dead.toFixed(0)+' mL',cx-40,Y(W.d_bot)+16);
 // ong + bom
 const px=320,py=170; c.strokeStyle='#666';c.lineWidth=5;c.beginPath();c.moveTo(cx+10,Y(W.d_in)-2);c.lineTo(cx+10,y0+6);c.lineTo(px,y0+6);c.lineTo(px,py-30);c.stroke();
 const blink=W.dry_now&&(Date.now()/250|0)%2; c.fillStyle=W.dry_now?(blink?'#b3261e':'#ffcdd2'):W.pump?'#2e7d32':'#9e9e9e';
 c.fillRect(px-40,py-30,80,40);c.fillStyle='#fff';c.font='bold 13px sans-serif';c.textAlign='center';c.fillText(W.dry_now?'CHẠY KHÔ':W.pump?'BƠM BẬT':'bơm tắt',px,py-5);c.textAlign='left';
 // LED Node B
 c.beginPath();c.arc(px+56,py-10,9,0,7);c.fillStyle='#'+(W.led>>>0).toString(16).padStart(6,'0');c.fill();c.strokeStyle='#333';c.lineWidth=1;c.stroke();
 c.fillStyle='#333';c.font='11px sans-serif';c.fillText('LED B',px+40,py+14);
 // chau / xo
 const gy=330; c.strokeStyle='#666';c.lineWidth=4;c.beginPath();c.moveTo(px,py+10);c.lineTo(px,gy-20);c.stroke();
 if(W.bucket){c.fillStyle='#cfd8dc';c.fillRect(px-30,gy-10,60,50);c.fillStyle='#333';c.fillText('XÔ (hiệu chuẩn)',px-40,gy+56)}
 else{c.fillStyle='#8d6e63';c.beginPath();c.moveTo(px-45,gy-10);c.lineTo(px+45,gy-10);c.lineTo(px+32,gy+45);c.lineTo(px-32,gy+45);c.fill();
  c.fillStyle='#ddd';c.fillRect(px-40,gy+52,80,8);c.fillStyle=W.soil<35?'#e08a00':'#1565c0';c.fillRect(px-40,gy+52,80*W.soil/100,8);
  c.fillStyle='#333';c.fillText('ẩm đất '+W.soil.toFixed(1)+' %',px-34,gy+74)}
 if(W.pump&&!W.dry_now){c.fillStyle='#4aa3ff';for(let i=0;i<4;i++)c.fillRect(px-2,gy-18+((Date.now()/60+i*6)%14),4,4)}
}
function tick(){fetch('/api/state').then(r=>r.json()).then(s=>{S=s;const W=s.world,g=s.gw,t=s.tank,L=g.last||{};
 $('clk').textContent='t = '+f(W.t,0)+' s (x'+f(W.speed,1)+')';
 rows('tw',[['Mặt nước d',f(W.d,1,' mm')],['Nước trên đầu hút (dùng được)',f(W.ml,0,' mL')],['Nước chết dưới đầu hút',f(W.dead,0,' mL')],
  ['Ẩm đất thật',f(W.soil,1,' %')],['Bơm',W.dry_now?'<span class=bad>CHẠY KHÔ</span>':W.pump?'<span class=ok>BẬT</span>':'tắt'],
  ['Tổng thời gian chạy khô',`<span class=${W.dry_s>0?'bad':'ok'}>${f(W.dry_s,1,' s')}</span>`],['Lần tắt bơm gần nhất',W.stop||'—'],['Đã bơm ra tổng',f(W.out_ml,0,' mL')]]);
 const d=g.data||{};
 rows('tg',[['Giai đoạn',PH[g.phase]||g.phase],['d (Node A gửi)',f(d.dist_mm,0,' mm')+(d.tank_ok===0?' <span class=bad>CẠN</span>':'')],
  ['Ẩm đất (Node A gửi)',f(d.soil,1,' %')],['Bồn đã hiệu chuẩn',t.ready?'có':'<span class=bad>chưa</span> → /tank'],
  ['Nước còn (Gateway tính)',f(t.ml_now,0,' mL')],['Mức cạn',f(t.d_max,1,' mm')+(t.d_cut?' (tự tìm)':' (mặc định)')],
  ['Chu kỳ gần nhất',(L.result||'—')+(L.ml_real!=null?' · '+f(L.ml_real,0,' mL'):'')],['Khóa lỗi',g.locked?'<span class=bad>KHÓA</span>':'không ('+g.faults+')'],
  ['Hiệu chuẩn',(g.calib||{}).state||'—'],['CoreIOT',g.coreiot?'đã nối':'không nối (chạy local)']]);
 $('bk').checked=!!W.bucket;$('au').checked=s.auto.on;
 for(const k of ['A','B','BON','GW']){const p=$('l'+k),end=p.scrollTop+p.clientHeight>=p.scrollHeight-5;p.textContent=s.logs[k].join('\n');if(end)p.scrollTop=p.scrollHeight}
})}
setInterval(tick,400);setInterval(draw,100);tick();
</script></body></html>"""

print(f"\nTrang mo phong:  http://localhost:{a.port}\nWeb Gateway:     http://localhost:{w.get('port', 8080)}\n"
      "Ctrl+C de tat. SO LIEU GIA LAP.\n")
app.run(host="127.0.0.1", port=a.port, threaded=True, use_reloader=False)
