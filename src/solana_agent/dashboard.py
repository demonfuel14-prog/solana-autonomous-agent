from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

from .journal import Journal


HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Solana Autonomous Agent</title>
<style>
:root{color-scheme:dark;font-family:Inter,Segoe UI,Arial,sans-serif;background:#0b1020;color:#e8edf7}
body{margin:0;padding:24px;max-width:1440px;margin-inline:auto}header{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
h1{font-size:24px;margin:0}small,.muted{color:#98a5bd}.status{border:1px solid #395b4a;color:#9ce3b7;padding:6px 10px;border-radius:999px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin:22px 0}
.card,section{background:#131b2d;border:1px solid #26334b;border-radius:14px;padding:16px}
.k{font-size:12px;color:#98a5bd;text-transform:uppercase;letter-spacing:.08em}.v{font-size:25px;font-weight:700;margin-top:8px}
section{margin-top:14px;overflow:auto}h2{font-size:16px;margin:0 0 12px}table{border-collapse:collapse;width:100%;font-size:13px}
td,th{text-align:left;padding:9px;border-bottom:1px solid #26334b;white-space:nowrap}th{color:#98a5bd;font-weight:600}
.positive{color:#8ce0ac}.negative{color:#ff9292}footer{margin:22px 0;color:#98a5bd;font-size:12px}
canvas{width:100%;height:190px;display:block}
</style></head><body>
<header><div><h1>Solana Autonomous Agent</h1><small>Paper trading operations console</small></div><span class="status" id="status">Connecting…</span></header>
<div class="grid">
<div class="card"><div class="k">Cash</div><div class="v" id="cash">—</div></div>
<div class="card"><div class="k">Equity</div><div class="v" id="equity">—</div></div>
<div class="card"><div class="k">Total P&amp;L</div><div class="v" id="total-pnl">—</div></div>
<div class="card"><div class="k">Realized P&amp;L</div><div class="v" id="realized">—</div></div>
<div class="card"><div class="k">Daily P&amp;L</div><div class="v" id="daily">—</div></div>
<div class="card"><div class="k">Open positions</div><div class="v" id="positions-count">—</div></div>
<div class="card"><div class="k">Unique mints observed</div><div class="v" id="mints">—</div></div>
</div>
<section><h2>Account equity history</h2><canvas id="equity-chart" width="1200" height="190"></canvas><small class="muted">Only snapshots with fresh marks are plotted.</small></section>
<section><h2>Provider health</h2><table><thead><tr><th>Provider</th><th>Circuit</th><th>Requests</th><th>Success</th><th>Failures</th><th>Retries</th><th>Avg latency</th><th>Last error</th></tr></thead><tbody id="providers"></tbody></table><small class="muted">Counters are cumulative since each provider client started. A closed circuit means requests are currently permitted, not that the provider guarantees good data.</small></section>
<section><h2>Open positions</h2><table><thead><tr><th>Mint</th><th>Symbol</th><th>Quantity</th><th>Entry</th><th>Stop</th><th>Take profit</th></tr></thead><tbody id="positions"></tbody></table></section>
<section><h2>Recent trades</h2><table><thead><tr><th>Time</th><th>Symbol</th><th>Side</th><th>Quantity</th><th>Price</th><th>Fee</th><th>Reason</th></tr></thead><tbody id="trades"></tbody></table></section>
<section><h2>Recent decisions</h2><table><thead><tr><th>Time</th><th>Symbol</th><th>Mint</th><th>Score</th><th>Action</th><th>Reasons</th></tr></thead><tbody id="decisions"></tbody></table></section>
<footer>Read-only loopback dashboard. Equity is hidden when any open position lacks a fresh mark. Market data is sampled, not a complete Solana-wide index. Do not expose this service to the public internet.</footer>
<script>
const fmt=v=>{const n=Number(v);return Number.isFinite(n)?n.toLocaleString(undefined,{style:'currency',currency:'USD'}):'Unavailable';};
const cell=v=>{const e=document.createElement('td');e.textContent=String(v??'');return e;};
function drawEquity(history){
 const canvas=document.getElementById('equity-chart'),ctx=canvas.getContext('2d');
 ctx.clearRect(0,0,canvas.width,canvas.height);
 const rows=(history||[]).filter(x=>x.equity!==null&&Number.isFinite(Number(x.equity)));
 if(rows.length<2){ctx.fillStyle='#98a5bd';ctx.fillText('Not enough fresh equity snapshots yet',20,35);return;}
 const vals=rows.map(x=>Number(x.equity)),min=Math.min(...vals),max=Math.max(...vals);
 const spread=Math.max(max-min,0.01),left=48,right=canvas.width-20,top=18,bottom=canvas.height-26;
 ctx.strokeStyle='#26334b';ctx.lineWidth=1;
 for(let i=0;i<4;i++){const y=top+(bottom-top)*i/3;ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(right,y);ctx.stroke();}
 ctx.fillStyle='#98a5bd';ctx.font='12px sans-serif';ctx.fillText(fmt(min),2,bottom);ctx.fillText(fmt(max),2,top+4);
 ctx.strokeStyle='#8ce0ac';ctx.lineWidth=2;ctx.beginPath();
 vals.forEach((v,i)=>{const x=left+(right-left)*i/(vals.length-1),y=bottom-(v-min)/spread*(bottom-top);if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y);});
 ctx.stroke();
}
async function refresh(){try{
 const r=await fetch('/api/state',{cache:'no-store'});if(!r.ok)throw new Error('HTTP '+r.status);
 const d=await r.json(),a=d.account_state||{};
 document.getElementById('status').textContent='PAPER MODE · LIVE EXECUTION DISABLED';
 document.getElementById('cash').textContent=fmt(a.cash);
 document.getElementById('equity').textContent=a.equity===null||a.equity===undefined?'Unavailable':fmt(a.equity);
 const total=document.getElementById('total-pnl');
 if(a.equity===null||a.equity===undefined||a.starting_balance===undefined){total.textContent='Unavailable';total.className='v muted';}
 else {const net=Number(a.equity)-Number(a.starting_balance);total.textContent=fmt(net);total.className='v '+(net>=0?'positive':'negative');}
 const pnl=document.getElementById('realized');pnl.textContent=fmt(a.realized_pnl);pnl.className='v '+(Number(a.realized_pnl||0)>=0?'positive':'negative');
 const daily=document.getElementById('daily');daily.textContent=fmt(a.daily_realized_pnl);daily.className='v '+(Number(a.daily_realized_pnl||0)>=0?'positive':'negative');
 const positions=a.positions||[];document.getElementById('positions-count').textContent=positions.length;
 document.getElementById('mints').textContent=d.market_data?.unique_mints??0;drawEquity(d.equity_history);
 const pb=document.getElementById('positions');pb.replaceChildren();
 for(const p of positions){const tr=document.createElement('tr');[p.mint,p.symbol,p.quantity,p.entry_price,p.stop_price,p.take_profit_price].forEach(v=>tr.append(cell(v)));pb.append(tr);}
 const tb=document.getElementById('trades');tb.replaceChildren();
 for(const t of d.recent_trades||[]){const tr=document.createElement('tr');[t.timestamp,t.symbol,t.side,t.quantity,t.price,t.fee,t.reason].forEach(v=>tr.append(cell(v)));tb.append(tr);}
 const db=document.getElementById('decisions');db.replaceChildren();
 for(const x of d.recent_decisions||[]){const tr=document.createElement('tr');[x.created_at,x.symbol,x.mint,x.score,x.action,x.reasons].forEach(v=>tr.append(cell(v)));db.append(tr);}
 const hp=document.getElementById('providers');hp.replaceChildren();
 for(const p of d.provider_health||[]){const tr=document.createElement('tr');[
   p.provider,p.circuit_state,p.requests,p.successes,p.failures,p.retries,
   Number(p.average_latency_ms||0).toFixed(1)+' ms',p.last_error||'—'
 ].forEach(v=>tr.append(cell(v)));hp.append(tr);}
 }catch(e){document.getElementById('status').textContent='Dashboard data unavailable · '+e.message;}}
refresh();setInterval(refresh,5000);
</script></body></html>"""


class DashboardServer:
    """Read-only HTTP dashboard restricted to loopback interfaces."""

    def __init__(self, database_path: Path, host: str = "127.0.0.1",
                 port: int = 8765) -> None:
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("dashboard must bind to a loopback interface")
        if not 1024 <= port <= 65535:
            raise ValueError("dashboard port must be between 1024 and 65535")
        self.database_path = database_path
        self.host = host
        self.port = port
        self.server: ThreadingHTTPServer | None = None
        self.thread: Thread | None = None

    def start(self) -> None:
        database_path = self.database_path

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path == "/":
                    body = HTML.encode("utf-8")
                    content_type = "text/html; charset=utf-8"
                    status = 200
                elif self.path == "/api/state":
                    journal = Journal(database_path)
                    try:
                        body = json.dumps(journal.dashboard_snapshot(), default=str).encode("utf-8")
                    finally:
                        journal.close()
                    content_type = "application/json; charset=utf-8"
                    status = 200
                else:
                    body = b'{"error":"not found"}'
                    content_type = "application/json"
                    status = 404
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                return

        self.server = ThreadingHTTPServer((self.host, self.port), Handler)
        self.thread = Thread(target=self.server.serve_forever, daemon=True,
                             name="solana-agent-dashboard")
        self.thread.start()

    def close(self) -> None:
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None
