"""Read-only SQLite data access layer for DeskFlow with mandatory tenant scoping."""

from pathlib import Path
import sqlite3

DB_PATH = Path(__file__).resolve().parent / "tenants.db"


def get_connection() -> sqlite3.Connection:
    """Open tenants.db in strict read-only mode so supplied data cannot be altered."""
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def get_user_by_email(email: str):
    """Look up a user account during authentication."""
    normalized = (email or "").strip().lower()
    if not normalized:
        return None
    with get_connection() as conn:
        row = conn.execute(
            "SELECT email, tenant, role FROM users WHERE LOWER(email) = ?",
            (normalized,),
        ).fetchone()
    return dict(row) if row else None


def get_tenant_by_id(tenant_id: str):
    """Fetch a single tenant's metadata scoped to the authenticated tenant ID."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT tenant, name FROM tenants WHERE tenant = ?",
            (tenant_id,),
        ).fetchone()
    return dict(row) if row else None


def list_records(tenant_id: str, search_query: str = "", include_private_code: bool = False):
    """List or search records strictly restricted to the authenticated tenant ID.

    private_code is selected only when include_private_code is True (owner role).
    """
    query = (search_query or "").strip()
    columns = "id, tenant, customer, note, private_code" if include_private_code else "id, tenant, customer, note"
    with get_connection() as conn:
        if query:
            like_pattern = f"%{query}%"
            rows = conn.execute(
                f"""
                SELECT {columns}
                FROM records
                WHERE tenant = ?
                  AND (id LIKE ? OR customer LIKE ? OR note LIKE ?)
                ORDER BY id
                """,
                (tenant_id, like_pattern, like_pattern, like_pattern),
            ).fetchall()
        else:
            rows = conn.execute(
                f"""
                SELECT {columns}
                FROM records
                WHERE tenant = ?
                ORDER BY id
                """,
                (tenant_id,),
            ).fetchall()
    return [dict(r) for r in rows]


def get_record_by_id(tenant_id: str, record_id: str, include_private_code: bool = False):
    """Fetch one record only if it belongs to the authenticated tenant ID.

    private_code is selected only when include_private_code is True (owner role).
    """
    columns = "id, tenant, customer, note, private_code" if include_private_code else "id, tenant, customer, note"
    with get_connection() as conn:
        row = conn.execute(
            f"""
            SELECT {columns}
            FROM records
            WHERE id = ? AND tenant = ?
            """,
            (record_id, tenant_id),
        ).fetchone()
    return dict(row) if row else None


def get_tenant_overview(tenant_id: str):
    """Return aggregate record counts for the authenticated tenant (owner overview)."""
    with get_connection() as conn:
        total_row = conn.execute(
            "SELECT COUNT(*) AS total FROM records WHERE tenant = ?",
            (tenant_id,),
        ).fetchone()
        breakdown_rows = conn.execute(
            """
            SELECT note, COUNT(*) AS count
            FROM records
            WHERE tenant = ?
            GROUP BY note
            ORDER BY count DESC, note ASC
            """,
            (tenant_id,),
        ).fetchall()
    return {
        "total_records": total_row["total"] if total_row else 0,
        "by_note": [dict(r) for r in breakdown_rows],
    }
