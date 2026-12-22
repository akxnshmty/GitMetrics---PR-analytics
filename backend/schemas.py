"""
GitMetrics - Pydantic Request & Response Schemas (schemas.py)

Defines data validation models and serialization schemas for GitMetrics REST endpoints.
Compatible with Pydantic v2.
"""

from datetime import datetime
from typing import Optional, List
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator


_EMAIL_PATTERN = re.compile(
    r"^[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?"
    r"(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+$",
    re.IGNORECASE,
)


class SignupRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=255)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8)

    @field_validator("password")
    @classmethod
    def require_special_character(cls, value: str) -> str:
        if not any(not character.isalnum() and not character.isspace() for character in value):
            raise ValueError("Password must include at least one special character.")
        return value

    @field_validator("full_name")
    @classmethod
    def normalize_full_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Full name cannot be blank.")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not _EMAIL_PATTERN.fullmatch(normalized) or ".." in normalized:
            raise ValueError("Enter a valid email address.")
        return normalized


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not _EMAIL_PATTERN.fullmatch(normalized) or ".." in normalized:
            raise ValueError("Enter a valid email address.")
        return normalized


class AuthUserResponse(BaseModel):
    id: int
    full_name: str
    email: str


class AuthResponse(BaseModel):
    success: bool
    user: AuthUserResponse
    access_token: str
    token_type: str
    expires_in: int


class CurrentUserResponse(BaseModel):
    id: int
    full_name: str
    email: str
    is_demo: bool = False
    created_at: datetime


class RepositoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    owner: str
    name: str
    full_name: str
    description: Optional[str] = None
    url: Optional[str] = None
    is_sample: bool = False


class RepositoryCreateRequest(BaseModel):
    full_name: str


class IngestionStats(BaseModel):
    prs_collected: int = 0
    reviews_collected: int = 0
    issues_collected: int = 0


class RepositoryCreateResponse(BaseModel):
    success: bool
    message: str
    repository: RepositoryResponse
    ingestion: Optional[IngestionStats] = None


class RepoWorkflowMetric(BaseModel):
    repo_id: int
    repo_name: str
    repository: str
    total_merged_prs: int
    avg_cycle_time_hours: float
    median_cycle_time_hours: float
    total_reviewed_prs: int
    avg_review_time_hours: float
    median_review_time_hours: float
    total_post_reviewed_merged_prs: int
    avg_post_review_merge_hours: float
    total_closed_issues: int
    avg_issue_resolution_hours: float
    median_issue_resolution_hours: float


class MetricSummaryResponse(BaseModel):
    repositories_count: int
    metrics: List[RepoWorkflowMetric]


class TrendPoint(BaseModel):
    pr_number: int
    title: str
    repo_name: str
    created_at: str
    merged_at: str
    cycle_time_hours: float
    moving_avg_3_prs_hours: float


class TrendsResponse(BaseModel):
    trends: List[TrendPoint]


class HealthCheckResponse(BaseModel):
    status: str
    database_type: str
    database_name: str
    users_count: int
    repositories_count: int


class HeatmapCell(BaseModel):
    day: str          # "Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"
    time_block: str   # "00am", "4am", "8am", "12pm", "4pm", "8pm"
    count: int


class HeatmapResponse(BaseModel):
    cells: List[HeatmapCell]
    total_prs: int
    morning_pct: float
    daytime_pct: float
    evening_pct: float


class ChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    current_page: Optional[str] = None
    history: Optional[List[dict]] = None
