from datetime import date
from flask import Blueprint, flash, g, redirect, render_template, request, send_file, url_for
from werkzeug.security import generate_password_hash

from app.auth_utils import roles_required
from app.config import (
    ROLE_ADMIN,
    ROLE_RESIDENT,
    ROLE_SECURITY,
    ROLE_STAFF,
)
from app.db import execute, get_db, insert_returning_id, normalize_plate, now_str, query_all, query_one, sync_overdue_dues

bp = Blueprint("admin", __name__, url_prefix="/admin")


@bp.route("/")
@roles_required(ROLE_ADMIN)
def dashboard():
    sync_overdue_dues()

    # Aidat durum dağılımı (Pasta grafiği için)
    status_rows = query_all(
        """
        SELECT status, COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS total
        FROM dues
        GROUP BY status
        """
    )
    by_status = {r.status: r for r in status_rows}
    dues_chart = {"labels": [], "counts": [], "amounts": []}
    for st in ("Ödendi", "Bekliyor", "Gecikmede"):
        row = by_status.get(st)
        dues_chart["labels"].append(st)
        dues_chart["counts"].append(int(row.cnt) if row else 0)
        dues_chart["amounts"].append(round(float(row.total), 2) if row else 0.0)
    dues_chart_total_count = sum(dues_chart["counts"])

    ticket_summary = query_one(
        """
        SELECT
            COUNT(CASE WHEN status IN ('Yeni', 'İşlemde') THEN 1 END) AS open_count,
            COUNT(CASE WHEN status = 'Yeni' THEN 1 END) AS new_count,
            COUNT(CASE WHEN status = 'İşlemde' THEN 1 END) AS in_progress_count
        FROM tickets
        """
    )

    active_announcements = query_one(
        "SELECT COUNT(*) AS cnt FROM announcements WHERE is_active = 1"
    )

    inside_visitors = query_one(
        """
        SELECT
            COUNT(*) AS total_inside,
            COUNT(CASE WHEN entry_type = 'Araç' THEN 1 END) AS vehicles_inside,
            COUNT(CASE WHEN entry_type = 'Yaya' THEN 1 END) AS pedestrians_inside
        FROM visitor_logs
        WHERE status = 'İçeride'
        """
    )

    # Ziyaretçi gizliliği: Ad-Soyad bilgisi yöneticiye gönderilmez
    recent_visitors = query_all(
        """
        SELECT v.id, v.entry_type, v.plate_number, v.visit_reason, v.entry_time,
               a.block_name, a.door_no
        FROM visitor_logs v
        JOIN apartments a ON a.id = v.apartment_id
        WHERE v.status = 'İçeride'
        ORDER BY v.entry_time DESC
        LIMIT 6
        """
    )

    return render_template(
        "admin/dashboard.html",
        ticket_summary=ticket_summary,
        active_announcements_count=active_announcements.cnt,
        inside_visitors=inside_visitors,
        recent_visitors=recent_visitors,
        dues_chart=dues_chart,
        dues_chart_total_count=dues_chart_total_count,
    )


# ---------------------------------------------------------------------------
# AİDAT VE FİNANS TAKİBİ
# ---------------------------------------------------------------------------
def _fetch_dues(status_filter="", period_filter="", apt_filter=""):
    where_clauses = ["1 = 1"]
    params = []

    if status_filter in ("Ödendi", "Bekliyor", "Gecikmede"):
        where_clauses.append("d.status = ?")
        params.append(status_filter)
    if period_filter:
        where_clauses.append("d.period = ?")
        params.append(period_filter)
    if apt_filter.isdigit():
        where_clauses.append("d.apartment_id = ?")
        params.append(int(apt_filter))

    where_sql = " AND ".join(where_clauses)
    return query_all(
        f"""
        SELECT d.*, a.block_name, a.floor, a.door_no,
               (SELECT u.first_name || ' ' || u.last_name FROM users u
                WHERE u.apartment_id = a.id AND u.role = 'Sakin' AND u.is_active = 1
                LIMIT 1) AS resident_name
        FROM dues d
        JOIN apartments a ON a.id = d.apartment_id
        WHERE {where_sql}
        ORDER BY d.period DESC, a.block_name ASC, CAST(a.door_no AS INTEGER) ASC, d.id DESC
        """,
        tuple(params),
    )


