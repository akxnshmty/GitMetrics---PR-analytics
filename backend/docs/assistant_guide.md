# GitMetrics Assistant Guide

## What the app does

GitMetrics analyzes GitHub pull-request and issue activity for repositories connected to an account. The selected repository and time filters apply across the analytics views. The dashboard can refresh collected data and provides repository management controls for validating, adding, and removing configured repositories. Removing a repository from the configured list does not delete its historical analytics data. The demo account is read-only.

## Dashboard views

- **Overview**: KPI cards, a PR cycle-time trend, activity heatmap, bottleneck highlights, and a repository workflow-metrics table.
- **Bottlenecks**: repository-level latency classification, bottleneck highlights, and explanations of the review, post-review, and issue-resolution signals.
- **Trends**: merged-PR cycle times over time, including a three-PR moving-average line and summary statistics.
- **Heatmap**: PR creation counts by day of week and six four-hour time blocks. Hover a cell for its count. The activity insights summarize peak activity and its concentration.

The shared filters include all time, the last 7, 30, or 90 days, and a custom date range. Repository selection can scope metrics to one or more configured repositories.

## Metrics

- **Average PR Cycle Time**: average elapsed time from PR creation (`created_at`) to merge (`merged_at`), in hours. The trend view's moving average is calculated over merged PRs in merge-time order.
- **Average PR Review Time**: average elapsed time from PR creation to the first recorded review (`first_reviewed_at`), in hours, for PRs with a recorded review.
- **Post-Review Merge Time**: average elapsed time from first review to merge (`merged_at - first_reviewed_at`), in hours, for merged PRs whose merge is not earlier than their first review.
- **Issue Resolution Time**: average elapsed time from issue creation to closure (`closed_at - created_at`), in hours, for closed issues that are not pull requests.
- **PR Activity Heatmap**: counts PR creation events by weekday and time block; it is an activity-pattern view, not a duration metric.

When a repository or account has zero merged PRs, zero reviewed PRs, zero post-review merged PRs, or zero closed issues, report that directly (for example, "no merged PRs yet" or "no closed issues yet") instead of saying "0 hours".

Dashboard bottleneck highlights use these thresholds: review time greater than 12 hours, post-review merge time greater than 15 hours, and issue resolution time greater than 48 hours. The account-level workflow status returned by the assistant's metrics tool has separate rules: review time greater than 24 hours is **Review Bottleneck**; otherwise cycle time at or below 48 hours is **Healthy Velocity**; otherwise it is **Needs Attention**. These thresholds describe different UI signals and should not be conflated.

## Authentication and account boundaries

The backend requires `JWT_SECRET_KEY` to be configured with at least 32 characters. Access tokens use HS256 and contain `sub` (the positive decimal user ID as a string), `iat`, and `exp`; all three claims are required during validation. Token lifetime is controlled by `JWT_ACCESS_TOKEN_EXPIRE_MINUTES`, which defaults to 60 and must be between 1 and 1440 minutes. The frontend stores the bearer token in browser local storage and sends it in the `Authorization: Bearer ...` header.

The backend also accepts the `devpulse_demo_session` cookie. It checks this session first, looks up the SHA-256 hash of the opaque cookie value in the database, and accepts it only while the stored session is unexpired. If that cookie does not identify a valid session, the backend tries the bearer JWT. Demo sessions last 24 hours; their cookie is HttpOnly and SameSite=Lax, and is Secure when `APP_ENV` is `production`. The demo account is read-only. Authenticated API operations derive the user from the verified session or token, not from a user ID supplied in a request body.

Assistant answers about personal metrics must be obtained through the account-scoped metrics tools. Repository or metric data belonging to another account is not part of the current user's scope.
