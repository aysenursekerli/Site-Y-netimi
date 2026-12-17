import io
import re
import tempfile
import unittest
from pathlib import Path

from app import create_app


def extract_csrf(html_bytes: bytes) -> str:
    html = html_bytes.decode("utf-8", errors="ignore")
    match = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    assert match, "CSRF token bulunamadı!"
    return match.group(1)


class SiteYonetimTestCase(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmpdir.name)
        self.app = create_app(
            {
                "TESTING": True,
                "SQLITE_PATH": str(tmp_path / "test_site.db"),
                "UPLOAD_FOLDER": str(tmp_path / "uploads"),
                "SECRET_KEY": "test-secret-key",
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmpdir.cleanup()

    def login(self, identifier: str, password: str):
        resp = self.client.get("/login")
        self.assertEqual(resp.status_code, 200)
        token = extract_csrf(resp.data)
        return self.client.post(
            "/login",
            data={"csrf_token": token, "identifier": identifier, "password": password},
            follow_redirects=False,
        )

    def logout(self):
        resp = self.client.get("/")
        if resp.status_code == 302:
            resp = self.client.get(resp.headers["Location"])
        token = extract_csrf(resp.data)
        self.client.post("/logout", data={"csrf_token": token})

    def test_role_redirects_and_rbac(self):
        # Unauthenticated redirects to login
        for path in ("/admin/", "/sakin/", "/guvenlik/", "/gorevli/"):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 302)
            self.assertIn("/login", res.headers["Location"])

        # Admin login & RBAC
        res = self.login("admin", "Admin123!")
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res.headers["Location"].endswith("/admin/"))
        self.assertEqual(self.client.get("/admin/").status_code, 200)
        self.assertEqual(self.client.get("/sakin/").status_code, 403)
        self.assertEqual(self.client.get("/guvenlik/").status_code, 403)
        self.assertEqual(self.client.get("/gorevli/").status_code, 403)
        self.logout()

        # Resident login & RBAC
        res = self.login("sakin1", "Sakin123!")
        self.assertTrue(res.headers["Location"].endswith("/sakin/"))
        self.assertEqual(self.client.get("/sakin/").status_code, 200)
        self.assertEqual(self.client.get("/admin/").status_code, 403)
        self.assertEqual(self.client.get("/guvenlik/").status_code, 403)
        self.assertEqual(self.client.get("/gorevli/").status_code, 403)
        self.logout()

        # Security login & RBAC
        res = self.login("guvenlik", "Guvenlik123!")
        self.assertTrue(res.headers["Location"].endswith("/guvenlik/"))
        self.assertEqual(self.client.get("/guvenlik/").status_code, 200)
        self.assertEqual(self.client.get("/admin/").status_code, 403)
        self.logout()

        # Staff login & RBAC
        res = self.login("gorevli", "Gorevli123!")
        self.assertTrue(res.headers["Location"].endswith("/gorevli/"))
        self.assertEqual(self.client.get("/gorevli/").status_code, 200)
        self.assertEqual(self.client.get("/admin/").status_code, 403)
        self.logout()

    def test_csrf_protection(self):
        self.login("admin", "Admin123!")
        res = self.client.post("/admin/duyurular/ekle", data={"title": "X", "content": "Y"})
        self.assertEqual(res.status_code, 403)

    def test_resident_privacy_and_ticket_photo_isolation(self):
        # sakin1 creates a ticket with photo
        self.login("sakin1", "Sakin123!")
        page = self.client.get("/sakin/arizalarim")
        self.assertEqual(page.status_code, 200)
        # sakin1 must NOT see sakin2's seeded ticket
        self.assertNotIn("A Blok asansör kapısı kapanırken ses yapıyor".encode("utf-8"), page.data)

        token = extract_csrf(page.data)
        fake_png = (io.BytesIO(b"\x89PNG\r\n\x1a\nfake"), "ariza.png")
        res = self.client.post(
            "/sakin/arizalarim/ekle",
            data={
                "csrf_token": token,
                "category": "Elektrik",
                "title": "Salon priz arızası",
                "description": "Salon duvar prizi çalışmıyor.",
                "photo": fake_png,
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("Salon priz arızası".encode("utf-8"), res.data)

        photo_match = re.search(r"/uploads/tickets/(ticket_[a-f0-9]+\.png)", res.data.decode("utf-8"))
        self.assertIsNotNone(photo_match)
        photo_url = photo_match.group(0)
        with self.client.get(photo_url) as photo_resp:
            self.assertEqual(photo_resp.status_code, 200)
        self.logout()

        # sakin2 must be blocked (403) from viewing sakin1's photo & must not see sakin1's ticket
        self.login("sakin2", "Sakin123!")
        self.assertEqual(self.client.get(photo_url).status_code, 403)
        sakin2_tickets = self.client.get("/sakin/arizalarim")
        self.assertNotIn("Salon priz arızası".encode("utf-8"), sakin2_tickets.data)
        self.logout()

    def test_end_to_end_guest_preannounce_to_security_exit(self):
        # Resident pre-announces a vehicle guest
        self.login("sakin1", "Sakin123!")
        page = self.client.get("/sakin/misafir-bildir")
        token = extract_csrf(page.data)
        res = self.client.post(
            "/sakin/misafir-bildir",
            data={
                "csrf_token": token,
                "entry_type": "Araç",
                "visitor_name": "Deniz Yalçın",
                "plate_number": "34 DNY 777",
                "visit_reason": "Misafir",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("34DNY777".encode("utf-8"), res.data)
        self.logout()

        # Security sees guest in expected list, checks in, then marks exit
        self.login("guvenlik", "Guvenlik123!")
        sec_page = self.client.get("/guvenlik/")
        html = sec_page.data.decode("utf-8")
        self.assertIn("Deniz Yalçın", html)
        checkin_match = re.search(r'action="(/guvenlik/on-bildirim/\d+/iceri-al)"', html)
        self.assertIsNotNone(checkin_match)
        token = extract_csrf(sec_page.data)

        # Check-in
        res = self.client.post(
            checkin_match.group(1),
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        html_after = res.data.decode("utf-8")
        self.assertIn("içeri alındı", html_after)

        # Mark exit
        exit_match = re.search(r'action="(/guvenlik/cikis/\d+)"', html_after)
        self.assertIsNotNone(exit_match)
        token = extract_csrf(res.data)
        res_exit = self.client.post(
            exit_match.group(1),
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(res_exit.status_code, 200)
        self.assertIn("çıkış saati kaydedildi", res_exit.data.decode("utf-8"))
        self.logout()

    def test_admin_and_staff_workflows(self):
        # Admin views all management pages and adds bulk dues + announcement + user
        self.login("admin", "Admin123!")
        for url in (
            "/admin/",
            "/admin/aidatlar",
            "/admin/arizalar",
            "/admin/duyurular",
            "/admin/guvenlik-loglari",
            "/admin/kullanicilar-daireler",
        ):
            self.assertEqual(self.client.get(url).status_code, 200, f"Failed: {url}")

        dues_page = self.client.get("/admin/aidatlar")
        self.assertNotIn("Dönemlik / Tekil Borç", dues_page.data.decode("utf-8"))
        token = extract_csrf(dues_page.data)
        res = self.client.post(
            "/admin/aidatlar/ek-aidat",
            data={
                "csrf_token": token,
                "scope": "all_occupied",
                "description": "Kazan Bakımı",
                "amount": "500",
                "due_date": "2027-01-20",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("Kazan Bakımı".encode("utf-8"), res.data)
        self.logout()

        # Staff takes a ticket in-progress and resolves it
        self.login("gorevli", "Gorevli123!")
        staff_page = self.client.get("/gorevli/?sekme=aktif")
        html = staff_page.data.decode("utf-8")
        take_match = re.search(r'action="(/gorevli/gorev/\d+/isleme-al)"', html)
        self.assertIsNotNone(take_match)
        token = extract_csrf(staff_page.data)
        res_take = self.client.post(take_match.group(1), data={"csrf_token": token}, follow_redirects=True)
        self.assertEqual(res_take.status_code, 200)
        self.assertIn("üzerinize alındı", res_take.data.decode("utf-8"))

        resolve_match = re.search(r'action="(/gorevli/gorev/\d+/cozuldu)"', res_take.data.decode("utf-8"))
        self.assertIsNotNone(resolve_match)
        token = extract_csrf(res_take.data)
        res_resolve = self.client.post(
            resolve_match.group(1),
            data={"csrf_token": token, "resolution_note": "Vana contası değiştirildi ve test edildi."},
            follow_redirects=True,
        )
        self.assertEqual(res_resolve.status_code, 200)
        self.assertIn("başarıyla çözüldü", res_resolve.data.decode("utf-8"))
        self.logout()

    # ------------------------------------------------------------------
    # Yönetici paneli revizyonları
    # ------------------------------------------------------------------
    def _db(self, sql, params=()):
        from app.db import query_one

        with self.app.app_context():
            return query_one(sql, params)

    def _admin_csrf(self, url="/admin/"):
        return extract_csrf(self.client.get(url).data)

    def test_admin_dashboard_three_cards_and_pie_chart(self):
        self.login("admin", "Admin123!")
        html = self.client.get("/admin/").data.decode("utf-8")
        self.assertIn('id="duesPieChart"', html)
        self.assertIn("chart.umd.min.js", html)
        self.assertNotIn("Tahsil Edilen / Ödenmeyen Aidat", html)
        self.assertNotIn("Son Arıza ve Talepler", html)
        self.assertEqual(html.count('class="col-12 col-md-4"'), 3)
        # Ziyaretçi adı yönetici ekranında görünmemeli
        self.assertNotIn("Emre Karaca", html)

    def test_dues_pdf_export(self):
        self.login("admin", "Admin123!")
        self.assertIn("/admin/aidatlar/pdf", self.client.get("/admin/aidatlar").data.decode("utf-8"))
        res = self.client.get("/admin/aidatlar/pdf")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.mimetype, "application/pdf")
        self.assertTrue(res.data.startswith(b"%PDF"))
        self.assertIn("attachment", res.headers.get("Content-Disposition", ""))
        # Türkçe karakterler için TTF font gömülmüş olmalı
        self.assertTrue(b"DejaVuSans" in res.data or b"Arial" in res.data)

        # Filtreli görünümde PDF linki aktif filtreleri taşımalı ve PDF filtreli üretilmeli
        filtered_page = self.client.get("/admin/aidatlar?durum=Gecikmede&daire_id=1").data.decode("utf-8")
        self.assertIn("/admin/aidatlar/pdf?", filtered_page)
        self.assertIn("daire_id=1", filtered_page)
        res_filtered = self.client.get("/admin/aidatlar/pdf?durum=Gecikmede&daire_id=1")
        self.assertEqual(res_filtered.status_code, 200)
        self.assertEqual(res_filtered.mimetype, "application/pdf")
        self.assertTrue(res_filtered.data.startswith(b"%PDF"))
        self.assertLess(len(res_filtered.data), len(res.data))

    def test_ticket_assignment_is_one_time_only(self):
        self.login("admin", "Admin123!")
        token = self._admin_csrf("/admin/arizalar")
        staff2 = self._db("SELECT id FROM users WHERE username = 'gorevli2'")
        staff1 = self._db("SELECT id FROM users WHERE username = 'gorevli'")

        # Atanmamış arıza (#3) -> ilk atama başarılı
        res = self.client.post("/admin/arizalar/3/ata", data={"csrf_token": token, "staff_id": staff1.id}, follow_redirects=True)
        self.assertIn("başarıyla", res.data.decode("utf-8"))
        self.assertEqual(self._db("SELECT assigned_staff_id FROM tickets WHERE id = 3").assigned_staff_id, staff1.id)

        # Yeniden atama reddedilmeli
        res = self.client.post("/admin/arizalar/3/ata", data={"csrf_token": token, "staff_id": staff2.id}, follow_redirects=True)
        self.assertIn("yeniden atama yapılamaz", res.data.decode("utf-8"))
        self.assertEqual(self._db("SELECT assigned_staff_id FROM tickets WHERE id = 3").assigned_staff_id, staff1.id)

        # Boş seçim ile atama kaldırılamaz
        self.client.post("/admin/arizalar/3/ata", data={"csrf_token": token, "staff_id": ""})
        self.assertEqual(self._db("SELECT assigned_staff_id FROM tickets WHERE id = 3").assigned_staff_id, staff1.id)

        # Arayüzde atanmış kayıt için form gösterilmemeli
        html = self.client.get("/admin/arizalar").data.decode("utf-8")
        self.assertNotIn('action="/admin/arizalar/3/ata"', html)
        self.assertIn("Atama kilitli", html)

    def test_announcement_urgent_flag_and_republish_date(self):
        self.login("admin", "Admin123!")
        html = self.client.get("/admin/duyurular").data.decode("utf-8")
        self.assertNotIn("Hemen yayına al", html)
        self.assertNotIn('name="priority"', html)
        self.assertIn('name="is_urgent"', html)
        token = extract_csrf(html.encode("utf-8"))

        self.client.post("/admin/duyurular/ekle", data={"csrf_token": token, "title": "Acil Test", "content": "x", "is_urgent": "1"})
        self.client.post("/admin/duyurular/ekle", data={"csrf_token": token, "title": "Normal Test", "content": "y"})
        urgent = self._db("SELECT priority, is_active FROM announcements WHERE title = 'Acil Test'")
        normal = self._db("SELECT priority, is_active FROM announcements WHERE title = 'Normal Test'")
        self.assertEqual((urgent.priority, bool(urgent.is_active)), ("Acil", True))
        self.assertEqual((normal.priority, bool(normal.is_active)), ("Normal", True))

        # Seed'deki pasif duyuru (#4) tekrar yayınlanınca tarihi bugüne güncellenmeli
        from datetime import date

        old = self._db("SELECT published_at FROM announcements WHERE id = 4")
        self.assertNotEqual(str(old.published_at)[:10], date.today().isoformat())
        self.client.post("/admin/duyurular/4/durum", data={"csrf_token": token})
        updated = self._db("SELECT published_at, is_active FROM announcements WHERE id = 4")
        self.assertTrue(bool(updated.is_active))
        self.assertEqual(str(updated.published_at)[:10], date.today().isoformat())

    def test_security_logs_hide_visitor_names(self):
        self.login("admin", "Admin123!")
        html = self.client.get("/admin/guvenlik-loglari").data.decode("utf-8")
        self.assertIn("Ziyaretçi Kategorisi", html)
        for name in ("Emre Karaca", "Burak Yıldız", "Caner Aydın", "Selin Aksoy"):
            self.assertNotIn(name, html)
        self.assertIn("Kargo/Kurye", html)
        # İsimle arama sonuç vermemeli (yalnızca plaka araması)
        html_search = self.client.get("/admin/guvenlik-loglari?arama=Emre").data.decode("utf-8")
        self.assertIn("güvenlik kaydı bulunamadı", html_search)
        html_plate = self.client.get("/admin/guvenlik-loglari?arama=34 KRC").data.decode("utf-8")
        self.assertIn("34KRC452", html_plate)

    def test_resident_vehicle_plates_read_only_on_admin(self):
        self.login("admin", "Admin123!")
        html = self.client.get("/admin/kullanicilar-daireler").data.decode("utf-8")
        # Seed'den gelen sakin1 plakası salt okunur görünmeli, ekleme input'u olmamalı
        self.assertIn("34AYSE01", html)
        self.assertNotIn('name="plate_number"', html)

    def test_security_multiple_plates_normalization_and_unique(self):
        self.login("guvenlik", "Guvenlik123!")
        sec_page = self.client.get("/guvenlik/")
        token = extract_csrf(sec_page.data)
        sakin2 = self._db("SELECT id FROM users WHERE username = 'sakin2'")

        # Boşluklu ve küçük harfli plaka -> büyük harf + boşluksuz kaydedilmeli
        res1 = self.client.post(
            "/guvenlik/plakalar/ekle",
            data={"csrf_token": token, "user_id": sakin2.id, "plate_number": "34 abc 12", "vehicle_note": "Siyah Sedan"},
            follow_redirects=True,
        )
        self.assertEqual(res1.status_code, 200)
        self.assertIn("34ABC12", res1.data.decode("utf-8"))
        saved = self._db("SELECT plate_number, user_id FROM resident_plates WHERE plate_number = '34ABC12'")
        self.assertIsNotNone(saved)
        self.assertEqual(saved.user_id, sakin2.id)

        # Aynı sakine ikinci plaka (1:N çoklu plaka)
        res2 = self.client.post(
            "/guvenlik/plakalar/ekle",
            data={"csrf_token": token, "user_id": sakin2.id, "plate_number": "06 xyz 99"},
            follow_redirects=True,
        )
        self.assertIn("06XYZ99", res2.data.decode("utf-8"))
        cnt = self._db("SELECT COUNT(*) AS c FROM resident_plates WHERE user_id = ?", (sakin2.id,)).c
        self.assertEqual(cnt, 2)

        # Mükerrer plaka engellenmeli
        res_dup = self.client.post(
            "/guvenlik/plakalar/ekle",
            data={"csrf_token": token, "user_id": sakin2.id, "plate_number": "34 aBc 12"},
            follow_redirects=True,
        )
        self.assertIn("zaten", res_dup.data.decode("utf-8"))

    def test_security_plate_auto_recognition_and_badge(self):
        self.login("guvenlik", "Guvenlik123!")
        # Kayıtlı sakin aracı sorgulama (boşluklu + küçük harf ile)
        resp = self.client.get("/guvenlik/plaka-sorgula?plaka=34%20ayse%2001")
        self.assertEqual(resp.status_code, 200)
        payload = resp.get_json()
        self.assertTrue(payload["found"])
        self.assertEqual(payload["plate_number"], "34AYSE01")
        self.assertEqual(payload["resident_name"], "Ayşe Demir")
        self.assertEqual(payload["apartment_id"], 1)

        # Kayıtsız plaka
        resp_miss = self.client.get("/guvenlik/plaka-sorgula?plaka=35ZZZ999")
        self.assertFalse(resp_miss.get_json()["found"])

        # Yaya girişinde sakin isim doğrulama (Türkçe harf duyarsız)
        res_name = self.client.get("/guvenlik/sakin-sorgula?ad=ayşe")
        self.assertEqual(res_name.status_code, 200)
        matches = res_name.get_json()["matches"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["resident_name"], "Ayşe Demir")
        self.assertEqual(self.client.get("/guvenlik/sakin-sorgula?ad=YabancıKişi").get_json()["matches"], [])

        # Giriş kaydı oluşturulduğunda listede 'Kayıtlı Sakin Aracı' rozeti görünmeli
        token = extract_csrf(self.client.get("/guvenlik/").data)
        res_entry = self.client.post(
            "/guvenlik/giris",
            data={
                "csrf_token": token,
                "entry_type": "Araç",
                "plate_number": "34 ayse 01",
                "visitor_name": "",
                "apartment_id": "",
                "visit_reason": "Misafir",
            },
            follow_redirects=True,
        )
        html = res_entry.data.decode("utf-8")
        self.assertEqual(res_entry.status_code, 200)
        self.assertIn("Kayıtlı Sakin Aracı", html)
        self.assertIn("34AYSE01", html)

    def test_resident_registered_vehicles_card(self):
        # sakin1: 2 kayıtlı plaka görmeli
        self.login("sakin1", "Sakin123!")
        html1 = self.client.get("/sakin/").data.decode("utf-8")
        self.assertIn("Kayıtlı Araçlarım", html1)
        self.assertIn("34AYSE01", html1)
        self.assertIn("34DMR02", html1)
        self.logout()

        # sakin2: kayıtlı plakası yok -> boş bilgi mesajı görünmeli
        self.login("sakin2", "Sakin123!")
        html2 = self.client.get("/sakin/").data.decode("utf-8")
        self.assertIn("Kayıtlı Araçlarım", html2)
        self.assertIn("Üzerinize kayıtlı araç plakası bulunmamaktadır.", html2)
        self.logout()

    def test_safe_resident_deletion_transaction(self):
        self.login("admin", "Admin123!")
        sakin1 = self._db("SELECT id, apartment_id FROM users WHERE username = 'sakin1'")
        apt_id = sakin1.apartment_id
        tickets_before = self._db("SELECT COUNT(*) AS c FROM tickets WHERE apartment_id = ?", (apt_id,)).c
        dues_before = self._db("SELECT COUNT(*) AS c FROM dues WHERE apartment_id = ?", (apt_id,)).c

        token = self._admin_csrf("/admin/kullanicilar-daireler")
        res = self.client.post(
            f"/admin/kullanicilar/{sakin1.id}/sil",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("silindi", res.data.decode("utf-8"))

        # 1. Kullanıcı ve plakaları silinmiş olmalı
        self.assertIsNone(self._db("SELECT id FROM users WHERE id = ?", (sakin1.id,)))
        self.assertEqual(self._db("SELECT COUNT(*) AS c FROM resident_plates WHERE user_id = ?", (sakin1.id,)).c, 0)

        # 2. Daire silinmemeli ve 'Boş' (is_occupied=0) durumuna dönmeli
        apt = self._db("SELECT id, is_occupied FROM apartments WHERE id = ?", (apt_id,))
        self.assertIsNotNone(apt)
        self.assertFalse(bool(apt.is_occupied))

        # 3. Geçmiş aidat ve arıza kayıtları FK hatası olmadan korunmalı
        self.assertEqual(self._db("SELECT COUNT(*) AS c FROM dues WHERE apartment_id = ?", (apt_id,)).c, dues_before)
        self.assertEqual(self._db("SELECT COUNT(*) AS c FROM tickets WHERE apartment_id = ?", (apt_id,)).c, tickets_before)
        tickets_html = self.client.get("/admin/arizalar").data.decode("utf-8")
        self.assertIn("Eski Sakin", tickets_html)

    def test_onboarding_wizard_and_multi_tenant_isolation(self):
        # 1. Senaryo B: site_id = NULL olan yeni yönetici giriş yaptığında doğrudan /admin/kurulum'a yönlendirilmeli
        res = self.login("yeni.yonetici@siteyonetim.com", "Admin123!")
        self.assertEqual(res.status_code, 302)
        self.assertTrue(res.headers["Location"].endswith("/admin/kurulum"))

        # Kurulum bitmeden diğer admin sayfalarına erişim engellenip /admin/kurulum'a yönlendirilmeli
        for blocked_url in ("/admin/", "/admin/aidatlar", "/admin/kullanicilar-daireler"):
            r_blk = self.client.get(blocked_url)
            self.assertEqual(r_blk.status_code, 302)
            self.assertTrue(r_blk.headers["Location"].endswith("/admin/kurulum"))

        # 2. Kurulum sihirbazını 2 blok (4 + 3 = 7 daire) ile tamamla
        setup_page = self.client.get("/admin/kurulum")
        self.assertEqual(setup_page.status_code, 200)
        token = extract_csrf(setup_page.data)
        res_setup = self.client.post(
            "/admin/kurulum",
            data={
                "csrf_token": token,
                "site_name": "Çamlık Evleri Sitesi",
                "block_names[]": ["A Blok", "B Blok"],
                "door_counts[]": ["4", "3"],
            },
            follow_redirects=False,
        )
        self.assertEqual(res_setup.status_code, 302)
        self.assertTrue(res_setup.headers["Location"].endswith("/admin/"))

        # Site 2 veritabanında oluşmuş, 7 boş daire açılmış ve yönetici bağlanmış olmalı
        site2 = self._db("SELECT * FROM sites WHERE name = ?", ("Çamlık Evleri Sitesi",))
        self.assertIsNotNone(site2)
        self.assertTrue(bool(site2.is_setup_completed))
        self.assertEqual(self._db("SELECT COUNT(*) AS c FROM apartments WHERE site_id = ?", (site2.id,)).c, 7)

        # 3. Veri izolasyonu: Site 2 yöneticisi Site 1'in (Güneşli Bahçe Sitesi) hiçbir verisini görmemeli
        dash2 = self.client.get("/admin/").data.decode("utf-8")
        self.assertIn("Çamlık Evleri Sitesi", dash2)
        self.assertNotIn("Güneşli Bahçe Sitesi", dash2)

        ua2 = self.client.get("/admin/kullanicilar-daireler").data.decode("utf-8")
        self.assertIn("Kayıtlı Daireler (7)", ua2)
        self.assertNotIn("Ayşe Demir", ua2)
        self.assertNotIn("34AYSE01", ua2)

        # 4. Site 2 yöneticisi kendi boş dairesine sakin ekleyebilmeli
        apt_site2 = self._db("SELECT id FROM apartments WHERE site_id = ? AND block_name = 'A Blok' AND door_no = '1'", (site2.id,))
        token2 = self._admin_csrf("/admin/kullanicilar-daireler")
        res_add = self.client.post(
            "/admin/kullanicilar/ekle",
            data={
                "csrf_token": token2,
                "first_name": "Deniz",
                "last_name": "Akın",
                "username": "camlik_sakin1",
                "email": "deniz.akin@camlik.com",
                "phone": "0532 777 88 99",
                "password": "Sakin123!",
                "role": "Sakin",
                "apartment_id": apt_site2.id,
            },
            follow_redirects=True,
        )
        self.assertEqual(res_add.status_code, 200)
        self.assertIn("Deniz Akın", res_add.data.decode("utf-8"))
        new_res = self._db("SELECT site_id FROM users WHERE username = 'camlik_sakin1'")
        self.assertEqual(new_res.site_id, site2.id)
        self.logout()

        # 5. Site 1 yöneticisi (Güneşli Bahçe Sitesi) kendi verilerini eksiksiz görmeli ve Site 2'yi görmemeli
        self.login("admin", "Admin123!")
        ua1 = self.client.get("/admin/kullanicilar-daireler").data.decode("utf-8")
        self.assertIn("Güneşli Bahçe Sitesi", ua1)
        self.assertIn("Kayıtlı Daireler (20)", ua1)
        self.assertNotIn("Deniz Akın", ua1)
        self.assertNotIn("Çamlık Evleri Sitesi", ua1)

    def test_annual_due_plan_midyear_raise_and_one_time_dues(self):
        self.login("admin", "Admin123!")
        page = self.client.get("/admin/aidatlar")
        html = page.data.decode("utf-8")
        # Dark Mode toggle ve dark-mode.js sayfada bulunmalı
        self.assertIn("data-theme-toggle", html)
        self.assertIn("dark-mode.js", html)
        token = extract_csrf(page.data)

        # Geçmiş yıl veya 1 yıldan uzak gelecek yıl (ör. 2028) reddedilmeli
        res_far = self.client.post(
            "/admin/aidatlar/yillik-plan",
            data={"csrf_token": token, "year": "2028", "monthly_amount": "2500", "due_day": "20", "scope": "all"},
            follow_redirects=True,
        )
        self.assertIn("içinde bulunulan yıl", res_far.data.decode("utf-8"))
        self.assertIsNone(self._db("SELECT id FROM due_plans WHERE site_id = 1 AND year = 2028"))

        # 1. 2027 Yıllık Plan oluştur (20 daire x 12 ay = 240 tahakkuk)
        res_plan = self.client.post(
            "/admin/aidatlar/yillik-plan",
            data={"csrf_token": token, "year": "2027", "monthly_amount": "2500", "due_day": "20", "scope": "all"},
            follow_redirects=True,
        )
        self.assertEqual(res_plan.status_code, 200)
        self.assertIn("240 aylık tahakkuk", res_plan.data.decode("utf-8"))
        plan = self._db("SELECT * FROM due_plans WHERE site_id = 1 AND year = 2027")
        self.assertIsNotNone(plan)

        # Aynı yıl için ikinci plan engellenmeli (UNIQUE(site_id, year))
        res_dup = self.client.post(
            "/admin/aidatlar/yillik-plan",
            data={"csrf_token": token, "year": "2027", "monthly_amount": "2600", "due_day": "20", "scope": "all"},
            follow_redirects=True,
        )
        self.assertIn("zaten aktif bir yıllık aidat planı mevcut", res_dup.data.decode("utf-8"))

        # 2. A Blok Daire 1 için 2027-01 aidatını Ödendi yap, ardından Ara Zam (3000 TL) uygula
        jan_due = self._db(
            "SELECT id FROM dues WHERE site_id = 1 AND apartment_id = 1 AND period = '2027-01'"
        )
        self.client.post(f"/admin/aidatlar/{jan_due.id}/odendi", data={"csrf_token": token})

        res_raise = self.client.post(
            f"/admin/aidatlar/yillik-plan/{plan.id}/ara-zam",
            data={"csrf_token": token, "new_amount": "3000"},
            follow_redirects=True,
        )
        self.assertEqual(res_raise.status_code, 200)
        self.assertIn("Ara Zam", res_raise.data.decode("utf-8"))

        # Ödenmiş 2027-01 tutarı 2500 kalmalı, ödenmemiş gelecek 2027-02 tutarı 3000 olmalı
        jan_after = self._db("SELECT amount, status FROM dues WHERE id = ?", (jan_due.id,))
        feb_after = self._db(
            "SELECT amount, status FROM dues WHERE site_id = 1 AND apartment_id = 1 AND period = '2027-02'"
        )
        self.assertEqual(float(jan_after.amount), 2500.0)
        self.assertEqual(jan_after.status, "Ödendi")
        self.assertEqual(float(feb_after.amount), 3000.0)

        # 3. Tek seferlik ek aidat (Masraf / Demirbaş)
        res_extra = self.client.post(
            "/admin/aidatlar/ek-aidat",
            data={
                "csrf_token": token,
                "description": "Asansör Halat Yenileme",
                "amount": "1500",
                "due_date": "2027-03-15",
                "scope": "all",
            },
            follow_redirects=True,
        )
        self.assertEqual(res_extra.status_code, 200)
        self.assertIn("Asansör Halat Yenileme", res_extra.data.decode("utf-8"))
        self.logout()

        # 4. Site sakini 12 aylık takvimde 2027 planını ve tek seferlik ek aidatı görmeli
        self.login("sakin1", "Sakin123!")
        sakin_html = self.client.get("/sakin/aidatlarim?yil=2027").data.decode("utf-8")
        self.assertIn("2027 Yılı 12 Aylık Aidat Takvimi", sakin_html)
        self.assertIn("Tek Seferlik Ek Aidatlar", sakin_html)
        self.assertIn("Asansör Halat Yenileme", sakin_html)
        self.assertIn("3.000,00 ₺", sakin_html)
        self.assertIn("2.500,00 ₺", sakin_html)

    def test_login_switches_account_without_logout(self):
        # 1. Admin olarak giriş yap (çıkış yapmadan!)
        res_admin = self.login("admin", "Admin123!")
        self.assertEqual(res_admin.status_code, 302)
        self.assertTrue(res_admin.headers["Location"].endswith("/admin/"))

        # 2. Çıkış yapmadan doğrudan /login ekranına gidip sakin1 ile giriş yap
        login_page = self.client.get("/login")
        self.assertEqual(login_page.status_code, 200)
        self.assertIn("no-store", login_page.headers.get("Cache-Control", ""))
        token = extract_csrf(login_page.data)

        res_sakin = self.client.post(
            "/login",
            data={"csrf_token": token, "identifier": "sakin1", "password": "Sakin123!"},
            follow_redirects=False,
        )
        # Eski admin paneline değil, yeni kullanıcı olan sakin1'in (/sakin/) paneline yönlenmeli!
        self.assertEqual(res_sakin.status_code, 302)
        self.assertTrue(res_sakin.headers["Location"].endswith("/sakin/"))
        self.assertEqual(self.client.get("/sakin/").status_code, 200)
        self.assertEqual(self.client.get("/admin/").status_code, 403)


if __name__ == "__main__":
    unittest.main()