def _dues_totals(status_filter="", period_filter="", apt_filter=""):
    where_clauses = ["1 = 1"]
    params = []

    if status_filter in ("Ödendi", "Bekliyor", "Gecikmede"):
        where_clauses.append("status = ?")
        params.append(status_filter)
    if period_filter:
        where_clauses.append("period = ?")
        params.append(period_filter)
    if apt_filter.isdigit():
        where_clauses.append("apartment_id = ?")
        params.append(int(apt_filter))

    where_sql = " AND ".join(where_clauses)
    return query_one(
        f"""
        SELECT
            COALESCE(SUM(CASE WHEN status = 'Ödendi' THEN amount ELSE 0 END), 0) AS paid_sum,
            COALESCE(SUM(CASE WHEN status = 'Bekliyor' THEN amount ELSE 0 END), 0) AS pending_sum,
            COALESCE(SUM(CASE WHEN status = 'Gecikmede' THEN amount ELSE 0 END), 0) AS overdue_sum
        FROM dues
        WHERE {where_sql}
        """,
        tuple(params),
    )


@bp.route("/aidatlar")
@roles_required(ROLE_ADMIN)
def dues():
    sync_overdue_dues()

    status_filter = request.args.get("durum", "").strip()
    period_filter = request.args.get("donem", "").strip()
    apt_filter = request.args.get("daire_id", "").strip()

    dues_list = _fetch_dues(status_filter, period_filter, apt_filter)

    apartments = query_all(
        "SELECT * FROM apartments ORDER BY block_name ASC, CAST(door_no AS INTEGER) ASC"
    )
    periods = query_all("SELECT DISTINCT period FROM dues ORDER BY period DESC")
    totals = _dues_totals()

    return render_template(
        "admin/dues.html",
        dues_list=dues_list,
        apartments=apartments,
        periods=periods,
        totals=totals,
        status_filter=status_filter,
        period_filter=period_filter,
        apt_filter=apt_filter,
        default_period=date.today().strftime("%Y-%m"),
        default_due_date=date.today().strftime("%Y-%m-20"),
    )


@bp.route("/aidatlar/pdf")
@roles_required(ROLE_ADMIN)
def dues_pdf():
    """Aktif filtrelere göre aidat ve finans kayıtlarını Türkçe karakter destekli PDF olarak indirir."""
    from app import format_date_tr, format_dt_tr, format_period_tr
    from app.pdf_export import build_dues_pdf

    sync_overdue_dues()

    status_filter = request.args.get("durum", "").strip()
    period_filter = request.args.get("donem", "").strip()
    apt_filter = request.args.get("daire_id", "").strip()

    filter_parts = []
    if status_filter in ("Ödendi", "Bekliyor", "Gecikmede"):
        filter_parts.append(f"Durum: {status_filter}")
    if period_filter:
        filter_parts.append(f"Dönem: {format_period_tr(period_filter)}")
    if apt_filter.isdigit():
        apt = query_one("SELECT block_name, door_no FROM apartments WHERE id = ?", (int(apt_filter),))
        if apt:
            filter_parts.append(f"Daire: {apt.block_name} Daire {apt.door_no}")

    filter_summary = " · ".join(filter_parts) if filter_parts else "Tümü (Filtresiz)"

    pdf_buffer = build_dues_pdf(
        _fetch_dues(status_filter, period_filter, apt_filter),
        _dues_totals(status_filter, period_filter, apt_filter),
        period_formatter=format_period_tr,
        date_formatter=format_date_tr,
        datetime_formatter=format_dt_tr,
        filter_summary=filter_summary,
    )
    filename = f"aidat_finans_raporu_{date.today().strftime('%Y%m%d')}.pdf"
    return send_file(pdf_buffer, mimetype="application/pdf", as_attachment=True, download_name=filename)


