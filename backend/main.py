"""
GitMetrics - FastAPI REST Backend API (main.py)

Exposes engineering productivity metrics (PR cycle time, review time, issue resolution time)
via REST endpoints for the React dashboard.
"""

import os
import re
import secrets
import hashlib
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Optional, List, Tuple
from urllib.parse import urlsplit
from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Query, Request, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse, Response, StreamingResponse
import jwt

from .db import Database
from .schemas import (
    RepositoryResponse,
    RepositoryCreateRequest,
    RepositoryCreateResponse,
    IngestionStats,
    RepoWorkflowMetric,
    MetricSummaryResponse,
    TrendPoint,
    TrendsResponse,
    HealthCheckResponse,
    HeatmapCell,
    HeatmapResponse,
    SignupRequest,
    LoginRequest,
    AuthResponse,
    CurrentUserResponse,
    ChatMessageRequest,
)
from .collector import GitHubCollector
from .passwords import hash_password, verify_password
from .rate_limiting import AuthRateLimiter
from .auth_tokens import create_access_token, decode_access_token, jwt_settings
from .assistant.chat import stream_chat_response
from .assistant.limits import assistant_limiter
from .assistant.index_metadata import validate_index_metadata
from .assistant.security import validate_user_message

app = FastAPI(
    title="GitMetrics API",
    description="Developer Productivity & Engineering Workflow Analytics Platform",
    version="1.0.0"
)
logger = logging.getLogger(__name__)


@app.exception_handler(RequestValidationError)
async def handle_request_validation_error(request: Request, error: RequestValidationError):
    if request.url.path == "/api/chat":
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"detail": "Invalid chat request."},
        )
    return await request_validation_exception_handler(request, error)


# CORS defaults to the local Vite origins; deployments can supply a comma-separated allowlist.
default_cors_origins = (
    ""
    if os.getenv("APP_ENV", "development").lower() == "production"
    else "http://localhost:5173,http://127.0.0.1:5173"
)
cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", default_cors_origins).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared DB instance
db = Database()
if not db.tables_exist():
    db.init_schema()

def ensure_repository_configuration(database: Database):
    """Creates the persistent config list and migrates existing repositories once."""
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS configured_repositories (
            repository_id BIGINT PRIMARY KEY REFERENCES repositories(id) ON DELETE RESTRICT,
            configured_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS devpulse_schema_migrations (
            migration_key VARCHAR(100) PRIMARY KEY,
            applied_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    migration_key = "configured_repository_list_v1"
    if database.fetch_one(
        "SELECT migration_key FROM devpulse_schema_migrations WHERE migration_key = %s;",
        (migration_key,)
    ):
        return

    database.execute(
        """
        INSERT INTO configured_repositories (repository_id)
        SELECT id FROM repositories
        WHERE TRUE
        ON CONFLICT (repository_id) DO NOTHING;
        """
    )
    database.execute(
        """
        INSERT INTO devpulse_schema_migrations (migration_key)
        VALUES (%s)
        ON CONFLICT (migration_key) DO NOTHING;
        """,
        (migration_key,)
    )


ensure_repository_configuration(db)
db.ensure_users_table()
db.ensure_repository_ownership()
db.ensure_auth_sessions_table()
_DUMMY_PASSWORD_HASH = hash_password(secrets.token_urlsafe(32))
auth_rate_limiter = AuthRateLimiter()
DEMO_SESSION_COOKIE = "devpulse_demo_session"


@app.on_event("startup")
def validate_auth_configuration():
    jwt_settings()
    try:
        validate_index_metadata()
    except RuntimeError as error:
        error_message = str(error)
        if (
            "Assistant index metadata is missing" not in error_message
            and "Assistant index is not ready" not in error_message
        ):
            raise
        logger.error("Ask GitMetrics index is unavailable; build its vector index before using chat.")


def authentication_error():
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    authorization: Optional[str] = Header(default=None),
    demo_session: Optional[str] = Cookie(default=None, alias=DEMO_SESSION_COOKIE),
):
    user_id = None
    if demo_session:
        token_hash = hashlib.sha256(demo_session.encode("utf-8")).hexdigest()
        session = db.fetch_one(
            "SELECT user_id, expires_at FROM auth_sessions WHERE token_hash = %s;",
            (token_hash,),
        )
        if session:
            expires_at = session["expires_at"]
            if isinstance(expires_at, str):
                try:
                    expires_at = datetime.fromisoformat(expires_at.replace("Z", "+00:00"))
                except ValueError:
                    expires_at = None
            if expires_at is not None:
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                if expires_at > datetime.now(timezone.utc):
                    user_id = session["user_id"]

    if user_id is None and authorization:
        scheme, separator, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and separator and token.strip():
            try:
                claims = decode_access_token(token.strip())
                subject = claims.get("sub")
                if not isinstance(subject, str) or not subject.isdecimal() or int(subject) < 1:
                    raise ValueError("Invalid subject claim.")
                user_id = int(subject)
            except (jwt.PyJWTError, TypeError, ValueError):
                user_id = None

    if user_id is None:
        raise authentication_error()

    user = db.fetch_one(
        "SELECT id, full_name, email, is_demo, created_at FROM users WHERE id = %s;",
        (user_id,),
    )
    if user is None:
        raise authentication_error()
    return user


def enforce_auth_rate_limit(retry_after: Optional[int]):
    if retry_after is None:
        return
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Too many requests. Please try again later.",
        headers={"Retry-After": str(retry_after)},
    )


