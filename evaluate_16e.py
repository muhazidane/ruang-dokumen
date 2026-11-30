"""Satu benchmark FULL_LUNA; dataset/scorer/pipeline existing dipakai asli.

python -u evaluate_16e.py --live
--resume hanya kasus yang belum tersimpan, dengan seluruh input tetap beku.
"""
import argparse
import json
from collections import Counter
from importlib.metadata import version
from pathlib import Path

import corpus_migration as migration
import evaluate_16d as previous
import evaluate_v2 as baseline
from knowledge_catalog import buat_catalog
from llm_provider import (ALLOWED_MODEL, FULL_LUNA, OpenAIProvider, OpenAISettings,
                          ProviderFatalError, aggregate_usage, generation_provider, redact)


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "evaluation_v2_result_16e_full_luna.json"
PREFLIGHT = ROOT / "corpus_full_luna_preflight_16e.json"
MANIFEST = ROOT / "corpus_full_luna_evaluation_manifest_16e.json"
COMPONENTS = {"preflight": "preflight", "rewriter": "rewriter", "rewriter_retry": "rewriter_retry",
              "generator_draft": "generation", "generator_revision": "revision",
              "verifier": "verifier", "evidence_selector": "evidence"}


def component_usage(requests):
    return {name: aggregate_usage([row for row in requests if row["phase"] == phase])
            for name, phase in COMPONENTS.items()}


def model_preflight(provider):
    result = previous.model_preflight(provider)  # tepat satu request kecil
    row = result["request"]
    if row.get("response_model") != ALLOWED_MODEL or row.get("input_tokens") is None or row.get("output_tokens") is None:
        raise ProviderFatalError("Preflight membutuhkan returned model tepat gpt-6-luna dan usage; STOP.")
    return result


def integrity(collection, expected, before, frozen):
    return {**previous.integrity(collection, expected, before, frozen),
            "historical_reports": {name: migration.digest(ROOT / name) for name in before["historical_reports"]} == before["historical_reports"],
            "env_file_unchanged": migration.digest(ROOT / ".env") == before["local_env_digest"]}