@bp.route("/aidatlar/ekle", methods=["POST"])
@roles_required(ROLE_ADMIN)
def add_dues():
    scope = request.form.get("scope", "single")
    apartment_id = request.form.get("apartment_id", "").strip()
    period = request.form.get("period", "").strip()
    amount_raw = request.form.get("amount", "").replace(",", ".").strip()
    due_date = request.form.get("due_date", "").strip()

    if not period or not due_date or not amount_raw:
        flash("Dönem, tutar ve son ödeme tarihi alanları zorunludur.", "danger")
        return redirect(url_for("admin.dues"))

    try:
        amount = round(float(amount_raw), 2)
        if amount <= 0:
            raise ValueError
    except ValueError:
        flash("Lütfen geçerli bir aidat tutarı girin.", "danger")
        return redirect(url_for("admin.dues"))

    initial_status = "Gecikmede" if due_date < date.today().strftime("%Y-%m-%d") else "Bekliyor"

    if scope in ("all_occupied", "all"):
        if scope == "all_occupied":
            target_apts = query_all("SELECT id FROM apartments WHERE is_occupied = 1")
        else:
            target_apts = query_all("SELECT id FROM apartments")

        added_count = 0
        skipped_count = 0
        for apt in target_apts:
            exists = query_one(
                "SELECT id FROM dues WHERE apartment_id = ? AND period = ?",
                (apt.id, period),
            )
            if exists:
                skipped_count += 1
                continue
            insert_returning_id(
                """
                INSERT INTO dues (apartment_id, period, amount, due_date, status)
                VALUES (?, ?, ?, ?, ?)
                """,
                (apt.id, period, amount, due_date, initial_status),
            )
            added_count += 1

        if added_count > 0:
            msg = f"{added_count} daireye toplu aidat borcu tanımlandı."
            if skipped_count > 0:
                msg += f" ({skipped_count} dairede bu dönem zaten mevcuttu.)"
            flash(msg, "success")
        else:
            flash("Seçilen dönem için tüm hedef dairelerde aidat kaydı zaten mevcut.", "warning")
    else:
        if not apartment_id.isdigit():
            flash("Lütfen bir daire seçin.", "danger")
            return redirect(url_for("admin.dues"))
        insert_returning_id(
            """
            INSERT INTO dues (apartment_id, period, amount, due_date, status)
            VALUES (?, ?, ?, ?, ?)
            """,
            (int(apartment_id), period, amount, due_date, initial_status),
        )
        flash("Daire bazlı aidat kaydı başarıyla oluşturuldu.", "success")

    return redirect(url_for("admin.dues"))


@bp.route("/aidatlar/<int:due_id>/odendi", methods=["POST"])
@roles_required(ROLE_ADMIN)
def mark_due_paid(due_id):
    due = query_one("SELECT id, status FROM dues WHERE id = ?", (due_id,))
    if due is None:
        flash("Aidat kaydı bulunamadı.", "danger")
        return redirect(url_for("admin.dues"))

    execute(
        "UPDATE dues SET status = 'Ödendi', paid_at = ? WHERE id = ?",
        (now_str(), due_id),
    )
    flash("Aidat ödemesi onaylandı ve 'Ödendi' olarak işaretlendi.", "success")
    return redirect(request.referrer or url_for("admin.dues"))


# ---------------------------------------------------------------------------
# ARIZA VE ŞİKAYET YÖNETİMİ
# ---------------------------------------------------------------------------
@bp.route("/arizalar")
@roles_required(ROLE_ADMIN)
def tickets():
    status_filter = request.args.get("durum", "").strip()
    category_filter = request.args.get("kategori", "").strip()

    where_clauses = ["1 = 1"]
    params = []

    if status_filter in ("Yeni", "İşlemde", "Çözüldü"):
        where_clauses.append("t.status = ?")
        params.append(status_filter)
    if category_filter:
        where_clauses.append("t.category = ?")
        params.append(category_filter)

    where_sql = " AND ".join(where_clauses)

    tickets_list = query_all(
        f"""
        SELECT t.*, a.block_name, a.floor, a.door_no,
               COALESCE(r.first_name || ' ' || r.last_name, 'Eski Sakin') AS resident_name,
               COALESCE(r.phone, '') AS resident_phone,
               s.first_name || ' ' || s.last_name AS staff_name
        FROM tickets t
        JOIN apartments a ON a.id = t.apartment_id
        LEFT JOIN users r ON r.id = t.resident_id
        LEFT JOIN users s ON s.id = t.assigned_staff_id
        WHERE {where_sql}
        ORDER BY
            CASE t.status WHEN 'Yeni' THEN 1 WHEN 'İşlemde' THEN 2 ELSE 3 END,
            t.created_at DESC
        """,
        tuple(params),
    )

    staff_list = query_all(
        "SELECT id, first_name, last_name, phone FROM users WHERE role = ? AND is_active = 1 ORDER BY first_name",
        (ROLE_STAFF,),
    )

    return render_template(
        "admin/tickets.html",
        tickets_list=tickets_list,
        staff_list=staff_list,
        status_filter=status_filter,
        category_filter=category_filter,
    )


