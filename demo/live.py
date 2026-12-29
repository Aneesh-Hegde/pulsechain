import json

from esim.config import Config
from esim.sim import Simulation


def capture(scenario, patients, validators, seconds, seed, em_frac, crash):
    start = 10.0
    cfg = Config(scenario=scenario, patients=patients, validators=validators, sim_time=start + seconds,
                 seed=seed, emergency_fraction=em_frac, anchor_s=10.0,
                 fail_at=start + seconds / 2 if crash else -1.0, fail_fraction=0.34 if crash else 0.0)
    sim = Simulation(cfg).run()
    nodes = {n.nid: n for n in sim.nodes}
    swaps = {}
    for t, sh, old, new in sim.monitor.replacements:
        swaps.setdefault(sh, []).append((t, old, new))
    lanes = []
    for sh in sim.shards:
        final = [m.nid for m in sh.members]
        slots = []
        for nid in final:
            hist = [(0.0, nid)]
            for t, old, new in swaps.get(sh.name, []):
                if new == nid:
                    hist = [(0.0, old), (t, new)]
            slots.append([{"from": round(t, 3), "nid": n, "L": round(nodes[n].L),
                           "failed": None if nodes[n].failed_at is None else round(nodes[n].failed_at, 3)}
                          for t, n in hist])
        blocks = [{"t": round(b.t_created, 4), "p": b.producer, "n": len(b.tx_hashes)}
                  for b in sh.chain.blocks if start <= b.t_created <= cfg.sim_time + 1]
        lanes.append({"name": sh.name, "kind": sh.kind, "slots": slots, "blocks": blocks})
    txs = [{"p": t.patient, "g": round(t.t_gen, 4), "c": None if t.t_commit is None else round(t.t_commit, 4),
            "s": t.shard, "u": bool(t.urgent), "e": bool(t.truth)}
           for t in sim.txs if t.t_gen >= start]
    return {"lanes": lanes, "txs": txs, "start": start, "end": cfg.sim_time,
            "fail_at": cfg.fail_at if crash else None}


