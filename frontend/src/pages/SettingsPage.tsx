import { FormEvent, useCallback, useEffect, useState } from "react";
import { fetchSystemReadiness, SystemReadiness } from "../api/auth";
import { ApiError, apiRequest } from "../api/client";
import { getGmailConnectUrl, fetchGmailStatus, GmailStatus } from "../api/gmail";
import { DiscoveryOptions, fetchDiscoveryOptions } from "../api/discovery";
import { listSettings, updateSetting } from "../api/settings";

export function SettingsPage() {
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [gmailConnecting, setGmailConnecting] = useState(false);
  const [gmailStatus, setGmailStatus] = useState<GmailStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [readiness, setReadiness] = useState<SystemReadiness | null>(null);
  const [options, setOptions] = useState<DiscoveryOptions | null>(null);

  const [targetLocation, setTargetLocation] = useState("Lagos");
  const [categories, setCategories] = useState<string[]>([]);
  const [maxDiscovery, setMaxDiscovery] = useState(10);
  const [maxOutbound, setMaxOutbound] = useState(5);
  const [paused, setPaused] = useState(false);
  const [pauseReason, setPauseReason] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [settings, discoveryOptions, systemReadiness, gmail] = await Promise.all([
        listSettings(),
        fetchDiscoveryOptions(),
        fetchSystemReadiness(),
        fetchGmailStatus(),
      ]);
      const target = settings.find((item) => item.key === "target_scope")?.value ?? {};
      const caps = settings.find((item) => item.key === "daily_caps")?.value ?? {};
      const control = settings.find((item) => item.key === "system_control")?.value ?? {};
      setTargetLocation(String(target.target_location || "Lagos"));
      setCategories(
        Array.isArray(target.categories) ? target.categories.map((value) => String(value)) : []
      );
      setMaxDiscovery(Number(caps.max_discovery_per_day ?? 10));
      setMaxOutbound(Number(caps.max_outbound_emails_per_day ?? 5));
      setPaused(Boolean(control.paused));
      setPauseReason(String(control.reason ?? ""));
      setOptions(discoveryOptions);
      setReadiness(systemReadiness);
      setGmailStatus(gmail);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not load workspace settings.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("gmail") === "connected") {
      setNotice("Gmail connected.");
    }
  }, []);

  function toggleCategory(value: string) {
    setCategories((current) =>
      current.includes(value) ? current.filter((item) => item !== value) : [...current, value]
    );
  }

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      await Promise.all([
        updateSetting("target_scope", {
          target_location: targetLocation,
          categories,
          first_discovery_source: options?.source ?? "openstreetmap_overpass",
        }),
        updateSetting("daily_caps", {
          max_discovery_per_day: maxDiscovery,
          max_outbound_emails_per_day: maxOutbound,
        }),
        updateSetting("system_control", {
          paused,
          reason: pauseReason,
        }),
      ]);
      setNotice("Workspace settings saved. New searches and sends use these limits.");
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save settings.");
    } finally {
      setSaving(false);
    }
  }

  async function handleConnectGmail() {
    setGmailConnecting(true);
    setError(null);
    setNotice(null);
    try {
      // Confirm the backend session is still valid before leaving the SPA;
      // top-level navigation then carries the HttpOnly cookie and follows the 302.
      await apiRequest("/api/v1/auth/me");
      window.location.assign(getGmailConnectUrl());
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Unable to reach the backend API."
      );
      setGmailConnecting(false);
    }
  }

  return (
    <section className="stack">
      <div className="card page-head">
        <div>
          <p className="eyebrow">WORKSPACE CONFIGURATION</p>
          <h1>Settings</h1>
          <p className="muted">
            Nigeria-first scope, conservative daily caps, and honest integration readiness.
          </p>
        </div>
      </div>

      {error && (
        <div className="alert-error" role="alert">
          <span>{error}</span>
          <button className="btn btn-ghost" type="button" onClick={() => void load()}>
            Retry
          </button>
        </div>
      )}
      {notice && (
        <div className="notice-success" role="status">
          {notice}
        </div>
      )}

      {loading ? (
        <div className="card">
          <p className="muted">Loading settings...</p>
        </div>
      ) : (
        <form className="card stack" onSubmit={handleSave}>
          <h2>Target scope</h2>
          <div className="grid-two">
            <label className="field">
              <span>Initial city</span>
              <select
                value={targetLocation}
                onChange={(event) => setTargetLocation(event.target.value)}
              >
                {(options?.cities ?? ["Lagos", "Abuja", "Enugu", "Port Harcourt"]).map((city) => (
                  <option key={city} value={city}>
                    {city}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>First discovery source</span>
              <input disabled value={options?.source_label ?? "OpenStreetMap (Overpass API)"} />
            </label>
          </div>
          <div className="stack">
            <span className="small muted">Business categories</span>
            <div className="checkbox-grid">
              {(options?.categories ?? []).map((category) => (
                <label className="checkbox-row" key={category.value}>
                  <input
                    type="checkbox"
                    checked={categories.includes(category.label)}
                    onChange={() => toggleCategory(category.label)}
                  />
                  <span>{category.label}</span>
                </label>
              ))}
            </div>
          </div>

          <h2>Daily caps</h2>
          <div className="grid-two">
            <label className="field">
              <span>Maximum discoveries per day</span>
              <input
                type="number"
                min={1}
                max={100}
                value={maxDiscovery}
                onChange={(event) => setMaxDiscovery(Number(event.target.value))}
              />
            </label>
            <label className="field">
              <span>Maximum outbound emails per day</span>
              <input
                type="number"
                min={1}
                max={50}
                value={maxOutbound}
                onChange={(event) => setMaxOutbound(Number(event.target.value))}
              />
            </label>
          </div>

          <h2>Emergency pause</h2>
          <label className="checkbox-row">
            <input
              type="checkbox"
              checked={paused}
              onChange={(event) => setPaused(event.target.checked)}
            />
            <span>Pause discovery, research, drafting, sending and follow-up scheduling</span>
          </label>
          <label className="field">
            <span>Reason (recorded in the audit log)</span>
            <input
              value={pauseReason}
              onChange={(event) => setPauseReason(event.target.value)}
              placeholder="e.g. reviewing pilot quality"
            />
          </label>
          <p className="muted small">
            Login, reading leads and reviewing conversations remain available while paused.
          </p>

          <h2>Approval rules</h2>
          <label className="checkbox-row">
            <input type="checkbox" checked disabled />
            <span>Initial outreach always requires explicit approval</span>
          </label>
          <label className="checkbox-row">
            <input type="checkbox" checked disabled />
            <span>Follow-ups require explicit approval</span>
          </label>
          <label className="checkbox-row">
            <input type="checkbox" checked disabled />
            <span>Any reply, opt-out or bounce suppresses the lead</span>
          </label>

          <div className="hero-actions">
            <button className="btn btn-primary" type="submit" disabled={saving}>
              {saving ? "Saving..." : "Save settings"}
            </button>
          </div>
        </form>
      )}

      <article className="card stack">
        <h2>Gmail connection</h2>
        <p className="muted small">
          Connect the owner Gmail mailbox with read-only access. Gmail syncing is not enabled yet.
        </p>
        {gmailStatus?.connected ? (
          <p role="status">
            <strong>Connected</strong>
            {gmailStatus.account_email ? ` as ${gmailStatus.account_email}` : ""}
          </p>
        ) : (
          <div className="hero-actions">
            <button
              className="btn btn-primary"
              type="button"
              onClick={() => void handleConnectGmail()}
              disabled={gmailConnecting}
            >
              {gmailConnecting ? "Redirecting to Google..." : "Connect Gmail"}
            </button>
          </div>
        )}
      </article>

      {readiness && (
        <article className="card stack">
          <h2>Integration readiness</h2>
          <p className="muted small">
            Values are boolean server-side configuration flags. Secrets are never returned.
          </p>
          {readiness.missing_config.length > 0 ? (
            <div className="alert-error" role="alert">
              <div>
                <strong>Missing pilot configuration</strong>
                <ul>
                  {readiness.missing_config.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </div>
            </div>
          ) : (
            <div className="notice-success" role="status">
              All required pilot configuration is present.
            </div>
          )}
          <ul className="status-list">
            <li>
              <span>Supabase</span>
              <strong>{readiness.integrations.supabase_configured ? "Configured" : "Not configured"}</strong>
            </li>
            <li>
              <span>Groq</span>
              <strong>{readiness.integrations.groq_configured ? "Configured" : "Not configured"}</strong>
            </li>
            <li>
              <span>Resend</span>
              <strong>{readiness.integrations.resend_configured ? "Configured" : "Not configured"}</strong>
            </li>
            <li>
              <span>Telegram</span>
              <strong>{readiness.integrations.telegram_configured ? "Configured" : "Not configured"}</strong>
            </li>
          </ul>
        </article>
      )}
    </section>
  );
}