@bp.route("/arizalar/<int:ticket_id>/ata", methods=["POST"])
@roles_required(ROLE_ADMIN)
def assign_ticket(ticket_id):
    staff_id_raw = request.form.get("staff_id", "").strip()
    ticket = query_one("SELECT id, status, assigned_staff_id FROM tickets WHERE id = ?", (ticket_id,))
    if ticket is None:
        flash("Arıza kaydı bulunamadı.", "danger")
        return redirect(url_for("admin.tickets"))

    # Tek seferlik atama kuralı: görevli atanmış arızaya yeniden atama yapılamaz
    if ticket.assigned_staff_id is not None:
        flash(f"Arıza #{ticket_id} için zaten bir görevli atanmış; yeniden atama yapılamaz.", "warning")
        return redirect(request.referrer or url_for("admin.tickets"))

    if ticket.status == "Çözüldü":
        flash("Çözülmüş bir arızaya görevli atanamaz.", "warning")
        return redirect(request.referrer or url_for("admin.tickets"))

    if not staff_id_raw.isdigit():
        flash("Lütfen atanacak apartman görevlisini seçin.", "danger")
        return redirect(request.referrer or url_for("admin.tickets"))

    staff = query_one(
        "SELECT id, first_name, last_name FROM users WHERE id = ? AND role = ? AND is_active = 1",
        (int(staff_id_raw), ROLE_STAFF),
    )
    if staff is None:
        flash("Seçilen apartman görevlisi bulunamadı.", "danger")
        return redirect(url_for("admin.tickets"))

    # Yarış durumuna karşı koşullu güncelleme
    updated = execute(
        "UPDATE tickets SET assigned_staff_id = ? WHERE id = ? AND assigned_staff_id IS NULL",
        (staff.id, ticket_id),
    )
    if not updated:
        flash(f"Arıza #{ticket_id} bu sırada başka bir görevliye atandı; yeniden atama yapılamaz.", "warning")
        return redirect(request.referrer or url_for("admin.tickets"))

    flash(f"Arıza #{ticket_id} başarıyla {staff.first_name} {staff.last_name} adlı görevliye atandı.", "success")
    return redirect(request.referrer or url_for("admin.tickets"))


# ---------------------------------------------------------------------------
# DUYURU YÖNETİMİ
# ---------------------------------------------------------------------------
@bp.route("/duyurular")
@roles_required(ROLE_ADMIN)
def announcements():
    items = query_all(
        """
        SELECT an.*, u.first_name || ' ' || u.last_name AS author_name
        FROM announcements an
        LEFT JOIN users u ON u.id = an.created_by
        ORDER BY an.is_active DESC, an.published_at DESC
        """
    )
    return render_template("admin/announcements.html", announcements_list=items)


