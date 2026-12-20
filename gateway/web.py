"""
web.py - Flask tren Gateway. T10 (giam sat, dieu khien, chay khi mat CoreIOT) va N06 (trang /events: su kien loi
ghi trong SQLite, xem lai, loc, xuat CSV). Lenh tu web di cung duong voi RPC: Gateway -> Node A -> ESP-NOW -> Node B.
Trang /tank (web_tank.py): bon 3D, tuoi theo mL, hieu chuan bon.
"""
from __future__ import annotations

import io
import time

from flask import Flask, Response, jsonify, request

from web_tank import TANK_PAGE

GT_LABELS = ("", "OK", "NO_FLOW", "MISDIRECTED", "EXTERNAL")

CSS = """<style>
:root{--ink:#1d2b22;--mut:#66756b;--ok:#1f8a4c;--bad:#c0392b;--warn:#b7791f;--line:#dde3de}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,Segoe UI,Arial;background:#f3f6f4;color:var(--ink)}
header{padding:10px 16px;background:#164a30;color:#fff;display:flex;gap:10px;align-items:center;flex-wrap:wrap}
header h1{font-size:17px;margin:0;flex:1}header a{color:#cfe8d6}.pill{padding:2px 9px;border-radius:10px;font-size:12px;background:#ffffff26}
main{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px;padding:12px 16px}
.card{background:#fff;border:1px solid var(--line);border-radius:8px;padding:12px}.card h2{font-size:14px;margin:0 0 8px}
table{width:100%;border-collapse:collapse}td,th{padding:4px 6px;border-bottom:1px dashed var(--line);text-align:left}
td.n{text-align:right;font-variant-numeric:tabular-nums}
.on{color:var(--ok);font-weight:600}.off{color:var(--mut)}.bad{color:var(--bad);font-weight:600}.warn{color:var(--warn);font-weight:600}
button,select,input{font:inherit;padding:6px 10px;border-radius:6px;border:1px solid #9fb3a6;background:#fff;cursor:pointer}
button.p{background:#1f6b3f;color:#fff;border-color:#1f6b3f}.row{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0;align-items:center}
.big{font-size:24px;font-weight:700}.mut{color:var(--mut)}
pre{font:12px/1.35 Consolas,monospace;background:#0f1a13;color:#cfe8d6;padding:8px;border-radius:6px;max-height:220px;overflow:auto;white-space:pre-wrap;margin:0}
tr.fault td{background:#fdecea}tr.warn td{background:#fff6e5}
</style>"""

