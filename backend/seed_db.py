"""
GitMetrics - Sample Data Seeder (seed_db.py)

Populates realistic engineering activity data into PostgreSQL database
so metrics, SQL queries, FastAPI REST endpoints, and React frontend can be tested instantly.
"""

from .db import Database
from datetime import datetime, timedelta

def seed():
    print("[SEED] Connecting to PostgreSQL database...")
    db = Database()
    db.init_schema()

    print("[SEED] Inserting sample developers...")
    developers = [
        {"id": 101, "login": "alex_dev", "avatar_url": "https://github.com/alex_dev.png", "html_url": "https://github.com/alex_dev"},
        {"id": 102, "login": "sarah_reviewer", "avatar_url": "https://github.com/sarah_reviewer.png", "html_url": "https://github.com/sarah_reviewer"},
        {"id": 103, "login": "chen_lead", "avatar_url": "https://github.com/chen_lead.png", "html_url": "https://github.com/chen_lead"},
        {"id": 104, "login": "maya_backend", "avatar_url": "https://github.com/maya_backend.png", "html_url": "https://github.com/maya_backend"},
        {"id": 105, "login": "octocat", "avatar_url": "https://github.com/octocat.png", "html_url": "https://github.com/octocat"},
    ]
    for d in developers:
        db.upsert_developer(d)

    print("[SEED] Inserting sample repositories...")
    repos = [
        {
            "id": 1001,
            "owner": "devpulse-org",
            "name": "Backend-API",
            "full_name": "devpulse-org/Backend-API",
            "description": "Core REST API microservices engine",
            "url": "https://github.com/devpulse-org/Backend-API"
        },
        {
            "id": 1002,
            "owner": "devpulse-org",
            "name": "Payments-Service",
            "full_name": "devpulse-org/Payments-Service",
            "description": "Payment processing & Stripe integration",
            "url": "https://github.com/devpulse-org/Payments-Service"
        }
    ]
    for r in repos:
        db.upsert_repository(r)

    now = datetime.utcnow()

    print("[SEED] Inserting sample Pull Requests & Reviews...")
    # Rep 1: Backend-API (Faster review & cycle times)
    pr_data = [
        # (id, repo_id, num, title, author_id, state, created_days_ago, review_hours_later, merge_hours_later)
        (2001, 1001, 1, "feat: Add JWT authentication middleware", 101, "closed", 10, 4, 18),
        (2002, 1001, 2, "fix: Resolve database connection leak on retry", 104, "closed", 9, 2, 6),
        (2003, 1001, 3, "refactor: Optimize SQL query joins for user lookup", 103, "closed", 7, 5, 24),
        (2004, 1001, 4, "feat: Add health check endpoint", 101, "closed", 5, 1, 3),
        (2005, 1001, 5, "docs: Update API specification swagger docs", 105, "open", 2, 8, None),

        # Rep 2: Payments-Service (Higher cycle time due to review bottlenecks)
        (2006, 1002, 101, "feat: Implement Stripe webhook handler", 104, "closed", 14, 48, 96),
        (2007, 1002, 102, "fix: Prevent double charge on payment timeout", 101, "closed", 12, 36, 72),
        (2008, 1002, 103, "feat: Add multi-currency support (EUR, GBP)", 103, "closed", 8, 24, 60),
        (2009, 1002, 104, "security: Audit dependency vulnerabilities", 102, "closed", 4, 12, 30),
        (2010, 1002, 105, "fix: Handle refunded transaction events", 104, "open", 1, None, None),
    ]

    for pr_id, repo_id, num, title, author_id, state, created_days_ago, rev_hrs, merge_hrs in pr_data:
        created_at = (now - timedelta(days=created_days_ago)).isoformat() + "Z"
        closed_at = (now - timedelta(days=created_days_ago) + timedelta(hours=merge_hrs)).isoformat() + "Z" if merge_hrs else None
        merged_at = closed_at if state == "closed" else None
        first_rev_at = (now - timedelta(days=created_days_ago) + timedelta(hours=rev_hrs)).isoformat() + "Z" if rev_hrs else None

        pr_rec = {
            "id": pr_id,
            "repo_id": repo_id,
            "number": num,
            "title": title,
            "author_id": author_id,
            "state": state,
            "created_at": created_at,
            "updated_at": created_at,
            "closed_at": closed_at,
            "merged_at": merged_at,
            "first_reviewed_at": first_rev_at
        }
        db.upsert_pull_request(pr_rec)

        if first_rev_at:
            rev_rec = {
                "id": pr_id + 5000,
                "pr_id": pr_id,
                "reviewer_id": 102 if author_id != 102 else 103,
                "state": "APPROVED",
                "submitted_at": first_rev_at
            }
            db.upsert_review(rev_rec)

    print("[SEED] Inserting sample Issues...")
    issue_data = [
        # (id, repo_id, num, title, author_id, state, created_days_ago, closed_hours_later)
        (3001, 1001, 10, "Bug: High CPU usage under load", 105, "closed", 15, 12),
        (3002, 1001, 11, "Feature Request: Export audit logs to CSV", 101, "closed", 11, 48),
        (3003, 1001, 12, "Bug: CORS header missing on error response", 104, "open", 3, None),
        (3004, 1002, 201, "Bug: Stripe webhook signature verification fails", 102, "closed", 16, 72),
        (3005, 1002, 202, "Feature Request: Add PayPal checkout support", 103, "open", 5, None),
    ]

    for iss_id, repo_id, num, title, author_id, state, created_days_ago, closed_hrs in issue_data:
        created_at = (now - timedelta(days=created_days_ago)).isoformat() + "Z"
        closed_at = (now - timedelta(days=created_days_ago) + timedelta(hours=closed_hrs)).isoformat() + "Z" if closed_hrs else None

        iss_rec = {
            "id": iss_id,
            "repo_id": repo_id,
            "number": num,
            "title": title,
            "author_id": author_id,
            "state": state,
            "created_at": created_at,
            "closed_at": closed_at,
            "is_pull_request": False
        }
        db.upsert_issue(iss_rec)

    db.close()
    print("[SEED SUCCESS] PostgreSQL database populated with engineering activity sample data!")

if __name__ == "__main__":
    seed()