DEFAULT_DEMO_EMAIL = "demo@gitmetrics.invalid"


def configured_demo_email() -> str:
    return os.getenv("DEMO_ACCOUNT_EMAIL", DEFAULT_DEMO_EMAIL).strip().lower()


def require_writable_account(current_user: dict = Depends(get_current_user)):
    """Blocks every mutating operation for the demo account."""
    if current_user.get("is_demo"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo account is read-only. Sign up to track your own repositories.",
        )
    return current_user


@app.post("/api/auth/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED, tags=["Authentication"])
def signup(payload: SignupRequest, request: Request):
    """Creates an account with a normalized email and a one-way password hash."""
    jwt_settings()
    client_ip = request.client.host if request.client else "unknown"
    enforce_auth_rate_limit(auth_rate_limiter.check_signup(client_ip))
    if payload.email == configured_demo_email():
        logger.warning("Blocked signup attempt for reserved demo email.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This email address is reserved for the demo account.",
        )
    password_hash = hash_password(payload.password)
    if not db.insert_user(payload.full_name, payload.email, password_hash):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists."
        )

    user = db.fetch_one(
        "SELECT id, full_name, email FROM users WHERE email = %s;",
        (payload.email,),
    )
    if user is None:
        raise RuntimeError("The newly created account could not be loaded.")
    return {
        "success": True,
        "user": {
            "id": user["id"],
            "full_name": user["full_name"],
            "email": user["email"],
        },
        **create_access_token(user["id"]),
    }


@app.post("/api/auth/login", response_model=AuthResponse, tags=["Authentication"])
def login(payload: LoginRequest, request: Request):
    """Verifies credentials and returns account details with a bearer token."""
    jwt_settings()
    client_ip = request.client.host if request.client else "unknown"
    enforce_auth_rate_limit(auth_rate_limiter.check_login(client_ip, payload.email))
    if payload.email == configured_demo_email():
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        logger.warning("Blocked password login attempt for reserved demo email.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo account can only be accessed using the Demo button.",
        )
    user = db.fetch_one(
        "SELECT id, full_name, email, password_hash, is_demo FROM users WHERE email = %s;",
        (payload.email,),
    )
    if user is None:
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password."
        )
    if bool(user.get("is_demo")):
        verify_password(payload.password, _DUMMY_PASSWORD_HASH)
        logger.warning("Blocked password login attempt for is_demo user id=%s.", user["id"])
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo account can only be accessed using the Demo button.",
        )
    if not verify_password(payload.password, user["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password."
        )
    return {
        "success": True,
        "user": {
            "id": user["id"],
            "full_name": user["full_name"],
            "email": user["email"],
        },
        **create_access_token(user["id"]),
    }


@app.post("/api/auth/demo", response_model=AuthResponse, tags=["Authentication"])
def demo_login(request: Request, response: Response):
    """Creates an opaque server-side session for the seeded demo account."""
    client_ip = request.client.host if request.client else "unknown"
    enforce_auth_rate_limit(auth_rate_limiter.check_demo(client_ip))

    demo_email = configured_demo_email()
    user = db.fetch_one(
        "SELECT id, full_name, email, is_demo FROM users WHERE email = %s;",
        (demo_email,),
    )
    if user is None:
        logger.error("Demo login failed: no user row found for configured demo email %s.", demo_email)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo account is not available.",
        )
    if not bool(user.get("is_demo")):
        logger.error("Demo login failed: user id=%s (%s) has is_demo=FALSE.", user["id"], demo_email)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Demo account is not available.",
        )

    raw_session = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_session.encode("utf-8")).hexdigest()
    expires_at = datetime.now(timezone.utc) + timedelta(hours=24)
    db.execute(
        "DELETE FROM auth_sessions WHERE user_id = %s;",
        (user["id"],),
    )
    db.execute(
        "INSERT INTO auth_sessions (token_hash, user_id, expires_at) VALUES (%s, %s, %s);",
        (token_hash, user["id"], expires_at.isoformat()),
    )

    secure_cookie = os.getenv("APP_ENV", "development").lower() == "production"
    response.set_cookie(
        key=DEMO_SESSION_COOKIE,
        value=raw_session,
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
        max_age=24 * 60 * 60,
        path="/",
    )
    return {
        "success": True,
        "user": {
            "id": user["id"],
            "full_name": user["full_name"],
            "email": user["email"],
            "is_demo": True,
        },
        **create_access_token(user["id"]),
    }


