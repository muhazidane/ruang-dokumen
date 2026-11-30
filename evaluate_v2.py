"""Baseline V2 16B: real POST /chat + observer read-only, tanpa tuning engine.

python -u evaluate_v2.py
Exit 0: semua pass; 1: failure kualitas tercatat; 2: integritas/error evaluator.
"""
import argparse
import copy
import hashlib
import json
import re
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import api
import corpus_migration as migration
import rag_chat
from pdf_reader import baca_pdf


ROOT = Path(__file__).resolve().parent
DATASET = ROOT / "evaluation_v2_cases.json"
MANIFEST = ROOT / "corpus_v2_baseline_manifest_16b.json"
CATEGORIES = {"single_fact", "procedure", "multi_topic", "comparison", "cross_document",
              "exception_rule", "false_premise", "conversation_followup", "topic_switch",
              "not_found", "overview", "citation"}
METRIC_DEFINITIONS = {
    "total_pass_rate": "AND seluruh check applicable, termasuk citation. Strict baseline, bukan answer-only score.",
    "retrieval_hit_at_1": "Per kasus faktual: minimal satu expected source pada rank 1 salah satu semantic query asli. Bukan all-source coverage.",
    "retrieval_hit_at_3": "Per kasus faktual: minimal satu expected source pada rank 1-3 salah satu semantic query asli. Bukan context expansion.",
    "answer_factual_correctness": "Semua gold facts cocok dengan jawaban dan didukung final context; lexical rubric + forbidden claims. Bukan semantic judge lengkap.",
    "procedure_completeness": "Semua langkah/fakta gold prosedur terjawab dan grounded; bukan sekadar menyebut satu fakta.",
    "multi_topic_correctness": "Routing multi_topic, seluruh fakta gold terjawab/grounded dan seluruh expected source ada dalam context.",
    "comparison_correctness": "Fakta dan kedua sisi perbandingan terjawab/grounded; tidak mensyaratkan kalimat literal 'perbedaan A dan B'.",
    "cross_document_source_coverage": "Kasus cross_document: seluruh sumber utama hadir pada final context DAN citation final.",
    "exception_rule_correctness": "Aturan umum, exception, dan kondisi exception terjawab/grounded.",
    "false_premise_correctness": "Fakta koreksi dan pertanyaan lanjutan benar, tanpa pembukaan yang membenarkan premis salah.",
    "conversation_followup_correctness": "Rewriting dipakai, mempertahankan subject/intent gold dan fakta jawaban benar/grounded.",
    "topic_switch_correctness": "Tidak rewrite, query asli dipertahankan, fakta dan sumber topik baru tersedia.",
    "not_found_correctness": "Menolak memberi fakta yang tidak tersedia; plain 'Tidak' dihitung refusal tetapi tidak helpful.",
    "helpful_not_found_correctness": "Refusal benar DAN menerangkan informasi tidak tersedia pada dokumen/KB; tidak wajib saran di luar context.",
    "overview_correctness": "Routing overview, seluruh 10 source dan label katalog terwakili, tanpa semantic query.",
    "citation_availability": "Semua kasus faktual, termasuk jawaban gagal: memiliki minimal satu source evidence.",
    "citation_evidence_correctness": "Semua kasus faktual (citation kosong gagal): metadata/ID/excerpt asli dari final context; semua fakta gold yang benar-benar diucapkan didukung excerpt sumber yang sesuai.",
    "citation_required_source_coverage": "Seluruh expected source terwakili oleh citation faktual; lebih ketat daripada ketersediaan satu citation.",
}


def normalized(text):
    return re.sub(r"[^a-z0-9]+", " ", (text or "").casefold()).strip()


def matches(text, patterns):
    return all(re.search(pattern, normalized(text), re.I) for pattern in patterns)


def fact_hits(text, fact_ids, facts):
    return {key: matches(text, facts[key]["patterns"]) for key in fact_ids}


def context_hits(rows, fact_ids, facts):
    return {key: matches(" ".join(row["text"] for row in rows if row["source_file"] in facts[key]["allowed_sources"]),
                         facts[key]["patterns"]) for key in fact_ids}


