import { useEffect, useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { fetchCurrentOwner, OwnerSession } from "../api/auth";

export function ProtectedRoute() {
  const location = useLocation();
  const [session, setSession] = useState<OwnerSession | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    fetchCurrentOwner()
      .then((data) => {
        if (active) {
          setSession(data);
        }
      })
      .catch(() => {
        if (active) {
          setSession(null);
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <main className="center-shell">
        <section className="card">
          <p className="eyebrow">RELAY WORKSPACE</p>
          <h1>Checking owner session...</h1>
          <p className="muted">
            If the Render free-tier backend was asleep, waking it may take up to a minute.
          </p>
        </section>
      </main>
    );
  }

  if (!session?.authenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  return <Outlet context={session} />;
}
