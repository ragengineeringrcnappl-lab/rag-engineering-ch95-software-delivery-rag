import React, { useEffect, useState } from "react";
import { data } from "../api.js";
import Counter from "../components/Counter.jsx";

export default function Repositories({ session, canAdmin, canAudit }) {
  const [status, setStatus] = useState([]);
  const [runs, setRuns] = useState([]);
  const [findings, setFindings] = useState(null);
  const [message, setMessage] = useState("");

  async function refresh() {
    if (!session) return;
    const [s, r] = await Promise.all([data.indexStatus(session.access_token), data.indexRuns(session.access_token)]);
    setStatus(Array.isArray(s.data) ? s.data : []);
    setRuns(Array.isArray(r.data) ? r.data : []);
    if (canAudit) {
      const f = await data.findings(session.access_token);
      setFindings(Array.isArray(f.data) ? f.data : []);
    }
  }
  useEffect(() => { refresh(); }, [session, canAudit]);

  async function act(label, promise) {
    setMessage(`${label}…`);
    const res = await promise;
    setMessage(res.ok ? `${label}: done` : `${label} failed: ${res.data?.detail || res.status}`);
    refresh();
  }

  const totals = status.reduce((acc, s) => ({ chunks: acc.chunks + s.chunks, ops: acc.ops + s.api_operations, stale: acc.stale + s.stale_chunks }), { chunks: 0, ops: 0, stale: 0 });

  return (
    <section>
      <header className="page-head">
        <h1>Repositories &amp; indexing</h1>
        <p>The ingestion pipeline: connectors, path rules, secret scan, parser agents, embeddings, typed store. Incremental runs re-index only changed files. The stale-reference count must stay at zero.</p>
      </header>
      <div className="grid-4">
        <div className="stat"><div className="num"><Counter value={status.length} /></div><div className="label">repositories indexed</div></div>
        <div className="stat"><div className="num"><Counter value={totals.chunks} /></div><div className="label">chunks (pgvector)</div></div>
        <div className="stat"><div className="num"><Counter value={totals.ops} /></div><div className="label">API operations</div></div>
        <div className="stat"><div className="num" style={{ color: totals.stale ? "var(--bad)" : "var(--ok)" }}><Counter value={totals.stale} /></div><div className="label">stale references</div></div>
      </div>
      {message && <div className="notice fade-in">{message}</div>}
      {status.map((s, i) => (
        <div key={s.repo_id} className="card fade-in" style={{ animationDelay: `${i * 80}ms` }}>
          <div className="row-actions" style={{ justifyContent: "space-between" }}>
            <div>
              <h3 style={{ marginBottom: 2 }}>{s.repo_id}</h3>
              <div className="small muted">indexed commit <span className="mono">{s.indexed_commit}</span> · {s.chunks} chunks · {s.api_operations} operations</div>
            </div>
            {canAdmin && (
              <div className="row-actions">
                <button className="primary" onClick={() => act(`Incremental index of ${s.repo_id}`, data.runIndex(session.access_token, s.repo_id, "incremental"))}>Run incremental index</button>
                <button className="secondary" onClick={() => act(`Full rebuild of ${s.repo_id}`, data.runIndex(session.access_token, s.repo_id, "full"))}>Full rebuild</button>
                <button className="danger" onClick={() => window.confirm(`Delete the index of ${s.repo_id}?`) && act(`Delete ${s.repo_id} index`, data.deleteIndex(session.access_token, s.repo_id))}>Delete index</button>
              </div>
            )}
          </div>
        </div>
      ))}
      {status.length === 0 && <div className="empty">No index yet. The data plane indexes on start (INDEX_ON_START=true).</div>}

      <div className="card table-wrap">
        <h3>Ingestion runs</h3>
        <table>
          <thead><tr><th>Repo</th><th>Mode</th><th>From → to</th><th>Changed</th><th>Unchanged</th><th>Deleted</th><th>Blocked</th><th>Chunks</th><th>Stale</th></tr></thead>
          <tbody>
            {runs.map((r) => (
              <tr key={r.id}>
                <td>{r.repo_id}</td>
                <td><span className={`chip ${r.mode === "incremental" ? "ok" : ""}`}>{r.mode}</span></td>
                <td className="mono small">{r.from_commit || "—"} → {r.to_commit}</td>
                <td>{r.files_changed}</td><td>{r.files_unchanged}</td><td>{r.files_deleted}</td><td>{r.files_blocked}</td>
                <td>{r.chunks_written}</td><td>{r.stale_references}</td>
              </tr>
            ))}
            {runs.length === 0 && <tr><td colSpan="9" className="muted">No runs yet.</td></tr>}
          </tbody>
        </table>
      </div>

      {canAudit && (
        <div className="card table-wrap">
          <h3>Secret findings (fingerprints only)</h3>
          <table>
            <thead><tr><th>Repo</th><th>Commit</th><th>File</th><th>Line</th><th>Rule</th><th>Action</th><th>Fingerprint</th></tr></thead>
            <tbody>
              {(findings || []).map((f) => (
                <tr key={`${f.commit_sha}-${f.path}-${f.line}-${f.rule}`}>
                  <td>{f.repo_id}</td><td className="mono small">{f.commit_sha}</td><td className="mono small">{f.path}</td>
                  <td>{f.line}</td><td>{f.rule}</td>
                  <td><span className={`chip ${f.action === "block" ? "bad" : "warn"}`}>{f.action}</span></td>
                  <td className="mono small">{f.fingerprint}</td>
                </tr>
              ))}
              {(findings || []).length === 0 && <tr><td colSpan="7" className="muted">No findings.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
