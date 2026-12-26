import React, { useEffect, useRef, useState } from "react";
import { data } from "../api.js";
import Pipeline from "../components/Pipeline.jsx";

const STEPS = [
  { key: "identity", label: "Identity", sub: "token verified" },
  { key: "route", label: "Route", sub: "retrievers chosen" },
  { key: "policy", label: "Policy", sub: "signed decision" },
  { key: "scope", label: "Scope", sub: "repos, signals, envs" },
  { key: "retrieve", label: "Retrieve", sub: "code, api, docs, ci" },
  { key: "align", label: "Align", sub: "deploy window, traces" },
  { key: "verify", label: "Verify", sub: "citations resolve" },
  { key: "audit", label: "Audit", sub: "row written" },
];
const EXAMPLES = [
  "Why does POST /v1/orders return 5xx since the last production deployment?",
  "Where is reserve_stock defined and which handler calls it?",
  "Is customer_ref required in v2 of the orders API?",
  "What changed between the v1 and v2 orders API?",
  "How does payments-gateway capture charges?",
];

function failedStepFor(reason) {
  if (["UNAUTHENTICATED"].includes(reason)) return 0;
  if (["POLICY_UNAVAILABLE", "DECISION_REJECTED"].includes(reason)) return 2;
  return 3;
}

function Meter({ value }) {
  const [w, setW] = useState(0);
  useEffect(() => { const t = setTimeout(() => setW(Math.round((value || 0) * 100)), 80); return () => clearTimeout(t); }, [value]);
  return <div className="meter" title={`confidence ${value}`}><div style={{ width: `${w}%` }} /></div>;
}

export default function Ask({ session }) {
  const [question, setQuestion] = useState(EXAMPLES[0]);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState(-1);
  const [failed, setFailed] = useState(-1);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const timer = useRef(null);

  useEffect(() => () => clearInterval(timer.current), []);

  async function ask() {
    if (!session) return;
    setBusy(true); setError(""); setResult(null); setFailed(-1); setStep(0);
    clearInterval(timer.current);
    timer.current = setInterval(() => setStep((s) => (s < 6 ? s + 1 : s)), 300);
    const res = await data.query(session.access_token, question);
    clearInterval(timer.current);
    setBusy(false);
    if (res.status === 0 || res.status === 500) { setError(res.data?.detail || "The data plane did not answer."); setStep(-1); return; }
    setResult(res.data);
    if (res.data && res.data.allowed) setStep(STEPS.length);
    else { setFailed(failedStepFor(res.data?.reason_code)); setStep(failedStepFor(res.data?.reason_code)); }
  }

  const claims = result?.claims || [];
  const groups = ["verified", "hypothesis", "missing"];

  return (
    <section>
      <header className="page-head">
        <h1>Ask the assistant</h1>
        <p>Every answer is built from scoped evidence. Claims are labelled <b>verified</b> (shown by cited evidence), <b>hypothesis</b> (a candidate, never a cause unless validated) or <b>missing</b>.</p>
      </header>
      <div className="card">
        <textarea aria-label="question" value={question} onChange={(e) => setQuestion(e.target.value)} />
        <div className="examples">
          {EXAMPLES.map((ex) => <button key={ex} className="chip subtle" onClick={() => setQuestion(ex)}>{ex.length > 56 ? ex.slice(0, 56) + "…" : ex}</button>)}
        </div>
        <div className="row-actions">
          <button className="primary" onClick={ask} disabled={busy || !session || question.trim().length < 5}>Ask</button>
          <span className="muted small">Signed in as {session ? session.display_name : "nobody"}</span>
        </div>
      </div>

      {(busy || result) && (
        <div className="card fade-in">
          <h3>Question path</h3>
          <Pipeline steps={STEPS} activeIndex={busy ? step : result?.allowed ? STEPS.length : step} failedIndex={failed} />
        </div>
      )}

      {error && <div className="card denied">{error}</div>}

      {result && !result.allowed && (
        <div className="card denied fade-in">
          <h3>Request denied: {result.reason_code}</h3>
          <div className="claims">{claims.map((c, i) => <div key={i} className="claim missing"><span className="claim-label">missing</span><div>{c.text}</div></div>)}</div>
          <p className="muted small">Denials are audited with their reason code. No evidence was retrieved.</p>
        </div>
      )}

      {result && result.allowed && (
        <>
          <div className="card fade-in">
            <h3>Summary</h3>
            <p style={{ margin: 0, lineHeight: 1.6 }}>{result.summary}</p>
            <div style={{ marginTop: 10 }}>
              <span className="chip">route: {result.route.join(", ")}</span>
              <span className="chip">repos: {result.scope.repos.join(", ")}</span>
              <span className="chip">environments: {result.scope.environments.join(", ") || "none"}</span>
              {result.scope.excluded_repo_count > 0 && <span className="chip warn">{result.scope.excluded_repo_count} repo(s) outside your access</span>}
              <span className="chip subtle">{result.latency_ms} ms</span>
              <span className="chip subtle">citations checked {result.verification?.checked ?? 0}, failed {result.verification?.failed?.length ?? 0}</span>
            </div>
          </div>

          {result.alignment && (
            <div className="card fade-in">
              <h3>Alignment: {result.alignment.status}</h3>
              {result.alignment.deployment && (
                <p className="small muted" style={{ marginTop: 0 }}>
                  Deployment {result.alignment.deployment.deployment_id} ({result.alignment.deployment.service}, {result.alignment.deployment.environment}) at {result.alignment.deployment.deployed_at}, commit {result.alignment.deployment.commit_sha}, previous {result.alignment.deployment.previous_commit_sha}.
                </p>
              )}
            </div>
          )}

          {groups.map((label) => {
            const items = claims.filter((c) => c.label === label);
            if (!items.length) return null;
            return (
              <div key={label} className="card">
                <h3 style={{ textTransform: "capitalize" }}>{label} ({items.length})</h3>
                <div className="claims">
                  {items.map((c, i) => (
                    <div key={i} className={`claim ${c.label}`} style={{ animationDelay: `${i * 60}ms` }}>
                      <div className="claim-label">{c.label}{c.confidence != null ? ` · confidence ${c.confidence}` : ""}</div>
                      <div style={{ marginTop: 4, lineHeight: 1.5 }}>{c.text}</div>
                      {c.confidence != null && <Meter value={c.confidence} />}
                      {c.validation_steps?.length > 0 && (
                        <ul className="validate-list">{c.validation_steps.map((v) => <li key={v}>{v}</li>)}</ul>
                      )}
                      {c.citations?.length > 0 && <div className="refs">{c.citations.map((r) => <span key={r} className="ref">{r}</span>)}</div>}
                    </div>
                  ))}
                </div>
              </div>
            );
          })}

          {result.extraction_uncertainty?.length > 0 && (
            <div className="card">
              <h3>Extraction uncertainty</h3>
              <ul className="bullets small">{result.extraction_uncertainty.map((u) => <li key={u}>{u}</li>)}</ul>
            </div>
          )}
        </>
      )}
    </section>
  );
}
