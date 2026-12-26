import React, { useEffect, useState } from "react";
import { control } from "../api.js";

const SUBJECTS = ["dev-ana", "sre-kofi", "api-mei", "ic-rivera", "sec-volkov", "mgr-tan", "admin-okoro", "ext-partner"];
const REPOS = ["orders-service", "payments-gateway"];

export default function Access({ session, canAdmin, canAudit }) {
  const [policy, setPolicy] = useState(null);
  const [matrix, setMatrix] = useState(null);
  const [message, setMessage] = useState("");

  async function refresh() {
    if (!session) return;
    const p = await control.policy(session.access_token);
    setPolicy(p.ok ? p.data : null);
    if (canAudit) {
      const m = await control.matrix(session.access_token);
      setMatrix(m.ok ? m.data : null);
    }
  }
  useEffect(() => { refresh(); }, [session, canAudit]);

  async function act(label, promise) {
    const res = await promise;
    setMessage(res.ok ? `${label}: done. The next question uses the new decision.` : `${label} failed: ${res.data?.detail || res.status}`);
    refresh();
  }

  return (
    <section>
      <header className="page-head">
        <h1>Access &amp; policy</h1>
        <p>Scope comes from the active policy and repository grants. Each question gets a fresh signed decision, so a removed grant or a revoked subject stops working on the next question.</p>
      </header>
      {message && <div className="notice fade-in">{message}</div>}
      {policy && (
        <div className="card table-wrap">
          <h3>Role scopes · policy {policy.version}</h3>
          <table>
            <thead><tr><th>Role</th><th>Evidence signals</th><th>Telemetry environments</th></tr></thead>
            <tbody>
              {Object.entries(policy.roles).map(([role, scope]) => (
                <tr key={role}><td>{role}</td><td>{scope.signals.map((s) => <span key={s} className="chip">{s}</span>)}</td>
                  <td>{scope.environments.length ? scope.environments.map((e) => <span key={e} className="chip ok">{e}</span>) : <span className="chip subtle">none</span>}</td></tr>
              ))}
            </tbody>
          </table>
          <div className="small muted" style={{ marginTop: 8 }}>Enabled tenants: {policy.enabled_tenants.join(", ")}</div>
        </div>
      )}
      {matrix && (
        <div className="card table-wrap">
          <h3>Repository grants</h3>
          <table>
            <thead><tr><th>Subject</th>{REPOS.map((r) => <th key={r}>{r}</th>)}<th>Revocation</th></tr></thead>
            <tbody>
              {SUBJECTS.map((sub) => {
                const revoked = matrix.revoked_subjects.includes(sub);
                return (
                  <tr key={sub}>
                    <td>{sub}</td>
                    {REPOS.map((repo) => {
                      const granted = (matrix.grants[repo] || []).includes(sub);
                      return (
                        <td key={repo}>
                          <span className={`chip ${granted ? "ok" : "subtle"}`}>{granted ? "granted" : "none"}</span>
                          {canAdmin && (
                            <button className="ghost small" style={{ marginLeft: 6 }}
                              onClick={() => act(`${granted ? "Remove" : "Grant"} ${repo} for ${sub}`,
                                granted ? control.removeGrant(session.access_token, repo, sub) : control.grant(session.access_token, repo, sub))}>
                              {granted ? "remove" : "grant"}
                            </button>
                          )}
                        </td>
                      );
                    })}
                    <td>
                      {revoked ? <span className="chip bad">revoked</span> : <span className="chip ok">active</span>}
                      {canAdmin && (
                        <button className="ghost small" style={{ marginLeft: 6 }}
                          onClick={() => act(`${revoked ? "Restore" : "Revoke"} ${sub}`,
                            revoked ? control.restore(session.access_token, sub) : control.revoke(session.access_token, sub, "demo revocation from the UI"))}>
                          {revoked ? "restore" : "revoke"}
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {!canAdmin && <div className="small muted" style={{ marginTop: 8 }}>Read-only: changes need the platform_admin role.</div>}
        </div>
      )}
      {!matrix && canAudit === false && <div className="empty">The grant matrix is shown to security and platform roles.</div>}
    </section>
  );
}
