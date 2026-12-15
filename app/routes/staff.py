from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.auth_utils import roles_required
from app.config import ROLE_STAFF
from app.db import execute, now_str, query_all, query_one, today_str

bp = Blueprint("staff", __name__, url_prefix="/gorevli")


@bp.route("/")
@roles_required(ROLE_STAFF)
def dashboard():
    tab = request.args.get("sekme", "aktif").strip()
    if tab not in ("aktif", "havuz", "cozuldu"):
        tab = "aktif"

    staff_id = g.user.id
    today = today_str()

    counters = query_one(
        """
        SELECT
            COUNT(CASE WHEN status = 'Yeni' AND (assigned_staff_id = ? OR assigned_staff_id IS NULL) THEN 1 END) AS pending_count,
            COUNT(CASE WHEN status = 'İşlemde' AND assigned_staff_id = ? THEN 1 END) AS in_progress_count,
            COUNT(CASE WHEN status = 'Çözüldü' AND assigned_staff_id = ? AND SUBSTR(COALESCE(closed_at, ''), 1, 10) = ? THEN 1 END) AS resolved_today_count
        FROM tickets
        """,
        (staff_id, staff_id, staff_id, today),
    )

    if tab == "aktif":
        # Kendisine atanan açık işler (Yeni + İşlemde)
        tickets = query_all(
            """
            SELECT t.*, a.block_name, a.floor, a.door_no,
                   COALESCE(r.first_name || ' ' || r.last_name, 'Eski Sakin') AS resident_name,
                   COALESCE(r.phone, '') AS resident_phone
            FROM tickets t
            JOIN apartments a ON a.id = t.apartment_id
            LEFT JOIN users r ON r.id = t.resident_id
            WHERE t.assigned_staff_id = ? AND t.status IN ('Yeni', 'İşlemde')
            ORDER BY CASE t.status WHEN 'İşlemde' THEN 1 ELSE 2 END, t.created_at ASC
            """,
            (staff_id,),
        )
    elif tab == "havuz":
        # Henüz kimseye atanmamış yeni işler
        tickets = query_all(
            """
            SELECT t.*, a.block_name, a.floor, a.door_no,
                   COALESCE(r.first_name || ' ' || r.last_name, 'Eski Sakin') AS resident_name,
                   COALESCE(r.phone, '') AS resident_phone
            FROM tickets t
            JOIN apartments a ON a.id = t.apartment_id
            LEFT JOIN users r ON r.id = t.resident_id
            WHERE t.assigned_staff_id IS NULL AND t.status = 'Yeni'
            ORDER BY t.created_at ASC
            """
        )
    else:
        # Kendi çözdüğü işler
        tickets = query_all(
            """
            SELECT t.*, a.block_name, a.floor, a.door_no,
                   COALESCE(r.first_name || ' ' || r.last_name, 'Eski Sakin') AS resident_name,
                   COALESCE(r.phone, '') AS resident_phone
            FROM tickets t
            JOIN apartments a ON a.id = t.apartment_id
            LEFT JOIN users r ON r.id = t.resident_id
            WHERE t.assigned_staff_id = ? AND t.status = 'Çözüldü'
            ORDER BY t.closed_at DESC
            LIMIT 25
            """,
            (staff_id,),
        )

    pool_count_row = query_one(
        "SELECT COUNT(*) AS cnt FROM tickets WHERE assigned_staff_id IS NULL AND status = 'Yeni'"
    )

    return render_template(
        "staff/dashboard.html",
        counters=counters,
        tickets=tickets,
        active_tab=tab,
        pool_count=pool_count_row.cnt,
    )


@bp.route("/gorev/<int:ticket_id>/isleme-al", methods=["POST"])
@roles_required(ROLE_STAFF)
def take_in_progress(ticket_id):
    ticket = query_one("SELECT * FROM tickets WHERE id = ?", (ticket_id,))
    if ticket is None:
        flash("Görev bulunamadı.", "danger")
        return redirect(url_for("staff.dashboard"))

    if ticket.assigned_staff_id not in (None, g.user.id):
        flash("Bu görev başka bir apartman görevlisine atanmış.", "danger")
        return redirect(url_for("staff.dashboard"))

    if ticket.status == "Çözüldü":
        flash("Bu arıza zaten çözüldü olarak kapatılmış.", "warning")
        return redirect(url_for("staff.dashboard"))

    execute(
        "UPDATE tickets SET status = 'İşlemde', assigned_staff_id = ? WHERE id = ?",
        (g.user.id, ticket_id),
    )
    flash(f"Arıza #{ticket_id} üzerinize alındı ve 'İşlemde' durumuna geçirildi.", "success")
    return redirect(url_for("staff.dashboard", sekme="aktif"))


@bp.route("/gorev/<int:ticket_id>/cozuldu", methods=["POST"])
@roles_required(ROLE_STAFF)
def resolve_ticket(ticket_id):
    resolution_note = request.form.get("resolution_note", "").strip()
    ticket = query_one("SELECT * FROM tickets WHERE id = ?", (ticket_id,))

    if ticket is None:
        flash("Görev bulunamadı.", "danger")
        return redirect(url_for("staff.dashboard"))

    if ticket.assigned_staff_id != g.user.id:
        flash("Yalnızca üzerinize aldığınız görevleri çözüldü olarak işaretleyebilirsiniz.", "danger")
        return redirect(url_for("staff.dashboard"))

    if not resolution_note:
        flash("Lütfen görevi kapatmadan önce kısa bir çözüm notu yazın.", "warning")
        return redirect(url_for("staff.dashboard", sekme="aktif"))

    execute(
        """
        UPDATE tickets
        SET status = 'Çözüldü', resolution_note = ?, closed_at = ?
        WHERE id = ?
        """,
        (resolution_note, now_str(), ticket_id),
    )
    flash(f"Arıza #{ticket_id} başarıyla çözüldü olarak kapatıldı.", "success")
    return redirect(url_for("staff.dashboard", sekme="aktif"))
