"""Compact read-only case evidence for manual audit, never an alternate scorer."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
report = json.loads((ROOT / "evaluation_v2_result_16e_full_luna.json").read_text(encoding="utf-8"))
old = {row["id"]: row for row in json.loads((ROOT / "evaluation_v2_result_16d_luna.json").read_text(encoding="utf-8"))["cases"]}
wanted = set(sys.argv[1:])
for row in report["cases"]:
    if wanted and row["id"] not in wanted:
        continue
    trace = row["trace"]
    print(json.dumps({"id": row["id"], "question": row["question"],
        "16D_pass": old[row["id"]]["score"]["passed"], "16E_pass": row["score"]["passed"],
        "failed_checks": row["score"]["failed_checks"],
        "missing_answer": row["score"].get("details", {}).get("missing_answer_facts"),
        "missing_context": row["score"].get("details", {}).get("missing_context_facts"),
        "citation_score": row["score"].get("details", {}).get("citation"),
        "answer": trace["response"].get("answer"), "sources": trace["response"].get("sources"),
        "verification": {key: trace.get("verification", {}).get(key) for key in ("verifier_verdict", "missing_points", "revision_used", "error")},
        "citation_fallback": trace.get("pipeline_result", {}).get("citation", {}).get("fallback_used"),
        "aux_outputs": [{key: call.get(key) for key in ("phase", "output", "done_reason")}
                        for call in trace.get("openai_requests", []) if call["phase"] in ("verifier", "rewriter", "rewriter_retry")]}, ensure_ascii=False))
