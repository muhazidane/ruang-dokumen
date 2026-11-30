"""AFTER 16C: dataset dan semua fungsi evaluasi/scoring 16B dipakai ASLI.

Adapter diperlukan karena CLI 16B sengaja mengunci 141 record dan hash engine.
python -u evaluate_16c.py
"""
import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import evaluate_v2 as baseline
import corpus_migration as migration
import corpus_smart_index_16c as index
from knowledge_catalog import buat_catalog


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "evaluation_v2_result_16c.json"
MANIFEST = ROOT / "corpus_smart_evaluation_manifest_16c.json"


def compare(before, after):
    old = {row["id"]: row["score"]["passed"] for row in before["cases"]}
    new = {row["id"]: row["score"]["passed"] for row in after["cases"]}
    if len(old) != len(before["cases"]) or len(new) != len(after["cases"]) or set(old) != set(new):
        raise ValueError("Perbandingan harus memakai seluruh ID kasus yang sama, tanpa duplikasi.")
    return {"fixed_cases": [key for key in old if not old[key] and new[key]],
            "regressions": [key for key in old if old[key] and not new[key]],
            "still_failed": [key for key in old if not old[key] and not new[key]],
            "metrics": {key: {"before": before["metrics"][key], "after": after["metrics"][key]}
                        for key in before["metrics"]}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if output.parent != ROOT or not output.name.startswith("evaluation_v2_result_16c") or output.suffix != ".json":
        print("Output hanya evaluation_v2_result_16c*.json; BEFORE/V1 dilindungi.")
        return 2
    if output.exists() and not args.resume:
        print("Output AFTER sudah ada; tidak overwrite.")
        return 2
    preflight = json.loads(index.PREFLIGHT.read_text(encoding="utf-8"))
    inspection = json.loads(index.INSPECTION.read_text(encoding="utf-8"))
    rebuilt = json.loads(index.REPORT.read_text(encoding="utf-8"))
    before = json.loads((ROOT / "evaluation_v2_result_16b.json").read_text(encoding="utf-8"))
    if index.protected_hashes(preflight) != preflight["protected"] or migration.pipeline_hashes() != inspection["pipeline_after"]:
        raise ValueError("Baseline/rubric atau engine inspeksi berubah; evaluation dibatalkan.")
    if not rebuilt.get("fresh_chunks_exact") or rebuilt["status"] != "complete":
        raise ValueError("Smart index belum aktif/terverifikasi.")
    data = baseline.load_dataset()  # file yang sama, bukan copy/varian dataset
    if migration.digest(baseline.DATASET) != before["frozen"]["dataset_sha256"] or migration.digest(Path(baseline.__file__)) != before["frozen"]["evaluator_sha256"]:
        raise ValueError("Dataset/scoring 16B berubah.")
    collection = baseline.rag_chat.buka_collection()
    files, expected = migration.scan_documents(ROOT / "documents", 10)
    state = migration.snapshot(collection, expected)
    if state["record_count"] != inspection["new"]["total_chunks"] or state["dimensions"] != 1024:
        raise ValueError("Runtime bukan smart index inspeksi.")
    if baseline.pdf_hashes() != preflight["pdf_hashes"]:
        raise ValueError("PDF berubah.")
    frozen = {"dataset_sha256": migration.digest(baseline.DATASET), "scorer_sha256": migration.digest(Path(baseline.__file__)),
              "adapter_sha256": migration.digest(Path(__file__)), "foundation_sha256": baseline.foundation_hashes(),
              "document_sha256": baseline.pdf_hashes(), "protected_sha256": index.protected_hashes(preflight),
              "knowledge_base": state, "inspection_sha256": migration.digest(index.INSPECTION)}
    if MANIFEST.exists():
        if json.loads(MANIFEST.read_text(encoding="utf-8")) != frozen:
            raise ValueError("Inputs berubah setelah pembekuan AFTER; jangan tuning kedua.")
    else:
        index.dump(MANIFEST, frozen, exclusive=True)
    catalog = buat_catalog(collection)
    all_data = collection.get(include=["documents", "metadatas"])
    all_rows = [{"id": key, **all_data["metadatas"][i], "text": all_data["documents"][i]} for i, key in enumerate(all_data["ids"])]
    locations = {key: [row for row in all_rows if row["source_file"] in fact["allowed_sources"] and baseline.matches(row["text"], fact["patterns"])]
                 for key, fact in data["facts"].items()}
    report = json.loads(output.read_text(encoding="utf-8")) if output.exists() else {
        "stage": "16C", "status": "running", "started_at": datetime.now(timezone.utc).isoformat(),
        "frozen": frozen, "rubric": data["rubric"], "metric_definitions": baseline.METRIC_DEFINITIONS,
        "category_counts": dict(Counter(case["category"] for case in data["cases"])),
        "catalog": catalog, "cases": [], "limitations": data["limitations"]}
    if report["frozen"] != frozen:
        raise ValueError("Resume tidak cocok dengan frozen inputs.")
    if [row["id"] for row in report["cases"]] != [case["id"] for case in data["cases"][:len(report["cases"])]]:
        raise ValueError("Case resume berbeda/duplikat.")
    def save():
        report.update(total=len(report["cases"]), passed=sum(row["score"]["passed"] for row in report["cases"]),
                      metrics=baseline.summarize(report["cases"]))
        report["failed"] = report["total"] - report["passed"]
        temporary = output.with_suffix(".json.tmp")
        index.dump(temporary, report)
        temporary.replace(output)
    save()
    for case in data["cases"][len(report["cases"]):]:
        print(f"[{case['id']}] {case['question']}", flush=True)
        trace = baseline.run_case(case, collection)
        score = baseline.score_case(case, trace["response"], trace, data["facts"], catalog)
        report["cases"].append({"id": case["id"], "category": case["category"], "question": case["question"],
                                "score": score, "trace": trace,
                                "suspected_failure_layers": baseline.suspected_layers(case, score, trace, data["facts"], locations)})
        save()
        print(f"  {'PASS' if score['passed'] else 'FAIL'} | {score['failed_checks']} | {trace['elapsed_seconds']}s", flush=True)
    unchanged = (migration.snapshot(collection, expected) == state and baseline.foundation_hashes() == frozen["foundation_sha256"]
                 and baseline.pdf_hashes() == frozen["document_sha256"] and index.protected_hashes(preflight) == preflight["protected"])
    report.update(status="complete" if unchanged else "integrity_failed", integrity_unchanged=unchanged,
                  finished_at=datetime.now(timezone.utc).isoformat(), comparison=compare(before, report))
    save()
    print(f"AFTER 16C: {report['passed']}/{report['total']} | BEFORE {before['passed']}/{before['total']} | integrity={unchanged}", flush=True)
    return 2 if not unchanged else (1 if report["failed"] else 0)


if __name__ == "__main__":
    raise SystemExit(main())