def comparisons(report):
    sources = {"full_qwen_16c": "evaluation_v2_result_16c.json", "generator_only_16d": "evaluation_v2_result_16d_luna.json"}
    return {name: previous.case_delta(json.loads((ROOT / filename).read_text(encoding="utf-8")), report)
            for name, filename in sources.items()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    if not args.live:
        print("Tidak ada live API call. Gunakan --live untuk benchmark 16E.")
        return 2
    if OUTPUT.exists() and not args.resume:
        print("Hasil 16E sudah ada; tidak overwrite/mengulang benchmark.")
        return 2
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)  # hanya membaca, tidak mengubah .env
    settings = OpenAISettings.from_environment()
    before = json.loads(PREFLIGHT.read_text(encoding="utf-8"))
    if not previous.pipeline_compatible(before) or previous.protected_hashes(before) != before["protected"]:
        raise ValueError("Pipeline/baseline di luar adapter berubah; STOP.")
    if ({name: migration.digest(ROOT / name) for name in before["historical_reports"]} != before["historical_reports"]
            or migration.digest(ROOT / ".env") != before["local_env_digest"]):
        raise ValueError("Laporan historis atau .env berubah; STOP.")
    dataset = baseline.load_dataset()
    if migration.digest(baseline.DATASET) != before["dataset_sha256"] or migration.digest(Path(baseline.__file__)) != before["scorer_sha256"]:
        raise ValueError("Dataset/scorer berubah; STOP.")
    collection = baseline.rag_chat.buka_collection()
    _, expected = migration.scan_documents(ROOT / "documents", 10)
    if migration.snapshot(collection, expected) != before["before"] or baseline.pdf_hashes() != before["pdf_hashes"]:
        raise ValueError("Index/PDF berubah; tidak boleh re-index.")
    frozen = {"foundation_sha256": baseline.foundation_hashes(), "dataset_sha256": before["dataset_sha256"],
              "scorer_sha256": before["scorer_sha256"], "knowledge_base": before["before"],
              "provider": "openai", "mode": FULL_LUNA, "requested_model": ALLOWED_MODEL,
              "components": {name: ALLOWED_MODEL for name in COMPONENTS},
              "embedding_model": "qwen3-embedding:0.6b", "temperature": 0, "reasoning_effort": "none",
              "budgets": {"rewriter": 256, "rewriter_retry": 256, "generator": [256, 384, 512], "verifier": 192, "evidence": 256},
              "json_object_components": ["verifier", "evidence"], "store": False,
              "sdk_version": version("openai"), "api": "Responses", "protected_sha256": previous.protected_hashes(before),
              "pdf_hashes": baseline.pdf_hashes(), "local_env_digest": before["local_env_digest"]}
    if MANIFEST.exists():
        if json.loads(MANIFEST.read_text(encoding="utf-8")) != frozen:
            raise ValueError("Frozen input/config berubah; dilarang tuning/resume dengan config lain.")
    else:
        with MANIFEST.open("x", encoding="utf-8") as stream:
            json.dump(frozen, stream, ensure_ascii=False, indent=2)
    report = json.loads(OUTPUT.read_text(encoding="utf-8")) if OUTPUT.exists() else {
        "stage": "16E", "mode": FULL_LUNA, "status": "running", "started_at": previous.now(),
        "frozen": frozen, "rubric": dataset["rubric"], "metric_definitions": baseline.METRIC_DEFINITIONS,
        "category_counts": dict(Counter(case["category"] for case in dataset["cases"])),
        "catalog": buat_catalog(collection), "cases": [], "openai_requests": [], "limitations": dataset["limitations"]}
    if report["frozen"] != frozen:
        raise ValueError("Resume memakai input/config berbeda.")
    if report["status"] in ("complete", "aborted_preflight", "integrity_failed"):
        print(f"Status {report['status']}; tidak melakukan live call atau mengulang hasil.")
        return 1 if report["status"] == "complete" and report.get("failed") else 2
    if [row["id"] for row in report["cases"]] != [case["id"] for case in dataset["cases"][:len(report["cases"])]]:
        raise ValueError("Prefix kasus resume berbeda/duplikat.")
    data = collection.get(include=["documents", "metadatas"])
    rows = [{"id": key, **data["metadatas"][i], "text": data["documents"][i]} for i, key in enumerate(data["ids"])]
    locations = {key: [row for row in rows if row["source_file"] in fact["allowed_sources"] and baseline.matches(row["text"], fact["patterns"])]
                 for key, fact in dataset["facts"].items()}
    provider = OpenAIProvider(settings, mode=FULL_LUNA)
    provider.requests.extend(report["openai_requests"])
    def save():
        report.update(total=len(report["cases"]), passed=sum(row["score"]["passed"] for row in report["cases"]),
                      metrics=baseline.summarize(report["cases"]), openai_requests=provider.requests,
                      usage=aggregate_usage(provider.requests), usage_by_component=component_usage(provider.requests))
        report["failed"] = report["total"] - report["passed"]
        previous.write_report(OUTPUT, report, settings.api_key)
    try:
        if not report.get("preflight", {}).get("passed"):
            try:
                report["preflight"] = model_preflight(provider)
            except ValueError as error:
                report.update(status="aborted_preflight", preflight={"passed": False}, error=redact(str(error), settings.api_key))
                print("Preflight gagal; STOP tanpa benchmark/fallback.", flush=True)
                return 2
            save()
            print("Preflight OK | model=gpt-6-luna | mode=FULL_LUNA", flush=True)
        report["status"] = "running"
        for case in dataset["cases"][len(report["cases"]):]:
            print(f"[{case['id']}] {case['question']}", flush=True)
            start = len(provider.requests)
            with generation_provider(provider):
                trace = baseline.run_case(case, collection)
            calls = provider.requests[start:]
            for call in calls:
                call["case_id"] = case["id"]
            trace["openai_requests"] = calls
            if provider.fatal_error:
                # Jangan menghitung kegagalan infrastruktur sebagai skor model.
                # Kasus ini belum tersimpan; resume hanya prefix missing ini.
                report.update(status="incomplete_api_error", error=provider.fatal_error,
                              incomplete_case={"id": case["id"], "trace": trace})
                print(provider.fatal_error, flush=True)
                return 2
            if trace["generation_calls"]:
                raise ValueError("FULL_LUNA masih memanggil generator Ollama; STOP.")
            trace["generation_calls"] = [
                {**row, "phase": "rewriting" if row["phase"].startswith("rewriter") else row["phase"],
                 "budget": row["max_output_tokens"]} for row in calls]
            score = baseline.score_case(case, trace["response"], trace, dataset["facts"], report["catalog"])
            report["cases"].append({"id": case["id"], "category": case["category"], "question": case["question"],
                                    "score": score, "trace": trace,
                                    "suspected_failure_layers": baseline.suspected_layers(case, score, trace, dataset["facts"], locations)})
            report.pop("incomplete_case", None)
            report.pop("error", None)
            save()
            print(f"  {'PASS' if score['passed'] else 'FAIL'} | {score['failed_checks']} | {trace['elapsed_seconds']}s", flush=True)
        report.update(status="complete", finished_at=previous.now(), comparisons=comparisons(report))
        save()
        print(f"FULL_LUNA {report['passed']}/55 | 16D 39/55 | 16C 33/55", flush=True)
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
        print(str(error))
        raise SystemExit(2)
