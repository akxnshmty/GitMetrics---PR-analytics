"""
GitMetrics - GitHub Pull Request Collector (Milestone 1)

This script authenticates with the GitHub REST API using a Personal Access Token (PAT)
and fetches all Pull Requests for a specified repository, handling pagination and edge cases.
"""

import os
import sys
import time
import warnings
warnings.filterwarnings("ignore")
import requests
from typing import List, Dict, Any, Optional

GITHUB_API_URL = "https://api.github.com"


def fetch_pull_requests(owner: str, repo: str, token: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    Fetches all pull requests for a target repository from GitHub's REST API.

    Parameters:
        owner (str): The GitHub user or organization account (e.g. 'octocat')
        repo (str): The repository name (e.g. 'Hello-World')
        token (Optional[str]): GitHub Personal Access Token for authentication

    Returns:
        List[Dict[str, Any]]: Clean list of PR dictionaries containing key attributes.
    """
    headers = {
        "Accept": "application/vnd.github.v3+json",
        "User-Agent": "GitMetrics-Collector/1.0"
    }

    if token:
        headers["Authorization"] = f"Bearer {token}"
    else:
        print("[WARNING] No GITHUB_TOKEN provided. Operating in unauthenticated mode (Rate limit: 60 req/hr).")

    url = f"{GITHUB_API_URL}/repos/{owner}/{repo}/pulls"
    params = {
        "state": "all",      # Fetch open, closed, and merged PRs
        "per_page": 100,     # Max allowable page size for GitHub API
        "page": 1
    }

    all_prs: List[Dict[str, Any]] = []

    while url:
        print(f"--> Fetching PRs from: {url} (Page {params.get('page', 'next')})...")
        
        try:
            response = requests.get(url, headers=headers, params=params, timeout=10)
        except requests.exceptions.RequestException as e:
            print(f"[ERROR] Network error connecting to GitHub API: {e}", file=sys.stderr)
            sys.exit(1)

        # Rate Limit Tracking
        remaining_requests = response.headers.get("X-RateLimit-Remaining")
        reset_timestamp = response.headers.get("X-RateLimit-Reset")

        if remaining_requests is not None:
            print(f"    Rate limit remaining: {remaining_requests}")

        # Failure mode handling
        if response.status_code == 401:
            print("[ERROR] 401 Unauthorized: Invalid or expired GitHub PAT.", file=sys.stderr)
            sys.exit(1)
        elif response.status_code == 404:
            print(f"[ERROR] 404 Not Found: Repository '{owner}/{repo}' does not exist or token lacks permission.", file=sys.stderr)
            sys.exit(1)
        elif response.status_code in (403, 429) or (remaining_requests and int(remaining_requests) == 0):
            reset_ts = int(reset_timestamp) if reset_timestamp else int(time.time()) + 60
            wait_sec = max(1, reset_ts - int(time.time()))
            print(f"[ERROR] Rate limit exceeded! Retry after {wait_sec} seconds.", file=sys.stderr)
            sys.exit(1)
        elif response.status_code != 200:
            print(f"[ERROR] GitHub API returned status code {response.status_code}: {response.text}", file=sys.stderr)
            sys.exit(1)

        prs_page = response.json()

        if not isinstance(prs_page, list):
            print(f"[ERROR] Unexpected response format from API: {prs_page}", file=sys.stderr)
            sys.exit(1)

        if not prs_page:
            break

        # Process and extract required fields for GitMetrics metrics
        for pr in prs_page:
            extracted_pr = {
                "id": pr.get("id"),
                "number": pr.get("number"),
                "title": pr.get("title"),
                "author": pr.get("user", {}).get("login") if pr.get("user") else "ghost",
                "state": pr.get("state"),
                "created_at": pr.get("created_at"),
                "merged_at": pr.get("merged_at"),
                "closed_at": pr.get("closed_at")
            }
            all_prs.append(extracted_pr)

        # Pagination using standard RFC 5988 Link header provided by GitHub
        if "next" in response.links:
            url = response.links["next"]["url"]
            params = {}  # Next URL in response.links already contains page params
        else:
            url = None

    return all_prs


def main():
    token = os.getenv("GITHUB_TOKEN")

    if len(sys.argv) >= 3:
        owner = sys.argv[1]
        repo = sys.argv[2]
    else:
        # Prompt user if not provided in CLI args
        target = input("Enter GitHub repository (format: owner/repo, e.g., octocat/Hello-World): ").strip()
        if "/" not in target:
            print("[ERROR] Invalid format. Must be 'owner/repo'.", file=sys.stderr)
            sys.exit(1)
        owner, repo = target.split("/", 1)

    print(f"\nInitializing GitMetrics Pull Request Collector for '{owner}/{repo}'...")
    prs = fetch_pull_requests(owner, repo, token)

    print(f"\n[SUCCESS] Retrieved {len(prs)} total pull request(s) for {owner}/{repo}.\n")
    
    # Preview top 5 PRs
    print(f"{'#':<6} | {'Author':<15} | {'State':<8} | {'Created At':<20} | {'Merged At':<20} | Title")
    print("-" * 100)
    for pr in prs[:5]:
        merged_str = pr['merged_at'] if pr['merged_at'] else 'N/A'
        title_truncated = pr['title'][:30] + "..." if len(pr['title']) > 30 else pr['title']
        print(f"{pr['number']:<6} | {pr['author']:<15} | {pr['state']:<8} | {pr['created_at'][:19]:<20} | {merged_str[:19]:<20} | {title_truncated}")

    if len(prs) > 5:
        print(f"\n... and {len(prs) - 5} more pull request(s).")


if __name__ == "__main__":
    main()
