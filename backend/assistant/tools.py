"""Ask GitMetrics - Assistant Tools Layer (tools.py)

Read-only, strictly user-scoped metric tools for the in-app assistant.
All queries are parameterized and enforced against user_id to prevent cross-tenant data leakage.
"""

from typing import Optional, List, Dict, Any, Union
from datetime import date

from backend.db import Database


_db_instance: Optional[Database] = None


def get_db() -> Database:
    """Returns a shared Database instance for the tools layer."""
    global _db_instance
    if _db_instance is None:
        _db_instance = Database()
    return _db_instance


def list_my_repositories(user_id: int) -> List[Dict[str, Any]]:
    """
    Returns the list of repositories configured and owned by the authenticated user.
    """
    db = get_db()
    query = """
        SELECT r.id, r.owner, r.name, r.full_name, r.description, r.url
        FROM repositories r
        JOIN repository_owners ro ON r.id = ro.repository_id
        WHERE ro.user_id = %s
        ORDER BY r.full_name ASC;
    """
    rows = db.fetch_all(query, (user_id,))
    return [
        {
            "id": r["id"],
            "owner": r["owner"],
            "name": r["name"],
            "full_name": r["full_name"],
            "description": r.get("description"),
            "url": r.get("url"),
        }
        for r in rows
    ]


def calculate_status_badge(avg_cycle_hours: float, avg_review_hours: float) -> Dict[str, str]:
    """
    Calculates health status badge according to GitMetrics rules:
    - Review Bottleneck: avg_review_time > 24 hours
    - Healthy Velocity: avg_cycle_time <= 48 hours (and review <= 24h)
    - Needs Attention: avg_cycle_time > 48 hours
    """
    if avg_review_hours > 24.0:
        return {
            "status": "Review Bottleneck",
            "reason": f"Average review time ({avg_review_hours:.1f}h) exceeds the 24-hour threshold.",
        }
    elif avg_cycle_hours <= 48.0:
        return {
            "status": "Healthy Velocity",
            "reason": f"Average cycle time ({avg_cycle_hours:.1f}h) is within the 48-hour target.",
        }
    else:
        return {
            "status": "Needs Attention",
            "reason": f"Average cycle time ({avg_cycle_hours:.1f}h) exceeds 48h while review latency is normal.",
        }


def _format_repo_metric_row(r: Dict[str, Any], days: Optional[int] = None) -> Dict[str, Any]:
    """Formats a repository metrics row so zero-count metrics are never misrepresented as 0 hours."""
    merged = int(r["total_merged_prs"])
    reviewed = int(r["total_reviewed_prs"])
    post_reviewed = int(r["total_post_reviewed_merged_prs"])
    closed_issues = int(r["total_closed_issues"])

    cycle_h = float(r["avg_cycle_time_hours"]) if merged > 0 else None
    median_cycle_h = float(r["median_cycle_time_hours"]) if merged > 0 else None
    review_h = float(r["avg_review_time_hours"]) if reviewed > 0 else None
    median_review_h = float(r["median_review_time_hours"]) if reviewed > 0 else None
    post_review_h = float(r["avg_post_review_merge_hours"]) if post_reviewed > 0 else None
    issue_h = float(r["avg_issue_resolution_hours"]) if closed_issues > 0 else None
    median_issue_h = float(r["median_issue_resolution_hours"]) if closed_issues > 0 else None

    if merged == 0 and reviewed == 0:
        badge = {
            "status": "No Data",
            "reason": "No merged or reviewed PRs yet.",
        }
    elif merged == 0 and (review_h or 0.0) <= 24.0:
        badge = {
            "status": "No Merged PRs",
            "reason": "No merged PRs yet; review time is within 24 hours.",
        }
    else:
        badge = calculate_status_badge(cycle_h or 0.0, review_h or 0.0)

    item = {
        "repo_id": r["repo_id"],
        "repo_name": r["repo_name"],
        "repository": r["repository"],
        "total_merged_prs": merged,
        "avg_cycle_time_hours": cycle_h,
        "avg_cycle_time_days": round(cycle_h / 24.0, 1) if cycle_h is not None else None,
        "median_cycle_time_hours": median_cycle_h,
        "cycle_time_note": None if merged > 0 else "No merged PRs yet",
        "total_reviewed_prs": reviewed,
        "avg_review_time_hours": review_h,
        "median_review_time_hours": median_review_h,
        "review_time_note": None if reviewed > 0 else "No reviewed PRs yet",
        "total_post_reviewed_merged_prs": post_reviewed,
        "avg_post_review_merge_hours": post_review_h,
        "post_review_merge_note": None if post_reviewed > 0 else "No post-review merged PRs yet",
        "total_closed_issues": closed_issues,
        "avg_issue_resolution_hours": issue_h,
        "median_issue_resolution_hours": median_issue_h,
        "issue_resolution_note": None if closed_issues > 0 else "No closed issues yet",
        "health_status": badge["status"],
        "health_reason": badge["reason"],
    }
    if days is not None:
        item["days_filter"] = days
    return item