@app.post("/api/auth/logout", tags=["Authentication"])
def logout(
    response: Response,
    current_user: dict = Depends(get_current_user),
    demo_session: Optional[str] = Cookie(default=None, alias=DEMO_SESSION_COOKIE),
):
    if demo_session:
        token_hash = hashlib.sha256(demo_session.encode("utf-8")).hexdigest()
        db.execute("DELETE FROM auth_sessions WHERE token_hash = %s;", (token_hash,))
    secure_cookie = os.getenv("APP_ENV", "development").lower() == "production"
    response.delete_cookie(
        key=DEMO_SESSION_COOKIE,
        httponly=True,
        secure=secure_cookie,
        samesite="lax",
        path="/",
    )
    return {"success": True}


@app.get(
    "/api/auth/me",
    response_model=CurrentUserResponse,
    tags=["Authentication"],
)
def get_me(current_user: dict = Depends(get_current_user)):
    """Returns safe, current account details for a valid access token."""
    return current_user


@app.get("/api/health", response_model=HealthCheckResponse, tags=["System"])
def health_check():
    """Reports the active PostgreSQL database and its core row counts."""
    counts = db.fetch_one("""
        SELECT
            (SELECT COUNT(*) FROM users) AS users_count,
            (SELECT COUNT(*) FROM repositories) AS repositories_count;
    """)
    return {
        "status": "healthy",
        "database_type": "PostgreSQL",
        "database_name": db.database_name(),
        "users_count": counts["users_count"],
        "repositories_count": counts["repositories_count"],
    }


@app.get("/api/repositories", response_model=List[RepositoryResponse], tags=["Repositories"])
def get_repositories(current_user: dict = Depends(get_current_user)):
    """Returns repositories owned by the authenticated user."""
    query = """
    SELECT r.id, r.owner, r.name, r.full_name, r.description, r.url,
           CASE WHEN LOWER(r.full_name) IN (
               'devpulse-org/backend-api',
               'devpulse-org/payments-service'
           ) THEN TRUE ELSE FALSE END AS is_sample
    FROM repositories r
    JOIN configured_repositories cr ON cr.repository_id = r.id
    JOIN repository_owners ro ON ro.repository_id = r.id
    WHERE ro.user_id = %s
    ORDER BY r.full_name ASC;
    """
    rows = db.fetch_all(query, (current_user["id"],))
    return rows


def normalize_repo_input(raw: str) -> tuple:
    """
    Parses and normalizes input to (owner, repo, full_name).
    Supports 'owner/repo', GitHub URLs, and git@github.com SSH URLs.
    """
    if not raw or not isinstance(raw, str):
        raise ValueError("Repository identifier is required.")

    cleaned = raw.strip()
    if not cleaned:
        raise ValueError("Repository identifier is required.")

    cleaned = cleaned.split("?", 1)[0].split("#", 1)[0].strip()
    if cleaned.startswith("git@github.com:"):
        cleaned = cleaned[len("git@github.com:"):]
    elif cleaned.startswith(("http://", "https://")):
        parsed = urlsplit(cleaned)
        if parsed.netloc.lower() != "github.com":
            raise ValueError("Only standard GitHub repository URLs on github.com are supported.")
        path_parts = [part for part in parsed.path.strip("/").split("/") if part]
        if len(path_parts) != 2:
            raise ValueError("GitHub URLs must point directly to one repository: https://github.com/owner/repository.")
        cleaned = "/".join(path_parts)
    elif "://" in cleaned or cleaned.startswith("github.com/"):
        raise ValueError("Enter owner/repository or a full https://github.com/owner/repository URL.")

    cleaned = cleaned.rstrip("/")
    if cleaned.endswith(".git"):
        cleaned = cleaned[:-4].rstrip("/")

    parts = [p.strip() for p in cleaned.split("/") if p.strip()]
    if len(parts) != 2:
        raise ValueError(
            "Invalid format. Please enter 'owner/repository' or a GitHub URL (e.g. 'facebook/react' or 'https://github.com/facebook/react')."
        )

    owner, repo = parts[0], parts[1]
    if not re.match(r"^[a-zA-Z0-9_.-]+$", owner) or not re.match(r"^[a-zA-Z0-9_.-]+$", repo):
        raise ValueError(f"Invalid characters in repository name: '{owner}/{repo}'.")

    return owner, repo, f"{owner}/{repo}"


