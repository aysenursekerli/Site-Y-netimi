from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from app.auth_utils import roles_required, save_ticket_photo
from app.config import ENTRY_TYPES, ROLE_RESIDENT, TICKET_CATEGORIES, VISIT_REASONS
from app.db import execute, insert_returning_id, now_str, query_all, query_one, sync_overdue_dues

bp = Blueprint("resident", __name__, url_prefix="/sakin")


@bp.route("/")
@roles_required(ROLE_RESIDENT)
def dashboard():
    sync_overdue_dues()
    apt_id = g.user.apartment_id

    dues_summary = query_one(
        """
        SELECT
            COALESCE(SUM(CASE WHEN status IN ('Bekliyor', 'Gecikmede') THEN amount ELSE 0 END), 0) AS unpaid_total,
            COALESCE(SUM(CASE WHEN status = 'Gecikmede' THEN amount ELSE 0 END), 0) AS overdue_total,
            COUNT(CASE WHEN status = 'Gecikmede' THEN 1 END) AS overdue_count,
            COUNT(CASE WHEN status = 'Bekliyor' THEN 1 END) AS pending_count,
            MIN(CASE WHEN status IN ('Bekliyor', 'Gecikmede') THEN due_date END) AS nearest_due_date
        FROM dues
        WHERE apartment_id = ?
        """,
        (apt_id,),
    )

    latest_announcement = query_one(
        """
        SELECT * FROM announcements
        WHERE is_active = 1
        ORDER BY
            CASE priority WHEN 'Acil' THEN 1 WHEN 'Önemli' THEN 2 ELSE 3 END,
            published_at DESC
        LIMIT 1
        """
    )

    open_tickets = query_all(
        """
        SELECT t.*, s.first_name || ' ' || s.last_name AS staff_name
        FROM tickets t
        LEFT JOIN users s ON s.id = t.assigned_staff_id
        WHERE t.apartment_id = ?
        ORDER BY t.created_at DESC
        LIMIT 3
        """,
        (apt_id,),
    )

    upcoming_guests = query_all(
        """
        SELECT * FROM visitor_logs
        WHERE apartment_id = ? AND is_pre_announced = 1 AND status = 'Bekleniyor'
        ORDER BY created_at DESC
        LIMIT 3
        """,
        (apt_id,),
    )

    my_plates = query_all(
        """
        SELECT id, plate_number, vehicle_note, created_at
        FROM resident_plates
        WHERE user_id = ?
        ORDER BY created_at DESC, plate_number ASC
        """,
        (g.user.id,),
    )

    return render_template(
        "resident/dashboard.html",
        dues_summary=dues_summary,
        latest_announcement=latest_announcement,
        open_tickets=open_tickets,
        upcoming_guests=upcoming_guests,
        my_plates=my_plates,
    )


@bp.route("/aidatlarim")
@roles_required(ROLE_RESIDENT)
def my_dues():
    sync_overdue_dues()
    apt_id = g.user.apartment_id

    dues_list = query_all(
        """
        SELECT * FROM dues
        WHERE apartment_id = ?
        ORDER BY period DESC, id DESC
        """,
        (apt_id,),
    )

    totals = query_one(
        """
        SELECT
            COALESCE(SUM(CASE WHEN status = 'Ödendi' THEN amount ELSE 0 END), 0) AS paid_sum,
            COALESCE(SUM(CASE WHEN status IN ('Bekliyor', 'Gecikmede') THEN amount ELSE 0 END), 0) AS unpaid_sum,
            COALESCE(SUM(CASE WHEN status = 'Gecikmede' THEN amount ELSE 0 END), 0) AS overdue_sum
        FROM dues
        WHERE apartment_id = ?
        """,
        (apt_id,),
    )

    return render_template(
        "resident/dues.html",
        dues_list=dues_list,
        totals=totals,
    )


@bp.route("/arizalarim")
@roles_required(ROLE_RESIDENT)
def my_tickets():
    apt_id = g.user.apartment_id
    tickets_list = query_all(
        """
        SELECT t.*, s.first_name || ' ' || s.last_name AS staff_name
        FROM tickets t
        LEFT JOIN users s ON s.id = t.assigned_staff_id
        WHERE t.apartment_id = ?
        ORDER BY t.created_at DESC
        """,
        (apt_id,),
    )
    return render_template("resident/tickets.html", tickets_list=tickets_list)


