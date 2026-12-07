#!/usr/bin/env python3
"""Quan ly 1 container: 3proxy -> V2Ray -> IP server V2Ray.
- Khoi dong 3proxy (3128/1080) + v2ray (socks 127.0.0.1:10808) + web (8080)
- Web doi server: ghi config v2ray moi, restart v2ray, kiem tra IP ra ngoai
- Bot Telegram: bao luu luong 3proxy moi NOTIFY_INTERVAL giay (mac dinh 600 = 10 phut)
Chi dung Python stdlib.
"""
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import telegram as tg
import traffic as traffic_mod
import v2ray_lib
from v2ray_lib import build_config, parse_link, parse_subscription
from web import serve_web

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
LOGS_DIR = DATA_DIR / "logs"
V2RAY_DIR = DATA_DIR / "v2ray"
SERVERS_FILE = DATA_DIR / "servers.json"
STATE_FILE = DATA_DIR / "state.json"
TRAFFIC_FILE = DATA_DIR / "traffic.json"
V2RAY_CONFIG = V2RAY_DIR / "config.json"
PROXY_CONF = DATA_DIR / "3proxy.conf"
PROXY_LOG = LOGS_DIR / "3proxy.log"

PROXY_LOGIN = os.environ.get("PROXY_LOGIN", "duyoka")
PROXY_PASSWORD = os.environ.get("PROXY_PASSWORD", "")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("CHAT_ID", "").strip()
WEB_PORT = int(os.environ.get("WEB_PORT", "8080") or 8080)
WEB_PASSWORD = os.environ.get("WEB_PASSWORD", "")
NOTIFY_INTERVAL = int(os.environ.get("NOTIFY_INTERVAL", "600") or 600)
SUB_URL = os.environ.get("SUB_URL", "").strip()
DRY_RUN = os.environ.get("DRY_RUN", "") in ("1", "true", "yes")
V2RAY_BIN = os.environ.get("V2RAY_BIN", "/usr/local/bin/v2ray")
PROXY_BIN = os.environ.get("PROXY_BIN", "/usr/local/bin/3proxy")

STARTED_AT = time.time()


def log(msg):
    print("[%s] %s" % (datetime.now().strftime("%H:%M:%S"), msg), flush=True)


