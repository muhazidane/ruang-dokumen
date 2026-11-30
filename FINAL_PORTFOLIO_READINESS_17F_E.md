# Tahap 17F-E — Final Portfolio Demo Readiness

Tanggal: **22 Oktober 2026, Asia/Jakarta**. Target tetap **local portfolio/demo**. Status: dokumentasi, helper startup, offline smoke dan audit integritas selesai; tidak ada fitur produk baru/deployment.

## 1. Final project status

Ruang Dokumen menyediakan chat terhadap PDF kebijakan latihan dengan Qwen/Ollama, persistent Chroma, FastAPI, citation PDF, percakapan browser-local, administrasi dokumen bertoken, safe error/retry, serta diagnostics/explainability opsional. Tahap ini mempertahankan seluruh runtime dan UI produksi byte-identical.

**554 PASS, 0 FAIL** adalah hasil regression terakhir 17F-D: 424 Python + 125 frontend + 5 transport. Pada 17F-E tidak mengulang full suite hanya untuk menambah angka. Smoke terpisah lulus 8 pemeriksaan Python + 125 tes frontend existing + syntax empat asset JS; ini bukan benchmark kualitas model.

## 2. Portfolio positioning

Deskripsi utama: “Ruang Dokumen adalah chatbot RAG lokal untuk bertanya terhadap dokumen PDF, dengan jawaban Bahasa Indonesia dan rujukan yang dapat dibuka pada PDF asli.”

Tidak mengklaim production/enterprise-ready, zero hallucination atau fully private. Corpus adalah dokumen simulasi perusahaan fiktif, bukan kebijakan rahasia perusahaan nyata. Source clone saja belum memuat semua prasyarat model/index yang mutable.

## 3. Documentation added

| File | Tujuan |
|---|---|
| [README.md](README.md) | Ringkasan, fitur aktual, diagram ASCII, RAG flow, stack, setup Windows, run/use/admin/diagnostics/testing, quality dan batasan |
| [DEMO_GUIDE.md](DEMO_GUIDE.md) | Tujuh skenario berbasis corpus/dataset, urutan presentasi, fixture tanpa inference, troubleshooting/checklist |
| [PORTFOLIO_NOTES.md](PORTFOLIO_NOTES.md) | Penjelasan keputusan teknis, verifier/evidence, tantangan, quality journey, limitation dan future work |
| [SCREENSHOTS.md](SCREENSHOTS.md) | Tujuh gambar existing, tujuan/asal/label fixture dan batas bukti |
| [.env.example](.env.example) | Konfigurasi lokal aktual dengan token kosong, diagnostics off dan origin loopback |
| Report ini | Ringkasan perubahan, bukti, audit, checklist dan stop condition |

Link file lokal pada dokumentasi baru diperiksa otomatis. Report historis, dataset dan hasil evaluasi tidak ditulis ulang.

## 4. Startup experience

Helper baru [run_local_demo.ps1](run_local_demo.ps1) menggunakan `.venv/Scripts/python.exe` default (atau `-Python` path eksplisit), root project dari `$PSScriptRoot`, satu worker, bind **127.0.0.1:8000**, tanpa trusted proxy/reload. Tidak memerlukan administrator atau mengubah execution policy.

```powershell
.\run_local_demo.ps1
.\run_local_demo.ps1 -Diagnostics
.\run_local_demo.ps1 -CheckOnly -OfflineCheck
```

[Preflight](diagnostics/local_demo_preflight_17f_e.py) memeriksa dependency/config, direktori PDF, keberadaan `chroma.sqlite3`, origin browser dan target Ollama loopback. Cek normal boleh GET metadata `/api/tags` timeout 3 detik/batas 1 MiB; **bukan inference**. Status daemon/model belum siap menjadi catatan, bukan alasan mematikan liveness. Tidak membuka SDK Chroma untuk preflight atau membuat index kosong. File DB ada tidak membuktikan koleksi valid.

`-OfflineCheck` hanya bersama `-CheckOnly`, tanpa network/server. Diagnostics default off meskipun `.env` berisi true; hanya `-Diagnostics` mengaktifkannya selama helper berjalan. Environment proses dipulihkan pada finally. `.env` existing tidak diubah. Environment shell tetap lebih tinggi prioritasnya daripada `.env`; helper hanya mengatur opt-in diagnostics.

Script tidak install/download, mengubah konfigurasi sistem/corpus, menjalankan benchmark, membuka browser, atau menyalakan/mematikan Ollama. Readiness dan actual chat belum diuji live pada tahap ini. Command Uvicorn langsung tersedia bila script dibatasi kebijakan PowerShell.

