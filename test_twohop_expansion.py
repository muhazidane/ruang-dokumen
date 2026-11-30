"""Mock tests for same-page ±2; no network or models."""
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import context_expansion
import corpus_migration as migration
from test_robustness_14c import record, primary, collection_with


def with_authorized_http_delta(test, actual, expected):
    """Only the later HTTP error boundary may differ from the historical API."""
    normalized = dict(actual)
    root = Path(__file__).resolve().parent
    demo = json.loads((root / "diagnostics/explainability_delta_17f_d.json").read_text(encoding="utf-8"))["files"]
    test.assertEqual(set(demo), {str(Path("frontend") / n) for n in ("index.html", "style.css", "app.js", "explainability.js")})
    for name, row in demo.items():
        if name in normalized:
            test.assertEqual(normalized[name], row["after"])
            if row["before"] is None:
                normalized.pop(name)
            else:
                normalized[name] = row["before"]
    local_chat = json.loads((root / "diagnostics/conversation_delta_17f_c.json").read_text(encoding="utf-8"))["files"]
    test.assertEqual(set(local_chat), {str(Path("frontend") / n) for n in ("index.html", "style.css", "app.js", "conversations.js")})
    for name, row in local_chat.items():
        if name in normalized:
            test.assertEqual(normalized[name], row["after"])
            if row["before"] is None:
                normalized.pop(name)
            else:
                normalized[name] = row["before"]
    # 17F-B authorizes only four frontend assets; backend/RAG hashes stay frozen.
    frontend = json.loads((root / "diagnostics/frontend_polish_delta_17f_b.json").read_text(encoding="utf-8"))["files"]
    test.assertEqual(set(frontend), {str(Path("frontend") / n) for n in ("index.html", "style.css", "app.js", "documents.js")})
    for name, row in frontend.items():
        if name in normalized:
            test.assertEqual(normalized[name], row["after"])
            normalized[name] = row["before"]
    diagnostics = json.loads((root / "diagnostics/backend_diagnostics_delta_17f_a.json").read_text(encoding="utf-8"))["files"]
    test.assertEqual(set(diagnostics), {"api.py", "security.py", "rag_chat.py", "runtime_config.py", "backend_diagnostics.py"})
    for name, row in diagnostics.items():
        if name in normalized:
            test.assertEqual(normalized[name], row["after"])
            if row["before"] is None:
                normalized.pop(name)
            else:
                normalized[name] = row["before"]
    # 17E-B authorizes deployment configuration/admission/readiness only.
    # Normalize exact current hashes back to the pre-packaging receipt before
    # applying older historical guards. Never update historical manifests.
    packaging = json.loads((root / "diagnostics/production_packaging_delta_17e_b.json").read_text(encoding="utf-8"))["files"]
    test.assertEqual(set(packaging), {"api.py", "rag_chat.py", "embedder.py", "pdf_reader.py", "vector_store.py",
        "runtime_config.py", "service_readiness.py", "chat_capacity.py", str(Path("frontend") / "app.js")})
    for name, row in packaging.items():
        if name in normalized:
            test.assertEqual(normalized[name], row["after"])
            if row["before"] is None:
                normalized.pop(name)
            else:
                normalized[name] = row["before"]
    # 17D-1 protects document HTTP mutations, without changing RAG runtime.
    admin_delta = json.loads((root / "diagnostics/document_admin_delta_17d1.json").read_text(encoding="utf-8"))["files"]
    test.assertEqual(set(admin_delta), {"api.py", "security.py", "document_admin.py", *(str(Path("frontend") / n) for n in ("documents.js", "index.html", "style.css"))})
    for name, row in admin_delta.items():
        if name in normalized:
            test.assertEqual(normalized[name], row["after"])
            if row["before"] is None:
                normalized.pop(name)
            else:
                normalized[name] = row["before"]
    # 17D is HTTP-only, including one new middleware module.
    security_delta = json.loads((root / "diagnostics/security_delta_17d.json").read_text(encoding="utf-8"))["files"]
    test.assertEqual(set(security_delta), {"api.py", "security.py", str(Path("frontend") / "app.js"), str(Path("frontend") / "documents.js")})
    for name, row in security_delta.items():
        if name in normalized:
            test.assertEqual(normalized[name], row["after"])
            if row["before"] is None:
                normalized.pop(name)
            else:
                normalized[name] = row["before"]
    # 17C-1 authorizes only the exact answer-budget helper delta.
    budget = json.loads((root / "diagnostics/adaptive_budget_delta_17c1.json").read_text(encoding="utf-8"))["files"]
    test.assertEqual(set(budget), {"generation_context.py"})
    if "generation_context.py" in normalized:
        test.assertEqual(normalized["generation_context.py"], budget["generation_context.py"]["after"])
        normalized["generation_context.py"] = budget["generation_context.py"]["before"]
    # 17C changes document HTTP/UX and error classification, not RAG quality logic.
    later = json.loads((root / "diagnostics/document_experience_delta_17c.json").read_text(encoding="utf-8"))["files"]
    for name in ("api.py", "document_ingestion.py"):
        if name in normalized:
            test.assertEqual(normalized[name], later[name]["after"])
            normalized[name] = later[name]["before"]
    if "api.py" in actual:
        delta = json.loads((root / "diagnostics/http_dependency_failure_delta.json").read_text(encoding="utf-8"))["files"]["api.py"]
        test.assertEqual(expected["api.py"], delta["before"])
        test.assertEqual(normalized["api.py"], delta["after"])
        normalized["api.py"] = expected["api.py"]
    return normalized


