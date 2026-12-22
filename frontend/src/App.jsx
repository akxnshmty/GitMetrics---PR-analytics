import React, { useState, useEffect, useRef, useCallback, useMemo, useId } from 'react';
import ReactDOM from 'react-dom';
import {
  Activity,
  Clock,
  CheckCircle,
  AlertTriangle,
  GitMerge,
  MessageSquare,
  RefreshCw,
  Calendar,
  Layers,
  ArrowUpRight,
  TrendingUp,
  BarChart2,
  Sparkles,
  GitPullRequest,
  Search,
  Filter,
  ChevronLeft,
  ChevronRight,
  ChevronDown,
  Info,
  Zap,
  ShieldAlert,
  Compass,
  FileText,
  Plus,
  X,
  Minus,
  Check
} from 'lucide-react';
import { apiFetch, AuthProvider, AuthRouter, useAuth } from './auth.jsx';
import { BackendReadinessProvider, BackendWakeupStatus } from './readiness.jsx';
import ChatWidget from './ChatWidget.jsx';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  ComposedChart,
  Area,
  Line
} from 'recharts';

// Metric Definitions for Interactive KPI Information Popovers
const KPI_DEFINITIONS = {
  cycle_time: {
    title: 'Average PR Cycle Time',
    whatItShows:
      'Measures the total elapsed duration from when a pull request is created until it is merged into the default branch. This indicates overall engineering delivery velocity and code release cadence.',
    formula: 'AVG(merged_at − created_at) / 3600',
    note: 'Calculated in PostgreSQL across all merged pull requests within the active repository and time filter (WHERE merged_at IS NOT NULL).'
  },
  review_time: {
    title: 'Average PR Review Time',
    whatItShows:
      'Measures the initial queue wait time from pull request creation until the first peer review or approval is submitted. It isolates reviewer responsiveness and highlights pull request queue bottlenecks.',
    formula: 'AVG(first_reviewed_at − created_at) / 3600',
    note: 'Calculated in PostgreSQL across all pull requests that have received peer review within the active filter (WHERE first_reviewed_at IS NOT NULL).'
  },
  post_review_time: {
    title: 'Post-Review Merge Time',
    whatItShows:
      'Measures the turnaround duration from the first peer review to the final merge. Captures developer revision rounds, CI/CD automated test suite execution duration, and final merge authorization.',
    formula: 'GREATEST(0, avg_cycle_time_hours − avg_review_time_hours)',
    note: 'Computed in the PostgreSQL analytical view repo_workflow_metrics to isolate CI/merge verification latency from initial review wait time.'
  },
  issue_resolution: {
    title: 'Issue Resolution Time',
    whatItShows:
      'Measures the end-to-end turnaround time from when an issue ticket or bug report is created until it is closed. Demonstrates team triage velocity and defect backlog health.',
    formula: 'AVG(closed_at − created_at) / 3600',
    note: 'Calculated in PostgreSQL across all closed non-PR issues in the active scope (issues WHERE state = \'closed\' AND is_pull_request = FALSE).'
  }
};

// Interactive KPI Information Popover — rendered into document.body via React portal.
// Uses fixed viewport coordinates, boundary clamping, and z-index 99999 so it renders
// directly above every dashboard card and chart without being clipped by parent stacking contexts.
function KpiInfoPopover({ kpiKey }) {
  const [isOpen, setIsOpen] = useState(false);
  const [coords, setCoords] = useState({ top: 0, left: 0, placement: 'bottom' });
  const triggerRef = useRef(null);
  const popoverRef = useRef(null);
  const hideTimerRef = useRef(null);
  const popoverId = useId();
  const info = KPI_DEFINITIONS[kpiKey];

  // Calculate popover position from trigger rect in viewport space
  const updatePosition = useCallback(() => {
    if (!triggerRef.current) return;
    const rect = triggerRef.current.getBoundingClientRect();
    const POPOVER_W = 320;
    const measuredHeight = popoverRef.current?.offsetHeight || 240;
    const viewportW = window.innerWidth;
    const viewportH = window.innerHeight;

    // Align right edge with trigger button right edge
    let left = rect.right - POPOVER_W;
    const minLeft = 14;
    const maxLeft = Math.max(minLeft, viewportW - POPOVER_W - 14);
    left = Math.max(minLeft, Math.min(left, maxLeft));

    // Vertical placement: default open downward; flip upward if insufficient bottom space
    let top = rect.bottom + 8;
    let placement = 'bottom';
    const spaceBelow = viewportH - rect.bottom;
    const spaceAbove = rect.top;

    if (spaceBelow < measuredHeight + 16 && spaceAbove > spaceBelow) {
      top = Math.max(14, rect.top - measuredHeight - 8);
      placement = 'top';
    } else {
      top = Math.max(14, Math.min(top, viewportH - measuredHeight - 14));
    }

    setCoords({ top, left, placement });
  }, []);

  const show = useCallback(() => {
    clearTimeout(hideTimerRef.current);
    updatePosition();
    setIsOpen(true);
  }, [updatePosition]);

  const hide = useCallback(() => {
    // Generous delay allows cursor to transition smoothly between button and popover
    hideTimerRef.current = setTimeout(() => setIsOpen(false), 240);
  }, []);

  const cancelHide = useCallback(() => {
    clearTimeout(hideTimerRef.current);
  }, []);

  // Re-measure position once mounted in the portal so flipped popovers never leave a gap
  useEffect(() => {
    if (!isOpen) return;
    updatePosition();
    const onScroll = () => updatePosition();
    const onResize = () => updatePosition();
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', onResize);
    };
  }, [isOpen, updatePosition]);

  // Dismiss on Escape key
  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e) => {
      if (e.key === 'Escape') setIsOpen(false);
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [isOpen]);

  useEffect(() => () => clearTimeout(hideTimerRef.current), []);

  if (!info) return null;

  const popoverEl = isOpen
    ? ReactDOM.createPortal(
        <div
          id={popoverId}
          ref={popoverRef}
          className={`kpi-popover placement-${coords.placement}`}
          style={{ top: `${coords.top}px`, left: `${coords.left}px`, position: 'fixed' }}
          onMouseEnter={cancelHide}
          onMouseLeave={hide}
          role="tooltip"
        >
          <div className="popover-header-title">
            <Info size={14} className="popover-title-icon" />
            <span>{info.title}</span>
          </div>
          <div className="popover-section">
            <span className="popover-section-label">WHAT THIS METRIC SHOWS</span>
            <p className="popover-text">{info.whatItShows}</p>
          </div>
          <div className="popover-divider" />
          <div className="popover-section">
            <span className="popover-section-label">HOW IT IS CALCULATED</span>
            <div className="popover-formula-box">
              <code>{info.formula}</code>
            </div>
            <p className="popover-note">{info.note}</p>
          </div>
        </div>,
        document.body
      )
    : null;

  return (
    <>
      <button
        ref={triggerRef}
        type="button"
        className={`kpi-arrow-icon ${isOpen ? 'active' : ''}`}
        onMouseEnter={show}
        onMouseLeave={hide}
        onFocus={show}
        onBlur={hide}
        onClick={() => setIsOpen((prev) => !prev)}
        aria-label={`View metric details for ${info.title}`}
        aria-expanded={isOpen}
        aria-controls={isOpen ? popoverId : undefined}
      >
        <ArrowUpRight size={13} />
      </button>
      {popoverEl}
    </>
  );
}

// Activity Insights Computation from Real Backend Heatmap Data
function buildAnalyticsParams(repoIds, days, dateRange) {
  const params = new URLSearchParams();
  if (repoIds !== null) {
    if (repoIds.length === 0) params.append('repo_ids', '0');
    else repoIds.forEach((id) => params.append('repo_ids', String(id)));
  }
  if (days === 'custom' && dateRange.startDate && dateRange.endDate) {
    params.set('start_date', dateRange.startDate);
    params.set('end_date', dateRange.endDate);
  } else if (days !== 'all' && days !== 'custom') {
    params.set('days', days);
  }
  return params;
}

function getLocalDateString() {
  const now = new Date();
  return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}

function weightedAverage(metrics, valueKey, countKey) {
  const totalCount = metrics.reduce((sum, metric) => sum + metric[countKey], 0);
  if (totalCount === 0) return '0.0';
  const weightedTotal = metrics.reduce(
    (sum, metric) => sum + metric[valueKey] * metric[countKey],
    0
  );
  return (weightedTotal / totalCount).toFixed(1);
}

function computeHeatmapInsights(heatmap) {
  if (!heatmap || !heatmap.cells || heatmap.total_prs === 0) {
    return {
      hasData: false,
      peakWindow: '—',
      peakWindowSub: 'No PR activity',
      mostActiveDay: '—',
      mostActiveDaySub: 'No PR activity',
      totalPrs: 0,
      concentrationPct: '0.0%'
    };
  }

  const cells = heatmap.cells;
  const totalPrs = heatmap.total_prs;

  // 1. Peak Activity Window (cell with highest count)
  let peakCell = cells[0];
  for (const c of cells) {
    if (c.count > (peakCell ? peakCell.count : 0)) {
      peakCell = c;
    }
  }

  const blockRangeMap = {
    '00am': '12am – 4am',
    '4am': '4am – 8am',
    '8am': '8am – 12pm',
    '12am': '12pm – 4pm',
    '4pm': '4pm – 8pm',
    '8pm': '8pm – 12am'
  };

  const dayFullNames = {
    Sun: 'Sunday',
    Mon: 'Monday',
    Tue: 'Tuesday',
    Wed: 'Wednesday',
    Thu: 'Thursday',
    Fri: 'Friday',
    Sat: 'Saturday'
  };

  const peakWindow =
    peakCell && peakCell.count > 0
      ? `${peakCell.day} ${blockRangeMap[peakCell.time_block] || peakCell.time_block}`
      : '—';
  const peakWindowSub =
    peakCell && peakCell.count > 0
      ? `${peakCell.count} PRs created`
      : 'No PR activity';

  // 2. Most Active Day (weekday with highest sum of PR creations)
  const daySums = { Sun: 0, Mon: 0, Tue: 0, Wed: 0, Thu: 0, Fri: 0, Sat: 0 };
  for (const c of cells) {
    daySums[c.day] = (daySums[c.day] || 0) + c.count;
  }

  let topDay = 'Sun';
  let topDayCount = -1;
  for (const [day, count] of Object.entries(daySums)) {
    if (count > topDayCount) {
      topDayCount = count;
      topDay = day;
    }
  }

  const mostActiveDay = topDayCount > 0 ? (dayFullNames[topDay] || topDay) : '—';
  const mostActiveDaySub =
    topDayCount > 0
      ? `${topDayCount} PRs (${Math.round((topDayCount / totalPrs) * 100)}% of total)`
      : 'No PR activity';

  // 3. Activity Concentration (percentage during peak window)
  const peakCount = peakCell ? peakCell.count : 0;
  const concentrationPct =
    totalPrs > 0 && peakCount > 0
      ? `${((peakCount / totalPrs) * 100).toFixed(1)}%`
      : '0.0%';

  return {
    hasData: true,
    peakWindow,
    peakWindowSub,
    mostActiveDay,
    mostActiveDaySub,
    totalPrs,
    concentrationPct
  };
}

