"""Insert-only demo account provisioning helper.

Creates the demo user if missing with an unusable random password hash.
Never updates or deletes existing rows, and never reads or prints passwords.
"""

import os
import sys
import secrets
from typing import Optional, Dict, Any

from backend.db import Database
from backend.passwords import hash_password


DEFAULT_DEMO_EMAIL = "demo@gitmetrics.invalid"
DEFAULT_DEMO_NAME = "Demo User"


def ensure_demo_user(
    email: Optional[str] = None,
    password: Optional[str] = None,
    full_name: Optional[str] = None,
    db: Optional[Database] = None,
) -> Dict[str, Any]:
    raw_email = (email or os.getenv("DEMO_ACCOUNT_EMAIL", DEFAULT_DEMO_EMAIL)).strip().lower()
    raw_name = (full_name or os.getenv("DEMO_ACCOUNT_NAME", DEFAULT_DEMO_NAME)).strip() or DEFAULT_DEMO_NAME

    database = db or Database()

    existing = database.fetch_one(
        "SELECT id, full_name, email, is_demo FROM users WHERE email = %s;",
        (raw_email,),
    )
    if existing:
        if not bool(existing.get("is_demo")):
            raise RuntimeError(
                f"Existing account for {raw_email} is not marked is_demo=TRUE; refusing to modify it."
            )
        print(f"[DEMO USER] Existing demo account verified: {raw_email} (id: {existing['id']})")
        return {
            "id": existing["id"],
            "email": existing["email"],
            "full_name": existing["full_name"],
            "created": False,
        }

    unusable_password_hash = hash_password(secrets.token_urlsafe(48))
    database.execute(
        """
        INSERT INTO users (full_name, email, password_hash, is_demo)
        VALUES (%s, %s, %s, TRUE)
        ON CONFLICT (email) DO NOTHING;
        """,
        (raw_name, raw_email, unusable_password_hash),
    )
    created = database.fetch_one(
        "SELECT id, full_name, email, is_demo FROM users WHERE email = %s;",
        (raw_email,),
    )
    if not created or not bool(created.get("is_demo")):
        raise RuntimeError("Failed to verify demo user in database after insertion.")
    print(f"[DEMO USER] Created demo user: {created['email']} (id: {created['id']})")
    return {
        "id": created["id"],
        "email": created["email"],
        "full_name": created["full_name"],
        "created": True,
    }


def main():
    try:
        user = ensure_demo_user()
        print(f"[DEMO USER] Ready. User ID: {user['id']}, Email: {user['email']}")
        sys.exit(0)
    except Exception as error:
        print(f"[DEMO USER ERROR] {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
