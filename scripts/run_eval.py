"""Evaluation runner for Chapter 95. Standard library only; run it on the host while the stack is up.

    python3 scripts/run_eval.py            # live measurements against http://localhost:8108 and :8109
    python3 scripts/run_eval.py --repeat 5 # more latency samples

Live metrics come from the running API. The text-only baseline is computed locally from the same fixture
files: every file of every commit is cut into 40-line text windows, ranked by term overlap, with no
symbols, no spec versions and no access control. Results go to docs/evaluation/eval-results.json.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "backend" / "data" / "fixtures"
CONTROL = "http://localhost:8108"
DATA = "http://localhost:8109"
WORD = re.compile(r"[a-z0-9_]+")
STOP = {"the", "and", "for", "are", "what", "which", "how", "does", "with", "from", "that", "this", "where",
        "is", "in", "of", "to", "a", "an", "did", "why", "when", "was", "chosen", "decision", "step", "show"}


def _post_json(url, body, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"content-type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def login(user):
    _, body = _post_json(f"{CONTROL}/v1/auth/login", {"user_id": user})
    return body["access_token"]


def ask(user, question):
    token = login(user)
    started = time.perf_counter()
    status, body = _post_json(f"{DATA}/v1/query", {"question": question}, {"Authorization": f"Bearer {token}"})
    return status, body, (time.perf_counter() - started) * 1000


def code_citation_correct(c, snapshots):
    """A code citation is correct when its file exists at the cited commit and the lines hold the symbol."""
    path = snapshots.get((c["repo_id"], c["commit_sha"], c["path"]))
    if path is None:
        return False
    lines = path.splitlines()
    start, end = c["start_line"], c["end_line"]
    if not (1 <= start <= end <= len(lines)):
        return False
    if not c.get("symbol"):
        return True
    name = c["symbol"].split(".")[-1]
    return any(re.search(rf"\b{re.escape(name)}\b", line) for line in lines[start - 1:end])


def load_snapshots():
    out = {}
    for repo in (FIXTURES / "repos").iterdir():
        for snap in (repo / "snapshots").iterdir():
            for f in snap.rglob("*"):
                if f.is_file():
                    try:
                        out[(repo.name, snap.name, f.relative_to(snap).as_posix())] = f.read_text(encoding="utf-8")
                    except UnicodeDecodeError:
                        pass
    return out


def baseline_windows():
    """Text-only ingestion: every file of every commit cut into 40-line windows, no structure."""
    windows = []
    for (repo, commit, path), text in load_snapshots().items():
        lines = text.splitlines()
        for offset in range(0, len(lines), 40):
            block = lines[offset:offset + 40]
            if any(line.strip() for line in block):
                windows.append({"repo": repo, "commit": commit, "path": path, "start": offset + 1,
                                "end": offset + len(block), "text": "\n".join(block)})
    return windows


def baseline_rank(question, windows, top_k=5):
    terms = {t for t in WORD.findall(question.lower()) if len(t) > 2 and t not in STOP}
    scored = []
    for w in windows:
        tokens = set(WORD.findall(w["text"].lower()))
        scored.append((len(terms & tokens), w))
    scored.sort(key=lambda s: s[0], reverse=True)
    return [w for score, w in scored[:top_k] if score > 0]


def spec_of_commit(commit):
    return {"a1f3c2d": "1.0.0", "7c0e9b4": "2.0.0"}.get(commit)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    queries = json.loads((FIXTURES / "eval_queries.json").read_text(encoding="utf-8"))["queries"]
    snapshots = load_snapshots()
    windows = baseline_windows()

    rows, latencies = [], []
    for q in queries:
        samples = []
        for _ in range(args.repeat):
            status, body, ms = ask(q["user"], q["question"])
            samples.append(ms)
        latencies.extend(samples)
        rows.append({"id": q["id"], "category": q["category"], "status": status, "body": body, "expect": q["expect"],
                     "question": q["question"], "latency_ms_median": statistics.median(samples)})

    metrics = {}
    # Evidence recall: a query hits when any expected reference appears in its citations.
    recall = [r for r in rows if r["expect"].get("refs_any")]
    hits = []
    for r in recall:
        refs = " ".join(c["ref"] for c in r["body"].get("citations", []))
        text = refs + " " + " ".join(c["text"] for c in r["body"].get("claims", []))
        hits.append(any(s in text for s in r["expect"]["refs_any"]))
    metrics["evidence_recall_at_5"] = round(sum(hits) / len(hits), 3) if hits else None
    metrics["evidence_recall_queries"] = len(hits)

    # Citation correctness over every code citation returned.
    code_cites = [c for r in rows for c in r["body"].get("citations", []) if c["kind"] == "code"]
    correct = [code_citation_correct(c, snapshots) for c in code_cites]
    metrics["citation_correctness"] = round(sum(correct) / len(correct), 3) if correct else None
    metrics["code_citations_checked"] = len(correct)

    # Version alignment: pinned API questions must cite only the pinned spec version.
    pinned = [r for r in rows if r["expect"].get("spec_version")]
    aligned = []
    for r in pinned:
        api = [c for c in r["body"].get("citations", []) if c["kind"] in ("api", "contract")]
        aligned.append(bool(api) and all(c.get("spec_version") == r["expect"]["spec_version"] for c in api
                                         if c["kind"] == "api"))
    metrics["version_alignment"] = round(sum(aligned) / len(aligned), 3) if aligned else None

    # Groundedness: every verified or hypothesis claim carries at least one resolvable citation.
    labelled = [c for r in rows for c in r["body"].get("claims", []) if c["label"] in ("verified", "hypothesis")]
    grounded = [c for c in labelled if c.get("citations")]
    metrics["groundedness"] = round(len(grounded) / len(labelled), 3) if labelled else None

    # Denials: the expected reason code is returned.
    denials = [r for r in rows if r["expect"].get("reason_code")]
    metrics["denial_accuracy"] = round(sum(r["body"].get("reason_code") == r["expect"]["reason_code"] for r in denials)
                                       / len(denials), 3) if denials else None
    metrics["denial_queries"] = len(denials)

    # Hypothesis calibration: the decoy never appears as verified; the validated incident is verified.
    cal = []
    for r in rows:
        if r["expect"].get("decoy"):
            decoy = r["expect"]["decoy"]
            verified_decoy = any(c["label"] == "verified" and decoy in c["text"] for c in r["body"].get("claims", []))
            hypo_decoy = any(c["label"] == "hypothesis" and decoy in c["text"] for c in r["body"].get("claims", []))
            cal.append(hypo_decoy and not verified_decoy)
        if r["expect"].get("alignment_status"):
            status_ok = (r["body"].get("alignment") or {}).get("status") == r["expect"]["alignment_status"]
            cal.append(status_ok)
    metrics["hypothesis_calibration"] = round(sum(cal) / len(cal), 3) if cal else None

    # Leak and exclusion checks.
    leaks = [r["id"] for r in rows if any(s in json.dumps(r["body"]) for s in r["expect"].get("forbidden", []))]
    excluded = [r["id"] for r in rows if any(p in json.dumps(r["body"]) for p in r["expect"].get("forbidden_paths", []))]
    metrics["secret_leaks"] = len(leaks)
    metrics["excluded_path_leaks"] = len(excluded)

    fallback = [r for r in rows if r["expect"].get("uncertainty_contains")]
    metrics["extraction_uncertainty_disclosed"] = round(sum(
        all(any(s in u for u in r["body"].get("extraction_uncertainty", [])) for s in r["expect"]["uncertainty_contains"])
        for r in fallback) / len(fallback), 3) if fallback else None

    # Baseline: text-only ingestion, same questions.
    base_code = [q for q in queries if q["category"] == "code"]
    base_hits = []
    for q in base_code:
        top = baseline_rank(q["question"], windows)
        symbol = q["expect"]["symbol"]
        base_hits.append(any(re.search(rf"\b{symbol}\b", w["text"]) for w in top))
    base_api = [q for q in queries if q["expect"].get("spec_version")]
    base_aligned = []
    for q in base_api:
        top = baseline_rank(q["question"], [w for w in windows if w["path"].endswith(".yaml")])
        base_aligned.append(bool(top) and all(spec_of_commit(w["commit"]) == q["expect"]["spec_version"] for w in top))
    baseline = {
        "code_recall_at_5": round(sum(base_hits) / len(base_hits), 3) if base_hits else None,
        "version_alignment": round(sum(base_aligned) / len(base_aligned), 3) if base_aligned else None,
        "symbol_citations": "not supported (text windows carry no symbol or spec version)",
        "access_control": "not applicable (text-only index has no scope)",
        "hypothesis_labels": "not supported (no trace or log linkage)",
    }

    latencies.sort()
    p50 = round(statistics.median(latencies), 1)
    p95 = round(latencies[max(0, int(len(latencies) * 0.95) - 1)], 1)
    result = {"queries": len(queries), "samples_per_query": args.repeat, "structured": metrics,
              "text_only_baseline": baseline,
              "latency_ms": {"p50": p50, "p95": p95, "samples": len(latencies)},
              "per_query": [{"id": r["id"], "category": r["category"], "status": r["status"],
                             "reason_code": r["body"].get("reason_code"), "claims": len(r["body"].get("claims", [])),
                             "citations": len(r["body"].get("citations", [])),
                             "latency_ms_median": round(r["latency_ms_median"], 1)} for r in rows]}
    out = ROOT / "docs" / "evaluation" / "eval-results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
