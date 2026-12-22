"""Idempotent, insert-only demo account and workspace seeder.

Creates the demo user (if missing) with a non-deliverable email and an unusable
random password hash, and links it to the 5 canonical demo repositories via
`repository_owners` using `ON CONFLICT DO NOTHING`. Never updates or deletes
existing rows and never prints credentials or hashes.
"""

import os
import secrets
from typing import Dict, List, Optional

from backend.db import Database
from backend.passwords import hash_password


DEFAULT_DEMO_EMAIL = "demo@gitmetrics.invalid"
DEFAULT_DEMO_NAME = "Demo User"

DEMO_REPOSITORIES: List[Dict[str, object]] = [
    {
        "id": 1001,
        "owner": "devpulse-org",
        "name": "Backend-API",
        "full_name": "devpulse-org/Backend-API",
    },
    {
        "id": 1002,
        "owner": "devpulse-org",
        "name": "Payments-Service",
        "full_name": "devpulse-org/Payments-Service",
    },
    {
        "id": 458364565,
        "owner": "github",
        "name": "advisory-database",
        "full_name": "github/advisory-database",
    },
    {
        "id": 1028069336,
        "owner": "interviewstreet",
        "name": "hiring-agent",
        "full_name": "interviewstreet/hiring-agent",
    },
    {
        "id": 1296269,
        "owner": "octocat",
        "name": "Hello-World",
        "full_name": "octocat/Hello-World",
    },
]


def _count_table(cursor, table: str) -> int:
    cursor.execute(f"SELECT COUNT(*) FROM {table};")
    return int(cursor.fetchone()[0])


def seed_demo(db: Optional[Database] = None) -> dict:
    database = db or Database()
    email = os.getenv("DEMO_ACCOUNT_EMAIL", DEFAULT_DEMO_EMAIL).strip().lower()
    full_name = os.getenv("DEMO_ACCOUNT_NAME", DEFAULT_DEMO_NAME).strip() or DEFAULT_DEMO_NAME

    if not email.endswith(".invalid") and not os.getenv("DEMO_ACCOUNT_EMAIL"):
        email = DEFAULT_DEMO_EMAIL

    prev_autocommit = database.conn.autocommit
    database.conn.autocommit = False
    cursor = database.conn.cursor()
    try:
        before_counts = {
            "users": _count_table(cursor, "users"),
            "repositories": _count_table(cursor, "repositories"),
            "repository_owners": _count_table(cursor, "repository_owners"),
            "configured_repositories": _count_table(cursor, "configured_repositories"),
        }

        cursor.execute(
            "SELECT id, is_demo FROM users WHERE email = %s;",
            (email,),
        )
        existing = cursor.fetchone()

        if existing:
            user_id = int(existing[0])
            if not bool(existing[1]):
                raise RuntimeError(
                    f"Existing account for {email} is not marked is_demo=TRUE; refusing to modify it."
                )
            created = False
        else:
            unusable_password_hash = hash_password(secrets.token_urlsafe(48))
            cursor.execute(
                """
                INSERT INTO users (full_name, email, password_hash, is_demo)
                VALUES (%s, %s, %s, TRUE)
                ON CONFLICT (email) DO NOTHING
                RETURNING id;
                """,
                (full_name, email, unusable_password_hash),
            )
            inserted = cursor.fetchone()
            if inserted:
                user_id = int(inserted[0])
                created = True
            else:
                cursor.execute("SELECT id, is_demo FROM users WHERE email = %s;", (email,))
                row = cursor.fetchone()
                if not row or not bool(row[1]):
                    raise RuntimeError(f"Could not verify demo account for {email}.")
                user_id = int(row[0])
                created = False

        linked_repos: List[str] = []
        missing_repos: List[str] = []
        links_inserted = 0

        for repo in DEMO_REPOSITORIES:
            cursor.execute(
                "SELECT id, full_name FROM repositories WHERE LOWER(full_name) = LOWER(%s);",
                (repo["full_name"],),
            )
            repo_row = cursor.fetchone()
            if not repo_row:
                missing_repos.append(str(repo["full_name"]))
                continue
            repo_id = int(repo_row[0])
            linked_repos.append(str(repo_row[1]))

            cursor.execute(
                """
                INSERT INTO configured_repositories (repository_id)
                VALUES (%s)
                ON CONFLICT (repository_id) DO NOTHING;
                """,
                (repo_id,),
            )
            cursor.execute(
                """
                INSERT INTO repository_owners (user_id, repository_id)
                VALUES (%s, %s)
                ON CONFLICT (user_id, repository_id) DO NOTHING;
                """,
                (user_id, repo_id),
            )
            links_inserted += cursor.rowcount

        after_counts = {
            "users": _count_table(cursor, "users"),
            "repositories": _count_table(cursor, "repositories"),
            "repository_owners": _count_table(cursor, "repository_owners"),
            "configured_repositories": _count_table(cursor, "configured_repositories"),
        }

        if missing_repos:
            raise RuntimeError(
                "Missing required demo repositories in database: " + ", ".join(missing_repos)
            )

        database.conn.commit()
    except Exception:
        database.conn.rollback()
        raise
    finally:
        cursor.close()
        database.conn.autocommit = prev_autocommit

    print(f"[DEMO SEED] {'Created' if created else 'Verified existing'} demo user: {email} (id={user_id})")
    print(f"[DEMO SEED] Linked {len(linked_repos)} repositories ({links_inserted} new ownership rows inserted).")
    print("[DEMO SEED] Before/after counts:")
    for table in ("users", "repositories", "repository_owners", "configured_repositories"):
        print(f"  {table}: {before_counts[table]} -> {after_counts[table]}")
    print("[DEMO SEED] No existing rows were updated or deleted.")
    return {
        "id": user_id,
        "email": email,
        "created": created,
        "repository_count": len(linked_repos),
        "links_inserted": links_inserted,
        "before_counts": before_counts,
        "after_counts": after_counts,
    }


def main():
    try:
        seed_demo()
    except Exception as error:
        print(f"[DEMO SEED ERROR] {error}")
        raise


if __name__ == "__main__":
    main()
