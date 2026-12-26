import React from "react";

// 5xx-rate line with deployment markers. Draws in on mount. Values are fractions (0.11 = 11%).
export default function Series({ points = [], deployments = [] }) {
  if (points.length === 0) return <div className="empty">No telemetry in your scope for this selection.</div>;
  const W = 860, H = 240, P = 36;
  const times = points.map((p) => new Date(p.time).getTime());
  const t0 = Math.min(...times), t1 = Math.max(...times);
  const vmax = Math.max(0.05, ...points.map((p) => p.value));
  const x = (t) => P + ((t - t0) / Math.max(1, t1 - t0)) * (W - 2 * P);
  const y = (v) => H - P - (v / vmax) * (H - 2 * P);
  const path = points.map((p, i) => `${i === 0 ? "M" : "L"} ${x(new Date(p.time).getTime())} ${y(p.value)}`).join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="5xx rate over time">
      {[0, 0.5, 1].map((f) => (
        <g key={f}>
          <line x1={P} x2={W - P} y1={P + f * (H - 2 * P)} y2={P + f * (H - 2 * P)} stroke="#2b3754" />
          <text x={6} y={P + f * (H - 2 * P) + 4} fill="#95a2bd" fontSize="11">{((1 - f) * vmax * 100).toFixed(1)}%</text>
        </g>
      ))}
      <path d={path} fill="none" stroke="#4fd1c5" strokeWidth="3" className="draw" />
      {points.map((p, i) => (
        <circle key={i} cx={x(new Date(p.time).getTime())} cy={y(p.value)} r="3.5" fill={p.value >= 0.02 ? "#f87171" : "#34d399"} />
      ))}
      {deployments.map((d) => {
        const t = new Date(d.deployed_at).getTime();
        if (t < t0 || t > t1) return null;
        return (
          <g key={d.deployment_id}>
            <line x1={x(t)} x2={x(t)} y1={P} y2={H - P} stroke="#fbbf24" strokeDasharray="4 4" />
            <text x={x(t) + 4} y={P + 12} fill="#fde68a" fontSize="11">{d.deployment_id}</text>
          </g>
        );
      })}
    </svg>
  );
}
