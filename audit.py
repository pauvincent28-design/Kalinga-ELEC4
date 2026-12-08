"""Audit log helpers. Entries are only ever added, never edited or deleted."""
from flask import g

from db import get_db

# Personal details are not copied into the log. Only the fact that they changed.
PRIVATE_FIELDS = {"first_name", "middle_name", "last_name", "birth_date", "address",
                  "contact_number"}


def record(action, entity, entity_id=None, details="", username=None):
    user = g.get("user")
    db = get_db()
    db.execute(
        "INSERT INTO audit_log (user_id, username, action, entity, entity_id, details)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (user.id if user else None, username if username is not None
         else (user.username if user else ""), action, entity, entity_id, details[:600]))
    db.commit()


def changes(old, new, fields):
    """Describe what differs between two records, hiding personal values."""
    parts = []
    for field in fields:
        before, after = old.field(field), new.field(field)
        if before != after:
            if field in PRIVATE_FIELDS:
                parts.append(f"{field} changed")
            else:
                parts.append(f"{field}: {before or 'empty'} -> {after or 'empty'}")
    return "; ".join(parts) or "no field changed"


def page(entity="", page_number=1, per_page=25):
    where, params = "", []
    if entity:
        where, params = " WHERE entity = ?", [entity]
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM audit_log" + where, params).fetchone()[0]
    pages = max(1, -(-total // per_page))
    page_number = min(max(page_number, 1), pages)
    rows = db.execute(
        "SELECT * FROM audit_log" + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
        params + [per_page, (page_number - 1) * per_page]).fetchall()
    return {"items": [dict(r) for r in rows], "total": total, "page": page_number,
            "pages": pages}
