import test from 'node:test';
import assert from 'node:assert/strict';
import { resolveApiUrl, isAuthEndpoint, TOKEN_KEY } from '../src/api.js';

test('isAuthEndpoint identifies login and signup paths', () => {
  assert.equal(isAuthEndpoint('/api/auth/login'), true);
  assert.equal(isAuthEndpoint('/api/auth/signup'), true);
  assert.equal(isAuthEndpoint('/api/auth/login?ref=test'), true);
  assert.equal(isAuthEndpoint('/api/auth/me'), false);
  assert.equal(isAuthEndpoint('/api/repositories'), false);
  assert.equal(isAuthEndpoint('/api/metrics/summary'), false);
  assert.equal(isAuthEndpoint(null), false);
});

test('resolveApiUrl formats same-origin relative paths for production Vercel rewrite', () => {
  // In production rewrite mode (default), relative paths are preserved so Vercel proxies /api/*
  assert.equal(resolveApiUrl('/api/health'), '/api/health');
  assert.equal(resolveApiUrl('api/health'), '/api/health');
  assert.equal(resolveApiUrl('/api/repositories'), '/api/repositories');
  assert.equal(resolveApiUrl('/api/metrics/summary?days=30'), '/api/metrics/summary?days=30');
});

test('resolveApiUrl preserves absolute URLs as-is', () => {
  const external = 'https://api.github.com/repos/octocat/Hello-World';
  assert.equal(resolveApiUrl(external), external);
});

test('resolveApiUrl constructs direct backend origin when directOrigin is true', () => {
  const origin = 'https://gitmetrics-api.onrender.com';
  const resolved = resolveApiUrl('/api/health', {
    directOrigin: true,
    originOverride: origin,
  });
  assert.equal(resolved, 'https://gitmetrics-api.onrender.com/api/health');

  // Handles trailing slashes on origin and leading slashes on path
  const resolvedSlash = resolveApiUrl('api/health', {
    directOrigin: true,
    originOverride: 'https://gitmetrics-api.onrender.com/',
  });
  assert.equal(resolvedSlash, 'https://gitmetrics-api.onrender.com/api/health');
});

test('TOKEN_KEY is stable devpulse.accessToken for backward compatibility', () => {
  assert.equal(TOKEN_KEY, 'devpulse.accessToken');
});
