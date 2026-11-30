"""Tahap 14B: bandingkan baseline dan hard set tanpa mengubah pipeline RAG.

Jalankan: python evaluate_hard_rag.py
Exit 1 berarti ada case gagal; exit 2 berarti evaluasi/data tidak konsisten.
Penilaian jawaban memakai rubric kata/frasa, bukan LLM sebagai juri.
"""
import argparse
import hashlib
import json
import re
from unittest.mock import patch
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import evaluate_rag as baseline
from query_rewriter import REWRITE_SYSTEM


ROOT = Path(__file__).resolve().parent
DIFFICULTIES = {
    "typo", "informal", "false_premise", "ambiguous_followup", "topic_switch",
    "multi_topic_hard", "plausible_not_found", "near_distractor",
}
DEFINITIONS = {
    **baseline.METRIC_DEFINITIONS,
    "expected_page_matching": "ALL fact/page clauses must match the actual merged context; pages within a clause are alternatives. Not a guarantee that the precise supporting sentence was retrieved.",
    "false_premise_correctness": "Explicit disagreement/correction cue AND all gold correction facts; execution must succeed. Lexical rubric, with answers retained for human review.",
    "topic_switch_correctness": "No rewriting, unchanged standalone question, new-topic query terms, expected source/page, routing (if specified), and answer all pass.",
    "answer_correctness": "Required term groups AND bound number/unit facts AND no explicit forbidden claims; additionally explicit correction for false premises. Lexical rubric, not a full semantic judge.",
    "failure_diagnosis": "Evidence-based suspected layer(s), not proven root causes; routing/rewriting failures can also cause downstream retrieval/answer failures.",
}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pipeline_hashes():
    return {path.name: sha256(path) for path in sorted(ROOT.glob("*.py"))
            if not path.name.startswith(("test_", "evaluate_", "."))}


def load_hard_cases(path):
    cases = baseline.load_cases(path)
    for case in cases:
        if case.get("difficulty") not in DIFFICULTIES:
            raise ValueError(f"Difficulty tidak valid: {case['id']}")
        pages = case.get("expected_pages", [])
        if not isinstance(pages, list) or any(
            not isinstance(clause, dict) or not isinstance(clause.get("source_file"), str)
            or not clause["source_file"].strip() or not isinstance(clause.get("pages"), list)
            or not clause["pages"] or any(type(page) is not int or page < 1 for page in clause["pages"])
            for clause in pages
        ):
            raise ValueError(f"Expected pages tidak valid: {case['id']}")
        if case["category"] in baseline.RETRIEVAL_CATEGORIES and not pages:
            raise ValueError(f"Expected pages wajib diisi: {case['id']}")
        expected_files = {source if isinstance(source, str) else source["source_file"]
                          for source in case.get("expected_sources", [])}
        if any(clause["source_file"] not in expected_files for clause in pages):
            raise ValueError(f"Expected page merujuk source di luar gold sources: {case['id']}")
        if case["difficulty"] == "false_premise":
            terms = case.get("expected_correction_terms")
            if not isinstance(terms, list) or not terms or any(
                not (isinstance(group, str) and baseline.normalize(group)
                     or isinstance(group, list) and group and all(isinstance(term, str) and baseline.normalize(term) for term in group))
                for group in terms
            ):
                raise ValueError(f"Gold correction facts wajib diisi: {case['id']}")
        if case["difficulty"] == "topic_switch" and (
            case["category"] != "conversation_followup" or case.get("expected_rewriting") is not False
        ):
            raise ValueError(f"Topic switch memerlukan history dan expected_rewriting=false: {case['id']}")
        patterns = case.get("forbidden_answer_patterns", [])
        if not isinstance(patterns, list) or any(not isinstance(pattern, str) or not pattern.strip() for pattern in patterns):
            raise ValueError(f"Forbidden answer patterns tidak valid: {case['id']}")
        for pattern in patterns:
            try:
                re.compile(pattern)
            except re.error as error:
                raise ValueError(f"Forbidden answer regex tidak valid: {case['id']}") from error
    return cases


