-- ==============================================================================
-- DevPulse PostgreSQL Database Schema Definition
-- ==============================================================================
-- Target Engine: PostgreSQL 12+
-- Description: Stores engineering activity (Repositories, Developers, PRs, 
--              Reviews, Issues) to compute workflow bottleneck metrics.
-- ==============================================================================

-- Drop tables in reverse foreign key order if re-initializing schema
DROP TABLE IF EXISTS reviews CASCADE;
DROP TABLE IF EXISTS pull_requests CASCADE;
DROP TABLE IF EXISTS issues CASCADE;
DROP TABLE IF EXISTS repositories CASCADE;
DROP TABLE IF EXISTS developers CASCADE;

-- ------------------------------------------------------------------------------
-- 1. DEVELOPERS TABLE
-- Tracks GitHub users (authors, reviewers, issue creators).
-- ------------------------------------------------------------------------------
CREATE TABLE developers (
    id BIGINT PRIMARY KEY,                      -- GitHub user ID (e.g. 583231)
    login VARCHAR(255) NOT NULL UNIQUE,          -- GitHub username (e.g. 'octocat')
    avatar_url TEXT,                             -- Profile avatar URL
    html_url TEXT,                               -- GitHub profile link
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
);

-- ------------------------------------------------------------------------------
-- 2. REPOSITORIES TABLE
-- Stores tracked repositories for per-repo metrics aggregation.
-- ------------------------------------------------------------------------------
CREATE TABLE repositories (
    id BIGINT PRIMARY KEY,                      -- GitHub repository ID
    owner VARCHAR(255) NOT NULL,                 -- GitHub owner / org name
    name VARCHAR(255) NOT NULL,                  -- Repository name
    full_name VARCHAR(255) NOT NULL UNIQUE,      -- 'owner/name' identifier
    description TEXT,                            -- Brief repository description
    url TEXT,                                    -- Repository HTML URL
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_owner_name UNIQUE (owner, name)
);

-- ------------------------------------------------------------------------------
-- 3. PULL_REQUESTS TABLE
-- Stores PR timestamps for PR Cycle Time and PR Review Time calculations.
-- ------------------------------------------------------------------------------
CREATE TABLE pull_requests (
    id BIGINT PRIMARY KEY,                      -- GitHub PR internal ID
    repo_id BIGINT NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    number INT NOT NULL,                        -- PR number (e.g. #42)
    title TEXT NOT NULL,                         -- PR title
    author_id BIGINT REFERENCES developers(id) ON DELETE SET NULL,
    state VARCHAR(50) NOT NULL,                  -- 'open' or 'closed'
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, -- Created timestamp
    updated_at TIMESTAMP WITH TIME ZONE,          -- Last updated timestamp
    closed_at TIMESTAMP WITH TIME ZONE,           -- Closed timestamp (if closed/merged)
    merged_at TIMESTAMP WITH TIME ZONE,           -- Merged timestamp (NULL if not merged)
    first_reviewed_at TIMESTAMP WITH TIME ZONE,   -- Timestamp of first code review submitted
    CONSTRAINT uq_repo_pr_number UNIQUE (repo_id, number)
);

-- Indexes for PR metric query optimization
CREATE INDEX idx_pull_requests_repo_id ON pull_requests(repo_id);
CREATE INDEX idx_pull_requests_created_at ON pull_requests(created_at);
CREATE INDEX idx_pull_requests_merged_at ON pull_requests(merged_at) WHERE merged_at IS NOT NULL;
CREATE INDEX idx_pull_requests_author_id ON pull_requests(author_id);

-- ------------------------------------------------------------------------------
-- 4. REVIEWS TABLE
-- Stores individual code review submissions to identify first review timestamp.
-- ------------------------------------------------------------------------------
CREATE TABLE reviews (
    id BIGINT PRIMARY KEY,                      -- GitHub review ID
    pr_id BIGINT NOT NULL REFERENCES pull_requests(id) ON DELETE CASCADE,
    reviewer_id BIGINT REFERENCES developers(id) ON DELETE SET NULL,
    state VARCHAR(50) NOT NULL,                  -- 'APPROVED', 'CHANGES_REQUESTED', 'COMMENTED', 'DISMISSED'
    submitted_at TIMESTAMP WITH TIME ZONE NOT NULL -- Review submission timestamp
);

-- Indexes for Review time lookup & aggregation
CREATE INDEX idx_reviews_pr_id ON reviews(pr_id);
CREATE INDEX idx_reviews_pr_submitted ON reviews(pr_id, submitted_at ASC);
CREATE INDEX idx_reviews_reviewer_id ON reviews(reviewer_id);

-- ------------------------------------------------------------------------------
-- 5. ISSUES TABLE
-- Tracks non-PR issues for Issue Resolution Time calculation.
-- ------------------------------------------------------------------------------
CREATE TABLE issues (
    id BIGINT PRIMARY KEY,                      -- GitHub issue ID
    repo_id BIGINT NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    number INT NOT NULL,                        -- Issue number (e.g. #101)
    title TEXT NOT NULL,                         -- Issue title
    author_id BIGINT REFERENCES developers(id) ON DELETE SET NULL,
    state VARCHAR(50) NOT NULL,                  -- 'open' or 'closed'
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, -- Issue creation timestamp
    closed_at TIMESTAMP WITH TIME ZONE,           -- Issue closed timestamp (NULL if open)
    is_pull_request BOOLEAN NOT NULL DEFAULT FALSE, -- Flag to filter out PR items returned in issues API
    CONSTRAINT uq_repo_issue_number UNIQUE (repo_id, number)
);

-- Indexes for Issue metric query optimization
CREATE INDEX idx_issues_repo_id ON issues(repo_id);
CREATE INDEX idx_issues_closed_resolution ON issues(repo_id, created_at, closed_at) WHERE state = 'closed' AND is_pull_request = FALSE;
