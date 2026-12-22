import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, AlertCircle, ArrowRight, Eye, EyeOff, LockKeyhole, Mail, RefreshCw, Sparkles, UserRound } from 'lucide-react';
import { apiFetch, TOKEN_KEY, RETURN_TO_KEY } from './api.js';
import { useBackendReadiness, BackendWakeupStatus } from './readiness.jsx';
import { READINESS_STATES } from './readinessCore.js';

export { apiFetch, TOKEN_KEY, RETURN_TO_KEY };

const AuthContext = createContext(null);

function currentLocation() {
  return `${window.location.pathname}${window.location.search}${window.location.hash}`;
}

function usableReturnPath() {
  const target = sessionStorage.getItem(RETURN_TO_KEY);
  sessionStorage.removeItem(RETURN_TO_KEY);
  if (!target || !target.startsWith('/') || target.startsWith('//')) return '/';
  if (target.startsWith('/login') || target.startsWith('/signup')) return '/';
  return target;
}

export function AuthProvider({ children }) {
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY));
  const [user, setUser] = useState(null);
  const [status, setStatus] = useState(() => (localStorage.getItem(TOKEN_KEY) ? 'loading' : 'anonymous'));
  const [path, setPath] = useState(() => {
    const initialPath = currentLocation();
    const initialRoute = initialPath.split(/[?#]/, 1)[0];
    if (
      !localStorage.getItem(TOKEN_KEY)
      && initialRoute !== '/'
      && initialRoute !== '/login'
      && initialRoute !== '/signup'
    ) {
      sessionStorage.setItem(RETURN_TO_KEY, initialPath);
    }
    return initialPath;
  });
  const skipValidationToken = useRef(null);

  const navigate = useCallback((destination, replace = false) => {
    if (replace) window.history.replaceState({}, '', destination);
    else window.history.pushState({}, '', destination);
    setPath(currentLocation());
  }, []);

  const clearAuth = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY);
    setToken(null);
    setUser(null);
    setStatus('anonymous');
  }, []);

  const completeAuthentication = useCallback((payload) => {
    skipValidationToken.current = payload.access_token;
    localStorage.setItem(TOKEN_KEY, payload.access_token);
    setToken(payload.access_token);
    setUser(payload.user);
    setStatus('authenticated');
  }, []);

  useEffect(() => {
    const onPopState = () => setPath(currentLocation());
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  useEffect(() => {
    let active = true;
    const restoreUser = async () => {
      if (!token) {
        setStatus('anonymous');
        setUser(null);
        return;
      }
      if (skipValidationToken.current === token) {
        skipValidationToken.current = null;
        return;
      }
      setStatus('loading');
      try {
        const response = await apiFetch('/api/auth/me');
        if (!response.ok) {
          if (active) clearAuth();
          return;
        }
        const account = await response.json();
        if (active) {
          setUser(account);
          setStatus('authenticated');
        }
      } catch {
        if (active) {
          clearAuth();
          setStatus('anonymous');
        }
      }
    };
    restoreUser();
    return () => {
      active = false;
    };
  }, [token, clearAuth]);

  useEffect(() => {
    const onUnauthorized = () => {
      if (window.location.pathname !== '/login' && window.location.pathname !== '/signup') {
        sessionStorage.setItem(RETURN_TO_KEY, currentLocation());
      }
      clearAuth();
      navigate('/login', true);
    };
    window.addEventListener('devpulse:unauthorized', onUnauthorized);
    return () => window.removeEventListener('devpulse:unauthorized', onUnauthorized);
  }, [clearAuth, navigate]);

  const logout = useCallback(() => {
    apiFetch('/api/auth/logout', { method: 'POST' }).catch(() => {});
    clearAuth();
    sessionStorage.removeItem(RETURN_TO_KEY);
    navigate('/login', true);
  }, [clearAuth, navigate]);

  const value = useMemo(
    () => ({
      token,
      user,
      status,
      path,
      navigate,
      logout,
      completeAuthentication,
    }),
    [token, user, status, path, navigate, logout, completeAuthentication],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used inside AuthProvider.');
  return context;
}

function AuthLoading() {
  const { status: readinessStatus, isWaking, message, canRetry, retry } = useBackendReadiness();

  if (readinessStatus === READINESS_STATES.STARTING || isWaking) {
    return (
      <main className="auth-loading" aria-label="Starting server">
        <div className="auth-loading-waking" role="status" aria-live="polite">
          <Activity className="animate-spin text-cyan" size={32} />
          <span className="auth-loading-title">Starting GitMetrics…</span>
          <span className="auth-loading-sub">{message || 'The demo server may take up to a minute to wake up.'}</span>
        </div>
      </main>
    );
  }

  if (readinessStatus === READINESS_STATES.OFFLINE || readinessStatus === READINESS_STATES.ERROR) {
    return (
      <main className="auth-loading" aria-label="Connection error">
        <div className="auth-loading-error" role="alert">
          <AlertCircle size={32} className="text-error" />
          <span className="auth-loading-title">Unable to connect to GitMetrics</span>
          <span className="auth-loading-sub">{message || 'Please verify network connectivity.'}</span>
          {canRetry && (
            <button type="button" onClick={retry} className="backend-retry-button">
              <RefreshCw size={14} />
              <span>Retry connection</span>
            </button>
          )}
        </div>
      </main>
    );
  }

  return (
    <main className="auth-loading" aria-label="Restoring your account">
      <Activity className="animate-spin" size={30} />
      <span>Checking your account…</span>
    </main>
  );
}

function messageForResponse(statusCode) {
  if (statusCode === 401) return 'Invalid email or password. Please try again.';
  if (statusCode === 409) return 'An account with this email already exists. Try logging in instead.';
  if (statusCode === 422) return 'Check your name, email, and password requirements, then try again.';
  if (statusCode === 429) return 'Too many attempts. Please wait before trying again.';
  return 'We could not complete your request. Please try again shortly.';
}

export function AuthRouter({ Dashboard }) {
  const { status, path, navigate, completeAuthentication, user } = useAuth();
  const pathname = path.split(/[?#]/, 1)[0];
  const isLogin = pathname === '/login';
  const isSignup = pathname === '/signup';

  useEffect(() => {
    if (status === 'anonymous' && !isLogin && !isSignup) {
      const requestedPath = currentLocation();
      const requestedRoute = requestedPath.split(/[?#]/, 1)[0];
      if (requestedRoute !== '/' && requestedRoute !== '/login' && requestedRoute !== '/signup') {
        sessionStorage.setItem(RETURN_TO_KEY, requestedPath);
      }
      navigate('/login', true);
    } else if (status === 'authenticated' && (isLogin || isSignup)) {
      navigate(usableReturnPath(), true);
    }
  }, [status, isLogin, isSignup, pathname, navigate]);

  if (status === 'loading') return <AuthLoading />;
  if (status === 'authenticated') return <Dashboard key={user?.id} />;
  if (!isLogin && !isSignup) return <AuthLoading />;
  return (
    <AuthPage
      mode={isSignup ? 'signup' : 'login'}
      navigate={navigate}
      onAuthenticated={completeAuthentication}
    />
  );
}

function AuthPage({ mode, navigate, onAuthenticated }) {
  const isSignup = mode === 'signup';
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

  const hasDemoAccount = !isSignup;

  const submitWithCredentials = async (loginEmail, loginPassword) => {
    setSubmitting(true);
    setError('');
    try {
      const response = await apiFetch(`/api/auth/${mode}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          ...(isSignup ? { full_name: fullName } : {}),
          email: loginEmail,
          password: loginPassword,
        }),
      });
      if (!response.ok) {
        setError(messageForResponse(response.status));
        return;
      }
      const payload = await response.json();
      const meResponse = await apiFetch('/api/auth/me');
      if (meResponse.ok) {
        payload.user = await meResponse.json();
      }
      onAuthenticated(payload);
    } catch {
      setError('Unable to reach GitMetrics. Check your connection and try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const submit = async (event) => {
    event.preventDefault();
    setError('');
    if (isSignup && password !== confirmPassword) {
      setError('Passwords do not match.');
      return;
    }
    const passwordLength = Array.from(password).length;
    const hasSpecialCharacter = /[^\p{L}\p{N}\s]/u.test(password);
    if (isSignup && passwordLength < 8) {
      setError('Your password must be at least 8 characters long.');
      return;
    }
    if (isSignup && !hasSpecialCharacter) {
      setError('Your password must include at least one special character.');
      return;
    }

    await submitWithCredentials(email, password);
  };

  const handleDemoSignIn = async () => {
    setSubmitting(true);
    setError('');
    try {
      const response = await apiFetch('/api/auth/demo', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      });
      if (!response.ok) {
        setError(messageForResponse(response.status));
        return;
      }
      const payload = await response.json();
      const meResponse = await apiFetch('/api/auth/me');
      if (meResponse.ok) {
        payload.user = await meResponse.json();
      }
      onAuthenticated(payload);
    } catch {
      setError('Unable to reach GitMetrics. Check your connection and try again.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="auth-page">
      <section className="auth-card" aria-labelledby="auth-title">
        <div className="auth-brand">
          <span className="auth-brand-icon"><Activity size={19} /></span>
          <span>GitMetrics</span>
        </div>
        <div className="auth-heading">
          <p className="auth-eyebrow">{isSignup ? 'CREATE YOUR WORKSPACE ACCOUNT' : 'WELCOME BACK'}</p>
          <h1 id="auth-title">{isSignup ? 'Create your account' : 'Sign in to GitMetrics'}</h1>
          <p>{isSignup ? 'Track engineering flow with a clearer view of your work.' : 'Your engineering workflow, all in one place.'}</p>
        </div>

        {/* Cold-start wake-up banner / connectivity status */}
        <BackendWakeupStatus />

        {/* Optional Recruiter / Demo Account Helper */}
        {hasDemoAccount && (
          <aside className="auth-demo-box" aria-label="Demo Account Access">
            <div className="auth-demo-header">
              <span className="auth-demo-badge">Recruiter / Portfolio Demo</span>
            </div>
            <p className="auth-demo-text">
              Try GitMetrics immediately with pre-loaded public repositories and analytics.
            </p>
            <button
              type="button"
              className="auth-demo-button"
              onClick={handleDemoSignIn}
              disabled={submitting}
              id="try-demo-account-btn"
            >
              <Sparkles size={15} aria-hidden="true" />
              <span>{submitting ? 'Signing in with demo…' : 'Try demo account'}</span>
            </button>
          </aside>
        )}

        <form className="auth-form" onSubmit={submit}>
          {isSignup && (
            <label className="auth-field">
              <span>Full name</span>
              <span className="auth-input-wrap">
                <UserRound size={16} aria-hidden="true" />
                <input
                  type="text"
                  autoComplete="name"
                  maxLength={255}
                  value={fullName}
                  onChange={(event) => setFullName(event.target.value)}
                  placeholder="Your name"
                  required
                />
              </span>
            </label>
          )}
          <label className="auth-field">
            <span>Email address</span>
            <span className="auth-input-wrap">
              <Mail size={16} aria-hidden="true" />
              <input
                type="email"
                autoComplete="email"
                maxLength={254}
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@example.com"
                required
              />
            </span>
          </label>
          <label className="auth-field">
            <span>Password</span>
            <span className="auth-input-wrap">
              <LockKeyhole size={16} aria-hidden="true" />
              <input
                type={showPassword ? 'text' : 'password'}
                autoComplete={isSignup ? 'new-password' : 'current-password'}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder={isSignup ? 'At least 8 characters and one special character' : 'Enter your password'}
                required
              />
              <button
                type="button"
                className="auth-password-toggle"
                onClick={() => setShowPassword((visible) => !visible)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
              >
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </span>
          </label>
          {isSignup && (
            <>
              <p className="auth-field-hint">At least 8 characters and one special character. No other password rules.</p>
              <label className="auth-field">
                <span>Confirm password</span>
                <span className="auth-input-wrap">
                  <LockKeyhole size={16} aria-hidden="true" />
                  <input
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    value={confirmPassword}
                    onChange={(event) => setConfirmPassword(event.target.value)}
                    placeholder="Enter your password again"
                    required
                  />
                </span>
              </label>
            </>
          )}

          {error && <p className="auth-error" role="alert">{error}</p>}
          <button className="auth-submit" type="submit" disabled={submitting}>
            {submitting ? 'Please wait…' : isSignup ? 'Create account' : 'Sign in'}
            {!submitting && <ArrowRight size={16} />}
          </button>
        </form>

        <p className="auth-switch">
          {isSignup ? 'Already have an account?' : 'New to GitMetrics?'}{' '}
          <button
            type="button"
            onClick={() => navigate(isSignup ? '/login' : '/signup')}
          >
            {isSignup ? 'Sign in' : 'Sign up'}
          </button>
        </p>
        <p className="auth-security-note">Your account is protected with secure password hashing.</p>
      </section>
    </main>
  );
}
