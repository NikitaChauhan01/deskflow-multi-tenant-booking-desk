"""DeskFlow Flask application with strict server-side tenant isolation."""

import hmac
import os
import secrets
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import ai_helper
import db

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("DESKFLOW_SECRET_KEY") or secrets.token_hex(32)


def get_configured_passcode() -> str:
    """Read the runtime passcode from the environment without storing secrets in files."""
    return os.environ.get("DESKFLOW_DEMO_PASSCODE", "")


def login_required(view):
    """Ensure the request has a valid authenticated tenant session."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_email") or not session.get("tenant") or not session.get("role"):
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


@app.route("/")
def index():
    if session.get("user_email") and session.get("tenant"):
        return redirect(url_for("requests_queue"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    configured_passcode = get_configured_passcode()
    passcode_ready = bool(configured_passcode)
    error = None

    if request.method == "POST":
        email = request.form.get("email", "").strip()
        passcode = request.form.get("passcode", "")

        if not passcode_ready:
            error = (
                "Server passcode is not configured. Set DESKFLOW_DEMO_PASSCODE in "
                "your environment before signing in."
            )
        else:
            user = db.get_user_by_email(email)
            pass_ok = hmac.compare_digest(passcode, configured_passcode)
            if user and pass_ok:
                session.clear()
                session["user_email"] = user["email"]
                session["tenant"] = user["tenant"]
                session["role"] = user["role"]
                return redirect(url_for("requests_queue"))
            error = "Invalid email or passcode."

    return render_template(
        "login.html",
        error=error,
        passcode_ready=passcode_ready,
    )


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("login"))


@app.route("/requests")
@login_required
def requests_queue():
    tenant_id = session["tenant"]
    role = session["role"]
    is_owner = role == "owner"
    search_query = request.args.get("q", "").strip()

    tenant_info = db.get_tenant_by_id(tenant_id)
    if not tenant_info:
        abort(403)

    records = db.list_records(
        tenant_id,
        search_query=search_query,
        include_private_code=is_owner,
    )
    overview = db.get_tenant_overview(tenant_id) if is_owner else None

    return render_template(
        "requests.html",
        tenant=tenant_info,
        role=role,
        is_owner=is_owner,
        records=records,
        search_query=search_query,
        overview=overview,
    )


@app.route("/requests/<record_id>")
@login_required
def request_detail(record_id: str):
    tenant_id = session["tenant"]
    role = session["role"]
    is_owner = role == "owner"

    tenant_info = db.get_tenant_by_id(tenant_id)
    record = db.get_record_by_id(
        tenant_id,
        record_id,
        include_private_code=is_owner,
    )
    if not tenant_info or not record:
        abort(404)

    return render_template(
        "detail.html",
        tenant=tenant_info,
        role=role,
        is_owner=is_owner,
        record=record,
        ai_result=None,
    )


@app.route("/requests/<record_id>/ai-helper", methods=["POST"])
@login_required
def request_ai_helper(record_id: str):
    tenant_id = session["tenant"]
    role = session["role"]
    is_owner = role == "owner"

    tenant_info = db.get_tenant_by_id(tenant_id)
    record = db.get_record_by_id(
        tenant_id,
        record_id,
        include_private_code=is_owner,
    )
    if not tenant_info or not record:
        abort(404)

    # Only pass note, customer label, and business name; never pass private_code.
    ai_result = ai_helper.analyze_request(
        note=record["note"],
        customer=record["customer"],
        business_name=tenant_info["name"],
    )

    return render_template(
        "detail.html",
        tenant=tenant_info,
        role=role,
        is_owner=is_owner,
        record=record,
        ai_result=ai_result,
    )


@app.errorhandler(404)
def not_found(_err):
    return (
        render_template(
            "error.html",
            code=404,
            title="Record Not Available",
            message="The requested record was not found in your assigned tenant workspace.",
        ),
        404,
    )


@app.errorhandler(403)
def forbidden(_err):
    return (
        render_template(
            "error.html",
            code=403,
            title="Access Restricted",
            message="You do not have permission to access that resource.",
        ),
        403,
    )


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="127.0.0.1", port=port, debug=False)
