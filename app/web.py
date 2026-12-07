"""Web quan ly: doi server V2Ray, them/xoa server, xem luu luong + IP.
Chi dung http.server cua Python stdlib, khong can Flask.
Bao mat: neu dat WEB_PASSWORD thi web hoi Basic Auth (user: admin).
"""
import base64
import html as htmlmod
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = """<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>3proxy + V2Ray</title>
<style>
body{font-family:system-ui,Arial,sans-serif;background:#111827;color:#e5e7eb;margin:0;padding:16px;max-width:900px}
h1{font-size:20px;margin:0 0 4px}.sub{color:#9ca3af;font-size:13px;margin-bottom:16px}
.card{background:#1f2937;border:1px solid #374151;border-radius:10px;padding:14px;margin-bottom:14px}
.card h2{font-size:15px;margin:0 0 10px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px}
.box{background:#111827;border:1px solid #374151;border-radius:8px;padding:10px}
.box .k{font-size:12px;color:#9ca3af}.box .v{font-size:16px;font-weight:700;margin-top:2px;word-break:break-all}
table{width:100%;border-collapse:collapse;font-size:14px}
td,th{padding:8px 6px;border-bottom:1px solid #374151;text-align:left;vertical-align:middle}
tr.active td{background:#14532d}
button{background:#2563eb;color:#fff;border:0;border-radius:6px;padding:7px 12px;cursor:pointer;font-size:14px}
button.sec{background:#374151}button.danger{background:#b91c1c}button:disabled{opacity:.5;cursor:wait}
input,select{width:100%;background:#111827;color:#e5e7eb;border:1px solid #4b5563;border-radius:6px;padding:8px;margin:4px 0;box-sizing:border-box}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
#msg{white-space:pre-wrap;background:#111827;border:1px solid #374151;border-radius:8px;padding:10px;min-height:20px;font-size:13px}
.badge{display:inline-block;padding:2px 8px;border-radius:99px;font-size:12px;background:#14532d}
.badge.off{background:#7f1d1d}.badge.direct{background:#713f12}
small{color:#9ca3af}
</style></head><body>
<h1>3proxy + V2Ray</h1>
<div class="sub">Proxy HTTP <b>3128</b> / SOCKS5 <b>1080</b> &rarr; V2Ray &rarr; IP server V2Ray.
Trang tu cap nhat moi 10 giay.</div>

<div class="card"><h2>Trang thai</h2><div class="grid" id="status"></div>
<div class="row" style="margin-top:10px">
<button onclick="notifyNow()">Gui bao cao Telegram ngay</button>
<button class="sec" onclick="setMode('direct')">Dung V2Ray (di thang IP VPS)</button>
<span id="mode"></span></div></div>

<div class="card"><h2>Server V2Ray</h2>
<table><thead><tr><th>Ten</th><th>Loai</th><th>Dia chi</th><th>Trang thai</th><th></th></tr></thead>
<tbody id="servers"></tbody></table></div>

<div class="card"><h2>Them server</h2>
<small>Dan link vmess://, vless://, trojan:// hoac ss:// (lay tu nha cung cap / sub).
Dung gui link qua chat, dan thang vao day.</small>
<input id="link" placeholder="vless://uuid@host:443?security=tls&type=ws#Ten server">
<input id="sname" placeholder="Ten hien thi (de trong thi lay theo link)">
<div class="row"><button onclick="addServer()">Them server</button></div>
<h2 style="margin-top:14px">Subscription</h2>
<input id="suburl" placeholder="https://sub.example.com/xxxx (de trong = dung SUB_URL trong .env)">
<div class="row"><button class="sec" onclick="subUpdate()">Cap nhat tu subscription</button></div>
</div>

<div class="card"><h2>Nhat ky</h2><div id="msg">Dang tai...</div></div>

<script>
async function api(path, body){
  const r = await fetch(path, {method: body ? 'POST' : 'GET',
    headers: {'Content-Type':'application/json'},
    body: body ? JSON.stringify(body) : undefined});
  return r.json();
}
function esc(s){return String(s??'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function say(t){document.getElementById('msg').textContent = t}
async function load(){
  try{
    const st = await api('/api/status');
    if(st.error){say('Loi: '+st.error); return}
    const t = st.traffic || {};
    document.getElementById('status').innerHTML =
      box('Server dang chay', esc(st.active_name||'--') + (st.mode==='direct' ? ' <span class="badge direct">DIRECT</span>' : '')) +
      box('IP VPS (truc tiep)', esc(st.ip_direct||'?')) +
      box('IP ra ngoai (qua V2Ray)', esc(st.ip_exit||'?')) +
      box('Luu luong 10p qua', esc(t.last10m||'?')) +
      box('Luu luong hom nay', esc(t.today||'?')) +
      box('Tong cong', esc(t.total||'?')) +
      box('V2Ray / 3proxy', (st.v2ray_running?'V2Ray: chay':'V2Ray: dung')+' / '+(st.proxy_running?'3proxy: chay':'3proxy: dung')) +
      box('Bao cao Telegram', 'moi '+Math.round((st.notify_interval||600)/60)+' phut');
    document.getElementById('mode').innerHTML = st.mode==='direct'
      ? '<span class="badge direct">Dang di thang, khong qua V2Ray</span>'
      : '<span class="badge">Dang qua V2Ray</span>';
    document.getElementById('servers').innerHTML = (st.servers||[]).map(s =>
      '<tr class="'+(s.id===st.active_id?'active':'')+'"><td>'+esc(s.name)+'</td><td>'+esc(s.protocol)+
      '</td><td>'+esc(s.address)+':'+esc(s.port)+'</td><td>'+(s.id===st.active_id?'Dang dung':'')+
      (s.latency_ms!=null?' ('+s.latency_ms+'ms)':'')+'</td><td><div class="row">'+
      (s.id===st.active_id?'':'<button onclick="sw(\''+s.id+'\')">Doi sang</button>')+
      '<button class="sec" onclick="test(\''+s.id+'\')">Test</button>'+
      '<button class="danger" onclick="del(\''+s.id+'\')">Xoa</button></div></td></tr>').join('')
      || '<tr><td colspan="5">Chua co server nao - dan link o muc Them server.</td></tr>';
  }catch(e){say('Khong noi duoc web: '+e)}
}
function box(k,v){return '<div class="box"><div class="k">'+k+'</div><div class="v">'+v+'</div></div>'}
async function sw(id){say('Dang doi server...'); const r=await api('/api/switch',{id}); say(r.message||r.error||JSON.stringify(r)); load()}
async function del(id){if(!confirm('Xoa server nay?'))return; const r=await api('/api/delete',{id}); say(r.message||r.error||''); load()}
async function test(id){say('Dang test ket noi...'); const r=await api('/api/test',{id}); say(r.message||r.error||JSON.stringify(r)); load()}
async function addServer(){
  const link=document.getElementById('link').value.trim();
  const name=document.getElementById('sname').value.trim();
  if(!link){say('Chua dan link.'); return}
  say('Dang them...'); const r=await api('/api/add',{link,name});
  say(r.message||r.error||''); document.getElementById('link').value=''; load()}
async function subUpdate(){
  say('Dang tai subscription...'); const r=await api('/api/sub-update',{url:document.getElementById('suburl').value.trim()});
  say(r.message||r.error||''); load()}
async function setMode(m){say('Dang doi che do...'); const r=await api('/api/mode',{mode:m}); say(r.message||r.error||''); load()}
async function notifyNow(){say('Dang gui bao cao...'); const r=await api('/api/notify-now',{}); say(r.message||r.error||''); load()}
load(); setInterval(load, 10000);
</script></body></html>
"""


