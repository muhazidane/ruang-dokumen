"""Mode 1 explicit live benchmark, memakai dataset/scorer 16B ASLI.

python -u evaluate_16d.py --live
Tidak memuat credential / menghubungi OpenAI saat import atau unit test.
"""
import argparse
import json
import os
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

import corpus_migration as migration
import evaluate_v2 as baseline
from evaluate_16c import compare
from knowledge_catalog import buat_catalog
from llm_provider import (ALLOWED_MODEL, OpenAIProvider, OpenAISettings, ProviderFatalError,
                          aggregate_usage, generation_provider, redact)


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "evaluation_v2_result_16d_luna.json"
PREFLIGHT = ROOT / "corpus_model_preflight_16d.json"
MANIFEST = ROOT / "corpus_model_evaluation_manifest_16d.json"


def now():
    return datetime.now(timezone.utc).isoformat()


def protected_hashes(before):
    return {name: migration.digest(ROOT / name) for name in before["protected"]}


def pipeline_compatible(before):
    allowed = {"rag_chat.py", "llm_provider.py"}
    return ({k: v for k, v in migration.pipeline_hashes().items() if k not in allowed}
            == {k: v for k, v in before["pipeline_before"].items() if k not in allowed})


def write_report(path, report, secret):
    safe = redact(report, secret)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(safe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def model_preflight(provider):
    output = provider.generate("", "Balas hanya dengan kata: OK", 32, "preflight")
    if output != "OK":
        raise ProviderFatalError("Preflight tidak memberikan tepat OK; benchmark tidak dijalankan.")
    return {"passed": True, "requested_model": ALLOWED_MODEL, "output": output,
            "request": dict(provider.requests[-1]), "finished_at": now()}


def case_delta(before, after):
    result = compare(before, after)
    result["both_passed"] = [row["id"] for row in after["cases"] if row["score"]["passed"] and row["id"] not in result["fixed_cases"]]
    old = {row["id"]: row for row in before["cases"]}
    result["retrieval_alignment"] = [{
        "id": row["id"],
        "standalone_query_equal": row["trace"].get("query_context", {}).get("standalone_query") == old[row["id"]]["trace"].get("query_context", {}).get("standalone_query"),
        "primary_ids_equal": [r["id"] for r in row["trace"].get("primary_rows", [])] == [r["id"] for r in old[row["id"]]["trace"].get("primary_rows", [])],
        "context_ids_equal": [r["id"] for r in row["trace"].get("context_rows", [])] == [r["id"] for r in old[row["id"]]["trace"].get("context_rows", [])],
        "generation_input_equal": (row["trace"].get("generation_question"), row["trace"].get("generation_context")) == (old[row["id"]]["trace"].get("generation_question"), old[row["id"]]["trace"].get("generation_context")),
    } for row in after["cases"]]
    return result


def integrity(collection, expected, before, frozen):
    return {"knowledge_base": migration.snapshot(collection, expected) == before["before"],
            "pdfs": baseline.pdf_hashes() == before["pdf_hashes"],
            "historical_artifacts": protected_hashes(before) == before["protected"],
            "engine_frozen": baseline.foundation_hashes() == frozen["foundation_sha256"],
            "backups": {name: migration.tree_hashes(ROOT / name) for name in before["backups"]} == before["backups"]}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Explicit paid API benchmark; unit tests tidak memakai flag ini.")
    parser.add_argument("--resume", action="store_true", help="Hanya kasus belum dieksekusi, input wajib identik.")
    args = parser.parse_args(argv)
    if not args.live:
        print("Tidak ada live API call. Gunakan --live untuk menjalankan benchmark 16D.")
        return 2
    if OUTPUT.exists() and not args.resume:
        print("Hasil 16D sudah ada; tidak overwrite atau mengulang benchmark.")
        return 2
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    settings = OpenAISettings.from_environment()  # guard SEBELUM client/network
    before = json.loads(PREFLIGHT.read_text(encoding="utf-8"))
    qwen = json.loads((ROOT / "evaluation_v2_result_16c.json").read_text(encoding="utf-8"))
    if not pipeline_compatible(before) or protected_hashes(before) != before["protected"]:
        raise ValueError("Pipeline/baseline di luar adapter berubah; benchmark dibatalkan.")
    dataset = baseline.load_dataset()
    if migration.digest(baseline.DATASET) != before["dataset_sha256"] or migration.digest(Path(baseline.__file__)) != before["scorer_sha256"]:
        raise ValueError("Dataset atau scorer berubah.")
    collection = baseline.rag_chat.buka_collection()
    files, expected = migration.scan_documents(ROOT / "documents", 10)
    state = migration.snapshot(collection, expected)
    if state != before["before"] or baseline.pdf_hashes() != before["pdf_hashes"]:
        raise ValueError("Corpus/index berubah; tidak boleh re-index pada benchmark ini.")
    frozen = {"foundation_sha256": baseline.foundation_hashes(), "dataset_sha256": before["dataset_sha256"],
              "scorer_sha256": before["scorer_sha256"], "knowledge_base": state,
              "provider": "openai", "requested_model": ALLOWED_MODEL, "mode": "generator_only",
              "auxiliary_model": "qwen3:4b-instruct", "embedding_model": "qwen3-embedding:0.6b",
              "temperature": 0, "reasoning_effort": "none", "budgets": [256, 384, 512],
              "sdk_version": version("openai"), "api": "Responses", "store": False,
              "protected_sha256": protected_hashes(before), "pdf_hashes": baseline.pdf_hashes()}
    if MANIFEST.exists():
        if json.loads(MANIFEST.read_text(encoding="utf-8")) != frozen:
            raise ValueError("Input/engine berubah setelah freeze16D; jangan tuning kedua.")
    else:
        with MANIFEST.open("x", encoding="utf-8") as stream:
            json.dump(frozen, stream, ensure_ascii=False, indent=2)
    catalog = buat_catalog(collection)
    data = collection.get(include=["documents", "metadatas"])
    rows = [{"id": key, **data["metadatas"][i], "text": data["documents"][i]} for i, key in enumerate(data["ids"])]
    locations = {key: [row for row in rows if row["source_file"] in fact["allowed_sources"] and baseline.matches(row["text"], fact["patterns"])]
                 for key, fact in dataset["facts"].items()}
    report = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {
        "stage": "16D", "mode": "generator_only", "status": "running", "started_at": now(),
        "frozen": frozen, "rubric": dataset["rubric"], "metric_definitions": baseline.METRIC_DEFINITIONS,
        "category_counts": dict(Counter(case["category"] for case in dataset["cases"])),
        "catalog": catalog, "cases": [], "openai_requests": [], "limitations": dataset["limitations"]}
    if report["frozen"] != frozen:
        raise ValueError("Resume memakai input berbeda.")
    if report["status"].startswith("aborted"):
        print("Benchmark telah dihentikan karena error; tidak retry/fallback otomatis.")
        return 2
    if [row["id"] for row in report["cases"]] != [case["id"] for case in dataset["cases"][:len(report["cases"])]]:
        raise ValueError("ID kasus resume tidak valid.")
    provider = OpenAIProvider(settings)
    provider.requests.extend(report["openai_requests"])
    def save():
        report.update(total=len(report["cases"]), passed=sum(row["score"]["passed"] for row in report["cases"]),
                      metrics=baseline.summarize(report["cases"]), openai_requests=provider.requests,
                      usage=aggregate_usage(provider.requests))
        report["failed"] = report["total"] - report["passed"]
        benchmark_requests = [r for r in provider.requests if r["phase"] != "preflight"]
        report["benchmark_usage"] = aggregate_usage(benchmark_requests)
        report["preflight_usage"] = aggregate_usage([r for r in provider.requests if r["phase"] == "preflight"])
        write_report(OUTPUT, report, settings.api_key)
    try:
        if not report.get("preflight", {}).get("passed"):
            try:
                report["preflight"] = model_preflight(provider)
            except (ProviderFatalError, ValueError) as error:
                report.update(status="aborted_preflight", error=redact(str(error), settings.api_key), preflight={"passed": False})
                print("Preflight Luna gagal; 55-case benchmark tidak dijalankan.", flush=True)
                return 2
            save()
            print("Preflight OK | requested model=gpt-6-luna | mode=generator_only", flush=True)
        for case in dataset["cases"][len(report["cases"]):]:
            print(f"[{case['id']}] {case['question']}", flush=True)
            start = len(provider.requests)
            with generation_provider(provider):
                trace = baseline.run_case(case, collection)
            trace["openai_requests"] = provider.requests[start:]
            score = baseline.score_case(case, trace["response"], trace, dataset["facts"], catalog)
            report["cases"].append({"id": case["id"], "category": case["category"], "question": case["question"],
                                    "score": score, "trace": trace,
                                    "suspected_failure_layers": baseline.suspected_layers(case, score, trace, dataset["facts"], locations)})
            save()
            print(f"  {'PASS' if score['passed'] else 'FAIL'} | {score['failed_checks']} | {trace['elapsed_seconds']}s", flush=True)
            if provider.fatal_error:
                report.update(status="aborted_api_error", error=provider.fatal_error)
                print(provider.fatal_error, flush=True)
                return 2
        report.update(status="complete", finished_at=now(), comparison=case_delta(qwen, report))
        save()
        print(f"Luna {report['passed']}/55 | Qwen16C {qwen['passed']}/55", flush=True)
        return 1 if report["failed"] else 0
    finally:
        report["integrity"] = integrity(collection, expected, before, frozen)
        report["integrity_unchanged"] = all(report["integrity"].values())
        if not report["integrity_unchanged"]:
            report["status"] = "integrity_failed"
        save()
        provider.close()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ProviderFatalError as error:
        print(str(error))  # Pesan lokal aman; tidak pernah raw exception SDK.
        raise SystemExit(2)