HTML = r"""
<div id="wrap" style="font-family:system-ui,-apple-system,Segoe UI,sans-serif;color:#222">
  <div style="display:flex;gap:14px;align-items:center;flex-wrap:wrap;margin:4px 0 10px">
    <button id="play" style="padding:6px 16px;font-size:15px;border-radius:6px;border:1px solid #2e7d4f;background:#2e7d4f;color:#fff;cursor:pointer">Pause</button>
    <button id="restart" style="padding:6px 12px;font-size:15px;border-radius:6px;border:1px solid #999;background:#fff;cursor:pointer">Restart</button>
    <label style="font-size:14px">Speed
      <select id="speed" style="font-size:14px;margin-left:4px">
        <option value="0.05">20× slower</option><option value="0.1" selected>10× slower</option>
        <option value="0.25">4× slower</option><option value="1">real time</option>
      </select></label>
    <span id="clock" style="font-size:15px;font-weight:600"></span>
  </div>
  <div style="display:flex;gap:18px;font-size:13px;margin-bottom:6px;flex-wrap:wrap">
    <span><b style="color:#d64541">●</b> urgent reading (flagged by the gateway)</span>
    <span><b style="color:#3a6ea5">●</b> routine reading</span>
    <span><b style="color:#e2a400">●</b> block producer</span>
    <span>bed turns <b style="color:#d64541">red</b> while the patient is in an emergency</span>
  </div>
  <canvas id="cv"></canvas>
</div>
<script>
const DATA = __DATA__;
const W = 1180, PH = 360, GAP = 18;
const cv = document.getElementById('cv'), ctx = cv.getContext('2d');
const dpr = window.devicePixelRatio || 1;
const TH = PH * DATA.panels.length + GAP * (DATA.panels.length - 1);
const SC = Math.min(1, (window.innerWidth - 16) / W);
cv.width = W * SC * dpr; cv.height = TH * SC * dpr;
cv.style.width = (W * SC) + 'px'; cv.style.height = (TH * SC) + 'px';
ctx.scale(dpr * SC, dpr * SC);
const RED = '#d64541', BLUE = '#3a6ea5', GOLD = '#e2a400', GREEN = '#2e7d4f';
let t = DATA.panels[0].start, playing = true, last = null;
document.getElementById('play').onclick = e => { playing = !playing; e.target.textContent = playing ? 'Pause' : 'Play'; };
document.getElementById('restart').onclick = () => { t = DATA.panels[0].start; };

for (const P of DATA.panels) {
  P.byShard = {}; P.lanes.forEach((l, i) => P.byShard[l.name] = i);
  P.txs.forEach(x => x.lane = P.byShard[x.s]);
  P.emState = {};
  for (const x of P.txs) { (P.emState[x.p] = P.emState[x.p] || []).push(x); }
}

function rr(x, y, w, h, r) { ctx.beginPath(); ctx.roundRect(x, y, w, h, r); }
function bedPos(P, p) {
  const cols = 4, n = DATA.patients, rows = Math.ceil(n / cols);
  const bw = 52, bh = Math.min(40, (PH - 70) / rows - 6);
  const c = p % cols, r = Math.floor(p / cols);
  return { x: 14 + c * (bw + 6), y: 52 + r * (bh + 6), w: bw, h: bh };
}
function lanePos(P, i) {
  const top = 40, h = (PH - top - 10) / P.lanes.length;
  return { x: 350, y: top + i * h, w: W - 360, h: h - 8 };
}

function drawPanel(P, oy) {
  ctx.save(); ctx.translate(0, oy);
  rr(0, 0, W, PH, 10); ctx.fillStyle = '#fafafa'; ctx.fill(); ctx.strokeStyle = '#ddd'; ctx.stroke();
  ctx.fillStyle = '#111'; ctx.font = '600 17px system-ui'; ctx.fillText(P.title, 14, 26);
  ctx.font = '13px system-ui'; ctx.fillStyle = '#555'; ctx.fillText(P.subtitle, 14 + ctx.measureText(P.title).width + 70, 26);

  let onTime = 0, late = 0, lats = [];
  for (const x of P.txs) if (x.e && x.c !== null && x.c <= t) { const l = (x.c - x.g) * 1000; lats.push(l); l <= 150 ? onTime++ : late++; }
  const tot = onTime + late;
  ctx.textAlign = 'right'; ctx.font = '600 15px system-ui';
  ctx.fillStyle = tot ? (onTime / tot >= 0.8 ? GREEN : RED) : '#555';
  ctx.fillText(`Emergency readings saved within 150 ms: ${onTime} of ${tot}` + (tot ? `  (${Math.round(100 * onTime / tot)}%)` : ''), W - 14, 26);
  ctx.textAlign = 'left';

  for (let p = 0; p < DATA.patients; p++) {
    const b = bedPos(P, p);
    const hist = P.emState[p] || [];
    let cur = null; for (const x of hist) { if (x.g <= t) cur = x; else break; }
    const em = cur && cur.e;
    rr(b.x, b.y, b.w, b.h, 6); ctx.fillStyle = em ? '#fde2e1' : '#e8f3ec'; ctx.fill();
    ctx.lineWidth = cur && cur.u ? 2.5 : 1; ctx.strokeStyle = cur && cur.u ? RED : '#b8cdbf'; ctx.stroke(); ctx.lineWidth = 1;
    ctx.fillStyle = em ? RED : '#4d7a5c'; ctx.font = '11px system-ui'; ctx.fillText('Bed ' + (p + 1), b.x + 6, b.y + 14);
    const beat = em ? 1 + 0.25 * Math.abs(Math.sin(t * 9)) : 1;
    ctx.font = `${Math.round(12 * beat)}px system-ui`; ctx.fillText('♥', b.x + b.w - 18, b.y + b.h - 6);
  }
  ctx.fillStyle = '#555'; ctx.font = '12px system-ui'; ctx.fillText('Hospital ward', 14, 44);

  const gx = 300, gy = PH / 2;
  rr(gx - 26, gy - 30, 52, 60, 8); ctx.fillStyle = '#fff'; ctx.fill(); ctx.strokeStyle = '#888'; ctx.stroke();
  ctx.fillStyle = '#333'; ctx.font = '11px system-ui'; ctx.textAlign = 'center';
  ctx.fillText('Gateway', gx, gy - 6); ctx.fillText('scores', gx, gy + 8); ctx.fillText('urgency', gx, gy + 21); ctx.textAlign = 'left';

  P.lanes.forEach((L, i) => {
    const r = lanePos(P, i);
    rr(r.x, r.y, r.w, r.h, 8); ctx.fillStyle = L.kind === 'emergency' ? '#fff3f2' : '#f2f6fb'; ctx.fill();
    ctx.strokeStyle = L.kind === 'emergency' ? '#f0b6b2' : '#c9d6e6'; ctx.stroke();
    ctx.fillStyle = L.kind === 'emergency' ? RED : BLUE; ctx.font = '600 13px system-ui';
    const label = P.single ? 'One chain: every reading, every validator' : (L.kind === 'emergency' ? `Emergency lane ${L.name}` : `Standard lane ${L.name}`);
    ctx.fillText(label, r.x + 10, r.y + 17);

    const blocks = L.blocks.filter(b => b.t <= t);
    const lastB = blocks.length ? blocks[blocks.length - 1] : null;
    const flash = lastB && (t - lastB.t) < 0.06;
    const vs = L.slots.map(s => { let cur = s[0]; for (const h of s) if (h.from <= t) cur = h; return cur; });
    const n = vs.length, maxShow = 26, step = Math.min(15, 200 / Math.min(n, maxShow));
    ctx.font = '11px system-ui'; ctx.fillStyle = '#555';
    const avgL = Math.round(vs.reduce((a, v) => a + v.L, 0) / n);
    ctx.fillText(`${n} validators · avg network delay ${avgL} ms`, r.x + 10, r.y + 32);
    vs.slice(0, maxShow).forEach((v, k) => {
      const cx = r.x + 16 + k * step, cy = r.y + 46;
      const dead = v.failed !== null && v.failed <= t;
      ctx.beginPath(); ctx.arc(cx, cy, 5.5, 0, 7);
      ctx.fillStyle = dead ? '#bbb' : (flash && lastB.p === v.nid ? GOLD : (flash ? '#7fc89a' : '#cfd8dc'));
      ctx.fill(); ctx.strokeStyle = dead ? '#999' : '#78909c'; ctx.stroke();
      if (dead) { ctx.strokeStyle = RED; ctx.beginPath(); ctx.moveTo(cx - 4, cy - 4); ctx.lineTo(cx + 4, cy + 4); ctx.moveTo(cx + 4, cy - 4); ctx.lineTo(cx - 4, cy + 4); ctx.stroke(); }
      if (v.from > 0 && t - v.from < 1.5) { ctx.strokeStyle = GREEN; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(cx, cy, 8, 0, 7); ctx.stroke(); ctx.lineWidth = 1; }
    });
    if (n > maxShow) { ctx.fillStyle = '#555'; ctx.fillText(`+${n - maxShow}`, r.x + 16 + maxShow * step, r.y + 50); }

    const chainX = r.x + r.w - 250;
    ctx.fillStyle = '#555'; ctx.font = '11px system-ui'; ctx.fillText(`Blockchain: ${blocks.length} block${blocks.length === 1 ? "" : "s"}`, chainX, r.y + 17);
    const showB = blocks.slice(-14);
    showB.forEach((b, k) => {
      const bx = chainX + k * 17, by = r.y + 26, fresh = t - b.t < 0.06;
      rr(bx, by, 14, 14, 2); ctx.fillStyle = fresh ? GOLD : (L.kind === 'emergency' ? '#e8908a' : '#8eaed3'); ctx.fill();
      if (k) { ctx.strokeStyle = '#999'; ctx.beginPath(); ctx.moveTo(bx - 3, by + 7); ctx.lineTo(bx, by + 7); ctx.stroke(); }
    });
    L._r = r; L._q = 0; L._chainX = chainX;
  });

  const waiting = P.txs.filter(x => x.g <= t && (x.c === null || x.c > t));
  waiting.sort((a, b) => a.g - b.g);
  for (const x of waiting) {
    const b = bedPos(P, x.p), L = P.lanes[x.lane], r = L._r;
    const qx = L._chainX - 16 - (L._q % 40) * 7, qy = r.y + r.h - 14 - Math.floor(L._q / 40) * 7;
    const age = t - x.g, travel = 0.03;
    let px, py;
    if (age < travel / 2) { const f = age / (travel / 2); px = b.x + b.w + (gx - b.x - b.w) * f; py = b.y + b.h / 2 + (PH / 2 - b.y - b.h / 2) * f; }
    else if (age < travel) { const f = (age - travel / 2) / (travel / 2); px = gx + (qx - gx) * f; py = PH / 2 + (qy - PH / 2) * f; }
    else { px = qx; py = qy; L._q++; }
    ctx.beginPath(); ctx.arc(px, py, x.u ? 4.5 : 3, 0, 7); ctx.fillStyle = x.u ? RED : BLUE; ctx.fill();
  }
  P.lanes.forEach(L => {
    if (L._q) { ctx.fillStyle = '#555'; ctx.font = '11px system-ui'; ctx.textAlign = 'right';
      ctx.fillText(`${L._q} waiting for 2/3 votes →`, L._chainX - 10, L._r.y + 32); ctx.textAlign = 'left'; }
  });

  for (const x of P.txs) {
    if (!x.e || x.c === null || x.c > t || t - x.c > 0.12) continue;
    const L = P.lanes[x.lane], ms = Math.round((x.c - x.g) * 1000), ok = ms <= 150;
    ctx.font = '600 13px system-ui'; ctx.fillStyle = ok ? GREEN : RED;
    ctx.fillText(`emergency reading saved in ${ms} ms ${ok ? '✓' : '✗ late'}`, L._r.x + L._r.w * 0.36, L._r.y + 30 - (t - x.c) * 80);
  }
  if (P.fail_at && t >= P.fail_at && t - P.fail_at < 4) {
    ctx.fillStyle = RED; ctx.font = '600 14px system-ui'; ctx.textAlign = 'center';
    ctx.fillText('⚠ 34% of validators crashed — monitor detects them and swaps in reserves', W / 2 + 120, PH - 6); ctx.textAlign = 'left';
  }
  ctx.restore();
}

function frame(ts) {
  if (last !== null && playing) {
    const sp = parseFloat(document.getElementById('speed').value);
    t += Math.min((ts - last) / 1000, 0.1) * sp;
    if (t > DATA.panels[0].end) t = DATA.panels[0].start;
  }
  last = ts;
  ctx.clearRect(0, 0, W, TH);
  DATA.panels.forEach((P, i) => drawPanel(P, i * (PH + GAP)));
  document.getElementById('clock').textContent = `Simulated time ${(t - DATA.panels[0].start).toFixed(2)} s of ${(DATA.panels[0].end - DATA.panels[0].start).toFixed(0)} s`;
  requestAnimationFrame(frame);
}
requestAnimationFrame(frame);
</script>
"""


def render(panels, patients):
    return HTML.replace("__DATA__", json.dumps({"panels": panels, "patients": patients}))
