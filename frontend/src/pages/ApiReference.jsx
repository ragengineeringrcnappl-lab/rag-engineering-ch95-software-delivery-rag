import React, { useEffect, useState } from "react";
import { control, data } from "../api.js";

// Renders the live OpenAPI documents of both services, so this page and Swagger never disagree.
function endpoints(spec, service) {
  if (!spec?.paths) return [];
  return Object.entries(spec.paths).flatMap(([path, methods]) =>
    Object.entries(methods).map(([method, op]) => ({
      service, method: method.toUpperCase(), path, summary: op.summary || "", description: op.description || "",
      tags: op.tags || [], auth: JSON.stringify(op.parameters || []).includes("authorization") || (op.security || []).length > 0,
      responses: Object.keys(op.responses || {}),
    }))
  );
}

export default function ApiReference({ session }) {
  const [rows, setRows] = useState([]);
  const [filter, setFilter] = useState("");
  const [open, setOpen] = useState(null);
  const [service, setService] = useState("orders-service");
  const [from, setFrom] = useState("1.0.0");
  const [to, setTo] = useState("2.0.0");
  const [diff, setDiff] = useState(null);

  useEffect(() => {
    Promise.all([control.openapi(), data.openapi()]).then(([c, d]) => {
      setRows([...endpoints(c.data, "control"), ...endpoints(d.data, "data")]);
    });
  }, []);

  async function runDiff() {
    if (!session) return;
    const res = await data.contractDiff(session.access_token, service, from, to);
    setDiff(res.ok ? res.data : { error: res.data?.detail || "not available" });
  }

  const shown = rows.filter((r) => `${r.method} ${r.path} ${r.summary} ${r.tags.join(" ")}`.toLowerCase().includes(filter.toLowerCase()));

  return (
    <section>
      <header className="page-head">
        <h1>API reference</h1>
        <p>Generated from the running services' OpenAPI documents. Full interactive docs: <a href="http://localhost:8108/docs" target="_blank" rel="noreferrer">control Swagger</a> · <a href="http://localhost:8109/docs" target="_blank" rel="noreferrer">data Swagger</a>.</p>
      </header>
      <div className="card">
        <h3>Contract diff between spec versions</h3>
        <div className="row-actions">
          <select aria-label="diff service" value={service} onChange={(e) => setService(e.target.value)}>
            <option value="orders-service">orders-service</option>
          </select>
          <input aria-label="from version" value={from} onChange={(e) => setFrom(e.target.value)} style={{ width: 100 }} />
          <input aria-label="to version" value={to} onChange={(e) => setTo(e.target.value)} style={{ width: 100 }} />
          <button className="primary" onClick={runDiff} disabled={!session}>Compare versions</button>
        </div>
        {diff && !diff.error && (
          <div className="claims fade-in" style={{ marginTop: 12 }}>
            {diff.breaking.map((c) => (
              <div key={c.kind + c.field} className="claim verified"><div className="claim-label">breaking · {c.kind.replace(/_/g, " ")}</div>
                <div>{c.operation}: {c.field || "operation"}. {c.detail}.</div></div>
            ))}
            {diff.non_breaking.map((c) => (
              <div key={c.kind + c.field} className="claim missing"><div className="claim-label">non-breaking · {c.kind.replace(/_/g, " ")}</div>
                <div>{c.operation}: {c.field}. {c.detail}.</div></div>
            ))}
          </div>
        )}
        {diff?.error && <div className="notice" style={{ marginTop: 10 }}>{diff.error}</div>}
      </div>
      <input className="search" placeholder="Filter by method, path, tag or summary" value={filter} onChange={(e) => setFilter(e.target.value)} />
      <div className="api-list">
        {shown.map((r) => {
          const key = `${r.service}-${r.method}-${r.path}`;
          return (
            <div key={key} className="card api-row fade-in" onClick={() => setOpen(open === key ? null : key)}>
              <div className="api-head">
                <span className={`method ${r.method.toLowerCase()}`}>{r.method}</span>
                <span className="mono">{r.path}</span>
                <span className="svc">{r.service}</span>
                {r.auth && <span className="chip subtle" title="requires bearer token">bearer</span>}
                <span className="muted">{r.summary}</span>
              </div>
              {open === key && (
                <div className="api-body" style={{ marginTop: 8 }}>
                  <p>{r.description || "No description."}</p>
                  <div>{r.tags.map((t) => <span key={t} className="chip subtle">{t}</span>)}{r.responses.map((code) => <span key={code} className="chip">{code}</span>)}</div>
                </div>
              )}
            </div>
          );
        })}
      </div>
      {rows.length === 0 && <p className="muted">Loading API documents. Start the services with docker compose up.</p>}
    </section>
  );
}
