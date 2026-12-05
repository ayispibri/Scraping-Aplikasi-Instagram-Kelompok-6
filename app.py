"""Dashboard komentar Instagram dengan role user/superuser, crawling, dan export Excel."""
from __future__ import annotations

import csv
import hmac
import io
import os
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import urlparse
from typing import cast

from flask import (
    Flask, Response, abort, current_app, flash, g, redirect,
    render_template, request, session, url_for, send_file,
)

from werkzeug.security import check_password_hash, generate_password_hash
from config_utils import load_dotenv

ROOT = Path(__file__).resolve().parent
WIB = timezone(timedelta(hours=7), name="WIB")
ALLOWED_SOURCES = {"ALL", "META_API", "CSV_IMPORT", "DEMO_SINTETIS"}
EXCEL_HEADERS = [
    "Username", "User ID", "Komentar", "Tanggal (WIB)",
    "Like", "URL Post", "Sumber", "Comment ID",
]
EXCEL_COLUMNS = ("A", "B", "C", "D", "E", "F", "G", "H")


# ===================== helper level modul =====================
def _format_wib(value: str | None) -> str:
    """Format ISO datetime ke 'DD Mon YYYY, HH:MM WIB'."""
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=WIB)
        return parsed.astimezone(WIB).strftime("%d %b %Y, %H:%M WIB")
    except (ValueError, TypeError):
        return value


def normalize_datetime(value: str) -> str | None:
    value = (value or "").strip()
    if not value:
        return None
    parsed: datetime | None = None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        for pattern in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y", "%Y-%m-%d"):
            try:
                parsed = datetime.strptime(value, pattern)
                break
            except ValueError:
                pass
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=WIB)
    return parsed.astimezone(WIB).isoformat(timespec="seconds")