def match_pages(clauses, retrieved):
    """AND antar fakta; OR antar halaman yang mengulang fakta (misalnya ringkasan)."""
    missing = [clause for clause in clauses if not any(
        baseline.source_matches(clause["source_file"], source) and source.get("page_number") in clause["pages"]
        for source in retrieved
    )]
    return {"passed": bool(clauses) and not missing, "missing": missing}


def false_premise_score(answer, correction_terms):
    # 'Tidak perlu ...' saja bukan penolakan terhadap premis. Terima penolakan
    # eksplisit di awal atau penanda koreksi; fakta benar tetap wajib hadir.
    text = (answer or "").strip().lstrip("*# ").casefold()
    rejection = bool(re.search(r"^(?:tidak|bukan)\s*[,!.:]|\b(?:bukan|keliru|salah|sebenarnya|melainkan|yang benar)\b", text))
    facts = baseline.match_terms(answer or "", correction_terms)
    affirmative = bool(re.search(r"^(?:ya|iya|benar|betul|tentu)\s*[,!.:]", text))
    # Jangan menerima 'bukan 12' sebagai bukti bahwa jawaban memberi fakta 12.
    # Group pertama dataset ini adalah nilai benar (angka atau ejaan angka).
    values = correction_terms[0] if isinstance(correction_terms[0], list) else [correction_terms[0]]
    clean = baseline.normalize(text)
    negated_value = any(re.search(r"\b(?:bukan|tidak|tak)\s+(?:hanya\s+)?" + re.escape(baseline.normalize(value)) + r"\b", clean) for value in values)
    return {"passed": rejection and facts["passed"] and not affirmative and not negated_value,
            "explicit_correction": rejection, "affirmative_opening": affirmative, "negated_correct_value": negated_value,
            "correct_facts": facts["passed"], "missing_facts": facts["missing"]}


def match_query_terms(text, groups):
    # Rp2 juta dan 2 juta sama nilainya; baseline evaluator 14A tetap utuh.
    def money(value):
        return re.sub(r"\brp\.?\s*(?=\d)", "", value, flags=re.I)
    return baseline.match_terms(money(text), [
        [money(term) for term in group] if isinstance(group, list) else money(group) for group in groups
    ])


def match_number_units(answer, groups):
    """Ikat angka pada satuannya: '3 bulan' tidak memenuhi '3 hari kerja'."""
    number_words = {"satu", "dua", "tiga", "lima", "sepuluh", "dua belas", "empat belas", "tiga puluh"}
    units = {"hari kerja", "hari kalender", "hari", "karakter", "jam", "menit"}
    missing = []
    for index, group in enumerate(groups):
        values = group if isinstance(group, list) else [group]
        if not all(re.fullmatch(r"\d+", value) or baseline.normalize(value) in number_words for value in values):
            continue
        unit = next((term for term in groups[index + 1:] if isinstance(term, str) and term in units), None)
        if unit and not any(baseline.term_matches(answer or "", f"{value} {unit}") for value in values):
            missing.append({"values": values, "unit": unit})
    return {"passed": not missing, "missing": missing}


def forbidden_claims(answer, patterns):
    text = baseline.normalize(answer or "")
    return [pattern for pattern in patterns if any(
        not re.search(r"\b(?:bukan|tidak benar bahwa|keliru bahwa)\s*$", text[max(0, match.start() - 30):match.start()])
        for match in re.finditer(pattern, text, re.I)
    )]


def run_pipeline(case, collection, debug=False):
    """Simpan keluaran rewrite mentah, termasuk yang ditolak validator pipeline.

    Observer memanggil fungsi generation ASLI tepat sekali dengan argumen sama,
    mengembalikan objek yang sama, dan tidak mengubah prompt maupun respons.
    """
    original = baseline.rag_chat.minta_generation
    trace = {"attempted": False, "raw_output": None, "error": None}
    def observe_generation(system, prompt):
        rewriting = system == REWRITE_SYSTEM
        if rewriting:
            trace["attempted"] = True
        try:
            result = original(system, prompt)
        except Exception as error:
            if rewriting:
                trace["error"] = f"{type(error).__name__}: {error}"
            raise
        if rewriting:
            trace["raw_output"] = result
        return result
    with patch.object(baseline.rag_chat, "minta_generation", observe_generation):
        observed = baseline.run_pipeline(case, collection, debug=debug)
    observed["rewrite_attempt"] = trace
    return observed