@bp.route("/arizalarim/ekle", methods=["POST"])
@roles_required(ROLE_RESIDENT)
def create_ticket():
    if not g.user.apartment_id:
        flash("Hesabınıza tanımlı bir daire bulunamadı. Lütfen site yönetimi ile iletişime geçin.", "danger")
        return redirect(url_for("resident.my_tickets"))

    category = request.form.get("category", "").strip()
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    photo_file = request.files.get("photo")

    if category not in TICKET_CATEGORIES:
        flash("Lütfen geçerli bir arıza kategorisi seçin.", "danger")
        return redirect(url_for("resident.my_tickets"))

    if not title or not description:
        flash("Arıza başlığı ve açıklaması zorunludur.", "danger")
        return redirect(url_for("resident.my_tickets"))

    try:
        photo_filename = save_ticket_photo(photo_file)
    except ValueError as err:
        flash(str(err), "danger")
        return redirect(url_for("resident.my_tickets"))

    insert_returning_id(
        """
        INSERT INTO tickets (
            resident_id, apartment_id, category, title, description, photo_path, status, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, 'Yeni', ?)
        """,
        (g.user.id, g.user.apartment_id, category, title, description, photo_filename, now_str()),
    )

    flash("Arıza / talep bildiriminiz yönetime iletildi. Canlı durumunu aşağıdan takip edebilirsiniz.", "success")
    return redirect(url_for("resident.my_tickets"))


@bp.route("/duyurular")
@roles_required(ROLE_RESIDENT)
def announcements():
    items = query_all(
        """
        SELECT * FROM announcements
        WHERE is_active = 1
        ORDER BY
            CASE priority WHEN 'Acil' THEN 1 WHEN 'Önemli' THEN 2 ELSE 3 END,
            published_at DESC
        """
    )
    return render_template("resident/announcements.html", announcements_list=items)


@bp.route("/misafir-bildir", methods=["GET", "POST"])
@roles_required(ROLE_RESIDENT)
def guest_preannounce():
    apt_id = g.user.apartment_id

    if request.method == "POST":
        if not apt_id:
            flash("Hesabınıza bağlı daire bulunamadı.", "danger")
            return redirect(url_for("resident.guest_preannounce"))

        entry_type = request.form.get("entry_type", "Yaya").strip()
        visitor_name = request.form.get("visitor_name", "").strip()
        plate_number = request.form.get("plate_number", "").strip().upper() or None
        visit_reason = request.form.get("visit_reason", "Misafir").strip()

        if entry_type not in ENTRY_TYPES:
            entry_type = "Yaya"
        if visit_reason not in VISIT_REASONS:
            visit_reason = "Misafir"

        if not visitor_name:
            flash("Ziyaretçi ad-soyad bilgisi zorunludur.", "danger")
            return redirect(url_for("resident.guest_preannounce"))

        if entry_type == "Araç" and not plate_number:
            flash("Araçlı giriş ön bildirimi için lütfen plaka bilgisini girin.", "danger")
            return redirect(url_for("resident.guest_preannounce"))

        insert_returning_id(
            """
            INSERT INTO visitor_logs (
                entry_type, visitor_name, plate_number, apartment_id, visit_reason,
                entry_time, exit_time, status, is_pre_announced, created_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, NULL, NULL, 'Bekleniyor', 1, ?, ?)
            """,
            (entry_type, visitor_name, plate_number, apt_id, visit_reason, g.user.id, now_str()),
        )

        flash(f"{visitor_name} güvenlik ekranına 'Beklenen Misafir' olarak iletildi.", "success")
        return redirect(url_for("resident.guest_preannounce"))

    my_guests = query_all(
        """
        SELECT * FROM visitor_logs
        WHERE apartment_id = ? AND is_pre_announced = 1
        ORDER BY
            CASE status WHEN 'Bekleniyor' THEN 1 WHEN 'İçeride' THEN 2 ELSE 3 END,
            created_at DESC
        LIMIT 20
        """,
        (apt_id,),
    )

    return render_template("resident/guest_preannounce.html", my_guests=my_guests)


@bp.route("/misafir-bildir/<int:log_id>/iptal", methods=["POST"])
@roles_required(ROLE_RESIDENT)
def cancel_preannounce(log_id):
    log = query_one(
        """
        SELECT id FROM visitor_logs
        WHERE id = ? AND apartment_id = ? AND is_pre_announced = 1 AND status = 'Bekleniyor'
        """,
        (log_id, g.user.apartment_id),
    )
    if log is None:
        flash("İptal edilebilecek ön bildirim bulunamadı.", "warning")
        return redirect(url_for("resident.guest_preannounce"))

    execute("DELETE FROM visitor_logs WHERE id = ?", (log_id,))
    flash("Misafir ön bildirimi iptal edildi.", "info")
    return redirect(url_for("resident.guest_preannounce"))
