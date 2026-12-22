"""
GitMetrics - Full Engineering Activity Collector (collector.py)

Ingests software development metadata (Repositories, Developers, Pull Requests, Reviews, Issues)
from GitHub REST API v3 into PostgreSQL database (via db.py).

Features:
- Full pagination support (RFC 5988 Link headers)
- Rate limit tracking & automated pause/resume
- Automatic exponential backoff retries for network resilience
- Granular PR review extraction (populates first_reviewed_at)
- Multi-repository processing pipeline
"""

import os
import sys
import time
import warnings
warnings.filterwarnings("ignore")
import requests
from typing import List, Dict, Any, Optional

from .db import Database

GITHUB_API_URL = "https://api.github.com"
MAX_RETRIES = 3


class GitHubCollector:
    def __init__(self, token: Optional[str] = None, db: Optional[Database] = None):
        self.token = token or os.getenv("GITHUB_TOKEN")
        self.db = db or Database()
        self.headers = {
            "Accept": "application/vnd.github.v3+json",
            "User-Agent": "GitMetrics-Collector/1.0"
        }
        if self.token:
            self.headers["Authorization"] = "Bearer " + self.token
        else:
            print("[COLLECTOR WARNING] No GITHUB_TOKEN set. Operating in unauthenticated mode (60 req/hr).")

    def _api_get(self, url: str, params: Optional[Dict[str, Any]] = None) -> Optional[requests.Response]:
        """
        Robust HTTP GET request wrapper with rate-limit defense & exponential backoff retries.
        """
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                response = requests.get(url, headers=self.headers, params=params, timeout=12)
            except requests.exceptions.RequestException as e:
                print(f"  [NETWORK ERROR] Attempt {attempt}/{MAX_RETRIES} failed: {e}")
                if attempt == MAX_RETRIES:
                    return None
                time.sleep(2 ** attempt)
                continue

            # Check Rate Limit Headers
            remaining = response.headers.get("X-RateLimit-Remaining")
            reset_ts = response.headers.get("X-RateLimit-Reset")

            if remaining is not None and int(remaining) == 0:
                reset_time = int(reset_ts) if reset_ts else int(time.time()) + 60
                sleep_duration = max(1, reset_time - int(time.time())) + 2
                if sleep_duration > 60:
                    print(f"  [RATE LIMIT EXHAUSTED] GitHub API rate limit reached 0.")
                    print(f"  Reset is in {sleep_duration}s (~{int(sleep_duration/60)} minutes).")
                    print(f"  Please export GITHUB_TOKEN='your_token' for 5,000 req/hr.")
                    raise RuntimeError(f"GitHub API rate limit reached. Reset in {sleep_duration}s. Please export GITHUB_TOKEN.")
                print(f"  [RATE LIMIT HIT] Sleeping for {sleep_duration} seconds...")
                time.sleep(sleep_duration)
                return self._api_get(url, params)

            if response.status_code == 200:
                return response
            elif response.status_code == 404:
                print(f"  [RESOURCE NOT FOUND 404] {url}")
                return None
            elif response.status_code in (403, 429):
                print(f"  [RATE LIMITED {response.status_code}] Pausing 30 seconds...")
                time.sleep(30)
                continue
            elif response.status_code >= 500:
                print(f"  [SERVER ERROR {response.status_code}] Attempt {attempt}/{MAX_RETRIES}. Retrying...")
                time.sleep(2 ** attempt)
                continue
            else:
                print(f"  [HTTP ERROR {response.status_code}] {response.text[:100]}")
                return None

        return None

    def _save_developer(self, user_obj: Optional[Dict[str, Any]]) -> Optional[int]:
        """Extracts and upserts developer record from GitHub API user object."""
        if not user_obj or "id" not in user_obj:
            return None

        dev_data = {
            "id": user_obj["id"],
            "login": user_obj.get("login", "ghost"),
            "avatar_url": user_obj.get("avatar_url"),
            "html_url": user_obj.get("html_url")
        }
        self.db.upsert_developer(dev_data)
        return dev_data["id"]

    def collect_repository_info(self, owner: str, repo: str) -> Optional[Dict[str, Any]]:
        """Fetches and upserts base repository metadata."""
        url = f"{GITHUB_API_URL}/repos/{owner}/{repo}"
        print(f"\n==================================================")
        print(f"--> Collecting Repository: {owner}/{repo}")
        print(f"==================================================")
        response = self._api_get(url)
        if not response:
            return None

        data = response.json()
        repo_info = {
            "id": data["id"],
            "owner": owner,
            "name": repo,
            "full_name": data.get("full_name", f"{owner}/{repo}"),
            "description": data.get("description"),
            "url": data.get("html_url")
        }
        self.db.upsert_repository(repo_info)
        print(f"  [SUCCESS] Upserted repository '{repo_info['full_name']}' (ID: {repo_info['id']})")
        return repo_info

    def collect_pull_requests(self, owner: str, repo: str, repo_id: int, max_prs: Optional[int] = None) -> List[Dict[str, Any]]:
        """Fetches and upserts pull requests for a repository up to max_prs."""
        url = f"{GITHUB_API_URL}/repos/{owner}/{repo}/pulls"
        params = {"state": "closed", "sort": "created", "direction": "desc", "per_page": 100, "page": 1}
        prs_collected = []

        print(f"--> Collecting Pull Requests for {owner}/{repo}...")

        while url:
            response = self._api_get(url, params)
            if not response:
                break

            prs_page = response.json()
            if not isinstance(prs_page, list) or not prs_page:
                break

            for pr in prs_page:
                if max_prs and len(prs_collected) >= max_prs:
                    break
                if pr.get("state") != "closed":
                    continue
                author_id = self._save_developer(pr.get("user"))
                
                pr_record = {
                    "id": pr["id"],
                    "repo_id": repo_id,
                    "number": pr["number"],
                    "title": pr.get("title", ""),
                    "author_id": author_id,
                    "state": pr.get("state"),
                    "created_at": pr.get("created_at"),
                    "updated_at": pr.get("updated_at"),
                    "closed_at": pr.get("closed_at"),
                    "merged_at": pr.get("merged_at"),
                    "first_reviewed_at": None
                }
                self.db.upsert_pull_request(pr_record)
                prs_collected.append(pr_record)

            if max_prs and len(prs_collected) >= max_prs:
                break

            if "next" in response.links:
                url = response.links["next"]["url"]
                params = {}
            else:
                url = None

        print(f"  [SUCCESS] Ingested {len(prs_collected)} PR(s) for {owner}/{repo}.")
        return prs_collected

    def collect_reviews_for_prs(self, owner: str, repo: str, prs: List[Dict[str, Any]]) -> int:
        """Fetches reviews for each ingested PR and computes first_reviewed_at timestamp."""
        print(f"--> Collecting Reviews for {len(prs)} PR(s) in {owner}/{repo}...")
        reviews_count = 0

        for pr in prs:
            pr_id = pr["id"]
            pr_number = pr["number"]
            url = f"{GITHUB_API_URL}/repos/{owner}/{repo}/pulls/{pr_number}/reviews"
            
            response = self._api_get(url)
            if not response:
                continue

            reviews_page = response.json()
            if not isinstance(reviews_page, list) or not reviews_page:
                continue

            first_review_time = None

            for r in reviews_page:
                reviewer = r.get("user") or {}
                reviewer_login = (reviewer.get("login") or "").lower()
                reviewer_type = (reviewer.get("type") or "").lower()
                if reviewer_type == "bot" or reviewer_login.endswith("[bot]"):
                    continue
                reviewer_id = self._save_developer(r.get("user"))
                submitted_at = r.get("submitted_at")

                review_record = {
                    "id": r["id"],
                    "pr_id": pr_id,
                    "reviewer_id": reviewer_id,
                    "state": r.get("state"),
                    "submitted_at": submitted_at
                }
                self.db.upsert_review(review_record)
                reviews_count += 1

                # Track earliest review timestamp
                if submitted_at:
                    if first_review_time is None or submitted_at < first_review_time:
                        first_review_time = submitted_at

            if first_review_time:
                self.db.update_pr_first_reviewed_at(pr_id, first_review_time)

        print(f"  [SUCCESS] Ingested {reviews_count} review(s) across {len(prs)} PR(s).")
        return reviews_count

    def collect_issues(self, owner: str, repo: str, repo_id: int, max_issues: Optional[int] = 50) -> int:
        """Fetches and upserts issues for a repository (excluding PRs) up to max_issues."""
        url = f"{GITHUB_API_URL}/repos/{owner}/{repo}/issues"
        params = {"state": "all", "sort": "created", "direction": "desc", "per_page": 100, "page": 1}
        issues_collected = 0

        print(f"--> Collecting Issues for {owner}/{repo}...")

        while url:
            response = self._api_get(url, params)
            if not response:
                break

            issues_page = response.json()
            if not isinstance(issues_page, list) or not issues_page:
                break

            for issue in issues_page:
                if max_issues and issues_collected >= max_issues:
                    break

                # GitHub API includes PRs in issues endpoint unless filtered by 'pull_request' key presence
                is_pr = "pull_request" in issue
                if is_pr:
                    continue
                author_id = self._save_developer(issue.get("user"))

                issue_record = {
                    "id": issue["id"],
                    "repo_id": repo_id,
                    "number": issue["number"],
                    "title": issue.get("title", ""),
                    "author_id": author_id,
                    "state": issue.get("state"),
                    "created_at": issue.get("created_at"),
                    "closed_at": issue.get("closed_at"),
                    "is_pull_request": is_pr
                }
                self.db.upsert_issue(issue_record)
                issues_collected += 1

            if max_issues and issues_collected >= max_issues:
                break

            if "next" in response.links:
                url = response.links["next"]["url"]
                params = {}
            else:
                url = None

        print(f"  [SUCCESS] Ingested {issues_collected} issue(s) for {owner}/{repo}.")
        return issues_collected

    def collect_single_repo(self, owner: str, repo: str, max_prs: int = 15, max_issues: int = 30) -> Dict[str, Any]:
        """Ingests a single repository, its PRs, reviews, and issues with counts."""
        repo_info = self.collect_repository_info(owner, repo)
        if not repo_info:
            raise ValueError(f"Could not fetch metadata for {owner}/{repo} from GitHub.")

        repo_id = repo_info["id"]
        prs = self.collect_pull_requests(owner, repo, repo_id, max_prs=max_prs)
        reviews_count = 0
        if prs:
            reviews_count = self.collect_reviews_for_prs(owner, repo, prs)
        issues_count = self.collect_issues(owner, repo, repo_id, max_issues=max_issues)

        return {
            "repository": repo_info,
            "prs_count": len(prs),
            "reviews_count": reviews_count,
            "issues_count": issues_count
        }

    def collect_all(
        self,
        target_repos: List[str],
        max_prs: Optional[int] = None,
        max_issues: Optional[int] = None,
    ):
        """Runs the complete ingestion pipeline for a list of 'owner/repo' strings."""
        if not self.db.tables_exist():
            self.db.init_schema()

        for repo_str in target_repos:
            if "/" not in repo_str:
                print(f"[SKIP] Invalid repo format '{repo_str}'. Expected 'owner/repo'.")
                continue

            owner, repo = repo_str.strip().split("/", 1)
            repo_info = self.collect_repository_info(owner, repo)
            if not repo_info:
                continue

            repo_id = repo_info["id"]
            prs = self.collect_pull_requests(owner, repo, repo_id, max_prs=max_prs)
            if prs:
                self.collect_reviews_for_prs(owner, repo, prs)
            self.collect_issues(owner, repo, repo_id, max_issues=max_issues)

        print(f"\n==================================================")
        print(f"[COLLECTION PIPELINE COMPLETE]")
        print(f"==================================================\n")