def _valid_date(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        return ""


def _media_id_from_url(url: str) -> str | None:
    m = re.search(r"/(?:p|reel|tv)/([A-Za-z0-9_-]+)", url)
    return m.group(1) if m else None


def parse_csv(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ValueError("Baris judul kolom tidak ditemukan.")
    norm = {h.strip().lower() for h in reader.fieldnames if h}
    if not norm & {"comment", "text", "comment_text"}:
        raise ValueError("Kolom komentar wajib ada (comment/text/comment_text).")
    if not norm & {"date", "created_at", "timestamp"}:
        raise ValueError("Kolom tanggal wajib ada (date/created_at/timestamp).")
    if not norm & {"username", "user", "from_username"}:
        raise ValueError("Kolom username wajib ada.")
    out: list[dict[str, str]] = []
    for raw in reader:
        if None in raw:
            raise ValueError("Ada baris CSV dengan jumlah kolom tidak konsisten.")
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        out.append({
            "comment_id": row.get("comment_id") or row.get("id", ""),
            "username": row.get("username") or row.get("from_username") or row.get("user", ""),
            "user_id": row.get("user_id", ""),
            "comment_text": row.get("comment") or row.get("comment_text") or row.get("text", ""),
            "created_at": row.get("created_at") or row.get("timestamp") or row.get("date", ""),
            "like_count": row.get("like_count", "0"),
            "post_url": row.get("post_url", ""),
            "source": row.get("source", ""),
        })
    return out


def get_db() -> sqlite3.Connection:
    if "db" not in g:
        p = Path(current_app.config["DATABASE_PATH"])
        p.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(p)
        conn.row_factory = sqlite3.Row
        g.db = conn
    return g.db


def csrf_token() -> str:
    tok = session.get("_csrf_token")
    if not tok:
        tok = secrets.token_urlsafe(32)
        session["_csrf_token"] = tok
    return tok


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if not session.get("user_id"):
            return redirect(url_for("login", next=request.path))
        return view(*a, **kw)
    return wrapped


def is_superuser() -> bool:
    return session.get("role") == "superuser"


def insert_records(records: list[dict[str, str]], owner_id: int | None) -> tuple[int, int]:
    db = get_db()
    added = skipped = 0
    for r in records:
        username = r.get("username", "").strip()[:100]
        text = r.get("comment_text", "").strip()[:5000]
        created = normalize_datetime(r.get("created_at", ""))
        if not username or not text or not created:
            skipped += 1
            continue
        try:
            likes = max(0, int(r.get("like_count") or 0))
        except ValueError:
            likes = 0
        src = (r.get("source") or "").strip().upper()
        if src not in {"META_API", "DEMO_SINTETIS"}:
            src = "CSV_IMPORT"
        cur = db.execute(
            "INSERT INTO comments (comment_id, username, user_id, comment_text, created_at,"
            " like_count, post_url, source, owner_id) VALUES (?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(comment_id) DO NOTHING",
            (r.get("comment_id", "").strip()[:160] or None, username,
             r.get("user_id", "").strip()[:160] or None, text, created,
             likes, r.get("post_url", "").strip()[:500] or None, src, owner_id),
        )
        if cur.rowcount == 1:
            added += 1
        else:
            skipped += 1
    db.commit()
    return added, skipped


def _run_scraper(url: str, limit: int, owner_id: int) -> tuple[bool, str]:
    """Jalankan apify_scraper.py, ambil data JSON, lalu impor ke DB."""
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tmp:
        out_path = Path(tmp.name)
        
    try:
        cmd = [
            sys.executable, str(ROOT / "apify_scraper.py"),
            "--url", url,
            "--limit", str(limit),
            "--output", str(out_path)
        ]
        
        # Timeout 5 menit karena Apify butuh waktu untuk spin up browser
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        
        if proc.returncode != 0:
            error_msg = (proc.stderr or proc.stdout).strip()
            return False, f"Scraper gagal: {error_msg[:300]}"

        # Baca hasil JSON dari Apify
        import json
        with open(out_path, "r", encoding="utf-8") as f:
            apify_data = json.load(f)

        # Mapping data Apify ke format database kita
        records = []
        for item in apify_data:
            # Struktur JSON dari actor Apify biasanya seperti ini:
            # item['text'], item['ownerUsername'], item['id'], item['timestamp']
            records.append({
                "comment_id": str(item.get("id", item.get("pk", ""))),
                "username": item.get("ownerUsername", item.get("owner", {}).get("username", "unknown")),
                "user_id": str(item.get("ownerId", "")),
                "comment_text": item.get("text", ""),
                "created_at": item.get("timestamp", ""),
                "like_count": item.get("likesCount", 0),
                "post_url": url,
                "source": "META_API" # Atau ganti jadi "APIFY"
            })

        added, skipped = insert_records(records, owner_id=owner_id)
        return True, f"Sukses! {added} komentar berhasil disimpan, {skipped} dilewati."
        
    except subprocess.TimeoutExpired:
        return False, "Scraper melebihi batas waktu (Timeout)."
    except Exception as error:
        return False, f"Gagal memproses hasil crawling: {error}"
    finally:
        out_path.unlink(missing_ok=True)


# ===================== factory =====================
def create_app(test_config: dict | None = None) -> Flask:
    load_dotenv(ROOT / ".env")
    app = Flask(__name__, instance_relative_config=False)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY"),
        DATABASE_PATH=os.getenv("DATABASE_PATH", str(ROOT / "data" / "comments.db")),
        PORT=os.getenv("PORT", "5000"),
        MAX_CONTENT_LENGTH=4 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        SUPERUSER_USERNAME=os.getenv("SUPERUSER_USERNAME", "superadmin"),
        SUPERUSER_PASSWORD=os.getenv("SUPERUSER_PASSWORD", "SuperAdmin123!ubah"),
    )
    if test_config:
        app.config.update(test_config)

    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY belum diatur di .env")

    app.jinja_env.globals["csrf_token"] = csrf_token

    # ---------- CSRF ----------
    @app.before_request
    def protect_post_forms() -> None:
        if request.method == "POST":
            expected = session.get("_csrf_token", "")
            received = request.form.get("csrf_token", "")
            if not expected or not received or not hmac.compare_digest(expected, received):
                abort(400, description="Token form tidak valid. Muat ulang halaman lalu coba lagi.")

    @app.before_request
    def prepare_database() -> None:
        db = get_db()
        db.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS comments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                comment_id TEXT UNIQUE,
                username TEXT NOT NULL,
                user_id TEXT,
                comment_text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                like_count INTEGER NOT NULL DEFAULT 0,
                post_url TEXT,
                source TEXT NOT NULL DEFAULT 'CSV_IMPORT',
                owner_id INTEGER,
                FOREIGN KEY(owner_id) REFERENCES users(id)
            );
            CREATE INDEX IF NOT EXISTS idx_comments_created_at ON comments(created_at);
            CREATE INDEX IF NOT EXISTS idx_comments_username ON comments(username);
        """)

        # ---- migrasi kolom yang mungkin belum ada ----
        existing_cols = {
            row["name"]
            for row in db.execute("PRAGMA table_info(comments)").fetchall()
        }
        if "owner_id" not in existing_cols:
            db.execute("ALTER TABLE comments ADD COLUMN owner_id INTEGER")
        if "source" not in existing_cols:
            db.execute("ALTER TABLE comments ADD COLUMN source TEXT NOT NULL DEFAULT 'CSV_IMPORT'")

        # index owner_id dibuat setelah kolomnya pasti ada
        db.execute("CREATE INDEX IF NOT EXISTS idx_comments_owner ON comments(owner_id)")

        # pastikan kolom role ada pada tabel users lama
        user_cols = {row["name"] for row in db.execute("PRAGMA table_info(users)").fetchall()}
        if "role" not in user_cols:
            db.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user'")
        if "created_at" not in user_cols:
            db.execute("ALTER TABLE users ADD COLUMN created_at TEXT")

        existing = db.execute(
            "SELECT id FROM users WHERE username = ?",
            (app.config["SUPERUSER_USERNAME"],),
        ).fetchone()
        if existing is None:
            db.execute(
                "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'superuser')",
                (app.config["SUPERUSER_USERNAME"],
                 generate_password_hash(app.config["SUPERUSER_PASSWORD"])),
            )
        db.execute(
            "UPDATE users SET role='superuser' WHERE username = ?",
            (app.config["SUPERUSER_USERNAME"],),
        )
        db.commit()

    @app.teardown_appcontext
    def close_database(_error: BaseException | None = None) -> None:
        db = g.pop("db", None)
        if db is not None:
            db.close()

    # ---------- template filter ----------
    @app.template_filter("tanggal_wib")
    def tanggal_wib_filter(value: str | None) -> str:
        return _format_wib(value)

    # ---------- auth ----------
    @app.route("/")
    def index():
        if session.get("user_id"):
            return redirect(url_for("dashboard"))
        return redirect(url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if session.get("user_id"):
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            row = get_db().execute(
                "SELECT id, username, password_hash, role FROM users WHERE username = ?",
                (username,),
            ).fetchone()
            if row and check_password_hash(row["password_hash"], password):
                session.clear()
                session["user_id"] = row["id"]
                session["username"] = row["username"]
                session["role"] = row["role"]
                session.permanent = True
                next_url = request.args.get("next", "")
                parsed = urlparse(next_url)
                if parsed.scheme or parsed.netloc:
                    next_url = ""
                return redirect(next_url or url_for("dashboard"))
            flash("Username atau password salah.", "error")
        return render_template("login.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if session.get("user_id"):
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            confirm = request.form.get("confirm", "")
            if not (3 <= len(username) <= 30) or not username.replace("_", "").isalnum():
                flash("Username 3–30 karakter, hanya huruf/angka/underscore.", "error")
            elif len(password) < 8:
                flash("Password minimal 8 karakter.", "error")
            elif password != confirm:
                flash("Konfirmasi password tidak cocok.", "error")
            else:
                db = get_db()
                try:
                    db.execute(
                        "INSERT INTO users (username, password_hash, role) VALUES (?, ?, 'user')",
                        (username, generate_password_hash(password)),
                    )
                    db.commit()
                    flash("Registrasi berhasil. Silakan masuk.", "success")
                    return redirect(url_for("login"))
                except sqlite3.IntegrityError:
                    flash("Username sudah dipakai.", "error")
        return render_template("register.html")

    @app.post("/logout")
    def logout():
        session.clear()
        flash("Kamu sudah keluar.", "success")
        return redirect(url_for("login"))

    # ---------- dashboard ----------
    @app.route("/dashboard")
    @login_required
    def dashboard():
        db = get_db()
        query = request.args.get("q", "").strip()[:100]
        start_date = _valid_date(request.args.get("start", ""))
        end_date = _valid_date(request.args.get("end", ""))
        source = request.args.get("source", "ALL").upper()
        if source not in ALLOWED_SOURCES:
            source = "ALL"

        clauses: list[str] = []
        values: list[object] = []
        if not is_superuser():
            clauses.append("owner_id = ?")
            values.append(session["user_id"])
        if query:
            clauses.append("(LOWER(username) LIKE LOWER(?) OR LOWER(comment_text) LIKE LOWER(?))")
            values.extend([f"%{query}%", f"%{query}%"])
        if start_date:
            clauses.append("substr(created_at,1,10) >= ?")
            values.append(start_date)
        if end_date:
            clauses.append("substr(created_at,1,10) <= ?")
            values.append(end_date)
        if source != "ALL":
            clauses.append("source = ?")
            values.append(source)
        where_sql = f" WHERE {' AND '.join(clauses)}" if clauses else ""

        summary = db.execute(
            "SELECT COUNT(*) AS total, COUNT(DISTINCT NULLIF(username,'')) AS people "
            f"FROM comments{where_sql}",
            values,
        ).fetchone()
        per_page = 20
        total_pages = max(1, (summary["total"] + per_page - 1) // per_page)
        try:
            page = max(1, int(request.args.get("page", "1")))
        except ValueError:
            page = 1
        page = min(page, total_pages)
        comments = db.execute(
            "SELECT * FROM comments" + where_sql +
            " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            [*values, per_page, (page - 1) * per_page],
        ).fetchall()

        chart_rows = db.execute(
            "SELECT substr(created_at,1,10) AS day, COUNT(*) AS total "
            "FROM comments" + where_sql + " GROUP BY day ORDER BY day DESC LIMIT 7",
            values,
        ).fetchall()
        chart_rows = list(reversed(chart_rows))
        max_count = max((row["total"] for row in chart_rows), default=1)
        chart = [
            {"day": row["day"], "total": row["total"],
             "width": max(8, round(row["total"] * 100 / max_count))}
            for row in chart_rows
        ]
        return render_template(
            "dashboard.html",
            comments=comments, total=summary["total"], people=summary["people"],
            chart=chart, query=query, start_date=start_date, end_date=end_date,
            source=source, page=page, total_pages=total_pages,
        )

    @app.route("/crawling", methods=["GET", "POST"])
    @login_required
    def crawling():
        if request.method == "POST":
            platform = request.form.get("platform", "instagram").lower()
            url = request.form.get("url", "").strip()
            try:
                limit = max(1, min(500, int(request.form.get("limit", "50"))))
            except ValueError:
                limit = 50

            if platform != "instagram":
                flash("Saat ini hanya platform Instagram yang didukung.", "error")
            elif not url.startswith("http"):
                flash("URL tidak valid. Pastikan diawali http:// atau https://", "error")
            else:
                user_id = session.get("user_id")
                if user_id is None:
                    flash("Sesi login tidak valid. Silakan login ulang.", "error")
                    return redirect(url_for("login"))
                # ← sekarang hanya kirim URL dan limit (versi Apify)
                ok, message = _run_scraper(url, limit, int(user_id))
                flash(message, "success" if ok else "error")
                if ok:
                    return redirect(url_for("crawling"))

        # bagian GET / render tetap sama seperti sebelumnya
        db = get_db()
        if is_superuser():
            rows = db.execute(
                "SELECT * FROM comments ORDER BY created_at DESC LIMIT 100"
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT * FROM comments WHERE owner_id = ? ORDER BY created_at DESC LIMIT 100",
                (session.get("user_id"),),
            ).fetchall()
        return render_template("crawling.html", rows=rows)

    # ---------- export excel ----------
    @app.route("/export/excel")
    @login_required
    def export_excel():
        try:
            from openpyxl import Workbook  # type: ignore[import-not-found]
            from openpyxl.worksheet.worksheet import Worksheet  # type: ignore[import-not-found]
        except ImportError:
            flash("openpyxl belum terpasang. Jalankan: pip install openpyxl", "error")
            return redirect(url_for("dashboard"))

        db = get_db()
        if is_superuser():
            rows = db.execute(
                "SELECT username, user_id, comment_text, created_at, like_count, "
                "post_url, source, comment_id FROM comments ORDER BY created_at DESC"
            ).fetchall()
        else:
            rows = db.execute(
                "SELECT username, user_id, comment_text, created_at, like_count, "
                "post_url, source, comment_id FROM comments "
                "WHERE owner_id = ? ORDER BY created_at DESC",
                (session["user_id"],),
            ).fetchall()

        wb = Workbook()
        ws: Worksheet = wb.active  # type: ignore[assignment]
        ws.title = "Comments"
        ws.append(EXCEL_HEADERS)

        for r in rows:
            ws.append([
                str(r["username"] or ""),
                str(r["user_id"] or ""),
                str(r["comment_text"] or ""),
                _format_wib(r["created_at"]),
                int(r["like_count"] or 0),
                str(r["post_url"] or ""),
                str(r["source"] or ""),
                str(r["comment_id"] or ""),
            ])

        for col_letter in EXCEL_COLUMNS:
            longest = 10
            for cell in ws[col_letter]:
                if cell.value is not None:
                    longest = max(longest, len(str(cell.value)))
            ws.column_dimensions[col_letter].width = min(max(12, longest + 2), 80)

        buf = io.BytesIO()
        wb.save(buf)
        buf.seek(0)
        filename = f"comments_{datetime.now(WIB).strftime('%Y%m%d_%H%M')}.xlsx"
        return send_file(
            buf,
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            as_attachment=True,
            download_name=filename,
        )

    # ---------- import CSV ----------
    @app.post("/comments/import")
    @login_required
    def import_csv():
        uploaded = request.files.get("file")
        if not uploaded or not uploaded.filename or Path(uploaded.filename).suffix.lower() != ".csv":
            flash("Pilih file CSV yang valid terlebih dahulu.", "error")
            return redirect(url_for("dashboard"))
        try:
            text = uploaded.read().decode("utf-8-sig")
            records = parse_csv(text)
            added, skipped = insert_records(records, owner_id=session["user_id"])
        except (UnicodeDecodeError, csv.Error, ValueError) as error:
            flash(f"CSV belum bisa dibaca: {error}", "error")
            return redirect(url_for("dashboard"))
        flash(f"Impor selesai: {added} komentar ditambahkan, {skipped} baris dilewati.", "success")
        return redirect(url_for("dashboard"))

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(app.config["PORT"]), debug=False)