import React, { createContext, useContext, useEffect, useMemo, useState, useCallback } from 'react';
import { Activity, AlertCircle, RefreshCw, Server, WifiOff } from 'lucide-react';
import { READINESS_STATES, createReadinessChecker } from './readinessCore.js';

const BackendReadinessContext = createContext(null);

export function BackendReadinessProvider({ children, fetchFn = fetch }) {
  const [state, setState] = useState({
    status: READINESS_STATES.INITIAL,
    isWaking: false,
    message: '',
    canRetry: false,
  });

  const [checker, setChecker] = useState(null);

  useEffect(() => {
    const instance = createReadinessChecker({
      fetchFn,
      healthPath: '/api/health',
      thresholdMs: 1500,
      timeoutMs: 60000,
      maxRetries: 4,
      onStateChange: (newState) => {
        setState({
          status: newState.status,
          isWaking: newState.isWaking,
          message: newState.message,
          canRetry: newState.canRetry,
        });
      },
    });

    setChecker(instance);
    instance.start();

    return () => {
      instance.cancel();
    };
  }, [fetchFn]);

  const retry = useCallback(() => {
    if (checker) {
      checker.retry();
    }
  }, [checker]);

  const value = useMemo(
    () => ({
      ...state,
      retry,
    }),
    [state, retry]
  );

  return (
    <BackendReadinessContext.Provider value={value}>
      {children}
    </BackendReadinessContext.Provider>
  );
}

export function useBackendReadiness() {
  const ctx = useContext(BackendReadinessContext);
  if (!ctx) {
    return {
      status: READINESS_STATES.READY,
      isWaking: false,
      message: '',
      canRetry: false,
      retry: () => {},
    };
  }
  return ctx;
}

/**
 * Polished visual component displaying the cold-start wake up status
 * or genuine offline / server error state.
 */
export function BackendWakeupStatus({ className = '' }) {
  const { status, isWaking, message, canRetry, retry } = useBackendReadiness();

  if (status === READINESS_STATES.READY || status === READINESS_STATES.INITIAL) {
    return null;
  }

  if (status === READINESS_STATES.STARTING || isWaking) {
    return (
      <aside
        className={`backend-status-card backend-status-waking ${className}`}
        role="status"
        aria-live="polite"
      >
        <div className="backend-status-header">
          <span className="backend-status-icon-wrap waking">
            <Server className="backend-spin-pulse" size={17} aria-hidden="true" />
          </span>
          <div className="backend-status-text">
            <span className="backend-status-title">Starting GitMetrics…</span>
            <span className="backend-status-desc">
              {message || 'The demo server may take up to a minute to wake up.'}
            </span>
          </div>
        </div>
        <div className="backend-status-progress-track">
          <div className="backend-status-progress-bar" />
        </div>
      </aside>
    );
  }

  if (status === READINESS_STATES.OFFLINE) {
    return (
      <aside
        className={`backend-status-card backend-status-offline ${className}`}
        role="alert"
      >
        <div className="backend-status-header">
          <span className="backend-status-icon-wrap error">
            <WifiOff size={17} aria-hidden="true" />
          </span>
          <div className="backend-status-text">
            <span className="backend-status-title">Network Offline</span>
            <span className="backend-status-desc">{message}</span>
          </div>
        </div>
        {canRetry && (
          <button
            type="button"
            onClick={retry}
            className="backend-retry-button"
            aria-label="Retry network connection"
          >
            <RefreshCw size={14} aria-hidden="true" />
            <span>Retry</span>
          </button>
        )}
      </aside>
    );
  }

  if (status === READINESS_STATES.ERROR) {
    return (
      <aside
        className={`backend-status-card backend-status-error ${className}`}
        role="alert"
      >
        <div className="backend-status-header">
          <span className="backend-status-icon-wrap error">
            <AlertCircle size={17} aria-hidden="true" />
          </span>
          <div className="backend-status-text">
            <span className="backend-status-title">Server Unavailable</span>
            <span className="backend-status-desc">{message}</span>
          </div>
        </div>
        {canRetry && (
          <button
            type="button"
            onClick={retry}
            className="backend-retry-button"
            aria-label="Retry server connection"
          >
            <RefreshCw size={14} aria-hidden="true" />
            <span>Retry</span>
          </button>
        )}
      </aside>
    );
  }

  return null;
}
