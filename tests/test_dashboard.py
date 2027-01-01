import io
import os
from pathlib import Path
import secrets
import sys
import tempfile
import unittest
from unittest.mock import patch, MagicMock

root = tempfile.TemporaryDirectory()
password = secrets.token_urlsafe()
with patch.dict(sys.modules, {"pyautogui": MagicMock(), "pygetwindow": MagicMock()}), patch.dict(
    os.environ, HOME=root.name, USERPROFILE=root.name, ROCK_NOTES_FOLDER=root.name,
    GVA_LR_PASSWORD=password, GVA_LR_SECRET_KEY=secrets.token_hex(32)
), patch("dotenv.load_dotenv"):
    import rock

from connections import Connections
import linux_controls


def sign_in():
    client = rock.app.test_client()
    res = client.post("/login", data={"password": password})
    assert res.status_code == 302
    with client.session_transaction() as session:
        return client, {"X-CSRF-Token": session["csrf_token"]}


class Dashboard(unittest.TestCase):
    def setUp(self):
        rock.app.testing = True
        rock.connections = Connections()
        self.client, self.headers = sign_in()

    def test_dashboard(self):
        for windows in [False, True]:
            with patch.object(rock, "WINDOWS", windows):
                html = self.client.get("/").get_data(as_text=True)
                self.assertIn("Presentation remote", html)
                self.assertEqual("showPage('launcherPage')" in html, windows)

    def test_upload_collision(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(rock, "ROCK_SHARE_FOLDER", folder):
            for content, expected in [(b"original", 200), (b"other", 409)]:
                res = self.client.post("/files/upload", headers=self.headers,
                                       data={"file": (io.BytesIO(content), "sample.txt")})
                self.assertEqual(res.status_code, expected)
            self.assertEqual((Path(folder) / "sample.txt").read_bytes(), b"original")

    def test_devices_and_revocation(self):
        other, headers = sign_in()
        self.assertEqual(self.client.post("/devices").status_code, 403)
        devices = self.client.post("/devices", headers=self.headers, json={}).json["devices"]
        self.assertEqual(len(devices), 2)
        device = next(d["id"] for d in devices if not d["current"])
        self.client.post("/devices", headers=self.headers, json={"remove": device})
        self.assertEqual(other.post("/devices", headers=headers, json={}).status_code, 401)

    def test_idle_limit(self):
        sessions = Connections()
        key = sessions.create("test")
        with patch("connections.time.time", return_value=10**11):
            self.assertFalse(sessions.touch(key))

    def test_slide_controls(self):
        with patch.object(rock.pyautogui, "press") as press:
            for key in ("f5", "right", "left", "escape"):
                response = self.client.post("/desktop/key", headers=self.headers, json={"key": key})
                self.assertEqual(response.status_code, 200)
                press.assert_called_with(key)

    def test_volume_without_brightness(self):
        with patch.object(rock.controls, "get_brightness", side_effect=OSError), patch.object(
            rock.controls, "get_system_volume", return_value=(35, False)
        ):
            res = self.client.post("/device-control", headers=self.headers, json={"action": "status"})
            self.assertIsNone(res.json["brightness"])
            self.assertEqual(res.json["volume"], 35)

    def test_linux_controls(self):
        with patch.object(linux_controls, "_read", side_effect=["50", "200", "volume 30%", "Mute: yes"]):
            self.assertEqual(linux_controls.get_brightness(), 25)
            self.assertEqual(linux_controls.get_system_volume(), (30, True))
