"""Tests for authentication, password rules, JWT validation, and W01-W07."""
from datetime import datetime, timedelta, timezone
import unittest
import jwt
from fastapi.testclient import TestClient

import load_seed
from main import app
from seed_data import DEMO_PASSWORD
from security import JWT_ALGORITHM, JWT_SECRET


class SecurityAndAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_seed.load()
        cls.client = TestClient(app)

    def test_w01_to_w07_and_security_cases(self):
        # W01: GET /health
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok"})

        # W02: wrong password + unknown email identical 401
        r_wrong = self.client.post(
            "/auth/login",
            json={"email": "aarav@mail.test", "password": "wrong-password"},
        )
        self.assertEqual(r_wrong.status_code, 401)
        self.assertEqual(r_wrong.json(), {"detail": "Wrong email or password"})

        r_unknown = self.client.post(
            "/auth/login",
            json={"email": "nobody@mail.test", "password": DEMO_PASSWORD},
        )
        self.assertEqual(r_unknown.status_code, 401)
        self.assertEqual(r_unknown.json(), {"detail": "Wrong email or password"})

        # Overlong password on login returns 401, never 500
        r_overlong_login = self.client.post(
            "/auth/login",
            json={"email": "aarav@mail.test", "password": "A" * 73},
        )
        self.assertEqual(r_overlong_login.status_code, 401)
        self.assertEqual(r_overlong_login.json(), {"detail": "Wrong email or password"})

        # Correct login -> W03 /auth/me
        r_login = self.client.post(
            "/auth/login",
            json={"email": "aarav@mail.test", "password": DEMO_PASSWORD},
        )
        self.assertEqual(r_login.status_code, 200)
        token = r_login.json()["access_token"]
        self.assertEqual(r_login.json()["token_type"], "bearer")

        r_me = self.client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(r_me.status_code, 200)
        self.assertEqual(
            r_me.json(),
            {
                "id": 5,
                "email": "aarav@mail.test",
                "full_name": "Aarav Rao",
                "role": "passenger",
            },
        )
        self.assertNotIn("password_hash", r_me.json())

        # W04: missing token
        r_no_tok = self.client.get("/auth/me")
        self.assertEqual(r_no_tok.status_code, 401)

        # W05: register new passenger (plus attempted role escalation ignored)
        r_reg = self.client.post(
            "/auth/register",
            json={
                "email": "new.user@mail.test",
                "password": "Passw0rd!",
                "full_name": "New User",
                "role": "operator",
            },
        )
        self.assertEqual(r_reg.status_code, 201)
        reg_token = r_reg.json()["access_token"]
        r_new_me = self.client.get("/auth/me", headers={"Authorization": f"Bearer {reg_token}"})
        self.assertEqual(r_new_me.status_code, 200)
        self.assertEqual(r_new_me.json()["role"], "passenger")

        # W06: duplicate email -> 400
        r_dup = self.client.post(
            "/auth/register",
            json={
                "email": "new.user@mail.test",
                "password": "Passw0rd!",
                "full_name": "New User",
            },
        )
        self.assertEqual(r_dup.status_code, 400)

        # W07: short password -> 422
        r_short = self.client.post(
            "/auth/register",
            json={"email": "short@mail.test", "password": "short", "full_name": "Short"},
        )
        self.assertEqual(r_short.status_code, 422)

        # Overlong ASCII password -> 422
        r_long_ascii = self.client.post(
            "/auth/register",
            json={"email": "long1@mail.test", "password": "a" * 73, "full_name": "Long"},
        )
        self.assertEqual(r_long_ascii.status_code, 422)

        # Overlong multibyte UTF-8 password (25 3-byte chars = 75 bytes, len=25) -> 422
        r_long_utf8 = self.client.post(
            "/auth/register",
            json={"email": "long2@mail.test", "password": "\u20ac" * 25, "full_name": "Long"},
        )
        self.assertEqual(r_long_utf8.status_code, 422)

        # Missing required field -> 422
        r_missing = self.client.post(
            "/auth/register",
            json={"email": "missing@mail.test", "password": "Password123"},
        )
        self.assertEqual(r_missing.status_code, 422)

    def test_invalid_expired_tampered_and_wrong_secret_tokens(self):
        # Malformed token
        self.assertEqual(
            self.client.get("/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code,
            401,
        )

        # Expired token
        expired_tok = jwt.encode(
            {"sub": "5", "role": "passenger", "exp": datetime.now(timezone.utc) - timedelta(minutes=5)},
            JWT_SECRET,
            algorithm=JWT_ALGORITHM,
        )
        self.assertEqual(
            self.client.get("/auth/me", headers={"Authorization": f"Bearer {expired_tok}"}).status_code,
            401,
        )

        # Wrong secret
        wrong_secret_tok = jwt.encode(
            {"sub": "5", "role": "passenger", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
            "completely-wrong-secret-key-at-least-32-chars",
            algorithm=JWT_ALGORITHM,
        )
        self.assertEqual(
            self.client.get("/auth/me", headers={"Authorization": f"Bearer {wrong_secret_tok}"}).status_code,
            401,
        )

        # Tampered payload
        login_res = self.client.post(
            "/auth/login",
            json={"email": "aarav@mail.test", "password": DEMO_PASSWORD},
        )
        good_tok = login_res.json()["access_token"]
        h, p, s = good_tok.split(".")
        tampered_p = p[:-1] + ("A" if p[-1] != "A" else "B")
        tampered_tok = f"{h}.{tampered_p}.{s}"
        self.assertEqual(
            self.client.get("/auth/me", headers={"Authorization": f"Bearer {tampered_tok}"}).status_code,
            401,
        )


if __name__ == "__main__":
    unittest.main()
