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
        self.assertIn("34 DNY 777".encode("utf-8"), res.data)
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
        token = extract_csrf(dues_page.data)
        res = self.client.post(
            "/admin/aidatlar/ekle",
            data={
                "csrf_token": token,
                "scope": "all_occupied",
                "period": "2027-01",
                "amount": "2500",
                "due_date": "2027-01-20",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("toplu aidat borcu tanımlandı".encode("utf-8"), res.data)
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
        self.assertIn("34 KRC 452", html_plate)

    def test_resident_vehicle_plates_read_only_on_admin(self):
        from app.db import execute

        with self.app.app_context():
            execute("INSERT INTO resident_vehicles (apartment_id, plate_number) VALUES (1, '34 SKN 001')")
        self.login("admin", "Admin123!")
        html = self.client.get("/admin/kullanicilar-daireler").data.decode("utf-8")
        self.assertIn("34 SKN 001", html)
        self.assertNotIn('name="plate_number"', html)


if __name__ == "__main__":
    unittest.main()
