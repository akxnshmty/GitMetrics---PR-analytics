# DevPulse — Complete App Guide

> This guide is derived directly from the application source code.
> Every formula, threshold, label, and behaviour described here maps to what
> is actually implemented — nothing is invented.

---

## What DevPulse Is

DevPulse is an engineering workflow analytics platform. It collects pull request,
code review, and issue data from GitHub repositories and turns those raw timestamps
into four computed metrics: **PR Cycle Time**, **PR Review Time**,
**Post-Review Merge Time**, and **Issue Resolution Time**. The goal is to help
engineering teams spot exactly where delivery velocity is lost — in the initial
review queue, in CI/merge approval, or in the issue backlog.

---

## Login and Signup

### How authentication works
DevPulse uses stateless JWT Bearer token authentication. When you log in or sign up,
the server returns a signed HS256 access token which the browser stores in
`localStorage`. Every subsequent API request sends this token in the
`Authorization: Bearer <token>` header. There are no cookies or server-side sessions.

### Signing up  `/signup`
You must provide:
- **Full name** — displayed in the top-right of the dashboard navbar.
- **Email address** — stored in lowercase; must be unique across all accounts.
- **Password** — minimum 8 characters **and** at least one special character
  (any character that is not a Unicode letter, digit, or whitespace). No other
  complexity rules.
- **Confirm password** — must match exactly.

Passwords are hashed with Argon2id before storage; the plaintext is never retained.

### Logging in  `/login`
Enter your email and password. If the backend is waking from a Render free-tier cold
start, an animated wake-up status banner appears automatically — the first request can
take 45–60 seconds. The app polls the health endpoint and shows progress; just wait.

### Demo account
The login page provides a **Try demo account** button. It calls `POST /api/auth/demo`
and creates an opaque HttpOnly server-side session for the read-only seeded account.
The demo workspace contains sample repositories plus `github/advisory-database`.

### Auth rate limits
The backend enforces in-memory sliding-window limits:
- **Login** — 20 attempts per IP / 15 minutes; 5 attempts per IP+email / 15 minutes.
- **Signup** — 5 attempts per IP / hour.

Exceeding these returns HTTP 429. The screen shows "Too many attempts. Please wait
before trying again."

### Logging out
Click **Log out** in the top-right corner of the navbar. The token is cleared from
`localStorage` and you are redirected to `/login`.

---

## Navigation

The top navbar has four tabs. Clicking a tab switches the page content in-place (no
browser navigation). All four pages share the same repository selection and date filter.

| Tab | Icon | Page content |
|---|---|---|
| **Overview** | Layers | 4 KPI cards · 2 charts · inline heatmap · bottleneck carousel · repo table |
| **Bottlenecks** | AlertTriangle | Diagnostic hero · carousel · latency bar chart · matrix table · explanatory section |
| **Trends** | TrendingUp | 4 summary metric cards · full-width PR cycle-time chart · explanatory section |
| **Heatmap** | Calendar | Expanded heatmap grid · activity insights · explanatory section |

---

## Shared Controls (apply to every tab)

### Time filter — the date dropdown
In the navbar, next to the calendar icon.

| Option | Behaviour |
|---|---|
| **All Time** | No date filter. All ingested data included. |
| **Last 7 Days** | `WHERE <event_col> >= NOW() - 7 days` |
| **Last 30 Days** | Same, 30-day window |
| **Last 90 Days** | Same, 90-day window |
| **Custom Date Range** | Opens a modal; you pick start and end dates (inclusive, end cannot be in the future, both required) |

The filter column differs by metric type:

| Metric | Filter column |
|---|---|
| PR Cycle Time | `merged_at` |
| PR Review Time | `first_reviewed_at` |
| Post-Review Merge Time | `merged_at` |
| Issue Resolution Time | `closed_at` |
| Heatmap | `created_at` (PR creation time) |

### Repository selector — "Repositories (N)" button
Opens the **Manage Repositories** modal containing:

- **Checkbox list** — each of your configured repositories shown as `name` / `owner/name`.
  Tick or untick to include/exclude from analytics.
- **"N of M selected"** count in the toolbar header.
- **+ Add Repository** — reveals an inline import form (see below).
- **— (Minus) button** per row — removes that repo from your account (historical data
  is kept; only the ownership link is deleted).
