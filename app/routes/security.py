import sqlite3
from flask import Blueprint, flash, g, jsonify, redirect, render_template, request, session, url_for

from app.auth_utils import roles_required
from app.config import ENTRY_TYPES, ROLE_RESIDENT, ROLE_SECURITY, VISIT_REASONS
from app.db import (
    execute,
    insert_returning_id,
    normalize_plate,
    now_str,
    query_all,
    query_one,
    today_str,
)

bp = Blueprint("security", __name__, url_prefix="/guvenlik")


def _site_id():
    return session.get("site_id") or g.user.site_id


@bp.route("/")
@roles_required(ROLE_SECURITY)
def dashboard():
    sid = _site_id()
    search_q = request.args.get("arama", "").strip()

    apartments = query_all(
        """
        SELECT a.*,
               (SELECT u.first_name || ' ' || u.last_name FROM users u
                WHERE u.apartment_id = a.id AND u.site_id = a.site_id AND u.role = 'Sakin' AND u.is_active = 1
                LIMIT 1) AS resident_name
        FROM apartments a
        WHERE a.site_id = ?
        ORDER BY a.block_name ASC, CAST(a.door_no AS INTEGER) ASC
        """,
        (sid,),
    )

    residents = query_all(
        """
        SELECT u.id, u.first_name, u.last_name, a.block_name, a.door_no
        FROM users u
        LEFT JOIN apartments a ON a.id = u.apartment_id
        WHERE u.site_id = ? AND u.role = ? AND u.is_active = 1
        ORDER BY a.block_name ASC, CAST(COALESCE(a.door_no, '0') AS INTEGER) ASC, u.first_name ASC
        """,
        (sid, ROLE_RESIDENT),
    )

    resident_plates = query_all(
        """
        SELECT rp.*, u.first_name || ' ' || u.last_name AS resident_name,
               a.block_name, a.door_no
        FROM resident_plates rp
        JOIN users u ON u.id = rp.user_id
        LEFT JOIN apartments a ON a.id = u.apartment_id
        WHERE rp.site_id = ?
        ORDER BY rp.created_at DESC, rp.plate_number ASC
        """,
        (sid,),
    )

    expected_guests = query_all(
        """
        SELECT v.*, a.block_name, a.door_no,
               u.first_name || ' ' || u.last_name AS announced_by,
               rp.id AS resident_plate_id
        FROM visitor_logs v
        JOIN apartments a ON a.id = v.apartment_id
        LEFT JOIN users u ON u.id = v.created_by
        LEFT JOIN resident_plates rp
               ON rp.site_id = v.site_id
              AND rp.plate_number = REPLACE(UPPER(COALESCE(v.plate_number, '')), ' ', '')
        WHERE v.site_id = ? AND v.status = 'Bekleniyor' AND v.is_pre_announced = 1
        ORDER BY v.created_at DESC
        """,
        (sid,),
    )

    active_where = "v.site_id = ? AND v.status = 'İçeride'"
    active_params = [sid]
    if search_q:
        like_term = f"%{search_q}%"
        like_plate = f"%{normalize_plate(search_q)}%"
        active_where += """
            AND (
                LOWER(v.visitor_name) LIKE LOWER(?)
                OR LOWER(COALESCE(v.plate_number, '')) LIKE LOWER(?)
                OR REPLACE(UPPER(COALESCE(v.plate_number, '')), ' ', '') LIKE ?
                OR LOWER(a.block_name || ' ' || a.door_no) LIKE LOWER(?)
            )
        """
        active_params.extend([like_term, like_term, like_plate, like_term])

    active_inside = query_all(
        f"""
        SELECT v.*, a.block_name, a.door_no,
               rp.id AS resident_plate_id
        FROM visitor_logs v
        JOIN apartments a ON a.id = v.apartment_id
        LEFT JOIN resident_plates rp
               ON rp.site_id = v.site_id
              AND rp.plate_number = REPLACE(UPPER(COALESCE(v.plate_number, '')), ' ', '')
        WHERE {active_where}
        ORDER BY v.entry_time DESC
        """,
        tuple(active_params),
    )

    recent_exits = query_all(
        """
        SELECT v.*, a.block_name, a.door_no,
               rp.id AS resident_plate_id
        FROM visitor_logs v
        JOIN apartments a ON a.id = v.apartment_id
        LEFT JOIN resident_plates rp
               ON rp.site_id = v.site_id
              AND rp.plate_number = REPLACE(UPPER(COALESCE(v.plate_number, '')), ' ', '')
        WHERE v.site_id = ? AND v.status = 'Çıkış Yaptı'
          AND SUBSTR(COALESCE(v.exit_time, v.created_at), 1, 10) = ?
        ORDER BY v.exit_time DESC
        LIMIT 15
        """,
        (sid, today_str()),
    )

    counts = query_one(
        """
        SELECT
            COUNT(CASE WHEN status = 'İçeride' THEN 1 END) AS inside_total,
            COUNT(CASE WHEN status = 'İçeride' AND entry_type = 'Araç' THEN 1 END) AS vehicles_inside,
            COUNT(CASE WHEN status = 'Bekleniyor' AND is_pre_announced = 1 THEN 1 END) AS expected_total
        FROM visitor_logs
        WHERE site_id = ?
        """,
        (sid,),
    )

    return render_template(
        "security/dashboard.html",
        apartments=apartments,
        residents=residents,
        resident_plates=resident_plates,
        expected_guests=expected_guests,
        active_inside=active_inside,
        recent_exits=recent_exits,
        counts=counts,
        search_q=search_q,
    )


