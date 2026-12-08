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


if __name__ == "__main__":
    unittest.main()