- **Apply** — commits the selection and refreshes every chart and table.
- **Cancel** — closes without applying changes.

If all repos are checked, the internal state stores `null` ("all") rather than an
explicit ID list; this keeps queries simple and fast.

### Adding a repository — step by step
1. Click **Repositories (N)** → **+ Add Repository**.
2. Type one of: `owner/repository`, a full HTTPS GitHub URL, or a git SSH URL.
3. Click **Validate Repository** — the backend calls the GitHub API to confirm
   the repo exists and is accessible. No data is ingested yet.
4. If valid, the button switches to **Confirm Add** and a success message shows the
   confirmed `owner/name`.
5. Click **Confirm Add** — the collector ingests up to **15 merged PRs** (with their
   reviews) and up to **30 issues** via the GitHub REST API v3.
6. On success the repo appears in the list (checked), and the dashboard refreshes.

Error cases: repo not found → 404 message; already added → 409 conflict; GitHub rate
limit hit → 429 message.

### Removing a repository
Click the **—** button next to a repo in the modal. A browser confirm dialog says
"Remove {full_name} from your account? Historical data will be kept." OK proceeds.
Only the `repository_owners` row is deleted; all PR, review, and issue records remain.

### Refresh button
The purple **Refresh** button in the navbar re-fetches metrics, trends, and heatmap
for the current filter state. While fetching it shows a spinning icon and "Refreshing…".

---

## Metric Definitions and Formulas

All metrics are computed in PostgreSQL. Values arrive as `float` hours rounded to
2 decimal places. KPI cards display 1 decimal place (weighted average across repos);
table rows display 2 decimal places.

### 1 — PR Cycle Time
**What it measures:** Total time from PR creation to merge. Top-level delivery velocity.

**Formula:**
```
PR Cycle Time (hours) = merged_at − created_at
AVG across: WHERE merged_at IS NOT NULL
```
The API also returns `median_cycle_time_hours` (PostgreSQL `PERCENTILE_CONT(0.5)`).
The KPI card shows the **weighted mean** (see weighted-average section below).

**KPI badge:** Always **"Cycle Velocity"** (purple).

---

### 2 — PR Review Time
**What it measures:** Time from PR creation to the first review submission. Isolates
reviewer responsiveness and queue wait time.

**Formula:**
```
PR Review Time (hours) = first_reviewed_at − created_at
AVG across: WHERE first_reviewed_at IS NOT NULL
```
`first_reviewed_at` on the `pull_requests` row is set by the collector to the minimum
`submitted_at` value from the `reviews` table for that PR.

**KPI badge (threshold):**
- `avg_review_time_hours > 12` → amber **"▼ Bottleneck"**
- `avg_review_time_hours ≤ 12` → green **"▲ High Velocity"**

---

### 3 — Post-Review Merge Time
**What it measures:** Time from the first peer review to the final merge. Captures
developer revision cycles, CI/CD pipeline execution, and merge approval latency after
the initial review.

**Formula (backend SQL):**
```
Post-Review Merge Time (hours) = merged_at − first_reviewed_at
AVG across: WHERE first_reviewed_at IS NOT NULL
              AND merged_at IS NOT NULL
              AND merged_at >= first_reviewed_at
```
The KPI popover explanation notes `GREATEST(0, avg_cycle_time − avg_review_time)` as
a conceptual approximation shown for user comprehension; the stored database value is
the direct `merged_at − first_reviewed_at` computation.

**KPI badge (threshold):**
- `avg_post_review_merge_hours > 15` → amber **"▼ CI Latency"**
- `avg_post_review_merge_hours ≤ 15` → green **"▲ Normal CI"**

---

### 4 — Issue Resolution Time
**What it measures:** Time from issue creation to closure. Measures triage velocity
and defect backlog health.

**Formula:**
```
Issue Resolution Time (hours) = closed_at − created_at
AVG across: WHERE state = 'closed'
              AND closed_at IS NOT NULL
              AND is_pull_request = FALSE
```
Pull requests surfaced by the GitHub Issues API are excluded by the
`is_pull_request = FALSE` flag.

**KPI badge:** Always **"Tickets"** (purple).

---

### Weighted averages on the KPI row
When multiple repositories are selected, the four KPI cards show a single number.
This is a **count-weighted average**, not a simple mean of means. For PR Cycle Time:

