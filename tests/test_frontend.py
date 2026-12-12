"""Static compliance and backend-integration checks for the web/ browser client."""
from pathlib import Path
import re
import unittest
from fastapi.testclient import TestClient

import load_seed
from main import app
from seed_data import DEMO_PASSWORD

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


class FrontendStaticAndContractTests(unittest.TestCase):
    def test_required_files_and_html_ids(self):
        html_path = WEB_DIR / "index.html"
        css_path = WEB_DIR / "css" / "style.css"
        api_path = WEB_DIR / "js" / "api.js"
        app_path = WEB_DIR / "js" / "app.js"
        for p in (html_path, css_path, api_path, app_path):
            self.assertTrue(p.exists(), f"Missing frontend file: {p}")

        html = html_path.read_text(encoding="utf-8")
        for req_id in (
            "login-form",
            "email",
            "password",
            "search-form",
            "origin",
            "destination",
            "max-fare",
            "message",
            "trip-list",
        ):
            self.assertRegex(html, rf'id="{req_id}"')

        # max-fare must be a text input
        self.assertRegex(html, r'<input[^>]*id="max-fare"[^>]*type="text"')
        # No inline styles or inline event handlers
        self.assertNotRegex(html, r'\sstyle\s*=')
        self.assertNotRegex(html, r'\son[a-z]+\s*=')
        # External stylesheet and end-of-body scripts
        self.assertIn('href="css/style.css"', html)
        self.assertIn('src="js/api.js"', html)
        self.assertIn('src="js/app.js"', html)

    def test_css_and_js_rules(self):
        css = (WEB_DIR / "css" / "style.css").read_text(encoding="utf-8")
        self.assertIn("display: flex;", css)
        self.assertIn("justify-content: space-between;", css)
        self.assertIn("display: grid;", css)
        self.assertIn("grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));", css)
        self.assertIn("gap: 16px;", css)

        api_js = (WEB_DIR / "js" / "api.js").read_text(encoding="utf-8")
        self.assertIn("http://127.0.0.1:8000", api_js)
        self.assertIn("encodeURIComponent", api_js)
        self.assertIn("seatdesk_token", api_js)

        app_js = (WEB_DIR / "js" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("innerHTML", app_js)
        self.assertIn("document.createElement", app_js)
        self.assertIn("appendChild", app_js)
        self.assertIn("textContent", app_js)
        self.assertIn("Max fare must be a positive whole number", app_js)
        self.assertIn("Could not reach SeatDesk", app_js)
        self.assertIn("Please log in first", app_js)
        self.assertIn("No trips found", app_js)
        self.assertIn("TOKEN_KEY", app_js)
        # Exactly one delegated click listener on tripListEl
        self.assertEqual(len(re.findall(r'tripListEl\.addEventListener\("click"', app_js)), 1)

    def test_frontend_api_endpoints_for_f1_to_f10(self):
        load_seed.load()
        client = TestClient(app)

        # F1: initial /trips
        r1 = client.get("/trips")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["total"], 40)
        self.assertEqual(len(r1.json()["items"]), 10)

        # F2: Pune to Goa
        r2 = client.get("/trips?origin=Pune&destination=Goa")
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.json()["total"], 4)
        self.assertEqual(r2.json()["items"][0]["id"], 42)
        self.assertEqual(r2.json()["items"][0]["seats_left"], 41)

        # F4: max_fare=600
        r4 = client.get("/trips?max_fare=600")
        self.assertEqual(r4.status_code, 200)
        self.assertEqual(r4.json()["total"], 12)
        self.assertEqual(len(r4.json()["items"]), 10)

        # F5: origin=Delhi
        r5 = client.get("/trips?origin=Delhi")
        self.assertEqual(r5.status_code, 200)
        self.assertEqual(r5.json()["total"], 0)
        self.assertEqual(r5.json()["items"], [])

        # F7: wrong password for diya@mail.test
        r7 = client.post("/auth/login", json={"email": "diya@mail.test", "password": "wrong"})
        self.assertEqual(r7.status_code, 401)
        self.assertEqual(r7.json()["detail"], "Wrong email or password")

        # F8: correct login for diya@mail.test
        r8 = client.post("/auth/login", json={"email": "diya@mail.test", "password": DEMO_PASSWORD})
        self.assertEqual(r8.status_code, 200)
        token = r8.json()["access_token"]
        self.assertEqual(token.count("."), 2)

        # F9-F10: hold 1 seat on trip 42 -> booking 111, INR 620, seats_left 41 -> 40
        r9 = client.post(
            "/bookings",
            json={"trip_id": 42, "seats": 1},
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(r9.status_code, 201)
        self.assertEqual(r9.json()["id"], 111)
        self.assertEqual(r9.json()["amount_inr"], 620)

        r10 = client.get("/trips?origin=Pune&destination=Goa")
        self.assertEqual(r10.json()["items"][0]["seats_left"], 40)


if __name__ == "__main__":
    unittest.main()
