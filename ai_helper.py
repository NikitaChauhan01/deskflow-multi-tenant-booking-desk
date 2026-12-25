"""Local rule-based AI stand-in for DeskFlow.

Clearly disclosed as a deterministic local stand-in (not a live LLM).
Makes no external API calls and incurs $0.00 runtime API cost.
"""

from dataclasses import asdict, dataclass


@dataclass
class AIHelperResult:
    category: str
    priority: str
    summary: str
    draft_reply: str
    mode_label: str
    is_live_llm: bool
    runtime_cost_usd: str


_RULES = [
    (
        ("receipt",),
        "Receipt Request",
        "Standard",
        "Customer is requesting a copy of their payment receipt.",
        (
            "Hello {customer}, thank you for contacting {business}. "
            "We have received your request for a receipt and will prepare "
            "and send a copy to you shortly. Please let us know if you need "
            "any additional billing details."
        ),
    ),
    (
        ("opening hours", "hours"),
        "Opening Hours Inquiry",
        "Standard",
        "Customer is asking about the business's operating hours.",
        (
            "Hello {customer}, thank you for reaching out to {business}. "
            "We are happy to share our current opening hours with you. "
            "Please let us know which day you plan to visit or book so we can "
            "assist you further."
        ),
    ),
    (
        ("price list", "pricing", "price"),
        "Price List Inquiry",
        "Standard",
        "Customer would like information on current service pricing.",
        (
            "Hello {customer}, thank you for your interest in {business}. "
            "We are glad to share our current price list and service options "
            "with you. Please reply if you would like help choosing the best "
            "option for your needs."
        ),
    ),
    (
        ("waiting time", "complained", "wait"),
        "Waiting-Time Complaint",
        "High",
        "Customer reported dissatisfaction with waiting time and needs prompt follow-up.",
        (
            "Hello {customer}, thank you for letting {business} know about your "
            "experience. We sincerely apologize for the longer-than-expected wait "
            "and appreciate your patience. A team member is reviewing your visit "
            "so we can make this right."
        ),
    ),
    (
        ("move the appointment", "reschedule", "appointment"),
        "Appointment Change",
        "Medium",
        "Customer wants to reschedule an existing appointment.",
        (
            "Hello {customer}, thank you for contacting {business}. "
            "We would be glad to help move your appointment to a more convenient "
            "time. Please share two or three time slots that work for you and "
            "we will confirm the update."
        ),
    ),
    (
        ("cancel",),
        "Cancellation Request",
        "Medium",
        "Customer intends to cancel an upcoming booking for next week.",
        (
            "Hello {customer}, thank you for letting {business} know in advance. "
            "We have noted your cancellation request and will update your booking "
            "accordingly. Please reach out anytime if you would like to rebook later."
        ),
    ),
]


def analyze_request(note: str, customer: str, business_name: str) -> dict:
    """Summarize a customer note and suggest a polite draft reply without live LLM calls.

    Note: private_code is intentionally never passed to this function.
    """
    normalized_note = (note or "").strip().lower()
    safe_customer = (customer or "Customer").strip()
    safe_business = (business_name or "our team").strip()

    for keywords, category, priority, summary, template in _RULES:
        if any(kw in normalized_note for kw in keywords):
            return asdict(
                AIHelperResult(
                    category=category,
                    priority=priority,
                    summary=summary,
                    draft_reply=template.format(
                        customer=safe_customer, business=safe_business
                    ),
                    mode_label="Local Rule-Based Stand-In (Not a Live LLM)",
                    is_live_llm=False,
                    runtime_cost_usd="$0.00",
                )
            )

    clean_note = (note or "No note provided.").strip()
    return asdict(
        AIHelperResult(
            category="General Request",
            priority="Standard",
            summary=f"General customer request noted: {clean_note}",
            draft_reply=(
                f"Hello {safe_customer}, thank you for contacting {safe_business}. "
                "We have received your message and a team member will follow up with "
                "you shortly."
            ),
            mode_label="Local Rule-Based Stand-In (Not a Live LLM)",
            is_live_llm=False,
            runtime_cost_usd="$0.00",
        )
    )