Setup baru memerlukan dua hal yang **belum dibundel otomatis**: artefak exact `qwen3:4b-instruct` (tag lokal tidak diasumsikan tersedia di registry publik) dan pasangan PDF/index yang cocok. README menjelaskan batas ini; tidak membuat model alias/fallback atau reindex diam-diam.

## 5. Architecture documentation

README memakai actual architecture: browser → FastAPI → optional rewrite → rule-based router → embedding → Chroma retrieval → same-page expansion ±2 → draft → conditional verifier → optional satu revision → evidence selector/fallback → final answer/citation. Overview adalah jalur katalog deterministik, bukan generation biasa.

Dokumen juga menjelaskan document lifecycle terpisah dan diagnostics metadata. Tidak menambahkan classifier, database percakapan, endpoint streaming, worker, queue atau komponen fiktif.

## 6. Demo scenarios

Tujuh skenario: factual cuti (SF01), prosedur reimbursement (PR02), comparison reimbursement/corporate card (CP02), exception perjalanan internasional (EX01), multi-topic promosi/pelatihan (MT01), follow-up reimbursement/percakapan terpisah, dan citation/explainability terhadap jawaban baru.

Pertanyaan benchmark disalin sebagai **input demo**, bukan hasil yang di-hardcode. CP02 yang sulit tidak dipromosikan sebagai pasti benar. Pengguna diminta memeriksa PDF dan output aktual. Tidak ada skenario yang dijalankan dengan model pada 17F-E.

Fixture server existing port8893 menjadi opsi demo UI tanpa Ollama: jawaban/katalog/mutation/diagnostics sintetis, PDF fixture kosong. Ini bukan bukti ingestion/retrieval/kebenaran model. Mutation terhadap corpus benchmark tidak menjadi langkah demo; pakai fixture atau pasangan storage disposable offline bila dibutuhkan nanti.

## 7. Interview/talk-track notes

Catatan menjelaskan masalah pencarian kebijakan PDF, alasan RAG/FastAPI/Chroma/Qwen, workflow retrieval/QC/evidence, pilihan vanilla frontend, state browser, safe error, dan keterbatasan. Menekankan bahwa citation/verifier membantu pemeriksaan, bukan jaminan benar. Future ideas ditandai belum diimplementasikan; tidak menulis pengalaman/hasil interview palsu.

## 8. Screenshot selection

Tujuh gambar existing dipilih untuk main chat, answer/citation, conversation management, document admin, explainability, token budget dan mobile. Semua dipertahankan di `diagnostics/`, tidak dibuat copy atau snapshot live baru. Tujuh gambar terpilih ditinjau visual; hash/PNG dimensions dicatat dalam receipt.

- 17F-B/17F-C: fixture QA iterasi lama; belum memiliki panel 17F-D.
- 17F-D: metadata, token, timing dan jawaban **fixture/demo**, bukan measured runtime.
- Screenshot admin: field credential kosong dan file dipilih; tidak mengklaim upload/indexing berhasil.

Galeri memiliki label di dekat gambar/tautan. Tidak mengklaim PDF viewer native telah diverifikasi ulang atau data fixture adalah dokumen asli.

## 9. Repository cleanup findings

Audit menemukan root berisi modul/tests, banyak report/JSON historis, 36 log `.qa_*`, satu PDF latihan root legacy di luar folder aktif, dua folder backup Chroma, cache Python, dan berkas editor. Tidak ada pemindahan/penghapusan massal. Tidak ada repository `.git` pada workspace ini; tidak mengklaim memeriksa commit history atau index Git.

| Kelas | Contoh | Keputusan |
|---|---|---|
| **KEEP** | Source/test, requirements, frontend, PDF latihan aktif, evaluation cases/results/manifests, report historis, diagnostic receipts, screenshot berlabel | Tetap di tempat; bukti evaluasi penting tidak di-ignore massal |
| **ARCHIVE** (kandidat, belum dilakukan) | Laporan/QA/manifest tahap lama, dua backup `chroma_data_backup_*`, PDF root legacy | Boleh diorganisasi nanti setelah semua referensi/history ditinjau; saat ini tetap utuh |
| **IGNORE** | `.env`, `.env.*` kecuali template; `.venv/`, cache Python, mutable `chroma_data/`, backup Chroma lokal, `.qa_*.log`, temp/OS files | Aturan [.gitignore](.gitignore) ditambah; file yang sudah ada tidak dihapus |
| **OPTIONAL CLEANUP** | `__pycache__`, temp yang terkonfirmasi tak dipakai, setting editor pribadi | Tidak dieksekusi; jangan menghapus log/evidence hanya karena generated |