def get_metrics_summary(user_id: int, days: Optional[int] = None) -> Dict[str, Any]:
    """
    Returns workflow metrics aggregated across all repositories owned by the user.
    Optional days filter (e.g. 7, 30, 90).
    """
    from backend.main import build_metrics_query

    db = get_db()
    query, params = build_metrics_query(owner_user_id=user_id, days=days)
    rows = db.fetch_all(query, params)

    if not rows:
        return {
            "user_id": user_id,
            "days_filter": days,
            "repositories_count": 0,
            "message": "No repositories or metrics data found for this user.",
            "metrics": [],
        }

    repo_metrics = []
    total_cycle_time = 0.0
    total_review_time = 0.0
    total_merged = 0
    total_reviewed = 0

    for r in rows:
        item = _format_repo_metric_row(r)
        repo_metrics.append(item)

        merged = item["total_merged_prs"]
        reviewed = item["total_reviewed_prs"]
        if merged > 0 and item["avg_cycle_time_hours"] is not None:
            total_cycle_time += item["avg_cycle_time_hours"] * merged
            total_merged += merged
        if reviewed > 0 and item["avg_review_time_hours"] is not None:
            total_review_time += item["avg_review_time_hours"] * reviewed
            total_reviewed += reviewed

    overall_avg_cycle = round(total_cycle_time / total_merged, 2) if total_merged > 0 else None
    overall_avg_review = round(total_review_time / total_reviewed, 2) if total_reviewed > 0 else None
    if total_merged == 0 and total_reviewed == 0:
        overall_badge = {"status": "No Data", "reason": "No merged or reviewed PRs yet."}
    elif total_merged == 0 and (overall_avg_review or 0.0) <= 24.0:
        overall_badge = {"status": "No Merged PRs", "reason": "No merged PRs yet; review time is within 24 hours."}
    else:
        overall_badge = calculate_status_badge(overall_avg_cycle or 0.0, overall_avg_review or 0.0)

    return {
        "user_id": user_id,
        "days_filter": days,
        "repositories_count": len(repo_metrics),
        "overall_summary": {
            "total_merged_prs": total_merged,
            "total_reviewed_prs": total_reviewed,
            "avg_cycle_time_hours": overall_avg_cycle,
            "avg_cycle_time_days": round(overall_avg_cycle / 24.0, 1) if overall_avg_cycle is not None else None,
            "cycle_time_note": None if total_merged > 0 else "No merged PRs yet",
            "avg_review_time_hours": overall_avg_review,
            "review_time_note": None if total_reviewed > 0 else "No reviewed PRs yet",
            "health_status": overall_badge["status"],
            "health_reason": overall_badge["reason"],
        },
        "repositories": repo_metrics,
    }


def get_repository_metrics(
    user_id: int,
    repo_identifier: Union[int, str],
    days: Optional[int] = None
) -> Optional[Dict[str, Any]]:
    """
    Returns metrics for a single repository owned by user_id, identified by ID or full_name/name.
    """
    from backend.main import build_metrics_query

    db = get_db()
    repo_id: Optional[int] = None

    if isinstance(repo_identifier, int) or (isinstance(repo_identifier, str) and repo_identifier.isdigit()):
        repo_id = int(repo_identifier)
    else:
        # Resolve by name or full_name
        row = db.fetch_one(
            """
            SELECT r.id FROM repositories r
            JOIN repository_owners ro ON r.id = ro.repository_id
            WHERE ro.user_id = %s
              AND (LOWER(r.full_name) = LOWER(%s) OR LOWER(r.name) = LOWER(%s));
            """,
            (user_id, str(repo_identifier).strip(), str(repo_identifier).strip())
        )
        if row:
            repo_id = row["id"]

    if repo_id is None:
        return None

    query, params = build_metrics_query(owner_user_id=user_id, repo_id=repo_id, days=days)
    row = db.fetch_one(query, params)
    if not row:
        return None

    return _format_repo_metric_row(row, days=days)
