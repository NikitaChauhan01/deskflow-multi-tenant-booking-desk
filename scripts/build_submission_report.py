"""Update Submission_Report.docx in place while preserving learner answers and leaving Q2/Q3/Section 5 blank for the learner."""

import json
from pathlib import Path
import re
from xml.dom import minidom
import zipfile

ROOT = Path(__file__).resolve().parent.parent
REPORT_DOCX = ROOT / "Submission_Report.docx"
TRANSCRIPT_PATH = Path(
    r"C:\Users\nikit\.gemini\antigravity\brain\fdd0dd0d-6e6e-4b7b-9356-00036f2fc0d6\.system_generated\logs\transcript.jsonl"
)


def load_session_prompts():
    """Load verbatim user prompts from the active Antigravity conversation history."""
    if not TRANSCRIPT_PATH.exists():
        return []
    seen = set()
    prompts = []
    for line in TRANSCRIPT_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            obj = json.loads(line)
        except Exception:
            continue
        if obj.get("type") == "USER_INPUT" or obj.get("source") == "USER":
            c = obj.get("content", "")
            if isinstance(c, dict):
                c = c.get("text") or str(c)
            m = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", str(c), re.DOTALL)
            body = m.group(1).strip() if m else str(c).strip()
            if body and body not in seen:
                seen.add(body)
                prompts.append((obj.get("created_at", ""), body))
    return prompts


def set_cell_lines(doc: minidom.Document, tc, lines: list[str]):
    """Replace paragraphs inside a table cell while preserving the first paragraph's formatting."""
    existing_ps = [n for n in tc.childNodes if n.nodeType == n.ELEMENT_NODE and n.tagName == "w:p"]
    template_p = existing_ps[0].cloneNode(True) if existing_ps else doc.createElement("w:p")

    for child in list(template_p.childNodes):
        if child.nodeType != child.ELEMENT_NODE or child.tagName != "w:pPr":
            template_p.removeChild(child)

    template_rpr = None
    if existing_ps:
        for r in existing_ps[0].getElementsByTagName("w:r"):
            rprs = [c for c in r.childNodes if c.nodeType == c.ELEMENT_NODE and c.tagName == "w:rPr"]
            if rprs:
                template_rpr = rprs[0].cloneNode(True)
                break

    for p_node in existing_ps:
        tc.removeChild(p_node)

    if not lines:
        lines = [""]

    for line in lines:
        p_el = template_p.cloneNode(True)
        r_el = doc.createElement("w:r")
        if template_rpr is not None:
            r_el.appendChild(template_rpr.cloneNode(True))
        t_el = doc.createElement("w:t")
        t_el.setAttribute("xml:space", "preserve")
        t_el.appendChild(doc.createTextNode(line))
        r_el.appendChild(t_el)
        p_el.appendChild(r_el)
        tc.appendChild(p_el)


def set_cell_text(doc: minidom.Document, tc, text: str):
    lines = [ln for ln in text.splitlines()] if "\n" in text else [text]
    set_cell_lines(doc, tc, lines)