@bp.route("/plaka-sorgula")
@roles_required(ROLE_SECURITY)
def lookup_plate():
    """Girilen plakayı temizleyerek yalnızca mevcut sitede kayıtlı sakin aracı olup olmadığını döndürür."""
    sid = _site_id()
    raw_plate = request.args.get("plaka", "")
    plate = normalize_plate(raw_plate)
    if len(plate) < 4:
        return jsonify({"found": False, "plate_number": plate})

    match = query_one(
        """
        SELECT rp.plate_number, rp.vehicle_note,
               u.first_name || ' ' || u.last_name AS resident_name,
               u.apartment_id, a.block_name, a.door_no
        FROM resident_plates rp
        JOIN users u ON u.id = rp.user_id
        LEFT JOIN apartments a ON a.id = u.apartment_id
        WHERE rp.site_id = ? AND rp.plate_number = ? AND u.is_active = 1
        """,
        (sid, plate),
    )
    if match is None:
        return jsonify({"found": False, "plate_number": plate})

    apt_label = f"{match.block_name} · Daire {match.door_no}" if match.block_name else ""
    return jsonify(
        {
            "found": True,
            "plate_number": match.plate_number,
            "resident_name": match.resident_name,
            "apartment_id": match.apartment_id,
            "apartment_label": apt_label,
            "vehicle_note": match.vehicle_note or "",
        }
    )


def _tr_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


@bp.route("/sakin-sorgula")
@roles_required(ROLE_SECURITY)
def lookup_resident():
    """Yaya girişinde yazılan ad-soyada göre yalnızca mevcut sitedeki sakinleri doğrular."""
    sid = _site_id()
    raw_q = request.args.get("ad", "").strip()
    if len(raw_q) < 3:
        return jsonify({"matches": []})

    q_norm = _tr_lower(raw_q)
    rows = query_all(
        """
        SELECT u.first_name || ' ' || u.last_name AS resident_name,
               a.block_name, a.door_no
        FROM users u
        LEFT JOIN apartments a ON a.id = u.apartment_id
        WHERE u.site_id = ? AND u.role = ? AND u.is_active = 1
        ORDER BY u.first_name ASC, u.last_name ASC
        """,
        (sid, ROLE_RESIDENT),
    )

    matches = []
    for r in rows:
        if q_norm in _tr_lower(r.resident_name):
            apt_label = f"{r.block_name} · Daire {r.door_no}" if r.block_name else "Daire atanmamış"
            matches.append({"resident_name": r.resident_name, "apartment_label": apt_label})
            if len(matches) >= 3:
                break

    return jsonify({"matches": matches})