def assert_authorized_context_delta(test, actual, expected):
    """Check the exact approved context hash, then every other historical hash."""
    root=Path(__file__).resolve().parent
    state=json.loads((root/"corpus_twohop_preflight_16f_b.json").read_text(encoding="utf-8"))
    test.assertEqual(expected["context_expansion.py"],state["foundation_before"]["context_expansion.py"])
    test.assertEqual(actual["context_expansion.py"],state["context_expansion_after_sha256"])
    test.assertEqual(migration.digest(root/state["context_before_copy"]),expected["context_expansion.py"])
    normalized = with_authorized_http_delta(test, actual, expected)
    test.assertEqual({k:v for k,v in normalized.items() if k!="context_expansion.py"},
                     {k:v for k,v in expected.items() if k!="context_expansion.py"})


def assert_historical_pipeline_with_twohop(test, before):
    """Historical guard still rejects edits; separately verify authorized delta."""
    root=Path(__file__).resolve().parent
    state=json.loads((root/"corpus_twohop_preflight_16f_b.json").read_text(encoding="utf-8"))
    current=with_authorized_http_delta(test, migration.pipeline_hashes(), before["pipeline_before"])
    test.assertEqual(current["context_expansion.py"],state["context_expansion_after_sha256"])
    test.assertEqual(state["pipeline_before"]["context_expansion.py"],before["pipeline_before"]["context_expansion.py"])
    test.assertEqual(migration.digest(root/state["context_before_copy"]),before["pipeline_before"]["context_expansion.py"])
    allowed={"rag_chat.py","llm_provider.py","context_expansion.py"}
    test.assertEqual({k:v for k,v in current.items() if k not in allowed},
                     {k:v for k,v in before["pipeline_before"].items() if k not in allowed})


