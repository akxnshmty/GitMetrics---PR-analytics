-- ==============================================================================
-- GitMetrics Core Engineering Metrics SQL (metrics.sql)
-- ==============================================================================
-- Computes the three process-level engineering workflow metrics:
--   1. PR Review Time: created_at -> first_reviewed_at
--   2. PR Cycle Time:  created_at -> merged_at
--   3. Issue Resolution Time: created_at -> closed_at
--   4. Post-Review Merge Time: first_reviewed_at -> merged_at
-- Aggregated per repository to pinpoint workflow bottlenecks.
-- ==============================================================================

-- ------------------------------------------------------------------------------
-- Query 1: PR Review Time (created -> first review) per repository
-- Answers: "How long do developers wait before getting their first feedback?"
-- ------------------------------------------------------------------------------
SELECT
    r.full_name AS repository,
    COUNT(pr.id) AS reviewed_prs_count,
    ROUND(AVG(EXTRACT(EPOCH FROM (pr.first_reviewed_at - pr.created_at)) / 3600)::numeric, 2) AS avg_review_time_hours,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (pr.first_reviewed_at - pr.created_at)) / 3600)::numeric, 2) AS median_review_time_hours
FROM repositories r
JOIN pull_requests pr ON r.id = pr.repo_id
WHERE pr.first_reviewed_at IS NOT NULL
  AND pr.first_reviewed_at >= pr.created_at
GROUP BY r.id, r.full_name
ORDER BY avg_review_time_hours DESC;


-- ------------------------------------------------------------------------------
-- Query 2: PR Cycle Time (created -> merged) per repository
-- Answers: "How long does it take for a pull request to go from open to merged?"
-- ------------------------------------------------------------------------------
SELECT
    r.full_name AS repository,
    COUNT(pr.id) AS merged_prs_count,
    ROUND(AVG(EXTRACT(EPOCH FROM (pr.merged_at - pr.created_at)) / 3600)::numeric, 2) AS avg_cycle_time_hours,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (pr.merged_at - pr.created_at)) / 3600)::numeric, 2) AS median_cycle_time_hours
FROM repositories r
JOIN pull_requests pr ON r.id = pr.repo_id
WHERE pr.merged_at IS NOT NULL
  AND pr.merged_at >= pr.created_at
GROUP BY r.id, r.full_name
ORDER BY avg_cycle_time_hours DESC;


-- ------------------------------------------------------------------------------
-- Query 3: Issue Resolution Time (created -> closed) per repository
-- Answers: "How long do bugs and tickets sit before they are closed?"
-- ------------------------------------------------------------------------------
SELECT
    r.full_name AS repository,
    COUNT(i.id) AS closed_issues_count,
    ROUND(AVG(EXTRACT(EPOCH FROM (i.closed_at - i.created_at)) / 3600)::numeric, 2) AS avg_resolution_time_hours,
    ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (i.closed_at - i.created_at)) / 3600)::numeric, 2) AS median_resolution_time_hours
FROM repositories r
JOIN issues i ON r.id = i.repo_id
WHERE i.state = 'closed'
  AND i.closed_at IS NOT NULL
  AND i.is_pull_request = FALSE
GROUP BY r.id, r.full_name
ORDER BY avg_resolution_time_hours DESC;


-- ------------------------------------------------------------------------------
-- Query 4: Unified Workflow Bottleneck Analysis (Combined Summary View)
-- Joins all three metrics into a single row per repository.
-- Reveals where time is lost: review latency vs post-review merge latency.
-- ------------------------------------------------------------------------------
CREATE OR REPLACE VIEW repo_workflow_metrics AS
WITH review_metrics AS (
    SELECT
        repo_id,
        COUNT(id) AS total_reviewed_prs,
        ROUND(AVG(EXTRACT(EPOCH FROM (first_reviewed_at - created_at)) / 3600)::numeric, 2) AS avg_review_time_hours,
        ROUND(PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (first_reviewed_at - created_at)) / 3600)::numeric, 2) AS median_review_time_hours
    FROM pull_requests
    WHERE first_reviewed_at IS NOT NULL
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
    GROUP BY repo_id
)
SELECT
    r.id AS repo_id,
    r.name AS repo_name,
    r.full_name AS repository,
    COALESCE(cm.total_merged_prs, 0) AS total_merged_prs,
    COALESCE(cm.avg_cycle_time_hours, 0) AS avg_cycle_time_hours,
    COALESCE(cm.median_cycle_time_hours, 0) AS median_cycle_time_hours,
    COALESCE(rm.total_reviewed_prs, 0) AS total_reviewed_prs,
    COALESCE(rm.avg_review_time_hours, 0) AS avg_review_time_hours,
    COALESCE(rm.median_review_time_hours, 0) AS median_review_time_hours,
    COALESCE(pm.total_post_reviewed_merged_prs, 0) AS total_post_reviewed_merged_prs,
    COALESCE(pm.avg_post_review_merge_hours, 0) AS avg_post_review_merge_hours,
    COALESCE(im.total_closed_issues, 0) AS total_closed_issues,
    COALESCE(im.avg_issue_resolution_hours, 0) AS avg_issue_resolution_hours,
    COALESCE(im.median_issue_resolution_hours, 0) AS median_issue_resolution_hours
FROM repositories r
LEFT JOIN cycle_metrics cm ON r.id = cm.repo_id
LEFT JOIN review_metrics rm ON r.id = rm.repo_id
LEFT JOIN post_review_metrics pm ON r.id = pm.repo_id
LEFT JOIN issue_metrics im ON r.id = im.repo_id;


-- ------------------------------------------------------------------------------
-- Query 5: Window Function - PR Cycle Time Ranking & Moving Trend
-- Demonstrates SQL window functions to detect outliers and performance over time.
-- ------------------------------------------------------------------------------
SELECT
    pr.number AS pr_number,
    pr.title,
    r.name AS repo_name,
    pr.created_at,
    pr.merged_at,
    ROUND((EXTRACT(EPOCH FROM (pr.merged_at - pr.created_at)) / 3600)::numeric, 2) AS cycle_time_hours,
    -- Rank PRs from slowest to fastest within each repository
    DENSE_RANK() OVER (
        PARTITION BY pr.repo_id
        ORDER BY (pr.merged_at - pr.created_at) DESC
    ) AS repo_slowness_rank,
    -- Running average of cycle time for the repository
    ROUND(AVG(EXTRACT(EPOCH FROM (pr.merged_at - pr.created_at)) / 3600) OVER (
        PARTITION BY pr.repo_id
        ORDER BY pr.merged_at
        ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
    )::numeric, 2) AS moving_avg_3_prs_hours
FROM pull_requests pr
JOIN repositories r ON pr.repo_id = r.id
WHERE pr.merged_at IS NOT NULL
ORDER BY pr.repo_id, pr.merged_at;