PAGE = """<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tuoi cay - Gateway</title>""" + CSS + """</head><body>
<header><h1>Tưới cây tự chẩn đoán — IoT Gateway</h1><a href="/tank" id="lktank">Bồn nước 3D →</a><a href="/events">Nhật ký sự kiện →</a>
<span class="pill" id="cloud">CoreIOT ?</span><span class="pill" id="na">Node A ?</span><span class="pill" id="nb">Node B ?</span></header>
<main>
<section class="card"><h2>Hiện trạng (Node A)</h2><table>
<tr><td>Ẩm đất</td><td class="n" id="soil">-</td></tr><tr><td>Nhiệt độ / độ ẩm KK</td><td class="n" id="th">-</td></tr>
<tr><td>Ánh sáng</td><td class="n" id="light">-</td></tr><tr><td>Khoảng cách tới mặt nước</td><td class="n" id="dist">-</td></tr>
<tr><td>Bồn</td><td class="n" id="tank">-</td></tr><tr id="rwml"><td>Nước trong bồn</td><td class="n" id="wml">-</td></tr><tr><td>Lỗi cảm biến</td><td class="n" id="err">-</td></tr>
<tr><td>Firmware</td><td class="n" id="fw">-</td></tr></table></section>

<section class="card"><h2>Điều khiển (Node B)</h2>
<div class="row">Bơm: <b id="pump">-</b> · Quạt: <b id="fan">-</b> · Chế độ: <b id="mode">-</b></div>
<div class="row"><button class="p" onclick="act('/api/water',{sec:5})">Tưới 5 s (có chẩn đoán)</button><button onclick="act('/api/stop')">Dừng</button></div>
<div class="row" id="rml"><input type="number" id="mlq" value="150" min="10" step="10" style="width:90px"> mL <button onclick="act('/api/water',{ml:+$('mlq').value})">Tưới theo mL</button></div>
<div class="row"><button onclick="act('/api/fan',{state:true})">Bật quạt</button><button onclick="act('/api/fan',{state:false})">Tắt quạt</button>
<button onclick="act('/api/mode',{auto:!S.auto})">Đổi chế độ</button></div>
<div class="row"><button onclick="readNow()">Đọc ngay</button><button onclick="act('/api/clear')">Xóa lỗi</button></div>
<div id="msg" class="mut"></div></section>

<section class="card"><h2>Chu kỳ tưới</h2>
<div class="big" id="res">-</div><div class="mut" id="reason"></div>
<table><tr><td>Giai đoạn</td><td class="n" id="phase">-</td></tr><tr><td>Δd (mực bồn giảm)</td><td class="n" id="dd">-</td></tr>
<tr><td>Δm (ẩm đất tăng)</td><td class="n" id="dm">-</td></tr><tr><td>Thời gian chẩn đoán</td><td class="n" id="cs">-</td></tr>
<tr><td>Bộ phân loại</td><td class="n" id="diag">-</td></tr><tr><td>Khóa lỗi</td><td class="n" id="lock">-</td></tr></table></section>

<section class="card"><h2>Thu dữ liệu lỗi (T09)</h2>
<div class="row">Nhãn thật: <select id="label" onchange="col()"><option value="">(không thu)</option><option>OK</option><option>NO_FLOW</option><option>MISDIRECTED</option><option>EXTERNAL</option></select></div>
<div class="row">Buổi: <input id="session" style="width:120px" onchange="col()"><label><input type="checkbox" id="collect" onchange="col()"> Chế độ thu (bỏ nghỉ 5 phút)</label></div>
<p class="mut">Gây lỗi thật theo bảng 6.5 rồi bấm "Tưới 5 s". Mỗi chu kỳ được lưu kèm nhãn và buổi.</p></section>

<section class="card"><h2>RPC gần nhất</h2><table id="rpc"></table></section>
<section class="card" style="grid-column:1/-1"><h2>Log Node A</h2><pre id="log"></pre></section>
</main>
<script>
const $=i=>document.getElementById(i);let S={};let colSet=false;
const f=(v,u='',d=1)=>v===null||v===undefined?'-':(+v).toFixed(d)+u;
const ob=v=>v?'<span class="on">BẬT</span>':'<span class="off">TẮT</span>';
async function refresh(){try{S=await (await fetch('/api/status')).json();const d=S.data||{},a=S.act||{},l=S.last||{};
['lktank','rwml','rml'].forEach(i=>$(i).style.display=S.tank_on===false?'none':'');
$('cloud').textContent='CoreIOT '+(S.coreiot?'OK':'mất');$('na').textContent='Node A '+(S.node_a.link?'USB OK':'mất');
$('nb').textContent='Node B '+(a.link_b?'OK':'mất');
$('soil').textContent=f(d.soil,' %');$('th').textContent=f(d.temp,' °C')+' / '+f(d.hum,' %');$('light').textContent=f(d.light,' %',0);
$('dist').textContent=f(d.dist_mm,' mm',0);$('tank').innerHTML=d.tank_ok?'<span class="on">còn nước</span>':'<span class="bad">CẠN</span>';
$('err').textContent=d.err?d.err:'không';const tk=S.tank||{};
$('wml').textContent=tk.ml_now!=null?f(tk.ml_now,' mL',0)+' ('+tk.pct+' %)':(tk.ready?'-':'chưa hiệu chuẩn');$('fw').textContent=(S.node_a.fw_title||'-')+' '+(S.node_a.fw_version||'');
$('pump').innerHTML=ob(a.pump);$('fan').innerHTML=ob(a.fan);$('mode').textContent=S.auto?'tự động':'tay';
$('res').innerHTML=l.result?('<span class="'+(l.result=='OK'?'on':(l.result=='INCONCLUSIVE'?'warn':'bad'))+'">'+l.result+'</span>'):'-';
$('reason').textContent=l.reason||'';$('phase').textContent=S.phase;$('dd').textContent=f(l.dd,' mm');$('dm').textContent=f(l.dm,' %');
$('cs').textContent=f(l.cycle_s,' s');$('diag').textContent=S.diag=='tree'?'cây quyết định':'ngưỡng 3σ';
$('lock').innerHTML=S.locked?'<span class="bad">ĐANG KHÓA ('+S.faults+' lỗi)</span>':'không ('+S.faults+')';
if(!colSet){$('label').value=S.label;$('session').value=S.session;$('collect').checked=S.collect;colSet=true}
$('rpc').innerHTML=(S.rpc||[]).slice().reverse().map(r=>`<tr><td>${new Date(r.ts*1000).toLocaleTimeString()} ${r.device} ${r.method}</td><td class="n">${r.ms} ms</td></tr>`).join('')||'<tr><td class="mut">chưa có</td></tr>';
$('log').textContent=(S.log||[]).join('\\n');}catch(e){$('cloud').textContent='Gateway không phản hồi'}}
async function post(u,b){const r=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});return r.json()}
async function act(u,b){$('msg').textContent='Đang gửi...';const t=performance.now();const r=await post(u,b);
$('msg').textContent=JSON.stringify(r.result??r)+' ('+Math.round(performance.now()-t)+' ms)';refresh()}
async function readNow(){const t=performance.now();const r=await post('/api/readnow');
$('msg').textContent=r.error?('Lỗi: '+r.error):('Đất '+f(r.result.soil,' %')+', bồn '+f(r.result.dist_mm,' mm',0)+' sau '+Math.round(performance.now()-t)+' ms');refresh()}
async function col(){await post('/api/collect',{label:$('label').value,session:$('session').value,collect:$('collect').checked})}
refresh();setInterval(refresh,3000);
</script></body></html>"""