```
Weighted Avg Cycle = Σ (avg_cycle_time_hours[i] × total_merged_prs[i])
                     ─────────────────────────────────────────────────
                              Σ total_merged_prs[i]
```

The same pattern applies to Review Time (weighted by `total_reviewed_prs`),
Post-Review Merge Time (weighted by `total_post_reviewed_merged_prs`), and
Issue Resolution Time (weighted by `total_closed_issues`).

---

## Page 1 — Overview

### KPI Row (4 cards, top of page)
Each card has:
- **Title** with Lucide icon (Clock, MessageSquare, GitMerge, CheckCircle).
- **Info button (↗)** — hover or click to open a floating popover with the metric
  definition, formula, and SQL note. Repositions to avoid viewport edges; dismiss
  with Escape or by moving the cursor away.
- **Big number** in hours (1 decimal place, weighted average).
- **Status badge** — see per-metric thresholds above.
- **Caption** — the event pair (e.g. "Created → Merged (42 total merged PRs)").

---

### Chart 1 — PR Cycle Velocity & Moving Trend (left column, top)
A `ComposedChart` (Recharts library):
- **Green area + solid line** (`#22C55E`) — individual PR cycle time per merged PR,
  ordered chronologically by `merged_at`. X-axis labels: `PR #N`.
- **Dashed orange line** (`#F97316`) — 3-PR moving average (server-computed).

The **headline stat** in the card header shows the most recent moving average value
(last element of the trends array). Hover any data point for a dark tooltip showing
the PR title, repository name, cycle time, and moving average.

---

### Chart 2 — Workflow Latency Decomposition (left column, bottom)
A grouped `BarChart` with two bars per repository:
- **Green bar** (`#22C55E`) — `avg_review_time_hours` (Review Wait Time).
- **Orange bar** (`#F97316`) — `avg_post_review_merge_hours` (Post-Review Merge Time).

The **headline stat** shows the highest review wait value across all selected repos.
Hover bars for exact values.

---

### PR Activity Heatmap (right column of Overview)
A 6-row × 7-column grid. Rows = 4-hour time blocks; columns = days of the week.
Each cell = count of PRs **created** in that day+time slot.

| Grid row label | Hours covered (UTC of server) |
|---|---|
| `12am` (renders as `12am`) | 00:00–03:59 |
| `4am` | 04:00–07:59 |
| `8am` | 08:00–11:59 |
| `12am` **(renders as `12pm`)** | 12:00–15:59 |
| `4pm` | 16:00–19:59 |
| `8pm` | 20:00–23:59 |

> The backend labels the noon block `"12am"` internally, but the UI renders it as
> `"12pm"` — this is an intentional display alias in the JSX.

**Cell colour by PR count:**
| Count | Colour | CSS class |
|---|---|---|
| 0 | Muted grey | `density-0` |
| 1–2 | Muted green `#166534` | `density-1` |
| 3–5 | Vibrant green `#22C55E` | `density-2` |
| > 5 | Warm orange `#F97316` | `density-3` |

**Activity Insights panel** (below the grid):
| Insight card | What it shows |
|---|---|
| Peak Activity Window | Day + time block of the single highest-count cell |
| Most Active Day | Weekday with the highest total PR creation sum across all blocks |
| Total PRs in Period | `heatmap.total_prs` from the API |
| Activity Concentration | peak cell count ÷ total PRs × 100% |

**Three-stat summary row** (bottom of the card):
| Stat | Hours | Source |
|---|---|---|
| Daytime (12pm–6pm) | Hours 12–17 | `heatmap.daytime_pct` |
| Morning (6am–12pm) | Hours 6–11 | `heatmap.morning_pct` |
| Evening (6pm–6am) | Hours 18–23 and 0–5 | `heatmap.evening_pct` |

**Workflow Note** — auto-generated sentence: if `daytime_pct ≥ 50` it says "concentrated
batch delivery during core development hours"; otherwise "distributed submission timing
throughout the day."

---

### Bottleneck Carousel (bottom-left of Overview)
A navigable card that surfaces automatically detected workflow problems.

