"""Functional, role, screen, and bidirectional cross-tenant isolation tests for DeskFlow."""

import hashlib
import os
from pathlib import Path
import re
import secrets
import sys
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app as deskflow_app
import db


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def strip_search_echo(html: str) -> str:
    return re.sub(r'<input[^>]*name="q"[^>]*>', "", html, flags=re.DOTALL)


class DeskFlowTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime_passcode = secrets.token_urlsafe(16)
        os.environ["DESKFLOW_DEMO_PASSCODE"] = cls.runtime_passcode
        deskflow_app.app.config["TESTING"] = True

        cls.db_hash_before = file_sha256(ROOT / "tenants.db")
        cls.json_hash_before = file_sha256(ROOT / "tenants.json")

        cls.tenant_a_records = db.list_records("A", include_private_code=True)
        cls.tenant_b_records = db.list_records("B", include_private_code=True)

    @classmethod
    def tearDownClass(cls):
        db_hash_after = file_sha256(ROOT / "tenants.db")
        json_hash_after = file_sha256(ROOT / "tenants.json")
        assert db_hash_after == cls.db_hash_before, "tenants.db was modified!"
        assert json_hash_after == cls.json_hash_before, "tenants.json was modified!"

    def login_as(self, client, email: str, passcode: str = None):
        return client.post(
            "/login",
            data={
                "email": email,
                "passcode": self.runtime_passcode if passcode is None else passcode,
            },
            follow_redirects=True,
        )

    def test_01_unauthenticated_routes_blocked(self):
        client = deskflow_app.app.test_client()
        for method, path in [
            ("GET", "/requests"),
            ("GET", f"/requests/{self.tenant_a_records[0]['id']}"),
            ("POST", f"/requests/{self.tenant_a_records[0]['id']}/ai-helper"),
        ]:
            resp = client.open(path, method=method)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/login", resp.headers["Location"])

    def test_02_login_rejects_invalid_credentials(self):
        client = deskflow_app.app.test_client()
        resp_bad_email = self.login_as(client, "nobody@example.com")
        self.assertEqual(resp_bad_email.status_code, 200)
        self.assertIn(b"Invalid email or passcode.", resp_bad_email.data)

        resp_bad_pass = self.login_as(client, "owner@a.example.com", passcode="wrong-pass")
        self.assertEqual(resp_bad_pass.status_code, 200)
        self.assertIn(b"Invalid email or passcode.", resp_bad_pass.data)

    def test_03_screen_1_login_renders(self):
        client = deskflow_app.app.test_client()
        resp = client.get("/login")
        self.assertEqual(resp.status_code, 200)
        html = resp.get_data(as_text=True)
        self.assertIn("DeskFlow", html)
        self.assertIn('name="email"', html)
        self.assertIn('name="passcode"', html)
        self.assertNotIn("owner@a.example.com", html)
        self.assertNotIn("staff@b.example.com", html)

    def test_04_owner_sees_private_codes_staff_does_not(self):
        # Test both tenants for both owner and staff
        accounts = [
            ("owner@a.example.com", "A", "Maple Tutors", True, self.tenant_a_records, self.tenant_b_records),
            ("staff@a.example.com", "A", "Maple Tutors", False, self.tenant_a_records, self.tenant_b_records),
            ("owner@b.example.com", "B", "Northwind Cafe", True, self.tenant_b_records, self.tenant_a_records),
            ("staff@b.example.com", "B", "Northwind Cafe", False, self.tenant_b_records, self.tenant_a_records),
        ]

        for email, tenant_id, biz_name, is_owner, own_recs, other_recs in accounts:
            client = deskflow_app.app.test_client()
            resp = self.login_as(client, email)
            self.assertEqual(resp.status_code, 200)
            html = resp.get_data(as_text=True)

            self.assertIn(biz_name, html)
            if is_owner:
                self.assertIn("Owner Overview (Read-Only)", html)
                self.assertIn("Private Code", html)
            else:
                self.assertNotIn("Owner Overview (Read-Only)", html)
                self.assertNotIn("<th>Private Code</th>", html)

            # Own records visible; private_code ONLY visible to owner
            for rec in own_recs:
                self.assertIn(rec["id"], html)
                self.assertIn(rec["customer"], html)
                if is_owner:
                    self.assertIn(rec["private_code"], html)
                else:
                    self.assertNotIn(rec["private_code"], html)

            # Other tenant's records and codes never visible
            for rec in other_recs:
                self.assertNotIn(rec["id"], html)
                self.assertNotIn(rec["private_code"], html)

            # Check Screen 3 detail & AI route for private_code exposure
            first_own = own_recs[0]
            detail_html = client.get(f"/requests/{first_own['id']}").get_data(as_text=True)
            self.assertIn(first_own["customer"], detail_html)
            self.assertIn(first_own["note"], detail_html)
            if is_owner:
                self.assertIn(first_own["private_code"], detail_html)
            else:
                self.assertNotIn(first_own["private_code"], detail_html)
                self.assertNotIn("Private Code", detail_html)

            ai_html = client.post(f"/requests/{first_own['id']}/ai-helper").get_data(as_text=True)
            self.assertIn("Local Rule-Based Stand-In (Not a Live LLM)", ai_html)
            if not is_owner:
                self.assertNotIn(first_own["private_code"], ai_html)

            # Staff searching by their own tenant's private_code must not reveal any codes or match by code
            if not is_owner:
                code_search_resp = client.get("/requests", query_string={"q": first_own["private_code"]})
                code_search_body = strip_search_echo(code_search_resp.get_data(as_text=True))
                self.assertIn("Customer Request Queue (0)", code_search_body)
                self.assertNotIn(first_own["private_code"], code_search_body)

    def test_05_screen_3_detail_and_ai_standin_both_tenants(self):
        # Owner A on A-1
        c_a = deskflow_app.app.test_client()
        self.login_as(c_a, "owner@a.example.com")
        target_a = self.tenant_a_records[0]
        ai_html_a = c_a.post(f"/requests/{target_a['id']}/ai-helper").get_data(as_text=True)
        self.assertIn("Receipt Request", ai_html_a)
        self.assertIn("$0.00", ai_html_a)

        # Staff B on B-1 (appointment change)
        c_b = deskflow_app.app.test_client()
        self.login_as(c_b, "staff@b.example.com")
        target_b = self.tenant_b_records[0]
        ai_html_b = c_b.post(f"/requests/{target_b['id']}/ai-helper").get_data(as_text=True)
        self.assertIn("Appointment Change", ai_html_b)
        self.assertIn("$0.00", ai_html_b)
        self.assertNotIn(target_b["private_code"], ai_html_b)

    def test_06_bidirectional_tenant_isolation_all_accounts(self):
        cases = [
            ("owner@b.example.com", "A", "Northwind Cafe", "Maple Tutors", self.tenant_a_records),
            ("staff@b.example.com", "A", "Northwind Cafe", "Maple Tutors", self.tenant_a_records),
            ("owner@a.example.com", "B", "Maple Tutors", "Northwind Cafe", self.tenant_b_records),
            ("staff@a.example.com", "B", "Maple Tutors", "Northwind Cafe", self.tenant_b_records),
        ]

        for email, other_tenant_id, own_biz, other_biz, other_recs in cases:
            client = deskflow_app.app.test_client()
            self.login_as(client, email)

            # 1. Direct links and AI endpoints for every record of the other tenant must return 404
            for rec in other_recs:
                resp = client.get(f"/requests/{rec['id']}")
                self.assertEqual(resp.status_code, 404)
                body = resp.get_data(as_text=True)
                self.assertNotIn(rec["customer"], body)
                self.assertNotIn(rec["private_code"], body)
                self.assertNotIn(other_biz, body)

                ai_resp = client.post(f"/requests/{rec['id']}/ai-helper")
                self.assertEqual(ai_resp.status_code, 404)
                ai_body = ai_resp.get_data(as_text=True)
                self.assertNotIn(rec["customer"], ai_body)
                self.assertNotIn(rec["private_code"], ai_body)

            # 2. Search queries targeting other tenant's values must return 0 matches
            sample = other_recs[0]
            for term in (sample["id"], sample["customer"], sample["private_code"]):
                search_resp = client.get("/requests", query_string={"q": term})
                self.assertEqual(search_resp.status_code, 200)
                raw_body = search_resp.get_data(as_text=True)
                self.assertIn("Customer Request Queue (0)", raw_body)
                clean_body = strip_search_echo(raw_body)
                for rec in other_recs:
                    self.assertNotIn(rec["id"], clean_body)
                    self.assertNotIn(rec["customer"], clean_body)
                    self.assertNotIn(rec["private_code"], clean_body)

            # 3. Spoofed ?tenant= parameter must be ignored
            spoof_resp = client.get("/requests", query_string={"tenant": other_tenant_id})
            self.assertEqual(spoof_resp.status_code, 200)
            spoof_body = spoof_resp.get_data(as_text=True)
            self.assertIn(own_biz, spoof_body)
            self.assertNotIn(other_biz, spoof_body)
            self.assertNotIn(sample["private_code"], spoof_body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