// Reusable PR Activity Heatmap Card with Compact Activity Insights
function HeatmapCard({ heatmap, hoveredCell, setHoveredCell, title, subtext }) {
  const timeBlocks = ['00am', '4am', '8am', '12am', '4pm', '8pm'];
  const daysOfWeek = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

  const getHeatmapDensityClass = (count) => {
    if (!count || count === 0) return 'density-0';
    if (count <= 2) return 'density-1'; // Muted Green #166534
    if (count <= 5) return 'density-2'; // Vibrant Green #22C55E
    return 'density-3'; // Warm Orange #F97316
  };

  const insights = useMemo(() => computeHeatmapInsights(heatmap), [heatmap]);

  return (
    <div className="heatmap-card">
      <div className="heatmap-card-top">
        <div className="card-header-flex">
          <div>
            <div className="card-title-badge">
              <Calendar size={14} className="card-title-icon" />
              <span>{title || 'PR Activity Heatmap'}</span>
            </div>
            <p className="card-subtext">
              {subtext || 'Pull request creation patterns by day and time of day'}
            </p>
          </div>

          {/* Heatmap Legend with Green & Orange Swatches */}
          <div className="heatmap-legend-row">
            <div className="heatmap-legend-item">
              <span className="heatmap-swatch-empty" />
              <span>0 PRs</span>
            </div>
            <div className="heatmap-legend-item">
              <span className="heatmap-swatch-low" />
              <span>1–2 PRs</span>
            </div>
            <div className="heatmap-legend-item">
              <span className="heatmap-swatch-mid" />
              <span>3–5 PRs</span>
            </div>
            <div className="heatmap-legend-item">
              <span className="heatmap-swatch-high" />
              <span>&gt; 5 PRs</span>
            </div>
          </div>
        </div>

        {/* Heatmap Grid */}
        <div className="heatmap-grid-container">
          {timeBlocks.map((block) => (
            <div key={block} className="heatmap-row">
              <span className="heatmap-time-label">
                {block === '12am' ? '12pm' : block}
              </span>
              <div className="heatmap-cells-group">
                {daysOfWeek.map((day) => {
                  const cell = heatmap?.cells?.find(
                    (c) => c.day === day && c.time_block === block
                  );
                  const count = cell ? cell.count : 0;
                  return (
                    <div
                      key={`${day}-${block}`}
                      className={`heatmap-cell ${getHeatmapDensityClass(count)}`}
                      title={`${day} @ ${block === '12am' ? '12pm' : block}: ${count} PRs created`}
                      onMouseEnter={() => setHoveredCell({ day, block, count })}
                      onMouseLeave={() => setHoveredCell(null)}
                    />
                  );
                })}
              </div>
            </div>
          ))}

          {/* Day Labels Bottom Header */}
          <div className="heatmap-days-header">
            <span className="heatmap-time-label" />
            {daysOfWeek.map((day) => (
              <span key={day} className="heatmap-day-label">
                {day}
              </span>
            ))}
          </div>
        </div>
      </div>

      {/* Activity Insights Section (Requirement 3) */}
      <div className="activity-insights-section">
        <div className="activity-insights-header">
          <Sparkles size={12} className="text-purple-400" />
          <span>Activity Insights</span>
        </div>
        <div className="activity-insights-grid">
          <div className="insight-metric-box">
            <span className="insight-metric-label">Peak Activity Window</span>
            <span className="insight-metric-value">{insights.peakWindow}</span>
            <span className="insight-metric-sub">{insights.peakWindowSub}</span>
          </div>
          <div className="insight-metric-box">
            <span className="insight-metric-label">Most Active Day</span>
            <span className="insight-metric-value">{insights.mostActiveDay}</span>
            <span className="insight-metric-sub">{insights.mostActiveDaySub}</span>
          </div>
          <div className="insight-metric-box">
            <span className="insight-metric-label">Total PRs in Period</span>
            <span className="insight-metric-value">{insights.totalPrs}</span>
            <span className="insight-metric-sub">Across selected timeframe</span>
          </div>
          <div className="insight-metric-box">
            <span className="insight-metric-label">Activity Concentration</span>
            <span className="insight-metric-value">{insights.concentrationPct}</span>
            <span className="insight-metric-sub">During busiest window</span>
          </div>
        </div>
      </div>

      <div className="heatmap-card-bottom">
        {/* Heatmap 3-Stat Summary */}
        <div className="heatmap-stats-summary">
          <div className="heatmap-stat-item">
            <span className="heatmap-stat-val">{heatmap?.daytime_pct ?? 0}%</span>
            <span className="heatmap-stat-lbl">Daytime (12pm–6pm)</span>
          </div>
          <div className="heatmap-stat-item">
            <span className="heatmap-stat-val">{heatmap?.morning_pct ?? 0}%</span>
            <span className="heatmap-stat-lbl">Morning (6am–12pm)</span>
          </div>
          <div className="heatmap-stat-item">
            <span className="heatmap-stat-val">{heatmap?.evening_pct ?? 0}%</span>
            <span className="heatmap-stat-lbl">Evening (6pm–6am)</span>
          </div>
        </div>

        {/* AI / Workflow Note Box */}
        <div className="ai-note-box">
          <Sparkles size={14} className="ai-note-icon" />
          <span>
            <strong>Workflow Note:</strong>{' '}
            {insights.hasData ? (
              `${heatmap?.daytime_pct ?? 0}% of pull requests are submitted during daytime windows (12pm–6pm), indicating ${
                (heatmap?.daytime_pct ?? 0) >= 50
                  ? 'concentrated batch delivery during core development hours.'
                  : 'distributed submission timing throughout the day.'
              }`
            ) : (
              'No pull request submissions recorded for the active filter.'
            )}
          </span>
        </div>
      </div>
    </div>
  );
}


// Custom dark tooltips with green and coral styling
function CustomBarTooltip({ active, payload, label }) {
  if (active && payload && payload.length) {
    return (
      <div className="custom-tooltip-box">
        <div className="tooltip-title-text">{label}</div>
        {payload.map((entry, index) => (
          <div key={`bar-tip-${index}`} className="tooltip-item-row">
            <span className="tooltip-key">
              <span className="legend-box" style={{ backgroundColor: entry.color }} />
              {entry.name}:
            </span>
            <span className="tooltip-value-highlight">{entry.value} hrs</span>
          </div>
        ))}
      </div>
    );
  }
  return null;
}

function CustomTrendTooltip({ active, payload, label }) {
  if (active && payload && payload.length) {
    const data = payload[0].payload;
    return (
      <div className="custom-tooltip-box">
        <div className="tooltip-title-text">{data.pr} — {data.repo}</div>
        <div className="tooltip-item-row">
          <span className="tooltip-key">
            <span className="legend-line" style={{ backgroundColor: '#22C55E' }} />
            Cycle Time:
          </span>
          <span className="tooltip-value-highlight">{data['Cycle Time (Hours)']} hrs</span>
        </div>
        <div className="tooltip-item-row">
          <span className="tooltip-key">
            <span className="legend-line" style={{ backgroundColor: '#F97316' }} />
            3-PR Moving Avg:
          </span>
          <span className="tooltip-value-highlight">{data['3-PR Moving Avg']} hrs</span>
        </div>
      </div>
    );
  }
  return null;
}