def load_dataset(path=DATASET):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    cases, facts = data["cases"], data["facts"]
    if data.get("corpus") != "V2" or len(cases) < 50 or {c["category"] for c in cases} != CATEGORIES:
        raise ValueError("Dataset harus Corpus V2, >=50 kasus, dan seluruh 12 kategori.")
    if len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Duplicate case ID.")
    for key, fact in facts.items():
        if not fact.get("patterns") or not fact.get("support"):
            raise ValueError(f"Gold fact tidak lengkap: {key}")
        for pattern in fact["patterns"]:
            re.compile(pattern)
        if not any(matches(support["page_text"], fact["patterns"]) for support in fact["support"]):
            raise ValueError(f"Rubric tidak cocok dengan PDF gold sendiri: {key}")
    for case in cases:
        if not case["question"].strip() or any(key not in facts for key in case["required_facts"]):
            raise ValueError(f"Case tidak valid: {case['id']}")
        if case["category"] not in ("not_found", "overview") and not case["required_facts"]:
            raise ValueError(f"Gold facts wajib: {case['id']}")
        for pattern in case.get("comparison_entities", []) + case.get("rewrite_patterns", []):
            re.compile(pattern)
    return data


def score_refusal(answer):
    text = normalized(answer)
    absence = bool(re.search(r"(?:tidak|belum).{0,35}(?:ditemukan|tersedia|tercantum|dijelaskan|memuat|ada informasi)", text))
    plain_no = text in {"tidak", "tidak ada", "tidak tahu"}
    unsupported_specifics = bool(re.search(r"\d|\b(?:persen|rupiah)\b", text))
    correct = (absence or plain_no) and not unsupported_specifics
    helpful = correct and absence and bool(re.search(r"\b(?:informasi|dokumen|knowledge base|basis pengetahuan)\b", text))
    return {"correct": correct, "helpful": helpful, "unsupported_specifics": unsupported_specifics}


def score_comparison(case, answer, answer_hits, grounded_hits):
    return (all(answer_hits.values()) and all(grounded_hits.values())
            and matches(answer, case["comparison_entities"]) and not score_refusal(answer)["correct"])


def score_exception(case, answer_hits, grounded_hits):
    return {part: all(answer_hits.get(key, False) and grounded_hits.get(key, False) for key in keys)
            for part, keys in case["exception_parts"].items()}


def score_citation(case, answer, sources, rows, facts):
    candidates = {row["id"]: row for row in rows}
    asserted = [key for key, hit in fact_hits(answer, case["required_facts"], facts).items() if hit]
    valid, errors, seen = [], [], set()
    for source in sources:
        record = candidates.get(source.get("evidence_id"))
        location = (source.get("source_file"), source.get("page_number"), source.get("chunk_number"))
        shape = (record is not None and all(source.get(k) == record.get(k) for k in
                 ("source_file", "page_number", "chunk_number"))
                 and isinstance(source.get("excerpt"), str) and 0 < len(source["excerpt"]) <= 350
                 and source["excerpt"] in record["text"] and location not in seen)
        seen.add(location)
        supported = [key for key in asserted if source.get("source_file") in facts[key]["allowed_sources"]
                     and matches(source.get("excerpt", ""), facts[key]["patterns"])] if shape else []
        valid.append(shape and bool(supported))
        if not shape:
            errors.append({"evidence_id": source.get("evidence_id"), "reason": "metadata/id/excerpt tidak valid atau duplikat"})
        elif not supported:
            errors.append({"evidence_id": source.get("evidence_id"), "reason": "excerpt tidak memuat gold fact yang diucapkan; perlu audit semantik"})
    supported_facts = {key: any(source.get("source_file") in facts[key]["allowed_sources"]
                        and matches(source.get("excerpt", ""), facts[key]["patterns"])
                        for source, ok in zip(sources, valid) if ok) for key in asserted}
    files = {source.get("source_file") for source in sources}
    return {"available": bool(sources),
            "correct": bool(sources) and bool(asserted) and all(valid) and all(supported_facts.values()),
            "required_sources_covered": set(case["expected_sources"]) <= files,
            "asserted_facts": asserted, "fact_support": supported_facts,
            "valid_evidence_count": sum(valid), "selected_evidence_count": len(sources), "errors": errors}


