# DESIGN NOTES - use these headings exactly

## 1. Discovery
Users: DeskFlow is a booking desk for a client under the Freelancer track. Its intended users are the owners and staff of two small tutoring businesses. The supplied Version A dataset names these businesses Maple Tutors (Tenant A) and Northwind Cafe (Tenant B).

One problem: Managing customer requests while keeping each business's customer records and private codes separate. Since the system serves two businesses, a user must not be able to access another business's records.

Why this solution is better than the alternatives: A centralized booking desk provides a more structured way to manage customer requests than handling them through separate manual records. It also allows tenant-based access restrictions to be built into the system. OWASP's free Multi Tenant Security Cheat Sheet explains the risks of cross-tenant data exposure and recommends verifying tenant access and restricting database queries to the authorized tenant. This supports making data separation a core part of DeskFlow.

Source: OWASP Cheat Sheet Series, [Multi Tenant Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Multi_Tenant_Security_Cheat_Sheet.html).

## 2. Name and brand
- **Name:** DeskFlow
- **Two colours:** Deep navy blue (`#15294a`) and soft teal (`#2ca6a4`).
- **Tone of voice:** Clear, friendly, and professional, helping users manage customer requests with confidence.

## 3. Architecture
- **Stack:** Python 3.11, Flask 3.1.2, Jinja2 HTML templates, CSS (`static/style.css`), and SQLite (`tenants.db`, local database opened in strict read-only mode). Built and verified with **Google Antigravity** (instead of Claude Code).
- **Three screens:**
  1. **Login (`/login`, `screen_1.png`):** Email + workspace passcode form (`DESKFLOW_DEMO_PASSCODE` read from the environment; no passwords or keys stored in submitted files, and no user emails exposed on screen).
  2. **Tenant Request Desk / Queue (`/requests`, `screen_2.png`):** Tenant-scoped search bar, Owner-only read-only aggregate overview card, and the logged-in tenant's 12 customer records (`Private Code` column shown only to Owners).
  3. **Request Detail & AI Helper (`/requests/<record_id>`, `screen_3.png`):** Shows one authorized record (`id`, `customer`, `note`, plus `private_code` for Owners only) and the AI Request Helper panel (shown in Staff view in `screen_3.png` without `private_code`).
- **Database tables (`tenants.db`, unmodified):**
  - `tenants` (`tenant` TEXT PK, `name` TEXT) — 2 rows: `A` (`Maple Tutors`) and `B` (`Northwind Cafe`). *(Note: `C2_Brief.docx` describes two small tutoring businesses, whereas Version A names Tenant B `Northwind Cafe`; both are preserved transparently.)*
  - `users` (`email` TEXT PK, `tenant` TEXT, `role` TEXT) — 4 rows: `owner` and `staff` for each tenant.
  - `records` (`id` TEXT PK, `tenant` TEXT, `customer` TEXT, `note` TEXT, `private_code` TEXT) — 24 rows (12 per tenant).
- **Login and roles:** Users authenticate with an email in `users` plus `DESKFLOW_DEMO_PASSCODE`.
  - **Owners (`owner`):** Can view the read-only **Owner Overview** (aggregate record counts by note) and view `private_code` values for their own tenant on `/requests` and `/requests/<record_id>`.
  - **Staff (`staff`):** View only the operational request queue and record details without the Owner Overview and without `private_code` anywhere in the interface or accessible routes. Unnecessary user emails are never exposed.
- **AI feature:** Single-record **AI Request Helper** (`ai_helper.py`), which summarizes the customer `note` and drafts a polite reply for human review without passing `private_code`.

## 4. How data is kept separate
Every database access passes through `db.py`, which opens `tenants.db` in read-only mode (`file:tenants.db?mode=ro`), restricts every records query to `session["tenant"]` established on the server during login (client-supplied `?tenant=` parameters are ignored), and omits `private_code` from SQL selection unless `include_private_code=True` (`role == "owner"`):

