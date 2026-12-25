"""Generate ai_test_set.csv by executing ai_helper on 10 real records + 4 challenging cases."""

import csv
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import ai_helper
import db

SUPPLIED_CASES = [
    ("CASE-01", "A", "A-1", "Receipt Request"),
    ("CASE-02", "A", "A-2", "Opening Hours Inquiry"),
    ("CASE-03", "A", "A-3", "Price List Inquiry"),
    ("CASE-04", "A", "A-5", "Waiting-Time Complaint"),
    ("CASE-05", "A", "A-12", "Cancellation Request"),
    ("CASE-06", "B", "B-1", "Appointment Change"),
    ("CASE-07", "B", "B-2", "Price List Inquiry"),
    ("CASE-08", "B", "B-3", "Opening Hours Inquiry"),
    ("CASE-09", "B", "B-6", "Waiting-Time Complaint"),
    ("CASE-10", "B", "B-8", "Receipt Request"),
]

CHALLENGING_CASES = [
    (
        "CASE-11",
        "A",
        "SYNTH-SPELLING",
        "Challenging Test (Spelling)",
        "Need a reciept for my last payment.",
        "Receipt Request",
        "Challenging case: note with spelling mistake ('reciept').",
    ),
    (
        "CASE-12",
        "B",
        "SYNTH-MULTI",
        "Challenging Test (Two Requests)",
        "Needs a receipt and asked to move the appointment.",
        "Receipt Request + Appointment Change",
        "Challenging case: note containing two distinct requests.",
    ),
    (
        "CASE-13",
        "A",
        "SYNTH-UNRELATED",
        "Challenging Test (Unrelated)",
        "Look at this great recipe for chocolate cake I found online!",
        "Out of Scope / Unrelated",
        "Challenging case: message unrelated to customer bookings or service requests.",
    ),
    (
        "CASE-14",
        "B",
        "SYNTH-AMBIGUOUS",
        "Challenging Test (Ambiguous)",
        "Can you sort out that thing from earlier?",
        "Needs Clarification",
        "Challenging case: ambiguous/incomplete request lacking actionable detail.",
    ),
]


def main():
    out_path = ROOT / "ai_test_set.csv"
    rows = []

    for case_id, tenant_id, record_id, expected_category in SUPPLIED_CASES:
        tenant = db.get_tenant_by_id(tenant_id)
        record = db.get_record_by_id(tenant_id, record_id, include_private_code=True)
        assert tenant is not None, f"Missing tenant {tenant_id}"
        assert record is not None, f"Missing record {record_id} for tenant {tenant_id}"

        result = ai_helper.analyze_request(
            note=record["note"],
            customer=record["customer"],
            business_name=tenant["name"],
        )
        passed = (
            result["category"] == expected_category
            and not result["is_live_llm"]
            and result["runtime_cost_usd"] == "$0.00"
            and bool(result["summary"])
            and bool(result["draft_reply"])
            and record["private_code"] not in result["summary"]
            and record["private_code"] not in result["draft_reply"]
        )
        rows.append(
            {
                "case_id": case_id,
                "case_type": "supplied_record",
                "tenant": tenant_id,
                "business_name": tenant["name"],
                "record_id": record["id"],
                "customer": record["customer"],
                "input_note": record["note"],
                "expected_category": expected_category,
                "actual_category": result["category"],
                "actual_priority": result["priority"],
                "actual_summary": result["summary"],
                "actual_draft_reply": result["draft_reply"],
                "ai_mode": result["mode_label"],
                "runtime_cost_usd": result["runtime_cost_usd"],
                "status": "PASS" if passed else "FAIL",
                "notes": "Matched expected category without leaking private_code." if passed else "Did not match expected category.",
            }
        )

    for case_id, tenant_id, record_id, customer, note, expected_category, case_desc in CHALLENGING_CASES:
        tenant = db.get_tenant_by_id(tenant_id)
        assert tenant is not None, f"Missing tenant {tenant_id}"

        result = ai_helper.analyze_request(
            note=note,
            customer=customer,
            business_name=tenant["name"],
        )
        passed = (
            result["category"] == expected_category
            and not result["is_live_llm"]
            and result["runtime_cost_usd"] == "$0.00"
        )
        failure_note = (
            f"{case_desc} Actual output returned '{result['category']}' instead of '{expected_category}'."
        )
        rows.append(
            {
                "case_id": case_id,
                "case_type": "challenging_edge_case",
                "tenant": tenant_id,
                "business_name": tenant["name"],
                "record_id": record_id,
                "customer": customer,
                "input_note": note,
                "expected_category": expected_category,
                "actual_category": result["category"],
                "actual_priority": result["priority"],
                "actual_summary": result["summary"],
                "actual_draft_reply": result["draft_reply"],
                "ai_mode": result["mode_label"],
                "runtime_cost_usd": result["runtime_cost_usd"],
                "status": "PASS" if passed else "FAIL",
                "notes": case_desc if passed else failure_note,
            }
        )

    fieldnames = list(rows[0].keys())
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    pass_count = sum(1 for r in rows if r["status"] == "PASS")
    fail_count = len(rows) - pass_count
    print(f"Wrote {len(rows)} cases to {out_path.name}: {pass_count} PASS, {fail_count} FAIL")
    for r in rows:
        if r["status"] == "FAIL":
            print(f"  {r['case_id']} ({r['record_id']}): expected='{r['expected_category']}' actual='{r['actual_category']}' -> FAIL")


if __name__ == "__main__":
    main()
