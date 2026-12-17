from datetime import datetime
from flask import Flask, g, render_template
from app.auth_utils import enforce_site_setup, get_csrf_token, get_role_home_url, load_logged_in_user, validate_csrf
from app.config import (
    ANNOUNCEMENT_PRIORITIES,
    Config,
    DUES_STATUSES,
    ENTRY_TYPES,
    ROLE_LABELS,
    TICKET_CATEGORIES,
    TICKET_STATUSES,
    VISIT_REASONS,
)
from app.db import close_db, init_db, sync_overdue_dues
from app.seed import seed_if_empty


TURKISH_MONTHS = {
    1: "Ocak",
    2: "Şubat",
    3: "Mart",
    4: "Nisan",
    5: "Mayıs",
    6: "Haziran",
    7: "Temmuz",
    8: "Ağustos",
    9: "Eylül",
    10: "Ekim",
    11: "Kasım",
    12: "Aralık",
}


def format_tl(value) -> str:
    try:
        amount = float(value or 0)
    except (TypeError, ValueError):
        amount = 0.0
    formatted = f"{amount:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{formatted} ₺"


def format_dt_tr(value) -> str:
    if not value:
        return "—"
    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y %H:%M")
    text = str(value).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(text[:19], fmt).strftime("%d.%m.%Y %H:%M")
        except ValueError:
            continue
    return text


def format_date_tr(value) -> str:
    if not value:
        return "—"
    text = str(value).strip()
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").strftime("%d.%m.%Y")
    except ValueError:
        return text


def format_period_tr(value) -> str:
    if not value:
        return "—"
    text = str(value).strip()
    parts = text.split("-")
    if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
        month_name = TURKISH_MONTHS.get(int(parts[1]), parts[1])
        return f"{month_name} {parts[0]}"
    return text


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)

    # DB yaşam döngüsü ve otomatik şema + örnek veri kurulumu
    app.teardown_appcontext(close_db)
    init_db(app)
    with app.app_context():
        seed_if_empty()
        sync_overdue_dues()

    # İstek öncesi kullanıcı yükleme, ilk kurulum kontrolü ve CSRF doğrulama
    app.before_request(load_logged_in_user)
    app.before_request(enforce_site_setup)
    app.before_request(validate_csrf)

    @app.after_request
    def prevent_stale_auth_cache(response):
        # Tarayıcı geri tuşuyla eski oturuma ait önbelleklenmiş sayfaların görünmesini engelle
        if not response.headers.get("Cache-Control"):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
        return response

    # Jinja filtreleri ve global yardımcılar
    app.jinja_env.filters["tl"] = format_tl
    app.jinja_env.filters["dt_tr"] = format_dt_tr
    app.jinja_env.filters["date_tr"] = format_date_tr
    app.jinja_env.filters["period_tr"] = format_period_tr

    @app.context_processor
    def inject_globals():
        return {
            "current_user": getattr(g, "user", None),
            "csrf_token": get_csrf_token,
            "role_labels": ROLE_LABELS,
            "role_home_url": get_role_home_url,
            "ticket_categories": TICKET_CATEGORIES,
            "ticket_statuses": TICKET_STATUSES,
            "dues_statuses": DUES_STATUSES,
            "announcement_priorities": ANNOUNCEMENT_PRIORITIES,
            "entry_types": ENTRY_TYPES,
            "visit_reasons": VISIT_REASONS,
        }

    # Blueprint kayıtları
    from app.routes.auth import bp as auth_bp
    from app.routes.admin import bp as admin_bp
    from app.routes.resident import bp as resident_bp
    from app.routes.security import bp as security_bp
    from app.routes.staff import bp as staff_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(resident_bp)
    app.register_blueprint(security_bp)
    app.register_blueprint(staff_bp)

    # Hata sayfaları
    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def file_too_large(_error):
        return render_template("errors/403.html", custom_message="Yüklenen dosya boyutu 5 MB sınırını aşıyor."), 413

    return app