Each **slide** contains:
- **Type tag** (Sparkles icon) — the category name.
- **Repo badge** — which repository or pair the finding applies to.
- **Headline** — one-sentence summary with actual metric numbers.
- **Detail text** — root-cause explanation.
- **Recommendation pill** (⚡ icon) — an actionable fix suggestion.

**Navigation:** ◀ / ▶ buttons or the pill-bar indicators at the bottom of the card.
The carousel state is **shared** between Overview and Bottlenecks — changing a slide
on one page reflects on the other.

**Detection thresholds (exact code):**

| Slide type | Trigger |
|---|---|
| **Review Bottleneck** | `avg_review_time_hours > 12` for any repo |
| **CI & Merge Latency** | `avg_post_review_merge_hours > 15` for any repo |
| **Issue Backlog Drag** | `avg_issue_resolution_hours > 48` for any repo |
| **Cross-Repo Disparity** | ≥ 2 repos with review data; computes slowest ÷ fastest ratio |
| **Optimal Flow** | None of the above fired; all within healthy targets |
| **No Data** | No PRs, reviews, or issues exist for the selection |

---

### Repository Workflow Metrics Breakdown table (bottom-right of Overview)
One row per selected repository.

| Column | Source |
|---|---|
| Repository | `full_name` (e.g. `owner/repo`) |
| Merged PRs | `total_merged_prs` |
| Avg Cycle Time | `avg_cycle_time_hours hrs` (bold) |
| Median Cycle | `median_cycle_time_hours hrs` |
| Avg Review Wait | `avg_review_time_hours hrs` |
| Post-Review Latency | `avg_post_review_merge_hours hrs` |
| Closed Issues | `total_closed_issues` count + `avg_issue_resolution_hours`h avg |
| **Status** | Badge — see rules below |

**Status badge rules (this table):**
- `avg_review_time_hours > 12` → amber **"Review Bottleneck"**
- `avg_review_time_hours > 0 AND ≤ 6` → green **"High Velocity"**
- Otherwise → purple **"Standard"**

---

## Page 2 — Bottlenecks

### Hero section
Amber "Workflow Diagnostics" badge. Title: *"Repository Bottlenecks & Latency
Decomposition"*. Describes decomposing cycle time into two root-cause segments.

### Full-width Bottleneck Carousel
Identical slides and navigation to the Overview carousel; shared state.

### Review Wait vs Post-Review Merge Comparison chart
Same grouped bar chart (green Review Wait + orange Post-Review Merge) as on Overview,
but rendered at full page width. Headline stat = **peak review wait** across selected repos.

### Repository Bottleneck Matrix table
Different column set from the Overview table:

| Column | Source |
|---|---|
| Repository | `full_name` |
| Review Wait | `avg_review_time_hours hrs` |
| Post-Review | `avg_post_review_merge_hours hrs` |
| Total Cycle | `avg_cycle_time_hours hrs` (bold) |
| **Classification** | Badge — see rules below |

**Classification badge rules (this table):**
- `avg_review_time_hours > 12` → amber **"Review Queue Delay"**
- `avg_post_review_merge_hours > 15` (and review ≤ 12) → amber **"CI Merge Friction"**
- Neither → green **"High Velocity"**

### Explanatory section (four boxes)
1. **Review Wait Time Bottleneck** — > 12 hrs signals reviewer overload or oversized PRs;
   fix with CODEOWNERS and smaller PR size limits.
2. **Post-Review Merge Latency** — > 15 hrs signals slow CI, flaky tests, or secondary
   approvals; fix with parallelised runners and auto-merge.
3. **Cycle Time Imbalance Ratio** — healthy split is ~40–50% each phase; > 70% in one
   phase is the remediation target.
4. **Recommended Remediation** — 4-hour review SLA, daily review blocks,
   CI runtime < 15 minutes, merge queues.

---

## Page 3 — Trends

### Hero section
Purple "Velocity Trajectory" badge. Title: *"PR Cycle Time & Moving Average Velocity
Trends"*. Describes tracking sequential cycle time alongside smoothed 3-PR moving
averages computed via PostgreSQL window functions.

### Summary metric cards (4 cards in a row)

