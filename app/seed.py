from datetime import date, datetime, timedelta
from werkzeug.security import generate_password_hash
from app.config import ROLE_ADMIN, ROLE_RESIDENT, ROLE_SECURITY, ROLE_STAFF
from app.db import insert_returning_id, query_one


def seed_if_empty():
    """Veritabanı boşsa gerçek bir site (A & B Blok 5'er kat) örnek verilerini otomatik oluşturur."""
    existing_user = query_one("SELECT id FROM users LIMIT 1")
    if existing_user is not None:
        return

    today = date.today()
    now = datetime.now()

    def dt_offset(hours=0, minutes=0, days=0):
        return (now + timedelta(days=days, hours=hours, minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S")

    def d_offset(days=0):
        return (today + timedelta(days=days)).strftime("%Y-%m-%d")

    # Rol bazlı şifre özetlerini bir kez üret (hızlı ilk kurulum ve testler için)
    pw_admin = generate_password_hash("Admin123!")
    pw_sakin = generate_password_hash("Sakin123!")
    pw_guvenlik = generate_password_hash("Guvenlik123!")
    pw_gorevli = generate_password_hash("Gorevli123!")

    # 1. Daireler: A Blok (5 Kat x 2 Daire = 10) + B Blok (5 Kat x 2 Daire = 10) -> Toplam 20 Daire
    vacant_doors = {("A Blok", "4"), ("A Blok", "10"), ("B Blok", "6"), ("B Blok", "10")}
    apt_ids = {}
    for block in ("A Blok", "B Blok"):
        door_counter = 1
        for floor in range(1, 6):
            for _ in range(2):
                door = str(door_counter)
                occupied = (block, door) not in vacant_doors
                aid = insert_returning_id(
                    """
                    INSERT INTO apartments (block_name, floor, door_no, is_occupied)
                    VALUES (?, ?, ?, ?)
                    """,
                    (block, floor, door, occupied),
                )
                apt_ids[f"{block}-{door}"] = aid
                door_counter += 1

    def create_user(first_name, last_name, username, email, pw_hash, phone, role, apt_key=None):
        return insert_returning_id(
            """
            INSERT INTO users (first_name, last_name, username, email, password_hash, phone, role, apartment_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                first_name,
                last_name,
                username,
                email,
                pw_hash,
                phone,
                role,
                apt_ids[apt_key] if apt_key else None,
            ),
        )

    # 2. Kullanıcılar
    # 2 Yönetici (Admin)
    admin1_id = create_user("Ahmet", "Yılmaz", "admin", "admin@siteyonetim.com", pw_admin, "0532 100 00 01", ROLE_ADMIN)
    admin2_id = create_user("Selim", "Karahan", "admin2", "selim.karahan@siteyonetim.com", pw_admin, "0532 100 00 02", ROLE_ADMIN)

    # 2 Güvenlik Görevlisi (Guvenlik)
    guvenlik1_id = create_user("Murat", "Arslan", "guvenlik", "guvenlik@siteyonetim.com", pw_guvenlik, "0536 500 00 10", ROLE_SECURITY)
    guvenlik2_id = create_user("Serkan", "Yıldırım", "guvenlik2", "serkan.yildirim@siteyonetim.com", pw_guvenlik, "0536 500 00 11", ROLE_SECURITY)

    # 5 Apartman Görevlisi (Gorevli)
    gorevli1_id = create_user("Hasan", "Öztürk", "gorevli", "gorevli@siteyonetim.com", pw_gorevli, "0537 600 00 20", ROLE_STAFF)
    gorevli2_id = create_user("Kemal", "Şahin", "gorevli2", "kemal.sahin@siteyonetim.com", pw_gorevli, "0537 600 00 21", ROLE_STAFF)
    gorevli3_id = create_user("Yusuf", "Çetin", "gorevli3", "yusuf.cetin@siteyonetim.com", pw_gorevli, "0537 600 00 22", ROLE_STAFF)
    gorevli4_id = create_user("İbrahim", "Koç", "gorevli4", "ibrahim.koc@siteyonetim.com", pw_gorevli, "0537 600 00 23", ROLE_STAFF)
    gorevli5_id = create_user("Mustafa", "Aydın", "gorevli5", "mustafa.aydin@siteyonetim.com", pw_gorevli, "0537 600 00 24", ROLE_STAFF)

    # 16 Site Sakini (A Blok 8 dolu daire + B Blok 8 dolu daire)
    residents_spec = [
        ("Ayşe", "Demir", "sakin1", "ayse.demir@siteyonetim.com", "0533 201 11 22", "A Blok-1"),
        ("Mehmet", "Kaya", "sakin2", "mehmet.kaya@siteyonetim.com", "0534 302 22 33", "A Blok-2"),
        ("Zeynep", "Çelik", "sakin3", "zeynep.celik@siteyonetim.com", "0535 403 33 44", "B Blok-1"),
        ("Can", "Yücel", "sakin4", "can.yucel@siteyonetim.com", "0532 214 03 03", "A Blok-3"),
        ("Elif", "Aktaş", "sakin5", "elif.aktas@siteyonetim.com", "0533 215 05 05", "A Blok-5"),
        ("Burak", "Erdoğan", "sakin6", "burak.erdogan@siteyonetim.com", "0534 216 06 06", "A Blok-6"),
        ("Derya", "Korkmaz", "sakin7", "derya.korkmaz@siteyonetim.com", "0535 217 07 07", "A Blok-7"),
        ("Oğuz", "Polat", "sakin8", "oguz.polat@siteyonetim.com", "0536 218 08 08", "A Blok-8"),
        ("Selma", "Güneş", "sakin9", "selma.gunes@siteyonetim.com", "0537 219 09 09", "A Blok-9"),
        ("Hakan", "Özdemir", "sakin10", "hakan.ozdemir@siteyonetim.com", "0532 312 02 02", "B Blok-2"),
        ("Merve", "Taş", "sakin11", "merve.tas@siteyonetim.com", "0533 313 03 03", "B Blok-3"),
        ("Emrah", "Yalçın", "sakin12", "emrah.yalcin@siteyonetim.com", "0534 314 04 04", "B Blok-4"),
        ("Seda", "Bulut", "sakin13", "seda.bulut@siteyonetim.com", "0535 315 05 05", "B Blok-5"),
        ("Kaan", "Doğan", "sakin14", "kaan.dogan@siteyonetim.com", "0536 317 07 07", "B Blok-7"),
        ("Pınar", "Uçar", "sakin15", "pinar.ucar@siteyonetim.com", "0537 318 08 08", "B Blok-8"),
        ("Tolga", "Şimşek", "sakin16", "tolga.simsek@siteyonetim.com", "0538 319 09 09", "B Blok-9"),
    ]
    res_ids = {}
    for fname, lname, uname, email, phone, apt_key in residents_spec:
        res_ids[uname] = create_user(fname, lname, uname, email, pw_sakin, phone, ROLE_RESIDENT, apt_key)

    # 3. Sakin Araç Plakaları (3NF 1:N — birden fazla araçlı sakinler dahil; sakin2 araçsız bırakılır)
    resident_plates_rows = [
        (res_ids["sakin1"], "34AYSE01", "Beyaz Toyota Corolla", guvenlik1_id),
        (res_ids["sakin1"], "34DMR02", "Gri Volkswagen Golf", guvenlik1_id),
        (res_ids["sakin3"], "06ZYN34", "Lacivert Honda Civic", guvenlik1_id),
        (res_ids["sakin4"], "34CNY403", "Siyah Renault Megane", guvenlik1_id),
        (res_ids["sakin5"], "34ELF505", "Kırmızı Hyundai i20", guvenlik2_id),
        (res_ids["sakin6"], "34BRK606", "Gümüş Skoda Octavia", guvenlik1_id),
        (res_ids["sakin6"], "34ERD607", "Beyaz Fiat Egea", guvenlik2_id),
        (res_ids["sakin7"], "34DRY707", "Füme Peugeot 3008", guvenlik1_id),
        (res_ids["sakin8"], "34OGZ808", "Lacivert BMW 320i", guvenlik2_id),
        (res_ids["sakin9"], "34SLM909", "Beyaz Opel Corsa", guvenlik1_id),
        (res_ids["sakin10"], "34HKN202", "Siyah Volvo XC40", guvenlik1_id),
        (res_ids["sakin10"], "34OZD203", "Gri Ford Focus", guvenlik2_id),
        (res_ids["sakin11"], "34MRV303", "Mavi Kia Sportage", guvenlik1_id),
        (res_ids["sakin12"], "34EMR404", "Beyaz Nissan Qashqai", guvenlik2_id),
        (res_ids["sakin13"], "34SDA505", "Bej Citroen C4", guvenlik1_id),
        (res_ids["sakin14"], "34KAN707", "Antrasit Audi A3", guvenlik2_id),
        (res_ids["sakin15"], "34PNR808", "Beyaz Seat Leon", guvenlik1_id),
        (res_ids["sakin16"], "34TLG909", "Siyah Mercedes C200", guvenlik2_id),
    ]
    for row in resident_plates_rows:
        insert_returning_id(
            """
            INSERT INTO resident_plates (user_id, plate_number, vehicle_note, created_by)
            VALUES (?, ?, ?, ?)
            """,
            row,
        )

    # 4. Aidat Kayıtları (Son 2-3 dönem gerçekçi tahsilat / gecikme / bekleyen dağılımı)
    cur_month = today.strftime("%Y-%m")
    prev_month_date = today.replace(day=1) - timedelta(days=1)
    prev_month = prev_month_date.strftime("%Y-%m")
    prev2_month = (prev_month_date.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")

    dues_rows = [
        # A Blok-1 (sakin1): 1 ödendi, 1 gecikmede, 1 bekliyor
        (apt_ids["A Blok-1"], prev2_month, 1850.00, d_offset(-45), "Ödendi", dt_offset(days=-48)),
        (apt_ids["A Blok-1"], prev_month, 1850.00, d_offset(-12), "Gecikmede", None),
        (apt_ids["A Blok-1"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        # A Blok-2 (sakin2): düzenli ödeyen
        (apt_ids["A Blok-2"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-15)),
        (apt_ids["A Blok-2"], cur_month, 2100.00, d_offset(12), "Ödendi", dt_offset(days=-2)),
        # Diğer dolu A Blok daireleri
        (apt_ids["A Blok-3"], prev_month, 1850.00, d_offset(-12), "Gecikmede", None),
        (apt_ids["A Blok-3"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        (apt_ids["A Blok-5"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-13)),
        (apt_ids["A Blok-5"], cur_month, 2100.00, d_offset(12), "Ödendi", dt_offset(days=-1)),
        (apt_ids["A Blok-6"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-14)),
        (apt_ids["A Blok-6"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        (apt_ids["A Blok-7"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-11)),
        (apt_ids["A Blok-7"], cur_month, 2100.00, d_offset(12), "Ödendi", dt_offset(days=-3)),
        (apt_ids["A Blok-8"], prev_month, 1850.00, d_offset(-12), "Gecikmede", None),
        (apt_ids["A Blok-8"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        (apt_ids["A Blok-9"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-16)),
        (apt_ids["A Blok-9"], cur_month, 2100.00, d_offset(12), "Ödendi", dt_offset(days=-2)),
        # B Blok dolu daireleri
        (apt_ids["B Blok-1"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-14)),
        (apt_ids["B Blok-1"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        (apt_ids["B Blok-2"], prev_month, 1850.00, d_offset(-12), "Gecikmede", None),
        (apt_ids["B Blok-2"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        (apt_ids["B Blok-3"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-15)),
        (apt_ids["B Blok-3"], cur_month, 2100.00, d_offset(12), "Ödendi", dt_offset(days=-4)),
        (apt_ids["B Blok-4"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-12)),
        (apt_ids["B Blok-4"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        (apt_ids["B Blok-5"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-17)),
        (apt_ids["B Blok-5"], cur_month, 2100.00, d_offset(12), "Ödendi", dt_offset(days=-1)),
        (apt_ids["B Blok-7"], prev_month, 1850.00, d_offset(-12), "Gecikmede", None),
        (apt_ids["B Blok-7"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
        (apt_ids["B Blok-8"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-13)),
        (apt_ids["B Blok-8"], cur_month, 2100.00, d_offset(12), "Ödendi", dt_offset(days=-2)),
        (apt_ids["B Blok-9"], prev_month, 1850.00, d_offset(-12), "Ödendi", dt_offset(days=-14)),
        (apt_ids["B Blok-9"], cur_month, 2100.00, d_offset(12), "Bekliyor", None),
    ]
    for row in dues_rows:
        insert_returning_id(
            """
            INSERT INTO dues (apartment_id, period, amount, due_date, status, paid_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            row,
        )

    # 5. Duyurular
    announcements_rows = [
        (
            "Asansör Periyodik Bakım Çalışması",
            "A Blok ve B Blok asansörlerinde yarın saat 10:00 - 13:00 arasında yıllık güvenlik ve halat bakımı yapılacaktır. Bakım süresince merdivenleri kullanmanızı rica ederiz.",
            "Acil",
            dt_offset(hours=-3),
            True,
            admin1_id,
        ),
        (
            "Yeni Dönem Aidat Ödemeleri Hakkında",
            "Bu ayın aidat ödemeleri için son tarih ayın 20'sidir. Ödemelerinizi site yönetimi IBAN hesabına daire ve blok bilgisini açıklama kısmına yazarak gerçekleştirebilirsiniz.",
            "Normal",
            dt_offset(days=-2),
            True,
            admin2_id,
        ),
        (
            "Otopark Çizgi Yenileme ve Zemin Yıkama",
            "Hafta sonu kapalı otopark zemin yıkama ve park çizgisi boyama işlemi yapılacaktır. Araçlarınızı cumartesi sabah 09:00'a kadar açık otoparka almanız önemle rica olunur.",
            "Normal",
            dt_offset(days=-5),
            True,
            admin1_id,
        ),
        (
            "Geçmiş Dönem Bahçe İlaçlama Duyurusu",
            "Site bahçe ve yeşil alan ilaçlaması başarıyla tamamlanmıştır.",
            "Normal",
            dt_offset(days=-20),
            False,
            admin2_id,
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

    # 6. Arıza / Talep Kayıtları (Genişletilmiş kategoriler, 'Diğer' olmadan)
    tickets_rows = [
        (
            res_ids["sakin1"],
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
            res_ids["sakin1"],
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
            res_ids["sakin2"],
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
            res_ids["sakin3"],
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
            res_ids["sakin1"],
            apt_ids["A Blok-1"],
            "Ortak Alan/Yapı",
            "Posta kutusu kilidi gevşemiş",
            "A Blok 1 numaralı posta kutusunun kilidi tam tutmuyor, yenilenmesi gerekiyor.",
            None,
            "Çözüldü",
            gorevli2_id,
            "Yeni kilit göbeği takıldı ve yedek anahtar daire sakinine teslim edildi.",
            dt_offset(days=-6),
            dt_offset(days=-5),
        ),
        (
            res_ids["sakin6"],
            apt_ids["A Blok-6"],
            "Doğalgaz/Isıtma",
            "Merkezi ısıtma peteği hava yapma sorunu",
            "Salon radyatörünün üst kısmı ısınmıyor, merkezi hat basıncı kontrol edilmeli.",
            None,
            "İşlemde",
            gorevli3_id,
            None,
            dt_offset(hours=-8),
            None,
        ),
        (
            res_ids["sakin10"],
            apt_ids["B Blok-2"],
            "İnternet/İnterkom",
            "Daire içi görüntülü diyafon ekranı karardı",
            "Kapı zili çalıyor ancak diyafon ekranına görüntü gelmiyor.",
            None,
            "Yeni",
            gorevli2_id,
            None,
            dt_offset(hours=-3),
            None,
        ),
        (
            res_ids["sakin14"],
            apt_ids["B Blok-7"],
            "Otopark/Kapı",
            "Kapalı otopark bariyer sensörü geç açılıyor",
            "Akşam saatlerinde araç yaklaşırken otopark bariyeri ikinci denemede açılıyor.",
            None,
            "Yeni",
            None,
            None,
            dt_offset(hours=-5),
            None,
        ),
        (
            res_ids["sakin9"],
            apt_ids["A Blok-9"],
            "Bahçe/Peyzaj",
            "Arka bahçe sulama fıskiyesi kırılmış",
            "Çocuk parkının yanındaki çim sulama başlığı kırıldığı için yürüyüş yoluna su taşıyor.",
            None,
            "Çözüldü",
            gorevli5_id,
            "Kırık fıskiye başlığı yenisiyle değiştirildi ve sulama zamanlayıcısı ayarlandı.",
            dt_offset(days=-2),
            dt_offset(days=-1),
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

    # 7. Misafir ve Araç Kayıtları (İçeride, Beklenen Ön Bildirimli ve Çıkış Yaptı)
    visitor_rows = [
        # Şu an içeride olanlar
        (
            "Araç",
            "Emre Karaca",
            "34KRC452",
            apt_ids["A Blok-1"],
            "Misafir",
            dt_offset(hours=-2, minutes=-15),
            None,
            "İçeride",
            False,
            guvenlik1_id,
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
            guvenlik1_id,
        ),
        (
            "Araç",
            "Teknik Kombi Servisi",
            "06SRV819",
            apt_ids["A Blok-6"],
            "Servis",
            dt_offset(hours=-1, minutes=-5),
            None,
            "İçeride",
            True,
            guvenlik1_id,
        ),
        (
            "Araç",
            "Hakan Özdemir",
            "34HKN202",
            apt_ids["B Blok-2"],
            "Site Sakini",
            dt_offset(minutes=-40),
            None,
            "İçeride",
            False,
            guvenlik2_id,
        ),
        # Site sakinlerinin önceden bildirdiği (Beklenen Misafirler)
        (
            "Araç",
            "Selin Aksoy",
            "34SLN209",
            apt_ids["A Blok-1"],
            "Misafir",
            None,
            None,
            "Bekleniyor",
            True,
            res_ids["sakin1"],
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
            res_ids["sakin3"],
        ),
        # Çıkış yapmış geçmiş kayıtlar
        (
            "Araç",
            "Caner Aydın",
            "34CNR118",
            apt_ids["A Blok-3"],
            "Misafir",
            dt_offset(hours=-7),
            dt_offset(hours=-4, minutes=-30),
            "Çıkış Yaptı",
            False,
            guvenlik1_id,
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
            guvenlik2_id,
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