EVENTS = """<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nhat ky su kien</title>""" + CSS + """</head><body>
<header><h1>Nhật ký sự kiện lỗi (SQLite)</h1><a href="/">← Bảng điều khiển</a></header>
<main>
<section class="card" style="grid-column:1/-1"><h2>Sự kiện</h2>
<div class="row">Mức: <select id="lv" onchange="load()"><option value="">tất cả</option><option value="fault">lỗi</option><option value="warn">cảnh báo</option><option value="info">thông tin</option></select>
Loại: <select id="kd" onchange="load()"><option value="">tất cả</option><option>cycle</option><option>tank</option><option>sensor</option><option>node_b</option><option>node_a_link</option><option>manual</option><option>fault_lock</option><option>coreiot</option><option>water_reject</option></select>
<a href="/export/events.csv"><button>Xuất CSV sự kiện</button></a><span class="mut" id="cnt"></span></div>
<table><thead><tr><th>#</th><th>Thời gian</th><th>Mức</th><th>Loại</th><th>Thiết bị</th><th>Nội dung</th></tr></thead><tbody id="ev"></tbody></table></section>
<section class="card" style="grid-column:1/-1"><h2>Chu kỳ tưới</h2>
<div class="row"><a href="/export/cycles.csv"><button>Xuất CSV chu kỳ</button></a><span class="mut">Sửa nhãn thật nếu chọn nhầm lúc thu.</span></div>
<table><thead><tr><th>#</th><th>Bắt đầu</th><th>Nguồn</th><th>d0</th><th>Δd mm</th><th>m0</th><th>Δm %</th><th>Kết quả</th><th>Bởi</th><th>Nhãn thật</th><th>Buổi</th></tr></thead><tbody id="cy"></tbody></table></section>
</main>
<script>
const $=i=>document.getElementById(i);const T=s=>new Date(s*1000).toLocaleString('vi-VN');const f=v=>v==null?'-':(+v).toFixed(1);
const L=['','OK','NO_FLOW','MISDIRECTED','EXTERNAL'];
async function load(){const q=new URLSearchParams({level:$('lv').value,kind:$('kd').value});
const e=await (await fetch('/api/events?'+q)).json();$('cnt').textContent=e.length+' dòng';
$('ev').innerHTML=e.map(r=>`<tr class="${r.level}"><td>${r.id}</td><td>${T(r.ts)}</td><td>${r.level}</td><td>${r.kind}</td><td>${r.device||''}</td><td>${r.msg}</td></tr>`).join('');
const c=await (await fetch('/api/cycles')).json();
$('cy').innerHTML=c.map(r=>`<tr class="${r.result=='OK'?'':(r.result=='INCONCLUSIVE'?'warn':'fault')}"><td>${r.id}</td><td>${T(r.ts_start)}</td><td>${r.src}</td><td>${f(r.d0)}</td><td>${f(r.dd)}</td><td>${f(r.m0)}</td><td>${f(r.dm)}</td><td>${r.result}</td><td>${r.by}</td>
<td><select onchange="lab(${r.id},this.value)">${L.map(x=>`<option ${x==(r.label||'')?'selected':''}>${x}</option>`).join('')}</select></td><td>${r.session||''}</td></tr>`).join('');}
async function lab(id,v){await fetch('/api/cycles/'+id+'/label',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({label:v})})}
load();setInterval(load,5000);
</script></body></html>"""