def find_configured_repository(owner: str, repo: str, user_id: int) -> Optional[dict]:
    return db.fetch_one(
        """
        SELECT r.id, r.owner, r.name, r.full_name, r.description, r.url
        FROM repositories r
        JOIN configured_repositories cr ON cr.repository_id = r.id
        JOIN repository_owners ro ON ro.repository_id = r.id
        WHERE LOWER(r.full_name) = LOWER(%s)
          AND ro.user_id = %s
        """,
        (f"{owner}/{repo}", user_id)
    )


def require_owned_repositories(repository_ids: List[int], user_id: int):
    """Hides missing and foreign repository IDs behind the same 404 response."""
    requested_ids = set(repository_ids)
    if not requested_ids or requested_ids == {0}:
        return
    placeholders = ", ".join(["%s"] * len(requested_ids))
    owned_rows = db.fetch_all(
        f"""
        SELECT repository_id
        FROM repository_owners
        WHERE user_id = %s AND repository_id IN ({placeholders});
        """,
        tuple([user_id] + sorted(requested_ids)),
    )
    if {row["repository_id"] for row in owned_rows} != requested_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found.",
        )


def verify_github_repository(owner: str, repo: str):
    collector = GitHubCollector(db=db)
    verify_url = f"https://api.github.com/repos/{owner}/{repo}"
    try:
        response = collector._api_get(verify_url)
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"GitHub API rate limit reached: {error}"
        ) from error
    except Exception as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to communicate with GitHub API: {error}"
        ) from error

    if response is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{owner}/{repo}' was not found or is inaccessible. Check the name and configured GitHub token permissions."
        )
    if response.status_code in (401, 403):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Access to '{owner}/{repo}' is forbidden. Check GitHub authentication and repository permissions."
        )
    if response.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"GitHub API returned error {response.status_code}: {response.text[:200]}"
        )
    return response.json()


@app.post("/api/repositories/validate", tags=["Repositories"])
def validate_repository(
    payload: RepositoryCreateRequest,
    current_user: dict = Depends(get_current_user),
    writable_user: dict = Depends(require_writable_account),
):
    """Checks a repository identifier and confirms GitHub access without registering it."""
    try:
        owner, repo, _ = normalize_repo_input(payload.full_name)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from error
    if find_configured_repository(owner, repo, current_user["id"]):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Repository '{owner}/{repo}' is already configured."
        )
    repository = verify_github_repository(owner, repo)
    return {
        "success": True,
        "repository": {
            "id": repository["id"],
            "owner": repository["owner"]["login"],
            "name": repository["name"],
            "full_name": repository["full_name"],
            "description": repository.get("description"),
            "url": repository.get("html_url")
        }
    }


@app.post("/api/repositories", response_model=RepositoryCreateResponse, status_code=status.HTTP_201_CREATED, tags=["Repositories"])
def add_repository(
    payload: RepositoryCreateRequest,
    current_user: dict = Depends(get_current_user),
    writable_user: dict = Depends(require_writable_account),
):
    """
    Validates, connects, and ingests a GitHub repository into GitMetrics.
    Accepts 'owner/repo' or a GitHub URL.
    Checks for duplicates, verifies with GitHub API, and ingests PRs, reviews, and issues.
    """
    # 1. Normalize input
    try:
        owner, repo, normalized_full_name = normalize_repo_input(payload.full_name)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))

    # 2. Check for duplicate repository in DB
    existing = find_configured_repository(owner, repo, current_user["id"])
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Repository '{existing['full_name']}' is already tracked in GitMetrics."
        )

    # 3. Verify repository accessibility on GitHub
    verify_github_repository(owner, repo)
    collector = GitHubCollector(db=db)

    # 4. Ingest repository metadata, PRs, reviews, and issues
    try:
        result = collector.collect_single_repo(owner, repo, max_prs=15, max_issues=30)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed during ingestion for '{normalized_full_name}': {str(e)}"
        )

    # 5. Fetch stored repository record
    created_repo = db.fetch_one(
        "SELECT id, owner, name, full_name, description, url FROM repositories WHERE LOWER(full_name) = LOWER(%s);",
        (normalized_full_name,)
    )

    if not created_repo:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Repository record could not be confirmed in database after ingestion."
        )

    db.execute(
        "INSERT INTO configured_repositories (repository_id) VALUES (%s) ON CONFLICT (repository_id) DO NOTHING;",
        (created_repo["id"],)
    )
    db.execute(
        """
        INSERT INTO repository_owners (user_id, repository_id)
        VALUES (%s, %s)
        ON CONFLICT (user_id, repository_id) DO NOTHING;
        """,
        (current_user["id"], created_repo["id"])
    )

    return {
        "success": True,
        "message": f"Repository '{normalized_full_name}' added successfully ({result['prs_count']} PRs, {result['issues_count']} issues ingested).",
        "repository": created_repo,
        "ingestion": {
            "prs_collected": result["prs_count"],
            "reviews_collected": result["reviews_count"],
            "issues_collected": result["issues_count"]
        }
    }