| Card | Value | Derivation |
|---|---|---|
| Current 3-PR Moving Avg | `{last entry}.moving_avg_3_prs_hours hrs` | Last element in the trends array |
| Fastest PR Cycle Time (green) | minimum `cycle_time_hours` in the dataset | `Math.min(...)` on the client |
| Peak PR Cycle Time (amber) | maximum `cycle_time_hours` | `Math.max(...)` on the client |
| Analyzed Merged PRs | count | `trendChartData.length` |

### Sequential PR Cycle Time vs 3-PR Moving Average chart
A large `ComposedChart`:
- **Green area + solid line** (`#22C55E`) — `Cycle Time (Hours)` for each merged PR,
  ordered chronologically by `merged_at`. X-axis: `PR #N`.
- **Dashed orange line** (`#F97316`) — `3-PR Moving Avg`.

**Exact SQL for the moving average (from `main.py`):**
```sql
ROUND(
  AVG(EXTRACT(EPOCH FROM (pr.merged_at - pr.created_at)) / 3600)
  OVER (
    PARTITION BY repo_id
    ORDER BY merged_at
    ROWS BETWEEN 2 PRECEDING AND CURRENT ROW
  )::numeric,
  2
) AS moving_avg_3_prs_hours
```
This is a 3-row sliding window ordered by merge time, partitioned per repository.
- PR #1 in a repo → average of 1 PR (itself).
- PR #2 → average of 2 PRs.
- PR #3 onwards → average of exactly 3 PRs.

The window is computed **before** being returned, inside the SQL, so it always reflects
only the PRs matching the active date and repository filter.

**Tooltip on hover:** PR title, repository name, cycle time, moving average.

**Interpreting the chart:**
- Declining moving average → team is shipping faster, less validation friction.
- Rising moving average → accumulating technical debt, larger PR scope, or worsening CI.

### Explanatory section (three boxes)
1. **PR Cycle Time Calculation** — `merged_at − created_at`; covers review, revision,
   CI testing, and deployment.
2. **PostgreSQL Window Function Computation** — exact SQL shown above.
3. **Interpreting Trajectory** — declining = good; ascending = investigate CI and PR size.

---

## Page 4 — Heatmap

### Hero section
Green "Development Cadence" badge. Title: *"PR Activity & Engineering Cadence Heatmap"*.

### Expanded PR Activity Heatmap
The same `HeatmapCard` component as on Overview, but full page width, with title
*"Expanded Weekly PR Submission Heatmap"* and subtext *"Green indicates moderate activity;
warm orange indicates peak pull request volume"*. All cells, legend, activity insights
panel, three-stat summary, and workflow note are identical to the Overview version.

### Explanatory section (three boxes)
1. **Spotting Batching vs Continuous Flow** — high-orange clusters on Thu/Fri afternoons
   reveal "batch-and-dump" behaviour that overwhelms reviewers; encourage smaller,
   continuous PRs spread evenly across the week.
2. **Aligning Reviewer Availability** — scheduling review focus hours right after peak
   PR creation intervals reduces first-review wait dramatically.
3. **Monitoring Off-Hours Work & Burnout Risk** — persistent evening/night activity
   (6pm–6am) signals unsustainable pace; engineering managers should use this data to
   monitor team health.

---

## Repository Management — Full Behaviour Reference

### Two-step repository addition
1. Enter `owner/repository`, `https://github.com/owner/repository`, or
   `git@github.com:owner/repository` in the import form.
2. **Validate** → backend calls `GET https://api.github.com/repos/{owner}/{repo}`.
   - 404 from GitHub → "not found or inaccessible" error.
   - 409 from DevPulse → "already configured" error.
   - 403/401 from GitHub → "access forbidden" error.
3. **Confirm Add** → backend calls the collector's `collect_single_repo()` with
   `max_prs=15, max_issues=30`. The collector paginates using RFC 5988 `Link` headers,
   respects `X-RateLimit-Remaining`, and auto-sleeps when the rate limit is hit.

### Removing a repository
Deletes the `repository_owners(user_id, repository_id)` row only. All rows in
`pull_requests`, `reviews`, `issues`, and `repositories` are retained. If the same
GitHub repo is later added again (by any user), ingestion picks up where it left off.

### Filter-only deselection
Unchecking a repo in the modal hides it from analytics without deleting data. It
reappears checked the next time you open the modal (unless you removed it with —).

---

## Status Badge Reference

