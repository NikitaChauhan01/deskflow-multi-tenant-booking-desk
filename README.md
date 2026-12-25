
# DeskFlow – Customer Request & Booking Desk

Capstone 2 – The Builder Project, Freelancer Track (Version A).

DeskFlow is a lightweight, multi-tenant Flask web application built on top of the supplied `tenants.db` SQLite database. It provides a clean, tenant-isolated customer request desk for small service-business owners and staff.

> **Tool & Dataset Notes:**
> - Built using **Google Antigravity** (not Claude Code).
> - Preserves the supplied `tenants.db` and `tenants.json` files **unmodified** (the app opens `tenants.db` in SQLite read-only mode `?mode=ro`).
> - **Dataset discrepancy:** The project brief describes two small tutoring businesses, whereas the supplied Version A data names Tenant A **Maple Tutors** and Tenant B **Northwind Cafe**. Both names are preserved exactly as supplied.

---

## Features & Screens

1. **Screen 1 – Login (`/login`):** Work email and passcode sign-in backed by `users` in `tenants.db`.
2. **Screen 2 – Tenant Request Desk / Queue (`/requests`):** Lists and searches records strictly scoped to the logged-in tenant.
   - **Owner role:** Sees a read-only aggregate overview (record counts by request note) plus the full tenant queue, including `private_code` for their own tenant.
   - **Staff role:** Sees the operational request queue without `private_code` anywhere in the interface or routes.
   - Unnecessary user emails are not exposed in the interface.
3. **Screen 3 – Request Detail & AI Helper (`/requests/<record_id>`):** Displays one authorized record and runs the **AI Request Helper** (`private_code` is visible only to Owners, never to Staff, and never passed to the AI helper).
   - **AI Stand-In Disclosure:** Uses a **local rule-based stand-in** (not a live LLM). No API key is required, no external network call is made, `private_code` is never passed to the helper, and runtime API cost is **$0.00**.

---

## Prerequisites & Setup

- Python 3.11+
- Flask (`pip install -r requirements.txt`)

## Running Locally (Windows PowerShell)

1. Set a local workspace passcode in your current PowerShell session (never hardcode or commit passcodes or keys):

   ```powershell
   $env:DESKFLOW_DEMO_PASSCODE = "choose-your-local-passcode"
   ```

   *(Optional)* You can also set `$env:DESKFLOW_SECRET_KEY` for session signing across restarts; otherwise an ephemeral secret key is generated at startup.

2. Start the server:

   ```powershell
   python app.py
   ```

3. Open `http://127.0.0.1:5000` in your browser and sign in using one of the four emails in `tenants.db` together with the `DESKFLOW_DEMO_PASSCODE` you set above.

---

## Running Verification Tests

- **Functional, role-based, and bidirectional leak tests (writes `leak_test_log.txt`):**

  ```powershell
  python scripts\run_leak_tests.py
  ```

- **14-case AI stand-in test set (10 supplied records + 4 challenging edge cases; writes `ai_test_set.csv`):**

  ```powershell
  python scripts\generate_ai_test_set.py
  ```

---

## Project Files

- `app.py` – Flask application routes, session auth, role enforcement, and error handlers
- `db.py` – Read-only SQLite data access with mandatory `WHERE tenant = ?` scoping and owner-only `private_code` selection
- `ai_helper.py` – Clearly labelled local rule-based AI stand-in (`$0.00` runtime cost)
- `templates/` & `static/style.css` – HTML templates and Deep Navy / Soft Teal stylesheet
- `tests/test_deskflow.py` – Automated auth, role (`owner` vs `staff`), screen, and bidirectional cross-tenant isolation tests
- `scripts/` – Helper scripts for leak logging, `ai_test_set.csv`, live screenshots, and report updates
- `tenants.db`, `tenants.json` – Supplied Version A dataset (unmodified)
- `DESIGN_NOTES.md`, `leak_test_log.txt`, `ai_test_set.csv`, `screen_1.png`, `screen_2.png`, `screen_3.png`, `Submission_Report.docx` – Documentation and verification evidence


