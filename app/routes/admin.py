import calendar
from datetime import date
import re
from flask import Blueprint, flash, g, redirect, render_template, request, send_file, session, url_for
from werkzeug.security import generate_password_hash

from app.auth_utils import needs_site_setup, roles_required
from app.config import (
    ROLE_ADMIN,
    ROLE_RESIDENT,
    ROLE_SECURITY,
    ROLE_STAFF,
)
from app.db import (
    execute,
    get_db,
    insert_returning_id,
    normalize_plate,
    now_str,
    query_all,
    query_one,
    sync_overdue_dues,
    today_str,
)

bp = Blueprint("admin", __name__, url_prefix="/admin")


def _site_id():
    return session.get("site_id") or g.user.site_id


# ---------------------------------------------------------------------------
# İLK KURULUM SİHİRBAZI (ONBOARDING)
# ---------------------------------------------------------------------------
@bp.route("/kurulum", methods=["GET", "POST"])
@roles_required(ROLE_ADMIN)
def setup():
    if not needs_site_setup(g.user):
        return redirect(url_for("admin.dashboard"))

    if request.method == "POST":
        site_name = request.form.get("site_name", "").strip()
        block_names = request.form.getlist("block_names[]")
        door_counts = request.form.getlist("door_counts[]")

        if not site_name:
            flash("Lütfen site adını girin.", "danger")
            return render_template("admin/setup.html", site_name=site_name)

        blocks_spec = []
        seen_blocks = set()
        for raw_block, raw_count in zip(block_names, door_counts):
            bname = raw_block.strip()
            if not bname:
                continue
            key = bname.lower()
            if key in seen_blocks:
                flash(f"'{bname}' bloku birden fazla kez girildi. Lütfen benzersiz blok adları kullanın.", "warning")
                return render_template("admin/setup.html", site_name=site_name)
            try:
                cnt = int(raw_count.strip())
                if cnt < 1 or cnt > 200:
                    raise ValueError
            except ValueError:
                flash(f"'{bname}' için geçerli bir daire sayısı (1-200) girin.", "danger")
                return render_template("admin/setup.html", site_name=site_name)
            seen_blocks.add(key)
            blocks_spec.append((bname, cnt))

        if not blocks_spec:
            flash("En az bir blok ve daire sayısı tanımlamalısınız.", "danger")
            return render_template("admin/setup.html", site_name=site_name)

        db = get_db()
        try:
            if g.user.site_id is None:
                new_site_id = insert_returning_id(
                    "INSERT INTO sites (name, is_setup_completed) VALUES (?, ?)",
                    (site_name, True),
                    commit=False,
                )
                execute(
                    "UPDATE users SET site_id = ? WHERE id = ?",
                    (new_site_id, g.user.id),
                    commit=False,
                )
            else:
                new_site_id = g.user.site_id
                execute(
                    "UPDATE sites SET name = ?, is_setup_completed = ? WHERE id = ?",
                    (site_name, True, new_site_id),
                    commit=False,
                )

            total_apartments = 0
            for bname, cnt in blocks_spec:
                for door_idx in range(1, cnt + 1):
                    floor_no = ((door_idx - 1) // 2) + 1
                    insert_returning_id(
                        """
                        INSERT INTO apartments (site_id, block_name, floor, door_no, is_occupied)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (new_site_id, bname, floor_no, str(door_idx), False),
                        commit=False,
                    )
                    total_apartments += 1

            db.commit()
        except Exception:
            db.rollback()
            flash("Site kurulumu sırasında beklenmeyen bir hata oluştu; lütfen tekrar deneyin.", "danger")
            return render_template("admin/setup.html", site_name=site_name)

        session["site_id"] = new_site_id
        flash(
            f"'{site_name}' kurulumu tamamlandı! {len(blocks_spec)} blokta toplam {total_apartments} boş daire oluşturuldu.",
            "success",
        )
        return redirect(url_for("admin.dashboard"))

    return render_template("admin/setup.html")


# ---------------------------------------------------------------------------
# KONTROL PANELİ (DASHBOARD)
# ---------------------------------------------------------------------------
@bp.route("/")
@roles_required(ROLE_ADMIN)
def dashboard():
    sid = _site_id()
    sync_overdue_dues(sid)

    status_rows = query_all(
        """
        SELECT status, COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS total
        FROM dues
        WHERE site_id = ?
        GROUP BY status
        """,
        (sid,),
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
        WHERE site_id = ?
        """,
        (sid,),
    )

    active_announcements = query_one(
        "SELECT COUNT(*) AS cnt FROM announcements WHERE site_id = ? AND is_active = 1",
        (sid,),
    )

    inside_visitors = query_one(
        """
        SELECT
            COUNT(*) AS total_inside,
            COUNT(CASE WHEN entry_type = 'Araç' THEN 1 END) AS vehicles_inside,
            COUNT(CASE WHEN entry_type = 'Yaya' THEN 1 END) AS pedestrians_inside
        FROM visitor_logs
        WHERE site_id = ? AND status = 'İçeride'
        """,
        (sid,),
    )

    # Ziyaretçi gizliliği: Ad-Soyad bilgisi yöneticiye gönderilmez
    recent_visitors = query_all(
        """
        SELECT v.id, v.entry_type, v.plate_number, v.visit_reason, v.entry_time,
               a.block_name, a.door_no
        FROM visitor_logs v
        JOIN apartments a ON a.id = v.apartment_id
        WHERE v.site_id = ? AND v.status = 'İçeride'
        ORDER BY v.entry_time DESC
        LIMIT 6
        """,
        (sid,),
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
def _fetch_dues(site_id, status_filter="", period_filter="", apt_filter=""):
    where_clauses = ["d.site_id = ?"]
    params = [site_id]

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
                WHERE u.apartment_id = a.id AND u.site_id = d.site_id AND u.role = 'Sakin' AND u.is_active = 1
                LIMIT 1) AS resident_name
        FROM dues d
        JOIN apartments a ON a.id = d.apartment_id
        WHERE {where_sql}
        ORDER BY d.period DESC, a.block_name ASC, CAST(a.door_no AS INTEGER) ASC, d.id DESC
        """,
        tuple(params),
    )


def _dues_totals(site_id, status_filter="", period_filter="", apt_filter=""):
    where_clauses = ["site_id = ?"]
    params = [site_id]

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
    sid = _site_id()
    sync_overdue_dues(sid)

    status_filter = request.args.get("durum", "").strip()
    period_filter = request.args.get("donem", "").strip()
    apt_filter = request.args.get("daire_id", "").strip()

    dues_list = _fetch_dues(sid, status_filter, period_filter, apt_filter)

    apartments = query_all(
        "SELECT * FROM apartments WHERE site_id = ? ORDER BY block_name ASC, CAST(door_no AS INTEGER) ASC",
        (sid,),
    )
    periods = query_all(
        "SELECT DISTINCT period FROM dues WHERE site_id = ? ORDER BY period DESC",
        (sid,),
    )
    totals = _dues_totals(sid)
    due_plans = query_all(
        """
        SELECT dp.*,
               (SELECT COUNT(*) FROM dues d
                WHERE d.due_plan_id = dp.id AND d.site_id = dp.site_id
                  AND d.status != 'Ödendi' AND d.due_date >= ?) AS future_unpaid_count
        FROM due_plans dp
        WHERE dp.site_id = ?
        ORDER BY dp.year DESC
        """,
        (today_str(), sid),
    )

    return render_template(
        "admin/dues.html",
        dues_list=dues_list,
        due_plans=due_plans,
        apartments=apartments,
        periods=periods,
        totals=totals,
        status_filter=status_filter,
        period_filter=period_filter,
        apt_filter=apt_filter,
        default_year=date.today().year,
        default_due_date=date.today().strftime("%Y-%m-20"),
    )


@bp.route("/aidatlar/yillik-plan", methods=["POST"])
@roles_required(ROLE_ADMIN)
def create_annual_plan():
    """Seçilen yıl için 12 aylık otomatik aidat tahakkuku oluşturur (UNIQUE(site_id, year))."""
    sid = _site_id()
    year_raw = request.form.get("year", "").strip()
    amount_raw = request.form.get("monthly_amount", "").replace(",", ".").strip()
    due_day_raw = request.form.get("due_day", "20").strip()
    scope = request.form.get("scope", "all").strip()

    current_year = date.today().year
    max_allowed_year = current_year + 1
    try:
        year = int(year_raw)
        if year < current_year or year > max_allowed_year:
            raise ValueError
    except ValueError:
        flash(
            f"Yıllık aidat planı yalnızca içinde bulunulan yıl ({current_year}) veya bir sonraki yıl ({max_allowed_year}) için oluşturulabilir.",
            "danger",
        )
        return redirect(url_for("admin.dues"))

    try:
        monthly_amount = round(float(amount_raw), 2)
        if monthly_amount <= 0:
            raise ValueError
    except ValueError:
        flash("Lütfen geçerli bir aylık aidat tutarı girin.", "danger")
        return redirect(url_for("admin.dues"))

    try:
        due_day = int(due_day_raw)
        if due_day < 1 or due_day > 31:
            raise ValueError
    except ValueError:
        flash("Son ödeme günü 1 ile 31 arasında olmalıdır.", "danger")
        return redirect(url_for("admin.dues"))

    existing_plan = query_one(
        "SELECT id FROM due_plans WHERE site_id = ? AND year = ?",
        (sid, year),
    )
    if existing_plan is not None:
        flash(
            f"{year} yılı için zaten aktif bir yıllık aidat planı mevcut. Tutar değişikliği için 'Ara Zam' alanını kullanın.",
            "warning",
        )
        return redirect(url_for("admin.dues"))

    if scope == "all_occupied":
        target_apts = query_all("SELECT id FROM apartments WHERE site_id = ? AND is_occupied = 1", (sid,))
    else:
        target_apts = query_all("SELECT id FROM apartments WHERE site_id = ?", (sid,))

    if not target_apts:
        flash("Aidat planı oluşturulacak hedef daire bulunamadı.", "warning")
        return redirect(url_for("admin.dues"))

    today_iso = today_str()
    db = get_db()
    created_count = 0
    skipped_count = 0
    try:
        plan_id = insert_returning_id(
            """
            INSERT INTO due_plans (site_id, year, monthly_amount, due_day)
            VALUES (?, ?, ?, ?)
            """,
            (sid, year, monthly_amount, due_day),
            commit=False,
        )
        for month in range(1, 13):
            last_day = calendar.monthrange(year, month)[1]
            safe_day = min(due_day, last_day)
            due_date = f"{year}-{month:02d}-{safe_day:02d}"
            period = f"{year}-{month:02d}"
            status = "Gecikmede" if due_date < today_iso else "Bekliyor"

            for apt in target_apts:
                dup = query_one(
                    """
                    SELECT id FROM dues
                    WHERE site_id = ? AND apartment_id = ? AND period = ? AND COALESCE(is_one_time, 0) = 0
                    """,
                    (sid, apt.id, period),
                )
                if dup is not None:
                    skipped_count += 1
                    continue
                insert_returning_id(
                    """
                    INSERT INTO dues (
                        site_id, apartment_id, due_plan_id, period, amount, due_date, status, is_one_time
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (sid, apt.id, plan_id, period, monthly_amount, due_date, status),
                    commit=False,
                )
                created_count += 1
        db.commit()
    except Exception:
        db.rollback()
        flash("Yıllık aidat planı oluşturulurken bir hata oluştu; işlem geri alındı.", "danger")
        return redirect(url_for("admin.dues"))

    msg = f"{year} yılı yıllık aidat planı oluşturuldu! {len(target_apts)} daire için toplam {created_count} aylık tahakkuk kaydedildi."
    if skipped_count > 0:
        msg += f" ({skipped_count} mevcut dönem kaydı korundu.)"
    flash(msg, "success")
    return redirect(url_for("admin.dues"))


@bp.route("/aidatlar/yillik-plan/<int:plan_id>/ara-zam", methods=["POST"])
@roles_required(ROLE_ADMIN)
def update_annual_plan_raise(plan_id):
    """Ara zam: yalnızca ödenmemiş gelecek ayların tutarını günceller; geçmiş ve ödenmiş aylara dokunmaz."""
    sid = _site_id()
    plan = query_one("SELECT * FROM due_plans WHERE id = ? AND site_id = ?", (plan_id, sid))
    if plan is None:
        flash("Yıllık aidat planı bulunamadı.", "danger")
        return redirect(url_for("admin.dues"))

    amount_raw = request.form.get("new_amount", "").replace(",", ".").strip()
    try:
        new_amount = round(float(amount_raw), 2)
        if new_amount <= 0:
            raise ValueError
    except ValueError:
        flash("Lütfen geçerli bir yeni aidat tutarı girin.", "danger")
        return redirect(url_for("admin.dues"))

    today_iso = today_str()
    db = get_db()
    try:
        execute(
            "UPDATE due_plans SET monthly_amount = ? WHERE id = ? AND site_id = ?",
            (new_amount, plan_id, sid),
            commit=False,
        )
        updated_rows = execute(
            """
            UPDATE dues
            SET amount = ?
            WHERE site_id = ?
              AND due_plan_id = ?
              AND COALESCE(is_one_time, 0) = 0
              AND status != 'Ödendi'
              AND due_date >= ?
            """,
            (new_amount, sid, plan_id, today_iso),
            commit=False,
        )
        db.commit()
    except Exception:
        db.rollback()
        flash("Ara zam uygulanırken hata oluştu.", "danger")
        return redirect(url_for("admin.dues"))

    flash(
        f"{plan.year} yılı planı güncellendi: {updated_rows} adet ödenmemiş gelecek dönem kaydına yeni tutar yansıtıldı (geçmiş ve ödenmiş aylar korundu).",
        "success",
    )
    return redirect(url_for("admin.dues"))


@bp.route("/aidatlar/ek-aidat", methods=["POST"])
@roles_required(ROLE_ADMIN)
def add_one_time_due():
    """Tek seferlik ek aidat / demirbaş masrafı tanımlar."""
    sid = _site_id()
    description = request.form.get("description", "").strip()
    amount_raw = request.form.get("amount", "").replace(",", ".").strip()
    due_date = request.form.get("due_date", "").strip()
    scope = request.form.get("scope", "all").strip()
    apartment_id = request.form.get("apartment_id", "").strip()

    if not description or not amount_raw or not due_date:
        flash("Ek aidat açıklaması, tutar ve son ödeme tarihi zorunludur.", "danger")
        return redirect(url_for("admin.dues"))

    try:
        amount = round(float(amount_raw), 2)
        if amount <= 0:
            raise ValueError
    except ValueError:
        flash("Lütfen geçerli bir ek aidat tutarı girin.", "danger")
        return redirect(url_for("admin.dues"))

    current_year = date.today().year
    max_allowed_year = current_year + 1
    if len(due_date) < 4 or not due_date[:4].isdigit() or not (current_year <= int(due_date[:4]) <= max_allowed_year):
        flash(
            f"Ek aidat son ödeme yılı yalnızca {current_year} veya {max_allowed_year} olabilir.",
            "danger",
        )
        return redirect(url_for("admin.dues"))

    year_prefix = due_date[:4]
    first_word = re.sub(r"[^0-9A-Za-zÇĞİÖŞÜçğıöşü]+", "", description.split()[0])[:16] or "Masraf"
    period_label = f"{year_prefix}-Ek-{first_word}"
    initial_status = "Gecikmede" if due_date < today_str() else "Bekliyor"

    if scope == "single":
        if not apartment_id.isdigit():
            flash("Tek daire seçimi için lütfen bir daire seçin.", "danger")
            return redirect(url_for("admin.dues"))
        apt = query_one("SELECT id FROM apartments WHERE id = ? AND site_id = ?", (int(apartment_id), sid))
        if apt is None:
            flash("Seçilen daire bu siteye ait değil.", "danger")
            return redirect(url_for("admin.dues"))
        target_apts = [apt]
    elif scope == "all_occupied":
        target_apts = query_all("SELECT id FROM apartments WHERE site_id = ? AND is_occupied = 1", (sid,))
    else:
        target_apts = query_all("SELECT id FROM apartments WHERE site_id = ?", (sid,))

    if not target_apts:
        flash("Ek aidat yansıtılacak hedef daire bulunamadı.", "warning")
        return redirect(url_for("admin.dues"))

    db = get_db()
    try:
        for apt in target_apts:
            insert_returning_id(
                """
                INSERT INTO dues (
                    site_id, apartment_id, due_plan_id, period, amount, due_date, status, is_one_time, description
                )
                VALUES (?, ?, NULL, ?, ?, ?, ?, 1, ?)
                """,
                (sid, apt.id, period_label, amount, due_date, initial_status, description),
                commit=False,
            )
        db.commit()
    except Exception:
        db.rollback()
        flash("Tek seferlik ek aidat kaydedilirken hata oluştu.", "danger")
        return redirect(url_for("admin.dues"))

    flash(f"'{description}' tek seferlik ek aidatı {len(target_apts)} daireye yansıtıldı.", "success")
    return redirect(url_for("admin.dues"))


@bp.route("/aidatlar/pdf")
@roles_required(ROLE_ADMIN)
def dues_pdf():
    """Aktif filtrelere göre mevcut sitenin aidat ve finans kayıtlarını Türkçe karakter destekli PDF olarak indirir."""
    from app import format_date_tr, format_dt_tr, format_period_tr
    from app.pdf_export import build_dues_pdf

    sid = _site_id()
    sync_overdue_dues(sid)

    status_filter = request.args.get("durum", "").strip()
    period_filter = request.args.get("donem", "").strip()
    apt_filter = request.args.get("daire_id", "").strip()

    filter_parts = []
    if status_filter in ("Ödendi", "Bekliyor", "Gecikmede"):
        filter_parts.append(f"Durum: {status_filter}")
    if period_filter:
        filter_parts.append(f"Dönem: {format_period_tr(period_filter)}")
    if apt_filter.isdigit():
        apt = query_one(
            "SELECT block_name, door_no FROM apartments WHERE id = ? AND site_id = ?",
            (int(apt_filter), sid),
        )
        if apt:
            filter_parts.append(f"Daire: {apt.block_name} Daire {apt.door_no}")

    filter_summary = " · ".join(filter_parts) if filter_parts else "Tümü (Filtresiz)"

    pdf_buffer = build_dues_pdf(
        _fetch_dues(sid, status_filter, period_filter, apt_filter),
        _dues_totals(sid, status_filter, period_filter, apt_filter),
        period_formatter=format_period_tr,
        date_formatter=format_date_tr,
        datetime_formatter=format_dt_tr,
        filter_summary=filter_summary,
    )
    filename = f"aidat_finans_raporu_{date.today().strftime('%Y%m%d')}.pdf"
    return send_file(pdf_buffer, mimetype="application/pdf", as_attachment=True, download_name=filename)


@bp.route("/aidatlar/<int:due_id>/odendi", methods=["POST"])
@roles_required(ROLE_ADMIN)
def mark_due_paid(due_id):
    sid = _site_id()
    due = query_one("SELECT id, status FROM dues WHERE id = ? AND site_id = ?", (due_id, sid))
    if due is None:
        flash("Aidat kaydı bulunamadı.", "danger")
        return redirect(url_for("admin.dues"))

    execute(
        "UPDATE dues SET status = 'Ödendi', paid_at = ? WHERE id = ? AND site_id = ?",
        (now_str(), due_id, sid),
    )
    flash("Aidat ödemesi onaylandı ve 'Ödendi' olarak işaretlendi.", "success")
    return redirect(request.referrer or url_for("admin.dues"))


# ---------------------------------------------------------------------------
# ARIZA VE ŞİKAYET YÖNETİMİ
# ---------------------------------------------------------------------------
@bp.route("/arizalar")
@roles_required(ROLE_ADMIN)
def tickets():
    sid = _site_id()
    status_filter = request.args.get("durum", "").strip()
    category_filter = request.args.get("kategori", "").strip()

    where_clauses = ["t.site_id = ?"]
    params = [sid]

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
        "SELECT id, first_name, last_name, phone FROM users WHERE site_id = ? AND role = ? AND is_active = 1 ORDER BY first_name",
        (sid, ROLE_STAFF),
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
    sid = _site_id()
    staff_id_raw = request.form.get("staff_id", "").strip()
    ticket = query_one(
        "SELECT id, status, assigned_staff_id FROM tickets WHERE id = ? AND site_id = ?",
        (ticket_id, sid),
    )
    if ticket is None:
        flash("Arıza kaydı bulunamadı.", "danger")
        return redirect(url_for("admin.tickets"))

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
        "SELECT id, first_name, last_name FROM users WHERE id = ? AND site_id = ? AND role = ? AND is_active = 1",
        (int(staff_id_raw), sid, ROLE_STAFF),
    )
    if staff is None:
        flash("Seçilen apartman görevlisi bulunamadı.", "danger")
        return redirect(url_for("admin.tickets"))

    updated = execute(
        "UPDATE tickets SET assigned_staff_id = ? WHERE id = ? AND site_id = ? AND assigned_staff_id IS NULL",
        (staff.id, ticket_id, sid),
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
    sid = _site_id()
    items = query_all(
        """
        SELECT an.*, u.first_name || ' ' || u.last_name AS author_name
        FROM announcements an
        LEFT JOIN users u ON u.id = an.created_by
        WHERE an.site_id = ?
        ORDER BY an.is_active DESC, an.published_at DESC
        """,
        (sid,),
    )
    return render_template("admin/announcements.html", announcements_list=items)


@bp.route("/duyurular/ekle", methods=["POST"])
@roles_required(ROLE_ADMIN)
def add_announcement():
    sid = _site_id()
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    priority = "Acil" if request.form.get("is_urgent") == "1" else "Normal"

    if not title or not content:
        flash("Duyuru başlığı ve içeriği boş bırakılamaz.", "danger")
        return redirect(url_for("admin.announcements"))

    insert_returning_id(
        """
        INSERT INTO announcements (site_id, title, content, priority, published_at, is_active, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (sid, title, content, priority, now_str(), True, g.user.id),
    )
    flash("Yeni duyuru başarıyla yayınlandı.", "success")
    return redirect(url_for("admin.announcements"))


@bp.route("/duyurular/<int:ann_id>/duzenle", methods=["POST"])
@roles_required(ROLE_ADMIN)
def edit_announcement(ann_id):
    sid = _site_id()
    title = request.form.get("title", "").strip()
    content = request.form.get("content", "").strip()
    priority = "Acil" if request.form.get("is_urgent") == "1" else "Normal"

    if not title or not content:
        flash("Başlık ve içerik zorunludur.", "danger")
        return redirect(url_for("admin.announcements"))

    execute(
        "UPDATE announcements SET title = ?, content = ?, priority = ? WHERE id = ? AND site_id = ?",
        (title, content, priority, ann_id, sid),
    )
    flash("Duyuru başarıyla güncellendi.", "success")
    return redirect(url_for("admin.announcements"))


@bp.route("/duyurular/<int:ann_id>/durum", methods=["POST"])
@roles_required(ROLE_ADMIN)
def toggle_announcement(ann_id):
    sid = _site_id()
    ann = query_one("SELECT id, is_active FROM announcements WHERE id = ? AND site_id = ?", (ann_id, sid))
    if ann is None:
        flash("Duyuru bulunamadı.", "danger")
        return redirect(url_for("admin.announcements"))

    if ann.is_active:
        execute("UPDATE announcements SET is_active = ? WHERE id = ? AND site_id = ?", (False, ann_id, sid))
        flash("Duyuru yayından kaldırıldı.", "info")
    else:
        execute(
            "UPDATE announcements SET is_active = ?, published_at = ? WHERE id = ? AND site_id = ?",
            (True, now_str(), ann_id, sid),
        )
        flash("Duyuru güncel tarihle tekrar yayına alındı.", "success")
    return redirect(url_for("admin.announcements"))


@bp.route("/duyurular/<int:ann_id>/sil", methods=["POST"])
@roles_required(ROLE_ADMIN)
def delete_announcement(ann_id):
    sid = _site_id()
    execute("DELETE FROM announcements WHERE id = ? AND site_id = ?", (ann_id, sid))
    flash("Duyuru silindi.", "info")
    return redirect(url_for("admin.announcements"))


# ---------------------------------------------------------------------------
# GÜVENLİK VE GİRİŞ-ÇIKIŞ DENETİMİ (SALT OKUNUR LOG)
# ---------------------------------------------------------------------------
@bp.route("/guvenlik-loglari")
@roles_required(ROLE_ADMIN)
def security_logs():
    sid = _site_id()
    search_q = request.args.get("arama", "").strip()
    date_filter = request.args.get("tarih", "").strip()
    apt_filter = request.args.get("daire_id", "").strip()
    status_filter = request.args.get("durum", "").strip()

    where_clauses = ["v.site_id = ?"]
    params = [sid]

    if search_q:
        norm_q = normalize_plate(search_q)
        where_clauses.append("REPLACE(UPPER(COALESCE(v.plate_number, '')), ' ', '') LIKE ?")
        params.append(f"%{norm_q}%")

    if date_filter:
        where_clauses.append("(SUBSTR(COALESCE(v.entry_time, v.created_at), 1, 10) = ?)")
        params.append(date_filter)

    if apt_filter.isdigit():
        where_clauses.append("v.apartment_id = ?")
        params.append(int(apt_filter))

    if status_filter in ("Bekleniyor", "İçeride", "Çıkış Yaptı"):
        where_clauses.append("v.status = ?")
        params.append(status_filter)

    where_sql = " AND ".join(where_clauses)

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
        "SELECT * FROM apartments WHERE site_id = ? ORDER BY block_name ASC, CAST(door_no AS INTEGER) ASC",
        (sid,),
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
    sid = _site_id()
    apartments = query_all(
        """
        SELECT a.*,
               (SELECT COUNT(*) FROM users u WHERE u.apartment_id = a.id AND u.site_id = a.site_id AND u.is_active = 1) AS resident_count
        FROM apartments a
        WHERE a.site_id = ?
        ORDER BY a.block_name ASC, CAST(a.door_no AS INTEGER) ASC
        """,
        (sid,),
    )

    users = query_all(
        """
        SELECT u.*, a.block_name, a.door_no
        FROM users u
        LEFT JOIN apartments a ON a.id = u.apartment_id
        WHERE u.site_id = ?
        ORDER BY
            CASE u.role
                WHEN 'Admin' THEN 1
                WHEN 'Guvenlik' THEN 2
                WHEN 'Gorevli' THEN 3
                ELSE 4
            END,
            u.first_name ASC
        """,
        (sid,),
    )

    vehicles = query_all(
        """
        SELECT u.apartment_id, rp.plate_number
        FROM resident_plates rp
        JOIN users u ON u.id = rp.user_id
        WHERE rp.site_id = ? AND u.apartment_id IS NOT NULL
        ORDER BY rp.plate_number ASC
        """,
        (sid,),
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
    sid = _site_id()
    block_name = request.form.get("block_name", "").strip()
    floor_raw = request.form.get("floor", "").strip()
    door_no = request.form.get("door_no", "").strip()
    is_occupied = request.form.get("is_occupied") == "1"

    if not block_name or not door_no or not floor_raw.lstrip("-").isdigit():
        flash("Blok adı, kat (sayısal) ve daire numarası zorunludur.", "danger")
        return redirect(url_for("admin.users_apartments"))

    existing = query_one(
        "SELECT id FROM apartments WHERE site_id = ? AND LOWER(block_name) = LOWER(?) AND door_no = ?",
        (sid, block_name, door_no),
    )
    if existing:
        flash(f"{block_name} Daire {door_no} bu sitede zaten kayıtlı.", "warning")
        return redirect(url_for("admin.users_apartments"))

    insert_returning_id(
        "INSERT INTO apartments (site_id, block_name, floor, door_no, is_occupied) VALUES (?, ?, ?, ?, ?)",
        (sid, block_name, int(floor_raw), door_no, is_occupied),
    )
    flash(f"{block_name} Daire {door_no} başarıyla eklendi.", "success")
    return redirect(url_for("admin.users_apartments"))


@bp.route("/daireler/<int:apt_id>/durum", methods=["POST"])
@roles_required(ROLE_ADMIN)
def toggle_apartment_occupied(apt_id):
    sid = _site_id()
    apt = query_one("SELECT id, is_occupied FROM apartments WHERE id = ? AND site_id = ?", (apt_id, sid))
    if apt is None:
        flash("Daire bulunamadı.", "danger")
        return redirect(url_for("admin.users_apartments"))

    new_state = not bool(apt.is_occupied)
    execute("UPDATE apartments SET is_occupied = ? WHERE id = ? AND site_id = ?", (new_state, apt_id, sid))
    flash("Daire durumu güncellendi.", "info")
    return redirect(url_for("admin.users_apartments"))


@bp.route("/kullanicilar/ekle", methods=["POST"])
@roles_required(ROLE_ADMIN)
def add_user():
    sid = _site_id()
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
        apt = query_one("SELECT id FROM apartments WHERE id = ? AND site_id = ?", (int(apartment_id_raw), sid))
        if apt is None:
            flash("Seçilen daire bu siteye ait değil.", "danger")
            return redirect(url_for("admin.users_apartments"))
        apartment_id = apt.id

    duplicate = query_one(
        "SELECT id FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?",
        (username, email),
    )
    if duplicate:
        flash("Bu kullanıcı adı veya e-posta adresi zaten kullanımda.", "warning")
        return redirect(url_for("admin.users_apartments"))

    insert_returning_id(
        """
        INSERT INTO users (site_id, first_name, last_name, username, email, password_hash, phone, role, apartment_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            sid,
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
        execute("UPDATE apartments SET is_occupied = 1 WHERE id = ? AND site_id = ?", (apartment_id, sid))

    flash(f"{first_name} {last_name} kullanıcısı başarıyla oluşturuldu.", "success")
    return redirect(url_for("admin.users_apartments"))


@bp.route("/kullanicilar/<int:user_id>/durum", methods=["POST"])
@roles_required(ROLE_ADMIN)
def toggle_user_active(user_id):
    sid = _site_id()
    if user_id == g.user.id:
        flash("Kendi yönetici hesabınızı pasife alamazsınız.", "warning")
        return redirect(url_for("admin.users_apartments"))

    user = query_one("SELECT id, is_active FROM users WHERE id = ? AND site_id = ?", (user_id, sid))
    if user is None:
        flash("Kullanıcı bulunamadı.", "danger")
        return redirect(url_for("admin.users_apartments"))

    new_state = not bool(user.is_active)
    execute("UPDATE users SET is_active = ? WHERE id = ? AND site_id = ?", (new_state, user_id, sid))
    flash("Kullanıcı hesabı aktifleştirildi." if new_state else "Kullanıcı hesabı pasife alındı.", "info")
    return redirect(url_for("admin.users_apartments"))


@bp.route("/kullanicilar/<int:user_id>/sil", methods=["POST"])
@roles_required(ROLE_ADMIN)
def delete_resident(user_id):
    """Site sakinini güvenli transaction ile siler: plakalarını temizler, geçmiş kayıtları korur, daireyi Boş yapar."""
    sid = _site_id()
    if user_id == g.user.id:
        flash("Kendi yönetici hesabınızı silemezsiniz.", "warning")
        return redirect(url_for("admin.users_apartments"))

    user = query_one(
        "SELECT id, first_name, last_name, role, apartment_id FROM users WHERE id = ? AND site_id = ?",
        (user_id, sid),
    )
    if user is None:
        flash("Kullanıcı bulunamadı.", "danger")
        return redirect(url_for("admin.users_apartments"))

    if user.role != ROLE_RESIDENT:
        flash("Bu işlem yalnızca Site Sakini hesapları için kullanılabilir.", "warning")
        return redirect(url_for("admin.users_apartments"))

    db = get_db()
    try:
        execute("DELETE FROM resident_plates WHERE user_id = ? AND site_id = ?", (user_id, sid), commit=False)
        execute("UPDATE tickets SET resident_id = NULL WHERE resident_id = ? AND site_id = ?", (user_id, sid), commit=False)
        execute("UPDATE visitor_logs SET created_by = NULL WHERE created_by = ? AND site_id = ?", (user_id, sid), commit=False)
        execute("DELETE FROM users WHERE id = ? AND site_id = ?", (user_id, sid), commit=False)
        if user.apartment_id is not None:
            remaining = query_one(
                "SELECT COUNT(*) AS cnt FROM users WHERE apartment_id = ? AND site_id = ? AND role = ?",
                (user.apartment_id, sid, ROLE_RESIDENT),
            )
            if remaining is None or remaining.cnt == 0:
                execute(
                    "UPDATE apartments SET is_occupied = 0 WHERE id = ? AND site_id = ?",
                    (user.apartment_id, sid),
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
