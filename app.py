#!/usr/bin/env python3
"""ICICI BANK Branch Operations Management - independent local demo server.
Uses Python standard library + SQLite; no third-party packages required.
"""
from __future__ import annotations
import hashlib
import hmac
import json
import os
import re
import shutil
import secrets
import sqlite3
import time
import urllib.request
import urllib.error
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
DATA = BASE / "data"
DB_PATH = DATA / "bank_management.db"
HOST = os.environ.get("BANK_APP_HOST", "127.0.0.1")
PORT = int(os.environ.get("BANK_APP_PORT", "8765"))
SESSION_HOURS = 8
MAX_BODY = 1_000_000
PBKDF2_ROUNDS = 240_000

ROLES = {
    "super_admin": "Super Administrator",
    "bank_management": "Bank Management",
    "branch_manager": "Branch Manager",
    "operations_staff": "Operations Staff",
    "cashier": "Cashier / Teller",
    "loan_staff": "Loan Department Staff",
    "customer": "Customer",
    "auditor": "Auditor / Compliance",
}

MODULES = {
    "customers": "Customer Management", "deposits": "Deposit Management",
    "withdrawals": "Withdrawal Management", "cash": "Cash Management",
    "loans": "Loan Management", "emi": "EMI Management", "fdrd": "FD / RD Management",
    "services": "Customer Services", "tasks": "Operational Tasks",
    "appointments": "Appointments", "notices": "Branch Notices",
    "staff": "Staff Management", "attendance": "Attendance",
}

ALL_STAFF = ["super_admin", "bank_management", "branch_manager", "operations_staff", "cashier", "loan_staff", "auditor"]
MANAGERS = ["super_admin", "bank_management", "branch_manager"]
VIEW_FINANCE = ["super_admin", "bank_management", "branch_manager", "cashier", "loan_staff", "auditor"]
PERMISSIONS = {
    "customers": ALL_STAFF + ["customer"],
    "deposits": VIEW_FINANCE,
    "withdrawals": VIEW_FINANCE,
    "cash": ["super_admin", "bank_management", "branch_manager", "cashier", "auditor"],
    "loans": ["super_admin", "bank_management", "branch_manager", "loan_staff", "auditor"],
    "fdrd": ["super_admin", "bank_management", "branch_manager", "operations_staff", "loan_staff", "auditor"],
    "emi": ["super_admin", "bank_management", "branch_manager", "loan_staff", "auditor"],
    "services": ALL_STAFF + ["customer"],
    "tasks": ALL_STAFF,
    "appointments": ALL_STAFF + ["customer"],
    "notices": ALL_STAFF + ["customer"],
    "staff": ["super_admin", "bank_management", "branch_manager", "auditor"],
    "attendance": ["super_admin", "bank_management", "branch_manager", "operations_staff", "auditor"],
}
WRITE_PERMISSIONS = {
    "customers": ["super_admin", "bank_management", "branch_manager", "operations_staff"],
    "deposits": ["super_admin", "bank_management", "branch_manager", "cashier", "operations_staff"],
    "withdrawals": ["super_admin", "bank_management", "branch_manager", "cashier", "operations_staff"],
    "cash": ["super_admin", "bank_management", "branch_manager", "cashier"],
    "loans": ["super_admin", "bank_management", "branch_manager", "loan_staff"],
    "fdrd": ["super_admin", "bank_management", "branch_manager", "operations_staff", "loan_staff"],
    "emi": ["super_admin", "bank_management", "branch_manager", "loan_staff"],
    "services": ALL_STAFF + ["customer"],
    "tasks": ALL_STAFF,
    "appointments": ALL_STAFF + ["customer"],
    "notices": ["super_admin", "bank_management", "branch_manager"],
    "staff": ["super_admin", "bank_management"],
    "attendance": ["super_admin", "bank_management", "branch_manager", "operations_staff"],
}

NEWS_URL = "https://rbi.org.in/pressreleases_rss.xml"
_news_cache = {"at": 0.0, "items": []}
_login_attempts: dict[str, list[float]] = {}


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def db() -> sqlite3.Connection:
    DATA.mkdir(exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        _, rounds, salt_hex, digest_hex = encoded.split("$")
        actual = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds)).hex()
        return hmac.compare_digest(actual, digest_hex)
    except Exception:
        return False