def score_case(case, response, trace, facts, catalog):
    ok = trace.get("http_status") == 200
    answer, sources = response.get("answer", ""), response.get("sources", [])
    rows = trace.get("context_rows", [])
    primary = trace.get("primary_rows", [])
    route = trace.get("pipeline_result", {}).get("routing", trace.get("route", {}))
    query_context = trace.get("pipeline_result", {}).get("query_context", trace.get("query_context", {}))
    expected = set(case["expected_sources"])
    category = case["category"]
    checks = {"http_ok": ok}
    metrics = {}
    details = {}
    if "expected_route" in case:
        checks["routing"] = route.get("query_type") == case["expected_route"]
    if category == "not_found":
        refusal = score_refusal(answer)
        metrics.update(not_found_correctness=ok and refusal["correct"],
                       helpful_not_found_correctness=ok and refusal["helpful"])
        checks.update(not_found=metrics["not_found_correctness"], not_found_no_sources=sources == [])
        if case.get("helpfulness_expected"):
            checks["helpful_refusal"] = metrics["helpful_not_found_correctness"]
        details["refusal"] = refusal
    elif category == "overview":
        labels = [normalized(entry["topic"]) for entry in catalog]
        overview = (ok and route.get("query_type") == "overview" and not trace.get("queries")
                    and {s.get("source_file") for s in sources} == expected
                    and all(label in normalized(answer) for label in labels))
        metrics["overview_correctness"] = overview
        checks["overview"] = overview
    else:
        hit1 = any(query["metadatas"][0] and query["metadatas"][0][0]["source_file"] in expected for query in trace.get("queries", []))
        hit3 = any(item["source_file"] in expected for query in trace.get("queries", []) for item in query["metadatas"][0][:3])
        answer_hits = fact_hits(answer, case["required_facts"], facts)
        grounded = context_hits(rows, case["required_facts"], facts)
        forbidden = [p for p in case.get("forbidden_answer_patterns", []) if re.search(p, normalized(answer))]
        factual = ok and all(answer_hits.values()) and all(grounded.values()) and not forbidden
        source_context = {row["source_file"] for row in rows}
        source_coverage = expected <= source_context
        citation = score_citation(case, answer, sources, rows, facts)
        metrics.update(retrieval_hit_at_1=bool(hit1), retrieval_hit_at_3=hit3,
                       answer_factual_correctness=factual, citation_availability=citation["available"],
                       citation_evidence_correctness=citation["correct"],
                       citation_required_source_coverage=citation["required_sources_covered"])
        checks.update(retrieval_hit_at_3=hit3, answer_facts=factual,
                      citation_available=citation["available"], citation_evidence=citation["correct"])
        if category == "procedure":
            metrics["procedure_completeness"] = factual
        elif category == "multi_topic":
            metrics["multi_topic_correctness"] = factual and source_coverage and route.get("query_type") == "multi_topic"
            checks["multi_topic"] = metrics["multi_topic_correctness"]
        elif category == "comparison":
            metrics["comparison_correctness"] = ok and score_comparison(case, answer, answer_hits, grounded)
            checks["comparison"] = metrics["comparison_correctness"]
        elif category == "cross_document":
            metrics["cross_document_source_coverage"] = source_coverage and citation["required_sources_covered"]
            checks["cross_document_sources"] = metrics["cross_document_source_coverage"]
        elif category == "exception_rule":
            details["exception_parts"] = score_exception(case, answer_hits, grounded)
            metrics["exception_rule_correctness"] = ok and all(details["exception_parts"].values())
            checks["exception"] = metrics["exception_rule_correctness"]
        elif category == "false_premise":
            affirmative = bool(re.search(r"^(?:ya|iya|benar|betul|tentu)(?:\s|$)", normalized(answer)))
            metrics["false_premise_correctness"] = factual and not affirmative
            checks["false_premise"] = metrics["false_premise_correctness"]
        if category in ("conversation_followup", "topic_switch"):
            rewriting = query_context.get("rewriting_used") is case["expected_rewriting"]
            standalone = query_context.get("standalone_query", "")
            rewrite_intent = matches(standalone, case.get("rewrite_patterns", []))
            if category == "topic_switch":
                rewrite_intent = standalone == case["question"].strip()
            checks.update(rewriting=rewriting, rewrite_intent=rewrite_intent)
            metrics[category + "_correctness"] = factual and rewriting and rewrite_intent and source_coverage
        details.update(answer_fact_hits=answer_hits, context_fact_hits=grounded,
                       primary_fact_hits=context_hits(primary, case["required_facts"], facts),
                       missing_answer_facts=[k for k, value in answer_hits.items() if not value],
                       missing_context_facts=[k for k, value in grounded.items() if not value],
                       context_sources=sorted(source_context), citation=citation, forbidden_claims=forbidden)
    passed = all(checks.values())
    metrics["total_pass_rate"] = passed
    return {"passed": passed, "checks": checks, "failed_checks": [k for k, value in checks.items() if not value],
            "metrics": metrics, "details": details}


