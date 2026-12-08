from datetime import date, datetime, timedelta
from werkzeug.security import generate_password_hash
from app.config import ROLE_ADMIN, ROLE_RESIDENT, ROLE_SECURITY, ROLE_STAFF
from app.db import insert_returning_id, query_one


def seed_if_empty():
    """Veritabanı boşsa test için her rolden örnek verileri otomatik oluşturur."""
    existing_user = query_one("SELECT id FROM users LIMIT 1")
    if existing_user is not None:
        return

    today = date.today()
    now = datetime.now()

    def dt_offset(hours=0, minutes=0, days=0):
        return (now + timedelta(days=days, hours=hours, minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")

    def d_offset(days=0):
        return (today + timedelta(days=days)).strftime("%Y-%m-%d")

    # 1. Daireler (A Blok & B Blok)
    apartments_data = [
        ("A Blok", 1, "1", True),
        ("A Blok", 1, "2", True),
        ("A Blok", 2, "3", True),
        ("A Blok", 2, "4", False),
        ("A Blok", 3, "5", True),
        ("B Blok", 1, "1", True),
        ("B Blok", 2, "2", True),
        ("B Blok", 3, "3", False),
    ]
    apt_ids = {}
    for block, floor, door, occupied in apartments_data:
        aid = insert_returning_id(
            """
            INSERT INTO apartments (block_name, floor, door_no, is_occupied)
            VALUES (?, ?, ?, ?)
            """,
            (block, floor, door, occupied),
        )
        apt_ids[f"{block}-{door}"] = aid

    # 2. Kullanıcılar (Tüm Roller)
    admin_id = insert_returning_id(
        """
        INSERT INTO users (first_name, last_name, username, email, password_hash, phone, role, apartment_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Ahmet",
            "Yılmaz",
            "admin",
            "admin@siteyonetim.com",
            generate_password_hash("Admin123!"),
            "0532 100 00 01",
            ROLE_ADMIN,
            None,
        ),
    )

    sakin1_id = insert_returning_id(
        """
        INSERT INTO users (first_name, last_name, username, email, password_hash, phone, role, apartment_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Ayşe",
            "Demir",
            "sakin1",
            "ayse.demir@siteyonetim.com",
            generate_password_hash("Sakin123!"),
            "0533 201 11 22",
            ROLE_RESIDENT,
            apt_ids["A Blok-1"],
        ),
    )

    sakin2_id = insert_returning_id(
        """
        INSERT INTO users (first_name, last_name, username, email, password_hash, phone, role, apartment_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Mehmet",
            "Kaya",
            "sakin2",
            "mehmet.kaya@siteyonetim.com",
            generate_password_hash("Sakin123!"),
            "0534 302 22 33",
            ROLE_RESIDENT,
            apt_ids["A Blok-2"],
        ),
    )

    sakin3_id = insert_returning_id(
        """
        INSERT INTO users (first_name, last_name, username, email, password_hash, phone, role, apartment_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Zeynep",
            "Çelik",
            "sakin3",
            "zeynep.celik@siteyonetim.com",
            generate_password_hash("Sakin123!"),
            "0535 403 33 44",
            ROLE_RESIDENT,
            apt_ids["B Blok-1"],
        ),
    )

    guvenlik_id = insert_returning_id(
        """
        INSERT INTO users (first_name, last_name, username, email, password_hash, phone, role, apartment_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Murat",
            "Arslan",
            "guvenlik",
            "guvenlik@siteyonetim.com",
            generate_password_hash("Guvenlik123!"),
            "0536 500 00 10",
            ROLE_SECURITY,
            None,
        ),
    )

    gorevli1_id = insert_returning_id(
        """
        INSERT INTO users (first_name, last_name, username, email, password_hash, phone, role, apartment_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Hasan",
            "Öztürk",
            "gorevli",
            "gorevli@siteyonetim.com",
            generate_password_hash("Gorevli123!"),
            "0537 600 00 20",
            ROLE_STAFF,
            None,
        ),
    )

    gorevli2_id = insert_returning_id(
        """
        INSERT INTO users (first_name, last_name, username, email, password_hash, phone, role, apartment_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Kemal",
            "Şahin",
            "gorevli2",
            "kemal.sahin@siteyonetim.com",
            generate_password_hash("Gorevli123!"),
            "0538 600 00 21",
            ROLE_STAFF,
            None,
        ),
    )

    # 3. Aidat Kayıtları
    cur_month = today.strftime("%Y-%m")
    prev_month_date = (today.replace(day=1) - timedelta(days=1))
    prev_month = prev_month_date.strftime("%Y-%m")
    prev2_month = (prev_month_date.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")

    dues_rows = [
        # A Blok Daire 1 (Ayşe Demir - sakin1): 1 ödenmiş, 1 gecikmede, 1 bekliyor
        (apt_ids["A Blok-1"], prev2_month, 1850.00, d_offset(-45), "Ödendi", dt_offset(days=-48)),
        (apt_ids["A Blok-1"], prev_month, 1850.00, d_offset(-12), "Gecikmede", None),
        (apt_ids["A Blok-1"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        # A Blok Daire 2 (Mehmet Kaya - sakin2)
        (apt_ids["A Blok-2"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-15)),
        (apt_ids["A Blok-2"], cur_month, 2100.00, d_offset(12), "Ödendi", dt_offset(days=-2)),
        # A Blok Daire 3
        (apt_ids["A Blok-3"], prev_month, 1850.00, d_offset(-12), "Gecikmede", None),
        (apt_ids["A Blok-3"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        # A Blok Daire 5
        (apt_ids["A Blok-5"], cur_month, 2100.00, d_offset(12), "Ödendi", dt_offset(days=-1)),
        # B Blok Daire 1 (Zeynep Çelik - sakin3)
        (apt_ids["B Blok-1"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-14)),
        (apt_ids["B Blok-1"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        # B Blok Daire 2
        (apt_ids["B Blok-2"], prev_month, 1850.00, d_offset(-12), "Gecikmede", None),
        (apt_ids["B Blok-2"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
    ]
    for row in dues_rows:
        insert_returning_id(
            """
            INSERT INTO dues (apartment_id, period, amount, due_date, status, paid_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            row,
        )

    # 4. Duyurular
    announcements_rows = [
        (
            "Asansör Periyodik Bakım Çalışması",
            "A Blok ve B Blok asansörlerinde yarın saat 10:00 - 13:00 arasında yıllık güvenlik ve halat bakımı yapılacaktır. Bakım süresince merdivenleri kullanmanızı rica ederiz.",
            "Acil",
            dt_offset(hours=-3),
            True,
            admin_id,
        ),
        (
            "Yeni Dönem Aidat Ödemeleri Hakkında",
            "Bu ayın aidat ödemeleri için son tarih ayın 20'sidir. Ödemelerinizi site yönetimi IBAN hesabına daire ve blok bilgisini açıklama kısmına yazarak gerçekleştirebilirsiniz.",
            "Önemli",
            dt_offset(days=-2),
            True,
            admin_id,
        ),
        (
            "Otopark Çizgi Yenileme ve Temizlik",
            "Hafta sonu kapalı otopark zemin yıkama ve park çizgisi boyama işlemi yapılacaktır. Araçlarınızı cumartesi sabah 09:00'a kadar açık otoparka almanız önemle rica olunur.",
            "Normal",
            dt_offset(days=-5),
            True,
            admin_id,
        ),
        (
            "Geçmiş Dönem Bahçe İlaçlama Duyurusu",
            "Site bahçe ve yeşil alan ilaçlaması başarıyla tamamlanmıştır.",
            "Normal",
            dt_offset(days=-20),
            False,
            admin_id,
        ),
    ]
    for row in announcements_rows:
        insert_returning_id(
            """
            INSERT INTO announcements (title, content, priority, published_at, is_active, created_by)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            row,
        )

    # 5. Arıza / Talep Kayıtları
    tickets_rows = [
        (
            sakin1_id,
            apt_ids["A Blok-1"],
            "Su/Tesisat",
            "Mutfak lavabo altı su sızıntısı",
            "Mutfak dolabının altındaki sıcak su vanasından damlama şeklinde sızıntı var. Acil kontrol edilmesi gerekiyor.",
            None,
            "Yeni",
            gorevli1_id,
            None,
            dt_offset(hours=-4),
            None,
        ),
        (
            sakin1_id,
            apt_ids["A Blok-1"],
            "Elektrik",
            "1. kat koridor sensörlü lamba arızası",
            "Dairemizin önündeki koridor sensörü akşamları algılamıyor ve ışık yanmıyor.",
            None,
            "İşlemde",
            gorevli1_id,
            None,
            dt_offset(days=-1, hours=-2),
            None,
        ),
        (
            sakin2_id,
            apt_ids["A Blok-2"],
            "Asansör",
            "A Blok asansör kapısı kapanırken ses yapıyor",
            "Asansör 2. katta durduğunda dış kapı sürtünme sesi çıkarıyor.",
            None,
            "Yeni",
            None,
            None,
            dt_offset(hours=-6),
            None,
        ),
        (
            sakin3_id,
            apt_ids["B Blok-1"],
            "Temizlik",
            "B Blok giriş camları temizliği",
            "Yağmur sonrası B Blok ana giriş kapısı camları oldukça kirlendi.",
            None,
            "Çözüldü",
            gorevli1_id,
            "B Blok giriş camları ve merdiven korkulukları detaylı şekilde temizlendi.",
            dt_offset(hours=-9),
            dt_offset(hours=-1),
        ),
        (
            sakin1_id,
            apt_ids["A Blok-1"],
            "Diğer",
            "Posta kutusu kilidi gevşemiş",
            "A Blok 1 numaralı posta kutusunun kilidi tam tutmuyor, yenilenmesi gerekiyor.",
            None,
            "Çözüldü",
            gorevli2_id,
            "Yeni kilit göbeği takıldı ve yedek anahtar daire sakinine teslim edildi.",
            dt_offset(days=-6),
            dt_offset(days=-5),
        ),
    ]
    for row in tickets_rows:
        insert_returning_id(
            """
            INSERT INTO tickets (
                resident_id, apartment_id, category, title, description,
                photo_path, status, assigned_staff_id, resolution_note, created_at, closed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            row,
        )

    # 6. Misafir ve Araç Kayıtları (İçeride, Çıkış Yaptı ve Ön Bildirimli Beklenenler)
    visitor_rows = [
        # Şu an içeride olanlar
        (
            "Araç",
            "Emre Karaca",
            "34 KRC 452",
            apt_ids["A Blok-1"],
            "Misafir",
            dt_offset(hours=-2, minutes=-15),
            None,
            "İçeride",
            False,
            guvenlik_id,
        ),
        (
            "Yaya",
            "Burak Yıldız",
            None,
            apt_ids["B Blok-1"],
            "Kurye",
            dt_offset(minutes=-25),
            None,
            "İçeride",
            False,
            guvenlik_id,
        ),
        (
            "Araç",
            "Teknik Kombi Servisi",
            "06 SRV 819",
            apt_ids["A Blok-2"],
            "Servis",
            dt_offset(hours=-1, minutes=-5),
            None,
            "İçeride",
            True,
            guvenlik_id,
        ),
        # Site sakinlerinin önceden bildirdiği (Beklenen Misafirler)
        (
            "Araç",
            "Selin Aksoy",
            "34 SLN 209",
            apt_ids["A Blok-1"],
            "Misafir",
            None,
            None,
            "Bekleniyor",
            True,
            sakin1_id,
        ),
        (
            "Yaya",
            "Kargo - Yurtiçi Teslimat",
            None,
            apt_ids["B Blok-1"],
            "Kurye",
            None,
            None,
            "Bekleniyor",
            True,
            sakin3_id,
        ),
        # Çıkış yapmış geçmiş kayıtlar
        (
            "Araç",
            "Caner Aydın",
            "34 CNR 118",
            apt_ids["A Blok-3"],
            "Misafir",
            dt_offset(hours=-7),
            dt_offset(hours=-4, minutes=-30),
            "Çıkış Yaptı",
            False,
            guvenlik_id,
        ),
        (
            "Yaya",
            "Elektrik Dağıtım Personeli",
            None,
            apt_ids["A Blok-5"],
            "Servis",
            dt_offset(days=-1, hours=-3),
            dt_offset(days=-1, hours=-2),
            "Çıkış Yaptı",
            False,
            guvenlik_id,
        ),
    ]
    for row in visitor_rows:
        insert_returning_id(
            """
            INSERT INTO visitor_logs (
                entry_type, visitor_name, plate_number, apartment_id, visit_reason,
                entry_time, exit_time, status, is_pre_announced, created_by
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            row,
        )