Folder `diagnostics/` dan `evaluation_*.json` tetap terlihat agar evidence dapat dipilih untuk portfolio. Byte database tidak layak diperlakukan sebagai source; distribusi snapshot berpasangan perlu proses terpisah. Gitignore bukan penghapusan credential dari history bila repository diinisialisasi/disalin kelak.

## 10. Secret audit

- `.env` ignored dan hash tetap sama; `.env.example` kosong untuk admin token, tanpa API key.
- Nilai credential terkonfigurasi dari `.env`/environment diperiksa terhadap file di luar `.env`, termasuk UTF-8/UTF-16 dan byte file binary: **0 match**. Nilai secret tidak dicetak/disalin ke report.
- Semua frontend/backend existing byte-identical: tidak ada perubahan penyimpanan token. Admin credential tetap memori tab/header mutation, tidak masuk conversation/diagnostics.
- Tujuh screenshot terpilih ditinjau visual; field token kosong/tidak tampak, tidak ada secret yang terlihat. Tidak melakukan OCR seluruh gambar historis; scan byte tidak membuktikan ketiadaan teks yang dirasterisasi pada semua gambar.
- Docs baru diperiksa untuk pola key hardcoded dan link lokal. Tidak ada actual API key pada materi portfolio baru. Historical fixtures berisi string token sintetis untuk negative tests; bukan credential runtime.

Ini audit terbatas nilai secret terkonfigurasi dan materi terpilih, bukan sertifikasi seluruh repo/dependency/history bebas secret. Tidak ada `.git`, maka istilah “no secret committed” tetap checklist operator sebelum publikasi.

## 11. Final tests / smoke results

| Pemeriksaan | Hasil | Scope |
|---|---|---|
| Regression terakhir 17F-D | **554 PASS, 0 FAIL** | 424 Python +125 frontend +5 transport; receipt historis tidak ditimpa |
| Smoke Python 17F-E | **8 PASS, 0 FAIL** | Import API, /health/frontend assets, mocked RAG/citation/ID, registry mock, preflight offline/down/model/host/origin/storage, helper guard |
| Existing frontend fixtures | **125 PASS, 0 FAIL** | Conversation persistence/retry/admin/document UX dan explainability pass/revise/fallback/mismatch/storage/safe error |
| JavaScript syntax | **4 PASS** | app/conversations/documents/explainability |
| PowerShell parser | **0 parse errors** | run_local_demo.ps1 |
| Actual helper check-only | **PASS** | Offline default diagnostics off; opt-in diagnostics on; caller environment restored |
| Hash/KB/docs audit | **PASS** | Hanya `.gitignore` berubah dari file preexisting; source/frontend/tests/.env/hasil lama identik; logical read hanya copy |

Smoke memblokir service network transport dan active PersistentClient; internal socketpair Windows untuk in-process TestClient tetap diizinkan. Percobaan guard socket yang terlalu luas sempat memblokir mekanisme internal tersebut; diperbaiki pada helper smoke baru, tanpa perubahan runtime. Hasil akhir lulus. Tidak ada server aplikasi/QA yang dibiarkan berjalan; hanya request in-process dan file check.

Receipt: [smoke](diagnostics/portfolio_17f_e_smoke.json), [validasi](diagnostics/portfolio_17f_e_validation.json), [log Python](diagnostics/portfolio_17f_e_python_smoke.log), [log frontend](diagnostics/portfolio_17f_e_frontend_smoke.log), [startup offline](diagnostics/portfolio_17f_e_startup_smoke.log), [startup diagnostics offline](diagnostics/portfolio_17f_e_startup_diagnostics_smoke.log). Jangan menjumlahkan smoke yang mengulang fixture sebagai quality score baru.

## 12. Current quality evidence

| Tahap / artefak existing | Pass | Interpretasi |
|---|---:|---|
| [16B](evaluation_v2_result_16b.json) | 29/55 — 52,73% | Corpus V2 baseline |
| [16C](evaluation_v2_result_16c.json) | 33/55 — 60,00% | Smart chunking historis |
| [16D](evaluation_v2_result_16d_luna.json) | 39/55 — 70,91% | **Best experimental**, Luna generator-only |
| [16E](evaluation_v2_result_16e_full_luna.json) | 38/55 — 69,09% | Full Luna comparison |
| [16F-B](evaluation_v2_result_16f_b_twohop.json) | 35/55 — 63,64% | Stronger historical Qwen config, expansion ±2 |
| [17C-1](evaluation_v2_result_17c1_adaptive_budget.json) | **34/55 — 61,82%** | **Skor artefak current Qwen runtime**, adaptive budget dipertahankan sebagai product capability |

Semua status artefak complete, denominator55, file/hash historis tetap. Tidak menjalankan benchmark baru atau mengubah hasil/scorer/dataset. Batas retrieval/evaluator masih berlaku. Perubahan portfolio tidak diklaim meningkatkan kualitas jawaban.