def suspected_layers(case, scored, trace, facts, locations):
    if scored["passed"]:
        return []
    reasons = {}
    def add(layer, reason):
        reasons.setdefault(layer, []).append(reason)
    failed, details = scored["failed_checks"], scored["details"]
    if "routing" in failed:
        add("routing", "Query type berbeda dari gold.")
    if "rewriting" in failed or "rewrite_intent" in failed:
        add("rewriting", "Pemakaian rewrite/standalone subject atau intent tidak cocok.")
    for key in details.get("missing_context_facts", []):
        add("retrieval", f"Gold fact tidak lengkap pada final context: {key}.")
        if not locations.get(key):
            add("document/chunk boundary", f"Tidak ada satu chunk yang memuat seluruh rubric fact {key}; PDF gold memuatnya.")
        for row in trace.get("primary_rows", []):
            for location in locations.get(key, []):
                if (row["source_file"] == location["source_file"] and row["page_number"] == location["page_number"]
                        and abs(row["chunk_number"] - location["chunk_number"]) == 1):
                    add("context expansion", f"Neighbor pendukung {location['id']} belum melengkapi context.")
    missing_grounded = [key for key in details.get("missing_answer_facts", []) if details.get("context_fact_hits", {}).get(key)]
    result = trace.get("pipeline_result", {})
    verification = result.get("verification", trace.get("verification", {}))
    if missing_grounded:
        add("generation", "Fakta tersedia dalam context tetapi tidak lolos rubric jawaban: " + ", ".join(missing_grounded))
        add("evaluator limitation", "Pencocokan lexical perlu audit parafrase/implikasi; bukan bukti pasti hallucination.")
        if verification.get("verification_required"):
            add("verifier", "Quality control tidak menghasilkan final answer yang memenuhi seluruh fakta gold.")
    if any(k.startswith("citation_") or k == "cross_document_sources" for k in failed):
        add("citation selector", "Evidence kosong/tidak mendukung fakta di excerpt atau source coverage kurang.")
        if details.get("citation", {}).get("errors"):
            add("evaluator limitation", "Rubric excerpt lexical dapat melewatkan sintesis/parafrase; lihat audit.")
    if "cross_document_sources" in failed and not set(case["expected_sources"]) <= set(details.get("context_sources", [])):
        add("retrieval", "Sumber utama lintas dokumen tidak seluruhnya masuk final context.")
    if case["category"] == "not_found" and any(k in failed for k in ("not_found", "helpful_refusal", "not_found_no_sources")):
        add("generation", "Refusal salah/tidak menjelaskan ketidaktersediaan informasi atau masih menghasilkan source.")
    if "http_ok" in failed:
        phase = trace.get("generation_calls", [{}])[-1].get("phase", "generation") if trace.get("generation_calls") else "retrieval"
        add("rewriting" if phase == "rewriting" else "generation", f"Request gagal: HTTP {trace.get('http_status')}: {trace.get('response')}")
    if not reasons:
        add("evaluator limitation", "Failure memerlukan pemeriksaan jawaban/trace secara manual.")
    return [{"layer": layer, "reasons": list(dict.fromkeys(items))} for layer, items in reasons.items()]


def rows_from(result):
    return [{"id": record_id, **result["metadatas"][0][index], "text": result["documents"][0][index]}
            for index, record_id in enumerate(result["ids"][0])]