class TwoHopTests(unittest.TestCase):
    def test_both_two_hop_neighbors_present(self):
        rows=[record(page=2,chunk=i) for i in range(1,6)]
        collection=collection_with(*rows)
        result=context_expansion.perluas_context(collection,primary(rows[2]))
        self.assertEqual(result["ids"][0],[row["id"] for row in rows])
        self.assertEqual(result["origins"][0],["adjacent","adjacent","primary","adjacent","adjacent"])
        self.assertEqual(result["distances"][0],[None,None,.1,None,None])
        collection.query.assert_not_called()
        collection.get.assert_called_once()
        self.assertTrue(all(parents==[rows[2]["id"]] for i,parents in enumerate(result["parent_ids"][0]) if i!=2))

    def test_other_files_and_pages_not_requested_or_returned(self):
        seed=record(page=2,chunk=3)
        good=[record(page=2,chunk=i) for i in (1,2,4,5)]
        unrelated=[record(page=p,chunk=i) for p in (1,3) for i in range(1,6)]
        unrelated += [record(filename="B.pdf",page=2,chunk=i) for i in range(1,6)]
        collection=collection_with(*good,*unrelated)
        result=context_expansion.perluas_context(collection,primary(seed))
        self.assertEqual(set(result["ids"][0]),{seed["id"],*(row["id"] for row in good)})
        self.assertTrue(all(key.startswith("A.pdf|2|") for key in collection.get.call_args.kwargs["ids"]))

    def test_malicious_metadata_for_second_hop_rejected(self):
        seed=record(page=2,chunk=3)
        for field,value in (("source_file","B.pdf"),("page_number",3),("chunk_number",6)):
            with self.subTest(field=field):
                bad=record(page=2,chunk=5)
                bad["metadata"][field]=value
                result=context_expansion.perluas_context(collection_with(bad),primary(seed))
                self.assertEqual(result["ids"][0],[seed["id"]])

    def test_deduplication_and_all_seed_provenance(self):
        rows=[record(chunk=i) for i in range(1,6)]
        result=context_expansion.perluas_context(collection_with(*rows),primary(rows[2],rows[0],rows[2]))
        self.assertEqual(result["ids"][0],[row["id"] for row in rows])
        self.assertEqual(len(result["ids"][0]),len(set(result["ids"][0])))
        index=result["ids"][0].index(rows[1]["id"])
        self.assertEqual(set(result["parent_ids"][0][index]),{rows[0]["id"],rows[2]["id"]})

    def test_output_order_independent_of_collection_return_order(self):
        rows=[record(filename=f"{name}.pdf",page=2,chunk=i) for name in "BA" for i in range(1,6)]
        seeds=primary(rows[2],rows[7])
        left=context_expansion.perluas_context(collection_with(*rows),seeds)
        right=context_expansion.perluas_context(collection_with(*reversed(rows)),seeds)
        self.assertEqual(left,right)
        self.assertEqual(left["ids"][0],sorted(row["id"] for row in rows))

    def test_first_hop_priority_and_caps_unchanged(self):
        rows=[record(chunk=i,text="xx") for i in range(1,6)]
        for kwargs in ({"max_chunks":3},{"max_characters":6}):
            result=context_expansion.perluas_context(collection_with(*rows),primary(rows[2]),**kwargs)
            self.assertEqual(result["ids"][0],[rows[i]["id"] for i in (1,2,3)])
        with self.assertRaises(ValueError):
            context_expansion.perluas_context(collection_with(*rows),primary(rows[0],rows[2]),max_chunks=1)

    def test_first_chunk_and_nonexistent_second_hop(self):
        rows=[record(chunk=i) for i in range(1,5)]
        collection=collection_with(*rows)
        result=context_expansion.perluas_context(collection,primary(rows[0]))
        self.assertEqual(result["ids"][0],[r["id"] for r in rows[:3]])
        self.assertEqual(collection.get.call_args.kwargs["ids"],[rows[1]["id"],rows[2]["id"]])
        empty=collection_with()
        result=context_expansion.perluas_context(empty,primary())
        self.assertEqual(result["ids"],[[]])
        empty.get.assert_not_called()

    def test_multi_topic_primaries_reserved_before_neighbors(self):
        a,b=record(filename="A.pdf",chunk=3),record(filename="B.pdf",chunk=3)
        neighbors=[record(filename=f,chunk=i) for f in ("A.pdf","B.pdf") for i in (1,2,4,5)]
        result=context_expansion.perluas_context(collection_with(*neighbors),primary(a,b),max_chunks=4)
        self.assertTrue({a["id"],b["id"]}.issubset(result["ids"][0]))
        self.assertEqual(set(result["ids"][0]),{a["id"],b["id"],"A.pdf|1|4","B.pdf|1|4"})


class TwoHopBenchmarkGuards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import importlib
        cls.runner=importlib.import_module("diagnostics.16f_b.evaluate")

    def test_no_live_flag_no_calls(self):
        import contextlib,io
        with patch.object(self.runner.baseline.rag_chat,"buka_collection") as opened, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.runner.main([]),2)
        opened.assert_not_called()

    def test_existing_result_not_overwritten(self):
        import contextlib,io,tempfile
        with tempfile.TemporaryDirectory() as directory:
            output=Path(directory)/"result.json"
            output.write_text("protected",encoding="utf-8")
            with patch.object(self.runner,"OUTPUT",output),patch.object(self.runner,"build_manifest") as ready,contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.runner.main(["--live"]),2)
            ready.assert_not_called()
            self.assertEqual(output.read_text(),"protected")

    def test_truncation_is_scored_but_infrastructure_stays_pending(self):
        self.assertFalse(self.runner.technical_failure({"http_status":502,"response":{"detail":"Pipeline RAG gagal: done_reason=length"}},[{"done_reason":"length"}]))
        self.assertTrue(self.runner.technical_failure({"http_status":503,"response":{"detail":"Ollama tidak aktif"}},[]))
        self.assertTrue(self.runner.technical_failure({"http_status":200,"response":{}},[{"transport_error":"URLError"}]))


if __name__=="__main__":
    unittest.main()