class Manager:
    def __init__(self):
        self.lock = threading.Lock()
        self.web_password = WEB_PASSWORD
        self.servers = []
        self.active_id = None
        self.mode = "v2ray"  # v2ray | direct
        self.v2ray_proc = None
        self.proxy_proc = None
        self.traffic = traffic_mod.TrafficTracker(TRAFFIC_FILE, PROXY_LOG)
        self.ip_cache = {"direct": None, "exit": None, "at": 0}
        self.last_switch = None
        self._load()
        self._load_state()

    # ---------- luu / tai trang thai ----------
    def _load(self):
        try:
            data = json.loads(SERVERS_FILE.read_text())
            self.servers = data.get("servers", []) if isinstance(data, dict) else data
        except Exception:
            self.servers = []

    def _save_servers(self):
        SERVERS_FILE.parent.mkdir(parents=True, exist_ok=True)
        SERVERS_FILE.write_text(json.dumps({"servers": self.servers},
                                           ensure_ascii=False, indent=1))

    def _load_state(self):
        try:
            st = json.loads(STATE_FILE.read_text())
            self.active_id = st.get("active_id")
            self.mode = st.get("mode", "v2ray")
        except Exception:
            pass
        if self.mode not in ("v2ray", "direct"):
            self.mode = "v2ray"

    def _save_state(self):
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(
            {"active_id": self.active_id, "mode": self.mode}, indent=1))

    def active_server(self):
        if self.mode == "direct":
            return None
        for s in self.servers:
            if s.get("id") == self.active_id:
                return s
        return None

    def active_name(self):
        if self.mode == "direct":
            return "Direct (IP VPS, khong qua V2Ray)"
        s = self.active_server()
        return s.get("name") if s else "(chua chon server)"

    # ---------- sinh config ----------
    def write_v2ray_config(self):
        V2RAY_DIR.mkdir(parents=True, exist_ok=True)
        cfg = build_config(self.active_server())
        V2RAY_CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=1))
        return cfg

    def write_3proxy_config(self, use_logformat=True):
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        lines = [
            "nserver 8.8.8.8",
            "nserver 1.1.1.1",
            "nscache 65536",
            "timeouts 1 5 30 60 180 1800 15 60",
            "log %s D" % PROXY_LOG,
        ]
        if use_logformat:
            lines.append('logformat "%Y-%m-%d %H:%M:%S %U %C %I %O"')
        lines += [
            "auth strong",
            "users %s:CL:%s" % (PROXY_LOGIN, PROXY_PASSWORD),
            "allow %s" % PROXY_LOGIN,
        ]
        if self.mode == "v2ray" and self.active_server():
            # Moi luu luong 3proxy di qua V2Ray (socks trong container)
            lines.append("parent 1000 socks5 127.0.0.1 10808")
        lines += [
            "proxy -p3128 -a",
            "socks -p1080 -a",
        ]
        PROXY_CONF.write_text("\n".join(lines) + "\n")

    # ---------- tien trinh ----------
    def _test_v2ray_config(self):
        if DRY_RUN or not Path(V2RAY_BIN).exists():
            return True, ""
        try:
            r = subprocess.run([V2RAY_BIN, "test", "-config", str(V2RAY_CONFIG)],
                               capture_output=True, text=True, timeout=20)
            if r.returncode == 0:
                return True, ""
            return False, (r.stderr or r.stdout or "loi khong ro")[-300:]
        except Exception as e:
            return False, str(e)

    def _spawn(self, cmd):
        return subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)

    def _stop(self, proc):
        if proc is None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def start_v2ray(self):
        self._stop(self.v2ray_proc)
        self.v2ray_proc = None
        if self.mode == "direct" or not self.active_server():
            log("Che do direct / chua co server: khong chay v2ray.")
            return True
        self.write_v2ray_config()
        ok, err = self._test_v2ray_config()
        if not ok:
            log("Config V2Ray sai, khong khoi dong: %s" % err)
            return False
        if DRY_RUN:
            log("[DRY_RUN] gia lap chay v2ray.")
            return True
        self.v2ray_proc = self._spawn([V2RAY_BIN, "run", "-config", str(V2RAY_CONFIG)])
        time.sleep(1)
        if self.v2ray_proc.poll() is not None:
            log("V2Ray thoat ngay sau khi chay (code %s)." % self.v2ray_proc.returncode)
            self.v2ray_proc = None
            return False
        log("V2Ray dang chay, server: %s" % self.active_name())
        return True

    def start_3proxy(self):
        self._stop(self.proxy_proc)
        self.proxy_proc = None
        self.write_3proxy_config(use_logformat=True)
        if DRY_RUN:
            log("[DRY_RUN] gia lap chay 3proxy.")
            return True
        for use_logformat in (True, False):
            self.write_3proxy_config(use_logformat=use_logformat)
            self.proxy_proc = self._spawn([PROXY_BIN, str(PROXY_CONF)])
            time.sleep(2)
            if self.proxy_proc.poll() is None:
                log("3proxy dang chay (logformat=%s)." % use_logformat)
                return True
            log("3proxy thoat ngay (logformat=%s), thu lai..." % use_logformat)
            self.proxy_proc = None
        log("3proxy khong khoi dong duoc, xem log: %s" % PROXY_LOG)
        return False

    def start_all(self):
        self.start_v2ray()
        self.start_3proxy()

    def restart_all(self):
        self.start_v2ray()
        self.start_3proxy()

    # ---------- IP ----------
    def refresh_ips(self):
        try:
            self.ip_cache["direct"] = traffic_mod.get_ip_direct()
        except Exception:
            pass
        try:
            if self.mode == "v2ray" and self.active_server():
                self.ip_cache["exit"] = traffic_mod.get_ip_via_proxy()
            else:
                self.ip_cache["exit"] = self.ip_cache["direct"]
        except Exception:
            pass
        self.ip_cache["at"] = time.time()

    # ---------- API cho web ----------
    def get_status(self):
        snap = self.traffic.update()
        d_in, d_out = self.traffic.since_last_report()
        return {
            "mode": self.mode,
            "active_id": self.active_id,
            "active_name": self.active_name(),
            "servers": [self._public(s) for s in self.servers],
            "ip_direct": self.ip_cache.get("direct"),
            "ip_exit": self.ip_cache.get("exit"),
            "v2ray_running": True if DRY_RUN else (self.v2ray_proc is not None and self.v2ray_proc.poll() is None),
            "proxy_running": True if DRY_RUN else (self.proxy_proc is not None and self.proxy_proc.poll() is None),
            "traffic": {
                "today": traffic_mod.format_bytes(snap["today_total"]),
                "total": traffic_mod.format_bytes(snap["total_in"] + snap["total_out"]),
                "last10m": traffic_mod.format_bytes(d_in + d_out),
                "source": snap.get("source"),
            },
            "notify_interval": NOTIFY_INTERVAL,
            "uptime_sec": int(time.time() - STARTED_AT),
        }

    @staticmethod
    def _public(s):
        return {"id": s.get("id"), "name": s.get("name"),
                "protocol": s.get("protocol"), "address": s.get("address"),
                "port": s.get("port"), "latency_ms": s.get("latency_ms")}

    def add_server(self, link, name=""):
        try:
            s = parse_link(link)
        except Exception as e:
            return False, "Link sai: %s" % e
        if name.strip():
            s["name"] = name.strip()
        for old in self.servers:
            if (old.get("address") == s["address"] and old.get("port") == s["port"]
                    and old.get("uuid") == s.get("uuid")):
                return False, "Server nay da co roi: %s" % old.get("name")
        with self.lock:
            self.servers.append(s)
            self._save_servers()
            if not self.active_id and self.mode == "v2ray":
                self.active_id = s["id"]
                self._save_state()
        if self.active_id == s["id"]:
            ok, msg = self.switch_server(s["id"])
            return ok, msg
        return True, "Da them server: %s (%s:%s)" % (s["name"], s["address"], s["port"])

    def switch_server(self, sid):
        with self.lock:
            target = None
            for s in self.servers:
                if s.get("id") == sid:
                    target = s
                    break
            if not target:
                return False, "Khong tim thay server."
            old_id, old_mode = self.active_id, self.mode
            self.active_id, self.mode = sid, "v2ray"
            self._save_state()
            if not self.start_v2ray():
                self.active_id, self.mode = old_id, old_mode
                self._save_state()
                self.start_v2ray()
                return False, "V2Ray khong chay duoc voi server nay, da ve lai server cu."
            self.start_3proxy()
            self.last_switch = time.time()
        self.refresh_ips()
        msg = ("Da doi sang server: %s\nIP ra ngoai hien tai: %s"
               % (target.get("name"), self.ip_cache.get("exit") or "?"))
        self._send_telegram("<b>🔄 Da doi server V2Ray</b>\nServer: %s\nIP ra ngoai: <code>%s</code>"
                            % (self._esc(target.get("name")),
                               self._esc(self.ip_cache.get("exit") or "?")))
        return True, msg

    def delete_server(self, sid):
        with self.lock:
            self.servers = [s for s in self.servers if s.get("id") != sid]
            self._save_servers()
            if self.active_id == sid:
                self.active_id = self.servers[0]["id"] if self.servers else None
                self._save_state()
                self.restart_all()
        return True, "Da xoa server."

    def test_server(self, sid):
        target = None
        for s in self.servers:
            if s.get("id") == sid:
                target = s
                break
        if not target:
            return {"ok": False, "error": "Khong tim thay server."}
        t0 = time.time()
        try:
            sock = socket.create_connection((target["address"], int(target["port"])), timeout=5)
            sock.close()
            ms = int((time.time() - t0) * 1000)
            target["latency_ms"] = ms
            self._save_servers()
            return {"ok": True,
                    "message": "Ket noi duoc %s:%s trong %dms (chi test TCP, chua chac V2Ray chay dung)." % (target["address"], target["port"], ms)}
        except Exception as e:
            return {"ok": False, "error": "Khong noi duoc %s:%s - %s" % (target["address"], target["port"], e)}

    def set_mode(self, mode):
        if mode not in ("v2ray", "direct"):
            return False, "Che do khong hop le."
        with self.lock:
            if mode == "v2ray" and not self.active_server():
                return False, "Chua co server V2Ray nao, them server truoc."
            self.mode = mode
            self._save_state()
            self.restart_all()
        self.refresh_ips()
        return True, ("Da chuyen sang di thang IP VPS (khong qua V2Ray)."
                      if mode == "direct" else "Da chuyen sang qua V2Ray: %s" % self.active_name())

    def update_from_sub(self, url=None):
        url = (url or SUB_URL or "").strip()
        if not url:
            return False, "Chua co link subscription (dat SUB_URL trong .env hoac dan vao o tren)."
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "proxy-v2ray/1.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                text = r.read().decode("utf-8", "ignore")
        except Exception as e:
            return False, "Khong tai duoc subscription: %s" % e
        links = parse_subscription(text)
        added = skipped = 0
        for link in links:
            try:
                s = parse_link(link)
            except Exception:
                skipped += 1
                continue
            if any(o.get("address") == s["address"] and o.get("port") == s["port"]
                   and o.get("uuid") == s.get("uuid") for o in self.servers):
                skipped += 1
                continue
            self.servers.append(s)
            added += 1
        self._save_servers()
        return True, "Subscription: them %d server moi, bo qua %d (trung/sai)." % (added, skipped)

    # ---------- Telegram ----------
    @staticmethod
    def _esc(s):
        import html as _h
        return _h.escape(str(s or ""))

    def _send_telegram(self, text):
        if not BOT_TOKEN or not CHAT_ID:
            return False
        ok, err = tg.send_message(BOT_TOKEN, CHAT_ID, text)
        if not ok:
            log("Gui Telegram loi: %s" % err)
        return ok

    def build_report(self, title):
        self.traffic.update()
        d_in, d_out = self.traffic.since_last_report()
        snap = self.traffic.snapshot()
        now = datetime.now().strftime("%H:%M %d/%m/%Y")
        lines = [
            "<b>%s</b>" % self._esc(title),
            "",
            "🖥 Server V2Ray: <b>%s</b>" % self._esc(self.active_name()),
            "🌐 IP ra ngoai: <code>%s</code>" % self._esc(self.ip_cache.get("exit") or "?"),
            "🌐 IP VPS: <code>%s</code>" % self._esc(self.ip_cache.get("direct") or "?"),
            "",
            "⬆️ Upload 10p qua: <b>%s</b>" % traffic_mod.format_bytes(d_in),
            "⬇️ Download 10p qua: <b>%s</b>" % traffic_mod.format_bytes(d_out),
            "📦 Tong 10p qua: <b>%s</b>" % traffic_mod.format_bytes(d_in + d_out),
            "📅 Hom nay: <b>%s</b>" % traffic_mod.format_bytes(snap["today_total"]),
            "📊 Tong cong: <b>%s</b>" % traffic_mod.format_bytes(snap["total_in"] + snap["total_out"]),
            "",
            "🔌 HTTP: 3128 | 🧦 SOCKS5: 1080 | 👤 %s" % self._esc(PROXY_LOGIN),
            "🕒 %s" % now,
        ]
        return "\n".join(lines)

    def notify_now(self):
        if not BOT_TOKEN or not CHAT_ID:
            return False, "Chua dat BOT_TOKEN / CHAT_ID trong .env nen khong gui duoc Telegram."
        self.refresh_ips()
        ok = self._send_telegram(self.build_report("📊 Bao cao luu luong 3proxy"))
        if ok:
            self.traffic.mark_reported()
            return True, "Da gui bao cao Telegram."
        return False, "Gui Telegram that bai, xem log container."

    def notifier_loop(self):
        """Moi 60s cap nhat luu luong + IP; moi NOTIFY_INTERVAL gui bao cao."""
        if NOTIFY_INTERVAL < 60:
            interval = 60
        else:
            interval = NOTIFY_INTERVAL
        log("Bot bao luu luong: moi %d giay. %s"
            % (interval, "da cau hinh Telegram." if BOT_TOKEN and CHAT_ID else "CHUA dat BOT_TOKEN/CHAT_ID - chi ghi log."))
        # Bao khoi dong sau khi he thong on dinh
        time.sleep(20)
        self.refresh_ips()
        if BOT_TOKEN and CHAT_ID:
            self._send_telegram(self.build_report("✅ 3proxy + V2Ray da khoi dong"))
            self.traffic.mark_reported()
        last_report = time.time()
        while True:
            time.sleep(60)
            try:
                self.refresh_ips()
                self.traffic.update()
            except Exception as e:
                log("Loi cap nhat dinh ky: %s" % e)
            if time.time() - last_report >= interval:
                last_report = time.time()
                if BOT_TOKEN and CHAT_ID:
                    if self._send_telegram(self.build_report("📊 Luu luong 3proxy - 10 phut qua")):
                        self.traffic.mark_reported()
                else:
                    snap = self.traffic.snapshot()
                    d_in, d_out = self.traffic.since_last_report()
                    log("Luu luong 10p qua: %s (hom nay %s). Chua dat BOT_TOKEN nen khong gui Telegram."
                        % (traffic_mod.format_bytes(d_in + d_out),
                           traffic_mod.format_bytes(snap["today_total"])))
                    self.traffic.mark_reported()


def main():
    if not PROXY_PASSWORD:
        log("CANH BAO: chua dat PROXY_PASSWORD trong .env - 3proxy se dung mat khau rong!")
    mgr = Manager()
    if SUB_URL:
        ok, msg = mgr.update_from_sub()
        log("Subscription luc khoi dong: %s" % msg)
    mgr.start_all()
    serve_web(mgr, WEB_PORT)
    log("Web doi server chay o cong %d (http://<IP-VPS>:%d)" % (WEB_PORT, WEB_PORT))
    threading.Thread(target=mgr.notifier_loop, daemon=True).start()

    def _stop(signum, frame):
        log("Nhan tin hieu dung, tat 3proxy + v2ray...")
        mgr._stop(mgr.v2ray_proc)
        mgr._stop(mgr.proxy_proc)
        sys.exit(0)

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    log("Da san sang: 3proxy 3128/1080 -> V2Ray -> IP server.")
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
