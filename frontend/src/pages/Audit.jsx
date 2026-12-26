import React, { useEffect, useState } from "react";
import { control } from "../api.js";

export default function Audit({ session, canAudit }) {
  const [events, setEvents] = useState([]);
  useEffect(() => {
    if (!session || !canAudit) return;
    control.audit(session.access_token).then((r) => setEvents(Array.isArray(r.data) ? r.data : []));
  }, [session, canAudit]);

  if (!canAudit) return <section><header className="page-head"><h1>Audit trail</h1></header><div className="empty">The audit trail is readable by security and platform roles.</div></section>;
  return (
    <section>
      <header className="page-head">
        <h1>Audit trail</h1>
        <p>Append-only. Every question, allowed or denied, has a row with its decision, policy version and reason code. Questions appear only as SHA-256 hashes.</p>
      </header>
      <div className="card table-wrap">
        <table>
          <thead><tr><th>Time</th><th>Service</th><th>Action</th><th>Decision</th><th>Reason</th><th>Subject</th><th>Policy</th><th>Question hash</th></tr></thead>
          <tbody>
            {events.map((e) => (
              <tr key={e.id} className="fade-in">
                <td className="small">{e.event_time.replace("T", " ").slice(0, 19)}</td>
                <td>{e.service_identity}</td><td>{e.action}</td>
                <td><span className={`chip ${e.decision === "allow" ? "ok" : "bad"}`}>{e.decision}</span></td>
                <td className="small">{e.reason_code || "—"}</td><td className="small">{e.subject_id || "—"}</td>
                <td className="small mono">{e.policy_version || "—"}</td>
                <td className="mono small">{e.question_sha256 ? e.question_sha256.slice(0, 16) + "…" : "—"}</td>
              </tr>
            ))}
            {events.length === 0 && <tr><td colSpan="8" className="muted">No events yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}