def _public_server(s):
    return {"id": s.get("id"), "name": s.get("name"),
            "protocol": s.get("protocol"), "address": s.get("address"),
            "port": s.get("port"), "latency_ms": s.get("latency_ms")}


class _Handler(BaseHTTPRequestHandler):
    manager = None  # gan tu serve_web
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # giu log gon, khong spam
        pass

    def _auth_ok(self):
        pw = getattr(self.manager, "web_password", "") if self.manager else ""
        if not pw:
            return True
        auth = self.headers.get("Authorization") or ""
        if not auth.startswith("Basic "):
            return False
        try:
            user, _, pwd = base64.b64decode(auth[6:]).decode("utf-8", "ignore").partition(":")
        except Exception:
            return False
        return user == "admin" and pwd == pw

    def _send(self, body, code=200, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_json(self, obj, code=200):
        self._send(json.dumps(obj, ensure_ascii=False), code)

    def _read_json(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n > 0 else b"{}"
            return json.loads(raw.decode("utf-8", "ignore") or "{}")
        except Exception:
            return {}

    def do_GET(self):
        if not self._auth_ok():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="3proxy-v2ray"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path in ("/", "/index.html"):
            self._send(PAGE, 200, "text/html")
        elif self.path == "/api/status":
            try:
                self._send_json(self.manager.get_status())
            except Exception as e:
                self._send_json({"error": str(e)}, 500)
        else:
            self._send_json({"error": "khong co duong dan nay"}, 404)

    def do_POST(self):
        if not self._auth_ok():
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="3proxy-v2ray"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = self._read_json()
        m = self.manager
        try:
            if self.path == "/api/add":
                ok, msg = m.add_server(body.get("link", ""), body.get("name", ""))
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/switch":
                ok, msg = m.switch_server(body.get("id", ""))
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/delete":
                ok, msg = m.delete_server(body.get("id", ""))
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/test":
                self._send_json(m.test_server(body.get("id", "")))
            elif self.path == "/api/mode":
                ok, msg = m.set_mode(body.get("mode", ""))
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/sub-update":
                ok, msg = m.update_from_sub(body.get("url") or None)
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            elif self.path == "/api/notify-now":
                ok, msg = m.notify_now()
                self._send_json({"ok": ok, "message": msg} if ok else {"ok": False, "error": msg})
            else:
                self._send_json({"error": "khong co duong dan nay"}, 404)
        except Exception as e:
            self._send_json({"ok": False, "error": str(e)}, 500)


def serve_web(manager, port):
    _Handler.manager = manager
    srv = ThreadingHTTPServer(("0.0.0.0", int(port)), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv
