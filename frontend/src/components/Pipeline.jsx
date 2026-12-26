import React from "react";

// Animated stepper for the question path. activeIndex marks the step in progress; failedIndex the step that stopped it.
export default function Pipeline({ steps, activeIndex = -1, failedIndex = -1 }) {
  return (
    <ol className="pipeline">
      {steps.map((step, i) => {
        const state = i === failedIndex ? "failed" : i < activeIndex ? "done" : i === activeIndex ? "active" : "todo";
        return (
          <li key={step.key} className={`step ${state}`} style={{ animationDelay: `${i * 80}ms` }}>
            <div className="step-dot">{state === "done" ? "✓" : state === "failed" ? "✕" : i + 1}</div>
            <div className="step-title">{step.label}</div>
            <div className="step-sub">{step.sub}</div>
          </li>
        );
      })}
    </ol>
  );
}
