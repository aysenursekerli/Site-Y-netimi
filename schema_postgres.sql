-- Site Yönetim Sistemi - PostgreSQL Uyumlu Çoklu Site (Multi-Tenant) Referans Şema (DDL)
-- Uygulama SQLite ile anında çalışır ve DATABASE_URL=postgresql://... verildiğinde
-- birebir aynı şema ile PostgreSQL üzerinde çalışır.

CREATE TABLE IF NOT EXISTS sites (
    id SERIAL PRIMARY KEY,
    name VARCHAR(150) NOT NULL,
    is_setup_completed BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS apartments (
    id SERIAL PRIMARY KEY,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    block_name VARCHAR(50) NOT NULL,
    floor INTEGER NOT NULL,
    door_no VARCHAR(20) NOT NULL,
    is_occupied BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_apartment_site_block_door UNIQUE (site_id, block_name, door_no)
);

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    site_id INTEGER REFERENCES sites(id) ON DELETE CASCADE,
    first_name VARCHAR(80) NOT NULL,
    last_name VARCHAR(80) NOT NULL,
    username VARCHAR(80) NOT NULL UNIQUE,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    phone VARCHAR(30) NOT NULL DEFAULT '',
    role VARCHAR(20) NOT NULL CHECK (role IN ('Admin', 'Sakin', 'Guvenlik', 'Gorevli')),
    apartment_id INTEGER REFERENCES apartments(id) ON DELETE SET NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS due_plans (
    id SERIAL PRIMARY KEY,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    year INTEGER NOT NULL,
    monthly_amount NUMERIC(10, 2) NOT NULL CHECK (monthly_amount >= 0),
    due_day INTEGER NOT NULL CHECK (due_day BETWEEN 1 AND 31),
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_due_plan_site_year UNIQUE (site_id, year)
);

CREATE TABLE IF NOT EXISTS dues (
    id SERIAL PRIMARY KEY,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
    due_plan_id INTEGER REFERENCES due_plans(id) ON DELETE SET NULL,
    period VARCHAR(40) NOT NULL,
    amount NUMERIC(10, 2) NOT NULL CHECK (amount >= 0),
    due_date DATE NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'Bekliyor' CHECK (status IN ('Ödendi', 'Bekliyor', 'Gecikmede')),
    is_one_time BOOLEAN NOT NULL DEFAULT FALSE,
    description VARCHAR(200),
    paid_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS tickets (
    id SERIAL PRIMARY KEY,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    resident_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
    category VARCHAR(40) NOT NULL CHECK (category IN (
        'Elektrik', 'Su/Tesisat', 'Doğalgaz/Isıtma', 'Asansör',
        'İnternet/İnterkom', 'Otopark/Kapı', 'Temizlik', 'Bahçe/Peyzaj', 'Ortak Alan/Yapı'
    )),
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
    id SERIAL PRIMARY KEY,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    title VARCHAR(180) NOT NULL,
    content TEXT NOT NULL,
    priority VARCHAR(20) NOT NULL DEFAULT 'Normal' CHECK (priority IN ('Normal', 'Önemli', 'Acil')),
    published_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS visitor_logs (
    id SERIAL PRIMARY KEY,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    entry_type VARCHAR(20) NOT NULL CHECK (entry_type IN ('Yaya', 'Araç')),
    visitor_name VARCHAR(120) NOT NULL,
    plate_number VARCHAR(25),
    apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
    visit_reason VARCHAR(30) NOT NULL CHECK (visit_reason IN ('Misafir', 'Kurye', 'Servis', 'Site Sakini')),
    entry_time TIMESTAMP,
    exit_time TIMESTAMP,
    status VARCHAR(20) NOT NULL DEFAULT 'İçeride' CHECK (status IN ('Bekleniyor', 'İçeride', 'Çıkış Yaptı')),
    is_pre_announced BOOLEAN NOT NULL DEFAULT FALSE,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Sakin araç plakaları (3NF 1:N - bir sakinin birden fazla aracı olabilir; plaka Güvenlik Panelinden tanımlanır)
CREATE TABLE IF NOT EXISTS resident_plates (
    id SERIAL PRIMARY KEY,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plate_number VARCHAR(20) NOT NULL,
    vehicle_note VARCHAR(120),
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_resident_plate_site UNIQUE (site_id, plate_number)
);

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