def main():
    target_repos = []
    max_prs = None
    max_issues = None

    args = sys.argv[1:]
    for arg in args:
        if arg.startswith("--max-prs="):
            max_prs = int(arg.split("=", 1)[1])
        elif arg.startswith("--limit="):
            max_prs = int(arg.split("=", 1)[1])
        elif arg.startswith("--issues-limit="):
            max_issues = int(arg.split("=", 1)[1])
        else:
            target_repos.append(arg)

    if not target_repos:
        target_repos = ["octocat/Hello-World"]

    if target_repos == ["github/advisory-database"]:
        pr_limit = max_prs or 300
        issue_limit = max_issues or 200
        pr_pages = (pr_limit + 99) // 100
        issue_pages = (issue_limit + 99) // 100
        print(
            f"[ESTIMATE] github/advisory-database: repository metadata 1 call + "
            f"up to {pr_pages} PR-list calls + {pr_limit} review calls + "
            f"up to {issue_pages} issue calls = "
            f"{1 + pr_pages + pr_limit + issue_pages} API calls maximum."
        )
        max_prs = pr_limit
        max_issues = issue_limit

    collector = GitHubCollector()
    collector.collect_all(target_repos, max_prs=max_prs, max_issues=max_issues)
    collector.db.close()


if __name__ == "__main__":
    main()