def main():
    if not REPORT_DOCX.exists():
        raise FileNotFoundError(f"Missing report: {REPORT_DOCX}")

    prompts = load_session_prompts()

    with zipfile.ZipFile(REPORT_DOCX, "r") as zin:
        doc_xml_bytes = zin.read("word/document.xml")
        other_entries = {
            name: zin.read(name) for name in zin.namelist() if name != "word/document.xml"
        }

    dom = minidom.parseString(doc_xml_bytes)
    body = dom.getElementsByTagName("w:body")[0]
    tables = [n for n in body.childNodes if n.nodeType == n.ELEMENT_NODE and n.tagName == "w:tbl"]

    def cells_of(tbl_idx, row_idx):
        trs = [n for n in tables[tbl_idx].childNodes if n.nodeType == n.ELEMENT_NODE and n.tagName == "w:tr"]
        return [n for n in trs[row_idx].childNodes if n.nodeType == n.ELEMENT_NODE and n.tagName == "w:tc"]

    # Preserve TBL #1 (About you), TBL #9 (Section 6), and TBL #11 (Signature) untouched!

    # TBL #2: 1. What I built (3-5 lines)
    set_cell_text(
        dom,
        cells_of(2, 0)[0],
        "DeskFlow is a multi-tenant customer request and booking desk for the Freelancer track built with Python, Flask, and the local SQLite database (tenants.db, opened read-only and unmodified). "
        "It provides three screens (Login, Tenant Request Desk, and Request Detail + AI Helper) styled in deep navy blue and soft teal. "
        "Owners view their own tenant's records, private_code values, and a read-only aggregate overview, while Staff view only the operational queue and request details without private_code anywhere in the UI or routes. "
        "A clearly labelled local rule-based AI stand-in ($0.00 runtime cost) summarizes customer notes and drafts polite replies without passing private_code. "
        "Note: The brief mentions two tutoring businesses, whereas Version A names Tenant A Maple Tutors and Tenant B Northwind Cafe; both are preserved without alteration.",
    )

    # TBL #3: 2. Step log (preserve verbatim session prompts + reviewer-feedback updates)
    step_tbl = tables[3]
    step_trs = [n for n in step_tbl.childNodes if n.nodeType == n.ELEMENT_NODE and n.tagName == "w:tr"]
    row_template = step_trs[1].cloneNode(True)

    prompt_outcomes = [
        (
            "Read-only sqlite3 inspection confirmed 3 tables (tenants: 2, users: 4, records: 24) matching tenants.json, with private_code stored in records.",
            "Proceeded to draft the Discovery section for DeskFlow.",
        ),
        (
            "Initial Discovery draft created covering users, problem, DeskFlow solution, and comparison to manual spreadsheets.",
            "Requested revisions to align with Capstone 2 Freelancer brief and avoid over-claiming owner-only private_code restrictions.",
        ),
        (
            "Revised Discovery draft provided, flagging that no external research findings or references had been supplied yet.",
            "Requested final Discovery draft using only supplied brief, template, and Version A dataset.",
        ),
        (
            "Concise Discovery draft separating supplied facts, problem assumptions, and proposed AI summary feature.",
            "Refined Discovery with OWASP Multi Tenant Security Cheat Sheet citation and Brand section.",
        ),
        (
            "Reviewed expanded Discovery draft with business.gov.au and OWASP citations.",
            "Condensed Discovery into the concise template format.",
        ),
        (
            "Reviewed concise Discovery draft; flagged adding Maple Tutors / Northwind Cafe dataset note and exact OWASP title.",
            "Updated Discovery wording to include both tenant names and exact OWASP title.",
        ),
        (
            "Confirmed Discovery section was accurate and ready.",
            "Provided Section 2 (Name and brand): DeskFlow, deep navy blue & soft teal.",
        ),
        (
            "Confirmed Section 2 (Name and brand) was complete.",
            "Requested full implementation plan covering architecture, tenant isolation, AI feature/cost, testing, and submission deliverables.",
        ),
        (
            "Presented implementation plan and noted C2_Brief.docx, C2_Submission_Template.docx, and Design_Notes_Template.md were not yet in the folder.",
            "Approved the plan with adjustments (Flask + SQLite read-only, Owner overview vs Staff queue, local AI stand-in, Google Antigravity disclosure).",
        ),
        (
            "Built initial app.py, db.py, ai_helper.py, templates, style.css, tests, ai_test_set.csv, leak_test_log.txt, live screenshots, README.md, DESIGN_NOTES.md, and initial Submission_Report.docx.",
            "Performed manual browser checks for Tenant A Owner, Tenant B Owner, Tenant B Staff, and Tenant B AI helper, then requested final submission audit.",
        ),
        (
            "Final audit confirmed unmodified tenants.db/tenants.json, 0 secrets, valid 1280x920 screenshots, and flagged missing template files, missing real prompts, and missing manual check record.",
            "Copied the 3 original files into C2_Freelancer and requested updating the report with real prompts and manual checks.",
        ),
        (
            "Updated report with [TO COMPLETE] placeholders, manual verification results, and session prompts.",
            "Copied C2_Brief.docx, C2_Submission_Template.docx, and Design_Notes_Template.md into C2_Freelancer and requested exact template alignment.",
        ),
        (
            "Read all 3 official files directly; aligned DESIGN_NOTES.md headings, updated leak_test_log.txt, and populated Submission_Report.docx from the template.",
            "Submitted reviewer feedback requiring owner-only private_code visibility, 4 challenging AI test cases, bidirectional leak tests, clearing Q2/Q3/Section 5 for personal answers, and packaging C2_NikitaChauhan.zip.",
        ),
        (
            "Enforced owner-only private_code in db.py/app.py/templates; expanded ai_test_set.csv to 14 cases (10 PASS, 4 FAIL on edge cases); reran bidirectional leak tests (6/6 suite, 2/2 staff probes, 14/14 cross-tenant probes PASS); updated screenshots, README.md, DESIGN_NOTES.md, and Submission_Report.docx; packaged C2_NikitaChauhan.zip.",
            "Complete Learner ID, Q2, Q3, and Section 5 personally and refresh ZIP before final hand-in.",
        ),
    ]

    step_entries = []
    for idx, (ts, body_txt) in enumerate(prompts, 1):
        if idx - 1 < len(prompt_outcomes):
            came_back, changed = prompt_outcomes[idx - 1]
        else:
            came_back, changed = ("Processed prompt in Antigravity session.", "Proceeded to next step.")
        prefix = (
            "[Note: Initial folder C2_Freelancer creation and copying tenants.db/tenants.json occurred prior to this Antigravity conversation.]\n"
            if idx == 1
            else ""
        )
        step_entries.append((str(idx), f"{prefix}[{ts}]\n{body_txt}", came_back, changed))

    step_entries.append(
        (
            str(len(step_entries) + 1),
            "Manual browser verification performed by learner (outside Antigravity automated suite)",
            "Tenant A Owner viewed Maple Tutors desk/records; Tenant B Owner viewed Northwind Cafe desk/records/overview; Tenant B Staff viewed Northwind Cafe desk without Owner Overview; AI helper generated summary + draft reply for a Tenant B appointment-change request.",
            "Recorded manual checks separately from automated tests (6/6 suite, 2/2 staff probes, 14/14 bidirectional leak probes, 10/14 AI cases PASS).",
        )
    )

    for old_tr in step_trs[1:]:
        step_tbl.removeChild(old_tr)

    for num_str, prompt_txt, back_txt, next_txt in step_entries:
        tr = row_template.cloneNode(True)
        tcs = [n for n in tr.childNodes if n.nodeType == n.ELEMENT_NODE and n.tagName == "w:tc"]
        set_cell_text(dom, tcs[0], num_str)
        set_cell_text(dom, tcs[1], prompt_txt)
        set_cell_text(dom, tcs[2], back_txt)
        set_cell_text(dom, tcs[3], next_txt)
        step_tbl.appendChild(tr)

    # TBL #4: 3. Key results
    set_cell_text(dom, cells_of(4, 1)[2], "A")
    set_cell_text(dom, cells_of(4, 2)[2], "A-M448NJ")
    set_cell_text(dom, cells_of(4, 3)[2], "B-W9FFG8")
    set_cell_text(dom, cells_of(4, 4)[2], "PASS")
    set_cell_text(
        dom,
        cells_of(4, 5)[2],
        "Summarizes the selected customer's note and suggests a polite draft reply using a clearly labelled local rule-based stand-in (not a live LLM); tested on 14 cases (10 PASS, 4 challenging cases FAIL).",
    )
    set_cell_text(
        dom,
        cells_of(4, 6)[2],
        "$0.00 actual stand-in runtime cost; illustrative Gemini 3.1 Flash-Lite estimate: $0.0001875 USD per use (150 input tokens @ $0.25/1M + 100 output tokens @ $1.50/1M, ai.google.dev/gemini-api/docs/pricing read 2026-12-15)",
    )
    set_cell_text(dom, cells_of(4, 7)[2], "local database (tenants.db, SQLite read-only)")

    # TBL #5: Q1 (technical query/code evidence)
    set_cell_text(
        dom,
        cells_of(5, 0)[0],
        'columns = "id, tenant, customer, note, private_code" if include_private_code else "id, tenant, customer, note"  '
        '| SELECT {columns} FROM records WHERE id = ? AND tenant = ?  '
        '(in db.py, using session["tenant"] and include_private_code=(role == "owner"); list_records and get_tenant_overview likewise enforce WHERE tenant = ?).',
    )

    # TBL #6 (Q2), TBL #7 (Q3), and TBL #8 (Section 5) MUST be left for the learner to write personally!
    set_cell_text(
        dom,
        cells_of(6, 0)[0],
        "[TO COMPLETE BY LEARNER: Describe the hardest bug and how you found it in your own words.]",
    )
    set_cell_text(
        dom,
        cells_of(7, 0)[0],
        "[TO COMPLETE BY LEARNER: Describe what you would build next if you had one more week in your own words.]",
    )
    set_cell_text(
        dom,
        cells_of(8, 0)[0],
        "[TO COMPLETE BY LEARNER: Write 2-4 lines in your own words explaining what went wrong and what you did about it.]",
    )

    # TBL #10: 7. Files I am handing in
    for row_idx in range(1, 6):
        set_cell_text(dom, cells_of(10, row_idx)[0], "[x]")

    updated_xml = dom.toxml(encoding="utf-8")
    with zipfile.ZipFile(REPORT_DOCX, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, data in other_entries.items():
            zout.writestr(name, data)
        zout.writestr("word/document.xml", updated_xml)

    print(f"Updated {REPORT_DOCX.name} ({REPORT_DOCX.stat().st_size} bytes) with {len(step_entries)} step log rows")


if __name__ == "__main__":
    main()