```python
columns = "id, tenant, customer, note, private_code" if include_private_code else "id, tenant, customer, note"
row = conn.execute(
    f"""
    SELECT {columns}
    FROM records
    WHERE id = ? AND tenant = ?
    """,
    (record_id, tenant_id),
).fetchone()
```

- List, search (`list_records`, searching only `id`, `customer`, and `note`), owner overview (`get_tenant_overview`), detail (`/requests/<record_id>`), and AI helper (`/requests/<record_id>/ai-helper`) routes all enforce `WHERE tenant = ?` with parameterized `?` placeholders.
- Cross-tenant direct links or AI POST requests return HTTP `404` with a generic error page containing zero data from the other tenant.
- Verified in `leak_test_log.txt`: `6/6` automated tests passed, `2/2` staff `private_code` restriction checks passed (`staff@a` and `staff@b` never receive any `private_code`), and `14/14` bidirectional cross-tenant probes (`Tenant B -> Tenant A` and `Tenant A -> Tenant B`) passed with zero Tenant A private codes in the log.

## 5. The AI layer
- **What it does:** `ai_helper.analyze_request(note, customer, business_name)` classifies the customer note into a request category and attention level, outputs a concise summary, and suggests a polite reply in DeskFlow's tone for human review (`private_code` is never passed).
- **Provider / stand-in:** Implemented as a **clearly labelled local rule-based stand-in** (`Local Rule-Based Stand-In (Not a Live LLM)`). No API key is required and zero external model calls are made.
- **Estimated cost per use:**
  - **Actual stand-in runtime cost:** **`$0.00`** (no external API call).
  - **Illustrative public provider estimate:** Using **Gemini 3.1 Flash-Lite** official Paid Tier pricing from Google AI's public pricing page (`ai.google.dev/gemini-api/docs/pricing`, read on **2026-12-15**): **`$0.25` per 1,000,000 input tokens** and **`$1.50` per 1,000,000 output tokens**. Assuming **150 input tokens** (short prompt + customer note, excluding `private_code`) and **100 output tokens** (summary + draft reply):
    `(150 / 1,000,000 × $0.25) + (100 / 1,000,000 × $1.50) = $0.0000375 + $0.0001500 = $0.0001875` per use (~`0.019` cents per request).
- **14-case test set (`ai_test_set.csv`):** `scripts/generate_ai_test_set.py` runs `analyze_request()` on the 10 real records from `tenants.db` (`CASE-01`–`CASE-10`) plus 4 challenging synthetic cases (`CASE-11` spelling mistakes, `CASE-12` two requests, `CASE-13` unrelated message, `CASE-14` ambiguous/incomplete request). Actual observed results: **`10/14 PASS`** (all 10 supplied records passed) and **`4/14 FAIL`** (the 4 challenging cases failed honestly because the keyword stand-in falls back to `General Request` or returns only the first matching rule).

## 6. Limits
- **What is not built:**
  - Create, edit, status-update, or delete actions on customer records (`tenants.db` is intentionally kept read-only and unmodified).
  - Per-user passwords or password reset flows (the supplied `users` table has no password column; local testing uses the environment variable `DESKFLOW_DEMO_PASSCODE`).
  - Live external LLM API calls (intentionally replaced with a clearly labelled deterministic rule-based stand-in).
  - Persistent audit log table or automated email sending (suggested replies require human copy/review).
- **What could break:**
  - As confirmed by `CASE-11`–`CASE-14` in `ai_test_set.csv`, the keyword-based AI stand-in fails on misspelled keywords (`"reciept"`), returns only the first matched request when a note contains two requests, treats unrelated messages as `General Request` instead of out-of-scope, and does not ask clarifying questions on ambiguous notes.
  - If `DESKFLOW_DEMO_PASSCODE` is not set in the environment before starting `app.py`, login is blocked with a configuration warning until set.
  - No rate-limiting or account-lockout protection is implemented on `/login` for production internet exposure.
  - Because `app.secret_key` falls back to a random token at startup if `DESKFLOW_SECRET_KEY` is unset, restarting the server invalidates active browser sessions.
