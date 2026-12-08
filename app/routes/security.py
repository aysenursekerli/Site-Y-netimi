from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.auth_utils import roles_required
from app.config import ENTRY_TYPES, ROLE_SECURITY, VISIT_REASONS
from app.db import execute, insert_returning_id, now_str, query_all, query_one, today_str

bp = Blueprint("security", __name__, url_prefix="/guvenlik")


@bp.route("/")
@roles_required(ROLE_SECURITY)
def dashboard():
    search_q = request.args.get("arama", "").strip()

    apartments = query_all(
        """
        SELECT a.*,
               (SELECT u.first_name || ' ' || u.last_name FROM users u
                WHERE u.apartment_id = a.id AND u.role = 'Sakin' AND u.is_active = 1
                LIMIT 1) AS resident_name
        FROM apartments a
        ORDER BY a.block_name ASC, CAST(a.door_no AS INTEGER) ASC
        """
    )

    expected_guests = query_all(
        """
        SELECT v.*, a.block_name, a.door_no,
               u.first_name || ' ' || u.last_name AS announced_by
        FROM visitor_logs v
        JOIN apartments a ON a.id = v.apartment_id
        LEFT JOIN users u ON u.id = v.created_by
        WHERE v.status = 'Bekleniyor' AND v.is_pre_announced = 1
        ORDER BY v.created_at DESC
        """
    )

    active_where = "v.status = 'İçeride'"
    active_params = []
    if search_q:
        like_term = f"%{search_q}%"
        active_where += """
            AND (
                LOWER(v.visitor_name) LIKE LOWER(?)
                OR LOWER(COALESCE(v.plate_number, '')) LIKE LOWER(?)
                OR LOWER(a.block_name || ' ' || a.door_no) LIKE LOWER(?)
            )
        """
        active_params.extend([like_term, like_term, like_term])

    active_inside = query_all(
        f"""
        SELECT v.*, a.block_name, a.door_no
        FROM visitor_logs v
        JOIN apartments a ON a.id = v.apartment_id
        WHERE {active_where}
        ORDER BY v.entry_time DESC
        """,
        tuple(active_params),
    )

    recent_exits = query_all(
        """
        SELECT v.*, a.block_name, a.door_no
        FROM visitor_logs v
        JOIN apartments a ON a.id = v.apartment_id
        WHERE v.status = 'Çıkış Yaptı'
          AND SUBSTR(COALESCE(v.exit_time, v.created_at), 1, 10) = ?
        ORDER BY v.exit_time DESC
        LIMIT 15
        """,
        (today_str(),),
    )

    counts = query_one(
        """
        SELECT
            COUNT(CASE WHEN status = 'İçeride' THEN 1 END) AS inside_total,
            COUNT(CASE WHEN status = 'İçeride' AND entry_type = 'Araç' THEN 1 END) AS vehicles_inside,
            COUNT(CASE WHEN status = 'Bekleniyor' AND is_pre_announced = 1 THEN 1 END) AS expected_total
        FROM visitor_logs
        """
    )

    return render_template(
        "security/dashboard.html",
        apartments=apartments,
        expected_guests=expected_guests,
        active_inside=active_inside,
        recent_exits=recent_exits,
        counts=counts,
        search_q=search_q,
    )


@bp.route("/giris", methods=["POST"])
@roles_required(ROLE_SECURITY)
def create_entry():
    entry_type = request.form.get("entry_type", "Yaya").strip()
    visitor_name = request.form.get("visitor_name", "").strip()
    plate_number = request.form.get("plate_number", "").strip().upper() or None
    apartment_id_raw = request.form.get("apartment_id", "").strip()
    visit_reason = request.form.get("visit_reason", "Misafir").strip()

    if entry_type not in ENTRY_TYPES:
        entry_type = "Yaya"
    if visit_reason not in VISIT_REASONS:
        visit_reason = "Misafir"

    if not visitor_name or not apartment_id_raw.isdigit():
        flash("Ziyaretçi adı ve gidilecek daire seçimi zorunludur.", "danger")
        return redirect(url_for("security.dashboard"))

    if entry_type == "Araç" and not plate_number:
        flash("Araç girişi için lütfen plaka numarasını girin.", "danger")
        return redirect(url_for("security.dashboard"))

    insert_returning_id(
        """
        INSERT INTO visitor_logs (
            entry_type, visitor_name, plate_number, apartment_id, visit_reason,
            entry_time, exit_time, status, is_pre_announced, created_by, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, NULL, 'İçeride', 0, ?, ?)
        """,
        (
            entry_type,
            visitor_name,
            plate_number if entry_type == "Araç" else None,
            int(apartment_id_raw),
            visit_reason,
            now_str(),
            g.user.id,
            now_str(),
        ),
    )

    flash(f"{visitor_name} için giriş kaydı oluşturuldu.", "success")
    return redirect(url_for("security.dashboard"))


@bp.route("/on-bildirim/<int:log_id>/iceri-al", methods=["POST"])
@roles_required(ROLE_SECURITY)
def checkin_preannounced(log_id):
    log = query_one(
        "SELECT * FROM visitor_logs WHERE id = ? AND status = 'Bekleniyor'",
        (log_id,),
    )
    if log is None:
        flash("Beklenen misafir kaydı bulunamadı veya zaten giriş yapmış.", "warning")
        return redirect(url_for("security.dashboard"))

    plate_override = request.form.get("plate_number", "").strip().upper()
    final_plate = plate_override or log.plate_number

    execute(
        """
        UPDATE visitor_logs
        SET status = 'İçeride', entry_time = ?, plate_number = ?
        WHERE id = ?
        """,
        (now_str(), final_plate, log_id),
    )
    flash(f"Ön bildirimli misafir ({log.visitor_name}) içeri alındı.", "success")
    return redirect(url_for("security.dashboard"))


@bp.route("/cikis/<int:log_id>", methods=["POST"])
@roles_required(ROLE_SECURITY)
def mark_exit(log_id):
    log = query_one(
        "SELECT id, visitor_name FROM visitor_logs WHERE id = ? AND status = 'İçeride'",
        (log_id,),
    )
    if log is None:
        flash("Aktif giriş kaydı bulunamadı.", "warning")
        return redirect(url_for("security.dashboard"))

    execute(
        "UPDATE visitor_logs SET status = 'Çıkış Yaptı', exit_time = ? WHERE id = ?",
        (now_str(), log_id),
    )
    flash(f"{log.visitor_name} için çıkış saati kaydedildi.", "info")
    return redirect(url_for("security.dashboard"))
