import test from 'node:test';
import assert from 'node:assert/strict';
import {
  validateBackendOrigin,
  createVercelConfig,
} from '../vercel.ts';

test('validateBackendOrigin requires non-empty origin', () => {
  assert.throws(
    () => validateBackendOrigin(''),
    /BACKEND_ORIGIN environment variable is required/
  );
  assert.throws(
    () => validateBackendOrigin('   '),
    /BACKEND_ORIGIN environment variable is required/
  );
  assert.throws(
    () => validateBackendOrigin(undefined),
    /BACKEND_ORIGIN environment variable is required/
  );
});

test('validateBackendOrigin rejects invalid URL strings', () => {
  assert.throws(
    () => validateBackendOrigin('not-a-valid-url'),
    /Invalid BACKEND_ORIGIN URL format/
  );
  assert.throws(
    () => validateBackendOrigin('ftp://some-host.com'),
    /must use http: or https: protocol/
  );
});

test('validateBackendOrigin rejects HTTP in production', () => {
  assert.throws(
    () => validateBackendOrigin('http://gitmetrics-api.onrender.com', { isProduction: true }),
    /must use HTTPS in production/
  );
});

test('validateBackendOrigin allows HTTP in non-production development', () => {
  const origin = validateBackendOrigin('http://127.0.0.1:8000', { isProduction: false });
  assert.equal(origin, 'http://127.0.0.1:8000');

  const localhostOrigin = validateBackendOrigin('http://localhost:8000', { isProduction: false });
  assert.equal(localhostOrigin, 'http://localhost:8000');
});

test('validateBackendOrigin rejects origins with path components', () => {
  assert.throws(
    () => validateBackendOrigin('https://gitmetrics-api.onrender.com/api'),
    /must be an origin without a path component/
  );
  assert.throws(
    () => validateBackendOrigin('https://gitmetrics-api.onrender.com/subpath/'),
    /must be an origin without a path component/
  );
});

test('validateBackendOrigin rejects query parameters and hash fragments', () => {
  assert.throws(
    () => validateBackendOrigin('https://gitmetrics-api.onrender.com?test=1'),
    /cannot contain query parameters/
  );
  assert.throws(
    () => validateBackendOrigin('https://gitmetrics-api.onrender.com#section'),
    /cannot contain a hash fragment/
  );
});

test('validateBackendOrigin rejects embedded user credentials', () => {
  assert.throws(
    () => validateBackendOrigin('https://user:pass@gitmetrics-api.onrender.com'),
    /must not contain credentials/
  );
});

test('validateBackendOrigin normalizes trailing slashes on valid HTTPS origin', () => {
  const origin1 = validateBackendOrigin('https://gitmetrics-api.onrender.com/');
  assert.equal(origin1, 'https://gitmetrics-api.onrender.com');

  const origin2 = validateBackendOrigin('https://gitmetrics-api.onrender.com');
  assert.equal(origin2, 'https://gitmetrics-api.onrender.com');
});

test('createVercelConfig generates valid external rewrite and SPA fallback', () => {
  const backendOrigin = 'https://gitmetrics-api.onrender.com';
  const config = createVercelConfig(backendOrigin, { isProduction: true });

  assert.equal(config.cleanUrls, true);
  assert.equal(Array.isArray(config.rewrites), true);
  assert.equal(config.rewrites.length, 2);

  // External API rewrite
  const [apiRewrite, spaFallback] = config.rewrites;
  assert.equal(apiRewrite.source, '/api/:path*');
  assert.equal(apiRewrite.destination, 'https://gitmetrics-api.onrender.com/api/:path*');

  // SPA fallback
  assert.equal(spaFallback.source, '/(.*)');
  assert.equal(spaFallback.destination, '/index.html');
});

test('createVercelConfig rewrite prevents open proxy vulnerability', () => {
  const backendOrigin = 'https://gitmetrics-api.onrender.com';
  const config = createVercelConfig(backendOrigin);
  const [apiRewrite, spaFallback] = config.rewrites;

  // The external rewrite strictly begins with the validated HTTPS origin
  assert.ok(apiRewrite.destination.startsWith('https://gitmetrics-api.onrender.com/api/'));
  // The path token is fixed to the /api namespace
  assert.ok(apiRewrite.source.startsWith('/api/'));
  // SPA fallback is strictly local to /index.html and not external
  assert.equal(spaFallback.destination, '/index.html');
});
