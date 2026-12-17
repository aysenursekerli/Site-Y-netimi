from functools import wraps
from pathlib import Path
import secrets
import uuid
from flask import abort, current_app, flash, g, redirect, request, session, url_for
from werkzeug.utils import secure_filename

from app.config import ROLE_ADMIN, ROLE_RESIDENT, ROLE_SECURITY, ROLE_STAFF
from app.db import query_one


ROLE_HOME_ENDPOINTS = {
    ROLE_ADMIN: "admin.dashboard",
    ROLE_RESIDENT: "resident.dashboard",
    ROLE_SECURITY: "security.dashboard",
    ROLE_STAFF: "staff.dashboard",
}


def needs_site_setup(user) -> bool:
    if user is None:
        return False
    if user.role == ROLE_ADMIN:
        return user.site_id is None or not bool(user.site_setup_completed)
    return False


def get_role_home_url(role: str, user=None) -> str:
    if user is not None and needs_site_setup(user):
        return url_for("admin.setup")
    endpoint = ROLE_HOME_ENDPOINTS.get(role, "auth.login")
    return url_for(endpoint)


def load_logged_in_user():
    user_id = session.get("user_id")
    if not user_id:
        g.user = None
        g.site_id = None
        return

    user = query_one(
        """
        SELECT u.id, u.site_id, u.first_name, u.last_name, u.username, u.email, u.phone,
               u.role, u.apartment_id, u.is_active,
               a.block_name, a.floor, a.door_no,
               s.name AS site_name,
               COALESCE(s.is_setup_completed, 0) AS site_setup_completed
        FROM users u
        LEFT JOIN apartments a ON a.id = u.apartment_id
        LEFT JOIN sites s ON s.id = u.site_id
        WHERE u.id = ? AND u.is_active = 1
        """,
        (user_id,),
    )
    if user is None:
        session.clear()
        g.user = None
        g.site_id = None
    else:
        g.user = user
        session["site_id"] = user.site_id
        g.site_id = user.site_id


def enforce_site_setup():
    """Kurulumu tamamlanmamış yöneticiyi yalnızca ilk kurulum sihirbazına yönlendirir."""
    if g.user is None:
        return None
    if request.endpoint in (None, "static", "auth.login", "auth.logout", "admin.setup"):
        return None
    if needs_site_setup(g.user):
        return redirect(url_for("admin.setup"))
    return None


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if g.user is None:
            flash("Devam etmek için lütfen giriş yapın.", "warning")
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped_view


def roles_required(*allowed_roles):
    def decorator(view):
        @wraps(view)
        def wrapped_view(*args, **kwargs):
            if g.user is None:
                flash("Devam etmek için lütfen giriş yapın.", "warning")
                return redirect(url_for("auth.login", next=request.path))
            if g.user.role not in allowed_roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped_view

    return decorator


def get_csrf_token() -> str:
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_hex(32)
        session["_csrf_token"] = token
    return token


def validate_csrf():
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        expected = session.get("_csrf_token")
        provided = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
        if not expected or not provided or not secrets.compare_digest(expected, provided):
            abort(403)


def allowed_file(filename: str) -> bool:
    if "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in current_app.config["ALLOWED_EXTENSIONS"]


def save_ticket_photo(file_storage):
    if not file_storage or not file_storage.filename:
        return None
    if not allowed_file(file_storage.filename):
        raise ValueError("Sadece PNG, JPG, JPEG, WEBP veya GIF formatında fotoğraf yükleyebilirsiniz.")

    safe_name = secure_filename(file_storage.filename)
    ext = safe_name.rsplit(".", 1)[1].lower()
    unique_name = f"ticket_{uuid.uuid4().hex}.{ext}"
    upload_dir = Path(current_app.config["UPLOAD_FOLDER"])
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_storage.save(str(upload_dir / unique_name))
    return unique_name
