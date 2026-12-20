"""
web_tank.py - trang /tank cua web Gateway: bon nuoc 3D ve tu bang the tich da hieu chuan, tuoi thu theo mL,
hieu chuan bon (nguoi dung chi nhap so mL do vao), thong so truc tiep.
Hinh 3D ve bang canvas, khong tai thu vien ngoai: mat Internet van chay.
Bon ve thanh cac lat tron xep chong, dien tich lat = dien tich mat nuoc do duoc o muc do (khong phai hinh that).
"""

TANK_PAGE = r"""<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Bon nuoc - Gateway</title>%CSS%
<style>
#cv{width:100%;height:380px;display:block;touch-action:none;cursor:grab}
.kv{display:grid;grid-template-columns:1fr auto;gap:3px 12px}.kv b{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
.kv .full{grid-column:1/-1}
.note{background:#fff6e5;border:1px solid #f0d9a8;border-radius:6px;padding:6px 8px;margin:6px 0}
.okb{background:#e8f6ee;border:1px solid #b9e2c9;border-radius:6px;padding:6px 8px;margin:6px 0}
.errb{background:#fdecea;border:1px solid #f3c1bb;border-radius:6px;padding:6px 8px;margin:6px 0}
ol{margin:4px 0 8px 18px;padding:0}ol li{margin:2px 0}
input[type=range]{width:100%}input[type=number]{width:110px}
.spark{width:100%;height:70px;display:block;margin-top:6px}
</style></head><body>
<header><h1>Bồn nước — thể tích, tưới theo mL, hiệu chuẩn</h1><a href="/">← Bảng điều khiển</a><a href="/events">Nhật ký →</a></header>
<main>
<section class="card"><h2>Bồn 3D <span class="mut" id="cvhint">(kéo lên/xuống để nghiêng)</span></h2>
<canvas id="cv"></canvas>
<div class="row"><span class="big" id="ml">-</span><span class="mut" id="pct"></span></div>
<div class="mut" id="shape"></div></section>

<section class="card"><h2>Tưới thử theo mL</h2>
<div class="row"><input type="number" id="mlin" min="10" step="10" value="150"> mL
<button class="p" id="go" onclick="water()">Tưới</button></div>
<input type="range" id="mlr" min="10" max="500" step="5" value="150">
<div id="sug"></div><div id="plan" class="kv"></div><div id="pwarn"></div><div id="wmsg" class="mut"></div>
<h2 style="margin-top:12px">Chu kỳ gần nhất</h2><div id="last" class="kv"></div></section>

<section class="card"><h2>Hiệu chuẩn bồn</h2><div id="cal"></div></section>

<section class="card"><h2>Thông số trực tiếp</h2><div class="kv" id="live"></div></section>
</main>
<script>
const $=i=>document.getElementById(i);let S={},P=null,tilt=0.32,shownD=null,busy=false;
const f=(v,u='',d=0)=>v===null||v===undefined||isNaN(v)?'-':(+v).toLocaleString('vi-VN',{maximumFractionDigits:d,minimumFractionDigits:d})+u;
const ERR={chua_hieu_chuan:'Bồn chưa hiệu chuẩn: làm mục "Hiệu chuẩn bồn" trước.',khong_du_nuoc:'Không đủ nước trong bồn',
 qua_lieu_toi_da:'Vượt liều tối đa một lần',khong_co_so_muc:'Chưa có số đo mực nước',ml_khong_hop_le:'Số mL không hợp lệ',
 busy:'Đang bận (đang tưới hoặc hiệu chuẩn)',rest:'Đang nghỉ giữa 2 lần tưới',tank_empty:'Bồn cạn',fault_lock:'Đang khóa lỗi',
 duoi_muc_hut:'Mặt nước đang dưới mức hút của bơm',chua_bat_dau:'Chưa bấm Bắt đầu'};
const em=r=>(ERR[r.reason||r.error]||r.reason||r.error)+(r.ml_have!==undefined?' (còn '+f(r.ml_have,' mL')+')':'')+(r.max_ml?' ('+f(r.max_ml,' mL')+')':'');
async function post(u,b){const r=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})});return r.json()}

// ------------------------------------------------------------------ hinh bon
function shape(){const t=S.tank||{};if(!t.points||t.points.length<2)return null;const pr=t.profile;
 return t.points.map((p,i)=>{const a=pr.slice(Math.max(0,i-3),Math.min(pr.length,i+2)).map(x=>x[2]).sort((x,y)=>x-y);
  const A=a[a.length>>1];return {d:p[0],r:Math.sqrt(Math.max(A,1)/Math.PI)}})}   // trung vi 5 doan: bo rang cua do nhieu sieu am
function draw(){const cv=$('cv'),g=cv.getContext('2d'),k=window.devicePixelRatio||1,W=cv.clientWidth,H=cv.clientHeight;
 cv.width=W*k;cv.height=H*k;g.setTransform(k,0,0,k,0,0);g.clearRect(0,0,W,H);
 const t=S.tank||{},dmax=t.d_max||150;let sh=shape();const cal=!!sh;if(!sh)sh=[{d:60,r:70},{d:dmax,r:70}];
 const top=sh[0].d-(dmax-sh[0].d)*0.12,full=[{d:top,r:sh[0].r}].concat(sh),rmax=Math.max(...full.map(p=>p.r));
 const s=Math.min(W*0.3/rmax,(H-40)/(dmax-top+2*rmax*tilt)),cx=W*0.4,hh=(dmax-top)*s+2*rmax*s*tilt,y0=(H+hh)/2-rmax*s*tilt;
 const Y=d=>y0-(dmax-d)*s,R=r=>r*s;
 const rAt=d=>{for(let i=1;i<full.length;i++)if(d<=full[i].d){const a=full[i-1],b=full[i];return a.r+(b.r-a.r)*(d-a.d)/(b.d-a.d)}return full[full.length-1].r};
 const body=(pts,close)=>{g.beginPath();pts.forEach((p,i)=>{const x=cx-R(p.r),y=Y(p.d);i?g.lineTo(x,y):g.moveTo(x,y)});
  const b=pts[pts.length-1];g.ellipse(cx,Y(b.d),R(b.r),R(b.r)*tilt,0,Math.PI,0,true);
  pts.slice().reverse().forEach(p=>g.lineTo(cx+R(p.r),Y(p.d)));close(pts[0])};
 // kinh phia sau
 body(full,p=>g.ellipse(cx,Y(p.d),R(p.r),R(p.r)*tilt,0,0,Math.PI,true));g.fillStyle='rgba(120,160,150,.10)';g.fill();
 // nuoc
 let dn=t.d_now;if(dn===null||dn===undefined)dn=dmax;dn=Math.min(dmax,Math.max(top,dn));
 shownD=shownD===null?dn:shownD+(dn-shownD)*0.25;const dw=shownD;
 if(dw<dmax-0.3){const wl=[{d:dw,r:rAt(dw)}].concat(full.filter(p=>p.d>dw));
  body(wl,p=>g.ellipse(cx,Y(p.d),R(p.r),R(p.r)*tilt,0,0,Math.PI,false));
  const gr=g.createLinearGradient(cx-R(rmax),0,cx+R(rmax),0);gr.addColorStop(0,'#2f7fb8');gr.addColorStop(.45,'#5fb0e0');gr.addColorStop(1,'#2a6d9e');
  g.fillStyle=gr;g.globalAlpha=.85;g.fill();g.globalAlpha=1;
  g.beginPath();g.ellipse(cx,Y(dw),R(rAt(dw)),R(rAt(dw))*tilt,0,0,2*Math.PI);g.fillStyle='rgba(170,220,245,.95)';g.fill();
  g.strokeStyle='rgba(40,110,160,.8)';g.lineWidth=1;g.stroke()}
 // vien kinh
 g.strokeStyle='#3d5a4c';g.lineWidth=1.4;g.beginPath();full.forEach((p,i)=>{i?g.lineTo(cx-R(p.r),Y(p.d)):g.moveTo(cx-R(p.r),Y(p.d))});g.stroke();
 g.beginPath();full.forEach((p,i)=>{i?g.lineTo(cx+R(p.r),Y(p.d)):g.moveTo(cx+R(p.r),Y(p.d))});g.stroke();
 g.beginPath();g.ellipse(cx,Y(top),R(full[0].r),R(full[0].r)*tilt,0,0,2*Math.PI);g.stroke();
 const b=full[full.length-1];g.beginPath();g.ellipse(cx,Y(b.d),R(b.r),R(b.r)*tilt,0,0,Math.PI);g.stroke();
 g.setLineDash([3,3]);g.strokeStyle='rgba(61,90,76,.45)';g.beginPath();g.ellipse(cx,Y(b.d),R(b.r),R(b.r)*tilt,0,Math.PI,2*Math.PI);g.stroke();
 // phan tren chua do
 g.beginPath();g.moveTo(cx-R(full[0].r)-4,Y(sh[0].d));g.lineTo(cx+R(full[0].r)+4,Y(sh[0].d));g.stroke();g.setLineDash([]);
 // nhan ben phai
 const lx=cx+R(rmax)+14,L=[];g.font='12px system-ui,Segoe UI,Arial';g.textBaseline='middle';
 const lab=(d,txt,c)=>L.push({d,txt,c,y:Y(d)});
 if(cal){lab(sh[0].d,'đầy '+f(t.capacity,' mL'),'#5b6b61');lab(dmax,'mức cạn (0 mL)','#5b6b61');
  if(t.ml_now!=null)lab(dw,'hiện tại '+f(t.ml_now,' mL'),'#1f6b9e');
  if(P&&P.d_expect){g.setLineDash([5,3]);const y=Y(P.d_expect),r=R(rAt(P.d_expect));g.strokeStyle='#d9822b';g.lineWidth=1.6;
   g.beginPath();g.ellipse(cx,y,r,r*tilt,0,0,2*Math.PI);g.stroke();g.setLineDash([]);g.lineWidth=1;lab(P.d_expect,'sau tưới '+f(P.ml_after,' mL'),'#b8641a')}}
 L.sort((a,b)=>a.y-b.y);for(let i=1;i<L.length;i++)L[i].y=Math.max(L[i].y,L[i-1].y+15);   // khong chong nhan
 L.forEach(l=>{g.strokeStyle=l.c;g.beginPath();g.moveTo(cx+R(rAt(l.d))+2,Y(l.d));g.lineTo(lx-6,Y(l.d));g.lineTo(lx-3,l.y);g.stroke();
  g.fillStyle=l.c;g.fillText(l.txt,Math.min(lx,W-g.measureText(l.txt).width-4),l.y)});
 if(!cal){g.fillStyle='rgba(255,255,255,.75)';g.fillRect(cx-90,H/2-14,180,28);g.fillStyle='#8a5a12';g.textAlign='center';
  g.fillText('Chưa hiệu chuẩn — hình minh họa',cx,H/2);g.textAlign='left'}
 if(Math.abs(shownD-dn)>0.2)requestAnimationFrame(draw)}
(()=>{const cv=$('cv');let y=null;cv.onpointerdown=e=>{y=e.clientY;cv.setPointerCapture(e.pointerId)};
 cv.onpointermove=e=>{if(y===null)return;tilt=Math.min(.55,Math.max(.06,tilt+(e.clientY-y)*.004));y=e.clientY;draw()};
 cv.onpointerup=()=>{y=null};window.onresize=draw})();

// ------------------------------------------------------------------ tuoi thu
let pt=null;
function setMl(v,from){if(from!=='n')$('mlin').value=v;if(from!=='r')$('mlr').value=v;clearTimeout(pt);pt=setTimeout(plan,250)}
$('mlin').oninput=e=>setMl(e.target.value,'n');$('mlr').oninput=e=>setMl(e.target.value,'r');
async function plan(){const v=+$('mlin').value;if(!(v>0)){P=null;return showPlan()}
 P=await (await fetch('/api/tank/plan?ml='+v)).json();showPlan();draw()}
function showPlan(){const t=S.tank||{};
 if(!P||P.error){$('plan').innerHTML='';$('pwarn').innerHTML=P?'<div class="note">'+em(P)+'</div>':'';$('go').disabled=true;return}
 $('go').disabled=busy;$('go').textContent='Tưới '+f(P.ml_plan,' mL');
 $('plan').innerHTML=`<span>Thời gian bơm</span><b>${f(P.t_total,' s',1)}${P.pulses.length>1?' ('+P.pulses.length+' đợt × '+f(P.pulses[0],' s',1)+')':''}</b>
 <span>Lượng nước dự kiến</span><b>${f(P.ml_plan,' mL',1)}</b><span class="mut full">làm tròn lên từ ${f(P.ml_req,' mL')} (mỗi 0,1 s bơm = ${f(P.step_ml,' mL',1)})</span>
 <span>Mặt nước</span><b>${f(P.d_now,' mm',1)} → ${f(P.d_expect,' mm',1)}</b>
 <span>Còn lại sau tưới</span><b>${f(P.ml_after,' mL')}</b><span>Đủ cho</span><b>${P.doses_left} lần như vậy</b>`;
 $('pwarn').innerHTML=P.ml_plan<P.ml_min_diag?`<div class="note">Liều nhỏ: mặt nước chỉ hạ khoảng ${f(P.dd_expect,' mm',1)}, dưới độ nhạy siêu âm.
 Chẩn đoán có thể ra "không kết luận". Nên tưới từ ${f(P.ml_min_diag,' mL')} trở lên.</div>`:''}
async function water(){const v=+$('mlin').value;$('wmsg').textContent='Đang gửi...';const r=await post('/api/water',{ml:v});
 const x=r.result||r;$('wmsg').innerHTML=x.accepted?'<span class="on">Đã nhận: bơm '+f(x.sec,' s',1)+' cho '+f(x.ml,' mL',1)+'. Kết quả chẩn đoán sau khoảng 1–2 phút.</span>'
  :'<span class="bad">Từ chối: '+em(x)+'</span>';refresh()}

// ------------------------------------------------------------------ hieu chuan
async function cal(a,b){const r=await post('/api/tank/calib/'+a,b);if(r.ok===false)alert(r.msg||em(r));refresh()}
function calUI(){const c=S.calib||{},t=S.tank||{},st=c.state||'idle';let h='';
 const steps=`<ol><li><b>Đưa đầu ống tưới ra một cái xô</b>: hệ thống sẽ bơm xả nước ra.</li>
 <li>Bấm <b>Bắt đầu</b>: đo mực nước hiện tại.</li><li><b>Đổ vào bồn một lượng nước đã biết</b> rồi nhập số mL
 (càng nhiều càng chính xác, nên từ 1/3 bồn trở lên, ví dụ 2 chai 500 mL).</li>
 <li>Hệ thống tự bơm xả từng 3 giây và đo, đến khi gần mức hút của bơm (khoảng 5–10 phút).</li>
 <li>Xong: đổ nước lại vào bồn, đưa ống về chậu.</li></ol>`;
 if(st==='pour')h=`<div class="okb">Đã đo mực ban đầu: ${f(c.d_a,' mm',1)}.</div><p>Đổ nước vào bồn rồi nhập đúng số mL đã đổ:</p>
  <div class="row"><input type="number" id="pml" min="10" step="50" value="1000"> mL<button class="p" onclick="cal('poured',{ml:+$('pml').value})">Đã đổ</button>
  <button onclick="cal('cancel')">Hủy</button></div>`;
 else if(st==='drain'){const ds=c.ds||[];h=`<div class="okb">${c.msg||''} — bước ${c.step||0}, mặt nước ${f(c.d,' mm',1)} / mức hút ${f(t.d_max,' mm')}</div>
  <canvas class="spark" id="sp"></canvas><div class="row"><button onclick="cal('cancel')">Hủy</button></div>`}
 else{const k=t.calib||{};h=(st==='done'?`<div class="okb">Xong: ${k.steps} bước xả, mỗi bước ${f(k.dv_step,' mL',1)}, lưu lượng ${f(t.q,' mL/s',1)},
  bồn đầy ${f(t.capacity,' mL')}.${k.intake?` Bơm hút khí ở d = ${f(k.intake,' mm',0)} (đầu hút) → mức cạn ${f(t.d_max,' mm',0)}, nước dưới mức này không tính.`:''}</div><p><b>Đổ nước lại vào bồn và đưa ống về chậu.</b></p>`:'')
  +(st==='error'?`<div class="errb">${c.msg}</div>`:'')
  +(t.ready&&st!=='done'?`<div class="mut">Đã hiệu chuẩn: đầy ${f(t.capacity,' mL')}, ${(t.calib||{}).steps||'-'} bước,
   ${new Date(((t.calib||{}).ts||0)*1000).toLocaleString('vi-VN')}. Làm lại khi đổi bồn hoặc đổi bơm.</div>`:'')
  +steps+`<div class="row"><button class="p" onclick="cal('start')">Bắt đầu hiệu chuẩn</button></div>`}
 if($('cal').dataset.st!==st+(c.step||'')){$('cal').innerHTML=h;$('cal').dataset.st=st+(c.step||'')}
 if(st==='drain')spark(c.ds||[],t.d_max)}
function spark(ds,dmax){const cv=$('sp');if(!cv)return;const g=cv.getContext('2d'),k=window.devicePixelRatio||1,W=cv.clientWidth,H=cv.clientHeight;
 cv.width=W*k;cv.height=H*k;g.setTransform(k,0,0,k,0,0);if(ds.length<1)return;const lo=Math.min(...ds)-2,hi=dmax;
 const X=i=>6+i*(W-12)/Math.max(1,ds.length-1),Y=d=>6+(d-lo)/(hi-lo)*(H-12);
 g.strokeStyle='#c8d3cc';g.beginPath();g.moveTo(0,Y(dmax));g.lineTo(W,Y(dmax));g.stroke();
 g.strokeStyle='#2f7fb8';g.lineWidth=2;g.beginPath();ds.forEach((d,i)=>i?g.lineTo(X(i),Y(d)):g.moveTo(X(i),Y(d)));g.stroke()}

// ------------------------------------------------------------------ truc tiep
async function refresh(){try{S=await (await fetch('/api/status')).json()}catch(e){return}
 const t=S.tank||{},d=S.data||{},a=S.act||{},l=S.last||{};busy=S.phase!=='idle';
 $('ml').textContent=t.ml_now!=null?f(t.ml_now,' mL'):(t.ready?'-':'chưa hiệu chuẩn');
 $('pct').textContent=t.pct!=null?f(t.pct,' %')+' bồn · '+f(t.ml_per_mm,' mL/mm',1)+' ở mực này':'';
 $('shape').textContent=t.ready?`Lưu lượng bơm Q = ${f(t.q,' mL/s',1)}, thời gian nước chạy hết ống t0 = ${f(t.t0,' s',2)} (học từ ${t.runs} lần tưới OK)`:'';
 const sm=$('mlr');sm.max=Math.max(20,Math.min(500,t.ml_now||500));
 $('sug').innerHTML=t.suggest_ml?`<div class="okb">Đề xuất ${f(t.suggest_ml,' mL')} để đất từ ${f(d.soil,' %',1)} lên ${f(t.soil_target,' %')}
  <button onclick="setMl(${t.suggest_ml})">Dùng</button></div>`:(t.ready?`<div class="mut">Đề xuất liều cần ít nhất 3 lần tưới OK (đang có ${t.soil_k}).</div>`:'');
 $('last').innerHTML=l.result?`<span>Kết quả</span><b class="${l.result=='OK'?'on':(l.result=='INCONCLUSIVE'?'warn':'bad')}">${l.result}</b>
  <span>Dự kiến / thật</span><b>${f(l.ml_plan,' mL')} / ${f(l.ml_real,' mL')}</b><span>Δ mặt nước, Δ đất</span><b>${f(l.dd,' mm',1)}, ${f(l.dm,' %',1)}</b>
  <span class="mut full">${l.reason||''}</span>`:'<span class="mut">chưa có</span>';
 $('live').innerHTML=`<span>Ẩm đất</span><b>${f(d.soil,' %',1)}</b><span>Nhiệt độ / độ ẩm</span><b>${f(d.temp,' °C',1)} / ${f(d.hum,' %',1)}</b>
  <span>Ánh sáng</span><b>${f(d.light,' %')}</b><span>Khoảng cách tới mặt nước</span><b>${f(d.dist_mm,' mm')}</b>
  <span>Bơm / quạt</span><b>${a.pump?'BẬT':'tắt'} / ${a.fan?'BẬT':'tắt'}</b><span>Giai đoạn</span><b>${S.phase}</b>
  <span>Node A / Node B / CoreIOT</span><b>${S.node_a&&S.node_a.link?'OK':'mất'} / ${a.link_b?'OK':'mất'} / ${S.coreiot?'OK':'mất'}</b>`;
 calUI();showPlan();draw()}
refresh();plan();setInterval(refresh,2000);setInterval(()=>{if(!busy)plan()},10000);
</script></body></html>"""