def diagnose(row):
    """Dugaan berurutan berdasarkan jejak eksekusi, bukan klaim akar masalah pasti."""
    if row["passed"]:
        return []
    checks, context = row["checks"], row.get("query_context") or {}
    layers = []
    def add(layer, reason):
        layers.append({"layer": layer, "reason": reason, "certainty": "suspected"})
    if row.get("error") and not context:
        add("rewriting" if row.get("history") else "generation",
            "Pipeline berhenti sebelum menghasilkan query mandiri; lihat error asli.")
        return layers  # Retrieval/generation jawaban belum dijalankan; bukan bukti keduanya bermasalah.
    if checks.get("rewriting") is False or checks.get("standalone_query_terms") is False or checks.get("topic_switch_query") is False:
        add("rewriting", "Flag rewriting atau query mandiri tidak sesuai maksud/topik gold.")
    if checks.get("routing") is False:
        add("routing", "Query type aktual tidak sesuai gold; strategi/sub-query dapat kehilangan maksud pertanyaan.")
    if checks.get("retrieval_sources") is False or checks.get("expected_pages") is False:
        add("retrieval", "Context aktual tidak mencakup seluruh sumber/halaman gold yang diperlukan.")
    upstream = any(item["layer"] in ("rewriting", "routing", "retrieval") for item in layers)
    if any(checks.get(name) is False for name in ("answer_terms", "answer_fact_units", "answer_no_forbidden_claim", "false_premise", "not_found")) or (row.get("error") and context):
        add("generation", "Jawaban/error tidak memenuhi rubric; " +
            ("kegagalan upstream mungkin memengaruhi jawaban." if upstream else
             "sumber/halaman gold tersedia, tetapi belum menjamin kalimat pendukung masuk chunk; periksa context tersimpan."))
    return layers


def score_hard_case(case, observed, active_sources):
    row = baseline.score_case(case, observed, active_sources)
    checks = row["checks"]
    if case["category"] in baseline.RETRIEVAL_CATEGORIES:
        bound = match_number_units(observed.get("answer"), case["expected_answer_terms"])
        checks["answer_fact_units"] = bound["passed"]
        row["missing_bound_facts"] = bound["missing"]
        forbidden = forbidden_claims(observed.get("answer"), case.get("forbidden_answer_patterns", []))
        checks["answer_no_forbidden_claim"] = not forbidden
        row["matched_forbidden_claims"] = forbidden
    if case["category"] == "conversation_followup":
        query = observed.get("query_context") or {}
        terms = match_query_terms(query.get("standalone_query", ""), case["expected_query_terms"])
        checks["standalone_query_terms"] = terms["passed"]
        row["missing_query_terms"] = terms["missing"]
    if case.get("expected_pages"):
        pages = match_pages(case["expected_pages"], observed["retrieved_sources"])
        checks["expected_pages"] = pages["passed"]
        row["missing_pages"] = pages["missing"]
    if case["difficulty"] == "false_premise":
        correction = false_premise_score(observed.get("answer"), case["expected_correction_terms"])
        checks["false_premise"] = correction["passed"] and checks["execution"]
        row["false_premise_details"] = correction
    if case["difficulty"] == "topic_switch":
        query = observed.get("query_context") or {}
        checks["topic_switch_query"] = (query.get("rewriting_used") is False
                                         and query.get("standalone_query", "").strip() == case["question"].strip())
    row["passed"] = all(checks.values())
    row["failed_checks"] = [key for key, value in checks.items() if not value]
    row["suspected_causes"] = diagnose(row)
    return row


