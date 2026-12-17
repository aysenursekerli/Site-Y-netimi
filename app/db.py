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
CREATE TABLE IF NOT EXISTS sites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name VARCHAR(150) NOT NULL,
    is_setup_completed BOOLEAN NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS apartments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    block_name VARCHAR(50) NOT NULL,
    floor INTEGER NOT NULL,
    door_no VARCHAR(20) NOT NULL,
    is_occupied BOOLEAN NOT NULL DEFAULT 0,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_apartment_site_block_door UNIQUE (site_id, block_name, door_no)
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id INTEGER REFERENCES sites(id) ON DELETE CASCADE,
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

CREATE TABLE IF NOT EXISTS due_plans (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    year INTEGER NOT NULL,
    monthly_amount NUMERIC(10, 2) NOT NULL CHECK (monthly_amount >= 0),
    due_day INTEGER NOT NULL CHECK (due_day BETWEEN 1 AND 31),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_due_plan_site_year UNIQUE (site_id, year)
);

CREATE TABLE IF NOT EXISTS dues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
    due_plan_id INTEGER REFERENCES due_plans(id) ON DELETE SET NULL,
    period VARCHAR(40) NOT NULL,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount >= 0),
    due_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'Bekliyor' CHECK (status IN ('Ödendi', 'Bekliyor', 'Gecikmede')),
    is_one_time BOOLEAN NOT NULL DEFAULT 0,
    description VARCHAR(200),
    paid_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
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
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    title VARCHAR(180) NOT NULL,
    content TEXT NOT NULL,
    priority VARCHAR(20) NOT NULL DEFAULT 'Normal' CHECK (priority IN ('Normal', 'Önemli', 'Acil')),
    published_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN NOT NULL DEFAULT 1,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS visitor_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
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
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plate_number VARCHAR(20) NOT NULL,
    vehicle_note VARCHAR(120),
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_resident_plate_site UNIQUE (site_id, plate_number)
);
"""

SQLITE_INDEXES = """
CREATE INDEX IF NOT EXISTS idx_apartments_site ON apartments(site_id);
CREATE INDEX IF NOT EXISTS idx_users_site_role ON users(site_id, role);
CREATE INDEX IF NOT EXISTS idx_users_apartment ON users(apartment_id);
CREATE INDEX IF NOT EXISTS idx_due_plans_site_year ON due_plans(site_id, year);
CREATE INDEX IF NOT EXISTS idx_dues_site_apartment_status ON dues(site_id, apartment_id, status);
CREATE INDEX IF NOT EXISTS idx_dues_plan ON dues(due_plan_id);
CREATE INDEX IF NOT EXISTS idx_tickets_site_status_staff ON tickets(site_id, status, assigned_staff_id);
CREATE INDEX IF NOT EXISTS idx_tickets_apartment ON tickets(apartment_id);
CREATE INDEX IF NOT EXISTS idx_announcements_site_active ON announcements(site_id, is_active, published_at);
CREATE INDEX IF NOT EXISTS idx_visitor_logs_site_status ON visitor_logs(site_id, status, entry_time);
CREATE INDEX IF NOT EXISTS idx_visitor_logs_apartment ON visitor_logs(apartment_id);
CREATE INDEX IF NOT EXISTS idx_resident_plates_site_user ON resident_plates(site_id, user_id);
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


def sync_overdue_dues(site_id=None):
    """Son ödeme tarihi geçmiş ve hala 'Bekliyor' durumundaki aidatları otomatik 'Gecikmede' yapar."""
    if site_id is not None:
        execute(
            "UPDATE dues SET status = 'Gecikmede' WHERE site_id = ? AND status = 'Bekliyor' AND due_date < ?",
            (site_id, today_str()),
        )
    else:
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


def _table_has_column(db, table_name: str, column_name: str) -> bool:
    cols = db.execute(f"PRAGMA table_info({table_name})").fetchall()
    return any(c["name"] == column_name for c in cols)