@bp.route("/duyurular/ekle", methods=["POST"])
@roles_required(ROLE_ADMIN)
def add_announcement():
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    priority = "Acil" if request.form.get("is_urgent") == "1" else "Normal"

    if not title or not content:
        flash("Duyuru başlığı ve içeriği boş bırakılamaz.", "danger")
        return redirect(url_for("admin.announcements"))

    # Yeni duyurular her zaman doğrudan yayına alınır
    insert_returning_id(
        """
        INSERT INTO announcements (title, content, priority, published_at, is_active, created_by)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (title, content, priority, now_str(), True, g.user.id),
    )
    flash("Yeni duyuru başarıyla yayınlandı.", "success")
    return redirect(url_for("admin.announcements"))


@bp.route("/duyurular/<int:ann_id>/duzenle", methods=["POST"])
@roles_required(ROLE_ADMIN)
def edit_announcement(ann_id):
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    priority = "Acil" if request.form.get("is_urgent") == "1" else "Normal"

    if not title or not content:
        flash("Başlık ve içerik zorunludur.", "danger")
        return redirect(url_for("admin.announcements"))

    execute(
        "UPDATE announcements SET title = ?, content = ?, priority = ? WHERE id = ?",
        (title, content, priority, ann_id),
    )
    flash("Duyuru başarıyla güncellendi.", "success")
    return redirect(url_for("admin.announcements"))


@bp.route("/duyurular/<int:ann_id>/durum", methods=["POST"])
@roles_required(ROLE_ADMIN)
def toggle_announcement(ann_id):
    ann = query_one("SELECT id, is_active FROM announcements WHERE id = ?", (ann_id,))
    if ann is None:
        flash("Duyuru bulunamadı.", "danger")
        return redirect(url_for("admin.announcements"))

    if ann.is_active:
        execute("UPDATE announcements SET is_active = ? WHERE id = ?", (False, ann_id))
        flash("Duyuru yayından kaldırıldı.", "info")
    else:
        # Tekrar yayınlanırken yayın tarihi güncel tarih/saat ile yenilenir
        execute(
            "UPDATE announcements SET is_active = ?, published_at = ? WHERE id = ?",
            (True, now_str(), ann_id),
        )
        flash("Duyuru güncel tarihle tekrar yayına alındı.", "success")
    return redirect(url_for("admin.announcements"))


@bp.route("/duyurular/<int:ann_id>/sil", methods=["POST"])
@roles_required(ROLE_ADMIN)
def delete_announcement(ann_id):
    execute("DELETE FROM announcements WHERE id = ?", (ann_id,))
    flash("Duyuru silindi.", "info")
    return redirect(url_for("admin.announcements"))


# ---------------------------------------------------------------------------
# GÜVENLİK VE GİRİŞ-ÇIKIŞ DENETİMİ (SALT OKUNUR LOG)
# ---------------------------------------------------------------------------
@bp.route("/guvenlik-loglari")
@roles_required(ROLE_ADMIN)
def security_logs():
    search_q = request.args.get("arama", "").strip()
    date_filter = request.args.get("tarih", "").strip()
    apt_filter = request.args.get("daire_id", "").strip()
    status_filter = request.args.get("durum", "").strip()

    where_clauses = ["1 = 1"]
    params = []

    if search_q:
        # Gizlilik: ziyaretçi adı ile arama yapılmaz, yalnızca plaka (boşluksuz normalize) aranır
        norm_q = normalize_plate(search_q)
        where_clauses.append("REPLACE(UPPER(COALESCE(v.plate_number, '')), ' ', '') LIKE ?")
        params.append(f"%{norm_q}%")

    if date_filter:
        where_clauses.append(
            "(SUBSTR(COALESCE(v.entry_time, v.created_at), 1, 10) = ?)"
        )
        params.append(date_filter)

    if apt_filter.isdigit():
        where_clauses.append("v.apartment_id = ?")
        params.append(int(apt_filter))

    if status_filter in ("Bekleniyor", "İçeride", "Çıkış Yaptı"):
        where_clauses.append("v.status = ?")
        params.append(status_filter)

    where_sql = " AND ".join(where_clauses)

    # Ziyaretçi gizliliği: Ad-Soyad (visitor_name) yöneticiye gönderilmez
    logs = query_all(
        f"""
        SELECT v.id, v.entry_type, v.plate_number, v.visit_reason, v.entry_time,
               v.exit_time, v.status, v.is_pre_announced, v.created_at,
               a.block_name, a.door_no
        FROM visitor_logs v
        JOIN apartments a ON a.id = v.apartment_id
        WHERE {where_sql}
        ORDER BY COALESCE(v.entry_time, v.created_at) DESC
        """,
        tuple(params),
    )

    apartments = query_all(
        "SELECT * FROM apartments ORDER BY block_name ASC, CAST(door_no AS INTEGER) ASC"
    )

    return render_template(
        "admin/security_logs.html",
        logs=logs,
        apartments=apartments,
        search_q=search_q,
        date_filter=date_filter,
        apt_filter=apt_filter,
        status_filter=status_filter,
    )


# ---------------------------------------------------------------------------
# KULLANICI VE DAİRE YÖNETİMİ
# ---------------------------------------------------------------------------
@bp.route("/kullanicilar-daireler")
@roles_required(ROLE_ADMIN)
def users_apartments():
    apartments = query_all(
        """
        SELECT a.*,
               (SELECT COUNT(*) FROM users u WHERE u.apartment_id = a.id AND u.is_active = 1) AS resident_count
        FROM apartments a
        ORDER BY a.block_name ASC, CAST(a.door_no AS INTEGER) ASC
        """
    )

    users = query_all(
        """
        SELECT u.*, a.block_name, a.door_no
        FROM users u
        LEFT JOIN apartments a ON a.id = u.apartment_id
        ORDER BY
            CASE u.role
                WHEN 'Admin' THEN 1
                WHEN 'Guvenlik' THEN 2
                WHEN 'Gorevli' THEN 3
                ELSE 4
            END,
            u.first_name ASC
        """
    )

    # Plakalar Güvenlik Panelinden tanımlanır; burada yalnızca salt okunur gösterilir (3NF resident_plates -> users)
    vehicles = query_all(
        """
        SELECT u.apartment_id, rp.plate_number
        FROM resident_plates rp
        JOIN users u ON u.id = rp.user_id
        WHERE u.apartment_id IS NOT NULL
        ORDER BY rp.plate_number ASC
        """
    )
    plates_by_apt = {}
    for v in vehicles:
        plates_by_apt.setdefault(v.apartment_id, []).append(v.plate_number)

    return render_template(
        "admin/users_apartments.html",
        apartments=apartments,
        users=users,
        plates_by_apt=plates_by_apt,
    )


@bp.route("/daireler/ekle", methods=["POST"])
@roles_required(ROLE_ADMIN)
def add_apartment():
    block_name = request.form.get("block_name", "").strip()
    floor_raw = request.form.get("floor", "").strip()
    door_no = request.form.get("door_no", "").strip()
    is_occupied = request.form.get("is_occupied") == "1"

    if not block_name or not door_no or not floor_raw.lstrip("-").isdigit():
        flash("Blok adı, kat (sayısal) ve daire numarası zorunludur.", "danger")
        return redirect(url_for("admin.users_apartments"))

    existing = query_one(
        "SELECT id FROM apartments WHERE LOWER(block_name) = LOWER(?) AND door_no = ?",
        (block_name, door_no),
    )
    if existing:
        flash(f"{block_name} Daire {door_no} sistemde zaten kayıtlı.", "warning")
        return redirect(url_for("admin.users_apartments"))

    insert_returning_id(
        "INSERT INTO apartments (block_name, floor, door_no, is_occupied) VALUES (?, ?, ?, ?)",
        (block_name, int(floor_raw), door_no, is_occupied),
    )
    flash(f"{block_name} Daire {door_no} başarıyla eklendi.", "success")
    return redirect(url_for("admin.users_apartments"))


@bp.route("/daireler/<int:apt_id>/durum", methods=["POST"])
@roles_required(ROLE_ADMIN)
def toggle_apartment_occupied(apt_id):
    apt = query_one("SELECT id, is_occupied FROM apartments WHERE id = ?", (apt_id,))
    if apt is None:
        flash("Daire bulunamadı.", "danger")
        return redirect(url_for("admin.users_apartments"))

    new_state = not bool(apt.is_occupied)
    execute("UPDATE apartments SET is_occupied = ? WHERE id = ?", (new_state, apt_id))
    flash("Daire durumu güncellendi.", "info")
    return redirect(url_for("admin.users_apartments"))


@bp.route("/kullanicilar/ekle", methods=["POST"])
@roles_required(ROLE_ADMIN)
def add_user():
    first_name = request.form.get("first_name", "").strip()
    last_name = request.form.get("last_name", "").strip()
    username = request.form.get("username", "").strip().lower()
    email = request.form.get("email", "").strip().lower()
    phone = request.form.get("phone", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role", "").strip()
    apartment_id_raw = request.form.get("apartment_id", "").strip()

    if not all([first_name, last_name, username, email, password, role]):
        flash("Lütfen tüm zorunlu kullanıcı bilgilerini doldurun.", "danger")
        return redirect(url_for("admin.users_apartments"))

    if role not in (ROLE_ADMIN, ROLE_RESIDENT, ROLE_SECURITY, ROLE_STAFF):
        flash("Geçersiz rol seçimi.", "danger")
        return redirect(url_for("admin.users_apartments"))

    if len(password) < 6:
        flash("Şifre en az 6 karakter olmalıdır.", "danger")
        return redirect(url_for("admin.users_apartments"))

    apartment_id = None
    if role == ROLE_RESIDENT:
        if not apartment_id_raw.isdigit():
            flash("Site Sakini hesabı için bağlı bir daire seçilmelidir.", "danger")
            return redirect(url_for("admin.users_apartments"))
        apartment_id = int(apartment_id_raw)

    duplicate = query_one(
        "SELECT id FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?",
        (username, email),
    )
    if duplicate:
        flash("Bu kullanıcı adı veya e-posta adresi zaten kullanımda.", "warning")
        return redirect(url_for("admin.users_apartments"))

    insert_returning_id(
        """
        INSERT INTO users (first_name, last_name, username, email, password_hash, phone, role, apartment_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            first_name,
            last_name,
            username,
            email,
            generate_password_hash(password),
            phone,
            role,
            apartment_id,
        ),
    )

    if apartment_id is not None:
        execute("UPDATE apartments SET is_occupied = 1 WHERE id = ?", (apartment_id,))

    flash(f"{first_name} {last_name} kullanıcısı başarıyla oluşturuldu.", "success")
    return redirect(url_for("admin.users_apartments"))


