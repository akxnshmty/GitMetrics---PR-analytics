import test from 'node:test';
import assert from 'node:assert/strict';
import {
  READINESS_STATES,
  classifyError,
  getBackoffDelay,
  createReadinessChecker,
} from '../src/readinessCore.js';

test('getBackoffDelay provides exponential backoff bounded by max delay', () => {
  const baseDelay = 1000;
  const maxDelay = 8000;

  assert.equal(getBackoffDelay(1, baseDelay, maxDelay), 1000);
  assert.equal(getBackoffDelay(2, baseDelay, maxDelay), 2000);
  assert.equal(getBackoffDelay(3, baseDelay, maxDelay), 4000);
  assert.equal(getBackoffDelay(4, baseDelay, maxDelay), 8000);
  // Must be bounded at maxDelay
  assert.equal(getBackoffDelay(5, baseDelay, maxDelay), 8000);
  assert.equal(getBackoffDelay(10, baseDelay, maxDelay), 8000);
});

test('classifyError distinguishes cold start gateway responses from server errors', () => {
  // Cold start gateway responses (502/503/504) while under max retries
  const starting502 = classifyError(null, { status: 502 }, 1, 4);
  assert.equal(starting502.status, READINESS_STATES.STARTING);
  assert.equal(starting502.canRetry, false);

  const starting503 = classifyError(null, { status: 503 }, 2, 4);
  assert.equal(starting503.status, READINESS_STATES.STARTING);

  // When max retries exhausted on 502
  const exhausted = classifyError(null, { status: 502 }, 4, 4);
  assert.equal(exhausted.status, READINESS_STATES.ERROR);
  assert.equal(exhausted.canRetry, true);

  // Genuine 500 error
  const server500 = classifyError(null, { status: 500 }, 1, 4);
  assert.equal(server500.status, READINESS_STATES.ERROR);
  assert.equal(server500.canRetry, true);
});

test('classifyError classifies timeout as starting under max retries and error after limit', () => {
  const timeoutError = new Error('The operation was aborted due to timeout');
  timeoutError.name = 'AbortError';

  const retryable = classifyError(timeoutError, null, 1, 4);
  assert.equal(retryable.status, READINESS_STATES.STARTING);

  const exhausted = classifyError(timeoutError, null, 4, 4);
  assert.equal(exhausted.status, READINESS_STATES.ERROR);
  assert.equal(exhausted.canRetry, true);
});

test('createReadinessChecker transitions to READY immediately when backend is healthy', async () => {
  const stateTransitions = [];
  const mockFetch = async () => ({
    ok: true,
    status: 200,
    json: async () => ({ status: 'healthy', database: 'PostgreSQL' }),
  });

  const checker = createReadinessChecker({
    fetchFn: mockFetch,
    thresholdMs: 500,
    timeoutMs: 1000,
    onStateChange: (state) => stateTransitions.push({ ...state }),
  });

  checker.start();

  // Allow promise tick
  await new Promise((r) => setTimeout(r, 50));
  checker.cancel();

  const finalState = checker.getState();
  assert.equal(finalState.status, READINESS_STATES.READY);
  assert.equal(finalState.isWaking, false);
});

test('createReadinessChecker shows wake-up state when health check exceeds threshold', async () => {
  let resolveResponse;
  const mockFetch = () =>
    new Promise((resolve) => {
      resolveResponse = () =>
        resolve({
          ok: true,
          status: 200,
          json: async () => ({ status: 'healthy' }),
        });
    });

  const stateTransitions = [];
  const checker = createReadinessChecker({
    fetchFn: mockFetch,
    thresholdMs: 50,
    timeoutMs: 1000,
    onStateChange: (state) => stateTransitions.push({ ...state }),
  });

  checker.start();

  // Wait past threshold (50ms)
  await new Promise((r) => setTimeout(r, 80));

  const midState = checker.getState();
  assert.equal(midState.status, READINESS_STATES.STARTING);
  assert.equal(midState.isWaking, true);

  // Now backend wakes up and responds
  resolveResponse();
  await new Promise((r) => setTimeout(r, 20));

  const resolvedState = checker.getState();
  assert.equal(resolvedState.status, READINESS_STATES.READY);
  assert.equal(resolvedState.isWaking, false);
  checker.cancel();
});