## 13. Known limitations

Local demo, default satu active chat; hardware/CPU memengaruhi latency. Metadata tags tidak membuktikan VRAM/load/inference. Timeout300detik per call bukan total request deadline. Tidak ada token streaming, OCR, multi-user auth, cloud sync, persistent diagnostic traces atau versi PDF historis. Browser-local history dapat hilang/terpotong; metadata diagnostics hanya last-chat global, binding hilang setelah reload dan runtime snapshot di-cache. Shared admin token bukan user account; read/chat/PDF tidak terlindungi multi-tenant ACL. Verifier/evidence dan evaluator bisa gagal. Corpus simulasi tidak mewakili semua dokumen nyata.

Setup mesin baru belum fully self-contained: perlu distribusi model exact dan pasangan index/PDF. Tidak mengklaim fully private seluruh dependency; tidak ada API cloud yang dipakai oleh runtime default, tetapi artefak eksperimen cloud historis/dependency tetap ada.

## 14. Future improvements

Belum diimplementasikan: retrieval/reranker berbasis failure analysis, evaluator refinement, model stronger setelah evaluasi, OCR, multi-user auth, trace persisten dan opsi deployment. Tidak ada perubahan tersebut di 17F-E. Project tetap lokal; tidak membuat VPS, domain, Docker, cloud account atau paid service.

## 15. Files changed

**Existing berubah:** hanya `.gitignore`.

**File baru:** README.md, DEMO_GUIDE.md, PORTFOLIO_NOTES.md, SCREENSHOTS.md, .env.example, run_local_demo.ps1, report ini; helper `diagnostics/local_demo_preflight_17f_e.py`, `diagnostics/inspect_portfolio_17f_e.py`, `diagnostics/smoke_portfolio_17f_e.py`, `diagnostics/check_portfolio_17f_e.py`; snapshot/receipt/log berawalan `portfolio_17f_e_`.

Tidak mengubah `api.py`, `rag_chat.py`, model/provider runtime, prompts, router/rewriter, verifier/revision/evidence/citation, chunking/ingestion, frontend, test existing, diagnostics schema, requirements, `.env`, database atau dokumen aktif.

## 16. RAG / database integrity

Snapshot SHA256 sebelum pekerjaan dibandingkan dengan akhir untuk semua file preexisting yang diproteksi. Seluruh file aktif PDF dan Chroma **byte-identical**, tanpa tambahan/penghapusan. SDK Chroma hanya dibuka pada temporary copy, dengan telemetry nonaktif; `scan_documents` pada copy memakai aturan chunking existing tanpa embedding/reindex.

Hasil tetap: **10 PDF, 40 halaman, 80 records, 80 embeddings, 80 unique IDs, dimensi1024**; text/metadata/ID dan fresh chunk match tetap. Logical fingerprint:

```text
0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683
```

Generation `qwen3:4b-instruct`, embedding `qwen3-embedding:0.6b`, budget384/768/1024, auxiliary256/192/256, TopK3 dan expansion±2 tetap. **0 live AI calls, 0 benchmark, 0 reindex, 0 mutation KB, 0 deployment**.

## 17. Final portfolio checklist

Selesai pada tahap ini:

- [x] README, architecture/flow, setup/use/test, limitation/disclaimer tersedia.
- [x] Panduan tujuh skenario + interview notes + galeri berlabel fixture.
- [x] Template env aman dan helper loopback opt-in diagnostics.
- [x] Mock/offline smoke, secret scan terbatas dan integritas data lulus.
- [x] Corpus/index/code/history artefak existing dipertahankan; tidak ada cleanup destruktif.

Pre-demo/pre-publication operator (belum diklaim live lulus di 17F-E):

- [ ] Ollama installed/running dan kedua model exact tersedia pada mesin demo.
- [ ] Venv/requirements dan `.env` telah dikonfigurasi untuk mesin demo.
- [ ] Pasangan corpus/index tersedia dan app benar-benar starts lewat helper.
- [ ] Chat dengan inference nyata bekerja; jawaban dibandingkan dengan PDF sumber.
- [ ] Citation opens PDF/halaman, conversations/reload dan diagnostics opt-in berfungsi pada browser demo.
- [ ] Token admin tidak tertangkap screenshot/log dan corpus aktif tidak dimutasi untuk demo.
- [ ] Sebelum repository dipublikasikan: tinjau file yang akan di-stage, tidak ada secret committed, index/backup pribadi tidak terikut.

**STOP 17F-E.** Tidak ada fitur lanjutan atau deployment yang dimulai. Tunggu scope/persetujuan berikutnya.
