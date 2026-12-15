from datetime import date, datetime
from pathlib import Path
import sqlite3
from flask import current_app, g


class Record(dict):
    """Dict subclass enabling both record['field'] and record.field access."""

    def __getattr__(self, key):
        try:
            return self[key]
        except KeyError as exc:
            raise AttributeError(key) from exc

    def __setattr__(self, key, value):
        self[key] = value


SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS apartments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    block_name VARCHAR(50) NOT NULL,
    floor INTEGER NOT NULL,
    door_no VARCHAR(20) NOT NULL,
    is_occupied BOOLEAN NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_apartment_block_door UNIQUE (block_name, door_no)
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    first_name VARCHAR(80) NOT NULL,
    last_name VARCHAR(80) NOT NULL,
    username VARCHAR(80) NOT NULL UNIQUE,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    phone VARCHAR(30) NOT NULL DEFAULT '',
    role VARCHAR(20) NOT NULL CHECK (role IN ('Admin', 'Sakin', 'Guvenlik', 'Gorevli')),
    apartment_id INTEGER REFERENCES apartments(id) ON DELETE SET NULL,
    is_active BOOLEAN NOT NULL DEFAULT 1,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS dues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
    period VARCHAR(20) NOT NULL,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount >= 0),
    due_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'Bekliyor' CHECK (status IN ('Ödendi', 'Bekliyor', 'Gecikmede')),
    paid_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    resident_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
    category VARCHAR(40) NOT NULL CHECK (category IN ('Elektrik', 'Su/Tesisat', 'Doğalgaz/Isıtma', 'Asansör', 'İnternet/İnterkom', 'Otopark/Kapı', 'Temizlik', 'Bahçe/Peyzaj', 'Ortak Alan/Yapı')),
    title VARCHAR(160) NOT NULL,
    description TEXT NOT NULL,
    photo_path VARCHAR(255),
    status VARCHAR(20) NOT NULL DEFAULT 'Yeni' CHECK (status IN ('Yeni', 'İşlemde', 'Çözüldü')),
    assigned_staff_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    resolution_note TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    closed_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS announcements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title VARCHAR(180) NOT NULL,
    content TEXT NOT NULL,
    priority VARCHAR(20) NOT NULL DEFAULT 'Normal' CHECK (priority IN ('Normal', 'Önemli', 'Acil')),
    published_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN NOT NULL DEFAULT 1,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS visitor_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_type VARCHAR(20) NOT NULL CHECK (entry_type IN ('Yaya', 'Araç')),
    visitor_name VARCHAR(120) NOT NULL,
    plate_number VARCHAR(25),
    apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
    visit_reason VARCHAR(30) NOT NULL CHECK (visit_reason IN ('Misafir', 'Kurye', 'Servis', 'Site Sakini')),
    entry_time TIMESTAMP,
    exit_time TIMESTAMP,
    status VARCHAR(20) NOT NULL DEFAULT 'İçeride' CHECK (status IN ('Bekleniyor', 'İçeride', 'Çıkış Yaptı')),
    is_pre_announced BOOLEAN NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Sakin araç plakaları (3NF 1:N - bir sakinin birden fazla aracı olabilir; plaka Güvenlik Panelinden tanımlanır)