def _migrate_sqlite_legacy(db):
    """Mevcut SQLite veritabanlarını veri silmeden Multi-Tenant (sites + site_id) şemasına uyarlar."""
    # 1. Mevcut kayıtlar varsa varsayılan ilk siteyi (id=1) oluştur
    has_existing_data = db.execute("SELECT id FROM users LIMIT 1").fetchone() is not None
    if has_existing_data:
        existing_site = db.execute("SELECT id FROM sites WHERE id = 1").fetchone()
        if existing_site is None:
            db.execute(
                "INSERT INTO sites (id, name, is_setup_completed) VALUES (1, 'Güneşli Bahçe Sitesi', 1)"
            )
            db.commit()

    # 2. apartments tablosunu (site_id + UNIQUE(site_id, block_name, door_no)) güncelle
    if not _table_has_column(db, "apartments", "site_id"):
        db.execute("PRAGMA foreign_keys = OFF")
        db.executescript(
            """
            CREATE TABLE apartments_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
                block_name VARCHAR(50) NOT NULL,
                floor INTEGER NOT NULL,
                door_no VARCHAR(20) NOT NULL,
                is_occupied BOOLEAN NOT NULL DEFAULT 0,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_apartment_site_block_door UNIQUE (site_id, block_name, door_no)
            );
            INSERT INTO apartments_new (id, site_id, block_name, floor, door_no, is_occupied, created_at)
            SELECT id, 1, block_name, floor, door_no, is_occupied, created_at FROM apartments;
            DROP TABLE apartments;
            ALTER TABLE apartments_new RENAME TO apartments;
            """
        )
        db.execute("PRAGMA foreign_keys = ON")

    # 3. resident_plates tablosunu (site_id + UNIQUE(site_id, plate_number)) güncelle
    if not _table_has_column(db, "resident_plates", "site_id"):
        db.execute("PRAGMA foreign_keys = OFF")
        db.executescript(
            """
            CREATE TABLE resident_plates_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                plate_number VARCHAR(20) NOT NULL,
                vehicle_note VARCHAR(120),
                created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_resident_plate_site UNIQUE (site_id, plate_number)
            );
            INSERT INTO resident_plates_new (id, site_id, user_id, plate_number, vehicle_note, created_by, created_at)
            SELECT id, 1, user_id, plate_number, vehicle_note, created_by, created_at FROM resident_plates;
            DROP TABLE resident_plates;
            ALTER TABLE resident_plates_new RENAME TO resident_plates;
            """
        )
        db.execute("PRAGMA foreign_keys = ON")

    # 4. Diğer tablolara site_id sütunu ekle ve mevcut kayıtları site_id = 1'e bağla
    for tbl in ("users", "dues", "tickets", "announcements", "visitor_logs"):
        if not _table_has_column(db, tbl, "site_id"):
            db.execute(f"ALTER TABLE {tbl} ADD COLUMN site_id INTEGER REFERENCES sites(id) ON DELETE CASCADE")
            db.execute(f"UPDATE {tbl} SET site_id = 1 WHERE site_id IS NULL")

    # 5. dues tablosuna yıllık plan ve tek seferlik ek aidat sütunlarını ekle
    if not _table_has_column(db, "dues", "due_plan_id"):
        db.execute("ALTER TABLE dues ADD COLUMN due_plan_id INTEGER REFERENCES due_plans(id) ON DELETE SET NULL")
    if not _table_has_column(db, "dues", "is_one_time"):
        db.execute("ALTER TABLE dues ADD COLUMN is_one_time BOOLEAN NOT NULL DEFAULT 0")
    if not _table_has_column(db, "dues", "description"):
        db.execute("ALTER TABLE dues ADD COLUMN description VARCHAR(200)")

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
            db.executescript(SQLITE_INDEXES)
            db.commit()
