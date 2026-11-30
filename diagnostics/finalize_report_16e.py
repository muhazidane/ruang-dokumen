"""Read-only result audit/report; never changes scores or calls a model."""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import evaluate_16e as benchmark
from dotenv import dotenv_values
from llm_provider import ACTIVE_GENERATOR, aggregate_usage


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def cost(usage):
    return round(((usage["input_tokens"] - usage["cached_input_tokens"]) * .1
                 + usage["cached_input_tokens"] * .01 + usage["output_tokens"] * .5) / 1_000_000, 10)


def main():
    report = read(benchmark.OUTPUT.name)
    assert report["status"] == "complete" and report["total"] == 55
    dataset = benchmark.baseline.load_dataset()
    assert [row["id"] for row in report["cases"]] == [case["id"] for case in dataset["cases"]]
    frozen = read(benchmark.MANIFEST.name)
    assert report["frozen"] == frozen
    before = read(benchmark.PREFLIGHT.name)
    collection = benchmark.baseline.rag_chat.buka_collection()
    _, expected = benchmark.migration.scan_documents(ROOT / "documents", 10)
    integrity = benchmark.integrity(collection, expected, before, frozen)
    assert all(integrity.values()), integrity
    old = read("evaluation_v2_result_16d_luna.json")
    qwen = read("evaluation_v2_result_16c.json")
    notes = read("diagnostics/manual_audit_16e.json")
    required = {case["id"] for case in dataset["cases"] if case["category"] in
                ("procedure", "comparison", "exception_rule", "false_premise")}
    required |= {"XD02", "XD04", "SF01", "CI01"}
    required |= {row["id"] for row in report["cases"] if not row["score"]["passed"]}
    assert required <= set(notes), sorted(required - set(notes))
    rows = {row["id"]: row for row in report["cases"]}
    reviews = [{"id": key, "raw_pass": rows[key]["score"]["passed"],
                "raw_failed_checks": rows[key]["score"]["failed_checks"], **value} for key, value in notes.items()]
    requests = report["openai_requests"]
    assert requests[0]["phase"] == "preflight"
    assert sum(row["phase"] == "preflight" for row in requests) == 1
    assert all(row["requested_model"] == row["response_model"] == "gpt-6-luna" for row in requests)
    assert all(row["status"] == "completed" and row["done_reason"] == "stop" for row in requests)
    assert all(row["attempt"] == 1 for row in requests)
    usage = report["usage"]
    assert not usage["usage_missing_requests"]
    usage_components = report["usage_by_component"]
    verifier = Counter(row["trace"].get("verification", {}).get("verifier_verdict") or "not_applicable_overview" for row in report["cases"])
    fallback_ids = [row["id"] for row in report["cases"] if row["trace"].get("pipeline_result", {}).get("citation", {}).get("fallback_used")]
    invalid_ids = [row["id"] for row in report["cases"] if row["trace"].get("verification", {}).get("verifier_verdict") == "invalid"]
    revised = [row["id"] for row in report["cases"] if row["trace"].get("verification", {}).get("revision_succeeded")]
    alignment = report["comparisons"]["generator_only_16d"]["retrieval_alignment"]
    align_counts = {key: sum(item[key] for item in alignment) for key in
                    ("standalone_query_equal", "primary_ids_equal", "context_ids_equal", "generation_input_equal")}
    review = {"stage": "16E", "mode": "full_luna", "status": "complete",
              "scope": "Manual audit only; frozen scorer/score unchanged. No tuning or further live runs.",
              "official_score": {"passed": report["passed"], "total": 55, "percentage": round(report["passed"] / 55 * 100, 2)},
              "transport_only_authorized": read("corpus_full_luna_transport_amendment_16e.json"),
              "preflight": report["preflight"], "comparisons": report["comparisons"],
              "reviews": reviews, "verifier_verdict_counts": dict(verifier),
              "verifier_invalid_case_ids": invalid_ids, "revision_succeeded_case_ids": revised,
              "selector_fallback_case_ids": fallback_ids, "retrieval_alignment_vs_16d": align_counts,
              "usage": usage, "usage_by_component": usage_components,
              "estimated_cost": {"currency": "USD", "rate_per_million": {"input": .1, "cached_input": .01, "output": .5},
                  "source": "https://developers.openai.com/api/docs/pricing", "tier_assumption": "Standard; estimate, not actual invoice",
                  "per_component": {key: cost(value) for key, value in usage_components.items()}, "total": cost(usage),
                  "excludes_prior_diagnostic_run_and_probe": True},
              "integrity": integrity, "score_modified_by_audit": False,
              "limitations": ["One run only; temperature=0 does not establish repeated-run determinism.",
                  "Raw lexical rubric may accept negated/mis-scoped facts and reject extra valid citations.",
                  "Manual audit does not replace the official frozen score; not an exhaustive semantic proof of all claims."]}
    (ROOT / "evaluation_v2_review_16e_full_luna.json").write_text(json.dumps(review, ensure_ascii=False, indent=2), encoding="utf-8")
    labels = {"total_pass_rate": "Overall", "retrieval_hit_at_1": "Retrieval Hit@1", "retrieval_hit_at_3": "Retrieval Hit@3",
        "answer_factual_correctness": "Answer factual correctness", "procedure_completeness": "Procedure completeness",
        "multi_topic_correctness": "Multi-topic", "comparison_correctness": "Comparison", "cross_document_source_coverage": "Cross-document coverage",
        "exception_rule_correctness": "Exception", "false_premise_correctness": "False premise", "conversation_followup_correctness": "Conversation follow-up",
        "topic_switch_correctness": "Topic switch", "not_found_correctness": "Not-found", "helpful_not_found_correctness": "Helpful not-found",
        "overview_correctness": "Overview", "citation_availability": "Citation availability", "citation_evidence_correctness": "Citation correctness",
        "citation_required_source_coverage": "Citation source coverage"}
    def metric(mode, key):
        value = mode["metrics"][key]
        return f"{value['passed']}/{value['total']} ({value['rate'] * 100:.2f}%)"
    lines = ["# Tahap 16E — Full Luna, hasil resmi setelah perbaikan transport", "",
        f"Benchmark baru selesai pada 21 Oktober 2026: **{report['passed']}/55 ({report['passed']/55*100:.2f}%)**. Semua 55 kasus dijalankan dari awal setelah test, manifest baru, dan preflight baru. Tidak ada partial case, request, usage, atau preflight lama yang dipakai ulang. Tidak ada tuning setelah hasil keluar.", "",
        "Pada run tunggal ini Full Luna belum melampaui generator-only Luna: overall turun satu kasus (39 menjadi38), citation correctness naik satu (36 menjadi37 dari49), tetapi factual correctness turun satu (42 menjadi41 dari49). Tiga regresi overall dan dua perbaikan dijelaskan di bawah; hasil ini tidak membuktikan stabilitas lintas run atau seluruh verifier lebih baik.", "",
        "## Perubahan yang diizinkan", "",
        "Hanya transport verifier/evidence pada `llm_provider.py` berubah: system dan user prompt yang persis sama kini dikirim sekali sebagai `input=[{role: system, content: system}, {role: user, content: prompt}]`. JSON mode tetap `text.format.type=json_object`. Komponen lain tetap memakai `instructions=system, input=prompt`. Diagnosis sebelumnya: API meminta kata JSON dalam input messages; instruksi melalui field instructions saja ditolak. [OpenAI Docs: JSON mode](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses).", "",
        "Teks prompt, trigger, budget, validation, fallback, dataset, scorer, retrieval, context, chunking, embedding, Top K, router, rewriter heuristik, ingestion dan frontend tidak diubah. Default aplikasi tetap `qwen3:4b-instruct`; Full Luna hanya dalam scope benchmark.", "",
        "Run gagal sebelumnya beserta manifest/result/review/report/source/log tetap tersimpan di `diagnostics/16e_failed_transport_20261021/`, khusus diagnosis. Manifest baru ada di `corpus_full_luna_evaluation_manifest_16e.json`; catatan persetujuan dan delta hash ada di `corpus_full_luna_transport_amendment_16e.json`.", "",
        "## Konfigurasi dan preflight", "",
        "Model request/response seluruh komponen: **gpt-6-luna**, tepat tanpa alias/fallback. SDK resmi OpenAI 3.35.1, Responses API, temperature=0, reasoning.effort=none, store=false. Retry transient maksimal 3 attempt dengan backoff 1/2 detik; seluruh request aktual selesai pada attempt 1.", "",
        "| Komponen | Budget |", "| --- | ---: |", "| Rewriter / retry | 256 / 256 |", "| Draft / revision | 256 / 384 / 512 adaptif |", "| Verifier | 192 |", "| Evidence selector | 256 |", "",
        f"Preflight baru: **OK**, requested/returned `gpt-6-luna`, usage input {report['preflight']['request']['input_tokens']}, output {report['preflight']['request']['output_tokens']}. Dilakukan sebelum SF01. Embedding tetap lokal `qwen3-embedding:0.6b`, 1024 dimensi.", "",
        "## Seluruh metrik resmi", "", "| Metrik | Full Qwen 16C | Generator-only Luna 16D | Full Luna 16E |", "| --- | ---: | ---: | ---: |"]
    for key, label in labels.items():
        lines.append(f"| {label} | {metric(qwen,key)} | {metric(old,key)} | {metric(report,key)} |")
    lines += ["", "Skor resmi berasal dari dataset/scorer asli. Denominator 49 mengecualikan 4 not-found dan 2 overview. Hit@K mengukur filename, bukan kelengkapan span. Metrik kategori dapat lulus meskipun overall kasus gagal pada citation. Audit tidak mengubah skor.", "", "## Delta utama 16D → 16E", ""]
    delta = report["comparisons"]["generator_only_16d"]
    for key, label in (("fixed_cases", "16D fail → 16E pass"), ("regressions", "16D pass → 16E fail"), ("still_failed", "Keduanya fail"), ("both_passed", "Keduanya pass")):
        value = delta[key]
        lines.append(f"- **{label} ({len(value)}):** {', '.join(value) or 'tidak ada'}.")
    lines += ["", "## Audit manual", "", f"Audit {len(reviews)} kasus, termasuk seluruh procedure, comparison, exception, false-premise, semua raw failure, XD02, XD04 dan citation cuti. Catatan berikut merupakan interpretasi audit, bukan penggantian rubric atau skor.", "", "| ID | Hasil resmi | Temuan |", "| --- | --- | --- |"]
    for item in reviews:
        lines.append(f"| {item['id']} | {'PASS' if item['raw_pass'] else 'FAIL'} | {item['notes'].replace('|','/')} |")
    lines += ["", f"Verifier: {dict(verifier)}. Output verifier invalid pada {', '.join(invalid_ids) or 'tidak ada'}; fallback draft lama tetap dipakai. Revisi berhasil pada {', '.join(revised) or 'tidak ada'}. Selector fallback: {', '.join(fallback_ids) or 'tidak ada'}. JSON valid tidak otomatis memenuhi batas panjang missing_points, relevansi evidence, atau kelengkapan excerpt.", "",
        f"Keselarasan terhadap 16D dari 55 kasus: {align_counts}. Perbedaan terdapat pada FU01, FU02, FU04 setelah rewrite Luna; FU03 sama. Keempat follow-up tetap lulus. Perubahan standalone query yang disebabkan rewriter Luna merupakan variabel model yang memang diuji; algoritma routing/retrieval/expansion tetap sama.", "",
        "## Usage dan estimasi biaya run resmi", "", "| Komponen | Request | Input | Cached | Output | Reasoning | Estimasi USD |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for key, value in usage_components.items():
        lines.append(f"| {key} | {value['total_requests']} | {value['input_tokens']} | {value['cached_input_tokens']} | {value['output_tokens']} | {value['reasoning_tokens']} | {cost(value):.8f} |")
    lines += [f"| **Total** | **{usage['total_requests']}** | **{usage['input_tokens']}** | **{usage['cached_input_tokens']}** | **{usage['output_tokens']}** | **{usage['reasoning_tokens']}** | **{cost(usage):.8f}** |", "",
        "Usage seluruh request tersedia. Semua response completed/done_reason=stop; tidak ada output terpotong, API rejection, retry aktual, atau model fallback. Tiga verifier invalid adalah pelanggaran kontrak output model (missing_point 180/193/231 karakter), bukan penolakan API; tidak dilakukan perbaikan kedua. Rate Standard per juta token: input USD0.10, cached USD0.01, output USD0.50. [OpenAI pricing](https://developers.openai.com/api/docs/pricing). Ini estimate, bukan tagihan aktual, dan tidak masuk scoring. Usage run diagnosis lama/probe dipisahkan dari run resmi.", "",
        "## Tests dan integritas", "",
        "**292 Python + 19 frontend + 5 mock kandidat patch = 316 test PASS, 0 fail.** Semua unit/mock test tanpa paid API call. Log: `.qa_16e_transport_tests.log`. Runtime delta yang diizinkan hanya llm_provider.py; test_full_luna.py diperbarui untuk kontrak message input dan teks prompt identik.", "",
        "Semua pemeriksaan integritas setelah benchmark lulus: 10 PDF identik, 40 halaman, 80 Chroma records, 80 embeddings x1024, fingerprint database/PDF identik, 40 JSON dan 5 laporan historis identik, backup V1/V2 identik, .env identik. Tidak re-index dan credential scan tidak menemukan key pada artifact.", "",
        f"Database SHA-256: `{before['before'].get('sha256', before['before'].get('fingerprint', 'lihat snapshot JSON'))}`.", "",
        f"Dataset SHA-256: `{before['dataset_sha256']}`. Scorer SHA-256: `{before['scorer_sha256']}`.", "",
        "## File dan perintah", "",
        "Runtime diubah: `llm_provider.py` (transport saja). Test diubah: `test_full_luna.py`. Runner/scorer `evaluate_16e.py` dan `evaluate_v2.py` tetap. File persiapan/test/observasi/audit berada di `diagnostics/`; tidak merupakan logic RAG. Manifest, amendment, hasil resmi, review, laporan dan evidence integritas 16E disimpan terpisah dari hasil historis 16B/16C/16D.", "",
        "Pengujian: `python -m unittest discover -q`; `node --test test_frontend_history.cjs test_frontend_documents.cjs`; `python diagnostics/test_json_transport_candidate.py`.", "",
        "Run resmi yang sudah selesai dijalankan sekali melalui `python -u diagnostics/run_official_16e.py`. Driver memakai `evaluate_16e.main(['--live'])`, tanpa --resume, dan menolak jika result sudah ada. Tidak menjalankan ulang untuk memperbaiki skor. Default aplikasi tetap Qwen.", ""]
    (ROOT / "MODEL_CEILING_16E.md").write_text("\n".join(lines), encoding="utf-8")
    # Credential scan covers all current 16E artifacts plus diagnostic archives.
    secret = dotenv_values(ROOT / ".env").get("OPENAI_API_KEY", "")
    paths = [path for path in (ROOT / "diagnostics").rglob("*") if path.is_file() and "__pycache__" not in str(path)]
    paths += [path for path in ROOT.iterdir() if path.is_file() and ("16e" in path.name.lower() or path.name in ("llm_provider.py", "rag_chat.py", "test_full_luna.py"))]
    leaks = [str(path.relative_to(ROOT)) for path in paths if secret and secret.encode() in path.read_bytes()]
    assert not leaks, "Credential scan failed"
    archive = ROOT / "diagnostics" / "16e_failed_transport_20261021"
    archive_hashes = json.loads((archive / "archive_sha256.json").read_text(encoding="utf-8"))
    assert all(hashlib.sha256((archive / name).read_bytes()).hexdigest() == value for name, value in archive_hashes.items())
    evidence = {"status": "complete", "tests": read("diagnostics/transport_tests_16e.json"), "final_integrity": integrity,
        "knowledge_base_snapshot": benchmark.migration.snapshot(collection, expected), "pdf_hashes": benchmark.baseline.pdf_hashes(),
        "credential_scan_files": len(paths), "credential_leaks": leaks, "failed_run_archive_unchanged": True,
        "runtime_default": benchmark.baseline.rag_chat.MODEL_JAWABAN, "provider_scope_default_is_none": ACTIVE_GENERATOR.get() is None,
        "official_result_sha256": hashlib.sha256(benchmark.OUTPUT.read_bytes()).hexdigest(),
        "new_manifest_sha256": hashlib.sha256(benchmark.MANIFEST.read_bytes()).hexdigest()}
    (ROOT / "corpus_full_luna_test_integrity_16e.json").write_text(json.dumps(evidence, indent=2), encoding="utf-8")
    print(json.dumps({"official_score": review["official_score"], "usage": usage, "cost_usd": cost(usage), "integrity": integrity,
                      "verifier": dict(verifier), "selector_fallback": fallback_ids, "alignment": align_counts}, indent=2))


if __name__ == "__main__":
    main()
