/**
 * GitMetrics - API Client & Routing Helper (api.js)
 *
 * In production (Vercel), requests use same-origin relative paths ('/api/...')
 * which are rewritten to the Render FastAPI backend via vercel.json.
 * In local development, requests use relative paths ('/api/...') which are
 * proxied to the local backend (or configured VITE_BACKEND_ORIGIN) by Vite.
 *
 * Direct origin resolution is supported when explicitly configured or testing.
 */

export const TOKEN_KEY = 'devpulse.accessToken';
export const RETURN_TO_KEY = 'devpulse.returnTo';

/**
 * Returns the configured backend origin, if set at build/runtime.
 * E.g., 'https://your-backend-name.onrender.com'
 */
export function getBackendOrigin() {
  if (typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.VITE_BACKEND_ORIGIN) {
    return import.meta.env.VITE_BACKEND_ORIGIN.replace(/\/+$/, '');
  }
  return '';
}

/**
 * Determines whether a given path is an authentication endpoint.
 * Auth endpoints do not send the Authorization Bearer header.
 */
export function isAuthEndpoint(path) {
  if (!path) return false;
  const cleanPath = path.split('?')[0].split('#')[0];
  return (
    cleanPath.endsWith('/api/auth/login') ||
    cleanPath.endsWith('/api/auth/signup') ||
    cleanPath.endsWith('/api/auth/demo') ||
    cleanPath.endsWith('/api/auth/logout')
  );
}

/**
 * Resolves an API path into either:
 * - A same-origin relative path (e.g. '/api/health') for production Vercel rewrite or Vite dev proxy.
 * - A direct absolute URL if directOrigin is explicitly set to true.
 *
 * @param {string} path - Target path (e.g. '/api/health' or 'api/health')
 * @param {Object} [options]
 * @param {boolean} [options.directOrigin=false] - Force direct URL to VITE_BACKEND_ORIGIN
 * @param {string} [options.originOverride] - Specific origin to prepend if directOrigin is true
 * @returns {string} Fully resolved path or URL
 */
export function resolveApiUrl(path, { directOrigin = false, originOverride = null } = {}) {
  if (!path) return '/';
  
  // If already an absolute URL (http:// or https://), return as-is
  if (/^https?:\/\//i.test(path)) {
    return path;
  }

  const normalizedPath = path.startsWith('/') ? path : `/${path}`;

  if (directOrigin) {
    const origin = (originOverride || getBackendOrigin()).replace(/\/+$/, '');
    if (origin) {
      return `${origin}${normalizedPath}`;
    }
  }

  // Same-origin relative path (Vercel rewrite in prod / Vite proxy in dev)
  return normalizedPath;
}

/**
 * Robust fetch wrapper that attaches JWT Bearer token, preserves headers,
 * and handles 401 unauthorized responses.
 */
export async function apiFetch(path, options = {}) {
  const headers = new Headers(options.headers || {});
  const token = typeof localStorage !== 'undefined' ? localStorage.getItem(TOKEN_KEY) : null;

  if (token && !isAuthEndpoint(path)) {
    headers.set('Authorization', `Bearer ${token}`);
  }

  const resolvedUrl = resolveApiUrl(path, { directOrigin: options.directOrigin });
  const response = await fetch(resolvedUrl, {
    ...options,
    headers,
    credentials: 'include',
  });

  if (response.status === 401 && token && !isAuthEndpoint(path)) {
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new Event('devpulse:unauthorized'));
    }
  }

  return response;
}
