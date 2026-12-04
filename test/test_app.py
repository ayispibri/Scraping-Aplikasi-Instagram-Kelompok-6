import io
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SECRET_KEY", "test-secret-for-local-suite")
from app import create_app  # noqa: E402


class AuthAndRoleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.app = create_app({
            "TESTING": True,
            "SECRET_KEY": "test-secret-for-local-suite",
            "DATABASE_PATH": str(Path(self.temp.name) / "test.db"),
            "SUPERUSER_USERNAME": "superadmin",
            "SUPERUSER_PASSWORD": "SuperAdmin123!ubah",
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def _token(self, path):
        page = self.client.get(path)
        return page.get_data(as_text=True).split('name="csrf_token" value="', 1)[1].split('"', 1)[0]

    def _register(self, username="budi", password="rahasia123"):
        tok = self._token("/register")
        return self.client.post("/register", data={
            "csrf_token": tok, "username": username,
            "password": password, "confirm": password,
        }, follow_redirects=True)

    def _login(self, username, password):
        tok = self._token("/login")
        return self.client.post("/login", data={
            "csrf_token": tok, "username": username, "password": password,
        }, follow_redirects=True)

    def test_register_and_login_user(self):
        r = self._register()
        self.assertIn("Registrasi berhasil", r.get_data(as_text=True))
        r = self._login("budi", "rahasia123")
        self.assertIn("Dashboard komentar", r.get_data(as_text=True))

    def test_superuser_login(self):
        r = self._login("superadmin", "SuperAdmin123!ubah")
        self.assertIn("Superuser", r.get_data(as_text=True))

    def test_user_cannot_see_other_users_data(self):
        # user A import 1 baris
        self._register("a", "rahasia123")
        self._login("a", "rahasia123")
        tok = self._token("/dashboard")
        csv = "username,comment,created_at\ndummy,halo,2026-12-01T10:00:00+07:00\n"
        self.client.post("/comments/import",
                         data={"csrf_token": tok, "file": (io.BytesIO(csv.encode()), "a.csv")},
                         content_type="multipart/form-data")
        self.client.post("/logout")

        # user B tidak boleh lihat data A
        self._register("b", "rahasia123")
        self._login("b", "rahasia123")
        body = self.client.get("/dashboard").get_data(as_text=True)
        self.assertNotIn("dummy", body)

    def test_export_excel(self):
        self._login("superadmin", "SuperAdmin123!ubah")
        r = self.client.get("/export/excel")
        self.assertEqual(r.status_code, 200)
        self.assertIn("spreadsheetml", r.headers["Content-Type"])


if __name__ == "__main__":
    unittest.main()