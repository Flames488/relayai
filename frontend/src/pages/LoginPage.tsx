import { FormEvent, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { loginOwner, verifyTwoFactor } from "../api/auth";
import { ApiError } from "../api/client";

export function LoginPage() {
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTo = (location.state as { from?: string } | null)?.from || "/app/overview";

  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [requiresTotp, setRequiresTotp] = useState(false);
  const [code, setCode] = useState("");
  const [isRecoveryCode, setIsRecoveryCode] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleLoginSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const result = await loginOwner(identifier, password);
      if (result.requires_totp) {
        setRequiresTotp(true);
      } else if (result.authenticated) {
        navigate(redirectTo, { replace: true });
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setError(
          err.retryAfter ? `${err.message} Retry after ${err.retryAfter}s.` : err.message
        );
      } else {
        setError("Unable to reach the backend API.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleTotpSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const result = await verifyTwoFactor(code, isRecoveryCode);
      if (result.authenticated) {
        navigate(redirectTo, { replace: true });
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setError(
          err.retryAfter ? `${err.message} Retry after ${err.retryAfter}s.` : err.message
        );
      } else {
        setError("Unable to verify two-factor code.");
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="center-shell">
      <section className="card login-card">
        <div className="card-header">
          <p className="eyebrow">OWNER AUTHENTICATION</p>
          <h1>{requiresTotp ? "Two-factor verification" : "Sign in to Relay"}</h1>
          <p className="muted">
            Single-owner workspace. Credentials and session validation run exclusively on the
            FastAPI backend.
          </p>
        </div>

        {error && (
          <div className="alert-error" role="alert">
            {error}
          </div>
        )}

        {!requiresTotp ? (
          <form onSubmit={handleLoginSubmit} className="stack">
            <label className="field">
              <span>Email or username</span>
              <input
                type="text"
                autoComplete="username"
                required
                value={identifier}
                onChange={(e) => setIdentifier(e.target.value)}
              />
            </label>
            <label className="field">
              <span>Password</span>
              <div className="password-input">
                <input
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
                <button
                  className="password-toggle"
                  type="button"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  onClick={() => setShowPassword((visible) => !visible)}
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </div>
            </label>
            <button className="btn btn-primary" type="submit" disabled={submitting}>
              {submitting ? "Signing in..." : "Sign in"}
            </button>
          </form>
        ) : (
          <form onSubmit={handleTotpSubmit} className="stack">
            <label className="field">
              <span>{isRecoveryCode ? "One-time recovery code" : "Authenticator 6-digit code"}</span>
              <input
                type="text"
                autoComplete="one-time-code"
                required
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder={isRecoveryCode ? "XXXX-XXXX" : "123456"}
              />
            </label>
            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={isRecoveryCode}
                onChange={(e) => setIsRecoveryCode(e.target.checked)}
              />
              <span>Use a one-time recovery code instead</span>
            </label>
            <button className="btn btn-primary" type="submit" disabled={submitting}>
              {submitting ? "Verifying..." : "Verify & enter workspace"}
            </button>
          </form>
        )}

        <div className="card-footer">
          <Link to="/">← Back to home</Link>
        </div>
      </section>
    </main>
  );
}