def create_app(gw):
    app = Flask(__name__)

    def body():
        return request.get_json(silent=True) or {}

    def rpc(device, method, params=None):
        r = gw.on_rpc(device, method, params)
        if isinstance(r, dict) and "error" in r:
            return jsonify(error=r["error"], detail=r.get("detail")), 502
        return jsonify(result=r)

    @app.get("/")
    def index():
        return PAGE

    @app.get("/events")
    def events_page():
        return EVENTS

    @app.get("/api/status")
    def status():
        return jsonify(gw.snapshot())

    @app.get("/tank")
    def tank_page():
        if not gw.tank_on:
            return '<meta charset="utf-8"><p style="font-family:sans-serif">Đã tắt đo bồn và tưới theo mL (config <code>tank: enabled: false</code>). <a href="/">Về bảng điều khiển</a></p>'
        return TANK_PAGE.replace("%CSS%", CSS)

    @app.post("/api/water")
    def water():
        b = body()
        p = {"ml": b["ml"]} if b.get("ml") is not None else {"sec": b.get("sec", 5)}
        return rpc(gw.dev_a, "water", dict(p, src="user"))

    @app.get("/api/tank/plan")
    def tank_plan():
        try:
            ml = float(request.args.get("ml", 0))
        except ValueError:
            return jsonify(error="ml_khong_hop_le")
        return jsonify(gw.tank.plan(ml, gw.irr.d_now))

    @app.post("/api/tank/calib/<action>")
    def tank_calib(action):
        if not gw.tank_on:
            return jsonify(ok=False, error="tuoi_ml_tat")
        if action == "start":
            r = gw.calib.start()
        elif action == "poured":
            r = gw.calib.poured(body().get("ml"))
        elif action == "cancel":
            r = gw.calib.cancel()
        else:
            return jsonify(ok=False, error="not_found"), 404
        return jsonify(r)

    @app.post("/api/stop")
    def stop():
        return rpc(gw.dev_a, "stopPump")

    @app.post("/api/fan")
    def fan():
        return rpc(gw.dev_a, "setFan", {"state": bool(body().get("state")), "src": "user"})

    @app.post("/api/mode")
    def mode():
        return rpc(gw.dev_a, "setMode", {"auto": bool(body().get("auto"))})

    @app.post("/api/clear")
    def clear():
        return rpc(gw.dev_a, "clearFault")

    @app.post("/api/readnow")
    def readnow():
        return rpc(gw.dev_s, "readNow")

    @app.post("/api/collect")
    def collect():
        b = body()
        if b.get("label", "") not in GT_LABELS:
            return jsonify(error="nhan khong hop le"), 400
        gw.irr.label = b.get("label", "")
        gw.irr.cfg.session = str(b.get("session", ""))[:40]
        gw.irr.cfg.collect_mode = bool(b.get("collect"))
        gw.event("collect", f"Thu du lieu: nhan={gw.irr.label or '-'} buoi={gw.irr.cfg.session or '-'} "
                 f"che_do_thu={gw.irr.cfg.collect_mode}")
        return jsonify(result="ok")

    @app.get("/api/events")
    def api_events():
        a = request.args
        return jsonify(gw.store.events(int(a.get("limit", 300)), a.get("level") or None, a.get("kind") or None))

    @app.get("/api/cycles")
    def api_cycles():
        return jsonify(gw.store.cycles(int(request.args.get("limit", 300))))

    @app.post("/api/cycles/<int:cid>/label")
    def cycle_label(cid):
        v = body().get("label", "")
        if v not in GT_LABELS:
            return jsonify(error="nhan khong hop le"), 400
        gw.store.set_label(cid, v)
        return jsonify(result=v)

    @app.get("/export/<table>.csv")
    def export(table):
        if table not in ("events", "cycles"):
            return "not found", 404
        buf = io.StringIO()
        gw.store.export_csv(table, buf)
        name = f"{table}_{time.strftime('%Y%m%d_%H%M')}.csv"
        return Response("﻿" + buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f"attachment; filename={name}"})

    return app
