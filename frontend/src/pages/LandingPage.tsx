import { Link } from "react-router-dom";

export function LandingPage() {
  return (
    <main className="landing-shell">
      <header className="top-nav">
        <div className="brand">
          <span className="brand-dot" aria-hidden="true" />
          <span>Relay</span>
        </div>
        <div className="nav-actions">
          <Link className="btn btn-ghost" to="/login">
            Owner sign in
          </Link>
          <Link className="btn btn-primary" to="/app/overview">
            Open workspace
          </Link>
        </div>
      </header>

      <section className="hero-card">
        <p className="eyebrow">PRIVATE BUSINESS ACQUISITION WORKSPACE</p>
        <h1>Find the right businesses. Stay in control of every message.</h1>
        <p className="lede">
          Relay discovers permitted public listings, keeps evidence attached to every lead, and
          requires your explicit approval before any message leaves the workspace.
        </p>
        <div className="hero-actions">
          <Link className="btn btn-primary" to="/login">
            Sign in to owner console
          </Link>
          <Link className="btn btn-ghost" to="/app/overview">
            Go to dashboard
          </Link>
        </div>
      </section>
    </main>
  );
}