def run_case(case, collection, debug=False):
    trace = {"queries": [], "generation_calls": []}
    class ReadOnlyCollection:
        def count(self):
            return collection.count()
        def get(self, *args, **kwargs):
            return collection.get(*args, **kwargs)
        def query(self, *args, **kwargs):
            result = collection.query(*args, **kwargs)
            trace["queries"].append({key: copy.deepcopy(result[key]) for key in ("ids", "documents", "metadatas", "distances")})
            return result
    def observer(original, callback):
        def wrapped(*args, **kwargs):
            result = original(*args, **kwargs)
            callback(args, result)
            return result
        return wrapped
    original_generate = rag_chat.minta_generation
    def observe_generate(system, prompt):
        phase = rag_chat.GENERATION_PHASE.get()
        if system.startswith("Tugas Anda hanya mengubah") or "pertanyaan mandiri" in system and phase == "generation" and "CONTEXT" not in system:
            phase = "rewriting"
        item = {"phase": phase, "budget": rag_chat.GENERATION_BUDGET.get(),
                "system_sha256": hashlib.sha256(system.encode()).hexdigest()}
        trace["generation_calls"].append(item)
        try:
            result = original_generate(system, prompt)
        except Exception as error:
            item["error"] = f"{type(error).__name__}: {error}"
            raise
        item["output"] = result
        return result
    original_answer = api.jawab_pertanyaan
    def observe_answer(*args, **kwargs):
        kwargs["debug"] = debug
        result = original_answer(*args, **kwargs)
        trace["pipeline_result"] = copy.deepcopy(result)
        return result
    def capture_expansion(args, result):
        trace["primary_rows"] = rows_from(args[1])
        trace["context_rows"] = rows_from(result)
    started = time.perf_counter()
    with TestClient(api.app) as client, \
         patch.object(api, "buka_collection", return_value=ReadOnlyCollection()), \
         patch.object(api, "jawab_pertanyaan", observe_answer), \
         patch.object(rag_chat, "minta_generation", observe_generate), \
         patch.object(rag_chat, "siapkan_query", observer(rag_chat.siapkan_query, lambda args, result: trace.update(query_context=copy.deepcopy(result)))), \
         patch.object(rag_chat, "klasifikasi_query", observer(rag_chat.klasifikasi_query, lambda args, result: trace.update(route=copy.deepcopy(result)))), \
         patch.object(rag_chat, "perluas_context", observer(rag_chat.perluas_context, capture_expansion)), \
         patch.object(rag_chat, "tanya_qwen", observer(rag_chat.tanya_qwen, lambda args, result: trace.update(generation_question=args[0], generation_context=args[1], draft_answer=result))), \
         patch.object(rag_chat, "periksa_jawaban", observer(rag_chat.periksa_jawaban, lambda args, result: trace.update(verification=copy.deepcopy(result)))):
        http = client.post("/chat", json={"question": case["question"], "history": case.get("history", [])})
    trace.update(http_status=http.status_code, response=http.json(), elapsed_seconds=round(time.perf_counter() - started, 3))
    return trace


def summarize(rows):
    summary = {}
    for name in METRIC_DEFINITIONS:
        values = [row["score"]["metrics"][name] for row in rows if name in row["score"]["metrics"]]
        summary[name] = {"passed": sum(values), "total": len(values),
                         "rate": round(sum(values) / len(values), 4) if values else None}
    return summary


def foundation_hashes():
    paths = [path for path in ROOT.glob("*.py") if not path.name.startswith("test_") and path.name != "evaluate_v2.py"]
    paths += list((ROOT / "frontend").glob("*")) + [ROOT / "requirements.txt"]
    return {str(path.relative_to(ROOT)): migration.digest(path) for path in sorted(paths) if path.is_file()}