@bp.route("/plakalar/ekle", methods=["POST"])
@roles_required(ROLE_SECURITY)
def add_resident_plate():
    sid = _site_id()
    user_id_raw = request.form.get("user_id", "").strip()
    plate_raw = request.form.get("plate_number", "").strip()
    vehicle_note = request.form.get("vehicle_note", "").strip() or None

    plate = normalize_plate(plate_raw)

    if not user_id_raw.isdigit() or not plate:
        flash("Site sakini seçimi ve plaka numarası zorunludur.", "danger")
        return redirect(url_for("security.dashboard"))

    if len(plate) < 5 or len(plate) > 20:
        flash("Lütfen geçerli uzunlukta bir araç plakası girin.", "danger")
        return redirect(url_for("security.dashboard"))

    resident = query_one(
        "SELECT id, first_name, last_name FROM users WHERE id = ? AND site_id = ? AND role = ? AND is_active = 1",
        (int(user_id_raw), sid, ROLE_RESIDENT),
    )
    if resident is None:
        flash("Seçilen site sakini bu sitede bulunamadı.", "danger")
        return redirect(url_for("security.dashboard"))

    existing = query_one(
        """
        SELECT rp.plate_number, u.first_name || ' ' || u.last_name AS owner_name
        FROM resident_plates rp
        JOIN users u ON u.id = rp.user_id
        WHERE rp.site_id = ? AND rp.plate_number = ?
        """,
        (sid, plate),
    )
    if existing is not None:
        flash(
            f"Bu plaka ({plate}) sistemde zaten {existing.owner_name} adına kayıtlı. Mükerrer plaka eklenemez.",
            "warning",
        )
        return redirect(url_for("security.dashboard"))

    try:
        insert_returning_id(
            """
            INSERT INTO resident_plates (site_id, user_id, plate_number, vehicle_note, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (sid, resident.id, plate, vehicle_note, g.user.id, now_str()),
        )
    except Exception as exc:
        if isinstance(exc, sqlite3.IntegrityError) or "unique" in str(exc).lower():
            flash(f"Bu plaka ({plate}) sistemde zaten kayıtlı.", "warning")
            return redirect(url_for("security.dashboard"))
        raise

    flash(
        f"{plate} plakası {resident.first_name} {resident.last_name} üzerine başarıyla tanımlandı.",
        "success",
    )
    return redirect(url_for("security.dashboard"))


@bp.route("/plakalar/<int:plate_id>/sil", methods=["POST"])
@roles_required(ROLE_SECURITY)
def delete_resident_plate(plate_id):
    sid = _site_id()
    row = query_one(
        "SELECT id, plate_number FROM resident_plates WHERE id = ? AND site_id = ?",
        (plate_id, sid),
    )
    if row is None:
        flash("Silinecek plaka kaydı bulunamadı.", "warning")
        return redirect(url_for("security.dashboard"))

    execute("DELETE FROM resident_plates WHERE id = ? AND site_id = ?", (plate_id, sid))
    flash(f"{row.plate_number} plaka kaydı kaldırıldı.", "info")
    return redirect(url_for("security.dashboard"))


@bp.route("/giris", methods=["POST"])
@roles_required(ROLE_SECURITY)
def create_entry():
    sid = _site_id()
    entry_type = request.form.get("entry_type", "Yaya").strip()
    visitor_name = request.form.get("visitor_name", "").strip()
    plate_number = normalize_plate(request.form.get("plate_number", "")) or None
    apartment_id_raw = request.form.get("apartment_id", "").strip()
    visit_reason = request.form.get("visit_reason", "Misafir").strip()

    if entry_type not in ENTRY_TYPES:
        entry_type = "Yaya"
    if visit_reason not in VISIT_REASONS:
        visit_reason = "Misafir"

    if entry_type == "Araç" and not plate_number:
        flash("Araç girişi için lütfen plaka numarasını girin.", "danger")
        return redirect(url_for("security.dashboard"))

    is_resident_entry = False
    if entry_type == "Araç" and plate_number:
        matched = query_one(
            """
            SELECT u.first_name || ' ' || u.last_name AS resident_name, u.apartment_id
            FROM resident_plates rp
            JOIN users u ON u.id = rp.user_id
            WHERE rp.site_id = ? AND rp.plate_number = ? AND u.is_active = 1
            """,
            (sid, plate_number),
        )
        if matched is not None and matched.apartment_id:
            is_resident_entry = True
            visitor_name = matched.resident_name
            apartment_id_raw = str(matched.apartment_id)
            visit_reason = "Site Sakini"

    if not visitor_name or not apartment_id_raw.isdigit():
        flash("Ziyaretçi adı ve gidilecek daire seçimi zorunludur.", "danger")
        return redirect(url_for("security.dashboard"))

    apt = query_one("SELECT id FROM apartments WHERE id = ? AND site_id = ?", (int(apartment_id_raw), sid))
    if apt is None:
        flash("Seçilen daire bu siteye ait değil.", "danger")
        return redirect(url_for("security.dashboard"))

    insert_returning_id(
        """
        INSERT INTO visitor_logs (
            site_id, entry_type, visitor_name, plate_number, apartment_id, visit_reason,
            entry_time, exit_time, status, is_pre_announced, created_by, created_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, NULL, 'İçeride', 0, ?, ?)
        """,
        (
            sid,
            entry_type,
            visitor_name,
            plate_number if entry_type == "Araç" else None,
            apt.id,
            visit_reason,
            now_str(),
            g.user.id,
            now_str(),
        ),
    )

    if is_resident_entry:
        flash(f"Kayıtlı sakin aracı ({plate_number} — {visitor_name}) için giriş kaydedildi.", "success")
    else:
        flash(f"{visitor_name} için giriş kaydı oluşturuldu.", "success")
    return redirect(url_for("security.dashboard"))


@bp.route("/on-bildirim/<int:log_id>/iceri-al", methods=["POST"])
@roles_required(ROLE_SECURITY)
def checkin_preannounced(log_id):
    sid = _site_id()
    log = query_one(
        "SELECT * FROM visitor_logs WHERE id = ? AND site_id = ? AND status = 'Bekleniyor'",
        (log_id, sid),
    )
    if log is None:
        flash("Beklenen misafir kaydı bulunamadı veya zaten giriş yapmış.", "warning")
        return redirect(url_for("security.dashboard"))

    plate_override = normalize_plate(request.form.get("plate_number", ""))
    final_plate = plate_override or (normalize_plate(log.plate_number) if log.plate_number else None)

    execute(
        """
        UPDATE visitor_logs
        SET status = 'İçeride', entry_time = ?, plate_number = ?
        WHERE id = ? AND site_id = ?
        """,
        (now_str(), final_plate, log_id, sid),
    )
    flash(f"Ön bildirimli misafir ({log.visitor_name}) içeri alındı.", "success")
    return redirect(url_for("security.dashboard"))


@bp.route("/cikis/<int:log_id>", methods=["POST"])
@roles_required(ROLE_SECURITY)
def mark_exit(log_id):
    sid = _site_id()
    log = query_one(
        "SELECT id, visitor_name FROM visitor_logs WHERE id = ? AND site_id = ? AND status = 'İçeride'",
        (log_id, sid),
    )
    if log is None:
        flash("Aktif giriş kaydı bulunamadı.", "warning")
        return redirect(url_for("security.dashboard"))

    execute(
        "UPDATE visitor_logs SET status = 'Çıkış Yaptı', exit_time = ? WHERE id = ? AND site_id = ?",
        (now_str(), log_id, sid),
    )
    flash(f"{log.visitor_name} için çıkış saati kaydedildi.", "info")
    return redirect(url_for("security.dashboard"))
