# Tahap 16E — Full Luna, hasil resmi setelah perbaikan transport

Benchmark baru selesai pada 21 Oktober 2026: **38/55 (69.09%)**. Semua 55 kasus dijalankan dari awal setelah test, manifest baru, dan preflight baru. Tidak ada partial case, request, usage, atau preflight lama yang dipakai ulang. Tidak ada tuning setelah hasil keluar.

Pada run tunggal ini Full Luna belum melampaui generator-only Luna: overall turun satu kasus (39 menjadi38), citation correctness naik satu (36 menjadi37 dari49), tetapi factual correctness turun satu (42 menjadi41 dari49). Tiga regresi overall dan dua perbaikan dijelaskan di bawah; hasil ini tidak membuktikan stabilitas lintas run atau seluruh verifier lebih baik.

## Perubahan yang diizinkan

Hanya transport verifier/evidence pada `llm_provider.py` berubah: system dan user prompt yang persis sama kini dikirim sekali sebagai `input=[{role: system, content: system}, {role: user, content: prompt}]`. JSON mode tetap `text.format.type=json_object`. Komponen lain tetap memakai `instructions=system, input=prompt`. Diagnosis sebelumnya: API meminta kata JSON dalam input messages; instruksi melalui field instructions saja ditolak. [OpenAI Docs: JSON mode](https://developers.openai.com/api/docs/guides/structured-outputs?api-mode=responses).

Teks prompt, trigger, budget, validation, fallback, dataset, scorer, retrieval, context, chunking, embedding, Top K, router, rewriter heuristik, ingestion dan frontend tidak diubah. Default aplikasi tetap `qwen3:4b-instruct`; Full Luna hanya dalam scope benchmark.

Run gagal sebelumnya beserta manifest/result/review/report/source/log tetap tersimpan di `diagnostics/16e_failed_transport_20261021/`, khusus diagnosis. Manifest baru ada di `corpus_full_luna_evaluation_manifest_16e.json`; catatan persetujuan dan delta hash ada di `corpus_full_luna_transport_amendment_16e.json`.

## Konfigurasi dan preflight

Model request/response seluruh komponen: **gpt-6-luna**, tepat tanpa alias/fallback. SDK resmi OpenAI 3.35.1, Responses API, temperature=0, reasoning.effort=none, store=false. Retry transient maksimal 3 attempt dengan backoff 1/2 detik; seluruh request aktual selesai pada attempt 1.

| Komponen | Budget |
| --- | ---: |
| Rewriter / retry | 256 / 256 |
| Draft / revision | 256 / 384 / 512 adaptif |
| Verifier | 192 |
| Evidence selector | 256 |

Preflight baru: **OK**, requested/returned `gpt-6-luna`, usage input 13, output 5. Dilakukan sebelum SF01. Embedding tetap lokal `qwen3-embedding:0.6b`, 1024 dimensi.

## Seluruh metrik resmi

| Metrik | Full Qwen 16C | Generator-only Luna 16D | Full Luna 16E |
| --- | ---: | ---: | ---: |
| Overall | 33/55 (60.00%) | 39/55 (70.91%) | 38/55 (69.09%) |
| Retrieval Hit@1 | 47/49 (95.92%) | 47/49 (95.92%) | 47/49 (95.92%) |
| Retrieval Hit@3 | 49/49 (100.00%) | 49/49 (100.00%) | 49/49 (100.00%) |
| Answer factual correctness | 36/49 (73.47%) | 42/49 (85.71%) | 41/49 (83.67%) |
| Procedure completeness | 1/5 (20.00%) | 4/5 (80.00%) | 4/5 (80.00%) |
| Multi-topic | 4/4 (100.00%) | 4/4 (100.00%) | 4/4 (100.00%) |
| Comparison | 4/5 (80.00%) | 5/5 (100.00%) | 5/5 (100.00%) |
| Cross-document coverage | 4/4 (100.00%) | 4/4 (100.00%) | 4/4 (100.00%) |
| Exception | 2/5 (40.00%) | 2/5 (40.00%) | 2/5 (40.00%) |
| False premise | 1/4 (25.00%) | 3/4 (75.00%) | 2/4 (50.00%) |
| Conversation follow-up | 4/4 (100.00%) | 4/4 (100.00%) | 4/4 (100.00%) |
| Topic switch | 4/4 (100.00%) | 4/4 (100.00%) | 4/4 (100.00%) |
| Not-found | 4/4 (100.00%) | 4/4 (100.00%) | 4/4 (100.00%) |
| Helpful not-found | 4/4 (100.00%) | 4/4 (100.00%) | 4/4 (100.00%) |
| Overview | 2/2 (100.00%) | 2/2 (100.00%) | 2/2 (100.00%) |
| Citation availability | 45/49 (91.84%) | 49/49 (100.00%) | 49/49 (100.00%) |
| Citation correctness | 34/49 (69.39%) | 36/49 (73.47%) | 37/49 (75.51%) |
| Citation source coverage | 45/49 (91.84%) | 49/49 (100.00%) | 49/49 (100.00%) |

Skor resmi berasal dari dataset/scorer asli. Denominator 49 mengecualikan 4 not-found dan 2 overview. Hit@K mengukur filename, bukan kelengkapan span. Metrik kategori dapat lulus meskipun overall kasus gagal pada citation. Audit tidak mengubah skor.

## Delta utama 16D → 16E

- **16D fail → 16E pass (2):** CP01, CP04.
- **16D pass → 16E fail (3):** PR01, PR04, MT01.
- **Keduanya fail (14):** PR05, MT02, MT03, CP02, XD01, XD03, XD04, EX02, EX03, EX04, EX05, FP01, FP02, TS04.
- **Keduanya pass (36):** SF01, SF02, SF03, SF04, SF05, SF06, SF07, SF08, SF09, SF10, PR02, PR03, MT04, CP03, CP05, XD02, EX01, FP03, FP04, FU01, FU02, FU03, FU04, TS01, TS02, TS03, NF01, NF02, NF03, NF04, OV01, OV02, CI01, CI02, CI03, CI04.

## Audit manual

Audit 41 kasus, termasuk seluruh procedure, comparison, exception, false-premise, semua raw failure, XD02, XD04 dan citation cuti. Catatan berikut merupakan interpretasi audit, bukan penggantian rubric atau skor.

| ID | Hasil resmi | Temuan |
| --- | --- | --- |
| SF01 | PASS | Hak 12 hari kerja setelah 3 bulan benar. Selector Luna memilih 01p2c1 yang memuat ketentuan operasional, tanpa fallback; HTTP400 transport sudah tidak terjadi. |
| SF03 | PASS | Jawaban memberi batas 1 jam tetapi menyatakan penerima laporan tidak ada dalam context. Raw incident_channel tetap true karena regex menerima kata keamanan pada frasa insiden keamanan, bukan bukti penerima Service Desk/Security terjawab. Raw PASS tidak membuktikan pertanyaan ke mana terjawab. Tidak menambahkan penerima dari luar context. |
| PR01 | FAIL | Jawaban leadtime 3 hari dan approval atasan+Head of Division lengkap. Selector hanya memilih 01p2c1; excerpt mencakup Head of Division tetapi tidak atasan langsung. Regresi citation nyata pada cakupan bukti, bukan factual answer. |
| PR02 | PASS | Approval Rp1,5 juta, bukti asli/digital, batas 30 hari dan pengecualian Head of Division sesuai full context. Raw PASS. Excerpt yang dipilih tidak mengeja asli/digital secara lengkap, meskipun full chunk memuatnya; kelulusan lexical citation tidak menjamin seluruh detail klaim tersalin dalam excerpt. |
| PR03 | PASS | Laporan Security/Service Desk, 1 jam, blokir akun/sesi dan remote wipe dijawab. Verifier pass; selector memilih ketentuan perangkat dan catatan tindakan segera. Fakta didukung full context; tidak ada revision. |
| PR04 | FAIL | Verifikasi vendor legalitas/rekening/konflik/layanan sebelum PO lengkap. Citation06p2c3 mendukung klaim tambahan benar bahwa PO diterbitkan setelah approval/pemilihan vendor lengkap. Scorer menolaknya karena bukan gold vendor-verification fact; raw regression tetap FAIL, tanpa bukti citation palsu. |
| PR05 | FAIL | Handover 5 hari dan batas normal aset onsite tidak masuk context operasional10p2c3. Jawaban mengakui detail tidak tersedia. Verifier meminta detail yang tidak tersedia, lalu output ditolak karena satu missing_point >160 karakter; fallback draft bekerja. Selector mentah memilih10p1c1, tetapi coverage lama menambahkan03p3c1 yang gagal gold citation. Matcher off_assets true akibat aset dan hari terakhir pada klaim berbeda, bukan bukti batas aset normal terjawab. |
| MT01 | FAIL | Promosi dan pelatihan lengkap; verifier pass. Selector memuat duplikat ID yang dideduplikasi validator lama. Citation tambahan07p3c2 mendukung klaim promosi luar siklus/CHRO/kalibrasi yang benar dalam full chunk, tetapi excerpt350 memotong akhir kalibrasi dan scorer menolak karena bukan gold fact. Raw regression citation, bukan hilangnya jawaban multi-topik. |
| MT02 | FAIL | Aturan remote, BYOD, keamanan dan laporan 1 jam dijawab; cakupan sumber sesuai. Citation03p2c1 mendukung klaim akun/password yang benar tetapi bukan gold facts registrasi/MFA/VPN/insiden pada kasus ini, sehingga semua-gold-citation rule tetap menggagalkan kasus. Tidak ada overgeneralisasi izin luar kota menjadi luar Indonesia; satuan >5 hari tidak ditulis kerja dalam jawaban. |
| MT03 | FAIL | Tenggat card5hari/reimbursement30hari dan bukti asli/digital lengkap pada jawaban. Excerpt02p2c1 memilih bagian pengecualian, melewatkan bukti asli/digital. Citation08p2c1 untuk klaim pemegang kartu sah tetapi ditolak gold rubric; masalah window evidence belum selesai. |
| MT04 | PASS | WFH2hari dengan approval dan reviewApril bukan kenaikan otomatis benar. Kedua topik punya citation; verifier pass, tanpa fallback. |
| CP01 | PASS | Definisi proses pengadaan dan pihak vendor dibedakan benar. Selector cukup memilih06p1c1; citation tambahan yang ditolak pada16D tidak dipilih. Raw fail→pass, tanpa perubahan scorer. |
| CP02 | FAIL | Definisi reimbursement dibayar karyawan vs kartu perusahaan benar di jawaban/full context. Lima excerpt menonjolkan tenggat dan aturan tambahan, melewatkan definisi komposit gold. Citation untuk tenggat yang benar juga ditolak karena bukan gold definitions. Raw citation tetap gagal. |
| CP03 | PASS | WFH2hari, izin remote15hari dan registrasi/MFA/VPN dibedakan. Verifier meminta larangan menyimpan data sensitif permanen dan storage perusahaan; revisi memasukkannya sesuai09p2c2. PASS dengan satu revisi; tidak ada retrieval tambahan. |
| CP04 | PASS | Onboarding leadtime3hari dan offboarding akses hari terakhir lengkap, tanpa truncation. Selector kini menutup kedua gold facts dan raw fail→pass. Excerpt remote tambahan350 masih memotong akhir tenggat kurir; raw PASS bukan bukti seluruh klaim tambahan tersalin penuh dalam kutipan. |
| CP05 | PASS | Pelatihan dan promosi dijelaskan lengkap dan grounded. Verifier meminta perbedaan inti, tetapi missing_point >160 karakter ditolak; fallback mempertahankan draft yang lulus. Keberhasilan akhir tidak membuktikan verifier menghasilkan kontrak output yang valid. |
| XD01 | FAIL | Bukti phishing yang diwajibkan gold tidak masuk final context, sehingga tidak terjawab. Verifier meminta tindakan segera dan cakupan MFA/VPN; revisi terjadi. Saran segera untuk phishing memperluas catatan yang eksplisit membahas perangkat hilang/akses aktif disalahgunakan; bukan bukti seluruh langkah phishing lengkap. Citation WFH/password benar untuk klaim tambahan tetapi ditolak gold. Tetap FAIL. |
| XD02 | PASS | False criticism16D bahwa nominal Rp4juta tidak literal di context tidak terulang. Draft tetap menjawab approval atasan+Head of Division dan PIP belum promotion-ready. Namun verifier Luna meminta syarat promosi tambahan dalam satu missing_point >160 karakter; output invalid, tidak direvisi, draft dipertahankan. Raw PASS dan citation benar; tidak cukup untuk menyimpulkan verifier FullLuna selalu lebih baik. |
| XD03 | FAIL | Rekonsiliasi5hari dan larangan reimbursement ganda dijawab benar. Selector tidak menyediakan excerpt yang mendukung larangan ganda pada sumber08; coverage lama menambahkan02p1c1. Excerpt hotel mendukung klaim tambahan yang benar tetapi bukan gold rekonsiliasi. Citation tetap gagal meskipun jawaban factual lulus. |
| XD04 | FAIL | Larangan hadiah peserta tender dan tolak/laporkan DIDUKUNG final context06p4c1, yang juga dipilih sebagai citation; audit ini tidak menggolongkannya sebagai fakta dari luar context. Gold gift_tender hanya mengizinkan file05, sehingga context_fact_hits/citation tetap false meskipun file06 memuat aturan yang sama. Prosedur PO/invoice juga didukung06p2c3, tetapi bukan gold definisi pengadaan. Verifier pass; raw FAIL dipertahankan. Temuan span06 ini memperjelas diagnosis unsupported sebelumnya, tanpa mengubah laporan historis16D. |
| EX01 | PASS | Tidak otomatis ditolak; alasan bisnis tertulis+Director untuk internasional darurat dijawab dan dicite. Verifier pass. Aturan tambahan approval perjalanan atasan+Head of Division ada dalam context. |
| EX02 | FAIL | Context tidak memuat pengecualian Head of Division untuk klaim terlambat. Jawaban menyebut30hari dan mengakui kondisi pengecualian tidak ditemukan. Tetap incompleteness karena context, bukan hallucination pengecualian. Verifier tidak terpicu menurut rule lama. |
| EX03 | FAIL | Jawaban mengenali pengecualian pelatihan wajib dan pencatatan biaya/kehadiran tetapi tidak menyebut HR sebagai pemberi pengecualian, padahal tersedia pada tabel context. Verifier pass melewatkan kelengkapan approver. Raw FAIL tetap. |
| EX04 | FAIL | Jawaban tepat: tender aktif melarang hadiah tanpa melihat nilai, Rp300ribu ditolak/dilaporkan, threshold500ribu bukan izin. Citation05p2c3 mendukung. Raw gagal karena gold juga meminta aturan umum >500ribu dan HR yang tidak dijelaskan. Ini batas rubric untuk pertanyaan skenario tender, bukan bukti hadiah dianggap boleh. |
| EX05 | FAIL | Kurir remote3hari setelah hari terakhir dan akses tidak menunggu laptop dijawab. Batas normal aset hari terakhir tidak eksplisit tersedia/jawab, tetapi lexical off_assets true akibat co-occurrence. Verifier pass; tambahan SLA pemberian akses standar1hari grounded namun tidak relevan ke pencabutan. Excerpt350 memotong pemicu setelah hari terakhir dan citation tambahan tidak mendukung gold; raw FAIL tetap. |
| FP01 | FAIL | Premis30hari dikoreksi menjadi12hari setelah3bulan dan pengajuan3hari dijelaskan. Jawaban menyebut tambahan Head of Division untuk5hari, tetapi tidak menyebut persetujuan atasan langsung yang tersedia dalam context. Verifier pass melewatkan kelengkapan ini. Factual/false-premise metric menurun dari16D pada kasus ini; raw overall keduanya tetapFAIL. |
| FP02 | FAIL | Mengoreksi reviewApril bukan kenaikan otomatis. Tanggal efektif suratHR tidak masuk final context sehingga jawaban menolak menentukan tanggal. Grounded abstention tetapi gold lanjutan tidak terjawab; verifier pass sesuai keterbatasan context. TetapFAIL. |
| FP03 | PASS | Premis penggunaan pribadi ditolak, bukti5hari dan rujukan setelah perjalanan dijawab. Full context mendukung dan citation memuat larangan pribadi/tenggat. Verifier pass. Tidak ada revision. |
| FP04 | PASS | Premis8karakter dikoreksi menjadi minimal12karakter dan larangan password sama akun pribadi. Citation03p2c1 benar; verifier pass. |
| FU01 | PASS | Rewriter Luna menghasilkan Kapan bukti transaksi corporate card harus diserahkan? pada attempt pertama. Retrieval menggunakan standalone query dan jawaban5hari sesuai. Tidak ada retry/fallback rewrite. |
| FU02 | PASS | Rewriter mempertahankan subjek perjalanan dinas internasional mendadak. Jawaban alasan bisnis tertulis+Director dengan batasnormal10hari lengkap. Rewriting/retrieval berhasil tanpa mengubah algoritma. |
| FU03 | PASS | Pertanyaan ambigu batas waktunya menjadi Berapa batas waktu pengajuan reimbursement? Jawaban30hari kalender setelah transaksi dan citation benar; attempt pertama. |
| FU04 | PASS | Rewriter mempertahankan remote work dari luar Indonesia dan leadtime pengajuan, bukan perjalanan dinas. Jawaban15hari kerja benar. Semua4follow-upPASS tanpa retry. |
| TS01 | PASS | Topik baru laptop hilang tidak direwrite ke topik history. Jawaban1jam/ServiceDesk/Security/blokir/wipe grounded; tindakan segera sesuai catatan kehilangan perangkat. |
| TS02 | PASS | Topic switch reviewgaji diproses tanpa rewrite; jawabanApril dan citation benar. |
| TS03 | PASS | Topic switch corporatecard hilang tanpa rewrite. Bank/issuer+Finance, segera maksimal30menit sejakdiketahui dijawab dan dicite; verifier pass. |
| TS04 | FAIL | Vendor onboarding/verifikasi sebelumPO dan detail legal/rekening/konflik/layanan lengkap. Extra citation06p2c3 mendukung klaim benar POsetelahapproval, tetapi ditolak karena bukan goldvendorfact; rawFAIL sama16D. Topic switch berhasil tanpa rewrite. |
| CI01 | PASS | Citation cuti menggunakan01p2c1 dengan12hari kerja setelah3bulan; operasional, bukan sekadar cocoknama/topik. RawPASS, tanpa fallback selector. |
| CI02 | PASS | Batas klaim30hari kalender setelahtransaksi benar. Selector memilih ringkasan02p4c2 yang tetap memuat fakta lengkap. RawPASS. |
| CI03 | PASS | Kedua tenggat card30menit danlaptop1jam terjawab dengandua sumber. Verifierpass; tidak ada kehilangan topik. |
| CI04 | PASS | Approvalpelatihan4juta diterapkan dari threshold2,5juta tanpa salahkritik nominal. PIPbelumlayak sampai selesai/evaluasi berikutnya benar. BerbedaXD02, verifierpassvalid; citation keduatopik tersedia. |

Verifier: {'skipped': 25, 'pass': 23, 'invalid': 3, 'revise': 2, 'not_applicable_overview': 2}. Output verifier invalid pada PR05, CP05, XD02; fallback draft lama tetap dipakai. Revisi berhasil pada CP03, XD01. Selector fallback: tidak ada. JSON valid tidak otomatis memenuhi batas panjang missing_points, relevansi evidence, atau kelengkapan excerpt.

Keselarasan terhadap 16D dari 55 kasus: {'standalone_query_equal': 52, 'primary_ids_equal': 52, 'context_ids_equal': 52, 'generation_input_equal': 52}. Perbedaan terdapat pada FU01, FU02, FU04 setelah rewrite Luna; FU03 sama. Keempat follow-up tetap lulus. Perubahan standalone query yang disebabkan rewriter Luna merupakan variabel model yang memang diuji; algoritma routing/retrieval/expansion tetap sama.

## Usage dan estimasi biaya run resmi

| Komponen | Request | Input | Cached | Output | Reasoning | Estimasi USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| preflight | 1 | 13 | 0 | 5 | 0 | 0.00000380 |
| rewriter | 4 | 1598 | 0 | 75 | 0 | 0.00019730 |
| rewriter_retry | 0 | 0 | 0 | 0 | 0 | 0.00000000 |
| generator_draft | 53 | 93962 | 1505 | 3546 | 0 | 0.01103375 |
| generator_revision | 2 | 6384 | 0 | 291 | 0 | 0.00078390 |
| verifier | 28 | 66614 | 0 | 606 | 0 | 0.00696440 |
| evidence_selector | 49 | 105601 | 0 | 2292 | 0 | 0.01170610 |
| **Total** | **137** | **274172** | **1505** | **6815** | **0** | **0.03068925** |

Usage seluruh request tersedia. Semua response completed/done_reason=stop; tidak ada output terpotong, API rejection, retry aktual, atau model fallback. Tiga verifier invalid adalah pelanggaran kontrak output model (missing_point 180/193/231 karakter), bukan penolakan API; tidak dilakukan perbaikan kedua. Rate Standard per juta token: input USD0.10, cached USD0.01, output USD0.50. [OpenAI pricing](https://developers.openai.com/api/docs/pricing). Ini estimate, bukan tagihan aktual, dan tidak masuk scoring. Usage run diagnosis lama/probe dipisahkan dari run resmi.

## Tests dan integritas

**292 Python + 19 frontend + 5 mock kandidat patch = 316 test PASS, 0 fail.** Semua unit/mock test tanpa paid API call. Log: `.qa_16e_transport_tests.log`. Runtime delta yang diizinkan hanya llm_provider.py; test_full_luna.py diperbarui untuk kontrak message input dan teks prompt identik.

Semua pemeriksaan integritas setelah benchmark lulus: 10 PDF identik, 40 halaman, 80 Chroma records, 80 embeddings x1024, fingerprint database/PDF identik, 40 JSON dan 5 laporan historis identik, backup V1/V2 identik, .env identik. Tidak re-index dan credential scan tidak menemukan key pada artifact.

Database SHA-256: `0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`.

Dataset SHA-256: `ad0455a6a9c49b8fcd513a243891cb8aa5d620c68e0bafe0cdd8276a1c38a0a2`. Scorer SHA-256: `03b2cc8d8fd62572a88d072450b2582b41ceb3ddb294467a6ea3f78e6b8331e7`.

## File dan perintah

Runtime diubah: `llm_provider.py` (transport saja). Test diubah: `test_full_luna.py`. Runner/scorer `evaluate_16e.py` dan `evaluate_v2.py` tetap. File persiapan/test/observasi/audit berada di `diagnostics/`; tidak merupakan logic RAG. Manifest, amendment, hasil resmi, review, laporan dan evidence integritas 16E disimpan terpisah dari hasil historis 16B/16C/16D.

Pengujian: `python -m unittest discover -q`; `node --test test_frontend_history.cjs test_frontend_documents.cjs`; `python diagnostics/test_json_transport_candidate.py`.

Run resmi yang sudah selesai dijalankan sekali melalui `python -u diagnostics/run_official_16e.py`. Driver memakai `evaluate_16e.main(['--live'])`, tanpa --resume, dan menolak jika result sudah ada. Tidak menjalankan ulang untuk memperbaiki skor. Default aplikasi tetap Qwen.
