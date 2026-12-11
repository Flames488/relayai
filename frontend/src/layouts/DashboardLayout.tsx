import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useNavigate, useOutletContext } from "react-router-dom";
import { fetchSystemReadiness, logoutOwner, OwnerSession } from "../api/auth";

export function DashboardLayout() {
  const session = useOutletContext<OwnerSession>();
  const navigate = useNavigate();
  const [paused, setPaused] = useState(false);

  useEffect(() => {
    let active = true;
    fetchSystemReadiness()
      .then((readiness) => {
        if (active) setPaused(readiness.paused);
      })
      .catch(() => {
        // The session guard already handles backend-unavailable states.
      });
    return () => {
      active = false;
    };
  }, []);

  async function handleLogout() {
    await logoutOwner();
    navigate("/login", { replace: true });
  }

  return (
    <main className="dashboard-shell">
      <header className="top-nav">
        <div className="brand">
          <span className="brand-dot" aria-hidden="true" />
          <span>Relay Command Centre</span>
        </div>
        <nav className="dash-links" aria-label="Workspace navigation">
          <NavLink to="/app/overview" className={({ isActive }) => (isActive ? "nav-pill active" : "nav-pill")}>
            Overview
          </NavLink>
          <NavLink to="/app/leads" className={({ isActive }) => (isActive ? "nav-pill active" : "nav-pill")}>
            Leads
          </NavLink>
          <NavLink
            to="/app/approvals"
            className={({ isActive }) => (isActive ? "nav-pill active" : "nav-pill")}
          >
            Approvals
          </NavLink>
          <NavLink
            to="/app/conversations"
            className={({ isActive }) => (isActive ? "nav-pill active" : "nav-pill")}
          >
            Conversations
          </NavLink>
          <NavLink
            to="/app/agents"
            className={({ isActive }) => (isActive ? "nav-pill active" : "nav-pill")}
          >
            Agents
          </NavLink>
          <NavLink to="/app/activity" className={({ isActive }) => (isActive ? "nav-pill active" : "nav-pill")}>
            Activity
          </NavLink>
          <NavLink to="/app/settings" className={({ isActive }) => (isActive ? "nav-pill active" : "nav-pill")}>
            Settings
          </NavLink>
        </nav>
        <div className="nav-actions">
          <span className="pill">{session.display_name || session.owner_email}</span>
          <button className="btn btn-ghost" type="button" onClick={handleLogout}>
            Sign out
          </button>
        </div>
      </header>
      {paused && (
        <div className="paused-banner" role="status">
          <strong>Relay is paused.</strong> Discovery, research, drafting, sending and follow-up
          scheduling are blocked. <Link to="/app/settings">Resume in Settings</Link>
        </div>
      )}
      <Outlet context={session} />
    </main>
  );
}
