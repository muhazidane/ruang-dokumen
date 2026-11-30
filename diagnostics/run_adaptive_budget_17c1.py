"""Frozen, one-pass local Qwen experiment. Original 55 cases/scorer unchanged."""
import argparse
import hashlib
import importlib
import json
import statistics
import sys
import time
import urllib.request
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evaluate_v2 as baseline
import corpus_migration as migration
import generation_context
import llm_provider
from knowledge_catalog import buat_catalog

old_runner = importlib.import_module("diagnostics.16f_b.evaluate")
OUTPUT = ROOT / "evaluation_v2_result_17c1_adaptive_budget.json"
MANIFEST = ROOT / "diagnostics/adaptive_budget_manifest_17c1.json"
SMOKE = ROOT / "diagnostics/adaptive_budget_smoke_17c1.json"
BEFORE = ROOT / "diagnostics/adaptive_budget_preflight_17c1.json"
DELTA = ROOT / "diagnostics/adaptive_budget_delta_17c1.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(path, data):
    old_runner.dump(path, data)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def integrity(collection, frozen=None):
    before = read(BEFORE)["files"]
    runtime = read(DELTA)["files"]
    assert set(runtime) == {"generation_context.py"}
    changed_tests = {"test_adaptive_budget_17c1.py", "test_reliability_14d.py", "test_answer_verifier.py",
                     "test_full_luna.py", "test_llm_provider.py", "test_api.py", "test_twohop_expansion.py"}
    protected = {n: h for n, h in before.items() if n not in changed_tests | set(runtime) and Path(n).parts[0] != "chroma_data"}
    checks = {
        "all_other_preexisting_files_identical": all(digest(ROOT/n) == h for n,h in protected.items()),
        "only_answer_budget_runtime_delta": all(before[n] == r["before"] and digest(ROOT/n) == r["after"] for n,r in runtime.items()),
        "local_default_model": baseline.rag_chat.MODEL_JAWABAN == "qwen3:4b-instruct" and llm_provider.ACTIVE_GENERATOR.get() is None,
    }
    state, old = read(old_runner.STATE), read(old_runner.MANIFEST)
    old_checks = old_runner.integrity(collection, state, old)
    checks.update({k: v for k,v in old_checks.items() if k not in ("foundation", "tests")})
    if frozen:
        checks["frozen_runtime"] = baseline.foundation_hashes() == frozen["foundation_sha256"]
        checks["frozen_tests"] = {p.name:digest(p) for p in sorted(ROOT.glob("test*.*")) if p.suffix in (".py", ".cjs")} == frozen["tests_sha256"]
        checks["frozen_runner"] = digest(Path(__file__)) == frozen["runner_sha256"]
    return checks


@contextmanager
def observe(calls):
    original = baseline.rag_chat.urlopen
    def observed(request, *args, **kwargs):
        payload = json.loads(request.data)
        assert request.full_url == "http://localhost:11434/api/generate"
        assert payload["model"] == "qwen3:4b-instruct"
        assert payload["think"] is False and payload["options"]["temperature"] == 0
        phase = baseline.rag_chat.GENERATION_PHASE.get()
        if payload["system"].startswith("Tugas Anda hanya mengubah"):
            phase = "rewriting"
        row = {"phase": phase, "model": payload["model"], "num_predict": payload["options"]["num_predict"],
               "temperature": 0, "think": False, "timeout_seconds": kwargs.get("timeout")}
        calls.append(row)
        started = time.perf_counter()
        try:
            response = original(request, *args, **kwargs)
        except (OSError, ValueError) as error:
            row.update(transport_error=type(error).__name__, elapsed_seconds=round(time.perf_counter()-started,3))
            raise
        class Receipt:
            def __enter__(self):
                response.__enter__()
                return self
            def __exit__(self, *exc):
                return response.__exit__(*exc)
            def read(self, *a, **kw):
                try:
                    body = response.read(*a, **kw)
                except (OSError, ValueError) as error:
                    row["transport_error"] = type(error).__name__
                    raise
                finally:
                    row["elapsed_seconds"] = round(time.perf_counter()-started,3)
                result = json.loads(body)
                row.update({key: result.get(key) for key in ("model", "done_reason", "eval_count", "prompt_eval_count", "total_duration", "load_duration", "prompt_eval_duration", "eval_duration")})
                return body
        return Receipt()
    with llm_provider.generation_provider(None), patch.object(llm_provider.OpenAIProvider, "generate", side_effect=AssertionError("No cloud calls")), patch.object(baseline.rag_chat, "urlopen", observed):
        yield