### KPI Cards
| Metric | Condition | Badge |
|---|---|---|
| PR Cycle Time | always | purple "Cycle Velocity" |
| PR Review Time | > 12 hrs | amber "▼ Bottleneck" |
| PR Review Time | ≤ 12 hrs | green "▲ High Velocity" |
| Post-Review Merge | > 15 hrs | amber "▼ CI Latency" |
| Post-Review Merge | ≤ 15 hrs | green "▲ Normal CI" |
| Issue Resolution | always | purple "Tickets" |

### Overview Table — Status Column
| Condition | Badge |
|---|---|
| `avg_review_time_hours > 12` | amber "Review Bottleneck" |
| `avg_review_time_hours > 0 AND ≤ 6` | green "High Velocity" |
| otherwise | purple "Standard" |

### Bottlenecks Table — Classification Column
| Condition | Badge |
|---|---|
| `avg_review_time_hours > 12` | amber "Review Queue Delay" |
| `avg_post_review_merge_hours > 15` (and review ≤ 12) | amber "CI Merge Friction" |
| neither | green "High Velocity" |

---

## Data Flow and Architecture

```
GitHub REST API v3
        │
        ▼  collector.py
        │  • RFC 5988 Link-header pagination
        │  • X-RateLimit-Remaining tracking + auto-sleep
        │  • Exponential backoff (3 retries, 2^attempt delay)
        │  • Populates: repositories, developers, pull_requests,
        │               reviews (→ sets first_reviewed_at), issues
        ▼
PostgreSQL (Neon cloud or local)
        │
        ▼  FastAPI  main.py
        │
        ├── GET  /api/repositories          → user's configured repos
        ├── POST /api/repositories/validate → GitHub existence check (no DB write)
        ├── POST /api/repositories          → full ingest + ownership link
        ├── DELETE /api/repositories/{id}  → remove ownership (keep data)
        │
        ├── GET /api/metrics/summary        → 4 KPIs per repo (CTE query, filterable)
        ├── GET /api/metrics/trends         → per-PR cycle time + window-fn moving avg
        ├── GET /api/metrics/heatmap        → PR count by DOW × 4-hour block
        │
        ├── POST /api/auth/signup           → Argon2id hash, insert user, return JWT
        ├── POST /api/auth/login            → verify hash, return JWT
        ├── GET  /api/auth/me               → validate token, return user record
        └── GET  /api/health                → DB connectivity check
        │
        ▼  React SPA  (Vite, App.jsx)
        Overview | Bottlenecks | Trends | Heatmap
```

**Per-user data isolation:** Every query to metrics, trends, heatmap, and repository
endpoints includes `WHERE ro.user_id = <id-from-JWT-claim>`. The user ID comes from
the server-signed token, not from the request body, so it cannot be forged.

---

## Common Questions

**"Which page shows the activity heatmap?"**
The heatmap appears on both the **Overview** tab (right column) and the **Heatmap** tab
(full-width, expanded). Open the **Heatmap** tab from the navbar for the full view with
the explanatory section.

**"How is PR cycle time calculated?"**
`merged_at − created_at` for each merged PR, in hours, averaged across all merged PRs
for the selected repositories and date range. See the Metric Definitions section above
for the exact SQL and the weighted-average explanation.

**"What does the amber/orange badge on PR Review Time mean?"**
The average review wait time exceeds 12 hours. This means PRs are sitting unreviewed
for more than half a working day before receiving first feedback. The Bottlenecks page
has a carousel slide with a specific recommendation if this threshold is breached.

**"What does the green 'High Velocity' badge mean?"**
On the KPI card for PR Review Time it means `avg_review_time_hours ≤ 12`. In the
repository table it means `avg_review_time_hours ≤ 6` — a stricter threshold that
signals an exceptionally fast review process.

**"Why does Median Cycle appear in the table but not the KPI card?"**
The KPI card shows the weighted-average mean because it aggregates across multiple
repos. The per-repo table shows both the mean (`avg_cycle_time_hours`) and the median
(`median_cycle_time_hours`). The median is computed with
`PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY ...)` in PostgreSQL.

**"What happens when no data is in range?"**
The KPI cards show `0.0 hrs`. Charts show an empty-state box ("No merged PR records
found in this selection."). The bottleneck carousel shows a "No Data" slide with
guidance to broaden the date range or add more repositories.
