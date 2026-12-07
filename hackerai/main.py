import os
import json
import ipaddress
import random
import string
import re
import secrets
import sqlite3
import tempfile
import hashlib
import hmac
import time
import base64
import shutil
import stat
import threading
import zipfile
from contextlib import contextmanager
from datetime import datetime, timedelta
from urllib.parse import urlsplit
from flask import Flask, request, jsonify, render_template, session, redirect, url_for, send_from_directory, has_request_context
from geoip2.database import Reader as GeoIPReader
from geoip2.errors import AddressNotFoundError
from maxminddb.errors import InvalidDatabaseError
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
import requests
from werkzeug.utils import secure_filename
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash
from cryptography.fernet import Fernet, InvalidToken

BASE = os.path.dirname(os.path.abspath(__file__))
INSTANCE_DIR = os.path.join(BASE, "instance")
os.makedirs(INSTANCE_DIR, exist_ok=True)

def load_session_secret():
    configured_secret = os.environ.get("FLASK_SECRET_KEY")
    if configured_secret:
        return configured_secret
    secret_path = os.path.join(INSTANCE_DIR, "flask_secret")
    try:
        with open(secret_path, "x", encoding="utf-8") as secret_file:
            secret = secrets.token_urlsafe(48)
            secret_file.write(secret)
            return secret
    except FileExistsError:
        with open(secret_path, encoding="utf-8") as secret_file:
            secret = secret_file.read().strip()
        if secret:
            return secret
        raise RuntimeError("The session secret file is empty.")

app = Flask(__name__)
app.secret_key = load_session_secret()
account_credentials_cipher = Fernet(base64.urlsafe_b64encode(
    hmac.new(app.secret_key.encode("utf-8"), b"hexzastore-account-credentials-v1", hashlib.sha256).digest()
))
app.config.update(
    PERMANENT_SESSION_LIFETIME=timedelta(days=14),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
    MAX_CONTENT_LENGTH=6 * 1024 * 1024,
)

@app.context_processor
def inject_csrf_token():
    return {"csrf_token": csrf_token}

def csrf_token():
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token

RATE_LIMITS = {
    ("POST", "/login"): (5, 900, 900),
    ("POST", "/api/auth/login"): (10, 300, 900),
    ("POST", "/api/auth/register"): (5, 3600, 900),
    ("POST", "/api/auth/google"): (10, 300, 900),
    ("POST", "/api/ip-check"): (20, 300, 600),
}

@app.before_request
def protect_requests():
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        expected = session.get("_csrf_token", "")
        supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
        if not expected or not supplied or not secrets.compare_digest(expected, supplied):
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Token keamanan tidak valid. Muat ulang halaman."}), 400
            return "Token keamanan tidak valid. Muat ulang halaman.", 400

    rate_limit = RATE_LIMITS.get((request.method, request.path))
    if rate_limit:
        limit, window_seconds, block_seconds = rate_limit
        now = time.time()
        client_key = hmac.new(
            app.secret_key.encode("utf-8"),
            f"{request.path}:{request.remote_addr or 'unknown'}".encode("utf-8"),
            hashlib.sha256
        ).hexdigest()
        with auth_db_connection() as connection:
            row = connection.execute(
                "SELECT window_started, attempts, blocked_until FROM auth_rate_limits WHERE key = ?",
                (client_key,)
            ).fetchone()
            if row and row["blocked_until"] > now:
                response = jsonify({"ok": False, "error": "Terlalu banyak percobaan. Coba lagi nanti."})
                response.status_code = 429
                response.headers["Retry-After"] = str(max(1, int(row["blocked_until"] - now)))
                return response
            if not row or now - row["window_started"] >= window_seconds:
                window_started, attempts, blocked_until = now, 1, 0
            else:
                window_started = row["window_started"]
                attempts = row["attempts"] + 1
                blocked_until = now + block_seconds if attempts > limit else 0
            connection.execute(
                """INSERT INTO auth_rate_limits (key, window_started, attempts, blocked_until)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(key) DO UPDATE SET
                     window_started = excluded.window_started,
                     attempts = excluded.attempts,
                     blocked_until = excluded.blocked_until""",
                (client_key, window_started, attempts, blocked_until)
            )
            connection.execute(
                "DELETE FROM auth_rate_limits WHERE window_started < ? AND blocked_until < ?",
                (now - 86400, now)
            )
        if attempts > limit:
            response = jsonify({"ok": False, "error": "Terlalu banyak percobaan. Coba lagi nanti."})
            response.status_code = 429
            response.headers["Retry-After"] = str(block_seconds)
            return response

@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'self'; "
        "form-action 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline' https://accounts.google.com https://www.google.com/recaptcha/ "
        "https://www.gstatic.com/recaptcha/; connect-src 'self' https://www.google.com/recaptcha/ "
        "https://www.gstatic.com/recaptcha/; frame-src 'self' https://accounts.google.com "
        "https://www.google.com/recaptcha/ https://recaptcha.google.com/recaptcha/ "
        "https://www.youtube.com https://www.youtube-nocookie.com https://maps.google.com "
        "https://www.google.com/maps/; media-src 'self' https:; "
        "font-src 'self' data: https:"
    )
    if request.is_secure or app.config["SESSION_COOKIE_SECURE"]:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response

# --- ERROR HANDLING ---
@app.errorhandler(Exception)
def handle_exception(e):
    if isinstance(e, HTTPException):
        return e
    app.logger.exception("Unhandled application error")
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "error": "Terjadi kesalahan pada server."}), 500
    return "Terjadi kesalahan pada server.", 500

CONFIG_FILE = os.path.join(BASE, "config.json")
INVOICES_DIR = os.path.join(BASE, "invoices")
UPLOAD_DIR = os.path.join(BASE, "uploads")
STOK_DIR = os.path.join(BASE, "stok")
AUTH_DB_PATH = os.environ.get("AUTH_DB_PATH", os.path.join(INSTANCE_DIR, "users.sqlite3"))
BACKUP_DIR = os.path.join(INSTANCE_DIR, "backups")
GEOIP_CITY_DB_PATH = os.environ.get(
    "GEOIP_CITY_DB_PATH",
    os.path.join(INSTANCE_DIR, "geoip", "GeoLite2-City.mmdb")
)
GEOIP_ASN_DB_PATH = os.environ.get(
    "GEOIP_ASN_DB_PATH",
    os.path.join(INSTANCE_DIR, "geoip", "GeoLite2-ASN.mmdb")
)
BACKUP_RETENTION_COUNT = 30
ACCOUNT_RESERVATION_TIMEOUT = timedelta(minutes=60)
BACKUP_FILENAME_RE = re.compile(r"hexzastore_(?:daily|manual|pre-restore)_\d{8}-\d{6}_[a-f0-9]{8}\.zip")
ACCOUNT_ID_PATTERN = re.compile(r"acc_[a-f0-9]{24}")
os.makedirs(INVOICES_DIR, exist_ok=True)
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(STOK_DIR, exist_ok=True)