def calculate_metrics(rows):
    metrics = baseline.calculate_metrics(rows)
    # FP correctness memperketat metrik jawaban tanpa mengubah evaluator 14A.
    metrics["answer_correctness"] = baseline.metric(
        all(row["checks"].get(name, True) for name in ("answer_terms", "answer_fact_units", "answer_no_forbidden_claim", "false_premise"))
        for row in rows if row["category"] in baseline.RETRIEVAL_CATEGORIES)
    metrics.update({
        "expected_page_matching": baseline.metric(row["checks"]["expected_pages"] for row in rows if row.get("expected_pages")),
        "false_premise_correctness": baseline.metric(row["checks"]["false_premise"] for row in rows if row.get("difficulty") == "false_premise"),
        "topic_switch_correctness": baseline.metric(row["passed"] for row in rows if row.get("difficulty") == "topic_switch"),
    })
    return metrics


def summarize(rows):
    return {"total": len(rows), "passed": sum(row["passed"] for row in rows),
            "failed": sum(not row["passed"] for row in rows),
            "categories": dict(Counter(row["category"] for row in rows)),
            "difficulties": dict(Counter(row["difficulty"] for row in rows if "difficulty" in row)),
            "metrics": calculate_metrics(rows), "cases": rows}


def build_report(baseline_rows, hard_rows):
    all_rows = baseline_rows + hard_rows
    return {"baseline": summarize(baseline_rows), "hard": summarize(hard_rows),
            "combined": {"total": len(all_rows), "passed": sum(row["passed"] for row in all_rows),
                         "failed": sum(not row["passed"] for row in all_rows)}}