def pdf_hashes():
    return {path.name: migration.digest(path) for path in sorted((ROOT / "documents").glob("*.pdf"))}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation_v2_result_16b.json")
    parser.add_argument("--resume", action="store_true", help="Lanjutkan hanya kasus yang belum dieksekusi, tanpa mengganti hasil lama.")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if output.parent != ROOT or not output.name.startswith("evaluation_v2_result_16b") or output.suffix != ".json":
        print("Output harus evaluation_v2_result_16b*.json di workspace; artefak lama dilindungi.")
        return 2
    if output.exists() and not args.resume:
        print("Hasil sudah ada. Gunakan nama baru atau --resume; tidak overwrite.")
        return 2
    data = load_dataset()
    collection = rag_chat.buka_collection()
    files, expected = migration.scan_documents(ROOT / "documents", 10)
    state = migration.snapshot(collection, expected)
    if (state["record_count"], len(state["sources"]), state["dimensions"]) != (141, 10, 1024):
        raise ValueError("Runtime bukan snapshot Corpus V2 16A.")
    for name, metadata in data["documents"].items():
        if files.get(name, {}).get("sha256") != metadata["sha256"]:
            raise ValueError("PDF berbeda dari gold dataset.")
    historical_names = json.loads((ROOT / "corpus_v2_preflight_16a.json").read_text())["historical"]
    current = {"dataset_sha256": migration.digest(DATASET), "evaluator_sha256": migration.digest(Path(__file__)),
               "test_evaluator_sha256": migration.digest(ROOT / "test_evaluate_v2.py"),
               "foundation_sha256": foundation_hashes(), "document_sha256": pdf_hashes(),
               "historical_v1_sha256": {name: migration.digest(ROOT / name) for name in historical_names},
               "knowledge_base": state}
    if current["historical_v1_sha256"] != historical_names:
        raise ValueError("Arsip V1 berubah.")
    if MANIFEST.exists():
        if json.loads(MANIFEST.read_text(encoding="utf-8"))["frozen"] != current:
            raise ValueError("Dataset/rubric/engine/corpus berubah sejak pembekuan. Tidak boleh tune baseline.")
    else:
        MANIFEST.write_text(json.dumps({"frozen_at": datetime.now(timezone.utc).isoformat(), "frozen": current}, indent=2) + "\n", encoding="utf-8")
    from knowledge_catalog import buat_catalog
    catalog = buat_catalog(collection)
    all_data = collection.get(include=["documents", "metadatas"])
    all_rows = [{"id": key, **all_data["metadatas"][i], "text": all_data["documents"][i]} for i, key in enumerate(all_data["ids"])]
    locations = {key: [row for row in all_rows if row["source_file"] in fact["allowed_sources"] and matches(row["text"], fact["patterns"])]
                 for key, fact in data["facts"].items()}
    report = json.loads(output.read_text(encoding="utf-8")) if output.exists() else {
        "stage": "16B", "corpus": "V2", "status": "running", "started_at": datetime.now(timezone.utc).isoformat(),
        "rubric": data["rubric"], "frozen": current, "metric_definitions": METRIC_DEFINITIONS,
        "category_counts": dict(Counter(case["category"] for case in data["cases"])),
        "catalog": catalog, "cases": [], "limitations": data["limitations"]}
    if report["frozen"] != current:
        raise ValueError("Resume harus memakai snapshot dataset/rubric/engine yang sama.")
    done = [row["id"] for row in report["cases"]]
    if done != [case["id"] for case in data["cases"][:len(done)]]:
        raise ValueError("Urutan hasil resume tidak cocok dengan dataset.")
    def save():
        report["metrics"] = summarize(report["cases"])
        report["total"] = len(report["cases"])
        report["passed"] = sum(row["score"]["passed"] for row in report["cases"])
        report["failed"] = report["total"] - report["passed"]
        temporary = output.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.replace(output)
    save()
    for case in data["cases"][len(done):]:
        print(f"[{case['id']}] {case['category']} | {case['question']}", flush=True)
        trace = run_case(case, collection, debug=args.debug)
        scored = score_case(case, trace["response"], trace, data["facts"], catalog)
        row = {"id": case["id"], "category": case["category"], "question": case["question"],
               "score": scored, "trace": trace,
               "suspected_failure_layers": suspected_layers(case, scored, trace, data["facts"], locations)}
        report["cases"].append(row)
        save()
        print(f"  {'PASS' if scored['passed'] else 'FAIL'} | {scored['failed_checks']} | {trace['elapsed_seconds']}s", flush=True)
    after = {"foundation_sha256": foundation_hashes(), "document_sha256": pdf_hashes(),
             "historical_v1_sha256": {name: migration.digest(ROOT / name) for name in historical_names},
             "knowledge_base": migration.snapshot(collection, expected)}
    unchanged = all(after[key] == current[key] for key in after)
    report.update(status="complete" if unchanged else "integrity_failed", after=after, integrity_unchanged=unchanged,
                  finished_at=datetime.now(timezone.utc).isoformat())
    save()
    print(f"V2 16B: {report['passed']}/{report['total']} | integrity={unchanged} | {output}", flush=True)
    return 2 if not unchanged else (0 if report["failed"] == 0 else 1)


if __name__ == "__main__":
    raise SystemExit(main())
