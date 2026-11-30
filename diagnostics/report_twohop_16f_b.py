"""Offline report from the one official frozen run. Never calls any model."""
import difflib
import importlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "diagnostics"))
from audit_twohop_16f_b import build, short
import corpus_migration as migration


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def save(name, value):
    (ROOT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# Manual interpretation of the saved answers, full chunk text and excerpt windows.
# These notes do not alter the frozen scorer or official score.
NOTES = {
    "SF01": ("context_noise evidence_selection", "Tambahan 01:2:3 membahas WFH, bukan hak cuti. Jawaban tetap hanya angka 12 hari kerja; citation tetap kosong. Bukti cuti sudah tersedia pada 16C. Perluasan tidak memperbaiki seleksi evidence untuk jawaban singkat ini."),
    "SF03": ("context_noise verbosity evaluator_limitation", "Tambahan 06:2:1 dan 08:2:1 membahas procurement/card, bukan phishing. Jawaban lebih panjang dengan anjuran tindakan segera yang sudah tersedia pada 03:3:2. Penerima laporan masih generik. Raw PASS tetap; regex keamanan tidak menjamin nama kanal yang eksplisit."),
    "SF05": ("context_noise", "05:2:3 menambah aturan etika/hadiah pada pertanyaan notulen. Gold fact, jawaban dan citation tidak berubah; manfaat factual tidak terlihat."),
    "SF06": ("context_noise", "06:2:3 menambah PO/invoice/emergency. Finance Manager dan tiga quotation sudah tersedia; jawaban dan citation stabil."),
    "SF07": ("context_noise", "07:2:3 memuat tanggal efektif kompensasi, tetapi pertanyaan hanya menanyakan bulan review. Jawaban April dan citation tetap. Tambahan ini berguna pada FP02, tidak diperlukan di sini."),
    "SF08": ("output_change_existing_fact", "08:2:1 menambah aturan kartu/pre-approval. Jawaban kini menegaskan bank/issuer dan segera; ketentuan kehilangan sudah ada pada 08:2:3 lama. PASS tetap, tanpa gold fact baru."),
    "SF09": ("context_noise", "09:2:3 menambah biaya/jam kerja remote. Jawaban tetap 15 hari kerja. Citation berubah tetapi fakta approval sudah tersedia; ini bukan bukti kenaikan kelengkapan context."),
    "PR01": ("generation_omission context_noise", "01:2:3 membahas WFH, tidak memperbaiki omission atasan langsung. Jawaban tetap hanya menyebut Head of Division untuk cuti >=5 hari. Approver lengkap sudah tersedia pada 01:4:1. FAIL tetap karena generation."),
    "PR02": ("verbosity output_change_existing_fact", "02:2:3 menambah biaya/card. Bukti asli/digital yang kini disebut eksplisit sudah ada pada 02:2:1. Jawaban 232 menjadi 469 karakter dan mengulang paragraf dalam daftar Jawaban. PASS dan citation tetap; ada verbosity tanpa fakta baru dari two-hop."),
    "PR03": ("generation_omission verifier_miss", "03:2:1 menambah akun/password. Jawaban baru menambahkan Security/Service Desk tetapi menghilangkan remote wipe yang disebut 16C. Wipe tetap tersedia pada 03:2:3. Verifier pass melewatkan omission. FAIL tetap, detail yang hilang berubah."),
    "PR05": ("missing_context evidence_selection evaluator_limitation", "03:2:3 menambah deprovisioning, tetapi tidak menjangkau 10:2:3/10:3:1 untuk handover lima hari dan batas aset normal. Jawaban sesuai jadwal lebih hati-hati daripada penerapan aturan kurir remote ke onsite, namun tetap tidak lengkap. Regex off_assets memberi false positive. Excerpt 10:1:1 hanya scope; 03:3:1 juga lemah untuk klaim akses. Verifier pass."),
    "MT01": ("verifier_invalid output_change_existing_fact", "07:2:1 menambah review gaji. Semua gold fact sudah ada; jawaban menambah siklus Maret/September dari context lama. Verifier mencapai length pada 192 token dan fallback ke draft. Citation dua sumber lulus. PASS tetap."),
    "MT02": ("evidence_change unsupported_scope_persists evaluator_limitation", "FAIL menjadi PASS karena citation kini 09:3:1 dan 03:3:1 mendukung gold BYOD/MFA/VPN/insiden. Tambahan 03:2:3 tidak membawa required fact yang sebelumnya absen. Klaim bahwa remote luar kota ATAU luar negeri memerlukan atasan+HR+IT 15 hari masih menggeneralisasi aturan luar Indonesia; masalah ini juga ada pada 16C. Verifier pass. Gain resmi berasal dari citation, bukan seluruh jawaban menjadi benar."),
    "MT03": ("evidence_selection output_change_existing_fact", "02:2:3 dan 08:2:3 menguatkan larangan klaim ganda. Gold bukti/tenggat sudah tersedia. Jawaban lebih pendek dan menghilangkan pengecualian telat dengan HOD yang sebelumnya disebut. Selector hanya memilih 08:1:1 dan 02:1:1, melewatkan 02:2:1 yang memuat bukti asli/digital. Citation tetap FAIL."),
    "MT04": ("evidence_selection excerpt_window evaluator_limitation context_noise", "09:2:3 tidak menambah gold WFH dua hari/review April. Jawaban hampir sama. Citation tambahan 09:2:1 mendukung remote, tetapi bukan gold yang dinilai. Window 07:1:1 masih mengambil scope, bukan April. FAIL citation tetap."),
    "CP01": ("evidence_change evaluator_limitation", "Tidak ada context tambahan dan input generation sama; jawaban juga identik. Citation berubah sehingga tidak boleh diatribusikan ke two-hop. Window 06:1:1 memuat prinsip perbedaan proses/vendor, tetapi tidak definisi pemasok yang diminta regex; 06:2:2 mendukung onboarding tambahan tetapi ditolak scorer karena bukan gold yang ditegaskan. FAIL tetap."),
    "CP02": ("excerpt_window unsupported_new_wording", "02:2:3 dan 08:2:3 menguatkan larangan double claim yang juga disebut 16C. Kedua definisi sudah ada pada primary lama dan dipilih, tetapi excerpt 350 karakter tetap melewatkan definisi. Wording baru semua transaksi dikonfirmasi maksimal lima hari tidak eksplisit didukung: dokumen mengatur penyerahan bukti. Verifier pass. FAIL tetap."),
    "CP03": ("unsupported_scope_persists verbosity", "09:2:3 tidak mengoreksi klaim WFH hanya dalam kota yang juga muncul pada 16C; pembatasan itu tidak eksplisit pada context. Jawaban mengulang approval luar Indonesia, dan ulangan kedua tidak menyebut hari kerja. PASS tetap; verifier pass tidak menjamin seluruh klaim tambahan benar."),
    "CP04": ("truncation", "10:2:3 menambah detail offboarding. Generation tetap done_reason=length pada budget 256; HTTP 502 dan FAIL sama seperti 16C. Tidak ada retry atau kenaikan budget. Observer lama tidak menyimpan rendered generation input jika generation gagal; kesamaan string input tidak dapat dipastikan, tetapi primary/context IDs tersedia."),
    "CP05": ("verifier_invalid output_change_existing_fact", "07:2:1 menambah review April, bukan required fact baru. Jawaban pelatihan/promosi tetap benar; syarat role/grade berasal dari eligibility yang sudah tersedia. Verifier length 192, draft dipertahankan. PASS tetap."),
    "XD01": ("context_gain generation_omission unsupported_new_wording evidence_selection verifier_invalid", "03:2:3 kini membawa preservasi email phishing dan gold phishing_proof masuk context. Jawaban menyebut jangan hapus email, tetapi kehilangan registrasi IT dan MFA/VPN eksplisit yang masih tersedia. Tambahan larangan menghapus akun tidak dinyatakan dokumen (dokumen melarang menghapus email phishing). Verifier length 192 lalu fallback. Selector memilih 09:3:1 dan 03:3:1, tidak 03:2:3; excerpt tidak membuktikan preservasi. FAIL tetap, bahkan check citation baru gagal. Context membaik, jawaban/evidence belum."),
    "XD02": ("verifier_false_criticism verifier_invalid context_noise", "07:2:1 menambah review April. Jawaban approval pelatihan >Rp2,5 juta dan PIP menghambat promosi tetap didukung. Verifier mengembalikan objek error dengan kritik literal pelatihan Rp4 juta tidak ada, padahal threshold >Rp2,5 juta cukup. Schema validator menolak output ini sehingga draft benar tidak direvisi. PASS tetap; false criticism tidak menjadi kerusakan jawaban."),
    "XD03": ("evidence_selection unsupported_new_wording verifier_invalid", "Tambahan 01:2:1 tidak relevan dan 08:2:3 memberi aturan no-double-claim langsung, tetapi fakta itu sudah ada pada 02:2:3/08:4:1 lama. Jawaban baru mewajibkan rekonsiliasi selesai 10 hari kerja: dokumen hanya menyatakan Finance dapat suspend kartu jika keterlambatan >10 hari. Verifier length 192. Citation 02:2:2 justru memuat lead time perjalanan, bukan deadline rekonsiliasi; 08:1:1/02:1:1 juga melewatkan evidence no-double-claim. FAIL citation tetap."),
    "XD04": ("context_gain generation_omission evidence_selection excerpt_window", "05:2:3 kini menambah canonical gift_tender yang diizinkan scorer; aturan setara sudah tersedia dari dokumen 06 pada 16C. Jawaban baru benar menolak/melaporkan hadiah Rp300 ribu saat tender, tetapi menghilangkan definisi proses pengadaan dan hanya memberi threshold approval. Selector memilih 06:2:3 dan 05:1:1; excerpt keduanya tidak memuat larangan tender yang diklaim. FAIL tetap; akses gold membaik tetapi generation dan evidence tidak memanfaatkannya."),
    "EX03": ("context_noise evaluator_limitation generation_omission", "10:2:3 membahas offboarding, tidak relevan. Jawaban mengikuti catatan 04:3:2: pelatihan wajib terjadwal dapat tanpa batas 10 hari kerja, biaya/kehadiran tetap dicatat. Scorer training_exception mensyaratkan kata HR, yang ada pada ketentuan tabel 04:3:1 tetapi tidak disebut jawaban. Jadi jawaban didukung catatan corpus namun tidak melengkapi otoritas pengecualian HR yang diharapkan rubric. FAIL resmi dipertahankan; bukan kegagalan retrieval."),
    "EX04": ("context_noise evidence_change evaluator_limitation", "05:2:1 menambah komunikasi, bukan gold baru. Jawaban menolak hadiah saat tender dan menjelaskan threshold bukan izin. Scorer tetap meminta aturan umum pelaporan >Rp500 ribu secara eksplisit; dua citation tambahan yang secara semantik mendukung interpretasi ditolak regex. FAIL tetap; bukan kegagalan retrieval tender."),
    "EX05": ("missing_context evaluator_limitation evidence_selection", "03:2:3 menambah pencabutan akses tetapi tidak menjangkau batas aset normal 10:2:3/10:3:1. Jawaban masih salah menyebut tiga hari kurir sebagai batas normal serta menyangkal pengecualian. Verifier pass. Regex off_assets memberi false positive; raw answer/exception true tidak berarti jawaban lengkap. Excerpt 03:3:1 juga tidak mendukung akses. FAIL citation tetap."),
    "FP01": ("generation_omission verifier_invalid context_noise", "01:2:3 menambah WFH. Jawaban tetap mengoreksi 30 menjadi 12 hari kerja setelah tiga bulan tetapi tidak menjawab cara mengajukan. Context prosedur tersedia. Verifier invalid, fallback draft. FAIL answer/false-premise tetap."),
    "FP02": ("context_gain answer_gain evidence_gain", "07:2:3 menambah salary_effective: payroll cycle pertama setelah tanggal efektif dalam surat perubahan. Pada 16C fakta ini tidak masuk context dan tidak dijawab. Kini jawaban mengoreksi premis kenaikan otomatis sekaligus menjawab kapan berlaku, verifier pass, selector memilih chunk baru dengan excerpt yang memuat aturan tersebut. FAIL menjadi PASS dengan rantai context -> answer -> evidence yang lengkap."),
    "FP03": ("generation_omission verifier_overreach output_change_same_input", "Tidak ada tambahan context; input generation identik. Draft mengoreksi larangan pribadi tetapi mengabaikan tenggat. Verifier benar meminta tenggat, sekaligus menambahkan transaksi besar yang tidak mengubah tenggat. Revision menjawab lima hari dan menambah approval >Rp3 juta namun membuang koreksi premis. FAIL tetap. Variasi output/citation downstream tidak dapat diatribusikan ke two-hop."),
    "FP04": ("output_change_existing_fact context_noise", "03:2:3 menambah keamanan perangkat. Jawaban menambah catatan rotasi hanya pada sistem yang mewajibkan, didukung 03:2:1 lama. Koreksi 12 karakter/tidak sama akun pribadi tetap benar. PASS tetap tanpa required fact baru."),
    "FU03": ("context_noise", "08:2:1 menambah aturan kartu. Rewriting dan primary sama; jawaban reimbursement 30 hari kalender serta citation tetap. Tidak ada manfaat factual tambahan."),
    "FU04": ("output_change_existing_fact context_noise", "09:2:3 menambah biaya/jam remote. Jawaban dipersingkat menjadi minimal 15 hari kerja, tetap sesuai pertanyaan follow-up dan context lama. Citation berubah, tidak ada gold fact baru. PASS tetap."),
    "TS01": ("generation_omission context_noise", "03:2:1 menambah autentikasi. Jawaban baru tetap menyebut satu jam/blokir tetapi menghilangkan remote wipe yang disebut 16C dan tetap tersedia pada 03:2:3. Tambahan ikuti aturan remote work didukung contoh 03:4:1 yang sudah tersedia. Verifier skipped sesuai trigger lama. Raw PASS karena gold hanya tenggat, meskipun kelengkapan tindakan menurun."),
    "TS02": ("context_noise", "07:2:3 menambah tanggal efektif gaji. Pertanyaan hanya bulan review; jawaban April dan citation tidak berubah. PASS tetap tanpa manfaat factual tambahan."),
    "TS03": ("output_change_existing_fact", "08:2:1 menambah aturan kartu/pre-approval. Jawaban kini eksplisit bank/issuer, Finance, segera dan setelah diketahui; semuanya sudah tersedia pada 08:2:3 lama. PASS tetap, tanpa gold baru."),
    "NF01": ("context_noise", "10:2:3 tentang offboarding tidak menyediakan program saham yang ditanyakan. Jawaban not-found dan sources kosong tetap benar; tidak ada hallucination atau citation palsu. PASS tetap."),
    "NF02": ("context_noise", "07:2:3 memuat tanggal efektif kompensasi, bukan bonus Lebaran yang dijamin. Jawaban not-found dan sources kosong tetap benar. PASS tetap."),
    "CI01": ("evidence_selection context_noise", "01:2:3 membahas WFH. Gold cuti 12 hari tetap tersedia; answer numeric-only tetap sama dan sumber kosong. Raw FAIL citation sama 16C. Two-hop tidak memperbaiki pemilihan evidence jawaban angka."),
    "CI02": ("context_noise", "08:2:1 menambah aturan corporate card, bukan tenggat reimbursement. Jawaban 30 hari kalender dan citation 02:4:2 tetap. PASS tetap tanpa gold baru."),
    "CI03": ("context_gain_extra_action evidence_selection", "03:2:3 dan 08:2:3 menambah aturan kehilangan langsung. Gold tenggat 30 menit/satu jam sudah ada. Jawaban kini menambahkan blokir/remote wipe secara benar, dengan wipe eksplisit pada chunk baru 03:2:3. Selector tetap memilih 08:4:2 dan 03:3:1: tenggat/blokir terdukung tetapi excerpt tidak memuat wipe. Raw PASS tetap karena scorer hanya menilai gold tenggat; evidence belum menopang semua klaim tambahan."),
    "CI04": ("verifier_invalid context_noise", "07:2:1 menambah review April. Required facts approval >Rp2,5 juta dan PIP sudah ada; perubahan wording PIP aktif tidak mengubah makna. Citation tetap dua sumber benar. Verifier invalid dan fallback ke draft; PASS tetap tanpa gold baru."),
}


def main():
    result = read("evaluation_v2_result_16f_b_twohop.json")
    assert result["status"] == "complete" and result["total"] == 55, "Do not report an incomplete benchmark."
    old = read("evaluation_v2_result_16c.json")
    audit = build()
    rows = audit["rows"]
    changed = [r for r in rows if r["changed"]]
    missing = [r["id"] for r in changed if r["id"] not in NOTES]
    assert not missing, f"Manual audit required: {missing}"
    manual = {key: {"tags": tags.split(), "finding": finding} for key, (tags, finding) in NOTES.items()}
    save("diagnostics/manual_audit_16f_b.json", manual)
    runner = importlib.import_module("diagnostics.16f_b.evaluate")
    state = runner.read(runner.STATE)
    frozen = runner.read(runner.MANIFEST)
    current = runner.integrity(runner.baseline.rag_chat.buka_collection(), state, frozen)
    current["frozen_manifest_matches_current"] = runner.build_manifest() == frozen
    assert all(current.values()) and result["integrity_unchanged"]
    integrity = {"stage": "16F-B", "checked_at": datetime.now(timezone.utc).isoformat(),
                 "checks": current, "knowledge_base": frozen["knowledge_base"], "pdf_hashes": frozen["pdf_hashes"],
                 "historical_files_sha256": state["protected"], "backup_file_counts": {k: len(v) for k, v in state["backups"].items()},
                 "official_result_sha256": migration.digest(ROOT / "evaluation_v2_result_16f_b_twohop.json"),
                 "model_calls_in_post_run_audit": 0, "semantic_queries_in_post_run_audit": 0}
    save("corpus_twohop_integrity_16f_b.json", integrity)
    delta = {}
    for label, before, after in [("fail_to_pass", False, True), ("pass_to_fail", True, False),
                                 ("both_fail", False, False), ("both_pass", True, True)]:
        delta[label] = [r["id"] for r in rows if r["old_pass"] is before and r["new_pass"] is after]
    metrics = {key: {"16c": value, "16f_b": result["metrics"][key],
                     "delta_passed": result["metrics"][key]["passed"] - value["passed"]}
               for key, value in old["metrics"].items()}
    assert len(metrics) == 18
    calls = [c for r in rows for c in r["new_local_requests"]]
    truncations = []
    for r in rows:
        for i, call in enumerate(r["new_local_requests"]):
            if call.get("done_reason") == "length":
                # The saved baseline observer classifies rewriting; local receipts preserve raw phase.
                phase = r["new_calls"][i]["phase"] if i < len(r["new_calls"]) else call["phase"]
                truncations.append({"id": r["id"], "phase": phase, "budget": call["num_predict"], "eval_count": call["eval_count"]})
    gains = {r["id"]: [k for k, f in r["facts"].items() if not f["old_context_regex"] and f["new_context_regex"]]
             for r in rows}
    gains = {k: v for k, v in gains.items() if v}
    runtime_delta = [k for k in frozen["foundation_sha256"] if frozen["foundation_sha256"][k] != state["foundation_before"].get(k)]
    changed_tests = [k for k, v in frozen["test_sha256"].items() if v != state["tests_before"].get(k)]
    review = {"stage": "16F-B", "baseline": "16C", "official_result": "evaluation_v2_result_16f_b_twohop.json",
              "metrics": metrics, "case_delta": delta, "changed_cases": [r["id"] for r in changed],
              "unchanged_cases": [r["id"] for r in rows if not r["changed"]],
              "required_fact_context_gains_raw": gains,
              "all_primary_identical_to_16c": all(r["primary_equal"] for r in rows),
              "context_addition_cases": [r["id"] for r in rows if r["twohop_added_on_same_primary"]],
              "same_input_output_variations": [r["id"] for r in rows if r["generation_input_equal"] and (r["answer_changed"] or r["citation_changed"])],
              "group_membership_changes": {r["id"]: r["group_membership_changes_on_existing_chunks"] for r in rows if r["group_membership_changes_on_existing_chunks"]},
              "local_request_count_excluding_preflight": len(calls), "models_observed": sorted({c["model"] for c in calls}),
              "truncations": truncations, "verifier_verdicts": dict(Counter((r["new_verification"] or {}).get("verifier_verdict") for r in rows)),
              "manual_tag_cases": {tag: [r["id"] for r in changed if tag in manual[r["id"]]["tags"]]
                                   for tag in sorted({t for r in changed for t in manual[r["id"]]["tags"]})},
              "runtime_delta": runtime_delta, "test_files_changed_or_new": changed_tests,
              "manual_findings": {r["id"]: manual[r["id"]] for r in changed}, "integrity": current}
    review["old_truncations"] = [{"id": r["id"], "phase": c["phase"], "budget": c["budget"]}
                                 for r in rows for c in r["old_calls"] if "done_reason=length" in c.get("error", "")]
    review["truncation_counts"] = {"16c": dict(Counter(c["phase"] for c in review["old_truncations"])),
                                  "16f_b": dict(Counter(c["phase"] for c in truncations))}
    review["old_verifier_verdicts"] = dict(Counter((r["old_verification"] or {}).get("verifier_verdict") for r in rows))
    review["selector_fallback_cases"] = {label: [r["id"] for r in rows if (r[key] or {}).get("fallback_used")]
                                        for label, key in (("16c", "old_citation"), ("16f_b", "new_citation"))}
    review["elapsed_case_seconds"] = {"16c": round(sum(c["trace"]["elapsed_seconds"] for c in old["cases"]), 3),
                                      "16f_b": round(sum(c["trace"]["elapsed_seconds"] for c in result["cases"]), 3)}
    review["system_prompt_hashes_unchanged_by_case_phase"] = all(
        {(c["phase"], c["system_sha256"]) for c in r["new_calls"]}
        <= {(c["phase"], c["system_sha256"]) for c in r["old_calls"]} for r in rows)
    assert review["system_prompt_hashes_unchanged_by_case_phase"]
    save("evaluation_v2_review_16f_b_twohop.json", review)

    lines = []
    def add(s=""):
        lines.append(s)
    def ids(values):
        return ", ".join(f"`{short(v)}`" for v in values) or "—"
    def flag(v):
        return "ya" if v else "tidak"
    def metric(v):
        return f"{v['passed']}/{v['total']} ({100*v['rate']:.2f}%)" if v['rate'] is not None else "n/a"
    add("# Tahap 16F-B — Same-page two-hop context expansion")
    add()
    add(f"Satu benchmark resmi selesai: **{result['passed']}/55 ({100*result['passed']/55:.2f}%)**, dibandingkan **33/55 (60,00%)** pada 16C Full Qwen. Raw score memakai dataset/scorer lama tanpa koreksi manual. Seluruh 55 kasus dijalankan sekali; tidak ada tuning setelah hasil atau pengulangan untuk mencari skor.")
    add()
    add(f"Dimulai `{result['started_at']}`, selesai `{result['finished_at']}` (UTC). Status `{result['status']}`. Semua {len(calls)} request LLM benchmark (ditambah satu preflight) menuju Ollama lokal, model aktual `{', '.join(review['models_observed'])}`. Adapter Luna lama tetap ada tetapi tidak aktif; pemanggilan OpenAI diblokir oleh harness. Embedding tetap lokal dan tidak ada re-index.")
    add()
    add("## Perubahan exact dan konfigurasi beku")
    add()
    before = (ROOT / "diagnostics/16f_b/context_expansion_before.py").read_text(encoding="utf-8").splitlines()
    after = (ROOT / "context_expansion.py").read_text(encoding="utf-8").splitlines()
    add("```diff\n" + "\n".join(difflib.unified_diff(before, after, fromfile="context_expansion.py (16C)", tofile="context_expansion.py (16F-B)", lineterm="")) + "\n```")
    add()
    add("±1 diselesaikan lebih dulu dengan prioritas lama, kemudian ±2 dihitung dari setiap primary seed asli. Kandidat tetap harus memiliki source_file dan page_number yang sama dengan seed; tidak ada traversal halaman, file, semantic query baru, atau ekspansi rekursif. Deduplikasi ID, validasi metadata, provenance, dan pengurutan akhir (file, halaman, chunk, ID) memakai algoritma lama. Parent IDs dapat bertambah bila kandidat kini memenuhi hubungan ±2; audit di bawah memeriksa dampaknya pada topic groups.")
    add()
    add("Top K dasar **3** per retrieval/sub-query, maksimum **16 chunks / 10.000 karakter** tetap. Generator/rewriter/verifier/selector seluruhnya **qwen3:4b-instruct**, temperature **0**, think **false**. Budget generation tetap 256/384/512 sesuai trigger lama, rewrite 256, verifier 192, selector 256. Prompt, trigger, fallback, validasi, excerpt 350, schema citation, router, chunking, embeddings, scorer, corpus dan frontend tidak diubah. System prompt hash untuk setiap phase/case yang dipanggil cocok dengan 16C; default runtime model tetap Qwen.")
    add()
    add("Freeze sebelum benchmark: [preflight](corpus_twohop_preflight_16f_b.json), [manifest](corpus_twohop_manifest_16f_b.json), [test receipt](corpus_twohop_tests_16f_b.json), [local preflight](corpus_twohop_local_preflight_16f_b.json). Manifest baru tidak menggantikan manifest historis. Tag/digest model aktual tersimpan di local preflight; satu probe generation menghasilkan `OK` dan probe embedding berdimensi 1024.")
    add()
    add("## Automated tests")
    add()
    add("**327 PASS, 0 FAIL**: 303 Python unittest, 19 Node frontend, dan 5 mock transport lama. Sebanyak 11 test baru meliputi delapan test expansion dan tiga guard runner. Cakupan: ±2 same-page, penolakan beda file/halaman dan metadata palsu, deduplikasi, provenance multi-seed, order deterministik terhadap urutan collection, prioritas ±1/caps, chunk tepi/tetangga tidak ada/context kosong; runner tidak live tanpa flag, menolak overwrite, dan membedakan length quality failure dari infrastruktur.")
    add()
    add("Test historis yang mengunci hash lama disesuaikan agar mengizinkan persis delta expansion yang disetujui, sambil memastikan semua hash komponen lain sama. Lima kegagalan awal adalah ekspektasi snapshot hash, kemudian seluruh suite di atas lulus sebelum freeze. Guard historis produksi tidak dilonggarkan. Log: `.qa_16f_b_tests.log`. Command: `python -m unittest discover -q`; `node --test test_frontend_history.cjs test_frontend_documents.cjs`; `python diagnostics/test_json_transport_candidate.py`.")
    add()
    add("## Seluruh metric resmi")
    add()
    add("| Metric | 16C ±1 | 16F-B ±2 | Δ jumlah lulus |\n|---|---:|---:|---:|")
    for key, m in metrics.items():
        add(f"| {key} | {metric(m['16c'])} | {metric(m['16f_b'])} | {m['delta_passed']:+d} |")
    add()
    add("Denominator mengikuti scorer beku; retrieval/citation/factual tidak memakai keenam kasus not-found/overview. Metric per kategori tidak setara dengan overall pass: satu kasus dapat lulus fakta tetapi gagal citation. Hasil lengkap: [official JSON](evaluation_v2_result_16f_b_twohop.json), [review JSON](evaluation_v2_review_16f_b_twohop.json).")
    add()
    add("## Per-case delta")
    add()
    for label, cases in delta.items():
        add(f"- **{label} ({len(cases)})**: " + (", ".join(cases) or "tidak ada") + ".")
    add()
    add(f"Primary IDs sama dengan 16C pada seluruh {len(rows)} kasus. Sebanyak {len(review['context_addition_cases'])} kasus mendapat tambahan context; {len(changed)} kasus berubah pada context, string input generation, answer, citation atau pass/fail. Kasus tanpa perubahan: " + ", ".join(review["unchanged_cases"]) + ".")
    add()
    add("## Audit target XD01 dan FP02")
    add()
    for case_id in ("XD01", "FP02"):
        r = next(x for x in rows if x["id"] == case_id)
        add(f"### {case_id}")
        add()
        add(manual[case_id]["finding"])
        add()
        add(f"Context {r['old_context_characters']} → {r['new_context_characters']} karakter; tambahan: {ids(r['twohop_added_on_same_primary'])}.")
        add()
        add("Jawaban 16C:\n\n> " + r["old_answer"].replace("\n", "\n> "))
        add()
        add("Jawaban 16F-B:\n\n> " + r["new_answer"].replace("\n", "\n> "))
        add()
        add("Citation baru:")
        add()
        for s in r["new_sources"]:
            add(f"- `{short(s['evidence_id'])}`: " + s["excerpt"].replace("\n", " "))
        add()
    add("## Context delta: seluruh kasus yang berubah")
    add()
    add("Notasi `NN:page:chunk` adalah singkatan ID deterministik `source_file|page_number|chunk_number`; prefix NN unik pada corpus. Semua ID lengkap, primary lama/baru, context, full answers, excerpts, provenance, input comparison, dan per-fact regex tersimpan di [context delta JSON](diagnostics/context_delta_16f_b.json).")
    add()
    for file in sorted(frozen["pdf_hashes"]):
        add(f"- `{file[:2]}` = `{file}`")
    add()
    add("Untuk isolasi sebab, helper memutar ulang algoritma ±1 lama pada primary yang benar-benar dipakai run baru, menggunakan snapshot 80 chunk di memori; tidak memanggil embedding, retrieval semantic atau LLM. Context ±2 hasil replay harus persis sama dengan trace resmi. Daftar tambahan di bawah adalah selisih terkontrol ini. Semua context lama harus tetap menjadi subset; tidak ada chunk lama yang dibuang.")
    add()
    for r in changed:
        case_id = r["id"]
        add(f"### {case_id} — {'PASS' if r['old_pass'] else 'FAIL'} → {'PASS' if r['new_pass'] else 'FAIL'}")
        add()
        add(f"Pertanyaan: {r['question']}")
        add()
        add(f"- Primary lama: {ids(r['old_primary_ids'])}. Primary baru sama: {flag(r['primary_equal'])}.")
        add(f"- Context lama: {ids(r['old_context_ids'])}.")
        add(f"- Context baru: {ids(r['new_context_ids'])}.")
        add(f"- Tambahan ±2: {ids(r['twohop_added_on_same_primary'])}; removed: {ids(r['removed_context_ids'])}.")
        gain = gains.get(case_id, [])
        add(f"- Required fact baru menurut regex scorer: {', '.join(gain) or 'tidak ada'}. Ini indikator raw; interpretasi semantik ada di catatan berikut.")
        add(f"- Answer berubah: {flag(r['answer_changed'])} ({r['old_answer_characters']} → {r['new_answer_characters']} karakter). Citation berubah: {flag(r['citation_changed'])}; ID lama {ids([s['evidence_id'] for s in r['old_sources'] if s.get('evidence_id')])}; baru {ids([s['evidence_id'] for s in r['new_sources'] if s.get('evidence_id')])}.")
        add(f"- String input generation sama: {('tidak tersedia karena generation gagal' if r['generation_input_equal'] is None else flag(r['generation_input_equal']))}. Context text {r['old_context_characters']} → {r['new_context_characters']} karakter; group membership existing chunks: {json.dumps(r['group_membership_changes_on_existing_chunks'], ensure_ascii=False)}.")
        add(f"- Check gagal lama: {', '.join(r['old_failed_checks']) or '—'}; baru: {', '.join(r['new_failed_checks']) or '—'}.")
        for label, key in (("16C", "old_citation"), ("16F-B", "new_citation")):
            citation = r[key] or {}
            add(f"- Citation {label}: fallback {flag(citation.get('fallback_used'))}; alasan: {citation.get('error') or '—'}.")
        add()
        add("**Manfaat/noise dan collateral:** " + manual[case_id]["finding"])
        add()
    add("## Collateral damage dan batas atribusi")
    add()
    add("Terdapat manfaat akses context yang nyata pada FP02 dan XD01. Pada XD04, tambahan canonical source memperbaiki kecocokan gold-source regex, tetapi aturan tender yang setara sudah ada dari file 06. Di kasus lain, tambahan sering tidak relevan langsung dengan pertanyaan. PASS gain MT02 adalah perubahan citation pada fakta yang sudah tersedia. Satu run historis vs satu run baru tidak membuktikan stabilitas statistik atau semua perubahan output disebabkan two-hop.")
    add()
    add("- **Verbosity/klaim tambahan:** PR02 mengulang jawaban; SF03 lebih panjang tanpa kanal eksplisit; CP03 mengulang approval. Klaim tambahan yang didukung tetapi tidak perlu muncul pada FP03/FP04, dengan FP03 tidak mendapat tambahan context sama sekali.")
    add("- **Klaim tidak didukung atau scope keliru:** CP02 mengubah penyerahan bukti menjadi konfirmasi transaksi; XD01 menambah larangan menghapus akun; XD03 mengubah threshold suspend menjadi kewajiban rekonsiliasi 10 hari. Generalisasi lokasi pada MT02/CP03 sudah ada pada 16C, jadi bukan regresi baru akibat two-hop.")
    add("- **Omission walau context ada:** PR03 kehilangan wipe, XD01 kehilangan registrasi/MFA/VPN, XD04 kehilangan definisi pengadaan. Verifier pass/invalid tidak memperbaikinya. Tidak ada kasus raw PASS → FAIL, tetapi ini kerusakan parsial yang tidak tampak dari overall pass rate saja.")
    add("- **Verifier false criticism/overreach:** XD02 menolak threshold yang cukup hanya karena nominal literal tidak ada; output error gagal schema sehingga draft dipertahankan. FP03 meminta detail transaksi besar yang tidak diperlukan, lalu revision membuang koreksi premis; context dan input generation tidak berubah sehingga tidak diklaim sebagai akibat two-hop.")
    add("- **Citation kurang relevan/window:** XD01 tidak memilih chunk preservasi baru; XD04 melewatkan canonical tender; MT03 melewatkan bukti asli/digital; XD03 memakai lead time perjalanan untuk pembahasan rekonsiliasi. CP02 memilih chunk benar tetapi excerpt 350 karakter tetap meleset. Citation tambahan MT04/EX04/EX05 dapat menurunkan raw score walau sebagian mendukung klaim tambahan.")
    add()
    add(f"Kasus dengan input generation sama tetapi answer/citation berubah: {', '.join(review['same_input_output_variations']) or 'tidak ada'}. Hal ini memperlihatkan variasi downstream walaupun temperature 0, dan tidak boleh disebut context gain. Perubahan topic-group untuk existing chunks: `{json.dumps(review['group_membership_changes'], ensure_ascii=False)}`.")
    add()
    add("### Truncation dan fallback")
    add()
    add("| Phase | 16C length | 16F-B length |\n|---|---:|---:|")
    for phase in ("generation", "verifier", "evidence"):
        add(f"| {phase} | {review['truncation_counts']['16c'].get(phase, 0)} | {review['truncation_counts']['16f_b'].get(phase, 0)} |")
    add()
    add(f"Total call yang mencapai length naik dari {len(review['old_truncations'])} menjadi {len(truncations)}. Verifier invalid naik dari {review['old_verifier_verdicts'].get('invalid', 0)} menjadi {review['verifier_verdicts'].get('invalid', 0)} kasus; evidence fallback dari {len(review['selector_fallback_cases']['16c'])} menjadi {len(review['selector_fallback_cases']['16f_b'])} kasus (termasuk validasi non-length). Ini collateral operasional yang nyata walaupun tidak ada raw PASS → FAIL.")
    add()
    add("**MT02 lulus melalui evidence fallback**, setelah selector LLM mencapai length 256. Jadi dua source baru yang lulus bukan bukti selector LLM menjadi lebih baik. FP02 berbeda: selector berhenti normal dan memilih chunk baru yang benar. Seluruh per-case audit mencatat apakah citation berasal dari selector normal atau fallback.")
    add()
    add("| Kasus | Phase | Budget | eval_count |\n|---|---|---:|---:|")
    for event in truncations:
        add(f"| {event['id']} | {event['phase']} | {event['budget']} | {event['eval_count']} |")
    add()
    add("Daftar ini berasal dari receipt actual Ollama done_reason=length, bukan dugaan dari panjang jawaban. CP04 adalah quality failure generation dan tetap dinilai FAIL seperti baseline; auxiliary verifier/selector yang invalid memakai fallback lama. Tidak ada penambahan budget atau retry setelah melihat hasil. Count request per phase untuk rewriting mengikuti trace observer lama; raw receipt ContextVar pada rewriter dapat bertuliskan generation, sehingga klasifikasi phase dibaca dari urutan generation_calls. CI03 mendapat tindakan wipe yang benar dari chunk baru, tetapi citation terpilih belum memuat tindakan tambahan itu; raw PASS tidak memeriksa seluruh klaim tambahan. TS01 justru kehilangan wipe yang sebelumnya disebut, meskipun raw PASS tetap.")
    add()
    add(f"Jumlah elapsed per kasus naik {review['elapsed_case_seconds']['16c']} → {review['elapsed_case_seconds']['16f_b']} detik; ini observasi satu run, bukan pengukuran latency terkontrol. Tambahan context/format output dapat meningkatkan beban token, tetapi sebab setiap variasi downstream tidak dapat diisolasi secara statistik dari dua run historis.")
    add()
    add("## Manual audit keterbatasan evaluator (score tidak diubah)")
    add()
    add("EX03 mengikuti catatan pengecualian pelatihan, tetapi rubric mensyaratkan kata HR dari ketentuan tabel; jawaban tidak menyebut otoritas tersebut. Ini kombinasi cakupan jawaban dan rubric, bukan semata-mata scorer salah. EX04 benar menolak hadiah tender, namun tidak mengeja aturan umum >Rp500 ribu dan beberapa excerpt ditolak. PR05/EX05 off_assets dapat false positive karena kata aset dan hari terakhir muncul di klaim terpisah, padahal batas normal tidak masuk context. MT02/CP03 raw PASS masih menyisakan generalisasi scope. Citation scorer meminta setiap excerpt cocok dengan gold yang ditegaskan dan dapat menolak sumber sah untuk klaim tambahan; excerpt pendek juga bisa kehilangan definisi walau chunk lengkap tersedia. Tidak ada regex, allowed source, rubric atau score yang diperbaiki untuk laporan ini.")
    add()
    add("## Corpus dan integrity setelah benchmark")
    add()
    add("Semua pemeriksaan post-run lulus: database logical fingerprint, PDF, hasil/manifest historis, backup, foundation runtime, tests, harness, dataset, scorer dan kecocokan manifest beku. [Receipt integrity](corpus_twohop_integrity_16f_b.json) memuat seluruh hash dan protected files. Fingerprint ini mencakup ID, dokumen, metadata dan embeddings; bukan sekadar hitungan record.")
    add()
    kb = frozen["knowledge_base"]
    add(f"Corpus tetap **10 PDF / 40 halaman / {kb['record_count']} records / {kb['embedding_count']} embeddings / {kb['dimensions']} dimensi / {kb['unique_ids']} ID unik**, delapan chunk per PDF. Tidak ada file/index baru, re-index, query ingestion atau perubahan PDF.")
    add()
    add(f"- DB SHA-256: `{kb['sha256']}`.")
    add(f"- Dataset SHA-256: `{frozen['dataset_sha256']}`.")
    add(f"- Scorer SHA-256: `{frozen['scorer_sha256']}`.")
    add()
    add("| PDF | SHA-256 sebelum = sesudah |\n|---|---|")
    for file, digest in frozen["pdf_hashes"].items():
        add(f"| {file} | `{digest}` |")
    add()
    add("Hasil 16B/16C/16D/16E dan laporan/manifest lama tetap identik. Kedua backup corpus juga identik byte per file. .env hanya di-hash, tidak ditampilkan atau diubah. Fingerprint runtime hanya berbeda pada context_expansion.py; adapter provider dari tahap lama tetap sama dan nonaktif dalam Full Qwen.")
    add()
    add("## File dibuat/diubah")
    add()
    add("- Produksi: `context_expansion.py` saja, diff exact di atas.")
    add("- Test baru: `test_twohop_expansion.py`; test lama diperbarui hanya untuk ekspektasi tetangga/hash delta yang diizinkan: " + ", ".join(f"`{p}`" for p in changed_tests if p != "test_twohop_expansion.py") + ".")
    add("- Harness beku: `diagnostics/16f_b/prepare.py`, `validate.py`, `evaluate.py`, dan salinan `context_expansion_before.py`.")
    add("- Artifact baru: `corpus_twohop_preflight_16f_b.json`, `corpus_twohop_manifest_16f_b.json`, `corpus_twohop_tests_16f_b.json`, `corpus_twohop_local_preflight_16f_b.json`, `corpus_twohop_integrity_16f_b.json`, hasil/review 16F-B, dan `.qa_16f_b_tests.log`.")
    add("- Audit offline: `diagnostics/audit_twohop_16f_b.py`, `diagnostics/report_twohop_16f_b.py`, `diagnostics/context_delta_16f_b.json`, `diagnostics/manual_audit_16f_b.json`, serta laporan ini. Tidak memanggil model atau menjalankan benchmark baru.")
    add()
    add("## Rekomendasi")
    add()
    add("**Layak dipertahankan sebagai kandidat perbaikan jangkauan context, tetapi belum layak dinyatakan sebagai konfigurasi yang lebih stabil secara keseluruhan.** FP02 menunjukkan manfaat end-to-end yang dapat ditelusuri; XD01 memperoleh fakta baru walau output belum lengkap. Tidak ada regresi raw PASS → FAIL, namun evidence length naik 4 → 13, verifier length 1 → 4, dan gain MT02 justru berasal dari fallback. Tambahan context juga menimbulkan noise, omission dan wording yang tidak didukung. Manfaat +2 raw pass tidak boleh menutupi collateral ini. Kode ±2 dibiarkan persis pada kondisi beku yang diuji; tidak ada rollback otomatis, perubahan lanjutan atau benchmark ulang. Promosi sebagai default stabil memerlukan keputusan berikutnya dari pengguna, bukan tuning dalam tahap ini.")
    add()
    add("Audit bersifat pembacaan artifact dan replay expansion di memori. Runtime/test/harness tetap sama seperti manifest yang dibekukan sebelum run. Skor resmi tidak dikoreksi oleh penilaian manual.")
    report_text = "\n".join(lines) + "\n"
    (ROOT / "CONTEXT_EXPANSION_16F_B.md").write_text(report_text, encoding="utf-8")
    assert len({c["id"] for c in result["cases"]}) == 55
    assert runtime_delta == ["context_expansion.py"]
    assert all(r["primary_equal"] and not r["removed_context_ids"] for r in rows)
    assert all(f"### {r['id']} —" in report_text for r in changed)
    assert all((ROOT / target).is_file() for target in re.findall(r"\]\(([^)]+)\)", report_text))
    print(json.dumps({"status": result["status"], "passed": result["passed"], "total": 55,
                      "fail_to_pass": delta["fail_to_pass"], "pass_to_fail": delta["pass_to_fail"],
                      "changed_case_audits": len(changed), "metrics": len(metrics),
                      "context_addition_cases": len(review["context_addition_cases"]), "gains": gains,
                      "truncation_counts": review["truncation_counts"], "report_local_links_valid": True,
                      "integrity": current}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
