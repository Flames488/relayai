import { FormEvent, useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api/client";
import {
  DiscoveryOptions,
  DiscoveryResult,
  fetchDiscoveryOptions,
  searchPublicListings,
} from "../api/discovery";
import { createLead, Lead, listLeads, WebsiteStatus } from "../api/leads";

export function LeadsPage() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [total, setTotal] = useState(0);
  const [query, setQuery] = useState("");
  const [stageFilter, setStageFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [showForm, setShowForm] = useState(false);
  const [businessName, setBusinessName] = useState("");
  const [category, setCategory] = useState("");
  const [location, setLocation] = useState("");
  const [contactEmail, setContactEmail] = useState("");
  const [contactPhone, setContactPhone] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [websiteStatus, setWebsiteStatus] = useState<WebsiteStatus>("unknown");
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [discoveryOpen, setDiscoveryOpen] = useState(false);
  const [discoveryOptions, setDiscoveryOptions] = useState<DiscoveryOptions | null>(null);
  const [discoveryCity, setDiscoveryCity] = useState("");
  const [discoveryCategory, setDiscoveryCategory] = useState("");
  const [discoveryLimit, setDiscoveryLimit] = useState(10);
  const [discoveryResult, setDiscoveryResult] = useState<DiscoveryResult | null>(null);
  const [discoveryError, setDiscoveryError] = useState<string | null>(null);
  const [discovering, setDiscovering] = useState(false);

  const loadLeads = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listLeads({ q: query, stage: stageFilter });
      setLeads(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to load leads.");
    } finally {
      setLoading(false);
    }
  }, [query, stageFilter]);

  useEffect(() => {
    void loadLeads();
  }, [loadLeads]);

  useEffect(() => {
    fetchDiscoveryOptions()
      .then((options) => {
        setDiscoveryOptions(options);
        setDiscoveryCity(options.cities[0] ?? "");
        setDiscoveryCategory(options.categories[0]?.value ?? "");
      })
      .catch(() => {
        setDiscoveryError(
          "Discovery options could not be loaded. Check that the backend is running."
        );
      });
  }, []);

  async function handleDiscover(event: FormEvent) {
    event.preventDefault();
    setDiscoveryError(null);
    setDiscoveryResult(null);
    setDiscovering(true);
    try {
      const result = await searchPublicListings({
        city: discoveryCity,
        category: discoveryCategory,
        limit: discoveryLimit,
      });
      setDiscoveryResult(result);
      await loadLeads();
    } catch (err) {
      setDiscoveryError(
        err instanceof ApiError ? err.message : "Discovery search failed. No leads were created."
      );
    } finally {
      setDiscovering(false);
    }
  }

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    setSubmitting(true);
    try {
      await createLead({
        business_name: businessName,
        category,
        location,
        contact_email: contactEmail || null,
        contact_phone: contactPhone || null,
        website_url: websiteUrl || null,
        source_url: sourceUrl || null,
        website_status: websiteStatus,
      });
      setBusinessName("");
      setCategory("");
      setLocation("");
      setContactEmail("");
      setContactPhone("");
      setWebsiteUrl("");
      setSourceUrl("");
      setWebsiteStatus("unknown");
      setShowForm(false);
      await loadLeads();
    } catch (err) {
      setFormError(err instanceof ApiError ? err.message : "Unable to create lead.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section className="stack">
      <div className="card page-head">
        <div>
          <p className="eyebrow">ACQUISITION PIPELINE</p>
          <h1>Leads ({total})</h1>
          <p className="muted">
            Discover from permitted public listings, then verify every record before outreach.
          </p>
        </div>
        <div className="hero-actions">
          <button
            className="btn btn-ghost"
            type="button"
            onClick={() => setDiscoveryOpen((value) => !value)}
          >
            {discoveryOpen ? "Close discovery" : "Find businesses"}
          </button>
          <button className="btn btn-primary" type="button" onClick={() => setShowForm((v) => !v)}>
            {showForm ? "Close form" : "+ Add lead"}
          </button>
        </div>
      </div>

      {discoveryOpen && (
        <form className="card stack" onSubmit={handleDiscover}>
          <div>
            <h2>Find businesses</h2>
            <p className="muted">
              Source: {discoveryOptions?.source_label ?? "OpenStreetMap (Overpass API)"}. Search
              one Nigerian city and one category at a time. Missing website data stays marked
              unknown until verified.
            </p>
          </div>

          {discoveryError && (
            <div className="alert-error" role="alert">
              {discoveryError}
            </div>
          )}

          <div className="grid-two">
            <label className="field">
              <span>City</span>
              <select
                value={discoveryCity}
                onChange={(event) => setDiscoveryCity(event.target.value)}
                required
              >
                {(discoveryOptions?.cities ?? []).map((city) => (
                  <option key={city} value={city}>
                    {city}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Category</span>
              <select
                value={discoveryCategory}
                onChange={(event) => setDiscoveryCategory(event.target.value)}
                required
              >
                {(discoveryOptions?.categories ?? []).map((category) => (
                  <option key={category.value} value={category.value}>
                    {category.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Maximum new leads</span>
              <input
                type="number"
                min={1}
                max={discoveryOptions?.max_results ?? 25}
                value={discoveryLimit}
                onChange={(event) => setDiscoveryLimit(Number(event.target.value))}
              />
            </label>
          </div>

          <div className="hero-actions">
            <button
              className="btn btn-primary"
              type="submit"
              disabled={discovering || !discoveryOptions || !discoveryCity || !discoveryCategory}
            >
              {discovering ? "Searching public listings..." : "Search public listings"}
            </button>
            {discoveryOptions && (
              <a
                className="muted small"
                href={discoveryOptions.terms_url}
                target="_blank"
                rel="noreferrer"
              >
                Source usage policy ↗
              </a>
            )}
          </div>

          {discoveryResult && (
            <div className="discovery-result" role="status">
              <strong>{discoveryResult.message}</strong>
              <span className="muted small">
                Discovered {discoveryResult.discovered_count}; created{" "}
                {discoveryResult.created_count}; duplicates skipped{" "}
                {discoveryResult.skipped_duplicate_count}.
              </span>
            </div>
          )}
        </form>
      )}

      {showForm && (
        <form className="card stack" onSubmit={handleCreate}>
          <h2>Add Lead</h2>
          {formError && (
            <div className="alert-error" role="alert">
              {formError}
            </div>
          )}
          <div className="grid-two">
            <label className="field">
              <span>Business name *</span>
              <input required value={businessName} onChange={(e) => setBusinessName(e.target.value)} />
            </label>
            <label className="field">
              <span>Category</span>
              <input value={category} onChange={(e) => setCategory(e.target.value)} placeholder="e.g. Restaurant" />
            </label>
            <label className="field">
              <span>Location</span>
              <input value={location} onChange={(e) => setLocation(e.target.value)} />
            </label>
            <label className="field">
              <span>Contact email</span>
              <input type="email" value={contactEmail} onChange={(e) => setContactEmail(e.target.value)} />
            </label>
            <label className="field">
              <span>Contact phone</span>
              <input value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} />
            </label>
            <label className="field">
              <span>Website URL</span>
              <input value={websiteUrl} onChange={(e) => setWebsiteUrl(e.target.value)} placeholder="https://..." />
            </label>
            <label className="field">
              <span>Source URL</span>
              <input value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} placeholder="https://..." />
            </label>
            <label className="field">
              <span>Website status</span>
              <select
                value={websiteStatus}
                onChange={(e) => setWebsiteStatus(e.target.value as WebsiteStatus)}
              >
                <option value="unknown">unknown</option>
                <option value="not_found">not_found</option>
                <option value="has_website">has_website</option>
                <option value="outdated">outdated</option>
                <option value="opportunity">opportunity</option>
              </select>
            </label>
          </div>
          <div className="hero-actions">
            <button className="btn btn-primary" type="submit" disabled={submitting}>
              {submitting ? "Saving..." : "Save lead"}
            </button>
          </div>
        </form>
      )}

      <div className="card toolbar-row">
        <input
          className="search-input"
          type="search"
          placeholder="Search name, category, location, or domain..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <select
          className="stage-select"
          value={stageFilter}
          onChange={(e) => setStageFilter(e.target.value)}
        >
          <option value="all">All stages</option>
          <option value="discovered">discovered</option>
          <option value="needs_review">needs_review</option>
          <option value="researched">researched</option>
          <option value="qualified">qualified</option>
          <option value="draft_ready">draft_ready</option>
          <option value="approved">approved</option>
          <option value="contacted">contacted</option>
          <option value="replied">replied</option>
          <option value="rejected">rejected</option>
          <option value="suppressed">suppressed</option>
        </select>
      </div>

      {error && (
        <div className="alert-error" role="alert">
          <span>{error}</span>
          <button className="btn btn-ghost" type="button" onClick={() => void loadLeads()}>
            Retry
          </button>
        </div>
      )}

      <div className="card">
        {loading ? (
          <p className="muted">Loading leads...</p>
        ) : leads.length === 0 ? (
          <p className="muted">No leads found yet. Add a lead above to verify durable persistence.</p>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Business</th>
                  <th>Category</th>
                  <th>Location</th>
                  <th>Website status</th>
                  <th>Stage</th>
                  <th></th>
                </tr>
              </thead>
              <tbody>
                {leads.map((lead) => (
                  <tr key={lead.id}>
                    <td>
                      <strong>{lead.business_name}</strong>
                      {lead.domain && <div className="muted small">{lead.domain}</div>}
                    </td>
                    <td>{lead.category || "—"}</td>
                    <td>{lead.location || "—"}</td>
                    <td>{lead.website_status}</td>
                    <td>
                      <span className="pill">{lead.stage}</span>
                    </td>
                    <td>
                      <Link className="nav-pill" to={`/app/leads/${lead.id}`}>
                        Open →
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
