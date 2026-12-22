import { routes, type VercelConfig } from '@vercel/config/v1';

/**
 * GitMetrics - Vercel Programmatic Configuration (vercel.ts)
 *
 * Configures edge rewrites for the Vite React SPA deployed on Vercel:
 * - /api/:path* -> Proxied to the Render FastAPI backend origin (BACKEND_ORIGIN)
 * - /(.*)       -> SPA fallback to /index.html for client-side routing
 *
 * BACKEND_ORIGIN is read from Vercel Project Settings -> Environment Variables.
 * It is NOT a VITE_ variable and is never bundled into browser client code.
 */

export interface ValidationOptions {
  isProduction?: boolean;
}

/**
 * Validates the backend origin configuration:
 * - Must be present and non-empty
 * - Must be a valid URL with http: or https:
 * - Must use HTTPS in production
 * - Must not contain path components (must be an origin only)
 * - Must not contain query parameters, hashes, or credentials
 */
export function validateBackendOrigin(
  rawOrigin?: string,
  options: ValidationOptions = {}
): string {
  const isProduction =
    options.isProduction ??
    (process.env.NODE_ENV === 'production' || process.env.VERCEL === '1');

  if (!rawOrigin || typeof rawOrigin !== 'string' || !rawOrigin.trim()) {
    throw new Error(
      '[vercel.ts] BACKEND_ORIGIN environment variable is required. ' +
      'Set it in Vercel Project Settings → Environment Variables (e.g. BACKEND_ORIGIN=https://your-backend-name.onrender.com).'
    );
  }

  const trimmed = rawOrigin.trim();

  let parsed: URL;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new Error(`[vercel.ts] Invalid BACKEND_ORIGIN URL format: "${trimmed}"`);
  }

  if (isProduction && parsed.protocol !== 'https:') {
    throw new Error(
      `[vercel.ts] BACKEND_ORIGIN must use HTTPS in production. Received: "${parsed.protocol}" (${trimmed})`
    );
  }

  if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
    throw new Error(
      `[vercel.ts] BACKEND_ORIGIN must use http: or https: protocol. Received: "${parsed.protocol}"`
    );
  }

  if (!parsed.hostname) {
    throw new Error(`[vercel.ts] BACKEND_ORIGIN must include a valid hostname: "${trimmed}"`);
  }

  if (parsed.pathname && parsed.pathname !== '/') {
    throw new Error(
      `[vercel.ts] BACKEND_ORIGIN must be an origin without a path component (got path "${parsed.pathname}"). ` +
      `Configure the root origin only (e.g. https://your-backend-name.onrender.com).`
    );
  }

  if (parsed.search) {
    throw new Error(`[vercel.ts] BACKEND_ORIGIN cannot contain query parameters (got "${parsed.search}").`);
  }

  if (parsed.hash) {
    throw new Error(`[vercel.ts] BACKEND_ORIGIN cannot contain a hash fragment (got "${parsed.hash}").`);
  }

  if (parsed.username || parsed.password) {
    throw new Error('[vercel.ts] BACKEND_ORIGIN must not contain credentials (username or password).');
  }

  return parsed.origin;
}

/**
 * Creates the Vercel programmatic configuration object.
 */
export function createVercelConfig(
  rawOrigin?: string,
  options: ValidationOptions = {}
): VercelConfig {
  const origin = validateBackendOrigin(rawOrigin, options);

  return {
    cleanUrls: true,
    rewrites: [
      // Rewrite /api/* to Render backend, preserving subpaths and query strings.
      // Request headers (including Authorization: Bearer <token>) are forwarded by Vercel.
      routes.rewrite('/api/:path*', `${origin}/api/:path*`),
      // Client-side SPA routing fallback
      routes.rewrite('/(.*)', '/index.html'),
    ],
  };
}

const isProdOrVercel =
  process.env.NODE_ENV === 'production' || process.env.VERCEL === '1';
const initialOrigin =
  process.env.BACKEND_ORIGIN ||
  (isProdOrVercel ? '' : 'https://your-backend-name.onrender.com');

const config: VercelConfig = createVercelConfig(initialOrigin, {
  isProduction: isProdOrVercel,
});

export default config;
