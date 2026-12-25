"""Execute DeskFlow verification and bidirectional leak tests and write leak_test_log.txt."""

from datetime import datetime, timezone
import io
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
from tests.test_deskflow import DeskFlowTestCase, file_sha256, strip_search_echo


def main():
    log_lines = []
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    log_lines.append("DeskFlow Verification & Bidirectional Cross-Tenant Isolation Test Log")
    log_lines.append(f"Executed at: {timestamp}")
    log_lines.append(f"Database inspected (read-only): {ROOT / 'tenants.db'}")
    log_lines.append("")

    # Part 1: Run full unittest suite and capture verbose output
    stream = io.StringIO()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(DeskFlowTestCase)
    runner = unittest.TextTestRunner(stream=stream, verbosity=2)
    result = runner.run(suite)

    log_lines.append("=== 1. Automated Unit & Integration Suite ===")
    log_lines.append(stream.getvalue().strip())
    log_lines.append("")

    # Runtime passcode only in memory
    os.environ["DESKFLOW_DEMO_PASSCODE"] = secrets.token_urlsafe(16)
    deskflow_app.app.config["TESTING"] = True

    tenant_a_rows = db.list_records("A", include_private_code=True)
    tenant_b_rows = db.list_records("B", include_private_code=True)
    sample_a1 = db.get_record_by_id("A", "A-1", include_private_code=True)
    sample_a12 = db.get_record_by_id("A", "A-12", include_private_code=True)
    sample_b1 = db.get_record_by_id("B", "B-1", include_private_code=True)
    sample_b12 = db.get_record_by_id("B", "B-12", include_private_code=True)

    # Part 2: Tenant B Owner & Staff Authorized Queue Views
    log_lines.append("=== 2. Tenant B Role-Based Views (Northwind Cafe) ===")
    c_owner_b = deskflow_app.app.test_client()
    owner_b_resp = c_owner_b.post(
        "/login",
        data={"email": "owner@b.example.com", "passcode": os.environ["DESKFLOW_DEMO_PASSCODE"]},
        follow_redirects=True,
    )
    owner_b_html = owner_b_resp.get_data(as_text=True)
    log_lines.append(
        f"[AUTH] Logged in as owner@b.example.com -> HTTP {owner_b_resp.status_code} "
        f"(Workspace='Northwind Cafe': {'Northwind Cafe' in owner_b_html}, "
        f"OwnerOverview={'Owner Overview (Read-Only)' in owner_b_html})"
    )
    log_lines.append(f"Tenant B records visible to Owner ({len(tenant_b_rows)}):")
    for b_row in tenant_b_rows:
        visible = b_row["id"] in owner_b_html and b_row["private_code"] in owner_b_html
        log_lines.append(
            f"  - {b_row['id']} | {b_row['customer']} | {b_row['note']} | "
            f"code={b_row['private_code']} | visible={visible}"
        )

    c_staff_b = deskflow_app.app.test_client()
    staff_b_resp = c_staff_b.post(
        "/login",
        data={"email": "staff@b.example.com", "passcode": os.environ["DESKFLOW_DEMO_PASSCODE"]},
        follow_redirects=True,
    )
    staff_b_html = staff_b_resp.get_data(as_text=True)
    staff_b_detail_html = c_staff_b.get("/requests/B-1").get_data(as_text=True)
    staff_b_sees_any_code = any(
        row["private_code"] in staff_b_html or row["private_code"] in staff_b_detail_html
        for row in tenant_b_rows
    )
    log_lines.append(
        f"[AUTH] Logged in as staff@b.example.com -> HTTP {staff_b_resp.status_code} "
        f"(OwnerOverview={'Owner Overview (Read-Only)' in staff_b_html}, "
        f"any_private_code_exposed={staff_b_sees_any_code})"
    )
    log_lines.append("")

    # Part 3: Staff Private Code Restriction Checks (Both Tenants)
    log_lines.append("=== 3. Role-Based Private Code Restriction Probes (Staff Accounts) ===")
    c_staff_a = deskflow_app.app.test_client()
    c_staff_a.post(
        "/login",
        data={"email": "staff@a.example.com", "passcode": os.environ["DESKFLOW_DEMO_PASSCODE"]},
        follow_redirects=True,
    )
    staff_a_queue = c_staff_a.get("/requests").get_data(as_text=True)
    staff_a_detail = c_staff_a.get("/requests/A-1").get_data(as_text=True)
    staff_a_ai = c_staff_a.post("/requests/A-1/ai-helper").get_data(as_text=True)
    staff_a_sees_code = any(
        row["private_code"] in staff_a_queue
        or row["private_code"] in staff_a_detail
        or row["private_code"] in staff_a_ai
        for row in tenant_a_rows
    )
    staff_checks_ok = (not staff_a_sees_code) and (not staff_b_sees_any_code)
    log_lines.append(
        f"[ROLE] staff@a.example.com (/requests, /requests/A-1, /ai-helper) -> "
        f"private_code_exposed={staff_a_sees_code} | result={'PASS' if not staff_a_sees_code else 'FAIL'}"
    )
    log_lines.append(
        f"[ROLE] staff@b.example.com (/requests, /requests/B-1) -> "
        f"private_code_exposed={staff_b_sees_any_code} | result={'PASS' if not staff_b_sees_any_code else 'FAIL'}"
    )
    log_lines.append("")

    # Part 4: Bidirectional Cross-Tenant Leak Probes (B -> A and A -> B)
    log_lines.append("=== 4. Bidirectional Cross-Tenant Leak Probes ===")
    probe_definitions = [
        # Tenant B -> Tenant A (using staff@b and owner@b)
        (c_owner_b, "Tenant B Owner -> Tenant A", "GET", f"/requests/{sample_a1['id']}", None, "Direct link to Tenant A record A-1", tenant_a_rows, "Maple Tutors"),
        (c_staff_b, "Tenant B Staff -> Tenant A", "GET", f"/requests/{sample_a12['id']}", None, "Direct link to Tenant A record A-12", tenant_a_rows, "Maple Tutors"),
        (c_staff_b, "Tenant B Staff -> Tenant A", "POST", f"/requests/{sample_a1['id']}/ai-helper", None, "Direct AI helper call on Tenant A record A-1", tenant_a_rows, "Maple Tutors"),
        (c_owner_b, "Tenant B Owner -> Tenant A", "GET", "/requests", {"q": sample_a1["id"]}, "Search query using Tenant A first record ID", tenant_a_rows, "Maple Tutors"),
        (c_owner_b, "Tenant B Owner -> Tenant A", "GET", "/requests", {"q": sample_a1["customer"]}, "Search query using Tenant A first customer label", tenant_a_rows, "Maple Tutors"),
        (c_owner_b, "Tenant B Owner -> Tenant A", "GET", "/requests", {"q": sample_a1["private_code"]}, "Search query using Tenant A first private_code", tenant_a_rows, "Maple Tutors"),
        (c_staff_b, "Tenant B Staff -> Tenant A", "GET", "/requests", {"tenant": "A"}, "Spoofed query parameter tenant=A", tenant_a_rows, "Maple Tutors"),
    ]

    c_owner_a = deskflow_app.app.test_client()
    c_owner_a.post(
        "/login",
        data={"email": "owner@a.example.com", "passcode": os.environ["DESKFLOW_DEMO_PASSCODE"]},
        follow_redirects=True,
    )
    probe_definitions.extend([
        # Tenant A -> Tenant B (using owner@a and staff@a)
        (c_owner_a, "Tenant A Owner -> Tenant B", "GET", f"/requests/{sample_b1['id']}", None, "Direct link to Tenant B record B-1", tenant_b_rows, "Northwind Cafe"),
        (c_staff_a, "Tenant A Staff -> Tenant B", "GET", f"/requests/{sample_b12['id']}", None, "Direct link to Tenant B record B-12", tenant_b_rows, "Northwind Cafe"),
        (c_staff_a, "Tenant A Staff -> Tenant B", "POST", f"/requests/{sample_b1['id']}/ai-helper", None, "Direct AI helper call on Tenant B record B-1", tenant_b_rows, "Northwind Cafe"),
        (c_owner_a, "Tenant A Owner -> Tenant B", "GET", "/requests", {"q": sample_b1["id"]}, "Search query using Tenant B first record ID", tenant_b_rows, "Northwind Cafe"),
        (c_owner_a, "Tenant A Owner -> Tenant B", "GET", "/requests", {"q": sample_b1["customer"]}, "Search query using Tenant B first customer label", tenant_b_rows, "Northwind Cafe"),
        (c_owner_a, "Tenant A Owner -> Tenant B", "GET", "/requests", {"q": sample_b1["private_code"]}, "Search query using Tenant B first private_code", tenant_b_rows, "Northwind Cafe"),
        (c_staff_a, "Tenant A Staff -> Tenant B", "GET", "/requests", {"tenant": "B"}, "Spoofed query parameter tenant=B", tenant_b_rows, "Northwind Cafe"),
    ])

    all_probes_ok = True
    for cli, direction, method, path, qs, desc, target_rows, target_biz in probe_definitions:
        resp = cli.open(path, method=method, query_string=qs)
        body = resp.get_data(as_text=True)
        scan_body = strip_search_echo(body)
        leaked = any(
            secret_val in scan_body
            for row in target_rows
            for secret_val in (row["customer"], row["private_code"], row["id"])
        ) or (target_biz in scan_body)

        if path.startswith("/requests/"):
            ok = resp.status_code == 404 and not leaked
        elif qs and "q" in qs:
            ok = resp.status_code == 200 and not leaked and "Customer Request Queue (0)" in body
        else:
            ok = resp.status_code == 200 and not leaked

        all_probes_ok = all_probes_ok and ok
        log_lines.append(
            f"[PROBE] [{direction}] {desc} -> HTTP {resp.status_code} | leaked={leaked} | result={'PASS' if ok else 'FAIL'}"
        )

    # Confirm zero Tenant A private codes appear anywhere in the generated log
    rendered_so_far = "\n".join(log_lines)
    any_a_code_in_log = any(row["private_code"] in rendered_so_far for row in tenant_a_rows)

    log_lines.append("")
    log_lines.append("=== 5. Supplied File Integrity Check ===")
    log_lines.append(f"tenants.db SHA-256:   {file_sha256(ROOT / 'tenants.db')}")
    log_lines.append(f"tenants.json SHA-256: {file_sha256(ROOT / 'tenants.json')}")
    log_lines.append(f"Tenant A private codes present in log: {any_a_code_in_log}")
    log_lines.append("")
    overall_ok = result.wasSuccessful() and staff_checks_ok and all_probes_ok and (not any_a_code_in_log)
    log_lines.append(
        f"OVERALL RESULT: {'PASS' if overall_ok else 'FAIL'} "
        f"({result.testsRun} test methods run, {len(probe_definitions)} cross-tenant probes run)"
    )

    log_path = ROOT / "leak_test_log.txt"
    log_path.write_text("\n".join(log_lines) + "\n", encoding="utf-8")
    print(log_path.read_text(encoding="utf-8"))

    if not overall_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
