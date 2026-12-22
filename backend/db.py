"""PostgreSQL-only database connection and data access layer for GitMetrics."""

import os
from pathlib import Path
from typing import List, Optional

import psycopg2
from psycopg2.extras import RealDictCursor


class DatabaseConfigurationError(RuntimeError):
    """Raised when the required PostgreSQL configuration is unavailable."""


class Database:
    """PostgreSQL database connection used by the backend and collector."""

    def __init__(self, db_url: Optional[str] = None):
        self.db_url = (db_url if db_url is not None else os.getenv("DATABASE_URL", "")).strip()
        self.conn = None
        self._connect()

    def _connect(self) -> None:
        if not self.db_url:
            raise DatabaseConfigurationError(
                "DATABASE_URL is required. Configure a PostgreSQL connection before starting GitMetrics."
            )
        connect_url = self.db_url
        if connect_url.startswith("postgres://"):
            connect_url = "postgresql://" + connect_url[len("postgres://"):]
        if "neon.tech" in connect_url and "sslmode=" not in connect_url:
            connect_url += ("&" if "?" in connect_url else "?") + "sslmode=require"
        try:
            self.conn = psycopg2.connect(connect_url)
            self.conn.autocommit = True
        except psycopg2.Error as exc:
            raise DatabaseConfigurationError(
                "Could not connect to PostgreSQL using DATABASE_URL. Check that PostgreSQL is running and the connection string is valid."
            ) from exc
        print("[DB] Connected to PostgreSQL.")

    def database_name(self) -> str:
        return self.fetch_one("SELECT current_database() AS database_name;")["database_name"]

    def tables_exist(self) -> bool:
        row = self.fetch_one("SELECT EXISTS (SELECT FROM information_schema.tables WHERE table_name = 'repositories') AS exists;")
        return bool(row and row["exists"])

    def check_connection(self) -> bool:
        try:
            self.fetch_one("SELECT 1 AS connected;")
            return True
        except psycopg2.Error:
            return False

    def execute_script(self, sql_script: str) -> None:
        cursor = self.conn.cursor()
        try:
            cursor.execute(sql_script)
        finally:
            cursor.close()

    def ensure_users_table(self) -> None:
        self.execute_script("""
            CREATE TABLE IF NOT EXISTS users (
                id BIGSERIAL PRIMARY KEY, full_name VARCHAR(255) NOT NULL,
                email VARCHAR(255) NOT NULL UNIQUE, password_hash VARCHAR(255) NOT NULL,
                is_demo BOOLEAN NOT NULL DEFAULT FALSE,
                created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT users_email_normalized CHECK (email = LOWER(email))
            );
            ALTER TABLE users ADD COLUMN IF NOT EXISTS is_demo BOOLEAN NOT NULL DEFAULT FALSE;
        """)

    def ensure_auth_sessions_table(self) -> None:
        self.execute_script("""
            CREATE TABLE IF NOT EXISTS auth_sessions (
                id BIGSERIAL PRIMARY KEY, token_hash VARCHAR(64) NOT NULL UNIQUE,
                user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
                created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(user_id);
            CREATE INDEX IF NOT EXISTS idx_auth_sessions_expires ON auth_sessions(expires_at);
        """)

    def ensure_repository_ownership(self) -> None:
        self.execute_script("""
            CREATE TABLE IF NOT EXISTS repository_owners (
                user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                repository_id BIGINT NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
                created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, repository_id)
            );
            CREATE INDEX IF NOT EXISTS idx_repository_owners_repository ON repository_owners(repository_id, user_id);
        """)

    def ensure_configured_repositories(self) -> None:
        self.execute_script("""
            CREATE TABLE IF NOT EXISTS configured_repositories (
                repository_id BIGINT PRIMARY KEY REFERENCES repositories(id) ON DELETE RESTRICT,
                configured_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)

    def insert_user(self, full_name: str, email: str, password_hash: str) -> bool:
        cursor = self.conn.cursor()
        try:
            cursor.execute("INSERT INTO users (full_name, email, password_hash) VALUES (%s, %s, %s) ON CONFLICT (email) DO NOTHING;", (full_name, email, password_hash))
            return cursor.rowcount == 1
        finally:
            cursor.close()

    def execute(self, query: str, params: Optional[tuple] = None) -> None:
        cursor = self.conn.cursor()
        try:
            cursor.execute(query, params or ())
        finally:
            cursor.close()

    def fetch_all(self, query: str, params: Optional[tuple] = None) -> List[dict]:
        cursor = self.conn.cursor(cursor_factory=RealDictCursor)
        try:
            cursor.execute(query, params or ())
            return [dict(row) for row in cursor.fetchall()]
        finally:
            cursor.close()

    def fetch_one(self, query: str, params: Optional[tuple] = None) -> Optional[dict]:
        cursor = self.conn.cursor(cursor_factory=RealDictCursor)
        try:
            cursor.execute(query, params or ())
            row = cursor.fetchone()
            return dict(row) if row else None
        finally:
            cursor.close()

    def init_schema(self, schema_file: Optional[str] = None) -> None:
        schema_path = Path(schema_file) if schema_file else Path(__file__).with_name("schema.sql")
        if not schema_path.is_file():
            raise FileNotFoundError(f"Schema file not found: {schema_path}")
        print(f"[DB] Initializing schema from '{schema_path}'...")
        self.execute_script(schema_path.read_text(encoding="utf-8"))
        print("[DB] Schema initialized successfully.")

    def upsert_developer(self, dev: dict) -> None:
        self.execute("""INSERT INTO developers (id, login, avatar_url, html_url) VALUES (%s, %s, %s, %s)
            ON CONFLICT(id) DO UPDATE SET login = EXCLUDED.login, avatar_url = EXCLUDED.avatar_url, html_url = EXCLUDED.html_url;""", (dev["id"], dev["login"], dev.get("avatar_url"), dev.get("html_url")))

    def upsert_repository(self, repo: dict) -> None:
        self.execute("""INSERT INTO repositories (id, owner, name, full_name, description, url) VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT(id) DO UPDATE SET owner = EXCLUDED.owner, name = EXCLUDED.name, full_name = EXCLUDED.full_name, description = EXCLUDED.description, url = EXCLUDED.url;""", (repo["id"], repo["owner"], repo["name"], repo["full_name"], repo.get("description"), repo.get("url")))

    def upsert_pull_request(self, pr: dict) -> None:
        self.execute("""INSERT INTO pull_requests (id, repo_id, number, title, author_id, state, created_at, updated_at, closed_at, merged_at, first_reviewed_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT(id) DO UPDATE SET title = EXCLUDED.title, state = EXCLUDED.state, updated_at = EXCLUDED.updated_at, closed_at = EXCLUDED.closed_at, merged_at = EXCLUDED.merged_at, first_reviewed_at = COALESCE(EXCLUDED.first_reviewed_at, pull_requests.first_reviewed_at);""", (pr["id"], pr["repo_id"], pr["number"], pr["title"], pr.get("author_id"), pr["state"], pr["created_at"], pr.get("updated_at"), pr.get("closed_at"), pr.get("merged_at"), pr.get("first_reviewed_at")))

    def upsert_review(self, review: dict) -> None:
        self.execute("""INSERT INTO reviews (id, pr_id, reviewer_id, state, submitted_at) VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT(id) DO UPDATE SET state = EXCLUDED.state, submitted_at = EXCLUDED.submitted_at;""", (review["id"], review["pr_id"], review.get("reviewer_id"), review["state"], review["submitted_at"]))

    def update_pr_first_reviewed_at(self, pr_id: int, first_reviewed_at: str) -> None:
        self.execute("UPDATE pull_requests SET first_reviewed_at = %s WHERE id = %s;", (first_reviewed_at, pr_id))

    def upsert_issue(self, issue: dict) -> None:
        self.execute("""INSERT INTO issues (id, repo_id, number, title, author_id, state, created_at, closed_at, is_pull_request)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT(id) DO UPDATE SET title = EXCLUDED.title, state = EXCLUDED.state, closed_at = EXCLUDED.closed_at, is_pull_request = EXCLUDED.is_pull_request;""", (issue["id"], issue["repo_id"], issue["number"], issue["title"], issue.get("author_id"), issue["state"], issue["created_at"], issue.get("closed_at"), issue.get("is_pull_request", False)))

    def close(self) -> None:
        if self.conn:
            self.conn.close()
            print("[DB] Connection closed.")