def connect_auth_db():
    connection = sqlite3.connect(AUTH_DB_PATH, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection

@contextmanager
def auth_db_connection():
    connection = connect_auth_db()
    try:
        with connection:
            yield connection
    finally:
        connection.close()

def init_auth_db():
    db_dir = os.path.dirname(AUTH_DB_PATH) or BASE
    os.makedirs(db_dir, exist_ok=True)
    with auth_db_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT,
                google_sub TEXT UNIQUE,
                created_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS auth_rate_limits (
                key TEXT PRIMARY KEY,
                window_started REAL NOT NULL,
                attempts INTEGER NOT NULL,
                blocked_until REAL NOT NULL DEFAULT 0
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS customer_discounts (
                customer_id INTEGER PRIMARY KEY,
                discount_percent INTEGER NOT NULL CHECK(discount_percent BETWEEN 1 AND 100),
                created_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS account_listings (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                price INTEGER NOT NULL CHECK(price >= 0),
                summary TEXT NOT NULL,
                specs TEXT NOT NULL,
                robux INTEGER NOT NULL CHECK(robux >= 0),
                has_korblox INTEGER NOT NULL DEFAULT 0,
                has_malvi INTEGER NOT NULL DEFAULT 0,
                has_headless INTEGER NOT NULL DEFAULT 0,
                gamepasses_json TEXT NOT NULL,
                animations_json TEXT NOT NULL,
                effects_json TEXT NOT NULL,
                photos_json TEXT NOT NULL,
                credentials_token TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'available'
                    CHECK(status IN ('available', 'reserved', 'sold')),
                invoice_id TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS account_listings_status_idx
            ON account_listings(status, created_at)
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS admin_audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                target TEXT NOT NULL,
                details_json TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS admin_audit_log_created_idx
            ON admin_audit_log(created_at DESC)
        """)

def account_credentials_encrypt(username, password):
    payload = json.dumps({"username": username, "password": password}, ensure_ascii=False).encode("utf-8")
    return account_credentials_cipher.encrypt(payload).decode("ascii")

def account_credentials_decrypt(token):
    payload = account_credentials_cipher.decrypt(token.encode("ascii"))
    credentials = json.loads(payload.decode("utf-8"))
    if not isinstance(credentials, dict):
        raise ValueError("Format kredensial akun tidak valid.")
    return credentials

def account_listing_data(row, include_admin=False):
    listing = {
        "id": row["id"],
        "name": row["name"],
        "price": row["price"],
        "summary": row["summary"],
        "specs": row["specs"],
        "robux": row["robux"],
        "has_korblox": bool(row["has_korblox"]),
        "has_malvi": bool(row["has_malvi"]),
        "has_headless": bool(row["has_headless"]),
        "gamepasses": json.loads(row["gamepasses_json"]),
        "animations": json.loads(row["animations_json"]),
        "effects": json.loads(row["effects_json"]),
        "photos": json.loads(row["photos_json"]),
        "kind": "account",
        "min_order": 1,
        "stock": 1 if row["status"] == "available" else 0,
        "status": row["status"]
    }
    if include_admin:
        listing["invoice_id"] = row["invoice_id"]
    return listing

def get_account_listings(status=None):
    query = "SELECT * FROM account_listings"
    parameters = ()
    if status:
        query += " WHERE status = ?"
        parameters = (status,)
    query += " ORDER BY created_at DESC"
    with auth_db_connection() as connection:
        rows = connection.execute(query, parameters).fetchall()
    return [account_listing_data(row, include_admin=bool(status is None)) for row in rows]

def get_public_account_listings():
    with auth_db_connection() as connection:
        rows = connection.execute(
            """SELECT * FROM account_listings
               ORDER BY created_at DESC"""
        ).fetchall()
    return [account_listing_data(row) for row in rows]

def parse_account_list_lines(value, label):
    if not isinstance(value, str) or len(value) > 4000:
        raise ValueError(f"Daftar {label} tidak valid.")
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    if len(lines) > 30 or any(len(line) > 120 for line in lines):
        raise ValueError(f"Daftar {label} maksimal 30 baris, tiap baris maksimal 120 karakter.")
    return lines

def account_photo_extension(contents):
    if contents.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if contents.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(contents) >= 12 and contents[:4] == b"RIFF" and contents[8:12] == b"WEBP":
        return ".webp"
    return None

def remove_account_photo(photo_path):
    prefix = "/uploads/account-images/"
    if not isinstance(photo_path, str) or not photo_path.startswith(prefix):
        return
    filename = os.path.basename(photo_path)
    if not filename or not re.fullmatch(r"[a-f0-9]{32}\.(?:jpg|png|webp)", filename):
        return
    path = os.path.join(UPLOAD_DIR, "account-images", filename)
    if os.path.isfile(path):
        os.remove(path)

def parse_account_integer(value, label, maximum):
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]{1,13}", str(value)):
        raise ValueError(f"{label} harus berupa bilangan bulat positif atau nol.")
    number = int(value)
    if number > maximum:
        raise ValueError(f"{label} melebihi batas.")
    return number

def normalize_account_listing(data):
    name = data.get("name")
    summary = data.get("summary", "")
    specs = data.get("specs", "")
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
        raise ValueError("Nama listing wajib diisi (maksimal 120 karakter).")
    if not isinstance(summary, str) or len(summary) > 1000:
        raise ValueError("Summary maksimal 1000 karakter.")
    if not isinstance(specs, str) or len(specs) > 3000:
        raise ValueError("Spek akun maksimal 3000 karakter.")
    gamepasses = data.get("gamepasses", [])
    allowed_gamepasses = {"blox_fruits", "adopt_me", "mm2"}
    if (
        not isinstance(gamepasses, list)
        or len(gamepasses) > len(allowed_gamepasses)
        or any(not isinstance(item, str) or item not in allowed_gamepasses for item in gamepasses)
    ):
        raise ValueError("Pilihan gamepass tidak valid.")
    flags = {}
    for key in ("has_korblox", "has_malvi", "has_headless"):
        value = data.get(key, False)
        if not isinstance(value, bool):
            raise ValueError("Status kosmetik akun tidak valid.")
        flags[key] = int(value)
    return {
        "name": name.strip(),
        "price": parse_account_integer(data.get("price"), "Harga", 1_000_000_000_000),
        "summary": summary.strip(),
        "specs": specs.strip(),
        "robux": parse_account_integer(data.get("robux", 0), "Robux", 1_000_000_000),
        **flags,
        "gamepasses_json": json.dumps(list(dict.fromkeys(gamepasses)), ensure_ascii=False),
        "animations_json": json.dumps(parse_account_list_lines(data.get("animations", ""), "animation"), ensure_ascii=False),
        "effects_json": json.dumps(parse_account_list_lines(data.get("effects", ""), "item ber-efek"), ensure_ascii=False)
    }

def normalize_email(value):
    if not isinstance(value, str):
        return ""
    email = value.strip().casefold()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return ""
    return email

def get_customer(customer_id):
    if not customer_id:
        return None
    with auth_db_connection() as connection:
        return connection.execute(
            "SELECT id, name, email, password_hash, google_sub FROM customers WHERE id = ?",
            (customer_id,)
        ).fetchone()

def customer_response(customer):
    with auth_db_connection() as connection:
        discount = connection.execute(
            "SELECT discount_percent FROM customer_discounts WHERE customer_id = ?",
            (customer["id"],)
        ).fetchone()
    return {
        "id": customer["id"],
        "name": customer["name"],
        "email": customer["email"],
        "discount_percent": discount["discount_percent"] if discount else 0
    }

def start_customer_session(customer_id):
    token = session.get("_csrf_token") or secrets.token_urlsafe(32)
    session.clear()
    session["_csrf_token"] = token
    session["customer_id"] = customer_id
    session.permanent = True

def verify_recaptcha(response_token):
    secret = os.environ.get("RECAPTCHA_SECRET_KEY", "").strip()
    site_key = os.environ.get("RECAPTCHA_SITE_KEY", "").strip()
    if not secret or not site_key:
        return False, "reCAPTCHA belum dikonfigurasi di server."
    if not response_token:
        return False, "Centang verifikasi reCAPTCHA terlebih dahulu."
    try:
        response = requests.post(
            "https://www.google.com/recaptcha/api/siteverify",
            data={
                "secret": secret,
                "response": response_token,
                "remoteip": request.remote_addr or ""
            },
            timeout=8
        )
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError) as exc:
        app.logger.warning("reCAPTCHA verification could not complete: %s", exc)
        return None, "Verifikasi CAPTCHA sedang tidak tersedia. Coba lagi."
    return result.get("success") is True, "Verifikasi CAPTCHA gagal."

init_auth_db()

# --- FUNGSI BANTU ---
def load_cfg():
    if not os.path.exists(CONFIG_FILE):
        admin_password = os.environ.get("ADMIN_PASSWORD", "")
        default = {
            "admin_user": os.environ.get("ADMIN_USER", "admin"),
            "admin_pass_hash": generate_password_hash(admin_password) if admin_password else "",
            "wa_number": "6281340314783", "qris_image": "", "profile_url": "",
            "discord_url": "", "whatsapp_group_url": "",
            "spin_wheel_color": "#ff2a55,#000000", "spin_wheel_limit": 1,
            "tutorial_cookie_hp": "", "tutorial_cookie_laptop": "", "tutorial_ress": "", "cara_cepat": "",
            "products": [], "spin_wheel_items": []
        }
        if not admin_password:
            app.logger.warning("Set ADMIN_PASSWORD before creating a new store configuration.")
        save_cfg(default)
        return default
    with open(CONFIG_FILE, encoding="utf-8") as f:
        cfg = json.load(f)
    if "admin_pass" in cfg:
        legacy_password = cfg.pop("admin_pass")
        if isinstance(legacy_password, str) and legacy_password:
            cfg["admin_pass_hash"] = generate_password_hash(legacy_password)
        save_cfg(cfg)
    return cfg

def save_cfg(cfg):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=BASE, delete=False) as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
        temp_path = f.name
    os.replace(temp_path, CONFIG_FILE)

def stock_file_path(product):
    product_id = product.get("id")
    if not isinstance(product_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", product_id):
        raise ValueError("ID produk tidak valid.")
    stock_file = product.get("stock_file")
    if not isinstance(stock_file, str) or not stock_file.strip():
        stock_file = os.path.join("stok", f"{product_id}.txt")
    path = os.path.abspath(os.path.join(BASE, stock_file))
    if os.path.commonpath((STOK_DIR, path)) != STOK_DIR:
        raise ValueError("Lokasi berkas stok harus berada di folder stok.")
    return path

def count_stock(file_path):
    if not os.path.isfile(file_path): return 0
    with open(file_path, encoding="utf-8") as f:
        return len([l for l in f.read().splitlines() if l.strip()])

def validate_external_https_url(value):
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value:
        return ""
    if len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username or parsed.password:
        return None
    if port is not None and not 1 <= port <= 65535:
        return None
    return value

def write_stock_file(file_path, contents):
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=os.path.dirname(file_path), delete=False) as f:
        f.write(contents)
        temp_path = f.name
    os.replace(temp_path, file_path)

def take_stock(file_path, qty):
    if not os.path.isfile(file_path): return []
    with open(file_path, encoding="utf-8") as f:
        lines = [l for l in f.read().splitlines() if l.strip()]
    taken = lines[:qty]
    write_stock_file(file_path, "\n".join(lines[qty:]))
    return taken

# --- ROUTE PUBLIK ---
@app.route("/")
def index(): 
    return render_template("index.html")

@app.route("/api/config")
def api_config():
    cfg = load_cfg()
    products = []
    for p in cfg.get("products", []):
        sf = stock_file_path(p)
        products.append({
            "id": p["id"], "name": p["name"], "desc": p.get("desc", ""),
            "price": p.get("price", 0), "min_order": p.get("min_order", 1),
            "stock": count_stock(sf)
        })
    return jsonify({
        "wa_number": cfg.get("wa_number", ""),
        "discord_url": cfg.get("discord_url", ""),
        "whatsapp_group_url": cfg.get("whatsapp_group_url", ""),
        "qris_image": cfg.get("qris_image", ""),
        "profile_url": cfg.get("profile_url", ""),
        "spin_wheel_color": cfg.get("spin_wheel_color", "#ff2a55,#000000"),
        "spin_wheel_limit": cfg.get("spin_wheel_limit", 1),
        "tutorial_cookie_hp": cfg.get("tutorial_cookie_hp", ""),
        "tutorial_cookie_laptop": cfg.get("tutorial_cookie_laptop", ""),
        "tutorial_cookie": cfg.get(
            "tutorial_cookie",
            cfg.get("tutorial_cookie_hp") or cfg.get("tutorial_cookie_laptop", "")
        ),
        "tutorial_ress": cfg.get("tutorial_ress", ""),
        "cara_cepat": cfg.get("cara_cepat", ""),
        "products": products,
        "accounts": get_public_account_listings(),
        "spin_wheel_items": cfg.get("spin_wheel_items", []),
        "auth": {
            "google_client_id": os.environ.get("GOOGLE_CLIENT_ID", "").strip(),
            "recaptcha_site_key": (
                os.environ.get("RECAPTCHA_SITE_KEY", "").strip()
                if os.environ.get("RECAPTCHA_SECRET_KEY", "").strip() else ""
            )
        }
    })

@app.route("/api/ip-check", methods=["POST"])
def api_ip_check():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "ok": False,
            "error_code": "invalid_ip_format",
            "error": "Data alamat IP tidak valid."
        }), 400
    raw_ip = data.get("ip_address")
    if not isinstance(raw_ip, str) or not raw_ip.strip() or len(raw_ip) > 45:
        return jsonify({
            "ok": False,
            "error_code": "invalid_ip_format",
            "error": "Masukkan alamat IPv4 atau IPv6 yang valid."
        }), 400
    try:
        address = ipaddress.ip_address(raw_ip.strip())
    except ValueError:
        return jsonify({
            "ok": False,
            "error_code": "invalid_ip_format",
            "error": "Format alamat IP tidak valid."
        }), 400
    if not address.is_global:
        return jsonify({
            "ok": False,
            "error_code": "public_ip_only",
            "error": "Hanya alamat IP publik yang dapat diperiksa."
        }), 400
    if not os.path.isfile(GEOIP_CITY_DB_PATH) or not os.path.isfile(GEOIP_ASN_DB_PATH):
        return jsonify({
            "ok": False,
            "error_code": "geoip_database_missing",
            "error": "Database GeoIP lokal belum tersedia."
        }), 503

    try:
        with GeoIPReader(GEOIP_CITY_DB_PATH) as city_reader:
            city_data = city_reader.city(address)
        with GeoIPReader(GEOIP_ASN_DB_PATH) as asn_reader:
            try:
                asn_data = asn_reader.asn(address)
            except AddressNotFoundError:
                asn_data = None
    except AddressNotFoundError:
        return jsonify({
            "ok": False,
            "error_code": "ip_not_found",
            "error": "Data lokasi untuk IP ini tidak ditemukan di database lokal."
        }), 404
    except (OSError, InvalidDatabaseError) as exc:
        app.logger.error("GeoIP database lookup failed: %s", exc)
        return jsonify({
            "ok": False,
            "error_code": "geoip_database_unavailable",
            "error": "Database GeoIP tidak dapat dibaca."
        }), 503

    subdivision = city_data.subdivisions.most_specific
    location = city_data.location
    as_number = asn_data.autonomous_system_number if asn_data else None
    return jsonify({
        "ok": True,
        "ip_address": str(address),
        "isp": (
            asn_data.autonomous_system_organization
            if asn_data and asn_data.autonomous_system_organization else "Tidak diketahui"
        ),
        "as_number": f"AS{as_number}" if as_number else "Tidak diketahui",
        "region": city_data.continent.name or "Tidak diketahui",
        "country": city_data.country.name or "Tidak diketahui",
        "state": subdivision.name or "Tidak diketahui",
        "city": city_data.city.name or "Tidak diketahui",
        "latitude": location.latitude,
        "longitude": location.longitude,
        "location_is_approximate": True
    })

def create_account_invoice(customer, account_ids, wa):
    expire_pending_account_reservations(force=True)
    inv_id = "INV-" + ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    invoice_path = os.path.join(INVOICES_DIR, f"{inv_id}.json")
    now = datetime.now().isoformat()
    with auth_db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        placeholders = ",".join("?" for _ in account_ids)
        rows = connection.execute(
            f"""SELECT id, name, price FROM account_listings
                WHERE id IN ({placeholders}) AND status = 'available'""",
            tuple(account_ids)
        ).fetchall()
        if len(rows) != len(account_ids):
            return jsonify({"ok": False, "error": "Akun sudah tidak tersedia."}), 409
        accounts_by_id = {row["id"]: row for row in rows}
        accounts = [accounts_by_id[account_id] for account_id in account_ids]
        subtotal = sum(account["price"] for account in accounts)
        discount = connection.execute(
            "SELECT discount_percent FROM customer_discounts WHERE customer_id = ?",
            (customer["id"],)
        ).fetchone()
        discount_percent = discount["discount_percent"] if discount else 0
        discount_amount = (subtotal * discount_percent + 50) // 100
        total = subtotal - discount_amount
        for account_id in account_ids:
            cursor = connection.execute(
                """UPDATE account_listings
                   SET status = 'reserved', invoice_id = ?, updated_at = ?
                   WHERE id = ? AND status = 'available'""",
                (inv_id, now, account_id)
            )
            if cursor.rowcount != 1:
                raise RuntimeError("Account reservation invariant failed.")
        invoice = {
            "id": inv_id,
            "wa": wa,
            "customer": {"id": customer["id"], "name": customer["name"], "email": customer["email"]},
            "items": [
                {
                    "id": account["id"],
                    "name": account["name"],
                    "qty": 1,
                    "price": account["price"],
                    "kind": "account"
                }
                for account in accounts
            ],
            "subtotal": subtotal,
            "discount_percent": discount_percent,
            "discount_amount": discount_amount,
            "total": total,
            "status": "PENDING",
            "created_at": now,
            "expires_at": (datetime.fromisoformat(now) + ACCOUNT_RESERVATION_TIMEOUT).isoformat(),
            "bukti": None
        }
        save_json_file(invoice_path, invoice)
        if discount:
            connection.execute(
                "DELETE FROM customer_discounts WHERE customer_id = ?",
                (customer["id"],)
            )
    record_admin_audit(
        "account_listing_reserved",
        inv_id,
        {"account_count": len(account_ids), "customer_id": customer["id"]},
        actor="system"
    )
    return jsonify({
        "ok": True,
        "invoice_id": inv_id,
        "subtotal": subtotal,
        "discount_percent": discount_percent,
        "discount_amount": discount_amount,
        "total": total
    })

@app.route("/api/auth/register", methods=["POST"])
def auth_register():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Data pendaftaran tidak valid."}), 400

    name = data.get("name", "").strip() if isinstance(data.get("name"), str) else ""
    email = normalize_email(data.get("email"))
    password = data.get("password", "")
    password_confirm = data.get("password_confirm", "")
    if not name or len(name) > 100 or not email:
        return jsonify({"ok": False, "error": "Nama atau email tidak valid."}), 400
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
        return jsonify({"ok": False, "error": "Password harus berisi 8 sampai 128 karakter."}), 400
    if password != password_confirm:
        return jsonify({"ok": False, "error": "Konfirmasi password tidak cocok."}), 400

    captcha_site_key = os.environ.get("RECAPTCHA_SITE_KEY", "").strip()
    captcha_secret_key = os.environ.get("RECAPTCHA_SECRET_KEY", "").strip()
    if bool(captcha_site_key) != bool(captcha_secret_key):
        return jsonify({"ok": False, "error": "Konfigurasi reCAPTCHA server belum lengkap."}), 503
    if captcha_site_key:
        captcha_valid, captcha_error = verify_recaptcha(data.get("captcha_token", ""))
        if captcha_valid is None:
            return jsonify({"ok": False, "error": captcha_error}), 503
        if not captcha_valid:
            return jsonify({"ok": False, "error": captcha_error}), 400

    try:
        with auth_db_connection() as connection:
            cursor = connection.execute(
                "INSERT INTO customers (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (name, email, generate_password_hash(password), datetime.now().isoformat())
            )
            customer_id = cursor.lastrowid
    except sqlite3.IntegrityError:
        return jsonify({"ok": False, "error": "Email ini sudah terdaftar."}), 409

    start_customer_session(customer_id)
    return jsonify({"ok": True, "user": customer_response(get_customer(customer_id))}), 201

@app.route("/api/auth/login", methods=["POST"])
def auth_login():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Data login tidak valid."}), 400
    email = normalize_email(data.get("email"))
    password = data.get("password", "")
    if not email or not isinstance(password, str) or not password:
        return jsonify({"ok": False, "error": "Email atau password salah."}), 401

    with auth_db_connection() as connection:
        customer = connection.execute(
            "SELECT id, name, email, password_hash FROM customers WHERE email = ?",
            (email,)
        ).fetchone()
    if not customer or not customer["password_hash"] or not check_password_hash(customer["password_hash"], password):
        return jsonify({"ok": False, "error": "Email atau password salah."}), 401

    start_customer_session(customer["id"])
    return jsonify({"ok": True, "user": customer_response(customer)})

@app.route("/api/auth/google", methods=["POST"])
def auth_google():
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    if not client_id:
        return jsonify({"ok": False, "error": "Google Sign-In belum dikonfigurasi di server."}), 503
    data = request.get_json(silent=True)
    credential = data.get("credential", "") if isinstance(data, dict) else ""
    if not isinstance(credential, str) or not credential:
        return jsonify({"ok": False, "error": "Token Google tidak ditemukan."}), 400

    try:
        claims = id_token.verify_oauth2_token(credential, GoogleRequest(), client_id)
    except ValueError:
        return jsonify({"ok": False, "error": "Token Google tidak valid atau sudah kedaluwarsa."}), 401
    except GoogleAuthError as exc:
        app.logger.warning("Google token verification could not complete: %s", exc)
        return jsonify({"ok": False, "error": "Verifikasi Google sedang tidak tersedia. Coba lagi."}), 503

    email = normalize_email(claims.get("email"))
    google_sub = claims.get("sub")
    if claims.get("email_verified") is not True or not email or not google_sub:
        return jsonify({"ok": False, "error": "Akun Google tidak memiliki email terverifikasi."}), 401
    name = str(claims.get("name") or email.split("@", 1)[0]).strip()[:100]

    try:
        with auth_db_connection() as connection:
            customer = connection.execute(
                "SELECT id, name, email, google_sub FROM customers WHERE google_sub = ?",
                (google_sub,)
            ).fetchone()
            if customer is None:
                customer = connection.execute(
                    "SELECT id, name, email, google_sub FROM customers WHERE email = ?",
                    (email,)
                ).fetchone()
            if customer is None:
                cursor = connection.execute(
                    "INSERT INTO customers (name, email, google_sub, created_at) VALUES (?, ?, ?, ?)",
                    (name, email, google_sub, datetime.now().isoformat())
                )
                customer_id = cursor.lastrowid
            elif customer["google_sub"] not in (None, google_sub):
                return jsonify({"ok": False, "error": "Email ini sudah terhubung ke akun Google lain."}), 409
            else:
                customer_id = customer["id"]
                connection.execute(
                    "UPDATE customers SET google_sub = ? WHERE id = ?",
                    (google_sub, customer_id)
                )
    except sqlite3.IntegrityError:
        return jsonify({"ok": False, "error": "Akun Google ini sudah terhubung ke email lain."}), 409

    start_customer_session(customer_id)
    return jsonify({"ok": True, "user": customer_response(get_customer(customer_id))})

@app.route("/api/auth/me")
def auth_me():
    customer = get_customer(session.get("customer_id"))
    if customer is None:
        session.pop("customer_id", None)
        return jsonify({"authenticated": False})
    return jsonify({"authenticated": True, "user": customer_response(customer)})

@app.route("/api/auth/logout", methods=["POST"])
def auth_logout():
    session.pop("customer_id", None)
    return jsonify({"ok": True})

@app.route("/api/create-invoice", methods=["POST"])
def create_invoice():
    customer = get_customer(session.get("customer_id"))
    if customer is None:
        session.pop("customer_id", None)
        return jsonify({"ok": False, "error": "login_required", "message": "Silakan login untuk melanjutkan pembelian."}), 401
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Data pesanan tidak valid."}), 400
    items = data.get("items", [])
    wa = data.get("wa", "")
    if not isinstance(items, list) or not items:
        return jsonify({"ok": False, "error": "Keranjang kosong atau tidak valid."}), 400
    if not isinstance(wa, str) or not re.fullmatch(r"\+?[0-9]{8,20}", wa.strip()):
        return jsonify({"ok": False, "error": "Nomor WhatsApp tidak valid."}), 400
    wa = wa.strip()
    account_items = [
        item for item in items
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].startswith("acc_")
    ]
    if account_items:
        if len(items) != len(account_items) or len(account_items) > 20:
            return jsonify({"ok": False, "error": "Pesanan akun harus dibuat terpisah dari produk lain."}), 400
        account_ids = []
        for account_item in account_items:
            if not ACCOUNT_ID_PATTERN.fullmatch(account_item["id"]):
                return jsonify({"ok": False, "error": "ID akun tidak valid."}), 400
            raw_qty = account_item.get("qty")
            if isinstance(raw_qty, bool) or str(raw_qty) != "1":
                return jsonify({"ok": False, "error": "Setiap akun hanya dapat dibeli satu kali."}), 400
            account_ids.append(account_item["id"])
        if len(set(account_ids)) != len(account_ids):
            return jsonify({"ok": False, "error": "Akun yang sama tidak dapat dibeli dua kali."}), 400
        return create_account_invoice(customer, account_ids, wa)
    cfg = load_cfg()
    prod_map = {p["id"]: p for p in cfg.get("products", [])}
    quantities = {}
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("id"), str):
            return jsonify({"ok": False, "error": "Item pesanan tidak valid."}), 400
        product_id = it["id"]
        p = prod_map.get(product_id)
        if not p:
            return jsonify({"ok": False, "error": "Produk tidak ditemukan."}), 400
        raw_qty = it.get("qty")
        if isinstance(raw_qty, bool) or not re.fullmatch(r"[0-9]{1,6}", str(raw_qty)):
            return jsonify({"ok": False, "error": "Jumlah produk tidak valid."}), 400
        qty = int(raw_qty)
        if qty < 1:
            return jsonify({"ok": False, "error": "Jumlah produk tidak valid."}), 400
        quantities[product_id] = quantities.get(product_id, 0) + qty

    subtotal = 0
    detail = []
    for product_id, qty in quantities.items():
        p = prod_map[product_id]
        minimum = int(p.get("min_order", 1))
        if qty < minimum:
            return jsonify({"ok": False, "error": f"Minimal beli {minimum} untuk {p['name']}."}), 400
        sf = stock_file_path(p)
        if count_stock(sf) < qty:
            return jsonify({"ok": False, "error": f"Stok {p['name']} habis"}), 400
        subtotal += qty * p.get("price", 0)
        taken = take_stock(sf, qty)
        detail.append({"id": p["id"], "name": p["name"], "qty": qty, "price": p["price"], "items": taken})
    
    inv_id = "INV-" + ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    discount_percent = 0
    discount_amount = 0
    with auth_db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        discount = connection.execute(
            "SELECT discount_percent FROM customer_discounts WHERE customer_id = ?",
            (customer["id"],)
        ).fetchone()
        if discount:
            discount_percent = discount["discount_percent"]
            discount_amount = (subtotal * discount_percent + 50) // 100
        total = subtotal - discount_amount
        inv = {
            "id": inv_id,
            "wa": wa,
            "customer": {"id": customer["id"], "name": customer["name"], "email": customer["email"]},
            "items": detail,
            "subtotal": subtotal,
            "discount_percent": discount_percent,
            "discount_amount": discount_amount,
            "total": total,
            "status": "PENDING",
            "created_at": datetime.now().isoformat(),
            "bukti": None
        }
        save_json_file(os.path.join(INVOICES_DIR, f"{inv_id}.json"), inv)
        if discount:
            connection.execute(
                "DELETE FROM customer_discounts WHERE customer_id = ?",
                (customer["id"],)
            )
    record_admin_audit(
        "product_stock_sold",
        inv_id,
        {
            "customer_id": customer["id"],
            "products": [{"id": item["id"], "qty": item["qty"]} for item in detail],
            "discount_percent": discount_percent
        },
        actor="system"
    )
    return jsonify({
        "ok": True,
        "invoice_id": inv_id,
        "subtotal": subtotal,
        "discount_percent": discount_percent,
        "discount_amount": discount_amount,
        "total": total
    })

@app.route("/api/upload-bukti/<inv_id>", methods=["POST"])
def upload_bukti(inv_id):
    if not re.fullmatch(r"INV-[A-Z0-9]{6}", inv_id):
        return jsonify({"ok": False, "error": "ID invoice tidak valid."}), 400
    expire_pending_account_reservations(force=True)
    invoice_path = os.path.join(INVOICES_DIR, f"{inv_id}.json")
    if not os.path.isfile(invoice_path):
        return jsonify({"ok": False, "error": "Invoice tidak ditemukan."}), 404
    with open(invoice_path, encoding="utf-8") as invoice_file:
        invoice = json.load(invoice_file)
    if invoice.get("status") != "PENDING":
        return jsonify({"ok": False, "error": "Invoice ini tidak lagi menunggu pembayaran."}), 409
    upload = request.files.get("file")
    if not upload or not upload.filename:
        return jsonify({"ok": False, "error": "Pilih file bukti pembayaran."}), 400
    extension = os.path.splitext(secure_filename(upload.filename))[1].lower()
    if extension not in {".jpg", ".jpeg", ".png", ".webp"}:
        return jsonify({"ok": False, "error": "Bukti pembayaran harus berupa gambar JPG, PNG, atau WEBP."}), 400
    contents = upload.stream.read(5 * 1024 * 1024 + 1)
    if len(contents) > 5 * 1024 * 1024:
        return jsonify({"ok": False, "error": "Ukuran bukti pembayaran maksimal 5 MB."}), 413
    filename = f"bukti_{inv_id}{extension}"
    with open(os.path.join(UPLOAD_DIR, filename), "wb") as saved_file:
        saved_file.write(contents)
    invoice["bukti"] = filename
    save_json_file(invoice_path, invoice)
    return jsonify({"ok": True})

@app.route("/invoice/<inv_id>")
def invoice_page(inv_id):
    if not re.fullmatch(r"INV-[A-Z0-9]{6}", inv_id):
        return "Invoice tidak ditemukan.", 404
    return render_template("invoice.html", inv_id=inv_id)

@app.route("/api/invoice/<inv_id>")
def api_invoice(inv_id):
    if not re.fullmatch(r"INV-[A-Z0-9]{6}", inv_id):
        return jsonify({"ok": False, "error": "Invoice tidak ditemukan."}), 404
    expire_pending_account_reservations(force=True)
    invoice_path = os.path.join(INVOICES_DIR, f"{inv_id}.json")
    if not os.path.isfile(invoice_path):
        return jsonify({"ok": False, "error": "Invoice tidak ditemukan."}), 404
    with open(invoice_path, encoding="utf-8") as invoice_file:
        return jsonify({"ok": True, "invoice": json.load(invoice_file)})

@app.route("/api/customer/orders")
def customer_orders():
    customer_id = session.get("customer_id")
    if not customer_id:
        return jsonify({"ok": False, "error": "login_required"}), 401
    expire_pending_account_reservations(force=True)
    orders = []
    for filename in os.listdir(INVOICES_DIR):
        if not re.fullmatch(r"INV-[A-Z0-9]{6}\.json", filename):
            continue
        try:
            with open(os.path.join(INVOICES_DIR, filename), encoding="utf-8") as invoice_file:
                invoice = json.load(invoice_file)
        except (OSError, json.JSONDecodeError) as exc:
            app.logger.error("Could not read invoice %s for customer order history: %s", filename, exc)
            continue
        owner = invoice.get("customer")
        owner_id = owner.get("id") if isinstance(owner, dict) else None
        if isinstance(owner_id, bool):
            continue
        try:
            if int(owner_id) != int(customer_id):
                continue
        except (TypeError, ValueError):
            continue
        items = invoice.get("items", [])
        if not isinstance(items, list):
            items = []
        created_at = invoice.get("created_at", "")
        if not isinstance(created_at, str):
            created_at = ""
        orders.append({
            "id": invoice.get("id", filename[:-5]),
            "created_at": created_at,
            "expires_at": invoice.get("expires_at"),
            "status": invoice.get("status", "UNKNOWN"),
            "total": invoice.get("total", 0),
            "has_bukti": bool(invoice.get("bukti")),
            "items": [
                {
                    "name": item.get("name", "Item"),
                    "qty": item.get("qty", 1),
                    "kind": item.get("kind", "product")
                }
                for item in items if isinstance(item, dict)
            ]
        })
    orders.sort(key=lambda order: order["created_at"], reverse=True)
    return jsonify({"ok": True, "orders": orders[:100]})

@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)

def save_json_file(path, data):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=os.path.dirname(path), delete=False) as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        temp_path = f.name
    os.replace(temp_path, path)

def record_admin_audit(action, target, details=None, actor=None):
    details = details or {}
    if not isinstance(details, dict):
        raise ValueError("Detail audit harus berupa objek.")
    details_json = json.dumps(details, ensure_ascii=False)
    if len(details_json) > 4000:
        raise ValueError("Detail audit terlalu besar.")
    if actor is None:
        actor = "admin" if has_request_context() and session.get("admin") else "system"
    with auth_db_connection() as connection:
        connection.execute(
            """INSERT INTO admin_audit_log (created_at, actor, action, target, details_json)
               VALUES (?, ?, ?, ?, ?)""",
            (datetime.now().isoformat(), actor, action[:80], str(target)[:200], details_json)
        )

_maintenance_lock = threading.Lock()
_last_maintenance_run = 0.0
_last_backup_error = ""
_last_expiry_error = ""
_expiry_scan_lock = threading.Lock()
_last_expiry_scan = 0.0

def expire_pending_account_reservations(force=False):
    global _last_expiry_scan, _last_expiry_error
    now_monotonic = time.monotonic()
    if not force and now_monotonic - _last_expiry_scan < 30:
        return 0
    if not _expiry_scan_lock.acquire(blocking=force):
        return 0
    expired_count = 0
    try:
        now = datetime.now()
        for filename in os.listdir(INVOICES_DIR):
            if not re.fullmatch(r"INV-[A-Z0-9]{6}\.json", filename):
                continue
            invoice_path = os.path.join(INVOICES_DIR, filename)
            try:
                with open(invoice_path, encoding="utf-8") as invoice_file:
                    invoice = json.load(invoice_file)
            except (OSError, json.JSONDecodeError) as exc:
                app.logger.error("Could not read invoice %s during expiry scan: %s", filename, exc)
                continue
            items = invoice.get("items", [])
            if invoice.get("status") != "PENDING" or not isinstance(items, list):
                continue
            account_items = [
                item for item in items
                if isinstance(item, dict) and item.get("kind") == "account"
            ]
            if not account_items or len(account_items) != len(items):
                continue
            try:
                created_at = datetime.fromisoformat(invoice["created_at"])
            except (KeyError, TypeError, ValueError):
                app.logger.warning("Pending account invoice %s has no valid creation time.", invoice.get("id", filename))
                continue
            comparison_now = datetime.now(created_at.tzinfo) if created_at.tzinfo else now
            if comparison_now - created_at < ACCOUNT_RESERVATION_TIMEOUT:
                continue
            account_ids = [item.get("id") for item in account_items]
            if any(not isinstance(account_id, str) or not ACCOUNT_ID_PATTERN.fullmatch(account_id) for account_id in account_ids):
                app.logger.error("Pending account invoice %s contains invalid account IDs.", filename)
                continue
            if len(set(account_ids)) != len(account_ids):
                app.logger.error("Pending account invoice %s contains duplicate account IDs.", filename)
                continue
            with auth_db_connection() as connection:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    with open(invoice_path, encoding="utf-8") as invoice_file:
                        latest_invoice = json.load(invoice_file)
                except (OSError, json.JSONDecodeError) as exc:
                    app.logger.error("Could not re-read invoice %s during expiry: %s", filename, exc)
                    continue
                if latest_invoice.get("status") != "PENDING":
                    continue
                reserved = connection.execute(
                    "SELECT id FROM account_listings WHERE status = 'reserved' AND invoice_id = ?",
                    (latest_invoice.get("id"),)
                ).fetchall()
                if {row["id"] for row in reserved} != set(account_ids):
                    app.logger.error("Account reservation mismatch while expiring invoice %s.", filename)
                    continue
                connection.execute(
                    """UPDATE account_listings
                       SET status = 'available', invoice_id = NULL, updated_at = ?
                       WHERE status = 'reserved' AND invoice_id = ?""",
                    (datetime.now().isoformat(), latest_invoice["id"])
                )
                latest_invoice["status"] = "EXPIRED"
                latest_invoice["expired_at"] = datetime.now().isoformat()
                save_json_file(invoice_path, latest_invoice)
            record_admin_audit(
                "account_reservation_expired",
                latest_invoice["id"],
                {"account_count": len(account_ids)},
                actor="system"
            )
            expired_count += 1
        _last_expiry_scan = time.monotonic()
        _last_expiry_error = ""
    except (OSError, sqlite3.Error, ValueError) as exc:
        _last_expiry_error = str(exc)
        app.logger.exception("Account reservation expiry scan failed.")
        if force:
            raise
    finally:
        _expiry_scan_lock.release()
    return expired_count

def _snapshot_auth_database(destination_path):
    source = connect_auth_db()
    destination = sqlite3.connect(destination_path)
    try:
        source.backup(destination)
        destination.commit()
    finally:
        destination.close()
        source.close()

def _backup_file_entries():
    if not os.path.isfile(CONFIG_FILE):
        raise FileNotFoundError("File konfigurasi toko tidak ditemukan.")
    entries = [(CONFIG_FILE, "config.json")]
    for source_root, archive_root in (
        (INVOICES_DIR, "invoices"),
        (UPLOAD_DIR, "uploads"),
        (STOK_DIR, "stok")
    ):
        if not os.path.isdir(source_root):
            continue
        for root, directories, filenames in os.walk(source_root, followlinks=False):
            directories[:] = sorted(
                directory for directory in directories
                if not os.path.islink(os.path.join(root, directory))
            )
            for filename in sorted(filenames):
                path = os.path.join(root, filename)
                if os.path.islink(path):
                    continue
                relative = os.path.relpath(path, source_root)
                archive_name = os.path.join(archive_root, relative).replace(os.sep, "/")
                entries.append((path, archive_name))
    return entries

def _prune_backups():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    backups = [
        os.path.join(BACKUP_DIR, filename)
        for filename in os.listdir(BACKUP_DIR)
        if BACKUP_FILENAME_RE.fullmatch(filename)
    ]
    backups.sort(key=os.path.getmtime, reverse=True)
    for old_backup in backups[BACKUP_RETENTION_COUNT:]:
        os.remove(old_backup)

def create_store_backup(kind="manual", actor=None):
    global _last_backup_error
    if kind not in {"daily", "manual", "pre-restore"}:
        raise ValueError("Jenis backup tidak valid.")
    os.makedirs(BACKUP_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    filename = f"hexzastore_{kind}_{timestamp}_{secrets.token_hex(4)}.zip"
    backup_path = os.path.join(BACKUP_DIR, filename)
    temporary_archive = None
    try:
        with tempfile.TemporaryDirectory(prefix="hexzastore-backup-", dir=INSTANCE_DIR) as temporary_dir:
            database_snapshot = os.path.join(temporary_dir, "users.sqlite3")
            _snapshot_auth_database(database_snapshot)
            entries = _backup_file_entries()
            archive_names = [archive_name for _, archive_name in entries] + ["users.sqlite3"]
            manifest = {
                "version": 1,
                "created_at": datetime.now().isoformat(),
                "files": sorted(archive_names)
            }
            with tempfile.NamedTemporaryFile(dir=BACKUP_DIR, suffix=".tmp", delete=False) as temp_file:
                temporary_archive = temp_file.name
            with zipfile.ZipFile(temporary_archive, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
                for directory in ("invoices/", "uploads/", "stok/"):
                    archive.writestr(directory, "")
                for path, archive_name in entries:
                    archive.write(path, archive_name)
                archive.write(database_snapshot, "users.sqlite3")
        os.replace(temporary_archive, backup_path)
        temporary_archive = None
        _prune_backups()
        record_admin_audit(
            "backup_created",
            filename,
            {"type": kind},
            actor=actor
        )
        _last_backup_error = ""
        return {"name": filename, "size": os.path.getsize(backup_path)}
    except (OSError, sqlite3.Error, zipfile.BadZipFile):
        if temporary_archive and os.path.exists(temporary_archive):
            os.remove(temporary_archive)
        raise

def ensure_daily_backup():
    today = datetime.now().strftime("%Y%m%d")
    prefix = f"hexzastore_daily_{today}-"
    if os.path.isdir(BACKUP_DIR) and any(
        filename.startswith(prefix) and BACKUP_FILENAME_RE.fullmatch(filename)
        for filename in os.listdir(BACKUP_DIR)
    ):
        return None
    return create_store_backup("daily", actor="system")

def list_store_backups():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    backups = []
    for filename in os.listdir(BACKUP_DIR):
        path = os.path.join(BACKUP_DIR, filename)
        if not BACKUP_FILENAME_RE.fullmatch(filename) or not os.path.isfile(path):
            continue
        created_at = datetime.fromtimestamp(os.path.getmtime(path)).isoformat(timespec="seconds")
        backups.append({
            "name": filename,
            "kind": filename.split("_", 2)[1],
            "created_at": created_at,
            "size": os.path.getsize(path)
        })
    return sorted(backups, key=lambda backup: backup["created_at"], reverse=True)

def _extract_and_validate_backup(backup_path, destination):
    allowed_roots = {"invoices", "uploads", "stok"}
    seen_files = set()
    total_size = 0
    with zipfile.ZipFile(backup_path, "r") as archive:
        members = archive.infolist()
        if len(members) > 100000:
            raise ValueError("Backup berisi terlalu banyak file.")
        for member in members:
            raw_name = member.filename
            name = raw_name.replace("\\", "/")
            parts = name.rstrip("/").split("/")
            if (
                not name or name.startswith("/") or re.match(r"^[A-Za-z]:", name)
                or any(part in {"", ".", ".."} for part in parts)
            ):
                raise ValueError("Backup berisi jalur file yang tidak aman.")
            if parts[0] in {"manifest.json", "config.json", "users.sqlite3"}:
                if len(parts) != 1:
                    raise ValueError("Struktur backup tidak valid.")
            elif parts[0] not in allowed_roots or len(parts) < 2:
                if not (member.is_dir() and parts[0] in allowed_roots and len(parts) == 1):
                    raise ValueError("Backup berisi file di lokasi yang tidak diizinkan.")
            mode = (member.external_attr >> 16) & 0o170000
            if stat.S_ISLNK(mode):
                raise ValueError("Backup tidak boleh berisi symbolic link.")
            if not member.is_dir():
                if name in seen_files:
                    raise ValueError("Backup berisi nama file duplikat.")
                seen_files.add(name)
                total_size += member.file_size
                if total_size > 2 * 1024 * 1024 * 1024:
                    raise ValueError("Ukuran hasil ekstraksi backup melebihi batas 2 GB.")

        required_files = {"manifest.json", "config.json", "users.sqlite3"}
        if not required_files.issubset(seen_files):
            raise ValueError("Backup tidak memiliki file inti yang diperlukan.")
        for root in allowed_roots:
            os.makedirs(os.path.join(destination, root), exist_ok=True)
        for member in members:
            parts = member.filename.replace("\\", "/").rstrip("/").split("/")
            target = os.path.join(destination, *parts)
            if member.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with archive.open(member, "r") as source, open(target, "xb") as target_file:
                shutil.copyfileobj(source, target_file)
        with open(os.path.join(destination, "manifest.json"), encoding="utf-8") as manifest_file:
            manifest = json.load(manifest_file)
        actual_files = seen_files - {"manifest.json"}
        if (
            not isinstance(manifest, dict)
            or manifest.get("version") != 1
            or not isinstance(manifest.get("files"), list)
            or any(not isinstance(name, str) for name in manifest["files"])
            or set(manifest["files"]) != actual_files
        ):
            raise ValueError("Manifest backup tidak cocok dengan isi arsip.")

    with open(os.path.join(destination, "config.json"), encoding="utf-8") as config_file:
        restored_config = json.load(config_file)
    if not isinstance(restored_config, dict) or not isinstance(restored_config.get("products", []), list):
        raise ValueError("Konfigurasi di dalam backup tidak valid.")
    database_path = os.path.join(destination, "users.sqlite3")
    connection = sqlite3.connect(database_path)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if not integrity or integrity[0] != "ok" or not {"customers", "account_listings"}.issubset(tables):
            raise ValueError("Database di dalam backup tidak valid.")
    finally:
        connection.close()
    return database_path

def _restore_database_snapshot(snapshot_path):
    source = sqlite3.connect(snapshot_path)
    destination = connect_auth_db()
    try:
        source.backup(destination)
        destination.commit()
    finally:
        destination.close()
        source.close()

def restore_store_backup(filename):
    if not isinstance(filename, str) or not BACKUP_FILENAME_RE.fullmatch(filename):
        raise ValueError("Nama backup tidak valid.")
    backup_path = os.path.join(BACKUP_DIR, filename)
    if not os.path.isfile(backup_path):
        raise FileNotFoundError("File backup tidak ditemukan.")

    safety_backup = create_store_backup("pre-restore", actor="admin")
    stage_root = tempfile.mkdtemp(prefix="hexzastore-restore-", dir=INSTANCE_DIR)
    payload_dir = os.path.join(stage_root, "payload")
    rollback_dir = os.path.join(stage_root, "rollback")
    os.makedirs(payload_dir)
    os.makedirs(rollback_dir)
    rollback_database = os.path.join(rollback_dir, "users.sqlite3")
    moved_paths = []
    installed_paths = []
    database_restore_attempted = False
    try:
        _snapshot_auth_database(rollback_database)
        restored_database = _extract_and_validate_backup(backup_path, payload_dir)
        for relative in ("config.json", "invoices", "uploads", "stok"):
            source = os.path.join(payload_dir, relative)
            destination = os.path.join(BASE, relative)
            previous = os.path.join(rollback_dir, relative)
            if os.path.lexists(destination):
                os.makedirs(os.path.dirname(previous), exist_ok=True)
                os.replace(destination, previous)
                moved_paths.append((destination, previous))
            os.replace(source, destination)
            installed_paths.append(destination)
        database_restore_attempted = True
        _restore_database_snapshot(restored_database)
        init_auth_db()
    except (OSError, sqlite3.Error, zipfile.BadZipFile, ValueError):
        rollback_failed = False
        if database_restore_attempted:
            try:
                _restore_database_snapshot(rollback_database)
                init_auth_db()
            except (OSError, sqlite3.Error) as rollback_error:
                app.logger.exception("Database rollback after backup restoration failed: %s", rollback_error)
                rollback_failed = True
        for installed in reversed(installed_paths):
            try:
                if os.path.isdir(installed) and not os.path.islink(installed):
                    shutil.rmtree(installed)
                elif os.path.lexists(installed):
                    os.remove(installed)
            except OSError as rollback_error:
                app.logger.exception("Could not remove restored path %s: %s", installed, rollback_error)
                rollback_failed = True
        for destination, previous in reversed(moved_paths):
            try:
                if os.path.lexists(previous):
                    os.replace(previous, destination)
            except OSError as rollback_error:
                app.logger.exception("Could not restore prior path %s: %s", destination, rollback_error)
                rollback_failed = True
        if rollback_failed:
            raise RuntimeError("Backup restoration failed and rollback was incomplete.")
        raise
    finally:
        try:
            shutil.rmtree(stage_root)
        except FileNotFoundError:
            pass
        except OSError as cleanup_error:
            app.logger.warning("Could not clean backup restoration staging directory: %s", cleanup_error)
    record_admin_audit(
        "backup_restored",
        filename,
        {"safety_backup": safety_backup["name"]},
        actor="admin"
    )
    return {"name": filename, "safety_backup": safety_backup["name"]}

def run_periodic_maintenance():
    global _last_maintenance_run, _last_backup_error, _last_expiry_error
    if app.testing or not _maintenance_lock.acquire(blocking=False):
        return
    try:
        now_monotonic = time.monotonic()
        if now_monotonic - _last_maintenance_run < 30:
            return
        _last_maintenance_run = now_monotonic
        try:
            expire_pending_account_reservations()
        except (OSError, sqlite3.Error, ValueError) as exc:
            _last_expiry_error = str(exc)
        try:
            ensure_daily_backup()
        except (OSError, sqlite3.Error, zipfile.BadZipFile) as exc:
            _last_backup_error = str(exc)
            app.logger.exception("Scheduled store backup failed.")
    finally:
        _maintenance_lock.release()

@app.before_request
def run_request_maintenance():
    run_periodic_maintenance()

# --- ROUTE ADMIN ---
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        cfg = load_cfg()
        password = request.form.get("password", "")
        password_hash = cfg.get("admin_pass_hash", "")
        if (
            request.form.get("username") == cfg.get("admin_user")
            and isinstance(password, str)
            and isinstance(password_hash, str)
            and password_hash
            and check_password_hash(password_hash, password)
        ):
            session.clear()
            session["admin"] = True
            return redirect(url_for("admin"))
        return "Login gagal.", 401
    return render_template("login.html")

@app.route("/logout", methods=["POST"])
def logout(): 
    session.pop("admin", None)
    return redirect(url_for("index"))

@app.route("/admin")
def admin():
    if not session.get("admin"): return redirect(url_for("login"))
    return render_template("admin.html")

@app.route("/api/admin/save", methods=["POST"])
def admin_save():
    if not session.get("admin"): return jsonify({"ok": False}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Data pengaturan tidak valid."}), 400
    cfg = load_cfg()
    for key in ("discord_url", "whatsapp_group_url"):
        if key in data:
            url = validate_external_https_url(data[key])
            if url is None:
                return jsonify({"ok": False, "error": "Tautan Discord dan grup WhatsApp harus berupa URL HTTPS yang valid."}), 400
            data[key] = url
    if "products" in data:
        if not isinstance(data["products"], list):
            return jsonify({"ok": False, "error": "Daftar produk tidak valid."}), 400
        existing_products = {
            product.get("id"): product
            for product in cfg.get("products", [])
            if isinstance(product, dict) and product.get("id")
        }
        products = []
        for product in data["products"]:
            if (
                not isinstance(product, dict)
                or not isinstance(product.get("id"), str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", product["id"])
                or ACCOUNT_ID_PATTERN.fullmatch(product["id"])
            ):
                return jsonify({"ok": False, "error": "Data produk tidak valid."}), 400
            product = dict(product)
            if (
                not isinstance(product.get("name"), str)
                or not product["name"].strip()
                or len(product["name"]) > 120
                or not isinstance(product.get("desc", ""), str)
                or len(product.get("desc", "")) > 1000
            ):
                return jsonify({"ok": False, "error": "Nama atau deskripsi produk tidak valid."}), 400
            try:
                product["price"] = int(product.get("price", 0))
                product["min_order"] = int(product.get("min_order", 1))
            except (TypeError, ValueError):
                return jsonify({"ok": False, "error": "Harga atau minimal order tidak valid."}), 400
            if product["price"] < 0 or not 1 <= product["min_order"] <= 1000000:
                return jsonify({"ok": False, "error": "Harga atau minimal order di luar batas."}), 400
            previous = existing_products.get(product["id"], {})
            product.setdefault("stock_file", previous.get("stock_file", os.path.join("stok", f"{product['id']}.txt")))
            try:
                stock_file_path(product)
            except ValueError as exc:
                return jsonify({"ok": False, "error": str(exc)}), 400
            products.append(product)
        data["products"] = products
    if "tutorial_cookie" in data:
        cfg["tutorial_cookie_hp"] = ""
        cfg["tutorial_cookie_laptop"] = ""
    new_admin_password = data.pop("admin_pass", None)
    if new_admin_password is not None:
        if not isinstance(new_admin_password, str):
            return jsonify({"ok": False, "error": "Password admin tidak valid."}), 400
        if new_admin_password:
            if len(new_admin_password) < 12 or len(new_admin_password) > 128:
                return jsonify({"ok": False, "error": "Password admin harus 12 sampai 128 karakter."}), 400
            cfg["admin_pass_hash"] = generate_password_hash(new_admin_password)
    cfg.update(data)
    save_cfg(cfg)
    record_admin_audit(
        "store_settings_saved",
        "store",
        {
            "fields": sorted(data.keys()),
            "product_count": len(data["products"]) if isinstance(data.get("products"), list) else None
        }
    )
    return jsonify({"ok": True})

@app.route("/api/admin/accounts")
def admin_accounts():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    response = jsonify({"ok": True, "accounts": get_account_listings()})
    response.headers["Cache-Control"] = "no-store"
    return response

@app.route("/api/admin/accounts/<account_id>/credentials")
def admin_account_credentials(account_id):
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    if not ACCOUNT_ID_PATTERN.fullmatch(account_id):
        return jsonify({"ok": False, "error": "ID akun tidak valid."}), 400
    with auth_db_connection() as connection:
        row = connection.execute(
            "SELECT credentials_token FROM account_listings WHERE id = ?",
            (account_id,)
        ).fetchone()
    if row is None:
        return jsonify({"ok": False, "error": "Akun tidak ditemukan."}), 404
    try:
        credentials = account_credentials_decrypt(row["credentials_token"])
    except (InvalidToken, ValueError) as exc:
        app.logger.error("Stored credentials could not be decrypted for account %s: %s", account_id, exc)
        return jsonify({"ok": False, "error": "Kredensial akun tidak dapat dibuka."}), 500
    response = jsonify({
        "ok": True,
        "username": credentials.get("username", ""),
        "password": credentials.get("password", "")
    })
    response.headers["Cache-Control"] = "no-store"
    return response

@app.route("/api/admin/accounts/save", methods=["POST"])
def admin_save_account():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    try:
        payload = json.loads(request.form.get("account", ""))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Data akun tidak valid."}), 400
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Data akun tidak valid."}), 400
    try:
        normalized = normalize_account_listing(payload)
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400

    requested_id = payload.get("id")
    is_new = requested_id in (None, "")
    account_id = "acc_" + secrets.token_hex(12) if is_new else requested_id
    if not isinstance(account_id, str) or not ACCOUNT_ID_PATTERN.fullmatch(account_id):
        return jsonify({"ok": False, "error": "ID akun tidak valid."}), 400

    username = payload.get("username", "")
    password = payload.get("password", "")
    if not isinstance(username, str) or not isinstance(password, str):
        return jsonify({"ok": False, "error": "Username dan password akun tidak valid."}), 400
    username = username.strip()
    if bool(username) != bool(password) or len(username) > 120 or len(password) > 256:
        return jsonify({"ok": False, "error": "Isi username dan password bersama-sama; batasnya 120 dan 256 karakter."}), 400
    if is_new and not username:
        return jsonify({"ok": False, "error": "Username dan password wajib untuk akun baru."}), 400

    try:
        retained_photos = json.loads(request.form.get("existing_photos", "[]"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Daftar foto akun tidak valid."}), 400
    if not isinstance(retained_photos, list) or len(retained_photos) > 6:
        return jsonify({"ok": False, "error": "Akun dapat memiliki maksimal 6 foto."}), 400

    uploads = [upload for upload in request.files.getlist("photos") if upload and upload.filename]
    if len(uploads) + len(retained_photos) > 6:
        return jsonify({"ok": False, "error": "Akun dapat memiliki maksimal 6 foto."}), 400

    new_photos = []
    saved_photo_urls = []
    committed = False
    try:
        photo_dir = os.path.join(UPLOAD_DIR, "account-images")
        os.makedirs(photo_dir, exist_ok=True)
        for upload in uploads:
            contents = upload.stream.read(5 * 1024 * 1024 + 1)
            if len(contents) > 5 * 1024 * 1024:
                return jsonify({"ok": False, "error": "Setiap foto akun maksimal 5 MB."}), 413
            extension = account_photo_extension(contents)
            if extension is None:
                return jsonify({"ok": False, "error": "Foto akun harus berupa gambar JPG, PNG, atau WEBP yang valid."}), 400
            filename = secrets.token_hex(16) + extension
            with open(os.path.join(photo_dir, filename), "xb") as photo_file:
                photo_file.write(contents)
            photo_url = f"/uploads/account-images/{filename}"
            new_photos.append(photo_url)
            saved_photo_urls.append(photo_url)

        with auth_db_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            existing = connection.execute(
                "SELECT * FROM account_listings WHERE id = ?",
                (account_id,)
            ).fetchone()
            if is_new and existing is not None:
                return jsonify({"ok": False, "error": "ID akun sudah digunakan."}), 409
            if not is_new and existing is None:
                return jsonify({"ok": False, "error": "Akun tidak ditemukan."}), 404
            if existing is not None and existing["status"] != "available":
                return jsonify({"ok": False, "error": "Akun yang sudah dipesan atau terjual tidak dapat diedit."}), 409

            old_photos = json.loads(existing["photos_json"]) if existing else []
            if (
                not isinstance(old_photos, list)
                or any(photo not in old_photos for photo in retained_photos)
                or any(not isinstance(photo, str) for photo in retained_photos)
            ):
                return jsonify({"ok": False, "error": "Foto yang dipertahankan tidak valid."}), 400
            photos = list(dict.fromkeys(retained_photos + new_photos))
            if len(photos) > 6:
                return jsonify({"ok": False, "error": "Akun dapat memiliki maksimal 6 foto."}), 400

            if username:
                credentials_token = account_credentials_encrypt(username, password)
            elif existing:
                credentials_token = existing["credentials_token"]
            else:
                return jsonify({"ok": False, "error": "Username dan password wajib untuk akun baru."}), 400
            now = datetime.now().isoformat()
            values = (
                normalized["name"], normalized["price"], normalized["summary"], normalized["specs"],
                normalized["robux"], normalized["has_korblox"], normalized["has_malvi"],
                normalized["has_headless"], normalized["gamepasses_json"], normalized["animations_json"],
                normalized["effects_json"], json.dumps(photos, ensure_ascii=False), credentials_token, now
            )
            if existing:
                connection.execute(
                    """UPDATE account_listings SET
                       name = ?, price = ?, summary = ?, specs = ?, robux = ?,
                       has_korblox = ?, has_malvi = ?, has_headless = ?, gamepasses_json = ?,
                       animations_json = ?, effects_json = ?, photos_json = ?,
                       credentials_token = ?, updated_at = ?
                       WHERE id = ? AND status = 'available'""",
                    values + (account_id,)
                )
                previous_photos = old_photos
            else:
                connection.execute(
                    """INSERT INTO account_listings (
                       id, name, price, summary, specs, robux, has_korblox, has_malvi,
                       has_headless, gamepasses_json, animations_json, effects_json,
                       photos_json, credentials_token, status, invoice_id, created_at, updated_at
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'available', NULL, ?, ?)""",
                    (account_id,) + values[:-1] + (now, now)
                )
                previous_photos = []
            saved = connection.execute(
                "SELECT * FROM account_listings WHERE id = ?",
                (account_id,)
            ).fetchone()
            response_data = account_listing_data(saved, include_admin=True)
        committed = True
    except sqlite3.IntegrityError:
        return jsonify({"ok": False, "error": "Data akun bentrok dengan listing lain."}), 409
    finally:
        if not committed:
            for photo in saved_photo_urls:
                remove_account_photo(photo)

    for photo in set(previous_photos) - set(photos):
        try:
            remove_account_photo(photo)
        except OSError as exc:
            app.logger.warning("Could not remove an unused account photo: %s", exc)
    record_admin_audit(
        "account_listing_updated" if not is_new else "account_listing_created",
        account_id,
        {"name": normalized["name"]}
    )
    return jsonify({"ok": True, "account": response_data})

@app.route("/api/admin/accounts/delete", methods=["POST"])
def admin_delete_account():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    data = request.get_json(silent=True)
    account_id = data.get("id") if isinstance(data, dict) else None
    if not isinstance(account_id, str) or not ACCOUNT_ID_PATTERN.fullmatch(account_id):
        return jsonify({"ok": False, "error": "ID akun tidak valid."}), 400
    with auth_db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute(
            "SELECT name, photos_json, status FROM account_listings WHERE id = ?",
            (account_id,)
        ).fetchone()
        if row is None:
            return jsonify({"ok": False, "error": "Akun tidak ditemukan."}), 404
        if row["status"] != "available":
            return jsonify({"ok": False, "error": "Akun yang sudah dipesan atau terjual tidak dapat dihapus."}), 409
        photos = json.loads(row["photos_json"])
        account_name = row["name"]
        connection.execute("DELETE FROM account_listings WHERE id = ?", (account_id,))
    for photo in photos:
        try:
            remove_account_photo(photo)
        except OSError as exc:
            app.logger.warning("Could not remove an account photo: %s", exc)
    record_admin_audit("account_listing_deleted", account_id, {"name": account_name})
    return jsonify({"ok": True})

@app.route("/api/admin/customers")
def admin_search_customers():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    query = request.args.get("q", "").strip()
    if len(query) < 2 or len(query) > 100:
        return jsonify({"ok": False, "error": "Masukkan minimal 2 karakter untuk mencari akun."}), 400
    pattern = f"%{query}%"
    with auth_db_connection() as connection:
        customers = connection.execute(
            """SELECT c.id, c.name, c.email, d.discount_percent
               FROM customers c
               LEFT JOIN customer_discounts d ON d.customer_id = c.id
               WHERE c.name LIKE ? COLLATE NOCASE OR c.email LIKE ? COLLATE NOCASE
               ORDER BY c.name COLLATE NOCASE
               LIMIT 20""",
            (pattern, pattern)
        ).fetchall()
    return jsonify({
        "ok": True,
        "customers": [
            {
                "id": customer["id"],
                "name": customer["name"],
                "email": customer["email"],
                "discount_percent": customer["discount_percent"] or 0
            }
            for customer in customers
        ]
    })

@app.route("/api/admin/discount", methods=["POST"])
def admin_set_discount():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Data diskon tidak valid."}), 400
    customer_id = data.get("customer_id")
    raw_percent = data.get("discount_percent")
    if isinstance(customer_id, bool) or not str(customer_id).isdigit():
        return jsonify({"ok": False, "error": "ID akun tidak valid."}), 400
    if isinstance(raw_percent, bool) or not str(raw_percent).isdigit():
        return jsonify({"ok": False, "error": "Diskon harus berupa angka bulat."}), 400
    discount_percent = int(raw_percent)
    if not 0 <= discount_percent <= 100:
        return jsonify({"ok": False, "error": "Diskon harus antara 0 sampai 100 persen."}), 400
    customer_id = int(customer_id)
    with auth_db_connection() as connection:
        customer = connection.execute(
            "SELECT id FROM customers WHERE id = ?",
            (customer_id,)
        ).fetchone()
        if customer is None:
            return jsonify({"ok": False, "error": "Akun tidak ditemukan."}), 404
        if discount_percent == 0:
            connection.execute(
                "DELETE FROM customer_discounts WHERE customer_id = ?",
                (customer_id,)
            )
        else:
            connection.execute(
                """INSERT INTO customer_discounts (customer_id, discount_percent, created_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(customer_id) DO UPDATE SET
                     discount_percent = excluded.discount_percent,
                     created_at = excluded.created_at""",
                (customer_id, discount_percent, datetime.now().isoformat())
            )
    record_admin_audit(
        "customer_discount_changed",
        str(customer_id),
        {"discount_percent": discount_percent}
    )
    return jsonify({"ok": True, "discount_percent": discount_percent})

@app.route("/api/admin/upload-stok", methods=["POST"])
def admin_upload_stock():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    product_id = request.form.get("product_id", "")
    upload = request.files.get("file")
    if not product_id or not upload or not upload.filename:
        return jsonify({"ok": False, "error": "Produk dan berkas stok wajib dipilih."}), 400
    if os.path.splitext(secure_filename(upload.filename))[1].lower() != ".txt":
        return jsonify({"ok": False, "error": "Berkas stok harus berformat .txt."}), 400
    cfg = load_cfg()
    product = next((p for p in cfg.get("products", []) if p.get("id") == product_id), None)
    if product is None:
        return jsonify({"ok": False, "error": "Produk tidak ditemukan."}), 404
    contents = upload.stream.read(5 * 1024 * 1024 + 1)
    if len(contents) > 5 * 1024 * 1024:
        return jsonify({"ok": False, "error": "Ukuran berkas stok maksimal 5 MB."}), 413
    try:
        text = contents.decode("utf-8-sig")
        path = stock_file_path(product)
    except (UnicodeDecodeError, ValueError) as exc:
        return jsonify({"ok": False, "error": f"Berkas stok tidak valid: {exc}"}), 400
    write_stock_file(path, text)
    stock_count = count_stock(path)
    record_admin_audit(
        "product_stock_replaced",
        product_id,
        {"line_count": stock_count}
    )
    return jsonify({"ok": True, "count": stock_count})

@app.route("/api/admin/add-stok", methods=["POST"])
def admin_add_stock():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"ok": False, "error": "Data stok tidak valid."}), 400
    product_id = data.get("product_id")
    stock_text = data.get("stock_text")
    if not isinstance(product_id, str) or not isinstance(stock_text, str):
        return jsonify({"ok": False, "error": "Produk dan teks stok wajib diisi."}), 400
    if len(stock_text.encode("utf-8")) > 5 * 1024 * 1024:
        return jsonify({"ok": False, "error": "Teks stok maksimal 5 MB."}), 413
    new_lines = [line.rstrip("\r") for line in stock_text.splitlines() if line.strip()]
    if not new_lines:
        return jsonify({"ok": False, "error": "Masukkan minimal satu item stok, satu item per baris."}), 400
    cfg = load_cfg()
    product = next((p for p in cfg.get("products", []) if p.get("id") == product_id), None)
    if product is None:
        return jsonify({"ok": False, "error": "Produk tidak ditemukan."}), 404
    path = stock_file_path(product)
    existing_lines = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8-sig") as stock_file:
            existing_lines = [line for line in stock_file.read().splitlines() if line.strip()]
    write_stock_file(path, "\n".join(existing_lines + new_lines))
    stock_count = count_stock(path)
    record_admin_audit(
        "product_stock_added",
        product_id,
        {"added_count": len(new_lines), "stock_count": stock_count}
    )
    return jsonify({"ok": True, "added": len(new_lines), "count": stock_count})

@app.route("/api/admin/pending")
def admin_pending():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    expire_pending_account_reservations(force=True)
    invoices = []
    for filename in os.listdir(INVOICES_DIR):
        if not re.fullmatch(r"INV-[A-Z0-9]{6}\.json", filename):
            continue
        with open(os.path.join(INVOICES_DIR, filename), encoding="utf-8") as invoice_file:
            invoice = json.load(invoice_file)
        if invoice.get("status") == "PENDING":
            invoices.append({
                "id": invoice["id"], "total": invoice.get("total", 0),
                "subtotal": invoice.get("subtotal", invoice.get("total", 0)),
                "discount_percent": invoice.get("discount_percent", 0),
                "discount_amount": invoice.get("discount_amount", 0),
                "expires_at": invoice.get("expires_at"),
                "wa": invoice.get("wa", ""), "bukti": invoice.get("bukti"),
                "items": [
                    {
                        "name": item.get("name", "Item"),
                        "qty": item.get("qty", 1),
                        "kind": item.get("kind", "product")
                    }
                    for item in invoice.get("items", [])
                    if isinstance(item, dict)
                ]
            })
    return jsonify({"ok": True, "invoices": invoices})

@app.route("/api/admin/verify", methods=["POST"])
def admin_verify():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    expire_pending_account_reservations(force=True)
    data = request.get_json(silent=True)
    inv_id = data.get("inv_id", "") if isinstance(data, dict) else ""
    if not isinstance(inv_id, str) or not re.fullmatch(r"INV-[A-Z0-9]{6}", inv_id):
        return jsonify({"ok": False, "error": "ID invoice tidak valid."}), 400
    invoice_path = os.path.join(INVOICES_DIR, f"{inv_id}.json")
    if not os.path.isfile(invoice_path):
        return jsonify({"ok": False, "error": "Invoice tidak ditemukan."}), 404
    with auth_db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        with open(invoice_path, encoding="utf-8") as invoice_file:
            invoice = json.load(invoice_file)
        if invoice.get("status") != "PENDING":
            return jsonify({"ok": False, "error": "Invoice ini bukan pesanan pending."}), 409
        account_ids = [
            item.get("id") for item in invoice.get("items", [])
            if isinstance(item, dict) and item.get("kind") == "account"
        ]
        if account_ids:
            reserved = connection.execute(
                "SELECT id FROM account_listings WHERE status = 'reserved' AND invoice_id = ?",
                (inv_id,)
            ).fetchall()
            if {row["id"] for row in reserved} != set(account_ids):
                return jsonify({"ok": False, "error": "Status akun pada invoice tidak cocok."}), 409
            connection.execute(
                """UPDATE account_listings
                   SET status = 'sold', updated_at = ?
                   WHERE status = 'reserved' AND invoice_id = ?""",
                (datetime.now().isoformat(), inv_id)
            )
        invoice["status"] = "VERIFIED"
        invoice["verified_at"] = datetime.now().isoformat()
        save_json_file(invoice_path, invoice)

    record_admin_audit(
        "invoice_verified",
        inv_id,
        {"item_count": len(invoice.get("items", [])), "total": invoice.get("total", 0)}
    )
    return jsonify({"ok": True})

@app.route("/api/admin/cancel-account-invoice", methods=["POST"])
def admin_cancel_account_invoice():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    expire_pending_account_reservations(force=True)
    data = request.get_json(silent=True)
    inv_id = data.get("inv_id", "") if isinstance(data, dict) else ""
    if not isinstance(inv_id, str) or not re.fullmatch(r"INV-[A-Z0-9]{6}", inv_id):
        return jsonify({"ok": False, "error": "ID invoice tidak valid."}), 400
    invoice_path = os.path.join(INVOICES_DIR, f"{inv_id}.json")
    if not os.path.isfile(invoice_path):
        return jsonify({"ok": False, "error": "Invoice tidak ditemukan."}), 404
    with auth_db_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")
        with open(invoice_path, encoding="utf-8") as invoice_file:
            invoice = json.load(invoice_file)
        if invoice.get("status") != "PENDING":
            return jsonify({"ok": False, "error": "Invoice ini bukan pesanan pending."}), 409
        items = invoice.get("items", [])
        account_ids = [
            item.get("id") for item in items
            if isinstance(item, dict) and item.get("kind") == "account"
        ] if isinstance(items, list) else []
        if not account_ids or len(account_ids) != len(items):
            return jsonify({"ok": False, "error": "Hanya invoice akun yang dapat dibatalkan melalui fitur ini."}), 400
        reserved = connection.execute(
            "SELECT id FROM account_listings WHERE status = 'reserved' AND invoice_id = ?",
            (inv_id,)
        ).fetchall()
        if {row["id"] for row in reserved} != set(account_ids):
            return jsonify({"ok": False, "error": "Status akun pada invoice tidak cocok."}), 409
        connection.execute(
            """UPDATE account_listings
               SET status = 'available', invoice_id = NULL, updated_at = ?
               WHERE status = 'reserved' AND invoice_id = ?""",
            (datetime.now().isoformat(), inv_id)
        )
        invoice["status"] = "CANCELLED"
        invoice["cancelled_at"] = datetime.now().isoformat()
        save_json_file(invoice_path, invoice)
    record_admin_audit(
        "account_invoice_cancelled",
        inv_id,
        {"account_count": len(account_ids)}
    )
    return jsonify({"ok": True})

@app.route("/api/admin/audit")
def admin_audit():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    try:
        limit = int(request.args.get("limit", "100"))
    except ValueError:
        return jsonify({"ok": False, "error": "Batas log tidak valid."}), 400
    if not 1 <= limit <= 200:
        return jsonify({"ok": False, "error": "Batas log harus antara 1 sampai 200."}), 400
    with auth_db_connection() as connection:
        rows = connection.execute(
            """SELECT id, created_at, actor, action, target, details_json
               FROM admin_audit_log ORDER BY id DESC LIMIT ?""",
            (limit,)
        ).fetchall()
    entries = []
    for row in rows:
        try:
            details = json.loads(row["details_json"])
        except json.JSONDecodeError as exc:
            app.logger.error("Invalid details in admin audit entry %s: %s", row["id"], exc)
            details = {"error": "Rincian log tidak dapat dibaca."}
        entries.append({
            "id": row["id"],
            "created_at": row["created_at"],
            "actor": row["actor"],
            "action": row["action"],
            "target": row["target"],
            "details": details
        })
    return jsonify({"ok": True, "entries": entries})

@app.route("/api/admin/backups")
def admin_backups():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    return jsonify({
        "ok": True,
        "backups": list_store_backups(),
        "backup_error": _last_backup_error,
        "expiry_error": _last_expiry_error,
        "retention_count": BACKUP_RETENTION_COUNT
    })

@app.route("/api/admin/backups", methods=["POST"])
def admin_create_backup():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    try:
        backup = create_store_backup("manual", actor="admin")
    except (OSError, sqlite3.Error, zipfile.BadZipFile, ValueError, TypeError) as exc:
        app.logger.exception("Manual store backup failed.")
        return jsonify({"ok": False, "error": f"Backup gagal dibuat: {exc}"}), 500
    return jsonify({"ok": True, "backup": backup})

@app.route("/api/admin/backups/<filename>/download")
def admin_download_backup(filename):
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    if not BACKUP_FILENAME_RE.fullmatch(filename):
        return jsonify({"ok": False, "error": "Nama backup tidak valid."}), 400
    backup_path = os.path.join(BACKUP_DIR, filename)
    if not os.path.isfile(backup_path):
        return jsonify({"ok": False, "error": "File backup tidak ditemukan."}), 404
    return send_from_directory(BACKUP_DIR, filename, as_attachment=True)

@app.route("/api/admin/backups/restore", methods=["POST"])
def admin_restore_backup():
    if not session.get("admin"):
        return jsonify({"ok": False, "error": "Akses ditolak."}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.get("confirm") is not True:
        return jsonify({"ok": False, "error": "Konfirmasi pemulihan wajib diberikan."}), 400
    try:
        restored = restore_store_backup(data.get("name"))
    except (ValueError, FileNotFoundError) as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    except (OSError, sqlite3.Error, zipfile.BadZipFile, RuntimeError) as exc:
        app.logger.exception("Store backup restoration failed.")
        return jsonify({"ok": False, "error": f"Pemulihan backup gagal: {exc}"}), 500
    return jsonify({"ok": True, "restored": restored})

# --- JALANKAN ---
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=port, debug=False)