CREATE TABLE IF NOT EXISTS resident_plates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plate_number VARCHAR(20) NOT NULL UNIQUE,
    vehicle_note VARCHAR(120),
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_role ON users(role);
CREATE INDEX IF NOT EXISTS idx_users_apartment ON users(apartment_id);
CREATE INDEX IF NOT EXISTS idx_dues_apartment_status ON dues(apartment_id, status);
CREATE INDEX IF NOT EXISTS idx_tickets_status_staff ON tickets(status, assigned_staff_id);
CREATE INDEX IF NOT EXISTS idx_tickets_apartment ON tickets(apartment_id);
CREATE INDEX IF NOT EXISTS idx_announcements_active ON announcements(is_active, published_at);
CREATE INDEX IF NOT EXISTS idx_visitor_logs_status ON visitor_logs(status, entry_time);
CREATE INDEX IF NOT EXISTS idx_visitor_logs_apartment ON visitor_logs(apartment_id);
CREATE INDEX IF NOT EXISTS idx_resident_plates_user ON resident_plates(user_id);
"""


def is_postgres() -> bool:
    url = current_app.config.get("DATABASE_URL", "")
    return url.startswith("postgresql://") or url.startswith("postgres://")


def _adapt_sql(sql: str) -> str:
    if is_postgres():
        return sql.replace("?", "%s")
    return sql


def get_db():
    if "db" not in g:
        if is_postgres():
            db_url = current_app.config["DATABASE_URL"]
            try:
                import psycopg
                from psycopg.rows import dict_row

                g.db = psycopg.connect(db_url, row_factory=dict_row)
            except ImportError:
                import psycopg2
                from psycopg2.extras import RealDictCursor

                g.db = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
        else:
            sqlite_path = Path(current_app.config["SQLITE_PATH"])
            sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(str(sqlite_path), timeout=15)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            g.db = conn
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def _to_record(row):
    if row is None:
        return None
    return Record(dict(row))


def query_all(sql: str, params=()):
    db = get_db()
    cur = db.cursor()
    cur.execute(_adapt_sql(sql), params)
    rows = cur.fetchall()
    cur.close()
    return [_to_record(r) for r in rows]


def query_one(sql: str, params=()):
    db = get_db()
    cur = db.cursor()
    cur.execute(_adapt_sql(sql), params)
    row = cur.fetchone()
    cur.close()
    return _to_record(row)


def execute(sql: str, params=(), commit: bool = True):
    db = get_db()
    cur = db.cursor()
    cur.execute(_adapt_sql(sql), params)
    rowcount = cur.rowcount
    cur.close()
    if commit:
        db.commit()
    return rowcount


def insert_returning_id(sql: str, params=(), commit: bool = True):
    db = get_db()
    cur = db.cursor()
    if is_postgres():
        pg_sql = _adapt_sql(sql.rstrip().rstrip(";")) + " RETURNING id"
        cur.execute(pg_sql, params)
        row = cur.fetchone()
        new_id = row["id"] if isinstance(row, dict) else row[0]
    else:
        cur.execute(sql, params)
        new_id = cur.lastrowid
    cur.close()
    if commit:
        db.commit()
    return new_id


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return date.today().strftime("%Y-%m-%d")


def sync_overdue_dues():
    """Son ödeme tarihi geçmiş ve hala 'Bekliyor' durumundaki aidatları otomatik 'Gecikmede' yapar."""
    execute(
        "UPDATE dues SET status = 'Gecikmede' WHERE status = 'Bekliyor' AND due_date < ?",
        (today_str(),),
    )


def normalize_plate(raw: str) -> str:
    """Plaka metnini büyük harf ve boşluksuz formata dönüştürür (örn: '34 abc 12' -> '34ABC12')."""
    if not raw:
        return ""
    cleaned = "".join(str(raw).split())
    return cleaned.replace("i", "I").replace("ı", "I").replace("İ", "I").upper()


def _migrate_sqlite_legacy(db):
    """Mevcut SQLite veritabanlarını güvenli şekilde yeni şemaya uyarlar."""
    # 1. Eski tickets.resident_id NOT NULL kısıtını nullable ON DELETE SET NULL yap
    cols = db.execute("PRAGMA table_info(tickets)").fetchall()
    res_col = next((c for c in cols if c["name"] == "resident_id"), None)
    if res_col is not None and res_col["notnull"] == 1:
        db.execute("PRAGMA foreign_keys = OFF")
        db.executescript(
            """
            CREATE TABLE tickets_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                resident_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
                category VARCHAR(40) NOT NULL CHECK (category IN ('Elektrik', 'Su/Tesisat', 'Doğalgaz/Isıtma', 'Asansör', 'İnternet/İnterkom', 'Otopark/Kapı', 'Temizlik', 'Bahçe/Peyzaj', 'Ortak Alan/Yapı')),
                title VARCHAR(160) NOT NULL,
                description TEXT NOT NULL,
                photo_path VARCHAR(255),
                status VARCHAR(20) NOT NULL DEFAULT 'Yeni' CHECK (status IN ('Yeni', 'İşlemde', 'Çözüldü')),
                assigned_staff_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                resolution_note TEXT,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                closed_at TIMESTAMP
            );
            INSERT INTO tickets_new SELECT * FROM tickets;
            DROP TABLE tickets;
            ALTER TABLE tickets_new RENAME TO tickets;
            CREATE INDEX IF NOT EXISTS idx_tickets_status_staff ON tickets(status, assigned_staff_id);
            CREATE INDEX IF NOT EXISTS idx_tickets_apartment ON tickets(apartment_id);
            """
        )
        db.execute("PRAGMA foreign_keys = ON")

    # 2. Eski resident_vehicles tablosundan varsa kayıtları resident_plates'e taşı
    old_tbl = db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='resident_vehicles'"
    ).fetchone()
    if old_tbl is not None:
        old_rows = db.execute("SELECT * FROM resident_vehicles").fetchall()
        for r in old_rows:
            uid = r["user_id"]
            if uid is None and r["apartment_id"] is not None:
                u_row = db.execute(
                    "SELECT id FROM users WHERE apartment_id = ? AND role = 'Sakin' LIMIT 1",
                    (r["apartment_id"],),
                ).fetchone()
                uid = u_row["id"] if u_row else None
            plate = normalize_plate(r["plate_number"])
            if uid and plate:
                db.execute(
                    """
                    INSERT OR IGNORE INTO resident_plates (user_id, plate_number, vehicle_note, created_by, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (uid, plate, r["vehicle_note"], r["created_by"], r["created_at"]),
                )
        db.execute("DROP TABLE resident_vehicles")
        db.commit()

    # 3. Eski visitor_logs CHECK kısıtına 'Site Sakini' değerini ekle
    v_sql_row = db.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='visitor_logs'"
    ).fetchone()
    if v_sql_row is not None and "Site Sakini" not in (v_sql_row["sql"] or ""):
        db.execute("PRAGMA foreign_keys = OFF")
        db.executescript(
            """
            CREATE TABLE visitor_logs_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                entry_type VARCHAR(20) NOT NULL CHECK (entry_type IN ('Yaya', 'Araç')),
                visitor_name VARCHAR(120) NOT NULL,
                plate_number VARCHAR(25),
                apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
                visit_reason VARCHAR(30) NOT NULL CHECK (visit_reason IN ('Misafir', 'Kurye', 'Servis', 'Site Sakini')),
                entry_time TIMESTAMP,
                exit_time TIMESTAMP,
                status VARCHAR(20) NOT NULL DEFAULT 'İçeride' CHECK (status IN ('Bekleniyor', 'İçeride', 'Çıkış Yaptı')),
                is_pre_announced BOOLEAN NOT NULL DEFAULT 0,
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO visitor_logs_new SELECT * FROM visitor_logs;
            DROP TABLE visitor_logs;
            ALTER TABLE visitor_logs_new RENAME TO visitor_logs;
            CREATE INDEX IF NOT EXISTS idx_visitor_logs_status ON visitor_logs(status, entry_time);
            CREATE INDEX IF NOT EXISTS idx_visitor_logs_apartment ON visitor_logs(apartment_id);
            """
        )
        db.execute("PRAGMA foreign_keys = ON")
        db.commit()


def init_db(app):
    Path(app.config["UPLOAD_FOLDER"]).mkdir(parents=True, exist_ok=True)
    with app.app_context():
        db = get_db()
        if is_postgres():
            schema_file = Path(app.root_path).parent / "schema_postgres.sql"
            schema_sql = schema_file.read_text(encoding="utf-8")
            cur = db.cursor()
            cur.execute(schema_sql)
            cur.close()
            db.commit()
        else:
            db.executescript(SQLITE_SCHEMA)
            _migrate_sqlite_legacy(db)
            db.commit()
