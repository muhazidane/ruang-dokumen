"""Read-only evidence capture for 16F-A. No queries, embeddings, or model calls."""
import json
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import corpus_migration as migration
import evaluate_v2 as scorer
from pdf_reader import baca_pdf
from retriever import buka_collection

FOCUS = "PR05 MT02 MT03 CP02 XD01 XD03 XD04 EX02 EX03 EX04 EX05 FP01 FP02 TS04".split()
OUT = ROOT / "diagnostics" / "retrieval_evidence_16f_a.json"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def capture():
    protected = [path for path in ROOT.iterdir() if path.is_file() and path.suffix in (".py", ".json", ".md", ".txt")]
    protected += list((ROOT / "frontend").glob("*")) + [ROOT / ".env"]
    protected = [path for path in protected if path.is_file() and path.name != "RETRIEVAL_EVIDENCE_DIAGNOSTIC_16F_A.md"]
    hashes = {str(path.relative_to(ROOT)): digest(path) for path in protected}
    official = json.loads((ROOT / "evaluation_v2_result_16e_full_luna.json").read_text(encoding="utf-8"))
    previous = json.loads((ROOT / "evaluation_v2_result_16d_luna.json").read_text(encoding="utf-8"))
    dataset = json.loads(scorer.DATASET.read_text(encoding="utf-8"))
    frozen = official["frozen"]
    assert official["status"] == "complete" and official["total"] == 55 and official["passed"] == 38
    assert scorer.foundation_hashes() == frozen["foundation_sha256"]
    assert digest(scorer.DATASET) == frozen["dataset_sha256"]
    assert digest(Path(scorer.__file__)) == frozen["scorer_sha256"]
    assert scorer.pdf_hashes() == frozen["pdf_hashes"]
    pages = {path.name: baca_pdf(path) for path in sorted((ROOT / "documents").glob("*.pdf"))}
    collection = buka_collection()
    snapshot = migration.snapshot(collection)
    assert {k: v for k, v in snapshot.items() if k != "exact_fresh_chunks_match"} == {k: v for k, v in frozen["knowledge_base"].items() if k != "exact_fresh_chunks_match"}
    indexed = collection.get(include=["documents", "metadatas"])
    records = {key: {"id": key, **indexed["metadatas"][i], "text": indexed["documents"][i]}
               for i, key in enumerate(indexed["ids"])}
    assert all(scorer.normalized(row["text"]) in scorer.normalized(pages[row["source_file"]][row["page_number"]-1]) for row in records.values())
    cases = {row["id"]: row for row in dataset["cases"]}
    facts_used = list(dict.fromkeys(key for row in dataset["cases"] if row["id"] in FOCUS + ["PR01", "PR04", "MT01"] for key in row["required_facts"]))
    facts = {}
    for key in facts_used:
        fact = dataset["facts"][key]
        quotes = [scorer.normalized(item["excerpt"]) for item in fact["support"]]
        exact = [row["id"] for row in records.values() if any(quote in scorer.normalized(row["text"]) for quote in quotes)]
        pdf_locations = [{"source_file": name, "page_number": i+1} for name, texts in pages.items()
                         for i, text in enumerate(texts) if any(quote in scorer.normalized(text) for quote in quotes)]
        facts[key] = {**fact, "live_pdf_exact_quote_locations": pdf_locations,
                      "live_chunks_exact_quote": exact,
                      "live_chunks_frozen_regex_allowed_source": [row["id"] for row in records.values() if row["source_file"] in fact["allowed_sources"] and scorer.matches(row["text"], fact["patterns"])],
                      "live_chunks_frozen_regex_any_source": [row["id"] for row in records.values() if scorer.matches(row["text"], fact["patterns"])]}
        assert pdf_locations, f"Gold quote missing from PDFs: {key}"
    results = []
    old = {row["id"]: row for row in previous["cases"]}
    for row in official["cases"]:
        if row["score"]["passed"]:
            continue
        trace = row["trace"]
        for location in trace["context_rows"] + trace["primary_rows"]:
            assert records[location["id"]] == location, (row["id"], location["id"])
        assert all(location["text"] in trace["generation_context"] for location in trace["context_rows"])
        queries = []
        for qindex, query in enumerate(trace["queries"]):
            queries.append({"query_index": qindex+1, "subquery": trace["route"]["subqueries"][qindex],
                "top3": [{"id": key, "rank": rank+1, "distance": query["distances"][0][rank]}
                         for rank, key in enumerate(query["ids"][0])]})
        expansion_candidates = []
        primary = {item["id"] for item in trace["primary_rows"]}
        context = {item["id"] for item in trace["context_rows"]}
        for offset in (1, -1):
            for seed in trace["primary_rows"]:
                number = seed["chunk_number"] + offset
                if number < 1:
                    continue
                neighbor = f"{seed['source_file']}|{seed['page_number']}|{number}"
                expansion_candidates.append({"seed": seed["id"], "neighbor": neighbor,
                    "exists": neighbor in records, "already_primary": neighbor in primary, "included": neighbor in context})
        fact_chain = []
        for key in cases[row["id"]]["required_facts"]:
            fact = facts[key]
            exact = set(fact["live_chunks_exact_quote"])
            sources = trace["response"].get("sources", [])
            fact_chain.append({"fact_id": key,
                "exact_quote_chunks_in_raw_top3": [{"id": entry["id"], "query_index": query["query_index"], "rank": entry["rank"]}
                    for query in queries for entry in query["top3"] if entry["id"] in exact],
                "exact_quote_chunks_in_primary": sorted(exact & primary),
                "exact_quote_chunks_via_expansion": sorted((exact & context) - primary),
                "exact_quote_chunks_in_final_context": sorted(exact & context),
                "frozen_regex_context": row["score"]["details"]["context_fact_hits"][key],
                "frozen_regex_answer": row["score"]["details"]["answer_fact_hits"][key],
                "sources": [{"id": source["evidence_id"], "excerpt": source["excerpt"],
                    "excerpt_length": len(source["excerpt"]),
                    "frozen_regex_excerpt": scorer.matches(source["excerpt"], fact["patterns"]),
                    "allowed_by_frozen_source_rule": source["source_file"] in fact["allowed_sources"],
                    "contains_exact_gold_quote": any(scorer.normalized(s["excerpt"]) in scorer.normalized(source["excerpt"]) for s in fact["support"])} for source in sources]})
        evidence_calls = [call for call in trace["openai_requests"] if call["phase"] == "evidence"]
        raw_ids = json.loads(evidence_calls[-1]["output"])["evidence_ids"] if evidence_calls else []
        results.append({"id": row["id"], "focus_shared_failure": row["id"] in FOCUS,
            "case": cases[row["id"]], "official_score": row["score"], "previous_16d_score": old[row["id"]]["score"],
            "retrieval": queries, "primary_ids": [item["id"] for item in trace["primary_rows"]],
            "expanded_ids": sorted(context - primary), "context_ids": [item["id"] for item in trace["context_rows"]],
            "context_text_characters": sum(len(item["text"]) for item in trace["context_rows"]),
            "expansion_candidates": expansion_candidates, "fact_chain": fact_chain,
            "answer": trace["response"]["answer"], "draft_answer": trace["draft_answer"],
            "verification": trace["verification"],
            "raw_selector_ids": raw_ids, "final_evidence_ids": trace["pipeline_result"]["citation"]["selected_ids"],
            "post_selector_added_ids": [key for key in trace["pipeline_result"]["citation"]["selected_ids"] if key not in raw_ids],
            "sources": trace["response"]["sources"],
            "previous_16d_answer": old[row["id"]]["trace"]["response"]["answer"],
            "previous_16d_sources": old[row["id"]]["trace"]["response"]["sources"],
            "primary_context_ids_same_as_16d": primary == {item["id"] for item in old[row["id"]]["trace"]["primary_rows"]} and context == {item["id"] for item in old[row["id"]]["trace"]["context_rows"]}})
    after = migration.snapshot(collection)
    assert snapshot == after
    assert hashes == {name: digest(ROOT / name) for name in hashes}
    report = {"stage": "16F-A", "diagnosis_only": True, "model_calls": 0, "embedding_calls": 0,
              "new_semantic_queries": 0, "benchmark_runs": 0, "official_16e_score_unchanged": "38/55",
              "pdf_count": len(pages), "page_count": sum(map(len, pages.values())), "knowledge_base": snapshot,
              "frozen_source_sha256": hashes, "all_existing_protected_files_unchanged": True,
              "all_trace_chunks_identical_to_live_chroma": True, "all_trace_context_texts_present_in_generation_context": True,
              "all_live_chunk_texts_present_in_pdf_page": True, "focus_cases": FOCUS,
              "additional_regression_cases": [row["id"] for row in results if row["id"] not in FOCUS],
              "facts": facts, "records": records, "cases": results}
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"cases": len(results), "facts": len(facts), "records": len(records), "pdfs": len(pages),
                      "pages": sum(map(len, pages.values())), "unchanged": True, "network_calls": 0}))


if __name__ == "__main__":
    capture()