function Dashboard() {
  const { user, logout, navigate } = useAuth();
  const [metrics, setMetrics] = useState([]);
  const [repositories, setRepositories] = useState([]);
  const [trends, setTrends] = useState([]);
  const [heatmap, setHeatmap] = useState(null);
  const [selectedRepoIds, setSelectedRepoIds] = useState(null);
  const [selectedDays, setSelectedDays] = useState('all');
  const [customDateRange, setCustomDateRange] = useState({ startDate: '', endDate: '' });
  const [draftDateRange, setDraftDateRange] = useState({ startDate: '', endDate: '' });
  const [activeTab, setActiveTab] = useState('overview');
  const [systemHealth, setSystemHealth] = useState(null);
  const [healthCheckPending, setHealthCheckPending] = useState(true);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [hoveredCell, setHoveredCell] = useState(null);
  const [carouselIndex, setCarouselIndex] = useState(0);
  const [isAddRepoModalOpen, setIsAddRepoModalOpen] = useState(false);
  const [isDateRangeModalOpen, setIsDateRangeModalOpen] = useState(false);
  const [isAddingRepoFormOpen, setIsAddingRepoFormOpen] = useState(false);
  const [draftSelectedRepoIds, setDraftSelectedRepoIds] = useState([]);
  const [newRepoInput, setNewRepoInput] = useState('');
  const [newRepoStatus, setNewRepoStatus] = useState({ type: '', message: '' });
  const [isAddingRepository, setIsAddingRepository] = useState(false);
  const [validatedRepository, setValidatedRepository] = useState(null);
  const [dateRangeError, setDateRangeError] = useState('');
  const selectedRepoKey = selectedRepoIds === null ? 'all' : selectedRepoIds.join(',');
  const initialLoadRef = useRef(false);

  // Reset carousel when repository selection changes
  useEffect(() => {
    setCarouselIndex(0);
  }, [selectedRepoKey]);

  useEffect(() => {
    const showInitialLoader = !initialLoadRef.current;
    initialLoadRef.current = true;
    fetchInitialData(showInitialLoader);
    fetchTrends(selectedRepoIds, selectedDays, customDateRange);
    fetchHeatmap(selectedRepoIds, selectedDays, customDateRange);
  }, [selectedDays, selectedRepoKey, customDateRange.startDate, customDateRange.endDate]);

  useEffect(() => {
    if (!isAddRepoModalOpen && !isDateRangeModalOpen) return undefined;
    const handleEscape = (event) => {
      if (event.key === 'Escape') {
        if (isDateRangeModalOpen) setIsDateRangeModalOpen(false);
        else closeAddRepoModal();
      }
    };
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [isAddRepoModalOpen, isDateRangeModalOpen]);

  const fetchInitialData = async (showLoading = true, repoSelection = selectedRepoIds) => {
    if (showLoading) setLoading(true);
    try {
      // 1. Health check
      setHealthCheckPending(true);
      try {
        const healthRes = await apiFetch('/api/health');
        if (healthRes.ok) {
          setSystemHealth(await healthRes.json());
        } else {
          setSystemHealth({
            status: 'unavailable',
            database: systemHealth?.database || 'PostgreSQL',
            postgres_connected: false
          });
        }
      } catch {
        setSystemHealth({
          status: 'unavailable',
          database: systemHealth?.database || 'PostgreSQL',
          postgres_connected: false
        });
      } finally {
        setHealthCheckPending(false);
      }

      // 2. Repositories list
      const reposRes = await apiFetch('/api/repositories');
      if (reposRes.ok) {
        const reposData = await reposRes.json();
        setRepositories(reposData);
      }

      // 3. Metrics Summary with optional time filter
      const params = buildAnalyticsParams(repoSelection, selectedDays, customDateRange);
      const query = params.toString() ? `?${params.toString()}` : '';
      const metricsRes = await apiFetch(`/api/metrics/summary${query}`);
      if (metricsRes.ok) {
        const metricsData = await metricsRes.json();
        setMetrics(metricsData.metrics || []);
      }
    } catch (err) {
      console.error('Failed to load dashboard data:', err);
    } finally {
      if (showLoading) setLoading(false);
    }
  };

  const fetchTrends = async (repoIds, days, dateRange) => {
    try {
      const params = buildAnalyticsParams(repoIds, days, dateRange);

      const qs = params.toString() ? `?${params.toString()}` : '';
      const res = await apiFetch(`/api/metrics/trends${qs}`);
      if (res.ok) {
        const data = await res.json();
        setTrends(data.trends || []);
      }
    } catch (err) {
      console.error('Failed to load trend metrics:', err);
    }
  };

  const fetchHeatmap = async (repoIds, days, dateRange) => {
    try {
      const params = buildAnalyticsParams(repoIds, days, dateRange);

      const qs = params.toString() ? `?${params.toString()}` : '';
      const res = await apiFetch(`/api/metrics/heatmap${qs}`);
      if (res.ok) {
        const data = await res.json();
        setHeatmap(data);
      }
    } catch (err) {
      console.error('Failed to load heatmap data:', err);
    }
  };

  const handleRefresh = async (repoSelection = selectedRepoIds) => {
    setRefreshing(true);
    try {
      await fetchInitialData(false, repoSelection);
      await fetchTrends(repoSelection, selectedDays, customDateRange);
      await fetchHeatmap(repoSelection, selectedDays, customDateRange);
    } finally {
      setRefreshing(false);
    }
  };

  const openRepositoryManager = () => {
    setDraftSelectedRepoIds(
      selectedRepoIds === null ? repositories.map((repo) => repo.id) : [...selectedRepoIds]
    );
    setIsAddingRepoFormOpen(false);
    setNewRepoInput('');
    setNewRepoStatus({ type: '', message: '' });
    setValidatedRepository(null);
    setIsAddRepoModalOpen(true);
  };

  const openRepositoryImport = () => {
    openRepositoryManager();
    setIsAddingRepoFormOpen(true);
  };

  const closeAddRepoModal = () => {
    setIsAddRepoModalOpen(false);
    setIsAddingRepoFormOpen(false);
    setIsAddingRepository(false);
    setNewRepoInput('');
    setNewRepoStatus({ type: '', message: '' });
    setValidatedRepository(null);
  };

  const handleAddRepository = async (event) => {
    event.preventDefault();
    const candidate = newRepoInput.trim();

    if (!candidate) {
      setNewRepoStatus({ type: 'error', message: 'Enter a repository name or GitHub URL.' });
      return;
    }

    if (!validatedRepository) {
      setIsAddingRepository(true);
      setNewRepoStatus({ type: 'info', message: 'Checking GitHub repository access…' });

      try {
        const response = await apiFetch('/api/repositories/validate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ full_name: candidate })
        });
        const payload = await response.json().catch(() => null);
        if (!response.ok) {
          throw new Error(payload?.detail || 'Repository validation failed.');
        }
        setValidatedRepository({ ...payload.repository, input: candidate });
        setNewRepoStatus({
          type: 'success',
          message: `Verified ${payload.repository.full_name}. Confirm to add and collect its metrics.`
        });
      } catch (error) {
        setNewRepoStatus({ type: 'error', message: error.message || 'Repository could not be validated.' });
      } finally {
        setIsAddingRepository(false);
      }
      return;
    }

    if (validatedRepository.input !== candidate) {
      setValidatedRepository(null);
      setNewRepoStatus({ type: 'error', message: 'Repository input changed. Validate it again before adding.' });
      return;
    }

    setIsAddingRepository(true);
    setNewRepoStatus({ type: 'info', message: 'Adding repository and collecting its latest data…' });

    try {
      const res = await apiFetch('/api/repositories', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ full_name: candidate })
      });

      const payload = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(payload?.detail || payload?.message || 'Repository validation failed.');
      }

      const addedRepo = payload.repository;
      setRepositories((current) => {
        const exists = current.some((repo) => repo.id === addedRepo.id || repo.full_name?.toLowerCase() === addedRepo.full_name?.toLowerCase());
        return exists ? current : [...current, addedRepo];
      });
      setDraftSelectedRepoIds((current) => [...new Set([...current, addedRepo.id])]);
      const nextSelection = selectedRepoIds === null
        ? null
        : [...new Set([...selectedRepoIds, addedRepo.id])];
      setSelectedRepoIds(nextSelection);
      setNewRepoStatus({
        type: 'success',
        message: payload.message || `${addedRepo.full_name} was added successfully.`
      });

      await handleRefresh(nextSelection);

      window.setTimeout(() => {
        closeAddRepoModal();
      }, 1200);
    } catch (error) {
      setNewRepoStatus({
        type: 'error',
        message: error.message || 'Repository could not be added. Please verify the GitHub URL or repo name.'
      });
    } finally {
      setIsAddingRepository(false);
    }
  };

  const applyRepositorySelection = () => {
    const allIds = repositories.map((repo) => repo.id);
    const uniqueSelection = [...new Set(draftSelectedRepoIds)];
    setSelectedRepoIds(
      uniqueSelection.length === allIds.length && allIds.every((id) => uniqueSelection.includes(id))
        ? null
        : uniqueSelection
    );
    closeAddRepoModal();
  };

  const removeRepository = async (repo) => {
    if (!window.confirm(`Remove ${repo.full_name} from your account? Historical data will be kept.`)) {
      return;
    }
    try {
      const response = await apiFetch(`/api/repositories/${repo.id}`, { method: 'DELETE' });
      const payload = await response.json().catch(() => null);
      if (!response.ok) throw new Error(payload?.detail || 'Could not remove repository.');
      setRepositories((current) => current.filter((item) => item.id !== repo.id));
      setDraftSelectedRepoIds((current) => current.filter((id) => id !== repo.id));
      const nextSelection = selectedRepoIds === null ? null : selectedRepoIds.filter((id) => id !== repo.id);
      setSelectedRepoIds(nextSelection);
      await handleRefresh(nextSelection);
    } catch (error) {
      setNewRepoStatus({ type: 'error', message: error.message || 'Could not remove repository.' });
    }
  };

  const applyCustomDateRange = () => {
    if (!draftDateRange.startDate || !draftDateRange.endDate) {
      setDateRangeError('Choose both a start date and an end date.');
      return;
    }
    if (draftDateRange.startDate > draftDateRange.endDate) {
      setDateRangeError('The start date must be on or before the end date.');
      return;
    }
    const today = getLocalDateString();
    if (draftDateRange.endDate > today) {
      setDateRangeError('The end date cannot be in the future.');
      return;
    }
    setCustomDateRange(draftDateRange);
    setSelectedDays('custom');
    setDateRangeError('');
    setIsDateRangeModalOpen(false);
  };

  // Filtered metrics for selected repository
  const filteredMetrics =
    selectedRepoIds === null
      ? metrics
      : metrics.filter((m) => selectedRepoIds.includes(m.repo_id));

  // Aggregate KPI stats
  const totalMerged = filteredMetrics.reduce((sum, m) => sum + m.total_merged_prs, 0);
  const avgCycle = weightedAverage(filteredMetrics, 'avg_cycle_time_hours', 'total_merged_prs');
  const avgReview = weightedAverage(filteredMetrics, 'avg_review_time_hours', 'total_reviewed_prs');
  const avgPostReview = weightedAverage(
    filteredMetrics,
    'avg_post_review_merge_hours',
    'total_post_reviewed_merged_prs'
  );
  const avgResolution = weightedAverage(filteredMetrics, 'avg_issue_resolution_hours', 'total_closed_issues');

  // Chart 1 Data: Grouped Side-by-Side Bars (Green #22C55E and Red/Coral #F97316)
  const bottleneckChartData = filteredMetrics.map((m) => ({
    name: m.repo_name,
    'Review Wait Time': m.avg_review_time_hours,
    'Post-Review Merge Time': m.avg_post_review_merge_hours,
    'Total Cycle Time': m.avg_cycle_time_hours
  }));

  // Chart 2 Data: Recent PR velocity trend
  const trendChartData = trends.map((t) => ({
    pr: `PR #${t.pr_number}`,
    repo: t.repo_name,
    'Cycle Time (Hours)': t.cycle_time_hours,
    '3-PR Moving Avg': t.moving_avg_3_prs_hours
  }));

  const slowestRepo = [...filteredMetrics].sort(
    (a, b) => b.avg_review_time_hours - a.avg_review_time_hours
  )[0];
  const maxWaitVal = slowestRepo ? slowestRepo.avg_review_time_hours.toFixed(1) : '0.0';
  const medianTrendVal =
    trends.length > 0
      ? trends[trends.length - 1].moving_avg_3_prs_hours.toFixed(1)
      : '0.0';

  const minCycleVal =
    trends.length > 0
      ? Math.min(...trends.map((t) => t.cycle_time_hours)).toFixed(1)
      : '0.0';
  const maxCycleVal =
    trends.length > 0
      ? Math.max(...trends.map((t) => t.cycle_time_hours)).toFixed(1)
      : '0.0';

  // Dynamic Bottleneck Carousel Generator based on actual repository metrics
  const generateBottlenecks = () => {
    const list = [];
    const hasAnalyticsData = filteredMetrics.some((metric) =>
      metric.total_merged_prs > 0 || metric.total_reviewed_prs > 0 || metric.total_closed_issues > 0
    );
    if (!hasAnalyticsData) {
      return [{
        type: 'No Data',
        tagColor: 'purple',
        repoName: selectedRepoIds?.length === 0 ? 'No repositories selected' : 'Selected date range',
        headline: 'No workflow activity is available for this repository selection and date range.',
        detail: 'Try a broader date range or select additional configured repositories to view bottleneck analysis.',
        action: 'Adjust the repository selection or date filter.'
      }];
    }

    // 1. Identify review turnaround bottlenecks (> 12 hrs)
    const reviewBottlenecks = filteredMetrics.filter((m) => m.avg_review_time_hours > 12);
    reviewBottlenecks.forEach((m) => {
      const cycleTotal = m.avg_cycle_time_hours || 1;
      const reviewPct = Math.round((m.avg_review_time_hours / cycleTotal) * 100);
      list.push({
        type: 'Review Bottleneck',
        tagColor: 'amber',
        repoName: m.repository || m.repo_name,
        headline: `${m.repository || m.repo_name} review wait is ${m.avg_review_time_hours} hrs, consuming ${reviewPct}% of total PR cycle time.`,
        detail:
          'Pull requests experience significant queue delay awaiting first peer review. Code changes sit unaddressed before the review iteration cycle begins.',
        action: 'Implement a 4-hour review SLA, configure CODEOWNERS, and keep pull requests under 250 lines.'
      });
    });

    // 2. Identify post-review merge latency bottlenecks (> 15 hrs)
    const mergeBottlenecks = filteredMetrics.filter((m) => m.avg_post_review_merge_hours > 15);
    mergeBottlenecks.forEach((m) => {
      list.push({
        type: 'CI & Merge Latency',
        tagColor: 'amber',
        repoName: m.repository || m.repo_name,
        headline: `${m.repository || m.repo_name} averages ${m.avg_post_review_merge_hours} hrs between first review approval and final merge.`,
        detail:
          'Protracted post-review latency indicates slow CI automated testing pipelines, flaky integration test suites, or secondary approval bottlenecks.',
        action: 'Parallelize test runners, optimize Docker build caching, and enable auto-merge upon passing checks.'
      });
    });

    // 3. Identify issue resolution backlog drag (> 48 hrs)
    const issueBottlenecks = filteredMetrics.filter((m) => m.avg_issue_resolution_hours > 48);
    issueBottlenecks.forEach((m) => {
      list.push({
        type: 'Issue Backlog Drag',
        tagColor: 'purple',
        repoName: m.repository || m.repo_name,
        headline: `Issue resolution in ${m.repository || m.repo_name} averages ${m.avg_issue_resolution_hours} hrs across ${m.total_closed_issues} tickets.`,
        detail:
          'Defect turnaround is lagging behind development pace, leading to unaddressed bug accumulation and support queue drag.',
        action: 'Schedule weekly triage rotations and assign dedicated on-call reviewers for incoming tickets.'
      });
    });

    // 4. Comparative bottleneck when looking across repositories
    if ((selectedRepoIds === null || selectedRepoIds.length > 1) && filteredMetrics.length > 1) {
      const sortedByReview = [...filteredMetrics]
        .filter((m) => m.avg_review_time_hours > 0)
        .sort((a, b) => b.avg_review_time_hours - a.avg_review_time_hours);
      if (sortedByReview.length >= 2) {
        const slowest = sortedByReview[0];
        const fastest = sortedByReview[sortedByReview.length - 1];
        const ratio = (slowest.avg_review_time_hours / (fastest.avg_review_time_hours || 1)).toFixed(1);
        list.push({
          type: 'Cross-Repo Disparity',
          tagColor: 'amber',
          repoName: `${slowest.repository || slowest.repo_name} vs ${fastest.repository || fastest.repo_name}`,
          headline: `${slowest.repository || slowest.repo_name} review turnaround is ${ratio}x slower than ${fastest.repository || fastest.repo_name}.`,
          detail: `Review turnaround ranges from ${fastest.avg_review_time_hours} hrs in ${fastest.repository || fastest.repo_name} to ${slowest.avg_review_time_hours} hrs in ${slowest.repository || slowest.repo_name}, creating unpredictable team releases.`,
          action: 'Standardize review guidelines across engineering teams and cross-train reviewers to redistribute load.'
        });
      }
    }

    // Graceful fallback if no bottlenecks exceed alert thresholds
    if (list.length === 0) {
      list.push({
        type: 'Optimal Flow',
        tagColor: 'green',
        repoName:
          selectedRepoIds === null || selectedRepoIds.length !== 1
            ? 'All Monitored Repositories'
            : filteredMetrics[0]?.repository || 'Repository',
        headline:
          'All monitored repositories are operating within healthy velocity targets (< 12h review wait, < 15h merge lag).',
        detail:
          'No critical bottlenecks detected. Pull requests are progressing smoothly through code review and CI verification phases.',
        action:
          'Maintain existing review cadence and monitor 3-PR moving average trends for emerging latency regressions.'
      });
    }

    return list;
  };

  const bottlenecks = generateBottlenecks();
  const currentBottleneck =
    bottlenecks[Math.min(carouselIndex, bottlenecks.length - 1)] || bottlenecks[0];

  const handlePrevSlide = () => {
    setCarouselIndex((prev) => (prev > 0 ? prev - 1 : bottlenecks.length - 1));
  };

  const handleNextSlide = () => {
    setCarouselIndex((prev) => (prev < bottlenecks.length - 1 ? prev + 1 : 0));
  };


  if (loading && !refreshing) {
    return (
      <div className="dashboard-container loading-fullscreen">
        <Activity className="animate-spin text-purple-400" size={36} />
        <p>Loading GitMetrics Analytics...</p>
      </div>
    );
  }

  return (
    <div className="dashboard-container">
      {/* ====================================================================
          UNIFIED TOP NAVIGATION BAR
          Primary navigation | Dashboard controls | Account
          ==================================================================== */}
      <nav className="unified-navbar" aria-label="Main navigation">
        <div className="navbar-primary">
          <div className="navbar-brand">
            <div className="brand-icon-box">
              <Activity size={18} />
            </div>
            <span className="brand-name">GitMetrics</span>
          </div>

          <div className="navbar-tabs" role="tablist">
            <button
              role="tab"
              aria-selected={activeTab === 'overview'}
              className={`nav-tab-btn ${activeTab === 'overview' ? 'active' : ''}`}
              onClick={() => setActiveTab('overview')}
            >
              <Layers size={13} />
              <span>Overview</span>
            </button>
            <button
              role="tab"
              aria-selected={activeTab === 'bottlenecks'}
              className={`nav-tab-btn ${activeTab === 'bottlenecks' ? 'active' : ''}`}
              onClick={() => setActiveTab('bottlenecks')}
            >
              <AlertTriangle size={13} />
              <span>Bottlenecks</span>
            </button>
            <button
              role="tab"
              aria-selected={activeTab === 'trends'}
              className={`nav-tab-btn ${activeTab === 'trends' ? 'active' : ''}`}
              onClick={() => setActiveTab('trends')}
            >
              <TrendingUp size={13} />
              <span>Trends</span>
            </button>
            <button
              role="tab"
              aria-selected={activeTab === 'heatmap'}
              className={`nav-tab-btn ${activeTab === 'heatmap' ? 'active' : ''}`}
              onClick={() => setActiveTab('heatmap')}
            >
              <Calendar size={13} />
              <span>Heatmap</span>
            </button>
          </div>
        </div>

        <div className="navbar-actions">
          <div className="control-pill-select">
            <Calendar size={12} className="control-pill-icon" />
            <select
              className="saas-select"
              value={selectedDays}
              onChange={(event) => {
                if (event.target.value === 'custom') {
                  setDraftDateRange(selectedDays === 'custom' ? customDateRange : { startDate: '', endDate: '' });
                  setDateRangeError('');
                  setIsDateRangeModalOpen(true);
                } else {
                  setSelectedDays(event.target.value);
                }
              }}
              aria-label="Filter by time range"
            >
              <option value="all">All Time</option>
              <option value="7">Last 7 Days</option>
              <option value="30">Last 30 Days</option>
              <option value="90">Last 90 Days</option>
              <option value="custom">
                {selectedDays === 'custom'
                  ? `${customDateRange.startDate} – ${customDateRange.endDate}`
                  : 'Custom Date Range'}
              </option>
            </select>
          </div>

          <button
            type="button"
            className="repository-manager-trigger"
            onClick={openRepositoryManager}
            aria-label={`Manage repositories, ${repositories.length} configured`}
          >
            <span>Repositories ({repositories.length})</span>
            <ChevronDown size={14} />
          </button>

          {/* Refresh button */}
          <button
            className="cta-purple-btn"
            onClick={handleRefresh}
            disabled={refreshing || user?.is_demo}
            title={user?.is_demo ? 'Demo account is read-only' : 'Refresh analytics data'}
          >
            <RefreshCw size={13} className={refreshing ? 'animate-spin' : ''} />
            <span>{refreshing ? 'Refreshing…' : 'Refresh'}</span>
          </button>
        </div>

        <div className="nav-account" aria-label={`Signed in as ${user?.full_name || user?.email}`}>
          <span className="nav-account-name">{user?.full_name || user?.email}</span>
          <button type="button" className="nav-logout-btn" onClick={logout}>Log out</button>
        </div>
      </nav>

      {user?.is_demo && (
        <div
          role="status"
          aria-live="polite"
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            gap: '0.75rem',
            padding: '0.5rem 1rem',
            fontSize: '0.82rem',
            background: 'rgba(124, 58, 237, 0.14)',
            borderBottom: '1px solid rgba(167, 139, 250, 0.3)',
            color: '#e9d5ff',
          }}
        >
          <span><strong>Demo account (read-only)</strong> — viewing 5 sample repositories.</span>
          <button
            type="button"
            onClick={() => {
              logout();
              navigate('/signup', true);
            }}
            style={{
              background: 'none',
              border: 'none',
              color: '#c4b5fd',
              textDecoration: 'underline',
              cursor: 'pointer',
              font: 'inherit',
              padding: 0,
            }}
          >
            Sign up to track your own repositories
          </button>
        </div>
      )}

      <BackendWakeupStatus />

      {isAddRepoModalOpen && (
        <div className="add-repo-modal-backdrop" onClick={closeAddRepoModal}>
          <div className="add-repo-modal repository-manager-modal" role="dialog" aria-modal="true" aria-labelledby="repository-manager-title" onClick={(event) => event.stopPropagation()}>
            <div className="modal-header-row">
              <div className="modal-title-wrap">
                <div className="modal-icon-wrap">
                  <Layers size={16} />
                </div>
                <div>
                  <h2 className="add-repo-modal-title" id="repository-manager-title">Manage Repositories</h2>
                  <p className="add-repo-modal-subtitle">
                    Choose which configured repositories contribute to dashboard analytics.
                  </p>
                </div>
              </div>
              <button
                type="button"
                className="modal-close-btn"
                onClick={closeAddRepoModal}
                aria-label="Close repository modal"
              >
                <X size={16} />
              </button>
            </div>

            <div className="repository-manager-toolbar">
              <span className="repo-selection-count">{draftSelectedRepoIds.length} of {repositories.length} selected</span>
              <button
                type="button"
                className="modal-primary-btn"
                disabled={user?.is_demo}
                title={user?.is_demo ? 'Demo account is read-only' : undefined}
                onClick={() => {
                  setIsAddingRepoFormOpen((open) => !open);
                  setNewRepoStatus({ type: '', message: '' });
                  setValidatedRepository(null);
                }}
              >
                <Plus size={13} />
                <span>Add Repository</span>
              </button>
            </div>

            {isAddingRepoFormOpen && (
              <form onSubmit={handleAddRepository} className="add-repo-form repository-add-inline-form">
                <label className="repo-input-label" htmlFor="repo-input-field">GitHub repository</label>
                <input
                  id="repo-input-field"
                  className="repo-input-field"
                  type="text"
                  value={newRepoInput}
                  onChange={(event) => {
                    setNewRepoInput(event.target.value);
                    setValidatedRepository(null);
                    setNewRepoStatus({ type: '', message: '' });
                  }}
                  placeholder="owner/repository or https://github.com/owner/repository"
                  autoComplete="off"
                  disabled={isAddingRepository}
                />
                {newRepoStatus.message && (
                  <div className={`add-repo-status ${newRepoStatus.type || 'info'}`} role="status">
                    {newRepoStatus.message}
                  </div>
                )}
                <div className="modal-actions-row">
                  <button
                    type="submit"
                    className="modal-primary-btn"
                    disabled={isAddingRepository || !newRepoInput.trim()}
                  >
                    {isAddingRepository ? (
                      <><RefreshCw size={13} className="animate-spin" /><span>Checking...</span></>
                    ) : (
                      <><Check size={13} /><span>{validatedRepository ? 'Confirm Add' : 'Validate Repository'}</span></>
                    )}
                  </button>
                </div>
              </form>
            )}

            {newRepoStatus.type === 'error' && !isAddingRepoFormOpen && (
              <div className="add-repo-status error" role="alert">{newRepoStatus.message}</div>
            )}

            <div className="repository-manager-list">
              {repositories.length === 0 && <div className="chart-empty-box">No configured repositories. Add one to get started.</div>}
              {repositories.map((repo) => (
                <label key={repo.id} className={`repository-manager-row ${draftSelectedRepoIds.includes(repo.id) ? 'selected' : ''}`}>
                  <input
                    type="checkbox"
                    checked={draftSelectedRepoIds.includes(repo.id)}
                    onChange={(event) => setDraftSelectedRepoIds((current) =>
                      event.target.checked
                        ? [...new Set([...current, repo.id])]
                        : current.filter((id) => id !== repo.id)
                    )}
                    aria-label={`Include ${repo.full_name} in analytics`}
                  />
                  <span className="repository-manager-info">
                    <strong>{repo.name}</strong>
                    <small>{repo.full_name}</small>
                    {repo.is_sample && (
                      <span className="repo-sample-badge">Sample data</span>
                    )}
                  </span>
                  <button
                    type="button"
                    className="repository-remove-btn"
                    aria-label={`Remove ${repo.full_name} from configured repositories`}
                    disabled={user?.is_demo}
                    title={user?.is_demo ? 'Demo account is read-only' : 'Remove from configured list (historical data is retained)'}
                    onClick={(event) => {
                      event.preventDefault();
                      removeRepository(repo);
                    }}
                  >
                    <Minus size={15} />
                  </button>
                </label>
              ))}
            </div>

            <div className="modal-actions-row repository-manager-footer">
              <button type="button" className="modal-secondary-btn" onClick={closeAddRepoModal}>Cancel</button>
              <button type="button" className="modal-primary-btn" onClick={applyRepositorySelection}>Apply</button>
            </div>
          </div>
        </div>
      )}

      {isDateRangeModalOpen && (
        <div className="add-repo-modal-backdrop date-range-backdrop" onClick={() => setIsDateRangeModalOpen(false)}>
          <div className="add-repo-modal date-range-modal" role="dialog" aria-modal="true" aria-labelledby="date-range-title" onClick={(event) => event.stopPropagation()}>
            <div className="modal-header-row">
              <div>
                <h2 className="add-repo-modal-title" id="date-range-title">Custom Date Range</h2>
                <p className="add-repo-modal-subtitle">Filter by merge, review submission, issue closure, and PR creation dates.</p>
              </div>
              <button type="button" className="modal-close-btn" onClick={() => setIsDateRangeModalOpen(false)} aria-label="Close date range dialog">
                <X size={16} />
              </button>
            </div>
            <div className="date-range-fields">
              <label>
                <span>Start date</span>
                <input type="date" value={draftDateRange.startDate} max={getLocalDateString()} onChange={(event) => setDraftDateRange((current) => ({ ...current, startDate: event.target.value }))} />
              </label>
              <label>
                <span>End date</span>
                <input type="date" value={draftDateRange.endDate} max={getLocalDateString()} onChange={(event) => setDraftDateRange((current) => ({ ...current, endDate: event.target.value }))} />
              </label>
            </div>
            <p className="date-range-summary">
              {draftDateRange.startDate && draftDateRange.endDate
                ? `${draftDateRange.startDate} through ${draftDateRange.endDate}`
                : 'Choose a start and end date.'}
            </p>
            {dateRangeError && <div className="add-repo-status error" role="alert">{dateRangeError}</div>}
            <div className="modal-actions-row">
              <button type="button" className="modal-secondary-btn" onClick={() => setIsDateRangeModalOpen(false)}>Cancel</button>
              <button type="button" className="modal-primary-btn" onClick={applyCustomDateRange}>Apply Range</button>
            </div>
          </div>
        </div>
      )}

      {/* Page title row — sits below the navbar */}
      <div className="subheader-area">
        <h1 className="subheader-title">
          {activeTab === 'overview' &&
            (selectedRepoIds === null || selectedRepoIds.length !== 1
              ? 'Engineering Analytics Overview'
              : repositories.find((r) => r.id === selectedRepoIds[0])?.full_name ||
                'Repository Overview')}
          {activeTab === 'bottlenecks' && 'Workflow Bottlenecks & Latency Diagnostics'}
          {activeTab === 'trends' && 'PR Cycle Time & Moving Average Trends'}
          {activeTab === 'heatmap' && 'PR Activity & Development Cadence Heatmap'}
        </h1>
      </div>

      {repositories.length === 0 ? (
        <div className="dashboard-empty-state" role="status">
          <p>You have not imported a repository yet. Add one to start exploring your workflow analytics.</p>
          <button type="button" className="modal-primary-btn" onClick={openRepositoryImport}>
            <Plus size={13} />
            <span>Import a repository</span>
          </button>
        </div>
      ) : (selectedRepoIds?.length === 0 || filteredMetrics.every((metric) =>
        metric.total_merged_prs === 0 && metric.total_reviewed_prs === 0 && metric.total_closed_issues === 0
      )) && (
        <div className="dashboard-empty-state" role="status">
          {selectedRepoIds?.length === 0
            ? 'No repositories are selected. Open Manage Repositories and select at least one to view analytics.'
            : 'No analytics data is available for the selected repositories and date range.'}
        </div>
      )}

      {/* ====================================================================
          TAB 1: OVERVIEW VIEW
          ==================================================================== */}
      {activeTab === 'overview' && (
        <div className="view-container">
          {/* KPI Section with Interactive Popovers */}
          <div className="kpi-row">
            {/* KPI 1: Average PR Cycle Time */}
            <div className="kpi-card">
              <div className="kpi-top-row">
                <div className="kpi-label-group">
                  <span className="kpi-icon-wrap"><Clock size={15} /></span>
                  <span>Average PR Cycle Time</span>
                </div>
                <KpiInfoPopover kpiKey="cycle_time" />
              </div>
              <div className="kpi-main-row">
                <span className="kpi-number">{avgCycle}</span>
                <span className="kpi-unit-sub">hrs</span>
                <span className="kpi-pill-badge purple">Cycle Velocity</span>
              </div>
              <p className="kpi-caption">Created → Merged ({totalMerged} total merged PRs)</p>
            </div>

            {/* KPI 2: Average PR Review Time */}
            <div className="kpi-card">
              <div className="kpi-top-row">
                <div className="kpi-label-group">
                  <span className="kpi-icon-wrap"><MessageSquare size={15} /></span>
                  <span>Average PR Review Time</span>
                </div>
                <KpiInfoPopover kpiKey="review_time" />
              </div>
              <div className="kpi-main-row">
                <span className="kpi-number">{avgReview}</span>
                <span className="kpi-unit-sub">hrs</span>
                {parseFloat(avgReview) > 12 ? (
                  <span className="kpi-pill-badge amber">▼ Bottleneck</span>
                ) : (
                  <span className="kpi-pill-badge green">▲ High Velocity</span>
                )}
              </div>
              <p className="kpi-caption">Created → First Review submission</p>
            </div>

            {/* KPI 3: Post-Review Merge Time */}
            <div className="kpi-card">
              <div className="kpi-top-row">
                <div className="kpi-label-group">
                  <span className="kpi-icon-wrap"><GitMerge size={15} /></span>
                  <span>Post-Review Merge Time</span>
                </div>
                <KpiInfoPopover kpiKey="post_review_time" />
              </div>
              <div className="kpi-main-row">
                <span className="kpi-number">{avgPostReview}</span>
                <span className="kpi-unit-sub">hrs</span>
                {parseFloat(avgPostReview) > 15 ? (
                  <span className="kpi-pill-badge amber">▼ CI Latency</span>
                ) : (
                  <span className="kpi-pill-badge green">▲ Normal CI</span>
                )}
              </div>
              <p className="kpi-caption">First Review → Final Merge latency</p>
            </div>

            {/* KPI 4: Issue Resolution Time */}
            <div className="kpi-card">
              <div className="kpi-top-row">
                <div className="kpi-label-group">
                  <span className="kpi-icon-wrap"><CheckCircle size={15} /></span>
                  <span>Issue Resolution Time</span>
                </div>
                <KpiInfoPopover kpiKey="issue_resolution" />
              </div>
              <div className="kpi-main-row">
                <span className="kpi-number">{avgResolution}</span>
                <span className="kpi-unit-sub">hrs</span>
                <span className="kpi-pill-badge purple">Tickets</span>
              </div>
              <p className="kpi-caption">Created → Closed ticket turnaround</p>
            </div>
          </div>

          {/* Main Analytics Grid (PR Trend + Bar Chart + Heatmap) */}
          <div className="main-grid">
            {/* Left Column: 2 Visualizations */}
            <div className="left-charts-col">
              {/* Chart 1: PR Cycle Velocity & Moving Trend (Green & Coral Line/Area Chart) */}
              <div className="analytics-card">
                <div className="card-header-flex">
                  <div className="card-header-left">
                    <div className="card-title-badge">
                      <TrendingUp size={14} className="card-title-icon" />
                      <span>PR Cycle Velocity & Moving Trend</span>
                    </div>
                    <div className="card-big-stat">
                      {medianTrendVal} <span className="kpi-unit-sub">hrs</span>
                    </div>
                    <div className="card-subtext">
                      Recent 3-PR moving average computed via PostgreSQL window functions
                    </div>
                  </div>

                  <div className="card-header-legend">
                    <div className="legend-chip">
                      <span className="legend-line" style={{ backgroundColor: '#22C55E' }} />
                      <span>PR Cycle Time</span>
                    </div>
                    <div className="legend-chip">
                      <span className="legend-line" style={{ backgroundColor: '#F97316' }} />
                      <span>3-PR Moving Avg</span>
                    </div>
                  </div>
                </div>

                {trendChartData.length > 0 ? (
                  <div className="chart-area-wrap">
                    <ResponsiveContainer width="100%" height="100%">
                      <ComposedChart
                        data={trendChartData}
                        margin={{ top: 10, right: 10, left: -15, bottom: 0 }}
                      >
                        <defs>
                          <linearGradient id="greenAreaGrad" x1="0" y1="0" x2="0" y2="1">
                            <stop offset="0%" stopColor="#22C55E" stopOpacity={0.25} />
                            <stop offset="100%" stopColor="#22C55E" stopOpacity={0.0} />
                          </linearGradient>
                        </defs>
                        <CartesianGrid stroke="#24242A" strokeDasharray="3 3" vertical={false} />
                        <XAxis
                          dataKey="pr"
                          stroke="#71717A"
                          tick={{ fill: '#A1A1AA', fontSize: 11 }}
                          axisLine={{ stroke: '#29292F' }}
                          tickLine={false}
                        />
                        <YAxis
                          stroke="#71717A"
                          unit="h"
                          tick={{ fill: '#A1A1AA', fontSize: 11 }}
                          axisLine={false}
                          tickLine={false}
                        />
                        <Tooltip content={<CustomTrendTooltip />} />
                        <Area
                          type="monotone"
                          dataKey="Cycle Time (Hours)"
                          fill="url(#greenAreaGrad)"
                          stroke="#22C55E"
                          strokeWidth={2.6}
                          dot={{ r: 3, fill: '#22C55E', stroke: '#111113', strokeWidth: 1.5 }}
                          activeDot={{ r: 5, fill: '#4ADE80', stroke: '#fff', strokeWidth: 2 }}
                        />
                        <Line
                          type="monotone"
                          dataKey="3-PR Moving Avg"
                          stroke="#F97316"
                          strokeWidth={2.4}
                          dot={false}
                          strokeDasharray="4 4"
                        />
                      </ComposedChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <div className="chart-empty-box">No merged PR records found in this selection.</div>
                )}
              </div>

              {/* Chart 2: Workflow Latency Decomposition (Green and Coral Bar Chart) */}
              <div className="analytics-card">
                <div className="card-header-flex">
                  <div className="card-header-left">
                    <div className="card-title-badge">
                      <BarChart2 size={14} className="card-title-icon" />
                      <span>Workflow Latency Decomposition</span>
                    </div>
                    <div className="card-big-stat">
                      {maxWaitVal} <span className="kpi-unit-sub">hrs</span>
                    </div>
                    <div className="card-subtext">
                      Review wait latency vs post-review merge latency
                    </div>
                  </div>

                  <div className="card-header-legend">
                    <div className="legend-chip">
                      <span className="legend-box" style={{ backgroundColor: '#22C55E' }} />
                      <span>Review Wait Time</span>
                    </div>
                    <div className="legend-chip">
                      <span className="legend-box" style={{ backgroundColor: '#F97316' }} />
                      <span>Post-Review Merge</span>
                    </div>
                  </div>
                </div>

                {bottleneckChartData.length > 0 ? (
                  <div className="chart-area-wrap">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart
                        data={bottleneckChartData}
                        margin={{ top: 10, right: 10, left: -15, bottom: 0 }}
                        barGap={6}
                      >
                        <CartesianGrid stroke="#24242A" strokeDasharray="3 3" vertical={false} />
                        <XAxis
                          dataKey="name"
                          stroke="#71717A"
                          tick={{ fill: '#A1A1AA', fontSize: 11 }}
                          axisLine={{ stroke: '#29292F' }}
                          tickLine={false}
                        />
                        <YAxis
                          stroke="#71717A"
                          unit="h"
                          tick={{ fill: '#A1A1AA', fontSize: 11 }}
                          axisLine={false}
                          tickLine={false}
                        />
                        <Tooltip
                          content={<CustomBarTooltip />}
                          cursor={{ fill: 'rgba(255, 255, 255, 0.02)' }}
                        />
                        <Bar
                          dataKey="Review Wait Time"
                          fill="#22C55E"
                          radius={[4, 4, 0, 0]}
                          maxBarSize={26}
                        />
                        <Bar
                          dataKey="Post-Review Merge Time"
                          fill="#F97316"
                          radius={[4, 4, 0, 0]}
                          maxBarSize={26}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                ) : (
                  <div className="chart-empty-box">No latency records available in this range.</div>
                )}
              </div>
            </div>

            {/* Right Column: PR Activity Heatmap (Green and Orange Palette) with Activity Insights */}
            <HeatmapCard
              heatmap={heatmap}
              hoveredCell={hoveredCell}
              setHoveredCell={setHoveredCell}
            />
          </div>

          {/* Bottom Row: Dynamic Bottleneck Carousel & Repository Table */}
          <div className="bottom-grid">
            {/* Left: Dynamic Navigable Bottleneck Carousel */}
            <div className="glowing-insight-card">
              <div>
                <div className="carousel-top-bar">
                  <div className="glowing-tag-pill">
                    <Sparkles size={12} />
                    <span>{currentBottleneck.type}</span>
                  </div>

                  <div className="carousel-nav-controls">
                    <button
                      className="carousel-nav-btn"
                      onClick={handlePrevSlide}
                      disabled={bottlenecks.length <= 1}
                      aria-label="Previous bottleneck"
                    >
                      <ChevronLeft size={14} />
                    </button>
                    <span className="carousel-indicator-text">
                      {Math.min(carouselIndex + 1, bottlenecks.length)} of {bottlenecks.length}
                    </span>
                    <button
                      className="carousel-nav-btn"
                      onClick={handleNextSlide}
                      disabled={bottlenecks.length <= 1}
                      aria-label="Next bottleneck"
                    >
                      <ChevronRight size={14} />
                    </button>
                  </div>
                </div>

                <div className="carousel-slide-content" key={carouselIndex}>
                  <div className="glowing-repo-badge">{currentBottleneck.repoName}</div>
                  <h2 className="glowing-headline">{currentBottleneck.headline}</h2>
                  <p className="glowing-detail-text">{currentBottleneck.detail}</p>
                  <div className="glowing-action-pill">
                    <Zap size={13} />
                    <span>
                      <strong>Recommendation:</strong> {currentBottleneck.action}
                    </span>
                  </div>
                </div>
              </div>

              <div>
                <div className="glowing-pills-row">
                  {bottlenecks.map((_, idx) => (
                    <div
                      key={`pill-${idx}`}
                      className={`glow-pill-bar ${idx === carouselIndex ? 'active' : ''}`}
                      onClick={() => setCarouselIndex(idx)}
                      title={`Jump to bottleneck ${idx + 1}`}
                    />
                  ))}
                </div>
              </div>
            </div>

            {/* Right: Repository Performance Breakdown Table */}
            <div className="table-card">
              <h2 className="table-title">Repository Workflow Metrics Breakdown</h2>
              <p className="table-sub">
                PostgreSQL analytical views with mean and 50th percentile (median) measurements
              </p>

              <table className="metrics-table">
                <thead>
                  <tr>
                    <th>Repository</th>
                    <th>Merged PRs</th>
                    <th>Avg Cycle Time</th>
                    <th>Median Cycle</th>
                    <th>Avg Review Wait</th>
                    <th>Post-Review Latency</th>
                    <th>Closed Issues</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredMetrics.map((repo) => {
                    const isBottleneck = repo.avg_review_time_hours > 12;
                    const isFast =
                      repo.avg_review_time_hours > 0 && repo.avg_review_time_hours <= 6;
                    return (
                      <tr key={repo.repo_id}>
                        <td className="repo-name-cell">
                          {repo.repository}
                          {['devpulse-org/backend-api', 'devpulse-org/payments-service'].includes(repo.repository?.toLowerCase()) && (
                            <span className="repo-sample-badge table-sample-badge">Sample data</span>
                          )}
                        </td>
                        <td>{repo.total_merged_prs}</td>
                        <td>
                          {repo.total_merged_prs > 0 ? (
                            <strong>{repo.avg_cycle_time_hours} hrs</strong>
                          ) : (
                            <span title="No merged PRs yet">No merged PRs yet</span>
                          )}
                        </td>
                        <td>{repo.total_merged_prs > 0 ? `${repo.median_cycle_time_hours} hrs` : '—'}</td>
                        <td>{repo.total_reviewed_prs > 0 ? `${repo.avg_review_time_hours} hrs` : '—'}</td>
                        <td>{repo.total_post_reviewed_merged_prs > 0 ? `${repo.avg_post_review_merge_hours} hrs` : '—'}</td>
                        <td>
                          {repo.total_closed_issues > 0
                            ? `${repo.total_closed_issues} (${repo.avg_issue_resolution_hours}h avg)`
                            : 'No closed issues yet'}
                        </td>
                        <td>
                          {repo.total_reviewed_prs === 0 ? (
                            <span className="status-tag purple">No human reviews</span>
                          ) : isBottleneck ? (
                            <span className="status-tag amber">Review Bottleneck</span>
                          ) : isFast ? (
                            <span className="status-tag green">High Velocity</span>
                          ) : (
                            <span className="status-tag purple">Standard</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ====================================================================
          TAB 2: BOTTLENECKS VIEW
          ==================================================================== */}
      {activeTab === 'bottlenecks' && (
        <div className="view-container">
          {/* Hero Diagnostics Card */}
          <div className="view-hero-card">
            <div className="view-hero-left">
              <span className="view-hero-badge amber">
                <AlertTriangle size={12} />
                <span>Workflow Diagnostics</span>
              </span>
              <h2 className="view-hero-title">Repository Bottlenecks & Latency Decomposition</h2>
              <p className="view-hero-desc">
                Granular inspection of delivery friction. Identify whether pull requests are delayed
                in the initial review queue or lingering during continuous integration verification
                and merge signoffs.
              </p>
            </div>
          </div>

          {/* Full-width Navigable Bottleneck Carousel */}
          <div className="glowing-insight-card">
            <div>
              <div className="carousel-top-bar">
                <div className="glowing-tag-pill">
                  <Sparkles size={12} />
                  <span>{currentBottleneck.type}</span>
                </div>

                <div className="carousel-nav-controls">
                  <button
                    className="carousel-nav-btn"
                    onClick={handlePrevSlide}
                    disabled={bottlenecks.length <= 1}
                    aria-label="Previous bottleneck"
                  >
                    <ChevronLeft size={14} />
                  </button>
                  <span className="carousel-indicator-text">
                    {Math.min(carouselIndex + 1, bottlenecks.length)} of {bottlenecks.length}
                  </span>
                  <button
                    className="carousel-nav-btn"
                    onClick={handleNextSlide}
                    disabled={bottlenecks.length <= 1}
                    aria-label="Next bottleneck"
                  >
                    <ChevronRight size={14} />
                  </button>
                </div>
              </div>

              <div className="carousel-slide-content" key={carouselIndex}>
                <div className="glowing-repo-badge">{currentBottleneck.repoName}</div>
                <h2 className="glowing-headline">{currentBottleneck.headline}</h2>
                <p className="glowing-detail-text">{currentBottleneck.detail}</p>
                <div className="glowing-action-pill">
                  <Zap size={13} />
                  <span>
                    <strong>Actionable Recommendation:</strong> {currentBottleneck.action}
                  </span>
                </div>
              </div>
            </div>

            <div>
              <div className="glowing-pills-row">
                {bottlenecks.map((_, idx) => (
                  <div
                    key={`bottleneck-pill-${idx}`}
                    className={`glow-pill-bar ${idx === carouselIndex ? 'active' : ''}`}
                    onClick={() => setCarouselIndex(idx)}
                    title={`Jump to bottleneck ${idx + 1}`}
                  />
                ))}
              </div>
            </div>
          </div>

          {/* Comparison Grid: Latency Chart + Table */}
          <div className="view-grid-2col">
            {/* Chart: Latency Decomposition */}
            <div className="analytics-card">
              <div className="card-header-flex">
                <div className="card-header-left">
                  <div className="card-title-badge">
                    <BarChart2 size={14} className="card-title-icon" />
                    <span>Review Wait vs Post-Review Merge Comparison</span>
                  </div>
                  <div className="card-big-stat">
                    {maxWaitVal} <span className="kpi-unit-sub">hrs peak wait</span>
                  </div>
                  <div className="card-subtext">
                    Comparing review queue latency against CI/merge friction across active repositories
                  </div>
                </div>

                <div className="card-header-legend">
                  <div className="legend-chip">
                    <span className="legend-box" style={{ backgroundColor: '#22C55E' }} />
                    <span>Review Wait Time</span>
                  </div>
                  <div className="legend-chip">
                    <span className="legend-box" style={{ backgroundColor: '#F97316' }} />
                    <span>Post-Review Merge</span>
                  </div>
                </div>
              </div>

              {bottleneckChartData.length > 0 ? (
                <div className="chart-area-wrap">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart
                      data={bottleneckChartData}
                      margin={{ top: 10, right: 10, left: -15, bottom: 0 }}
                      barGap={6}
                    >
                      <CartesianGrid stroke="#24242A" strokeDasharray="3 3" vertical={false} />
                      <XAxis
                        dataKey="name"
                        stroke="#71717A"
                        tick={{ fill: '#A1A1AA', fontSize: 11 }}
                        axisLine={{ stroke: '#29292F' }}
                        tickLine={false}
                      />
                      <YAxis
                        stroke="#71717A"
                        unit="h"
                        tick={{ fill: '#A1A1AA', fontSize: 11 }}
                        axisLine={false}
                        tickLine={false}
                      />
                      <Tooltip
                        content={<CustomBarTooltip />}
                        cursor={{ fill: 'rgba(255, 255, 255, 0.02)' }}
                      />
                      <Bar
                        dataKey="Review Wait Time"
                        fill="#22C55E"
                        radius={[4, 4, 0, 0]}
                        maxBarSize={26}
                      />
                      <Bar
                        dataKey="Post-Review Merge Time"
                        fill="#F97316"
                        radius={[4, 4, 0, 0]}
                        maxBarSize={26}
                      />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="chart-empty-box">No latency records available in this range.</div>
              )}
            </div>

            {/* Table: Repository Bottleneck Classification */}
            <div className="table-card">
              <h2 className="table-title">Repository Bottleneck Matrix</h2>
              <p className="table-sub">
                Detailed turnaround latency benchmarks per repository
              </p>

              <table className="metrics-table">
                <thead>
                  <tr>
                    <th>Repository</th>
                    <th>Review Wait</th>
                    <th>Post-Review</th>
                    <th>Total Cycle</th>
                    <th>Classification</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredMetrics.map((repo) => {
                    const isBottleneck = repo.avg_review_time_hours > 12;
                    const isMergeLag = repo.avg_post_review_merge_hours > 15;
                    return (
                      <tr key={repo.repo_id}>
                        <td className="repo-name-cell">
                          {repo.repository}
                          {['devpulse-org/backend-api', 'devpulse-org/payments-service'].includes(repo.repository?.toLowerCase()) && (
                            <span className="repo-sample-badge table-sample-badge">Sample data</span>
                          )}
                        </td>
                        <td>{repo.total_reviewed_prs > 0 ? `${repo.avg_review_time_hours} hrs` : '—'}</td>
                        <td>{repo.total_post_reviewed_merged_prs > 0 ? `${repo.avg_post_review_merge_hours} hrs` : '—'}</td>
                        <td>
                          {repo.total_merged_prs > 0 ? (
                            <strong>{repo.avg_cycle_time_hours} hrs</strong>
                          ) : (
                            <span title="No merged PRs yet">No merged PRs yet</span>
                          )}
                        </td>
                        <td>
                          {repo.total_reviewed_prs === 0 ? (
                            <span className="status-tag purple">No human reviews</span>
                          ) : isBottleneck ? (
                            <span className="status-tag amber">Review Queue Delay</span>
                          ) : isMergeLag ? (
                            <span className="status-tag amber">CI Merge Friction</span>
                          ) : (
                            <span className="status-tag green">High Velocity</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Explanatory Section Beneath Visualizations */}
          <div className="explanation-card">
            <div className="explanation-header">
              <Compass size={18} className="text-purple-400" />
              <span>What These Bottleneck Metrics Indicate & How to Interpret Them</span>
            </div>
            <p className="explanation-header-sub">
              Engineering delivery pipelines lose velocity in two distinct stages. Decomposing cycle time
              allows leaders to target the exact root cause rather than guessing.
            </p>

            <div className="explanation-points-grid">
              <div className="explanation-point-box">
                <div className="point-box-title">
                  <Clock size={14} />
                  <span>Review Wait Time Bottleneck</span>
                </div>
                <p className="point-box-text">
                  Measures elapsed time from PR submission until the first review is registered. Wait
                  times exceeding 12 hours indicate reviewer overload, lack of designated ownership,
                  or oversized pull requests that intimidate reviewers. Teams can resolve this with
                  CODEOWNERS automation and smaller PR size constraints.
                </p>
              </div>

              <div className="explanation-point-box">
                <div className="point-box-title">
                  <GitMerge size={14} />
                  <span>Post-Review Merge Latency</span>
                </div>
                <p className="point-box-text">
                  Measures the latency between the initial review and final repository merge. High
                  values (&gt; 15 hours) highlight test suite execution bottlenecks, flaky CI build
                  runners, or secondary stakeholder approvals. Optimize CI runner parallelism and
                  enable auto-merge upon passing checks.
                </p>
              </div>

              <div className="explanation-point-box">
                <div className="point-box-title">
                  <Activity size={14} />
                  <span>Cycle Time Imbalance Ratio</span>
                </div>
                <p className="point-box-text">
                  In high-performing engineering teams, review wait and CI merge verification each
                  account for roughly 40–50% of overall cycle time. If one component consumes more than
                  70% of total latency, targeted process remediation in that specific phase yields
                  immediate velocity dividends.
                </p>
              </div>

              <div className="explanation-point-box">
                <div className="point-box-title">
                  <Zap size={14} />
                  <span>Recommended Team Remediation</span>
                </div>
                <p className="point-box-text">
                  Set team-wide SLAs (e.g. initial review within 4 business hours), schedule dedicated
                  daily code review blocks, enforce CI build timeouts (&lt; 15 minutes), and implement
                  merge queues to eliminate manual merge coordination overhead.
                </p>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ====================================================================
          TAB 3: TRENDS VIEW
          ==================================================================== */}
      {activeTab === 'trends' && (
        <div className="view-container">
          {/* Hero Trends Card */}
          <div className="view-hero-card">
            <div className="view-hero-left">
              <span className="view-hero-badge purple">
                <TrendingUp size={12} />
                <span>Velocity Trajectory</span>
              </span>
              <h2 className="view-hero-title">PR Cycle Time & Moving Average Velocity Trends</h2>
              <p className="view-hero-desc">
                Track sequential pull request cycle time alongside smoothed 3-PR moving averages
                computed via PostgreSQL analytical window functions. Distinguish temporary release
                spikes from sustained velocity acceleration or regressions.
              </p>
            </div>
          </div>

          {/* Trend Summary Metric Cards */}
          <div className="trend-stat-metrics-row">
            <div className="trend-metric-card">
              <div className="trend-metric-label">Current 3-PR Moving Avg</div>
              <div className="trend-metric-value">{medianTrendVal} hrs</div>
              <div className="trend-metric-sub">Smoothed rolling velocity</div>
            </div>
            <div className="trend-metric-card">
              <div className="trend-metric-label">Fastest PR Cycle Time</div>
              <div className="trend-metric-value text-green-400">{minCycleVal} hrs</div>
              <div className="trend-metric-sub">Lowest latency merged PR</div>
            </div>
            <div className="trend-metric-card">
              <div className="trend-metric-label">Peak PR Cycle Time</div>
              <div className="trend-metric-value text-amber-400">{maxCycleVal} hrs</div>
              <div className="trend-metric-sub">Maximum observed latency</div>
            </div>
            <div className="trend-metric-card">
              <div className="trend-metric-label">Analyzed Merged PRs</div>
              <div className="trend-metric-value">{trendChartData.length}</div>
              <div className="trend-metric-sub">Chronological pull requests</div>
            </div>
          </div>

          {/* Expanded PR Cycle Time & Moving Average Chart */}
          <div className="analytics-card">
            <div className="card-header-flex">
              <div className="card-header-left">
                <div className="card-title-badge">
                  <TrendingUp size={14} className="card-title-icon" />
                  <span>Sequential PR Cycle Time vs 3-PR Moving Average</span>
                </div>
                <div className="card-subtext">
                  Green area displays individual PR turnaround; dashed orange line displays smoothed
                  moving average trend
                </div>
              </div>

              <div className="card-header-legend">
                <div className="legend-chip">
                  <span className="legend-line" style={{ backgroundColor: '#22C55E' }} />
                  <span>Individual PR Cycle Time</span>
                </div>
                <div className="legend-chip">
                  <span className="legend-line" style={{ backgroundColor: '#F97316' }} />
                  <span>3-PR Moving Average</span>
                </div>
              </div>
            </div>

            {trendChartData.length > 0 ? (
              <div className="chart-area-wrap-large">
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart
                    data={trendChartData}
                    margin={{ top: 15, right: 20, left: -10, bottom: 5 }}
                  >
                    <defs>
                      <linearGradient id="trendsGreenGrad" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#22C55E" stopOpacity={0.3} />
                        <stop offset="100%" stopColor="#22C55E" stopOpacity={0.0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke="#24242A" strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="pr"
                      stroke="#71717A"
                      tick={{ fill: '#A1A1AA', fontSize: 11 }}
                      axisLine={{ stroke: '#29292F' }}
                      tickLine={false}
                    />
                    <YAxis
                      stroke="#71717A"
                      unit="h"
                      tick={{ fill: '#A1A1AA', fontSize: 11 }}
                      axisLine={false}
                      tickLine={false}
                    />
                    <Tooltip content={<CustomTrendTooltip />} />
                    <Area
                      type="monotone"
                      dataKey="Cycle Time (Hours)"
                      fill="url(#trendsGreenGrad)"
                      stroke="#22C55E"
                      strokeWidth={2.8}
                      dot={{ r: 3.5, fill: '#22C55E', stroke: '#111113', strokeWidth: 1.5 }}
                      activeDot={{ r: 6, fill: '#4ADE80', stroke: '#fff', strokeWidth: 2 }}
                    />
                    <Line
                      type="monotone"
                      dataKey="3-PR Moving Avg"
                      stroke="#F97316"
                      strokeWidth={2.6}
                      dot={false}
                      strokeDasharray="5 5"
                    />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            ) : (
              <div className="chart-empty-box">No merged PR records found in this selection.</div>
            )}
          </div>

          {/* Explanatory Section Beneath Visualization */}
          <div className="explanation-card">
            <div className="explanation-header">
              <FileText size={18} className="text-purple-400" />
              <span>What This Metric Shows & How Moving Averages Are Calculated</span>
            </div>
            <p className="explanation-header-sub">
              Understanding the difference between raw PR cycle time and smoothed moving averages is
              critical for diagnosing true engineering throughput.
            </p>

            <div className="explanation-points-grid">
              <div className="explanation-point-box">
                <div className="point-box-title">
                  <Clock size={14} />
                  <span>PR Cycle Time Calculation</span>
                </div>
                <p className="point-box-text">
                  PR Cycle Time measures the exact duration from when a pull request is initially
                  created until it is merged into the production branch:
                  <br />
                  <code className="text-green-400 font-mono text-xs">
                    PR Cycle Time = PR Merged At − PR Created At
                  </code>
                  <br />
                  It encompasses code review queues, developer revisions, automated testing, and
                  deployment verification.
                </p>
              </div>

              <div className="explanation-point-box">
                <div className="point-box-title">
                  <TrendingUp size={14} />
                  <span>PostgreSQL Window Function Computation</span>
                </div>
                <p className="point-box-text">
                  The 3-PR moving average is computed using native SQL window functions:
                  <br />
                  <code className="text-amber-400 font-mono text-xs">
                    AVG(cycle_time) OVER (PARTITION BY repo_id ORDER BY merged_at ROWS BETWEEN 2
                    PRECEDING AND CURRENT ROW)
                  </code>
                  <br />
                  This rolling computation smooths out idiosyncratic spikes, such as massive dependency
                  updates or milestone release PRs.
                </p>
              </div>

              <div className="explanation-point-box">
                <div className="point-box-title">
                  <Activity size={14} />
                  <span>Interpreting Trajectory & Trend Direction</span>
                </div>
                <p className="point-box-text">
                  A declining moving average indicates that the development team is shipping faster and
                  experiencing less validation friction. An ascending moving average signals
                  accumulating technical debt, expanding pull request scope, or deteriorating CI/CD test
                  suite execution times.
                </p>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ====================================================================
          TAB 4: HEATMAP VIEW
          ==================================================================== */}
      {activeTab === 'heatmap' && (
        <div className="view-container">
          {/* Hero Heatmap Card */}
          <div className="view-hero-card">
            <div className="view-hero-left">
              <span className="view-hero-badge green">
                <Calendar size={12} />
                <span>Development Cadence</span>
              </span>
              <h2 className="view-hero-title">PR Activity & Engineering Cadence Heatmap</h2>
              <p className="view-hero-desc">
                Visualize pull request submission timing across all days of the week and four-hour
                time intervals. Uncover batching patterns, off-hours work habits, and optimal review
                windows to streamline team collaboration.
              </p>
            </div>
          </div>

          {/* Expanded PR Activity Heatmap with Activity Insights */}
          <HeatmapCard
            heatmap={heatmap}
            hoveredCell={hoveredCell}
            setHoveredCell={setHoveredCell}
            title="Expanded Weekly PR Submission Heatmap"
            subtext="Green indicates moderate activity; warm orange indicates peak pull request volume"
          />

          {/* Explanatory Section Beneath Visualization */}
          <div className="explanation-card">
            <div className="explanation-header">
              <Calendar size={18} className="text-purple-400" />
              <span>Workflow Interpretation & Engineering Delivery Habits</span>
            </div>
            <p className="explanation-header-sub">
              Engineering delivery rhythms reflect how teams coordinate, branch, and review code.
              Telemetric heatmap patterns provide concrete visibility into team working dynamics.
            </p>

            <div className="explanation-points-grid">
              <div className="explanation-point-box">
                <div className="point-box-title">
                  <Zap size={14} />
                  <span>Spotting Batching vs Continuous Flow</span>
                </div>
                <p className="point-box-text">
                  Clusters of high activity (&gt; 5 PRs) concentrated on Thursday or Friday afternoons
                  reveal "batch-and-dump" behavior. Large batches overwhelm reviewers and slow down
                  turnaround. Encouraging smaller, continuous pull requests spread evenly across the
                  week creates a smoother, faster delivery flow.
                </p>
              </div>

              <div className="explanation-point-box">
                <div className="point-box-title">
                  <Clock size={14} />
                  <span>Aligning Reviewer Availability</span>
                </div>
                <p className="point-box-text">
                  When teams schedule dedicated code review focus hours (e.g. 10am–11am and 3pm–4pm)
                  directly following peak PR creation intervals, initial review queue wait drops
                  dramatically. Developers receive feedback while their code context is still fresh in
                  memory.
                </p>
              </div>

              <div className="explanation-point-box">
                <div className="point-box-title">
                  <ShieldAlert size={14} />
                  <span>Monitoring Off-Hours Work & Burnout Risk</span>
                </div>
                <p className="point-box-text">
                  Persistent activity during late evening and night blocks (6pm–6am) can indicate
                  workplace pressure, distributed timezone disconnects, or unsustainable overtime.
                  Engineering managers should use this telemetry to foster healthy work-life balance and
                  sustainable team pace.
                </p>
              </div>
            </div>
          </div>
        </div>
      )}
      <ChatWidget currentPage={activeTab} />
    </div>
  );
}

export default function App() {
  return (
    <BackendReadinessProvider>
      <AuthProvider>
        <AuthRouter Dashboard={Dashboard} />
      </AuthProvider>
    </BackendReadinessProvider>
  );
}