def summary(report):
    calls = [r for r in report["local_requests"] if r["phase"] in ("generation", "revision")]
    counts = [r["eval_count"] for r in calls if isinstance(r.get("eval_count"), int)]
    latencies = [r["trace"]["elapsed_seconds"] for r in report["cases"]]
    return {"answer_calls_by_budget": dict(Counter(r["num_predict"] for r in calls)),
            "draft_calls_by_budget": dict(Counter(r["num_predict"] for r in calls if r["phase"] == "generation")),
            "revision_calls_by_budget": dict(Counter(r["num_predict"] for r in calls if r["phase"] == "revision")),
            "answer_done_reason": dict(Counter(r.get("done_reason", "unavailable") for r in calls)),
            "timeout_count_all_phases": sum(r.get("transport_error") in ("TimeoutError", "timeout") for r in report["local_requests"]),
            "output_tokens": {"observed":len(counts), "min":min(counts) if counts else None, "max":max(counts) if counts else None,
                              "mean":statistics.mean(counts) if counts else None, "median":statistics.median(counts) if counts else None,
                              "values":counts},
            "case_latency_seconds": {"mean":statistics.mean(latencies) if latencies else None, "median":statistics.median(latencies) if latencies else None},
            "verifier_verdicts":dict(Counter(r["trace"].get("verification",{}).get("verifier_verdict","not_run") for r in report["cases"]))}


