from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from app.auth_utils import get_role_home_url, login_required
from app.config import ROLE_ADMIN, ROLE_RESIDENT, ROLE_STAFF
from app.db import query_one

bp = Blueprint("auth", __name__)


@bp.route("/")
def index():
    if g.user is not None:
        return redirect(get_role_home_url(g.user.role, g.user))
    return redirect(url_for("auth.login"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user is not None:
        return redirect(get_role_home_url(g.user.role, g.user))

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip().lower()
        password = request.form.get("password", "")

        if not identifier or not password:
            flash("Lütfen kullanıcı adı/e-posta ve şifrenizi girin.", "danger")
            return render_template("auth/login.html")

        user = query_one(
            """
            SELECT u.*, COALESCE(s.is_setup_completed, 0) AS site_setup_completed
            FROM users u
            LEFT JOIN sites s ON s.id = u.site_id
            WHERE (LOWER(u.username) = ? OR LOWER(u.email) = ?) AND u.is_active = 1
            """,
            (identifier, identifier),
        )

        if user is None or not check_password_hash(user.password_hash, password):
            flash("Kullanıcı adı/e-posta veya şifre hatalı.", "danger")
            return render_template("auth/login.html", identifier=identifier)

        # Oturumu yenile ve kullanıcıyı rol paneline (veya kurulum sihirbazına) yönlendir
        csrf_keep = session.get("_csrf_token")
        session.clear()
        if csrf_keep:
            session["_csrf_token"] = csrf_keep
        session["user_id"] = user.id
        session["user_role"] = user.role
        session["site_id"] = user.site_id
        flash(f"Hoş geldiniz, {user.first_name} {user.last_name}!", "success")
        return redirect(get_role_home_url(user.role, user))

    return render_template("auth/login.html")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("Oturumunuz güvenli bir şekilde sonlandırıldı.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/uploads/tickets/<path:filename>")
@login_required
def ticket_photo(filename):
    """Arıza fotoğraflarını yalnızca aynı sitedeki yetkili roller veya ilgili dairenin sakini görüntüleyebilir."""
    ticket = query_one(
        "SELECT site_id, apartment_id, resident_id FROM tickets WHERE photo_path = ?",
        (filename,),
    )
    if ticket is None:
        abort(404)

    if ticket.site_id != g.user.site_id:
        abort(403)

    if g.user.role in (ROLE_ADMIN, ROLE_STAFF):
        return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)

    if g.user.role == ROLE_RESIDENT and g.user.apartment_id == ticket.apartment_id:
        return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)

    abort(403)
