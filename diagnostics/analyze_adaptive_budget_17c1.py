"""Offline comparison of the one official run; does not call any model."""
import json
import re
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8"))


def describe(values):
    return {"n":len(values), "min":min(values) if values else None, "max":max(values) if values else None,
            "mean":statistics.mean(values) if values else None,"median":statistics.median(values) if values else None}


def summarize(report):
    cases = report["cases"]
    calls = []
    for row in cases:
        traced = row["trace"].get("generation_calls", [])
        receipts = row["trace"].get("local_requests", [])
        assert len(traced) == len(receipts), row["id"]
        # Historical receipts used the ContextVar default 'generation' for
        # rewriting; the unchanged evaluator already identifies that phase.
        calls.extend({**call, "phase": traced[i]["phase"], "case_id":row["id"]} for i,call in enumerate(receipts))
    answer_calls = [c for c in calls if c["phase"] in ("generation", "revision")]
    verifier = Counter(row["trace"].get("verification",{}).get("verifier_verdict","not_reached") for row in cases)
    return {"passed":report["passed"],"total":report["total"],"metrics":report["metrics"],
        "by_category":{cat:{"pass":sum(c["score"]["passed"] for c in cases if c["category"]==cat),
                            "total":sum(c["category"]==cat for c in cases)} for cat in sorted({c["category"] for c in cases})},
        "latency_seconds":describe([c["trace"]["elapsed_seconds"] for c in cases]),
        "final_answer_characters":describe([len(c["trace"]["response"].get("answer","")) for c in cases if c["trace"]["http_status"]==200]),
        "generation_budget":dict(Counter(c["num_predict"] for c in answer_calls)),
        "output_tokens":describe([c["eval_count"] for c in answer_calls if isinstance(c.get("eval_count"),int)]),
        "completion_reasons_all":dict(Counter(c.get("done_reason","unknown") for c in calls)),
        "completion_reasons_answers":dict(Counter(c.get("done_reason","unknown") for c in answer_calls)),
        "length_cases_by_phase":{phase:[c["case_id"] for c in calls if c["phase"]==phase and c.get("done_reason")=="length"] for phase in ("generation","revision","verifier","evidence")},
        "verifier":dict(verifier),
        "revisions_attempted":sum(c["trace"].get("verification",{}).get("revision_used",False) for c in cases),
        "revisions_succeeded":sum(c["trace"].get("verification",{}).get("revision_succeeded",False) for c in cases),
        "timeout_calls":[c for c in calls if c.get("transport_error") in ("TimeoutError","timeout")],
        "empty_sources_factual":[c["id"] for c in cases if c["category"] not in ("overview","not_found") and not c["trace"]["response"].get("sources")],
    }


def main():
    old = read("evaluation_v2_result_16f_b_twohop.json")
    new = read("evaluation_v2_result_17c1_adaptive_budget.json")
    assert new["status"]=="complete" and len(new["cases"])==55
    previous = {r["id"]:r for r in old["cases"]}
    deltas=[]
    for row in new["cases"]:
        before=previous[row["id"]]
        a,b=before["trace"],row["trace"]
        av,bv=a.get("pipeline_result",{}),b.get("pipeline_result",{})
        deltas.append({"id":row["id"],"category":row["category"], "old_pass":before["score"]["passed"],"new_pass":row["score"]["passed"],
            "old_failed":before["score"]["failed_checks"],"new_failed":row["score"]["failed_checks"],
            "budget":bv.get("generation_budget"), "old_latency":a["elapsed_seconds"],"new_latency":b["elapsed_seconds"],
            "primary_same":a.get("primary_rows")==b.get("primary_rows"),"context_same":a.get("context_rows")==b.get("context_rows"),
            "generation_context_same":a.get("generation_context")==b.get("generation_context"),
            "old_answer":a["response"].get("answer"),"new_answer":b["response"].get("answer"),
            "old_details":before["score"]["details"],"new_details":row["score"]["details"]})
    report={"baseline":summarize(old),"expanded":summarize(new),"case_deltas":deltas,
        "improved":[r["id"] for r in deltas if not r["old_pass"] and r["new_pass"]],
        "regressed":[r["id"] for r in deltas if r["old_pass"] and not r["new_pass"]],
        "retrieval_changes":[r["id"] for r in deltas if not r["primary_same"]],
        "context_changes":[r["id"] for r in deltas if not r["context_same"]],
        "generation_context_changes":[r["id"] for r in deltas if not r["generation_context_same"]]}
    (ROOT/"diagnostics/adaptive_budget_analysis_17c1.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"baseline":report["baseline"]["passed"],"expanded":report["expanded"]["passed"],
                      "improved":report["improved"],"regressed":report["regressed"],"context_changes":report["context_changes"]},indent=2))


if __name__ == "__main__":
    main()
