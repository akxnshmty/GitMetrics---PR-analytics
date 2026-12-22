/**
 * GitMetrics - Backend Readiness & Wake-Up State Machine (readinessCore.js)
 *
 * Implements truthful, non-alarming cold start handling for Render free tier:
 * - Generous first-request timeout for cold starts (default 60s)
 * - Threshold delay before showing waking state (default 1.5s, avoids flashing on ready servers)
 * - Bounded exponential backoff on transient cold start errors (502/503/504 gateway responses)
 * - Clear distinction between waking, network offline, and server error
 * - Retry capability for failed states
 */

export const READINESS_STATES = {
  INITIAL: 'initial',
  READY: 'ready',
  STARTING: 'starting', // Render cold start waking up
  OFFLINE: 'offline',   // Client has no internet / network dropped
  ERROR: 'error',       // Genuine server error (e.g. 500, DB failure, or retries exhausted)
};

export function classifyError(error, response, attempt, maxRetries) {
  // 1. Check for client network connection failure
  if (typeof navigator !== 'undefined' && navigator.onLine === false) {
    return {
      status: READINESS_STATES.OFFLINE,
      message: 'Network connection failed. Please check your internet connection.',
      canRetry: true,
    };
  }

  // 2. Transient gateway status codes while Render spins up container
  if (response && [502, 503, 504].includes(response.status)) {
    if (attempt < maxRetries) {
      return {
        status: READINESS_STATES.STARTING,
        message: 'The demo server may take up to a minute to wake up.',
        canRetry: false,
      };
    }
    return {
      status: READINESS_STATES.ERROR,
      message: 'The server could not be reached after multiple wake-up attempts.',
      canRetry: true,
    };
  }

  // 3. Genuine 500 or other non-transient server error
  if (response && response.status >= 500) {
    return {
      status: READINESS_STATES.ERROR,
      message: 'The GitMetrics server encountered an unexpected error.',
      canRetry: true,
    };
  }

  // 4. Request timeout / abort during cold start
  if (error && (error.name === 'AbortError' || error.message?.includes('timeout'))) {
    if (attempt < maxRetries) {
      return {
        status: READINESS_STATES.STARTING,
        message: 'The demo server may take up to a minute to wake up.',
        canRetry: false,
      };
    }
    return {
      status: READINESS_STATES.ERROR,
      message: 'Connection timed out while waiting for server to wake up.',
      canRetry: true,
    };
  }

  // 5. Generic network error (fetch failure without response)
  if (error && error instanceof TypeError) {
    if (attempt < maxRetries) {
      return {
        status: READINESS_STATES.STARTING,
        message: 'Connecting to GitMetrics…',
        canRetry: false,
      };
    }
    return {
      status: READINESS_STATES.OFFLINE,
      message: 'Unable to reach the server. Please verify your network connection.',
      canRetry: true,
    };
  }

  return {
    status: READINESS_STATES.ERROR,
    message: 'Unable to connect to GitMetrics.',
    canRetry: true,
  };
}

/**
 * Calculates bounded exponential backoff delay with jitter.
 */
export function getBackoffDelay(attempt, baseDelayMs = 2000, maxDelayMs = 10000) {
  const expDelay = baseDelayMs * Math.pow(2, attempt - 1);
  return Math.min(expDelay, maxDelayMs);
}

/**
 * Creates an instance of the backend readiness checker.
 */
export function createReadinessChecker({
  fetchFn = fetch,
  healthPath = '/api/health',
  timeoutMs = 60000,
  thresholdMs = 1500,
  maxRetries = 4,
  baseDelayMs = 2000,
  maxDelayMs = 10000,
  onStateChange = () => {},
} = {}) {
  let currentState = {
    status: READINESS_STATES.INITIAL,
    isWaking: false,
    message: '',
    attempt: 0,
    canRetry: false,
  };

  let activeAbortController = null;
  let thresholdTimer = null;
  let backoffTimer = null;
  let isCancelled = false;

  function updateState(partial) {
    if (isCancelled) return;
    currentState = { ...currentState, ...partial };
    onStateChange(currentState);
  }

  async function checkOnce(attemptNumber) {
    if (isCancelled) return;

    activeAbortController = new AbortController();
    const timeoutId = setTimeout(() => {
      activeAbortController?.abort();
    }, timeoutMs);

    let thresholdFired = false;
    thresholdTimer = setTimeout(() => {
      thresholdFired = true;
      if (currentState.status !== READINESS_STATES.READY) {
        updateState({
          status: READINESS_STATES.STARTING,
          isWaking: true,
          message: 'The demo server may take up to a minute to wake up.',
        });
      }
    }, thresholdMs);

    try {
      const response = await fetchFn(healthPath, {
        signal: activeAbortController.signal,
      });

      clearTimeout(timeoutId);
      clearTimeout(thresholdTimer);

      if (response.ok) {
        let isHealthy = true;
        try {
          const body = await response.json();
          if (body && body.status === 'unavailable') {
            isHealthy = false;
          }
        } catch {
          // If response body is not JSON, consider OK status sufficient
        }

        if (isHealthy) {
          updateState({
            status: READINESS_STATES.READY,
            isWaking: false,
            message: '',
            canRetry: false,
          });
          return;
        } else {
          updateState({
            status: READINESS_STATES.ERROR,
            isWaking: false,
            message: 'Database service is temporarily unavailable.',
            canRetry: true,
          });
          return;
        }
      }

      // Non-200 response
      const classified = classifyError(null, response, attemptNumber, maxRetries);
      handleClassifiedFailure(classified, attemptNumber);
    } catch (err) {
      clearTimeout(timeoutId);
      clearTimeout(thresholdTimer);

      if (isCancelled) return;
      const classified = classifyError(err, null, attemptNumber, maxRetries);
      handleClassifiedFailure(classified, attemptNumber);
    }
  }

  function handleClassifiedFailure(classified, attemptNumber) {
    if (classified.status === READINESS_STATES.STARTING && attemptNumber < maxRetries) {
      const delay = getBackoffDelay(attemptNumber, baseDelayMs, maxDelayMs);
      updateState({
        status: READINESS_STATES.STARTING,
        isWaking: true,
        message: classified.message,
        canRetry: false,
      });
      backoffTimer = setTimeout(() => {
        checkOnce(attemptNumber + 1);
      }, delay);
    } else {
      updateState({
        status: classified.status,
        isWaking: false,
        message: classified.message,
        canRetry: true,
      });
    }
  }

  function start() {
    isCancelled = false;
    clearTimeout(thresholdTimer);
    clearTimeout(backoffTimer);
    activeAbortController?.abort();

    updateState({
      status: READINESS_STATES.INITIAL,
      isWaking: false,
      message: '',
      attempt: 1,
      canRetry: false,
    });

    checkOnce(1);
  }

  function retry() {
    start();
  }

  function cancel() {
    isCancelled = true;
    clearTimeout(thresholdTimer);
    clearTimeout(backoffTimer);
    activeAbortController?.abort();
  }

  function getState() {
    return currentState;
  }

  return {
    start,
    retry,
    cancel,
    getState,
  };
}