def freeze(collection):
    assert not MANIFEST.exists() and not OUTPUT.exists(), "Never overwrite an experiment freeze/result"
    checks = integrity(collection)
    assert all(checks.values()), checks
    manifest = {"stage":"17C-1", "created_at":old_runner.now(), "foundation_sha256":baseline.foundation_hashes(),
        "tests_sha256":{p.name:digest(p) for p in sorted(ROOT.glob("test*.*")) if p.suffix in (".py", ".cjs")},
        "runner_sha256":digest(Path(__file__)), "dataset_sha256":digest(baseline.DATASET),
        "scorer_sha256":digest(Path(baseline.__file__)), "knowledge_base":read(old_runner.MANIFEST)["knowledge_base"],
        "answer_budgets":generation_context.ANSWER_BUDGETS, "auxiliary_budgets":{"rewriter":256,"verifier":192,"evidence":256},
        "timeout_seconds":300, "models":{"generation":"qwen3:4b-instruct", "embedding":"qwen3-embedding:0.6b"},
        "baseline_result_sha256":digest(old_runner.OUTPUT), "integrity":checks}
    dump(MANIFEST, manifest)
    print("Frozen 17C-1: exact same dataset/scorer/context/prompts; answer budget helper only.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("freeze", "smoke", "benchmark", "check"))
    args = parser.parse_args()
    collection = baseline.rag_chat.buka_collection()
    if args.mode == "freeze":
        freeze(collection)
        return 0
    frozen = read(MANIFEST)
    checks = integrity(collection, frozen)
    assert all(checks.values()), checks
    if args.mode == "check":
        dump(ROOT/"diagnostics/adaptive_budget_integrity_17c1.json", checks)
        print(json.dumps(checks), flush=True)
        return 0
    if args.mode == "smoke":
        assert not SMOKE.exists() and not OUTPUT.exists(), "No repeat smoke/tuning after results"
        with urllib.request.urlopen("http://localhost:11434/api/tags", timeout=10) as response:
            models = json.load(response)
        selected = {r["name"]:r["digest"] for r in models["models"] if r["name"] in frozen["models"].values()}
        assert len(selected) == 2, "Required local models unavailable"
        questions = ["Berapa jatah cuti tahunan?", "Jelaskan prosedur cuti secara lengkap.",
            "Jelaskan prosedur reimbursement dari awal sampai akhir termasuk tenggat dan approval.",
            "Jelaskan perbedaan reimbursement dan corporate card beserta aturan penggunaannya."]
        report = {"stage":"17C-1 smoke", "model_digests":selected, "cases":[], "local_requests":[]}
        dataset = baseline.load_dataset()
        for index, question in enumerate(questions,1):
            print(f"SMOKE {index}: {question}", flush=True)
            start = len(report["local_requests"])
            with observe(report["local_requests"]):
                trace = baseline.run_case({"question":question}, collection)
            calls = report["local_requests"][start:]
            report["cases"].append({"id":f"SMOKE{index}", "question":question,"trace":trace,"local_requests":calls})
            report["integrity"] = integrity(collection, frozen)
            dump(SMOKE, report)
            print(f"  HTTP {trace['http_status']} | {trace['elapsed_seconds']}s | {trace['response']}",flush=True)
            if old_runner.technical_failure(trace,calls):
                return 2
        return 0
    assert not OUTPUT.exists(), "One official benchmark only; never overwrite or rerun"
    smoke = read(SMOKE)
    assert len(smoke["cases"]) == 4 and all(r["trace"]["http_status"] == 200 for r in smoke["cases"])
    dataset = baseline.load_dataset()
    assert len(dataset["cases"]) == 55
    report = {"stage":"17C-1", "status":"running", "started_at":old_runner.now(), "frozen":frozen,
        "rubric":dataset["rubric"], "metric_definitions":baseline.METRIC_DEFINITIONS,
        "catalog":buat_catalog(collection), "cases":[], "local_requests":[], "limitations":dataset["limitations"]}
    indexed=collection.get(include=["documents","metadatas"])
    rows=[{"id":key,**indexed["metadatas"][i],"text":indexed["documents"][i]} for i,key in enumerate(indexed["ids"])]
    locations={key:[r for r in rows if r["source_file"] in fact["allowed_sources"] and baseline.matches(r["text"],fact["patterns"])] for key,fact in dataset["facts"].items()}
    def save():
        report.update(total=len(report["cases"]),passed=sum(r["score"]["passed"] for r in report["cases"]),metrics=baseline.summarize(report["cases"]))
        report["failed"]=report["total"]-report["passed"]
        report["statistics"]=summary(report)
        dump(OUTPUT,report)
    save()
    try:
        with observe(report["local_requests"]):
            for case in dataset["cases"]:
                print(f"[{case['id']}] {case['question']}",flush=True)
                start=len(report["local_requests"])
                trace=baseline.run_case(case,collection)
                calls=report["local_requests"][start:]
                for row in calls:
                    row["case_id"]=case["id"]
                trace["local_requests"]=calls
                if old_runner.technical_failure(trace,calls):
                    report.update(status="incomplete_local_runtime",incomplete_case={"id":case["id"],"trace":trace})
                    return 2
                score=baseline.score_case(case,trace["response"],trace,dataset["facts"],report["catalog"])
                report["cases"].append({"id":case["id"],"category":case["category"],"question":case["question"],"trace":trace,"score":score,
                    "suspected_failure_layers":baseline.suspected_layers(case,score,trace,dataset["facts"],locations)})
                save()
                print(f"  {'PASS' if score['passed'] else 'FAIL'} | {score['failed_checks']} | {trace['elapsed_seconds']}s",flush=True)
        report.update(status="complete",finished_at=old_runner.now(),comparison=old_runner.comparison.case_delta(read(old_runner.OUTPUT),report))
    finally:
        report["integrity"]=integrity(collection,frozen)
        report["integrity_unchanged"]=all(report["integrity"].values())
        if not report["integrity_unchanged"]:
            report["status"]="integrity_failed"
        save()
    return 0 if report["status"]=="complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