@app.delete("/api/repositories/{repo_id}", tags=["Repositories"])
def remove_repository(
    repo_id: int,
    current_user: dict = Depends(get_current_user),
    writable_user: dict = Depends(require_writable_account),
):
    """Removes the current user's ownership link and retains historical data."""
    owned = db.fetch_one(
        """
        SELECT repository_id FROM repository_owners
        WHERE repository_id = %s AND user_id = %s;
        """,
        (repo_id, current_user["id"])
    )
    if not owned:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found.")
    db.execute(
        "DELETE FROM repository_owners WHERE repository_id = %s AND user_id = %s;",
        (repo_id, current_user["id"])
    )
    return {"success": True, "repository_id": repo_id}


def validate_date_filters(days: Optional[int], start_date: Optional[date], end_date: Optional[date]):
    if days is not None and (start_date is not None or end_date is not None):
        raise HTTPException(status_code=422, detail="Use either days or a custom date range, not both.")
    if (start_date is None) != (end_date is None):
        raise HTTPException(status_code=422, detail="Both start_date and end_date are required.")
    if start_date and end_date:
        if start_date > end_date:
            raise HTTPException(status_code=422, detail="start_date must be on or before end_date.")
        if end_date > date.today():
            raise HTTPException(status_code=422, detail="end_date cannot be in the future.")


def timestamp_filter(column: str, days: Optional[int], start_date: Optional[date], end_date: Optional[date]) -> Tuple[str, list]:
    """Filters by event completion time; custom end dates include the full calendar day."""
    if start_date and end_date:
        return f" AND {column} >= %s AND {column} < (%s::date + INTERVAL '1 day')", [start_date, end_date]
    if days:
        return f" AND {column} >= NOW() - (%s * INTERVAL '1 day')", [days]
    return "", []


def build_metrics_query(
    owner_user_id: int,
    repo_id: Optional[int] = None,
    days: Optional[int] = None,
    repo_ids: Optional[List[int]] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None
) -> tuple:
    """Builds metrics using merge, review-submission, and issue-closure dates as completion events."""
    review_filter, review_params = timestamp_filter("first_reviewed_at", days, start_date, end_date)
    cycle_filter, cycle_params = timestamp_filter("merged_at", days, start_date, end_date)
    post_review_filter, post_review_params = timestamp_filter("merged_at", days, start_date, end_date)
    issue_filter, issue_params = timestamp_filter("closed_at", days, start_date, end_date)
    params = (
        [owner_user_id] + review_params
        + [owner_user_id] + cycle_params
        + [owner_user_id] + post_review_params
        + [owner_user_id] + issue_params
    )

    query = f"""
    WITH review_metrics AS (
        SELECT
            repo_id,
            COUNT(id) AS total_reviewed_prs,
            ROUND(AVG(EXTRACT(EPOCH FROM (first_reviewed_at - created_at)) / 3600)::numeric, 2) AS avg_review_time_hours,
            ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (first_reviewed_at - created_at)) / 3600)::numeric, 2) AS median_review_time_hours
        FROM pull_requests
        WHERE first_reviewed_at IS NOT NULL
          AND repo_id IN (SELECT repository_id FROM repository_owners WHERE user_id = %s){review_filter}
        GROUP BY repo_id
    ),
    cycle_metrics AS (
        SELECT
            repo_id,
            COUNT(id) AS total_merged_prs,
            ROUND(AVG(EXTRACT(EPOCH FROM (merged_at - created_at)) / 3600)::numeric, 2) AS avg_cycle_time_hours,
            ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (merged_at - created_at)) / 3600)::numeric, 2) AS median_cycle_time_hours
        FROM pull_requests
        WHERE merged_at IS NOT NULL
          AND repo_id IN (SELECT repository_id FROM repository_owners WHERE user_id = %s){cycle_filter}
        GROUP BY repo_id
    ),
    post_review_metrics AS (
        SELECT
            repo_id,
            COUNT(id) AS total_post_reviewed_merged_prs,
            ROUND(AVG(EXTRACT(EPOCH FROM (merged_at - first_reviewed_at)) / 3600)::numeric, 2) AS avg_post_review_merge_hours
        FROM pull_requests
        WHERE first_reviewed_at IS NOT NULL
          AND merged_at IS NOT NULL
          AND merged_at >= first_reviewed_at
          AND repo_id IN (SELECT repository_id FROM repository_owners WHERE user_id = %s){post_review_filter}
        GROUP BY repo_id
    ),
    issue_metrics AS (
        SELECT
            repo_id,
            COUNT(id) AS total_closed_issues,
            ROUND(AVG(EXTRACT(EPOCH FROM (closed_at - created_at)) / 3600)::numeric, 2) AS avg_issue_resolution_hours,
            ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (closed_at - created_at)) / 3600)::numeric, 2) AS median_issue_resolution_hours
        FROM issues
        WHERE state = 'closed'
          AND closed_at IS NOT NULL
          AND is_pull_request = FALSE
          AND repo_id IN (SELECT repository_id FROM repository_owners WHERE user_id = %s){issue_filter}
        GROUP BY repo_id
    )
    SELECT
        r.id AS repo_id,
        r.name AS repo_name,
        r.full_name AS repository,
        COALESCE(cm.total_merged_prs, 0) AS total_merged_prs,
        COALESCE(cm.avg_cycle_time_hours, 0.0) AS avg_cycle_time_hours,
        COALESCE(cm.median_cycle_time_hours, 0.0) AS median_cycle_time_hours,
        COALESCE(rm.total_reviewed_prs, 0) AS total_reviewed_prs,
        COALESCE(rm.avg_review_time_hours, 0.0) AS avg_review_time_hours,
        COALESCE(rm.median_review_time_hours, 0.0) AS median_review_time_hours,
        COALESCE(pm.total_post_reviewed_merged_prs, 0) AS total_post_reviewed_merged_prs,
        COALESCE(pm.avg_post_review_merge_hours, 0.0) AS avg_post_review_merge_hours,
        COALESCE(im.total_closed_issues, 0) AS total_closed_issues,
        COALESCE(im.avg_issue_resolution_hours, 0.0) AS avg_issue_resolution_hours,
        COALESCE(im.median_issue_resolution_hours, 0.0) AS median_issue_resolution_hours
    FROM repositories r
    JOIN configured_repositories cr ON cr.repository_id = r.id
    JOIN repository_owners ro ON ro.repository_id = r.id
    LEFT JOIN cycle_metrics cm ON r.id = cm.repo_id
    LEFT JOIN review_metrics rm ON r.id = rm.repo_id
    LEFT JOIN post_review_metrics pm ON r.id = pm.repo_id
    LEFT JOIN issue_metrics im ON r.id = im.repo_id
    """
    query += " WHERE ro.user_id = %s"
    params.append(owner_user_id)
    if repo_id is not None:
        query += " AND r.id = %s"
        params.append(repo_id)
    elif repo_ids is not None:
        if repo_ids:
            query += " AND r.id IN (" + ", ".join(["%s"] * len(repo_ids)) + ")"
            params.extend(repo_ids)
        else:
            query += " AND FALSE"

    query += " ORDER BY avg_cycle_time_hours DESC;"
    return query, tuple(params)