def print_report(report):
    for name in ("baseline", "hard"):
        group = report[name]
        print(f"\n{name.upper()} SET: {group['passed']}/{group['total']} pass, {group['failed']} fail")
        for key, value in group["metrics"].items():
            score = f"{value['passed']}/{value['total']} ({value['percentage']}%)" if value["total"] else "N/A (0 eligible cases)"
            print(f"  {key}: {score}")
    print("\nCOMBINED:", report["combined"])
    # Baseline failures juga tetap terlihat, walaupun fokus tahap ini hard set.
    for group in ("baseline", "hard"):
        for row in report[group]["cases"]:
            if row["passed"]:
                continue
            print(f"\nFAILED {group}/{row['id']} | {row.get('difficulty')} | {row['category']}")
            for key in ("question", "history", "query_context", "rewrite_attempt", "routing", "expected_sources", "expected_pages",
                        "retrieved_sources", "expected_answer_terms", "expected_correction_terms", "failed_checks",
                        "missing_bound_facts", "matched_forbidden_claims",
                        "suspected_causes", "error", "answer"):
                print(f"{key}: {json.dumps(row.get(key), ensure_ascii=False)}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=ROOT / "evaluation_cases.json")
    parser.add_argument("--hard", type=Path, default=ROOT / "evaluation_hard_cases.json")
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation_hard_result.json")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)
    try:
        protected = {args.baseline.resolve(), args.hard.resolve(),
                     (ROOT / "evaluation_cases.json").resolve(), (ROOT / "evaluation_result.json").resolve()}
        if args.output.resolve() in protected or args.output.suffix.casefold() != ".json":
            raise ValueError("Output harus JSON baru, bukan dataset atau hasil baseline 14A.")
        cases_base, cases_hard = baseline.load_cases(args.baseline), load_hard_cases(args.hard)
        if len(cases_base) != 25 or len(cases_hard) < 25:
            raise ValueError("Tahap 14B memerlukan 25 baseline dan minimal 25 hard cases.")
        if {row["id"] for row in cases_base} & {row["id"] for row in cases_hard}:
            raise ValueError("ID baseline dan hard set tidak boleh bertabrakan.")
        frozen = {path.name: sha256(path) for path in [args.baseline, args.hard, ROOT / "evaluation_result.json"]}
        code_before = pipeline_hashes()
        collection = baseline.rag_chat.buka_collection()
        before, pdf_before = baseline.knowledge_snapshot(collection), baseline.document_hashes()
        if before["record_count"] != 42 or len(before["sources"]) != 6 or len(pdf_before) != 6:
            raise ValueError("Snapshot Tahap 14B harus tetap 42 record dan 6 PDF aktif.")
        timestamp = datetime.now(timezone.utc).isoformat()
        results = []
        for label, cases in (("baseline", cases_base), ("hard", cases_hard)):
            rows = []
            for index, case in enumerate(cases, 1):
                print(f"[{label} {index}/{len(cases)}] {case['id']} | {case.get('difficulty', case['category'])} | {case['question']}", flush=True)
                observed = run_pipeline(case, collection, debug=args.debug)
                # Ambil isi chunk berdasarkan ID hasil ASLI, bukan semantic query tambahan.
                ids = [source["id"] for source in observed["retrieved_sources"]]
                if ids:
                    data = collection.get(ids=ids, include=["documents"])
                    text_by_id = dict(zip(data["ids"], data["documents"]))
                    observed["retrieved_context"] = [{**source, "text": text_by_id.get(source["id"])} for source in observed["retrieved_sources"]]
                else:
                    observed["retrieved_context"] = []
                row = (score_hard_case(case, observed, before["sources"]) if label == "hard"
                       else baseline.score_case(case, observed, before["sources"]))
                rows.append(row)
                print(f"  {'PASS' if row['passed'] else 'FAIL'} | {row['elapsed_seconds']}s | {row['failed_checks']}", flush=True)
            results.append(rows)
        after, pdf_after = baseline.knowledge_snapshot(collection), baseline.document_hashes()
        frozen_after = {path.name: sha256(path) for path in [args.baseline, args.hard, ROOT / "evaluation_result.json"]}
        report = build_report(*results)
        report.update({"timestamp": timestamp, "finished_at": datetime.now(timezone.utc).isoformat(),
            "metric_definitions": DEFINITIONS,
            "evaluator_sha256": {path.name: sha256(path) for path in (ROOT / "evaluate_rag.py", ROOT / "evaluate_hard_rag.py")},
            "dataset_sha256_before": frozen, "dataset_sha256_after": frozen_after,
            "datasets_and_old_result_unchanged": frozen == frozen_after,
            "pipeline_sha256_before": code_before, "pipeline_sha256_after": pipeline_hashes(),
            "pipeline_unchanged": code_before == pipeline_hashes(),
            "knowledge_base_before": before, "knowledge_base_after": after, "knowledge_base_unchanged": before == after,
            "document_hashes_before": pdf_before, "document_hashes_after": pdf_after, "documents_unchanged": pdf_before == pdf_after,
            "configuration": {"embedding_model": baseline.rag_chat.MODEL_EMBEDDING,
                "generation_model": baseline.rag_chat.MODEL_JAWABAN, "top_k": baseline.rag_chat.TOP_K,
                "collection": baseline.COLLECTION_NAME, "chroma_path": str(baseline.CHROMA_FOLDER)},
            "grading_notes": ["Gold facts/pages verified against all six active PDFs before running.",
                "Expected chunks omitted: overlap and summary pages repeat facts.",
                "Page matching checks page availability, not sentence-level evidence; actual context is retained.",
                "Hard grading additionally binds numbers to units and checks explicit forbidden claims; currency prefixes are normalized for query terms.",
                "Grader QA corrected a currency false negative and three lexical false positives before this final run; baseline data/result and pipeline were unchanged.",
                "Lexical answer/correction rubrics can still miss valid paraphrases or semantic contradictions; inspect saved answers.",
                "Failure layers are suspected, not proven. No RAG changes or gold edits to make failures pass."],
        })
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print_report(report)
        print("Result:", args.output.resolve())
        if not all(report[key] for key in ("knowledge_base_unchanged", "documents_unchanged", "pipeline_unchanged", "datasets_and_old_result_unchanged")):
            print("PERINGATAN: snapshot berubah selama evaluasi.")
            return 2
        return 1 if report["combined"]["failed"] else 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Hard evaluation gagal: {type(error).__name__}: {error}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
