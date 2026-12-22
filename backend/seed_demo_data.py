"""
GitMetrics - Curated Demo Data Ingestion Tool (seed_demo_data.py)

Ingests a curated set of public GitHub repositories and associates them strictly
with the demo user account.

This command is explicit and must be run intentionally by the owner;
it NEVER runs automatically on API startup.

Features:
  - Strict Per-User Isolation: Imported repositories are linked exclusively to the
    demo user via repository_owners. Other users will not see these repositories.
  - Reuses Core Collector: Uses existing GitHubCollector without duplicating ingestion
    or metrics calculation logic.
  - Idempotent: Checks if the repository is already ingested or owned by the demo user
    and safely skips already-handled repositories.
  - Rate-Limit Aware: Supports optional GITHUB_TOKEN for 5,000 req/hr (unauthenticated
    GitHub API is limited to 60 req/hr).

Usage:
  # 1. Ensure demo user exists
  python -m backend.create_demo_user

  # 2. Seed demo repositories (uses DEMO_ACCOUNT_EMAIL by default)
  python -m backend.seed_demo_data

  # Optional CLI overrides:
  python -m backend.seed_demo_data --email=demo@example.com --max-prs=10
"""

import os
import sys
import argparse
from typing import List, Optional

from backend.db import Database
from backend.collector import GitHubCollector

DEFAULT_CURATED_REPOS = [
    "octocat/Hello-World",
    "expressjs/express",
    "pallets/flask",
]


def seed_demo_repositories(
    demo_email: Optional[str] = None,
    target_repos: Optional[List[str]] = None,
    max_prs: int = 15,
    max_issues: int = 25,
    db: Optional[Database] = None,
    collector_instance: Optional[GitHubCollector] = None,
) -> List[dict]:
    """
    Idempotently imports curated public GitHub repositories and associates them
    strictly with the demo account.
    """
    email = (demo_email or os.getenv("DEMO_ACCOUNT_EMAIL", "")).strip().lower()
    if not email:
        raise ValueError("Demo user email must be provided via DEMO_ACCOUNT_EMAIL or --email argument.")

    database = db or Database()
    database.ensure_users_table()
    database.ensure_repository_ownership()
    database.ensure_configured_repositories()

    # Verify that demo user exists
    user = database.fetch_one(
        "SELECT id, full_name, email FROM users WHERE email = %s;",
        (email,)
    )
    if not user:
        raise ValueError(
            f"Demo user '{email}' does not exist. "
            "Please run 'python -m backend.create_demo_user' first."
        )

    demo_user_id = user["id"]
    print(f"\n==================================================")
    print(f"GitMetrics Demo Data Seeder")
    print(f"Target User: {user['full_name']} <{user['email']}> (ID: {demo_user_id})")
    print(f"==================================================")

    repos_to_process = target_repos or DEFAULT_CURATED_REPOS
    collector = collector_instance or GitHubCollector(db=database)

    processed_results = []

    for repo_full_name in repos_to_process:
        repo_full_name = repo_full_name.strip()
        if "/" not in repo_full_name:
            print(f"[SKIP] Invalid repository name: '{repo_full_name}'. Format must be 'owner/repo'.")
            continue

        owner, repo_name = repo_full_name.split("/", 1)

        # 1. Check if repository already exists in database
        existing_repo = database.fetch_one(
            "SELECT id, owner, name, full_name FROM repositories WHERE LOWER(full_name) = LOWER(%s);",
            (repo_full_name,)
        )

        if existing_repo:
            repo_id = existing_repo["id"]
            # 2. Check if already owned by this demo user
            is_owned = database.fetch_one(
                "SELECT 1 FROM repository_owners WHERE user_id = %s AND repository_id = %s;",
                (demo_user_id, repo_id)
            )
            if is_owned:
                print(f"[SKIP] Repository '{repo_full_name}' is already imported and owned by demo user.")
                processed_results.append({
                    "repository": existing_repo["full_name"],
                    "status": "already_owned",
                    "repo_id": repo_id,
                })
                continue

            # Exists in DB from another context; link to demo user idempotently
            database.execute(
                "INSERT INTO configured_repositories (repository_id) VALUES (%s) ON CONFLICT (repository_id) DO NOTHING;",
                (repo_id,)
            )
            database.execute(
                """
                INSERT INTO repository_owners (user_id, repository_id)
                VALUES (%s, %s)
                ON CONFLICT (user_id, repository_id) DO NOTHING;
                """,
                (demo_user_id, repo_id)
            )
            print(f"[SUCCESS] Repository '{repo_full_name}' was already cached; linked to demo user.")
            processed_results.append({
                "repository": existing_repo["full_name"],
                "status": "linked_existing",
                "repo_id": repo_id,
            })
            continue

        # 3. New repository: Collect from GitHub using standard collector
        print(f"\n--> Ingesting new repository from GitHub: {repo_full_name}...")
        try:
            result = collector.collect_single_repo(
                owner=owner,
                repo=repo_name,
                max_prs=max_prs,
                max_issues=max_issues,
            )
        except Exception as e:
            print(f"[ERROR] Failed to ingest '{repo_full_name}': {e}")
            continue

        created_repo = database.fetch_one(
            "SELECT id, full_name FROM repositories WHERE LOWER(full_name) = LOWER(%s);",
            (repo_full_name,)
        )
        if not created_repo:
            print(f"[ERROR] Repository '{repo_full_name}' could not be located in database after ingestion.")
            continue

        repo_id = created_repo["id"]

        # Ensure repository is in configured_repositories and repository_owners for demo user
        database.execute(
            "INSERT INTO configured_repositories (repository_id) VALUES (%s) ON CONFLICT (repository_id) DO NOTHING;",
            (repo_id,)
        )
        database.execute(
            """
            INSERT INTO repository_owners (user_id, repository_id)
            VALUES (%s, %s)
            ON CONFLICT (user_id, repository_id) DO NOTHING;
            """,
            (demo_user_id, repo_id)
        )

        print(
            f"[SUCCESS] Ingested and linked '{repo_full_name}' to demo user "
            f"({result.get('prs_count', 0)} PRs, {result.get('issues_count', 0)} issues)."
        )
        processed_results.append({
            "repository": repo_full_name,
            "status": "ingested_and_linked",
            "repo_id": repo_id,
            "prs_count": result.get("prs_count", 0),
            "issues_count": result.get("issues_count", 0),
        })

    print(f"\n==================================================")
    print(f"Demo data seeding complete for user: {email}")
    print(f"Total processed: {len(processed_results)}")
    print(f"==================================================\n")
    return processed_results


def main():
    parser = argparse.ArgumentParser(description="GitMetrics Curated Demo Data Seeder")
    parser.add_argument("--email", help="Target demo user email (defaults to DEMO_ACCOUNT_EMAIL env var)")
    parser.add_argument("--repos", help="Comma-separated list of 'owner/repo' strings to import")
    parser.add_argument("--max-prs", type=int, default=15, help="Maximum pull requests to ingest per repo")
    parser.add_argument("--max-issues", type=int, default=25, help="Maximum issues to ingest per repo")

    args = parser.parse_args()

    custom_repos = [r.strip() for r in args.repos.split(",") if r.strip()] if args.repos else None

    try:
        seed_demo_repositories(
            demo_email=args.email,
            target_repos=custom_repos,
            max_prs=args.max_prs,
            max_issues=args.max_issues,
        )
        sys.exit(0)
    except Exception as e:
        print(f"[DEMO SEED ERROR] {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