@app.get("/api/metrics/summary", response_model=MetricSummaryResponse, tags=["Metrics"])
def get_metrics_summary(
    days: Optional[int] = Query(None, ge=1, description="Filter metrics by last N days"),
    repo_ids: Optional[List[int]] = Query(None, description="Optional configured repository IDs"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: dict = Depends(get_current_user),
):
    """
    Returns aggregated workflow metrics across all tracked repositories
    with optional time filtering (e.g., last 7, 30, 90 days).
    """
    validate_date_filters(days, start_date, end_date)
    if repo_ids is not None:
        require_owned_repositories(repo_ids, current_user["id"])
    query, params = build_metrics_query(
        owner_user_id=current_user["id"],
        days=days,
        repo_ids=repo_ids,
        start_date=start_date,
        end_date=end_date,
    )
    rows = db.fetch_all(query, params)

    metrics = []
    for r in rows:
        metrics.append({
            "repo_id": r["repo_id"],
            "repo_name": r["repo_name"],
            "repository": r["repository"],
            "total_merged_prs": int(r["total_merged_prs"]),
            "avg_cycle_time_hours": float(r["avg_cycle_time_hours"]),
            "median_cycle_time_hours": float(r["median_cycle_time_hours"]),
            "total_reviewed_prs": int(r["total_reviewed_prs"]),
            "avg_review_time_hours": float(r["avg_review_time_hours"]),
            "median_review_time_hours": float(r["median_review_time_hours"]),
            "total_post_reviewed_merged_prs": int(r["total_post_reviewed_merged_prs"]),
            "avg_post_review_merge_hours": float(r["avg_post_review_merge_hours"]),
            "total_closed_issues": int(r["total_closed_issues"]),
            "avg_issue_resolution_hours": float(r["avg_issue_resolution_hours"]),
            "median_issue_resolution_hours": float(r["median_issue_resolution_hours"]),
        })

    return {
        "repositories_count": len(metrics),
        "metrics": metrics
    }


@app.get("/api/metrics/repository/{repo_id}", response_model=RepoWorkflowMetric, tags=["Metrics"])
def get_repository_metrics(
    repo_id: int, 
    days: Optional[int] = Query(None, ge=1, description="Filter metrics by last N days"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: dict = Depends(get_current_user),
):
    """Returns granular workflow metrics for a single repository with optional time filter."""
    validate_date_filters(days, start_date, end_date)
    query, params = build_metrics_query(
        owner_user_id=current_user["id"],
        repo_id=repo_id,
        days=days,
        start_date=start_date,
        end_date=end_date,
    )
    row = db.fetch_one(query, params)
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Repository not found."
        )

    return {
        "repo_id": row["repo_id"],
        "repo_name": row["repo_name"],
        "repository": row["repository"],
        "total_merged_prs": int(row["total_merged_prs"]),
        "avg_cycle_time_hours": float(row["avg_cycle_time_hours"]),
        "median_cycle_time_hours": float(row["median_cycle_time_hours"]),
        "total_reviewed_prs": int(row["total_reviewed_prs"]),
        "avg_review_time_hours": float(row["avg_review_time_hours"]),
        "median_review_time_hours": float(row["median_review_time_hours"]),
        "total_post_reviewed_merged_prs": int(row["total_post_reviewed_merged_prs"]),
        "avg_post_review_merge_hours": float(row["avg_post_review_merge_hours"]),
        "total_closed_issues": int(row["total_closed_issues"]),
        "avg_issue_resolution_hours": float(row["avg_issue_resolution_hours"]),
        "median_issue_resolution_hours": float(row["median_issue_resolution_hours"]),
    }


@app.get("/api/metrics/trends", response_model=TrendsResponse, tags=["Metrics"])
def get_pr_trends(
    repo_id: Optional[int] = Query(None, description="Optional repo ID filter"),
    days: Optional[int] = Query(None, ge=1, description="Filter trends by last N days"),
    repo_ids: Optional[List[int]] = Query(None, description="Optional configured repository IDs"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: dict = Depends(get_current_user),
):
    """
    Returns individual PR cycle times and moving average trends (Window function).
    """
    validate_date_filters(days, start_date, end_date)
    requested_repository_ids = list(repo_ids or [])
    if repo_id is not None:
        requested_repository_ids.append(repo_id)
    require_owned_repositories(requested_repository_ids, current_user["id"])
    base_query = """
    WITH filtered_prs AS (
      SELECT
        pr.repo_id AS repo_id,
        pr.number AS pr_number,
        pr.title,
        r.name AS repo_name,
        pr.created_at AS created_at,
        pr.merged_at AS merged_at,
        EXTRACT(EPOCH FROM (pr.merged_at - pr.created_at)) / 3600 AS cycle_time_hours
      FROM pull_requests pr
      JOIN repositories r ON pr.repo_id = r.id
      JOIN configured_repositories cr ON cr.repository_id = r.id
      JOIN repository_owners ro ON ro.repository_id = r.id
      WHERE pr.merged_at IS NOT NULL
    ),
    trend_rows AS (
      SELECT
        repo_id,
        pr_number,
        title,
        repo_name,
        created_at,
        merged_at,
        ROUND(cycle_time_hours::numeric, 2) AS cycle_time_hours,
        ROUND(AVG(EXTRACT(EPOCH FROM (pr.merged_at - pr.created_at)) / 3600) OVER (
            PARTITION BY repo_id
            ORDER BY merged_at
            ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
        )::numeric, 2) AS moving_avg_3_prs_hours
      FROM filtered_prs pr
    )
    SELECT * FROM trend_rows WHERE 1=1
    """
    filter_sql = ""
    params = [current_user["id"]]
    if repo_id is not None:
        filter_sql += " AND repo_id = %s"
        params.append(repo_id)
    if repo_ids is not None:
        if repo_ids:
            filter_sql += " AND repo_id IN (" + ", ".join(["%s"] * len(repo_ids)) + ")"
            params.extend(repo_ids)
        else:
            filter_sql += " AND FALSE"
    trend_filter, trend_params = timestamp_filter("merged_at", days, start_date, end_date)
    filter_sql += trend_filter
    params.extend(trend_params)
    base_query = base_query.replace(
        "WHERE pr.merged_at IS NOT NULL",
        "WHERE pr.merged_at IS NOT NULL AND ro.user_id = %s" + filter_sql,
        1
    )
    # Apply range and repository filters before the window calculation so the moving average
    # describes only the PRs in the currently selected analytics slice.
    base_query += " ORDER BY repo_id, merged_at ASC;"

    rows = db.fetch_all(base_query, tuple(params) if params else None)
    trends = []
    for r in rows:
        trends.append({
            "pr_number": r["pr_number"],
            "title": r["title"],
            "repo_name": r["repo_name"],
            "created_at": str(r["created_at"]),
            "merged_at": str(r["merged_at"]),
            "cycle_time_hours": float(r["cycle_time_hours"]),
            "moving_avg_3_prs_hours": float(r["moving_avg_3_prs_hours"]),
        })

    return {"trends": trends}


@app.get("/api/metrics/heatmap", response_model=HeatmapResponse, tags=["Metrics"])
def get_pr_heatmap(
    repo_id: Optional[int] = Query(None, description="Optional repo ID filter"),
    days: Optional[int] = Query(None, ge=1, description="Filter heatmap by last N days"),
    repo_ids: Optional[List[int]] = Query(None, description="Optional configured repository IDs"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    current_user: dict = Depends(get_current_user),
):
    """
    Returns PR creation activity distributed across days of the week and 4-hour time blocks
    for the PR Activity Heatmap card.
    """
    validate_date_filters(days, start_date, end_date)
    requested_repository_ids = list(repo_ids or [])
    if repo_id is not None:
        requested_repository_ids.append(repo_id)
    require_owned_repositories(requested_repository_ids, current_user["id"])
    base_query = """
    SELECT
        EXTRACT(DOW FROM pr.created_at)::int AS dow,
        EXTRACT(HOUR FROM pr.created_at)::int AS hour,
        COUNT(*) AS count
    FROM pull_requests pr
    JOIN configured_repositories cr ON cr.repository_id = pr.repo_id
    JOIN repository_owners ro ON ro.repository_id = pr.repo_id
    WHERE ro.user_id = %s
    """
    params = [current_user["id"]]
    if repo_id is not None:
        base_query += " AND pr.repo_id = %s"
        params.append(repo_id)

    if repo_ids is not None:
        if repo_ids:
            base_query += " AND pr.repo_id IN (" + ", ".join(["%s"] * len(repo_ids)) + ")"
            params.extend(repo_ids)
        else:
            base_query += " AND FALSE"
    heatmap_filter, heatmap_params = timestamp_filter("pr.created_at", days, start_date, end_date)
    base_query += heatmap_filter
    params.extend(heatmap_params)

    base_query += " GROUP BY dow, hour ORDER BY dow, hour;"

    rows = db.fetch_all(base_query, tuple(params) if params else None)

    day_names = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]
    time_blocks = ["00am", "4am", "8am", "12am", "4pm", "8pm"]

    # Initialize 7x6 matrix
    matrix = {d: {b: 0 for b in time_blocks} for d in day_names}

    total_prs = 0
    morning_count = 0    # 6am - 12pm (hours 6..11)
    daytime_count = 0    # 12pm - 6pm (hours 12..17)
    evening_count = 0    # 6pm - 6am (hours 18..23, 0..5)

    def hour_to_block(hour: int) -> str:
        if 0 <= hour < 4:
            return "00am"
        elif 4 <= hour < 8:
            return "4am"
        elif 8 <= hour < 12:
            return "8am"
        elif 12 <= hour < 16:
            return "12am"
        elif 16 <= hour < 20:
            return "4pm"
        else:
            return "8pm"

    for r in rows:
        dow = int(r["dow"])
        hour = int(r["hour"])
        cnt = int(r["count"])

        d_name = day_names[dow % 7]
        b_name = hour_to_block(hour)
        matrix[d_name][b_name] += cnt
        total_prs += cnt

        if 6 <= hour < 12:
            morning_count += cnt
        elif 12 <= hour < 18:
            daytime_count += cnt
        else:
            evening_count += cnt

    # Format list of cells
    cells = []
    for b in time_blocks:
        for d in day_names:
            cells.append({
                "day": d,
                "time_block": b,
                "count": matrix[d][b]
            })

    morning_pct = round((morning_count / total_prs * 100), 1) if total_prs > 0 else 0.0
    daytime_pct = round((daytime_count / total_prs * 100), 1) if total_prs > 0 else 0.0
    evening_pct = round((evening_count / total_prs * 100), 1) if total_prs > 0 else 0.0

    return {
        "cells": cells,
        "total_prs": total_prs,
        "morning_pct": morning_pct,
        "daytime_pct": daytime_pct,
        "evening_pct": evening_pct
    }


@app.post("/api/chat", tags=["Assistant"])
async def chat_with_assistant(
    payload: ChatMessageRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    In-app AI assistant endpoint ("Ask GitMetrics").
    Streams Server-Sent Events (SSE) with live user metrics, product guide, and codebase citations.
    """
    valid, err = validate_user_message(payload.message)
    if not valid:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=err)

    allowed, limit_err, retry_after = assistant_limiter.check_limits(
        current_user["id"],
        is_demo=bool(current_user.get("is_demo")),
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=limit_err,
            headers={"Retry-After": str(retry_after or 60)},
        )

    return StreamingResponse(
        stream_chat_response(
            message=payload.message,
            current_user=current_user,
            current_page=payload.current_page,
            history=payload.history,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
