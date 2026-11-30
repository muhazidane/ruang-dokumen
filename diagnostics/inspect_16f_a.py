"""Display captured evidence offline; no runtime imports or network."""
import json
import sys
from pathlib import Path

data = json.loads(Path(__file__).with_name("retrieval_evidence_16f_a.json").read_text(encoding="utf-8"))
def short(key):
    file, page, chunk = key.split("|")
    return f"{file[:2]}:{page}:{chunk}"
mode, *filters = sys.argv[1:]
if mode == "facts":
    for key, value in data["facts"].items():
        if filters and key not in filters:
            continue
        print(key, value["description"], "EXACT", [short(x) for x in value["live_chunks_exact_quote"]], "REGEX", [short(x) for x in value["live_chunks_frozen_regex_allowed_source"]])
elif mode == "records":
    for key, value in data["records"].items():
        if short(key) in filters:
            print(short(key), value["section_title"], repr(value["text"]))
elif mode == "cases":
    for case in data["cases"]:
        if filters and case["id"] not in filters:
            continue
        print("\nCASE", case["id"], case["case"]["question"], case["official_score"]["failed_checks"])
        for query in case["retrieval"]:
            print("QUERY", query["query_index"], query["subquery"], [(short(x["id"]), x["rank"], round(x["distance"], 4)) for x in query["top3"]])
        print("PRIMARY", [short(x) for x in case["primary_ids"]], "ADDED", [short(x) for x in case["expanded_ids"]], "CHARS", case["context_text_characters"])
        for fact in case["fact_chain"]:
            print("FACT", fact["fact_id"], "P", [short(x) for x in fact["exact_quote_chunks_in_primary"]], "E", [short(x) for x in fact["exact_quote_chunks_via_expansion"]], "RAWcontext", fact["frozen_regex_context"], "RAWanswer", fact["frozen_regex_answer"])
        print("ANSWER", case["answer"])
        print("VERIFIER", {key:case["verification"][key] for key in ("verifier_verdict", "missing_points", "revision_used", "error")})
        print("SELECTOR_RAW", [short(x) for x in case["raw_selector_ids"]], "ADDED", [short(x) for x in case["post_selector_added_ids"]])
        for source in case["sources"]:
            print("EXCERPT", short(source["evidence_id"]), len(source["excerpt"]), repr(source["excerpt"]))
