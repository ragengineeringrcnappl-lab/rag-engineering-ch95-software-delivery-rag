import React, { useEffect, useState } from "react";
import { data } from "../api.js";
import Series from "../components/Series.jsx";

export default function Incident({ session }) {
  const [service, setService] = useState("orders-service");
  const [environment, setEnvironment] = useState("production");
  const [series, setSeries] = useState(null);
  const [deployments, setDeployments] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!session) return;
    (async () => {
      const [s, d] = await Promise.all([
        data.series(session.access_token, service, environment),
        data.deployments(session.access_token),
      ]);
      if (s.ok) { setSeries(s.data); setError(""); } else { setSeries(null); setError(s.data?.detail || "not in your scope"); }
      setDeployments(Array.isArray(d.data) ? d.data.filter((x) => x.service === service && x.environment === environment) : []);
    })();
  }, [session, service, environment]);

  return (
    <section>
      <header className="page-head">
        <h1>Incident alignment</h1>
        <p>A 5xx series for POST /v1/orders with its deployments. A spike is aligned to the deployment before it. The chart shows metrics only: validation needs the traces named on the Ask page.</p>
      </header>
      <div className="row-actions" style={{ marginBottom: 12 }}>
        <select aria-label="service" value={service} onChange={(e) => setService(e.target.value)}>
          <option value="orders-service">orders-service</option>
          <option value="payments-gateway">payments-gateway</option>
        </select>
        <select aria-label="environment" value={environment} onChange={(e) => setEnvironment(e.target.value)}>
          <option value="production">production</option>
          <option value="staging">staging</option>
        </select>
      </div>
      {error && <div className="card denied">{error}. Telemetry for this environment is outside your role.</div>}
      {series && (
        <div className="card fade-in">
          <h3>5xx rate · {series.route} · {series.environment}</h3>
          <Series points={series.points} deployments={series.deployments} />
          <div className="small muted">Red points are at or above 2 percent. Dashed lines are deployments.</div>
        </div>
      )}
      <div className="card table-wrap">
        <h3>Deployments</h3>
        <table>
          <thead><tr><th>Deployment</th><th>Environment</th><th>Deployed</th><th>Commit</th><th>Previous</th><th>CI run</th><th>Spec</th></tr></thead>
          <tbody>
            {deployments.map((d) => (
              <tr key={d.deployment_id}>
                <td className="mono small">{d.deployment_id}</td><td>{d.environment}</td>
                <td className="small">{new Date(d.deployed_at).toISOString().replace("T", " ").slice(0, 16)}Z</td>
                <td className="mono small">{d.commit_sha}</td><td className="mono small">{d.previous_commit_sha || "—"}</td>
                <td className="mono small">{d.ci_run_id}</td><td>{d.spec_version}</td>
              </tr>
            ))}
            {deployments.length === 0 && <tr><td colSpan="7" className="muted">No deployments visible.</td></tr>}
          </tbody>
        </table>
      </div>
    </section>
  );
}
