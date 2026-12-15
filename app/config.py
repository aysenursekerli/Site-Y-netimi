import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"
UPLOAD_FOLDER = INSTANCE_DIR / "uploads" / "tickets"


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "site-yonetim-dev-secret-key-2026-change-in-prod")
    DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
    SQLITE_PATH = str(INSTANCE_DIR / "site_yonetim.db")
    UPLOAD_FOLDER = str(UPLOAD_FOLDER)
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB fotoğraf limiti
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif"}
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"


ROLE_ADMIN = "Admin"
ROLE_RESIDENT = "Sakin"
ROLE_SECURITY = "Guvenlik"
ROLE_STAFF = "Gorevli"

ROLE_LABELS = {
    ROLE_ADMIN: "Yönetici",
    ROLE_RESIDENT: "Site Sakini",
    ROLE_SECURITY: "Güvenlik",
    ROLE_STAFF: "Apartman Görevlisi",
}

TICKET_CATEGORIES = [
    "Elektrik",
    "Su/Tesisat",
    "Doğalgaz/Isıtma",
    "Asansör",
    "İnternet/İnterkom",
    "Otopark/Kapı",
    "Temizlik",
    "Bahçe/Peyzaj",
    "Ortak Alan/Yapı",
]

TICKET_STATUSES = ["Yeni", "İşlemde", "Çözüldü"]
DUES_STATUSES = ["Ödendi", "Bekliyor", "Gecikmede"]
ANNOUNCEMENT_PRIORITIES = ["Normal", "Önemli", "Acil"]
ENTRY_TYPES = ["Yaya", "Araç"]
VISIT_REASONS = ["Misafir", "Kurye", "Servis"]
VISITOR_STATUSES = ["Bekleniyor", "İçeride", "Çıkış Yaptı"]
