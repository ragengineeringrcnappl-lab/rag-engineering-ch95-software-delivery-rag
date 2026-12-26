import React from "react";

// Animated architecture diagram. Dashed lines flow; nodes pulse. Pure SVG, no chart library.
const NODES = [
  { x: 20, y: 40, label: "Identity", sub: "signed token" },
  { x: 200, y: 40, label: "Control plane", sub: "signed decision :8108" },
  { x: 380, y: 40, label: "Query router", sub: "LangGraph :8109" },
  { x: 560, y: 40, label: "Retrievers", sub: "code · api · doc · telemetry" },
  { x: 740, y: 40, label: "Alignment", sub: "traces validate links" },
  { x: 560, y: 150, label: "Citation verifier", sub: "resolves every ref" },
  { x: 380, y: 150, label: "Answer", sub: "labelled claims" },
  { x: 200, y: 150, label: "Audit", sub: "append-only, hashed" },
  { x: 20, y: 150, label: "Index", sub: "pgvector + typed tables" },
];
const EDGES = [[0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 6], [6, 7], [8, 2]];

export default function Architecture() {
  return (
    <div className="arch-wrap">
      <svg viewBox="0 0 900 230" role="img" aria-label="Architecture diagram">
        <defs>
          <linearGradient id="g" x1="0" x2="1"><stop offset="0" stopColor="#4fd1c5" /><stop offset="1" stopColor="#7aa2ff" /></linearGradient>
        </defs>
        {EDGES.map(([a, b], i) => {
          const A = NODES[a], B = NODES[b];
          const x1 = A.x + 150, y1 = A.y + 30;
          const x2 = B.x, y2 = B.y + 30;
          const d = Math.abs(A.y - B.y) > 0 ? `M ${A.x + 75} ${A.y + 60} L ${B.x + 75} ${B.y}` : `M ${x1} ${y1} L ${x2} ${y2}`;
          return <path key={i} d={d} className="flow-line" stroke="url(#g)" strokeWidth="2" fill="none" style={{ animationDelay: `${i * 0.2}s` }} />;
        })}
        {NODES.map((n, i) => (
          <g key={n.label} className="node-pulse" style={{ animationDelay: `${i * 0.25}s` }}>
            <rect x={n.x} y={n.y} width="150" height="60" rx="12" fill="#1d2740" stroke="#2b3754" />
            <text x={n.x + 75} y={n.y + 26} textAnchor="middle" fill="#e8edf7" fontSize="14" fontWeight="700">{n.label}</text>
            <text x={n.x + 75} y={n.y + 45} textAnchor="middle" fill="#95a2bd" fontSize="11">{n.sub}</text>
          </g>
        ))}
      </svg>
    </div>
  );
}