@bp.route("/kullanicilar/<int:user_id>/durum", methods=["POST"])
@roles_required(ROLE_ADMIN)
def toggle_user_active(user_id):
    if user_id == g.user.id:
        flash("Kendi yönetici hesabınızı pasife alamazsınız.", "warning")
        return redirect(url_for("admin.users_apartments"))

    user = query_one("SELECT id, is_active FROM users WHERE id = ?", (user_id,))
    if user is None:
        flash("Kullanıcı bulunamadı.", "danger")
        return redirect(url_for("admin.users_apartments"))

    new_state = not bool(user.is_active)
    execute("UPDATE users SET is_active = ? WHERE id = ?", (new_state, user_id))
    flash("Kullanıcı hesabı aktifleştirildi." if new_state else "Kullanıcı hesabı pasife alındı.", "info")
    return redirect(url_for("admin.users_apartments"))


@bp.route("/kullanicilar/<int:user_id>/sil", methods=["POST"])
@roles_required(ROLE_ADMIN)
def delete_resident(user_id):
    """Site sakinini güvenli transaction ile siler: plakalarını temizler, geçmiş kayıtları korur, daireyi Boş yapar."""
    if user_id == g.user.id:
        flash("Kendi yönetici hesabınızı silemezsiniz.", "warning")
        return redirect(url_for("admin.users_apartments"))

    user = query_one(
        "SELECT id, first_name, last_name, role, apartment_id FROM users WHERE id = ?",
        (user_id,),
    )
    if user is None:
        flash("Kullanıcı bulunamadı.", "danger")
        return redirect(url_for("admin.users_apartments"))

    if user.role != ROLE_RESIDENT:
        flash("Bu işlem yalnızca Site Sakini hesapları için kullanılabilir.", "warning")
        return redirect(url_for("admin.users_apartments"))

    db = get_db()
    try:
        # 1. Sakine ait tüm plakaları temizle
        execute("DELETE FROM resident_plates WHERE user_id = ?", (user_id,), commit=False)
        # 2. Geçmiş arıza ve ziyaretçi kayıtlarını FK hatası olmadan koru
        execute("UPDATE tickets SET resident_id = NULL WHERE resident_id = ?", (user_id,), commit=False)
        execute("UPDATE visitor_logs SET created_by = NULL WHERE created_by = ?", (user_id,), commit=False)
        # 3. Kullanıcıyı sil
        execute("DELETE FROM users WHERE id = ?", (user_id,), commit=False)
        # 4. Bağlı daireyi kesinlikle silme; başka sakin kalmadıysa 'Boş' durumuna döndür
        if user.apartment_id is not None:
            remaining = query_one(
                "SELECT COUNT(*) AS cnt FROM users WHERE apartment_id = ? AND role = ?",
                (user.apartment_id, ROLE_RESIDENT),
            )
            if remaining is None or remaining.cnt == 0:
                execute(
                    "UPDATE apartments SET is_occupied = 0 WHERE id = ?",
                    (user.apartment_id,),
                    commit=False,
                )
        db.commit()
    except Exception:
        db.rollback()
        flash("Site sakini silinirken beklenmeyen bir hata oluştu; işlem geri alındı.", "danger")
        return redirect(url_for("admin.users_apartments"))

    flash(
        f"{user.first_name} {user.last_name} silindi, araç plakaları temizlendi ve daire durumu güncellendi.",
        "success",
    )
    return redirect(url_for("admin.users_apartments"))