def init_db() -> None:
    with db() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            role TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            csrf TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            module TEXT NOT NULL,
            title TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            created_by INTEGER NOT NULL REFERENCES users(id),
            updated_by INTEGER NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            version INTEGER NOT NULL DEFAULT 1
        );
        CREATE INDEX IF NOT EXISTS idx_records_module ON records(module, created_at);
        CREATE INDEX IF NOT EXISTS idx_records_status ON records(status);
        CREATE TABLE IF NOT EXISTS record_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            record_id INTEGER NOT NULL,
            module TEXT NOT NULL,
            version INTEGER NOT NULL,
            title TEXT NOT NULL,
            payload TEXT NOT NULL,
            status TEXT NOT NULL,
            changed_by INTEGER NOT NULL REFERENCES users(id),
            changed_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_record_versions ON record_versions(module,record_id,version);
        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(id),
            user_name TEXT,
            role TEXT,
            action TEXT NOT NULL,
            module TEXT,
            record_id INTEGER,
            details TEXT,
            ip TEXT,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """)
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            demo_users = [
                ("System Administrator", "admin@icici.local", "super_admin", "Admin@12345"),
                ("Bank Management", "management@icici.local", "bank_management", "Manage@12345"),
                ("Branch Manager", "manager@icici.local", "branch_manager", "Manager@12345"),
                ("Operations Staff", "staff@icici.local", "operations_staff", "Staff@12345"),
                ("Sample Cashier", "cashier@icici.local", "cashier", "Cashier@12345"),
                ("Loan Officer", "loan@icici.local", "loan_staff", "Loan@12345"),
                ("Sample Customer", "customer@icici.local", "customer", "Customer@12345"),
                ("Compliance Auditor", "auditor@icici.local", "auditor", "Audit@12345"),
            ]
            for name, email, role, password in demo_users:
                conn.execute("INSERT INTO users(name,email,role,password_hash,created_at) VALUES(?,?,?,?,?)",
                             (name, email, role, hash_password(password), now_iso()))
            seed_demo_records(conn)
            defaults = {
                "branch_name": "ICICI BANK",
                "branch_address": "Enter your authorized branch address in Settings",
                "branch_phone": "Not configured",
                "branch_email": "Not configured",
                "branch_ifsc": "Not configured",
                "branch_hours": "Monday–Saturday | Configure official timings",
                "portal_label": "ICICI BANK Branch Operations — Independent Demo",
                "welcome_message": "Explore this ICICI BANK-themed demo for branch services, staff workflows, operational registers and management reporting.",
                "bank_description": "An independent ICICI BANK-themed demo website created to preview branch-management workflows. This is not an official ICICI Bank website or banking system.",
            }
            for key, value in defaults.items():
                conn.execute("INSERT OR IGNORE INTO app_settings(key,value,updated_at) VALUES(?,?,?)", (key, value, now_iso()))


def seed_demo_records(conn: sqlite3.Connection) -> None:
    """Synthetic sample records; every record is clearly flagged SAMPLE DATA."""
    u = {r["role"]: r["id"] for r in conn.execute("SELECT id,role FROM users")}
    today = datetime.now().date()
    examples = [
        ("customers", "Aarav Sharma", {"customer_ref":"CUST-SAMPLE-1001","category":"Savings","phone":"98XXXXXX10","email":"aarav@example.test","account_masked":"XXXXXX1234","branch":"ICICI BANK"}, "Approved", "operations_staff"),
        ("customers", "Meera Verma", {"customer_ref":"CUST-SAMPLE-1002","category":"Current","phone":"97XXXXXX20","email":"meera@example.test","account_masked":"XXXXXX5678","branch":"ICICI BANK"}, "Approved", "operations_staff"),
        ("deposits", "Cash deposit register — sample", {"amount":45000,"category":"Cash","record_date":str(today),"reference":"DEP-SAMPLE-001","customer_ref":"CUST-SAMPLE-1001","notes":"Synthetic example only"}, "Approved", "cashier"),
        ("deposits", "Recurring deposit entry — sample", {"amount":12000,"category":"RD","record_date":str(today),"reference":"DEP-SAMPLE-002","customer_ref":"CUST-SAMPLE-1002","notes":"Synthetic example only"}, "Pending", "operations_staff"),
        ("withdrawals", "Withdrawal service record — sample", {"amount":8000,"category":"Cash counter request","record_date":str(today),"reference":"WDL-SAMPLE-001","customer_ref":"CUST-SAMPLE-1001","notes":"Portal record; not a bank transaction"}, "Approved", "cashier"),
        ("cash", "Opening cash register — sample", {"amount":250000,"record_date":str(today),"kind":"Opening","notes":"Synthetic portal balance"}, "Approved", "cashier"),
        ("fdrd", "Fixed deposit service record — sample", {"customer_ref":"CUST-SAMPLE-1001","product_type":"Fixed Deposit","reference":"FD-SAMPLE-010","amount":100000,"start_date":str(today-timedelta(days=90)),"maturity_date":str(today+timedelta(days=275)),"notes":"Synthetic maturity reminder"}, "Approved", "loan_staff"),
        ("loans", "Home loan application — sample", {"customer_ref":"CUST-SAMPLE-1002","loan_type":"Home Loan","amount":2500000,"application_date":str(today),"officer":"Loan Officer","documents":"Identity, address, income checklist","notes":"Sample application"}, "Pending", "loan_staff"),
        ("emi", "EMI follow-up — sample", {"customer_ref":"CUST-SAMPLE-1001","amount":12500,"due_date":str(today + timedelta(days=5)),"loan_ref":"LOAN-SAMPLE-01","notes":"Sample EMI schedule; not an official quote"}, "Pending", "loan_staff"),
        ("services", "Passbook update request — sample", {"customer_ref":"CUST-SAMPLE-1001","service_type":"Passbook service","priority":"Normal","assigned_department":"Operations","description":"Sample service request"}, "In Progress", "operations_staff"),
        ("tasks", "Complete daily opening checklist", {"assignee":"Operations Staff","due_date":str(today),"priority":"High","description":"Verify branch opening checklist"}, "Pending", "branch_manager"),
        ("appointments", "Customer appointment — sample", {"customer_ref":"CUST-SAMPLE-1002","appointment_date":str(today + timedelta(days=1)),"time":"11:30","department":"Loans","token":"SAMPLE-001"}, "Confirmed", "operations_staff"),
        ("notices", "Welcome to the management portal", {"category":"Portal Notice","body":"This is a sample notice for the independent ICICI BANK-themed demo website. Add authorized notices in this local preview only.","visibility":"Public","published":True}, "Published", "branch_manager"),
        ("staff", "Sample staff — Operations", {"staff_id":"STAFF-SAMPLE-01","designation":"Operations Staff","department":"Operations","email":"staff@icici.local"}, "Active", "bank_management"),
        ("attendance", "Attendance — sample", {"staff_id":"STAFF-SAMPLE-01","record_date":str(today),"check_in":"09:30","check_out":"17:00"}, "Recorded", "operations_staff"),
    ]
    for module, title, payload, status, role in examples:
        uid = u.get(role, u.get("super_admin"))
        conn.execute("INSERT INTO records(module,title,payload,status,created_by,updated_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                     (module, title, json.dumps(payload), status, uid, uid, now_iso(), now_iso()))


def audit(conn: sqlite3.Connection, user: dict | None, action: str, module: str = "", record_id: int | None = None,
          details: str = "", ip: str = "") -> None:
    conn.execute("INSERT INTO audit_logs(user_id,user_name,role,action,module,record_id,details,ip,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                 (user.get("id") if user else None, user.get("name") if user else "System", user.get("role") if user else "system",
                  action, module, record_id, details[:1000], ip[:64], now_iso()))


def safe_user(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "name": row["name"], "email": row["email"], "role": row["role"],
            "role_label": ROLES.get(row["role"], row["role"]), "active": bool(row["active"])}


def parse_record(row: sqlite3.Row) -> dict:
    payload = json.loads(row["payload"])
    return {"id": row["id"], "module": row["module"], "title": row["title"], **payload,
            "status": row["status"], "created_by": row["created_by"], "updated_by": row["updated_by"],
            "created_at": row["created_at"], "updated_at": row["updated_at"], "version": row["version"]}


def public_settings(conn: sqlite3.Connection) -> dict:
    return {r["key"]: r["value"] for r in conn.execute("SELECT key,value FROM app_settings")}


def get_news() -> dict:
    if time.time() - _news_cache["at"] < 900 and _news_cache["items"]:
        return {"source": "RBI Press Releases RSS", "source_url": NEWS_URL, "items": _news_cache["items"], "live": True}
    try:
        req = urllib.request.Request(NEWS_URL, headers={"User-Agent": "BankBranchOperationsPortal/1.0 (RSS reader)"})
        with urllib.request.urlopen(req, timeout=4) as response:
            raw = response.read(1_500_000)
        root = ET.fromstring(raw)
        items = []
        for item in root.findall(".//item")[:10]:
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "https://www.rbi.org.in/").strip()
            pub = (item.findtext("pubDate") or "").strip()
            desc = re.sub(r"<[^>]+>", " ", item.findtext("description") or "").strip()
            if title and (link.startswith("https://www.rbi.org.in") or link.startswith("https://rbi.org.in")):
                items.append({"title": title, "link": link, "date": pub, "summary": desc[:220], "source": "Reserve Bank of India"})
        _news_cache.update({"at": time.time(), "items": items})
        return {"source": "RBI Press Releases RSS", "source_url": NEWS_URL, "items": items, "live": True}
    except Exception as exc:
        # Never invent current news. Return a transparent status instead.
        return {"source": "RBI Press Releases RSS", "source_url": NEWS_URL, "items": [], "live": False,
                "message": "Live feed is temporarily unavailable. Open the official RBI page to view current updates."}


class Handler(BaseHTTPRequestHandler):
    server_version = "BankOperationsPortal/1.0"

    def log_message(self, fmt, *args):
        # Keep console logs concise; do not print request bodies or secrets.
        print(f"[{self.log_date_time_string()}] {self.address_string()} {fmt % args}")

    def _headers(self, status=200, content_type="application/json; charset=utf-8", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
        self.send_header("Cache-Control", "no-store")
        if extra:
            for k, v in extra.items(): self.send_header(k, v)
        self.end_headers()

    def _json(self, data, status=200, extra=None):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._headers(status, extra=extra)
        self.wfile.write(body)

    def _body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > MAX_BODY: raise ValueError("Request too large")
        if length == 0: return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _client_ip(self):
        # Do not trust forwarded headers in this local-only starter server.
        return self.client_address[0]

    def _session(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        morsel = cookie.get("bank_session")
        if not morsel: return None
        token = morsel.value
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        with db() as conn:
            row = conn.execute("SELECT s.csrf,s.expires_at,u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=?", (token_hash,)).fetchone()
            if not row: return None
            if row["expires_at"] < now_iso():
                conn.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,)); return None
            if not row["active"]: return None
            return {**safe_user(row), "csrf": row["csrf"]}

    def _require(self, roles=None, csrf=True):
        user = self._session()
        if not user:
            self._json({"error": "Login required"}, 401); return None
        if roles and user["role"] not in roles:
            self._json({"error": "You do not have permission for this action"}, 403); return None
        if csrf and self.headers.get("X-CSRF-Token", "") != user["csrf"]:
            self._json({"error": "Security token invalid. Refresh and try again."}, 403); return None
        return user

    def do_GET(self):
        parsed = urlparse(self.path); path = parsed.path
        try:
            if path == "/" or path == "/index.html":
                return self._file(STATIC / "index.html", "text/html; charset=utf-8")
            if path.startswith("/static/"):
                name = path.removeprefix("/static/")
                if ".." in name or "/" in name: return self._json({"error":"Not found"},404)
                file = STATIC / name
                mime = {".css":"text/css; charset=utf-8", ".js":"application/javascript; charset=utf-8", ".svg":"image/svg+xml", ".png":"image/png"}.get(file.suffix, "application/octet-stream")
                return self._file(file, mime)
            if path == "/api/session":
                user = self._session()
                if not user: return self._json({"authenticated": False})
                return self._json({"authenticated": True, "user": {k:v for k,v in user.items() if k != "csrf"}, "csrf": user["csrf"], "modules": self._allowed_modules(user["role"])})
            if path == "/api/public":
                with db() as conn:
                    settings = public_settings(conn)
                    raw_notices = conn.execute("SELECT * FROM records WHERE module='notices' AND status='Published' ORDER BY created_at DESC LIMIT 12").fetchall()
                    notices = [parse_record(r) for r in raw_notices if json.loads(r["payload"]).get("visibility", "Public") == "Public"][:6]
                return self._json({"settings": settings, "notices": notices})
            if path == "/api/news": return self._json(get_news())
            user = self._session()
            if path == "/api/dashboard":
                if not user: return self._json({"error":"Login required"},401)
                return self._dashboard(user, parse_qs(parsed.query))
            if path.startswith("/api/records/"):
                if not user: return self._json({"error":"Login required"},401)
                module = path.split("/")[-1]
                if module not in MODULES or user["role"] not in PERMISSIONS[module]: return self._json({"error":"Not allowed"},403)
                with db() as conn:
                    if user["role"] == "customer":
                        rows = conn.execute("SELECT * FROM records WHERE module=? AND (created_by=? OR (module='notices' AND status='Published')) ORDER BY created_at DESC LIMIT 300", (module,user["id"])).fetchall()
                    else:
                        rows = conn.execute("SELECT * FROM records WHERE module=? ORDER BY created_at DESC LIMIT 500", (module,)).fetchall()
                return self._json({"items":[parse_record(r) for r in rows], "module":module, "label":MODULES[module]})
            if path.startswith("/api/history/"):
                if not user: return self._json({"error":"Login required"},401)
                parts=path.strip("/").split("/")
                if len(parts)!=4 or parts[2] not in MODULES: return self._json({"error":"Invalid history request"},400)
                module=parts[2]; rid=int(parts[3])
                if user["role"] not in PERMISSIONS[module]: return self._json({"error":"Not allowed"},403)
                with db() as conn:
                    record=conn.execute("SELECT created_by FROM records WHERE id=? AND module=?",(rid,module)).fetchone()
                    if not record: return self._json({"error":"Record not found"},404)
                    if user["role"]=="customer" and record["created_by"]!=user["id"]: return self._json({"error":"Not allowed"},403)
                    rows=conn.execute("SELECT * FROM record_versions WHERE module=? AND record_id=? ORDER BY version DESC",(module,rid)).fetchall()
                return self._json({"items":[dict(r) for r in rows]})
            if path == "/api/audit":
                if not user: return self._json({"error":"Login required"},401)
                if user["role"] not in ["super_admin","bank_management","branch_manager","auditor"]: return self._json({"error":"Not allowed"},403)
                with db() as conn:
                    rows=conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT 250").fetchall()
                return self._json({"items":[dict(r) for r in rows]})
            if path == "/api/backups":
                if not user: return self._json({"error":"Login required"},401)
                if user["role"] not in ["super_admin","bank_management"]: return self._json({"error":"Not allowed"},403)
                folder=DATA / "backups"; folder.mkdir(exist_ok=True)
                files=sorted(folder.glob("bank-management-*.sqlite3"), key=lambda x:x.stat().st_mtime, reverse=True)
                return self._json({"items":[{"name":f.name,"size":f.stat().st_size,"created":datetime.fromtimestamp(f.stat().st_mtime).astimezone().isoformat(timespec="seconds")} for f in files[:50]]})
            if path.startswith("/api/backups/download/"):
                if not user: return self._json({"error":"Login required"},401)
                if user["role"] not in ["super_admin","bank_management"]: return self._json({"error":"Not allowed"},403)
                name=path.rsplit("/",1)[1]
                if not re.fullmatch(r"bank-management-[0-9T-]+\.sqlite3",name): return self._json({"error":"Invalid backup name"},400)
                file=DATA / "backups" / name
                if not file.exists(): return self._json({"error":"Backup not found"},404)
                data=file.read_bytes(); self._headers(200,"application/octet-stream",{"Content-Disposition":f'attachment; filename="{name}"'})
                self.wfile.write(data); return
            if path == "/api/users":
                if not user: return self._json({"error":"Login required"},401)
                if user["role"] != "super_admin": return self._json({"error":"Not allowed"},403)
                with db() as conn: rows=conn.execute("SELECT id,name,email,role,active,created_at FROM users ORDER BY id").fetchall()
                return self._json({"items":[dict(r) for r in rows], "roles":ROLES})
            if path == "/api/settings":
                if not user: return self._json({"error":"Login required"},401)
                if user["role"] not in MANAGERS: return self._json({"error":"Not allowed"},403)
                with db() as conn: return self._json({"settings":public_settings(conn)})
            return self._json({"error":"Not found"},404)
        except Exception as exc:
            print("GET error:", repr(exc)); return self._json({"error":"Server error"},500)

    def _file(self, path: Path, mime: str):
        if not path.exists() or not path.is_file(): return self._json({"error":"Not found"},404)
        data = path.read_bytes()
        self._headers(200, mime)
        self.wfile.write(data)

    def _allowed_modules(self, role):
        return [m for m in MODULES if role in PERMISSIONS[m]]

    def _dashboard(self, user, query):
        date_filter = query.get("range", ["today"])[0]
        today = datetime.now().date()
        if date_filter == "yesterday": start = today - timedelta(days=1); end = today
        elif date_filter == "7d": start = today - timedelta(days=6); end = today + timedelta(days=1)
        elif date_filter == "30d": start = today - timedelta(days=29); end = today + timedelta(days=1)
        elif date_filter == "month": start = today.replace(day=1); end = today + timedelta(days=1)
        elif date_filter == "year": start = today.replace(month=1,day=1); end = today + timedelta(days=1)
        else: start = today; end = today + timedelta(days=1)
        with db() as conn:
            rows = conn.execute("SELECT * FROM records ORDER BY created_at DESC").fetchall()
            data = [parse_record(r) for r in rows]
            # Customer portal only receives its own related counts; branch-wide money is never exposed.
            if user["role"] == "customer":
                owned = [x for x in data if x.get("created_by") == user["id"]]
                return self._json({"demo":True,"role":user["role"],"customer_records":len(owned),"service_requests":sum(1 for x in owned if x["module"]=="services"),"appointments":sum(1 for x in owned if x["module"]=="appointments"),"pending":sum(1 for x in owned if x["status"] in ("Pending","In Progress"))})
            def in_range(rec):
                stamp = (rec.get("record_date") or rec.get("application_date") or rec.get("created_at", ""))[:10]
                return bool(stamp) and start.isoformat() <= stamp < end.isoformat()
            deposits=[x for x in data if x["module"]=="deposits" and in_range(x)]
            withdrawals=[x for x in data if x["module"]=="withdrawals" and in_range(x)]
            cash=[x for x in data if x["module"]=="cash"]
            loans=[x for x in data if x["module"]=="loans"]
            emi=[x for x in data if x["module"]=="emi"]
            services=[x for x in data if x["module"]=="services"]
            tasks=[x for x in data if x["module"]=="tasks"]
            pending=[x for x in data if x["status"]=="Pending"]
            sum_amount=lambda xs: sum(float(x.get("amount",0) or 0) for x in xs)
            opening = sum_amount([x for x in cash if x.get("kind")=="Opening" and in_range(x)])
            closing = sum_amount([x for x in cash if x.get("kind")=="Closing" and in_range(x)])
            result = {"demo":True,"role":user["role"],"range":date_filter,"deposits":sum_amount(deposits),"withdrawals":sum_amount(withdrawals),
                      "net_movement":sum_amount(deposits)-sum_amount(withdrawals),"deposit_count":len(deposits),"withdrawal_count":len(withdrawals),
                      "opening_cash":opening,"closing_cash":closing,"service_total":len(services),"service_pending":sum(1 for x in services if x["status"] in ("Pending","In Progress")),
                      "service_completed":sum(1 for x in services if x["status"] in ("Resolved","Completed")),"pending_approvals":len(pending),
                      "active_loans":sum(1 for x in loans if x["status"] not in ("Rejected","Closed")),"emi_records":len(emi),
                      "emi_pending":sum(1 for x in emi if x["status"]=="Pending"),"tasks_pending":sum(1 for x in tasks if x["status"]=="Pending"),
                      "cash_difference":closing-opening if closing else 0,"customer_total":sum(1 for x in data if x["module"]=="customers"),
                      "records_total":len(data),"chart":{"deposits":sum_amount(deposits),"withdrawals":sum_amount(withdrawals),"services":len(services),"loans":len(loans),"emi":len(emi)}}
            trend=[]
            for offset in range(6,-1,-1):
                day=today-timedelta(days=offset); key=day.isoformat()
                day_deposits=[x for x in data if x["module"]=="deposits" and (x.get("record_date") or x.get("created_at", ""))[:10]==key]
                day_withdrawals=[x for x in data if x["module"]=="withdrawals" and (x.get("record_date") or x.get("created_at", ""))[:10]==key]
                trend.append({"date":key,"label":day.strftime("%d %b"),"deposits":sum_amount(day_deposits),"withdrawals":sum_amount(day_withdrawals)})
            result["trend"]=trend
            result["loan_status"]={label:sum(1 for x in loans if x["status"]==label) for label in ("Pending","Approved","Rejected","In Progress")}
            result["task_status"]={label:sum(1 for x in tasks if x["status"]==label) for label in ("Pending","In Progress","Completed")}
            result["service_status"]={label:sum(1 for x in services if x["status"]==label) for label in ("Pending","In Progress","Resolved")}
            return self._json(result)

    def do_POST(self): self._mutate("POST")
    def do_PUT(self): self._mutate("PUT")
    def do_DELETE(self): self._mutate("DELETE")

    def _mutate(self, method):
        path = urlparse(self.path).path
        try:
            body = self._body()
            if path == "/api/login" and method == "POST":
                ip=self._client_ip(); now=time.time(); attempts=[t for t in _login_attempts.get(ip,[]) if now-t < 300]
                if len(attempts)>=8: return self._json({"error":"Too many login attempts. Try again in five minutes."},429)
                email=str(body.get("email","")).strip().lower(); password=str(body.get("password","")); role=str(body.get("role",""))
                with db() as conn:
                    row=conn.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
                    if not row or not row["active"] or row["role"] != role or not verify_password(password,row["password_hash"]):
                        attempts.append(now); _login_attempts[ip]=attempts
                        audit(conn,None,"LOGIN_FAILED",details="Invalid credentials or role",ip=ip)
                        return self._json({"error":"Email, password or selected role is incorrect."},401)
                    _login_attempts.pop(ip,None)
                    raw=secrets.token_urlsafe(36); token_hash=hashlib.sha256(raw.encode()).hexdigest(); csrf=secrets.token_urlsafe(24)
                    expires=(datetime.now(timezone.utc)+timedelta(hours=SESSION_HOURS)).astimezone().isoformat(timespec="seconds")
                    conn.execute("INSERT INTO sessions(token_hash,user_id,csrf,expires_at,created_at) VALUES(?,?,?,?,?)",(token_hash,row["id"],csrf,expires,now_iso()))
                    user=safe_user(row); audit(conn,user,"LOGIN",details="Successful login",ip=ip)
                cookie=f"bank_session={raw}; HttpOnly; SameSite=Strict; Path=/; Max-Age={SESSION_HOURS*3600}"
                return self._json({"user":user,"csrf":csrf,"modules":self._allowed_modules(role)},extra={"Set-Cookie":cookie})

            user=self._require(csrf=True)
            if not user: return
            if path == "/api/logout" and method == "POST":
                cookie=SimpleCookie(self.headers.get("Cookie","")); morsel=cookie.get("bank_session")
                with db() as conn:
                    if morsel: conn.execute("DELETE FROM sessions WHERE token_hash=?",(hashlib.sha256(morsel.value.encode()).hexdigest(),))
                    audit(conn,user,"LOGOUT",ip=self._client_ip())
                return self._json({"ok":True},extra={"Set-Cookie":"bank_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})
            if path == "/api/backups" and method == "POST":
                if user["role"] not in ["super_admin","bank_management"]: return self._json({"error":"Backup permission required"},403)
                folder=DATA / "backups"; folder.mkdir(exist_ok=True)
                stamp=datetime.now().astimezone().strftime("%Y%m%dT%H%M%S")
                filename=f"bank-management-{stamp}.sqlite3"; destination=folder / filename
                source=db(); target=sqlite3.connect(destination)
                try: source.backup(target); target.commit()
                finally: target.close(); source.close()
                check=sqlite3.connect(destination); integrity=check.execute("PRAGMA integrity_check").fetchone()[0]; check.close()
                if integrity!="ok":
                    destination.unlink(missing_ok=True); return self._json({"error":"Backup verification failed"},500)
                with db() as conn: audit(conn,user,"BACKUP_CREATED",details=f"Verified backup: {filename}")
                return self._json({"ok":True,"name":filename,"size":destination.stat().st_size},201)
            if path == "/api/change-password" and method == "POST":
                old_password=str(body.get("old_password","")); new_password=str(body.get("new_password",""))
                if len(new_password)<10: return self._json({"error":"New password must contain at least 10 characters"},400)
                cookie=SimpleCookie(self.headers.get("Cookie","")); morsel=cookie.get("bank_session")
                if not morsel: return self._json({"error":"Session expired"},401)
                token_hash=hashlib.sha256(morsel.value.encode()).hexdigest()
                with db() as conn:
                    row=conn.execute("SELECT password_hash FROM users WHERE id=?",(user["id"],)).fetchone()
                    if not row or not verify_password(old_password,row["password_hash"]): return self._json({"error":"Current password is incorrect"},400)
                    conn.execute("UPDATE users SET password_hash=? WHERE id=?",(hash_password(new_password),user["id"]))
                    conn.execute("DELETE FROM sessions WHERE user_id=? AND token_hash<>?",(user["id"],token_hash))
                    audit(conn,user,"PASSWORD_CHANGED",details="User changed own password",ip=self._client_ip())
                return self._json({"ok":True,"message":"Password updated. Other active sessions were signed out."})
            if path.startswith("/api/records/"):
                parts=path.strip("/").split("/"); module=parts[2] if len(parts)>=3 else ""
                if module not in MODULES: return self._json({"error":"Unknown module"},404)
                if user["role"] not in WRITE_PERMISSIONS[module]: return self._json({"error":"You cannot create or modify this module"},403)
                if method == "DELETE" and user["role"] not in MANAGERS: return self._json({"error":"Only management can archive records"},403)
                if method == "POST":
                    title=str(body.get("title","")).strip()[:140]
                    if not title: return self._json({"error":"Title is required"},400)
                    payload=body.get("payload",{})
                    if not isinstance(payload,dict): return self._json({"error":"Invalid record data"},400)
                    clean={str(k)[:60]:str(v)[:1000] if isinstance(v,(str,int,float,bool)) else v for k,v in payload.items()}
                    status="Pending"
                    if module in ("notices",):
                        public_notice = str(clean.get("visibility", "Staff Only")) == "Public"
                        status="Published" if user["role"] in MANAGERS and body.get("publish") and public_notice else "Draft"
                    with db() as conn:
                        cur=conn.execute("INSERT INTO records(module,title,payload,status,created_by,updated_by,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                                         (module,title,json.dumps(clean,ensure_ascii=False),status,user["id"],user["id"],now_iso(),now_iso()))
                        rid=cur.lastrowid; audit(conn,user,"CREATE",module,rid,f"Created {MODULES[module]} record")
                        row=conn.execute("SELECT * FROM records WHERE id=?",(rid,)).fetchone()
                    return self._json({"item":parse_record(row)},201)
                if len(parts)==4:
                    try: rid=int(parts[3])
                    except ValueError: return self._json({"error":"Invalid record id"},400)
                    with db() as conn:
                        row=conn.execute("SELECT * FROM records WHERE id=? AND module=?",(rid,module)).fetchone()
                        if not row: return self._json({"error":"Record not found"},404)
                        if user["role"]=="customer" and row["created_by"]!=user["id"]: return self._json({"error":"Not allowed"},403)
                        if method=="DELETE":
                            conn.execute("INSERT INTO record_versions(record_id,module,version,title,payload,status,changed_by,changed_at) VALUES(?,?,?,?,?,?,?,?)",(rid,module,row["version"],row["title"],row["payload"],row["status"],user["id"],now_iso()))
                            conn.execute("UPDATE records SET status='Archived',updated_by=?,updated_at=?,version=version+1 WHERE id=?",(user["id"],now_iso(),rid))
                            audit(conn,user,"ARCHIVE",module,rid,"Record archived; history retained")
                            return self._json({"ok":True})
                        if method=="PUT":
                            title=str(body.get("title",row["title"])).strip()[:140]
                            old=json.loads(row["payload"]); new=body.get("payload",old)
                            if not isinstance(new,dict): return self._json({"error":"Invalid record data"},400)
                            if row["status"] in ("Approved","Published") and user["role"] not in MANAGERS:
                                return self._json({"error":"Approved records require a management correction workflow"},403)
                            conn.execute("INSERT INTO record_versions(record_id,module,version,title,payload,status,changed_by,changed_at) VALUES(?,?,?,?,?,?,?,?)",(rid,module,row["version"],row["title"],row["payload"],row["status"],user["id"],now_iso()))
                            conn.execute("UPDATE records SET title=?,payload=?,updated_by=?,updated_at=?,version=version+1 WHERE id=?",
                                         (title,json.dumps(new,ensure_ascii=False),user["id"],now_iso(),rid))
                            audit(conn,user,"UPDATE",module,rid,"Record updated; previous version retained in activity trail")
                            row=conn.execute("SELECT * FROM records WHERE id=?",(rid,)).fetchone()
                            return self._json({"item":parse_record(row)})
                return self._json({"error":"Method not supported"},405)
            if path.startswith("/api/approve/") and method == "POST":
                if user["role"] not in MANAGERS: return self._json({"error":"Management approval permission required"},403)
                rid=int(path.rsplit("/",1)[1]); decision=body.get("decision"); reason=str(body.get("reason",""))[:500]
                if decision not in ("Approved","Rejected"): return self._json({"error":"Decision must be Approved or Rejected"},400)
                with db() as conn:
                    row=conn.execute("SELECT * FROM records WHERE id=?",(rid,)).fetchone()
                    if not row: return self._json({"error":"Record not found"},404)
                    if row["created_by"]==user["id"]: return self._json({"error":"Maker-checker rule: you cannot approve your own entry"},403)
                    if row["status"] not in ("Pending","In Progress","Draft"): return self._json({"error":"This record is not awaiting approval"},409)
                    conn.execute("INSERT INTO record_versions(record_id,module,version,title,payload,status,changed_by,changed_at) VALUES(?,?,?,?,?,?,?,?)",(rid,row["module"],row["version"],row["title"],row["payload"],row["status"],user["id"],now_iso()))
                    conn.execute("UPDATE records SET status=?,updated_by=?,updated_at=?,version=version+1 WHERE id=?",(decision,user["id"],now_iso(),rid))
                    audit(conn,user,decision.upper(),row["module"],rid,reason or f"Record {decision.lower()}")
                return self._json({"ok":True,"status":decision})
            if path == "/api/settings" and method == "PUT":
                if user["role"] not in MANAGERS: return self._json({"error":"Management only"},403)
                allowed={"branch_name","branch_address","branch_phone","branch_email","branch_ifsc","branch_hours","portal_label","welcome_message","bank_description"}
                with db() as conn:
                    for key,value in body.items():
                        if key in allowed: conn.execute("INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",(key,str(value)[:500],now_iso()))
                    audit(conn,user,"UPDATE_SETTINGS",details="Branch profile settings updated")
                    return self._json({"ok":True,"settings":public_settings(conn)})
            if path == "/api/users" and method == "POST":
                if user["role"]!="super_admin": return self._json({"error":"Super Administrator only"},403)
                name=str(body.get("name","")).strip()[:100]; email=str(body.get("email","")).strip().lower(); role=body.get("role"); password=str(body.get("password",""))
                if not name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email) or role not in ROLES or len(password)<10:
                    return self._json({"error":"Enter name, valid email, role and password of at least 10 characters"},400)
                with db() as conn:
                    try:
                        cur=conn.execute("INSERT INTO users(name,email,role,password_hash,created_at) VALUES(?,?,?,?,?)",(name,email,role,hash_password(password),now_iso()))
                    except sqlite3.IntegrityError: return self._json({"error":"This email already exists"},409)
                    audit(conn,user,"CREATE_USER",details=f"Created {role} account #{cur.lastrowid}")
                    return self._json({"ok":True,"id":cur.lastrowid},201)
            if path.startswith("/api/users/") and method=="PUT":
                if user["role"]!="super_admin": return self._json({"error":"Super Administrator only"},403)
                uid=int(path.rsplit("/",1)[1]); active=1 if body.get("active") else 0
                if uid==user["id"] and not active: return self._json({"error":"You cannot deactivate your own account"},400)
                with db() as conn:
                    conn.execute("UPDATE users SET active=? WHERE id=?",(active,uid)); conn.execute("DELETE FROM sessions WHERE user_id=?",(uid,))
                    audit(conn,user,"USER_STATUS",details=f"User #{uid} active={active}")
                return self._json({"ok":True})
            return self._json({"error":"Not found"},404)
        except ValueError as exc:
            return self._json({"error":str(exc)},400)
        except Exception as exc:
            print("Mutation error:", repr(exc)); return self._json({"error":"Server error"},500)


def main():
    init_db()
    print("\nICICI BANK — Branch Operations Management (Independent Demo)")
    print(f"Local website: http://{HOST}:{PORT}")
    print("INDEPENDENT DEMO ONLY — sample data; not affiliated with ICICI Bank and not connected to ICICI Bank CBS or real bank transactions.")
    print("Press Ctrl+C to stop.\n")
    server=ThreadingHTTPServer((HOST,PORT),Handler)
    try: server.serve_forever()
    except KeyboardInterrupt: print("\nServer stopped.")
    finally: server.server_close()

if __name__ == "__main__": main()
