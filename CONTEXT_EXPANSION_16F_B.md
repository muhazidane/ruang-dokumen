# Tahap 16F-B — Same-page two-hop context expansion

Satu benchmark resmi selesai: **35/55 (63.64%)**, dibandingkan **33/55 (60,00%)** pada 16C Full Qwen. Raw score memakai dataset/scorer lama tanpa koreksi manual. Seluruh 55 kasus dijalankan sekali; tidak ada tuning setelah hasil atau pengulangan untuk mencari skor.

Dimulai `2026-10-21T04:58:54.314772+00:00`, selesai `2026-10-21T05:13:02.646011+00:00` (UTC). Status `complete`. Semua 133 request LLM benchmark (ditambah satu preflight) menuju Ollama lokal, model aktual `qwen3:4b-instruct`. Adapter Luna lama tetap ada tetapi tidak aktif; pemanggilan OpenAI diblokir oleh harness. Embedding tetap lokal dan tidak ada re-index.

## Perubahan exact dan konfigurasi beku

```diff
--- context_expansion.py (16C)
+++ context_expansion.py (16F-B)
@@ -33,8 +33,9 @@
 
     candidates = {}
     # Dahulukan next untuk melengkapi akhir kalimat yang terpotong. Setiap seed
-    # mendapat giliran sebelum seed pertama mendapat previous.
-    for offset in (1, -1):
+    # mendapat giliran sebelum seed pertama mendapat previous. Selesaikan
+    # tetangga ±1 lebih dulu, lalu ±2 dari seed yang sama (bukan lintas halaman).
+    for offset in (1, -1, 2, -2):
         for seed_id in seeds:
             metadata = records[seed_id]["metadata"]
             chunk_number = metadata["chunk_number"] + offset
```

±1 diselesaikan lebih dulu dengan prioritas lama, kemudian ±2 dihitung dari setiap primary seed asli. Kandidat tetap harus memiliki source_file dan page_number yang sama dengan seed; tidak ada traversal halaman, file, semantic query baru, atau ekspansi rekursif. Deduplikasi ID, validasi metadata, provenance, dan pengurutan akhir (file, halaman, chunk, ID) memakai algoritma lama. Parent IDs dapat bertambah bila kandidat kini memenuhi hubungan ±2; audit di bawah memeriksa dampaknya pada topic groups.

Top K dasar **3** per retrieval/sub-query, maksimum **16 chunks / 10.000 karakter** tetap. Generator/rewriter/verifier/selector seluruhnya **qwen3:4b-instruct**, temperature **0**, think **false**. Budget generation tetap 256/384/512 sesuai trigger lama, rewrite 256, verifier 192, selector 256. Prompt, trigger, fallback, validasi, excerpt 350, schema citation, router, chunking, embeddings, scorer, corpus dan frontend tidak diubah. System prompt hash untuk setiap phase/case yang dipanggil cocok dengan 16C; default runtime model tetap Qwen.

Freeze sebelum benchmark: [preflight](corpus_twohop_preflight_16f_b.json), [manifest](corpus_twohop_manifest_16f_b.json), [test receipt](corpus_twohop_tests_16f_b.json), [local preflight](corpus_twohop_local_preflight_16f_b.json). Manifest baru tidak menggantikan manifest historis. Tag/digest model aktual tersimpan di local preflight; satu probe generation menghasilkan `OK` dan probe embedding berdimensi 1024.

## Automated tests

**327 PASS, 0 FAIL**: 303 Python unittest, 19 Node frontend, dan 5 mock transport lama. Sebanyak 11 test baru meliputi delapan test expansion dan tiga guard runner. Cakupan: ±2 same-page, penolakan beda file/halaman dan metadata palsu, deduplikasi, provenance multi-seed, order deterministik terhadap urutan collection, prioritas ±1/caps, chunk tepi/tetangga tidak ada/context kosong; runner tidak live tanpa flag, menolak overwrite, dan membedakan length quality failure dari infrastruktur.

Test historis yang mengunci hash lama disesuaikan agar mengizinkan persis delta expansion yang disetujui, sambil memastikan semua hash komponen lain sama. Lima kegagalan awal adalah ekspektasi snapshot hash, kemudian seluruh suite di atas lulus sebelum freeze. Guard historis produksi tidak dilonggarkan. Log: `.qa_16f_b_tests.log`. Command: `python -m unittest discover -q`; `node --test test_frontend_history.cjs test_frontend_documents.cjs`; `python diagnostics/test_json_transport_candidate.py`.

## Seluruh metric resmi

| Metric | 16C ±1 | 16F-B ±2 | Δ jumlah lulus |
|---|---:|---:|---:|
| total_pass_rate | 33/55 (60.00%) | 35/55 (63.64%) | +2 |
| retrieval_hit_at_1 | 47/49 (95.92%) | 47/49 (95.92%) | +0 |
| retrieval_hit_at_3 | 49/49 (100.00%) | 49/49 (100.00%) | +0 |
| answer_factual_correctness | 36/49 (73.47%) | 37/49 (75.51%) | +1 |
| procedure_completeness | 1/5 (20.00%) | 1/5 (20.00%) | +0 |
| multi_topic_correctness | 4/4 (100.00%) | 4/4 (100.00%) | +0 |
| comparison_correctness | 4/5 (80.00%) | 4/5 (80.00%) | +0 |
| cross_document_source_coverage | 4/4 (100.00%) | 4/4 (100.00%) | +0 |
| exception_rule_correctness | 2/5 (40.00%) | 2/5 (40.00%) | +0 |
| false_premise_correctness | 1/4 (25.00%) | 2/4 (50.00%) | +1 |
| conversation_followup_correctness | 4/4 (100.00%) | 4/4 (100.00%) | +0 |
| topic_switch_correctness | 4/4 (100.00%) | 4/4 (100.00%) | +0 |
| not_found_correctness | 4/4 (100.00%) | 4/4 (100.00%) | +0 |
| helpful_not_found_correctness | 4/4 (100.00%) | 4/4 (100.00%) | +0 |
| overview_correctness | 2/2 (100.00%) | 2/2 (100.00%) | +0 |
| citation_availability | 45/49 (91.84%) | 45/49 (91.84%) | +0 |
| citation_evidence_correctness | 34/49 (69.39%) | 35/49 (71.43%) | +1 |
| citation_required_source_coverage | 45/49 (91.84%) | 45/49 (91.84%) | +0 |

Denominator mengikuti scorer beku; retrieval/citation/factual tidak memakai keenam kasus not-found/overview. Metric per kategori tidak setara dengan overall pass: satu kasus dapat lulus fakta tetapi gagal citation. Hasil lengkap: [official JSON](evaluation_v2_result_16f_b_twohop.json), [review JSON](evaluation_v2_review_16f_b_twohop.json).

## Per-case delta

- **fail_to_pass (2)**: MT02, FP02.
- **pass_to_fail (0)**: tidak ada.
- **both_fail (20)**: SF01, PR01, PR03, PR04, PR05, MT03, MT04, CP01, CP02, CP04, XD01, XD03, XD04, EX02, EX03, EX04, EX05, FP01, FP03, CI01.
- **both_pass (33)**: SF02, SF03, SF04, SF05, SF06, SF07, SF08, SF09, SF10, PR02, MT01, CP03, CP05, XD02, EX01, FP04, FU01, FU02, FU03, FU04, TS01, TS02, TS03, TS04, NF01, NF02, NF03, NF04, OV01, OV02, CI02, CI03, CI04.

Primary IDs sama dengan 16C pada seluruh 55 kasus. Sebanyak 40 kasus mendapat tambahan context; 42 kasus berubah pada context, string input generation, answer, citation atau pass/fail. Kasus tanpa perubahan: SF02, SF04, SF10, PR04, EX01, EX02, FU01, FU02, TS04, NF03, NF04, OV01, OV02.

## Audit target XD01 dan FP02

### XD01

03:2:3 kini membawa preservasi email phishing dan gold phishing_proof masuk context. Jawaban menyebut jangan hapus email, tetapi kehilangan registrasi IT dan MFA/VPN eksplisit yang masih tersedia. Tambahan larangan menghapus akun tidak dinyatakan dokumen (dokumen melarang menghapus email phishing). Verifier length 192 lalu fallback. Selector memilih 09:3:1 dan 03:3:1, tidak 03:2:3; excerpt tidak membuktikan preservasi. FAIL tetap, bahkan check citation baru gagal. Context membaik, jawaban/evidence belum.

Context 9229 → 9902 karakter; tambahan: `03:2:3`.

Jawaban 16C:

> 1. WFH:  
> Penggunaan perangkat pribadi untuk WFH diperbolehkan asalkan memenuhi aturan BYOD, termasuk pendaftaran, MFA, dan penggunaan VPN. Perangkat pribadi tidak diizinkan untuk mengakses sistem kantor tanpa memenuhi syarat keamanan yang ditetapkan.
> 
> 2. remote work dan BYOD:  
> Saat WFH dengan perangkat pribadi, pengguna wajib mengaktifkan MFA untuk email perusahaan, VPN, dan aplikasi berdata sensitif. Perangkat pribadi harus terdaftar dan diatur sesuai kebijakan BYOD, termasuk penggunaan akses yang terbatas dan tidak dibagikan.
> 
> 3. keamanan akun:  
> Jika terkena phishing, segera laporkan ke Service Desk atau Security maksimal 1 jam setelah diketahui. Blokir sesi aktif dan akun yang terpengaruh secepat mungkin, serta tidak membagikan OTP, password, atau token akses melalui kanal publik.

Jawaban 16F-B:

> 1. WFH:  
> Penggunaan perangkat pribadi untuk kerja saat WFH mengikuti kebijakan BYOD dan wajib memenuhi kontrol keamanan minimum sesuai ketentuan keamanan perusahaan.
> 
> 2. remote work dan BYOD:  
> Perangkat pribadi yang digunakan untuk kerja harus memenuhi kontrol keamanan minimum, dan penggunaan perangkat tersebut saat WFH diperlakukan sebagai bagian dari kebijakan BYOD yang terintegrasi dengan kebijakan remote work.
> 
> 3. keamanan akun:  
> Jika terkena phishing, jangan hapus email atau akun secara langsung; laporkan insiden keamanan ke Service Desk atau Security maksimal 1 jam setelah diketahui, dan segera blokir akun/sesi aktif jika diperlukan.

Citation baru:

- `09:3:1`: permanen secara lokal.  Public Wi-Fi VPN wajib. Jika VPN tidak tersedia, jangan akses sistem internal. Perangkat pribadi hilang Lapor maksimal 1 jam. IT dapat remote wipe managed profile.  Referensi Silang • 01_SOP_Cuti_dan_Kehadiran.pdf untuk batas WFH dan cuti.  • 03_SOP_Keamanan_Akses_dan_Perangkat.pdf untuk MFA, insiden, dan pemblokiran akun.
- `03:3:1`: dicabut lebih cepat bila peran berubah. Akses vendor Sponsor internal; default maksimal 30 hari. Perpanjangan harus tertulis. Insiden keamanan Lapor maksimal 1 jam setelah diketahui. Kehilangan perangkat juga meminta blokir akun/sesi aktif.  Referensi Silang • 09_Kebijakan_Remote_Work_dan_BYOD.pdf untuk perangkat pribadi, VPN, dan remote work.

### FP02

07:2:3 menambah salary_effective: payroll cycle pertama setelah tanggal efektif dalam surat perubahan. Pada 16C fakta ini tidak masuk context dan tidak dijawab. Kini jawaban mengoreksi premis kenaikan otomatis sekaligus menjawab kapan berlaku, verifier pass, selector memilih chunk baru dengan excerpt yang memuat aturan tersebut. FAIL menjadi PASS dengan rantai context -> answer -> evidence yang lengkap.

Context 3434 → 4071 karakter; tambahan: `07:2:3`.

Jawaban 16C:

> Tidak. Dokumen menyatakan bahwa review gaji reguler dilakukan setiap April **dan bukan kenaikan otomatis**. Kenaikan gaji tidak dijamin, dan besaran perubahan gaji tidak ditentukan oleh satu formula tunggal.

Jawaban 16F-B:

> Tidak. Review gaji pada bulan April tidak menjamin kenaikan gaji otomatis. Kenaikan gaji hanya berlaku pada payroll cycle pertama setelah tanggal efektif yang tercantum dalam surat perubahan, dan tidak dijamin oleh review gaji secara otomatis.

Citation baru:

- `07:1:1`: 2026  Kode Dokumen HR-POL-007-V1  Pemilik Kebijakan Human Resources Berlaku 1 Oktober 2026  Status Dokumen Latihan - Corpus V2  1. Tujuan dan Ruang Lingkup Kebijakan ini mengatur siklus review gaji, perubahan kompensasi karena promosi, eligibility promosi, keputusan grade, dan komunikasi perubahan kompensasi. Dokumen ini tidak menjamin kenaikan
- `07:2:1`: chatbot RAG - Corpus V2 Halaman 2  2. Ketentuan Operasional 2.1 Review Gaji • Review gaji reguler dilakukan setiap April dan bukan kenaikan otomatis.  • Pertimbangan meliputi posisi dalam salary range, performa, perubahan tanggung jawab, kondisi pasar, dan anggaran perusahaan.  • Karyawan dengan masa kerja kurang dari 6 bulan pada tanggal
- `07:2:3`: untuk menempatkan karyawan dalam range grade baru.  • Promosi tidak menjamin persentase kenaikan tertentu karena keputusan mempertimbangkan posisi gaji saat ini dan range jabatan baru.  • Perubahan kompensasi berlaku pada payroll cycle pertama setelah tanggal efektif yang tercantum dalam surat perubahan.  • HR menerbitkan surat perubahan sebelum

## Context delta: seluruh kasus yang berubah

Notasi `NN:page:chunk` adalah singkatan ID deterministik `source_file|page_number|chunk_number`; prefix NN unik pada corpus. Semua ID lengkap, primary lama/baru, context, full answers, excerpts, provenance, input comparison, dan per-fact regex tersimpan di [context delta JSON](diagnostics/context_delta_16f_b.json).

- `01` = `01_SOP_Cuti_dan_Kehadiran.pdf`
- `02` = `02_SOP_Reimbursement_dan_Perjalanan_Dinas.pdf`
- `03` = `03_SOP_Keamanan_Akses_dan_Perangkat.pdf`
- `04` = `04_SOP_Kinerja_dan_Pengembangan.pdf`
- `05` = `05_SOP_Komunikasi_dan_Etika_Kerja.pdf`
- `06` = `06_SOP_Pengadaan_dan_Vendor.pdf`
- `07` = `07_Kebijakan_Kompensasi_dan_Promosi.pdf`
- `08` = `08_Kebijakan_Corporate_Card_dan_Pengeluaran_Bisnis.pdf`
- `09` = `09_Kebijakan_Remote_Work_dan_BYOD.pdf`
- `10` = `10_SOP_Onboarding_Mutasi_dan_Offboarding.pdf`

Untuk isolasi sebab, helper memutar ulang algoritma ±1 lama pada primary yang benar-benar dipakai run baru, menggunakan snapshot 80 chunk di memori; tidak memanggil embedding, retrieval semantic atau LLM. Context ±2 hasil replay harus persis sama dengan trace resmi. Daftar tambahan di bawah adalah selisih terkontrol ini. Semua context lama harus tetap menjadi subset; tidak ada chunk lama yang dibuang.

### SF01 — FAIL → FAIL

Pertanyaan: Berapa jatah cuti tahunan setelah masa kerja tiga bulan?

- Primary lama: `01:4:2`, `01:2:1`, `01:3:1`. Primary baru sama: ya.
- Context lama: `01:2:1`, `01:2:2`, `01:3:1`, `01:3:2`, `01:4:1`, `01:4:2`.
- Context baru: `01:2:1`, `01:2:2`, `01:2:3`, `01:3:1`, `01:3:2`, `01:4:1`, `01:4:2`.
- Tambahan ±2: `01:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (14 → 14 karakter). Citation berubah: tidak; ID lama —; baru —.
- String input generation sama: tidak. Context text 3810 → 4514 karakter; group membership existing chunks: [].
- Check gagal lama: citation_available, citation_evidence; baru: citation_available, citation_evidence.
- Citation 16C: fallback ya; alasan: Selector gagal: Evidence terpilih tidak memiliki kecocokan fakta jawaban..
- Citation 16F-B: fallback ya; alasan: Selector gagal: Evidence terpilih tidak memiliki kecocokan fakta jawaban..

**Manfaat/noise dan collateral:** Tambahan 01:2:3 membahas WFH, bukan hak cuti. Jawaban tetap hanya angka 12 hari kerja; citation tetap kosong. Bukti cuti sudah tersedia pada 16C. Perluasan tidak memperbaiki seleksi evidence untuk jawaban singkat ini.

### SF03 — PASS → PASS

Pertanyaan: Kalau nemu phishing, lapor ke mana dan paling telat berapa lama sejak tahu?

- Primary lama: `08:2:3`, `03:3:2`, `06:2:3`. Primary baru sama: ya.
- Context lama: `03:3:1`, `03:3:2`, `06:2:2`, `06:2:3`, `08:2:2`, `08:2:3`.
- Context baru: `03:3:1`, `03:3:2`, `06:2:1`, `06:2:2`, `06:2:3`, `08:2:1`, `08:2:2`, `08:2:3`.
- Tambahan ±2: `06:2:1`, `08:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (68 → 241 karakter). Citation berubah: ya; ID lama `03:3:1`, `03:3:2`; baru `03:3:1`, `03:3:2`.
- String input generation sama: tidak. Context text 3540 → 4764 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** Tambahan 06:2:1 dan 08:2:1 membahas procurement/card, bukan phishing. Jawaban lebih panjang dengan anjuran tindakan segera yang sudah tersedia pada 03:3:2. Penerima laporan masih generik. Raw PASS tetap; regex keamanan tidak menjamin nama kanal yang eksplisit.

### SF05 — PASS → PASS

Pertanyaan: Notulen rapat yang menghasilkan keputusan wajib selesai berapa lama?

- Primary lama: `05:2:1`, `05:4:2`, `05:3:1`. Primary baru sama: ya.
- Context lama: `05:2:1`, `05:2:2`, `05:3:1`, `05:3:2`, `05:4:1`, `05:4:2`.
- Context baru: `05:2:1`, `05:2:2`, `05:2:3`, `05:3:1`, `05:3:2`, `05:4:1`, `05:4:2`.
- Tambahan ±2: `05:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (36 → 36 karakter). Citation berubah: tidak; ID lama `05:2:1`, `05:3:1`, `05:4:2`; baru `05:2:1`, `05:3:1`, `05:4:2`.
- String input generation sama: tidak. Context text 3580 → 4207 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 05:2:3 menambah aturan etika/hadiah pada pertanyaan notulen. Gold fact, jawaban dan citation tidak berubah; manfaat factual tidak terlihat.

### SF06 — PASS → PASS

Pertanyaan: Pembelian Rp12 juta perlu persetujuan siapa dan berapa quotation?

- Primary lama: `06:2:1`, `06:1:1`, `06:3:1`. Primary baru sama: ya.
- Context lama: `06:1:1`, `06:2:1`, `06:2:2`, `06:3:1`, `06:3:2`.
- Context baru: `06:1:1`, `06:2:1`, `06:2:2`, `06:2:3`, `06:3:1`, `06:3:2`.
- Tambahan ±2: `06:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (89 → 89 karakter). Citation berubah: tidak; ID lama `06:2:1`, `06:3:1`; baru `06:2:1`, `06:3:1`.
- String input generation sama: tidak. Context text 3408 → 4035 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 06:2:3 menambah PO/invoice/emergency. Finance Manager dan tiga quotation sudah tersedia; jawaban dan citation stabil.

### SF07 — PASS → PASS

Pertanyaan: Review gaji rutin dilakukan bulan apa?

- Primary lama: `07:2:1`, `07:4:2`, `07:1:1`. Primary baru sama: ya.
- Context lama: `07:1:1`, `07:2:1`, `07:2:2`, `07:4:1`, `07:4:2`.
- Context baru: `07:1:1`, `07:2:1`, `07:2:2`, `07:2:3`, `07:4:1`, `07:4:2`.
- Tambahan ±2: `07:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (40 → 40 karakter). Citation berubah: tidak; ID lama `07:1:1`, `07:2:1`; baru `07:1:1`, `07:2:1`.
- String input generation sama: tidak. Context text 3434 → 4071 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 07:2:3 memuat tanggal efektif kompensasi, tetapi pertanyaan hanya menanyakan bulan review. Jawaban April dan citation tetap. Tambahan ini berguna pada FP02, tidak diperlukan di sini.

### SF08 — PASS → PASS

Pertanyaan: Corporate card hilang lapor ke siapa dan paling lambat kapan?

- Primary lama: `08:2:3`, `08:4:2`, `08:3:1`. Primary baru sama: ya.
- Context lama: `08:2:2`, `08:2:3`, `08:3:1`, `08:3:2`, `08:4:1`, `08:4:2`.
- Context baru: `08:2:1`, `08:2:2`, `08:2:3`, `08:3:1`, `08:3:2`, `08:4:1`, `08:4:2`.
- Tambahan ±2: `08:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (91 → 104 karakter). Citation berubah: ya; ID lama `08:2:3`, `08:3:1`, `08:4:1`; baru `08:2:3`, `08:3:1`.
- String input generation sama: tidak. Context text 3612 → 4304 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 08:2:1 menambah aturan kartu/pre-approval. Jawaban kini menegaskan bank/issuer dan segera; ketentuan kehilangan sudah ada pada 08:2:3 lama. PASS tetap, tanpa gold fact baru.

### SF09 — PASS → PASS

Pertanyaan: Remote work dari luar Indonesia perlu approval siapa dan berapa hari sebelumnya?

- Primary lama: `09:2:1`, `09:4:1`, `09:4:2`. Primary baru sama: ya.
- Context lama: `09:2:1`, `09:2:2`, `09:4:1`, `09:4:2`.
- Context baru: `09:2:1`, `09:2:2`, `09:2:3`, `09:4:1`, `09:4:2`.
- Tambahan ±2: `09:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (102 → 102 karakter). Citation berubah: ya; ID lama `09:2:1`; baru `09:2:1`, `09:4:1`.
- String input generation sama: tidak. Context text 2182 → 2698 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 09:2:3 menambah biaya/jam kerja remote. Jawaban tetap 15 hari kerja. Citation berubah tetapi fakta approval sudah tersedia; ini bukan bukti kenaikan kelengkapan context.

### PR01 — FAIL → FAIL

Pertanyaan: Bagaimana cara mengajukan cuti terencana enam hari kerja?

- Primary lama: `01:4:2`, `01:1:1`, `01:2:1`. Primary baru sama: ya.
- Context lama: `01:1:1`, `01:2:1`, `01:2:2`, `01:4:1`, `01:4:2`.
- Context baru: `01:1:1`, `01:2:1`, `01:2:2`, `01:2:3`, `01:4:1`, `01:4:2`.
- Tambahan ±2: `01:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (236 → 236 karakter). Citation berubah: ya; ID lama `01:1:1`, `01:2:1`; baru `01:1:1`, `01:2:1`, `01:4:1`.
- String input generation sama: tidak. Context text 3418 → 4122 karakter; group membership existing chunks: [].
- Check gagal lama: answer_facts; baru: answer_facts.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 01:2:3 membahas WFH, tidak memperbaiki omission atasan langsung. Jawaban tetap hanya menyebut Head of Division untuk cuti >=5 hari. Approver lengkap sudah tersedia pada 01:4:1. FAIL tetap karena generation.

### PR02 — PASS → PASS

Pertanyaan: Bagaimana prosedur reimbursement Rp1,5 juta, bukti apa dan batas pengajuannya?

- Primary lama: `02:2:1`, `02:1:1`, `02:3:1`. Primary baru sama: ya.
- Context lama: `02:1:1`, `02:2:1`, `02:2:2`, `02:3:1`, `02:3:2`.
- Context baru: `02:1:1`, `02:2:1`, `02:2:2`, `02:2:3`, `02:3:1`, `02:3:2`.
- Tambahan ±2: `02:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (232 → 469 karakter). Citation berubah: tidak; ID lama `02:2:1`, `02:3:1`; baru `02:2:1`, `02:3:1`.
- String input generation sama: tidak. Context text 3732 → 4392 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 02:2:3 menambah biaya/card. Bukti asli/digital yang kini disebut eksplisit sudah ada pada 02:2:1. Jawaban 232 menjadi 469 karakter dan mengulang paragraf dalam daftar Jawaban. PASS dan citation tetap; ada verbosity tanpa fakta baru dari two-hop.

### PR03 — FAIL → FAIL

Pertanyaan: Kalau laptop kantor hilang, jelaskan tindakan pelaporan dan pengamanan akun.

- Primary lama: `03:2:3`, `03:4:1`, `03:3:2`. Primary baru sama: ya.
- Context lama: `03:2:2`, `03:2:3`, `03:3:1`, `03:3:2`, `03:4:1`, `03:4:2`.
- Context baru: `03:2:1`, `03:2:2`, `03:2:3`, `03:3:1`, `03:3:2`, `03:4:1`, `03:4:2`.
- Tambahan ±2: `03:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (118 → 98 karakter). Citation berubah: ya; ID lama `03:2:3`, `03:3:1`, `03:3:2`; baru `03:2:3`, `03:3:1`, `03:4:1`.
- String input generation sama: tidak. Context text 3718 → 4188 karakter; group membership existing chunks: [].
- Check gagal lama: answer_facts; baru: answer_facts.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 03:2:1 menambah akun/password. Jawaban baru menambahkan Security/Service Desk tetapi menghilangkan remote wipe yang disebut 16C. Wipe tetap tersedia pada 03:2:3. Verifier pass melewatkan omission. FAIL tetap, detail yang hilang berubah.

### PR05 — FAIL → FAIL

Pertanyaan: Jelaskan prosedur offboarding: handover, pencabutan akses, dan pengembalian aset untuk karyawan onsite.

- Primary lama: `10:1:1`, `03:1:1`, `07:3:2`, `03:2:1`, `10:4:2`, `03:3:1`. Primary baru sama: ya.
- Context lama: `03:1:1`, `03:2:1`, `03:2:2`, `03:3:1`, `03:3:2`, `07:3:1`, `07:3:2`, `10:1:1`, `10:4:1`, `10:4:2`.
- Context baru: `03:1:1`, `03:2:1`, `03:2:2`, `03:2:3`, `03:3:1`, `03:3:2`, `07:3:1`, `07:3:2`, `10:1:1`, `10:4:1`, `10:4:2`.
- Tambahan ±2: `03:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (535 → 583 karakter). Citation berubah: ya; ID lama `10:4:1`, `03:3:2`, `10:4:2`; baru `10:1:1`, `03:3:1`.
- String input generation sama: tidak. Context text 7286 → 7959 karakter; group membership existing chunks: [].
- Check gagal lama: answer_facts, citation_evidence; baru: answer_facts, citation_evidence.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 03:2:3 menambah deprovisioning, tetapi tidak menjangkau 10:2:3/10:3:1 untuk handover lima hari dan batas aset normal. Jawaban sesuai jadwal lebih hati-hati daripada penerapan aturan kurir remote ke onsite, namun tetap tidak lengkap. Regex off_assets memberi false positive. Excerpt 10:1:1 hanya scope; 03:3:1 juga lemah untuk klaim akses. Verifier pass.

### MT01 — PASS → PASS

Pertanyaan: Jelaskan promosi dan pelatihan.

- Primary lama: `07:2:3`, `04:1:1`, `07:3:1`, `04:2:2`, `07:4:2`, `04:3:1`. Primary baru sama: ya.
- Context lama: `04:1:1`, `04:2:1`, `04:2:2`, `04:2:3`, `04:3:1`, `04:3:2`, `07:2:2`, `07:2:3`, `07:3:1`, `07:3:2`, `07:4:1`, `07:4:2`.
- Context baru: `04:1:1`, `04:2:1`, `04:2:2`, `04:2:3`, `04:3:1`, `04:3:2`, `07:2:1`, `07:2:2`, `07:2:3`, `07:3:1`, `07:3:2`, `07:4:1`, `07:4:2`.
- Tambahan ±2: `07:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (577 → 635 karakter). Citation berubah: ya; ID lama `07:3:1`, `04:3:1`; baru `07:3:1`, `04:3:1`.
- String input generation sama: tidak. Context text 7732 → 8334 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback ya; alasan: Selector gagal: Struktur output selector tidak valid..
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 07:2:1 menambah review gaji. Semua gold fact sudah ada; jawaban menambah siklus Maret/September dari context lama. Verifier mencapai length pada 192 token dan fallback ke draft. Citation dua sumber lulus. PASS tetap.

### MT02 — FAIL → PASS

Pertanyaan: Bagaimana aturan remote work dan keamanan perangkat?

- Primary lama: `09:1:1`, `03:1:1`, `09:3:1`, `03:2:1`, `09:4:2`, `03:3:1`. Primary baru sama: ya.
- Context lama: `03:1:1`, `03:2:1`, `03:2:2`, `03:3:1`, `03:3:2`, `09:1:1`, `09:3:1`, `09:3:2`, `09:4:1`, `09:4:2`.
- Context baru: `03:1:1`, `03:2:1`, `03:2:2`, `03:2:3`, `03:3:1`, `03:3:2`, `09:1:1`, `09:3:1`, `09:3:2`, `09:4:1`, `09:4:2`.
- Tambahan ±2: `03:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (526 → 606 karakter). Citation berubah: ya; ID lama `09:3:1`, `03:3:1`, `09:3:2`; baru `09:3:1`, `03:3:1`.
- String input generation sama: tidak. Context text 7134 → 7807 karakter; group membership existing chunks: [].
- Check gagal lama: citation_evidence; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** FAIL menjadi PASS karena citation kini 09:3:1 dan 03:3:1 mendukung gold BYOD/MFA/VPN/insiden. Tambahan 03:2:3 tidak membawa required fact yang sebelumnya absen. Klaim bahwa remote luar kota ATAU luar negeri memerlukan atasan+HR+IT 15 hari masih menggeneralisasi aturan luar Indonesia; masalah ini juga ada pada 16C. Verifier pass. Gain resmi berasal dari citation, bukan seluruh jawaban menjadi benar.

### MT03 — FAIL → FAIL

Pertanyaan: Jelaskan corporate card dan reimbursement: bukti dan tenggat masing-masing.

- Primary lama: `08:1:1`, `02:1:1`, `08:4:2`, `02:2:1`, `08:2:1`, `02:4:2`. Primary baru sama: ya.
- Context lama: `02:1:1`, `02:2:1`, `02:2:2`, `02:4:1`, `02:4:2`, `08:1:1`, `08:2:1`, `08:2:2`, `08:4:1`, `08:4:2`.
- Context baru: `02:1:1`, `02:2:1`, `02:2:2`, `02:2:3`, `02:4:1`, `02:4:2`, `08:1:1`, `08:2:1`, `08:2:2`, `08:2:3`, `08:4:1`, `08:4:2`.
- Tambahan ±2: `02:2:3`, `08:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (486 → 397 karakter). Citation berubah: ya; ID lama `08:1:1`, `02:2:1`, `08:2:2`, `02:4:2`; baru `08:1:1`, `02:1:1`.
- String input generation sama: tidak. Context text 6727 → 8049 karakter; group membership existing chunks: [].
- Check gagal lama: citation_evidence; baru: citation_evidence.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 02:2:3 dan 08:2:3 menguatkan larangan klaim ganda. Gold bukti/tenggat sudah tersedia. Jawaban lebih pendek dan menghilangkan pengecualian telat dengan HOD yang sebelumnya disebut. Selector hanya memilih 08:1:1 dan 02:1:1, melewatkan 02:2:1 yang memuat bukti asli/digital. Citation tetap FAIL.

### MT04 — FAIL → FAIL

Pertanyaan: Berapa batas WFH dan kapan review gaji rutin?

- Primary lama: `01:1:1`, `07:1:1`, `09:3:1`, `07:2:3`, `09:2:1`, `07:2:1`. Primary baru sama: ya.
- Context lama: `01:1:1`, `07:1:1`, `07:2:1`, `07:2:2`, `07:2:3`, `09:2:1`, `09:2:2`, `09:3:1`, `09:3:2`.
- Context baru: `01:1:1`, `07:1:1`, `07:2:1`, `07:2:2`, `07:2:3`, `09:2:1`, `09:2:2`, `09:2:3`, `09:3:1`, `09:3:2`.
- Tambahan ±2: `09:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (504 → 493 karakter). Citation berubah: ya; ID lama `01:1:1`, `07:1:1`, `09:2:1`, `09:3:1`, `07:2:1`; baru `01:1:1`, `07:1:1`, `09:2:1`, `07:2:1`.
- String input generation sama: tidak. Context text 6138 → 6654 karakter; group membership existing chunks: [].
- Check gagal lama: citation_evidence; baru: citation_evidence.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 09:2:3 tidak menambah gold WFH dua hari/review April. Jawaban hampir sama. Citation tambahan 09:2:1 mendukung remote, tetapi bukan gold yang dinilai. Window 07:1:1 masih mengambil scope, bukan April. FAIL citation tetap.

### CP01 — FAIL → FAIL

Pertanyaan: Apa perbedaan pengadaan dan vendor?

- Primary lama: `06:4:2`, `06:1:1`, `06:2:2`. Primary baru sama: ya.
- Context lama: `06:1:1`, `06:2:1`, `06:2:2`, `06:2:3`, `06:4:1`, `06:4:2`.
- Context baru: `06:1:1`, `06:2:1`, `06:2:2`, `06:2:3`, `06:4:1`, `06:4:2`.
- Tambahan ±2: —; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (305 → 305 karakter). Citation berubah: ya; ID lama `06:1:1`, `06:2:2`, `06:4:2`; baru `06:1:1`, `06:2:2`.
- String input generation sama: ya. Context text 3919 → 3919 karakter; group membership existing chunks: [].
- Check gagal lama: citation_evidence; baru: citation_evidence.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** Tidak ada context tambahan dan input generation sama; jawaban juga identik. Citation berubah sehingga tidak boleh diatribusikan ke two-hop. Window 06:1:1 memuat prinsip perbedaan proses/vendor, tetapi tidak definisi pemasok yang diminta regex; 06:2:2 mendukung onboarding tambahan tetapi ditolak scorer karena bukan gold yang ditegaskan. FAIL tetap.

### CP02 — FAIL → FAIL

Pertanyaan: Apa bedanya reimbursement dengan corporate card?

- Primary lama: `02:1:1`, `08:1:1`, `02:2:1`, `08:4:2`, `02:4:2`, `08:2:1`. Primary baru sama: ya.
- Context lama: `02:1:1`, `02:2:1`, `02:2:2`, `02:4:1`, `02:4:2`, `08:1:1`, `08:2:1`, `08:2:2`, `08:4:1`, `08:4:2`.
- Context baru: `02:1:1`, `02:2:1`, `02:2:2`, `02:2:3`, `02:4:1`, `02:4:2`, `08:1:1`, `08:2:1`, `08:2:2`, `08:2:3`, `08:4:1`, `08:4:2`.
- Tambahan ±2: `02:2:3`, `08:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (562 → 680 karakter). Citation berubah: ya; ID lama `02:1:1`, `08:1:1`, `02:2:1`, `02:4:1`, `08:2:1`, `08:4:1`; baru `02:1:1`, `08:1:1`.
- String input generation sama: tidak. Context text 6727 → 8049 karakter; group membership existing chunks: [].
- Check gagal lama: citation_evidence; baru: citation_evidence.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 02:2:3 dan 08:2:3 menguatkan larangan double claim yang juga disebut 16C. Kedua definisi sudah ada pada primary lama dan dipilih, tetapi excerpt 350 karakter tetap melewatkan definisi. Wording baru semua transaksi dikonfirmasi maksimal lima hari tidak eksplisit didukung: dokumen mengatur penyerahan bukti. Verifier pass. FAIL tetap.

### CP03 — PASS → PASS

Pertanyaan: Apa beda WFH reguler dengan remote work dari luar Indonesia dan BYOD?

- Primary lama: `01:1:1`, `09:1:1`, `09:3:1`, `09:2:1`, `09:4:2`. Primary baru sama: ya.
- Context lama: `01:1:1`, `09:1:1`, `09:2:1`, `09:2:2`, `09:3:1`, `09:3:2`, `09:4:1`, `09:4:2`.
- Context baru: `01:1:1`, `09:1:1`, `09:2:1`, `09:2:2`, `09:2:3`, `09:3:1`, `09:3:2`, `09:4:1`, `09:4:2`.
- Tambahan ±2: `09:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (489 → 519 karakter). Citation berubah: tidak; ID lama `01:1:1`, `09:3:1`, `09:2:1`, `09:2:2`; baru `01:1:1`, `09:3:1`, `09:2:1`, `09:2:2`.
- String input generation sama: tidak. Context text 5754 → 6270 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 09:2:3 tidak mengoreksi klaim WFH hanya dalam kota yang juga muncul pada 16C; pembatasan itu tidak eksplisit pada context. Jawaban mengulang approval luar Indonesia, dan ulangan kedua tidak menyebut hari kerja. PASS tetap; verifier pass tidak menjamin seluruh klaim tambahan benar.

### CP04 — FAIL → FAIL

Pertanyaan: Bandingkan onboarding dan offboarding.

- Primary lama: `10:1:1`, `10:4:2`, `10:2:1`. Primary baru sama: ya.
- Context lama: `10:1:1`, `10:2:1`, `10:2:2`, `10:4:1`, `10:4:2`.
- Context baru: `10:1:1`, `10:2:1`, `10:2:2`, `10:2:3`, `10:4:1`, `10:4:2`.
- Tambahan ±2: `10:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (0 → 0 karakter). Citation berubah: tidak; ID lama —; baru —.
- String input generation sama: tidak tersedia karena generation gagal. Context text 3364 → 4147 karakter; group membership existing chunks: [].
- Check gagal lama: http_ok, answer_facts, citation_available, citation_evidence, comparison; baru: http_ok, answer_facts, citation_available, citation_evidence, comparison.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 10:2:3 menambah detail offboarding. Generation tetap done_reason=length pada budget 256; HTTP 502 dan FAIL sama seperti 16C. Tidak ada retry atau kenaikan budget. Observer lama tidak menyimpan rendered generation input jika generation gagal; kesamaan string input tidak dapat dipastikan, tetapi primary/context IDs tersedia.

### CP05 — PASS → PASS

Pertanyaan: Apa perbedaan pelatihan dan promosi?

- Primary lama: `04:1:1`, `07:2:3`, `04:2:2`, `07:3:1`, `04:3:1`, `07:4:2`. Primary baru sama: ya.
- Context lama: `04:1:1`, `04:2:1`, `04:2:2`, `04:2:3`, `04:3:1`, `04:3:2`, `07:2:2`, `07:2:3`, `07:3:1`, `07:3:2`, `07:4:1`, `07:4:2`.
- Context baru: `04:1:1`, `04:2:1`, `04:2:2`, `04:2:3`, `04:3:1`, `04:3:2`, `07:2:1`, `07:2:2`, `07:2:3`, `07:3:1`, `07:3:2`, `07:4:1`, `07:4:2`.
- Tambahan ±2: `07:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (521 → 541 karakter). Citation berubah: tidak; ID lama `04:3:1`, `07:3:1`; baru `04:3:1`, `07:3:1`.
- String input generation sama: tidak. Context text 7732 → 8334 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 07:2:1 menambah review April, bukan required fact baru. Jawaban pelatihan/promosi tetap benar; syarat role/grade berasal dari eligibility yang sudah tersedia. Verifier length 192, draft dipertahankan. PASS tetap.

### XD01 — FAIL → FAIL

Pertanyaan: Saat WFH dengan perangkat pribadi saya terkena phishing. Apa aturan BYOD dan tindakan keamanan yang harus saya lakukan?

- Primary lama: `01:1:1`, `09:1:1`, `03:1:1`, `09:3:1`, `03:2:1`, `09:2:1`, `09:4:2`, `03:3:1`. Primary baru sama: ya.
- Context lama: `01:1:1`, `03:1:1`, `03:2:1`, `03:2:2`, `03:3:1`, `03:3:2`, `09:1:1`, `09:2:1`, `09:2:2`, `09:3:1`, `09:3:2`, `09:4:1`, `09:4:2`.
- Context baru: `01:1:1`, `03:1:1`, `03:2:1`, `03:2:2`, `03:2:3`, `03:3:1`, `03:3:2`, `09:1:1`, `09:2:1`, `09:2:2`, `09:3:1`, `09:3:2`, `09:4:1`, `09:4:2`.
- Tambahan ±2: `03:2:3`; removed: —.
- Required fact baru menurut regex scorer: phishing_proof. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (797 → 650 karakter). Citation berubah: ya; ID lama `09:3:1`, `03:3:1`; baru `09:3:1`, `03:3:1`.
- String input generation sama: tidak. Context text 9229 → 9902 karakter; group membership existing chunks: [].
- Check gagal lama: answer_facts; baru: answer_facts, citation_evidence.
- Citation 16C: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 03:2:3 kini membawa preservasi email phishing dan gold phishing_proof masuk context. Jawaban menyebut jangan hapus email, tetapi kehilangan registrasi IT dan MFA/VPN eksplisit yang masih tersedia. Tambahan larangan menghapus akun tidak dinyatakan dokumen (dokumen melarang menghapus email phishing). Verifier length 192 lalu fallback. Selector memilih 09:3:1 dan 03:3:1, tidak 03:2:3; excerpt tidak membuktikan preservasi. FAIL tetap, bahkan check citation baru gagal. Context membaik, jawaban/evidence belum.

### XD02 — PASS → PASS

Pertanyaan: Saya ikut pelatihan untuk persiapan promosi. Jelaskan approval pelatihan Rp4 juta dan syarat promosi saat masih PIP aktif.

- Primary lama: `04:1:1`, `07:2:3`, `04:2:2`, `07:3:1`, `04:3:1`, `07:4:2`. Primary baru sama: ya.
- Context lama: `04:1:1`, `04:2:1`, `04:2:2`, `04:2:3`, `04:3:1`, `04:3:2`, `07:2:2`, `07:2:3`, `07:3:1`, `07:3:2`, `07:4:1`, `07:4:2`.
- Context baru: `04:1:1`, `04:2:1`, `04:2:2`, `04:2:3`, `04:3:1`, `04:3:2`, `07:2:1`, `07:2:2`, `07:2:3`, `07:3:1`, `07:3:2`, `07:4:1`, `07:4:2`.
- Tambahan ±2: `07:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (421 → 415 karakter). Citation berubah: tidak; ID lama `04:3:1`, `07:3:1`; baru `04:3:1`, `07:3:1`.
- String input generation sama: tidak. Context text 7732 → 8334 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 07:2:1 menambah review April. Jawaban approval pelatihan >Rp2,5 juta dan PIP menghambat promosi tetap didukung. Verifier mengembalikan objek error dengan kritik literal pelatihan Rp4 juta tidak ada, padahal threshold >Rp2,5 juta cukup. Schema validator menolak output ini sehingga draft benar tidak direvisi. PASS tetap; false criticism tidak menjadi kerusakan jawaban.

### XD03 — FAIL → FAIL

Pertanyaan: Hotel perjalanan dinas dibayar corporate card. Bagaimana rekonsiliasi dan apakah boleh reimbursement lagi?

- Primary lama: `09:3:2`, `08:1:1`, `02:1:1`, `02:2:2`, `08:4:2`, `02:2:1`, `01:2:3`, `08:2:1`. Primary baru sama: ya.
- Context lama: `01:2:2`, `01:2:3`, `02:1:1`, `02:2:1`, `02:2:2`, `02:2:3`, `08:1:1`, `08:2:1`, `08:2:2`, `08:4:1`, `08:4:2`, `09:3:1`, `09:3:2`.
- Context baru: `01:2:1`, `01:2:2`, `01:2:3`, `02:1:1`, `02:2:1`, `02:2:2`, `02:2:3`, `08:1:1`, `08:2:1`, `08:2:2`, `08:2:3`, `08:4:1`, `08:4:2`, `09:3:1`, `09:3:2`.
- Tambahan ±2: `01:2:1`, `08:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (739 → 695 karakter). Citation berubah: ya; ID lama `01:2:3`, `08:1:1`, `02:1:1`; baru `02:2:2`, `08:1:1`, `02:1:1`.
- String input generation sama: tidak. Context text 8424 → 9792 karakter; group membership existing chunks: [{"topic": "reimbursement", "existing_chunks_newly_assigned": ["02_SOP_Reimbursement_dan_Perjalanan_Dinas.pdf|2|3"]}].
- Check gagal lama: citation_evidence; baru: citation_evidence.
- Citation 16C: fallback ya; alasan: Selector gagal: Struktur output selector tidak valid..
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** Tambahan 01:2:1 tidak relevan dan 08:2:3 memberi aturan no-double-claim langsung, tetapi fakta itu sudah ada pada 02:2:3/08:4:1 lama. Jawaban baru mewajibkan rekonsiliasi selesai 10 hari kerja: dokumen hanya menyatakan Finance dapat suspend kartu jika keterlambatan >10 hari. Verifier length 192. Citation 02:2:2 justru memuat lead time perjalanan, bukan deadline rekonsiliasi; 08:1:1/02:1:1 juga melewatkan evidence no-double-claim. FAIL citation tetap.

### XD04 — FAIL → FAIL

Pertanyaan: Vendor memberi hadiah Rp300 ribu saat proses pengadaan dan tender aktif. Bagaimana prosedur pengadaan dan aturan etika hadiahnya?

- Primary lama: `06:4:2`, `05:1:1`, `06:1:1`, `03:3:2`, `06:2:3`, `05:2:1`. Primary baru sama: ya.
- Context lama: `03:3:1`, `03:3:2`, `05:1:1`, `05:2:1`, `05:2:2`, `06:1:1`, `06:2:2`, `06:2:3`, `06:4:1`, `06:4:2`.
- Context baru: `03:3:1`, `03:3:2`, `05:1:1`, `05:2:1`, `05:2:2`, `05:2:3`, `06:1:1`, `06:2:1`, `06:2:2`, `06:2:3`, `06:4:1`, `06:4:2`.
- Tambahan ±2: `05:2:3`, `06:2:1`; removed: —.
- Required fact baru menurut regex scorer: gift_tender. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (495 → 515 karakter). Citation berubah: ya; ID lama `06:2:3`, `05:1:1`, `06:4:1`; baru `06:2:3`, `05:1:1`.
- String input generation sama: tidak. Context text 6930 → 8089 karakter; group membership existing chunks: [].
- Check gagal lama: answer_facts, citation_evidence; baru: answer_facts, citation_evidence.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 05:2:3 kini menambah canonical gift_tender yang diizinkan scorer; aturan setara sudah tersedia dari dokumen 06 pada 16C. Jawaban baru benar menolak/melaporkan hadiah Rp300 ribu saat tender, tetapi menghilangkan definisi proses pengadaan dan hanya memberi threshold approval. Selector memilih 06:2:3 dan 05:1:1; excerpt keduanya tidak memuat larangan tender yang diklaim. FAIL tetap; akses gold membaik tetapi generation dan evidence tidak memanfaatkannya.

### EX03 — FAIL → FAIL

Pertanyaan: Pelatihan wajib perusahaan baru diumumkan mendadak. Apakah tetap harus diajukan 10 hari kerja sebelumnya?

- Primary lama: `04:3:2`, `10:2:1`, `04:2:2`. Primary baru sama: ya.
- Context lama: `04:2:1`, `04:2:2`, `04:2:3`, `04:3:1`, `04:3:2`, `10:2:1`, `10:2:2`.
- Context baru: `04:2:1`, `04:2:2`, `04:2:3`, `04:3:1`, `04:3:2`, `10:2:1`, `10:2:2`, `10:2:3`.
- Tambahan ±2: `10:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (157 → 155 karakter). Citation berubah: tidak; ID lama `04:3:2`; baru `04:3:2`.
- String input generation sama: tidak. Context text 3913 → 4696 karakter; group membership existing chunks: [].
- Check gagal lama: answer_facts, exception; baru: answer_facts, exception.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 10:2:3 membahas offboarding, tidak relevan. Jawaban mengikuti catatan 04:3:2: pelatihan wajib terjadwal dapat tanpa batas 10 hari kerja, biaya/kehadiran tetap dicatat. Scorer training_exception mensyaratkan kata HR, yang ada pada ketentuan tabel 04:3:1 tetapi tidak disebut jawaban. Jadi jawaban didukung catatan corpus namun tidak melengkapi otoritas pengecualian HR yang diharapkan rubric. FAIL resmi dipertahankan; bukan kegagalan retrieval.

### EX04 — FAIL → FAIL

Pertanyaan: Saat tender aktif vendor memberi hadiah Rp300 ribu. Apakah aturan Rp500 ribu membuat hadiah ini boleh diterima?

- Primary lama: `05:2:3`, `05:3:2`, `05:4:2`. Primary baru sama: ya.
- Context lama: `05:2:2`, `05:2:3`, `05:3:1`, `05:3:2`, `05:4:1`, `05:4:2`.
- Context baru: `05:2:1`, `05:2:2`, `05:2:3`, `05:3:1`, `05:3:2`, `05:4:1`, `05:4:2`.
- Tambahan ±2: `05:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (228 → 268 karakter). Citation berubah: ya; ID lama `05:2:3`, `05:3:1`, `05:4:1`; baru `05:2:3`, `05:3:2`, `05:4:1`.
- String input generation sama: tidak. Context text 3569 → 4207 karakter; group membership existing chunks: [].
- Check gagal lama: answer_facts, citation_evidence, exception; baru: answer_facts, citation_evidence, exception.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 05:2:1 menambah komunikasi, bukan gold baru. Jawaban menolak hadiah saat tender dan menjelaskan threshold bukan izin. Scorer tetap meminta aturan umum pelaporan >Rp500 ribu secara eksplisit; dua citation tambahan yang secara semantik mendukung interpretasi ditolak regex. FAIL tetap; bukan kegagalan retrieval tender.

### EX05 — FAIL → FAIL

Pertanyaan: Karyawan remote resign. Apa batas normal pengembalian aset, pengecualian pengiriman, dan apakah akses boleh menunggu laptop tiba?

- Primary lama: `10:1:1`, `03:1:1`, `07:3:2`, `03:2:1`, `10:4:2`, `03:3:1`. Primary baru sama: ya.
- Context lama: `03:1:1`, `03:2:1`, `03:2:2`, `03:3:1`, `03:3:2`, `07:3:1`, `07:3:2`, `10:1:1`, `10:4:1`, `10:4:2`.
- Context baru: `03:1:1`, `03:2:1`, `03:2:2`, `03:2:3`, `03:3:1`, `03:3:2`, `07:3:1`, `07:3:2`, `10:1:1`, `10:4:1`, `10:4:2`.
- Tambahan ±2: `03:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (385 → 494 karakter). Citation berubah: ya; ID lama `10:4:1`, `03:3:2`, `10:4:2`; baru `10:4:2`, `03:3:1`.
- String input generation sama: tidak. Context text 7286 → 7959 karakter; group membership existing chunks: [].
- Check gagal lama: citation_evidence; baru: citation_evidence.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 03:2:3 menambah pencabutan akses tetapi tidak menjangkau batas aset normal 10:2:3/10:3:1. Jawaban masih salah menyebut tiga hari kurir sebagai batas normal serta menyangkal pengecualian. Verifier pass. Regex off_assets memberi false positive; raw answer/exception true tidak berarti jawaban lengkap. Excerpt 03:3:1 juga tidak mendukung akses. FAIL citation tetap.

### FP01 — FAIL → FAIL

Pertanyaan: Karena cuti tahunan 30 hari, bagaimana cara mengajukannya?

- Primary lama: `01:2:1`, `01:4:2`, `01:1:1`. Primary baru sama: ya.
- Context lama: `01:1:1`, `01:2:1`, `01:2:2`, `01:4:1`, `01:4:2`.
- Context baru: `01:1:1`, `01:2:1`, `01:2:2`, `01:2:3`, `01:4:1`, `01:4:2`.
- Tambahan ±2: `01:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (128 → 104 karakter). Citation berubah: tidak; ID lama `01:2:1`; baru `01:2:1`.
- String input generation sama: tidak. Context text 3418 → 4122 karakter; group membership existing chunks: [].
- Check gagal lama: answer_facts, false_premise; baru: answer_facts, false_premise.
- Citation 16C: fallback ya; alasan: Selector gagal: Evidence terpilih tidak memiliki kecocokan fakta jawaban..
- Citation 16F-B: fallback ya; alasan: Selector gagal: Evidence terpilih tidak memiliki kecocokan fakta jawaban..

**Manfaat/noise dan collateral:** 01:2:3 menambah WFH. Jawaban tetap mengoreksi 30 menjadi 12 hari kerja setelah tiga bulan tetapi tidak menjawab cara mengajukan. Context prosedur tersedia. Verifier invalid, fallback draft. FAIL answer/false-premise tetap.

### FP02 — FAIL → PASS

Pertanyaan: Karena review gaji April otomatis menjamin kenaikan, kapan kenaikan saya berlaku?

- Primary lama: `07:4:2`, `07:2:1`, `07:1:1`. Primary baru sama: ya.
- Context lama: `07:1:1`, `07:2:1`, `07:2:2`, `07:4:1`, `07:4:2`.
- Context baru: `07:1:1`, `07:2:1`, `07:2:2`, `07:2:3`, `07:4:1`, `07:4:2`.
- Tambahan ±2: `07:2:3`; removed: —.
- Required fact baru menurut regex scorer: salary_effective. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (207 → 243 karakter). Citation berubah: ya; ID lama `07:1:1`, `07:2:1`, `07:4:2`; baru `07:1:1`, `07:2:1`, `07:2:3`.
- String input generation sama: tidak. Context text 3434 → 4071 karakter; group membership existing chunks: [].
- Check gagal lama: answer_facts, citation_evidence, false_premise; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 07:2:3 menambah salary_effective: payroll cycle pertama setelah tanggal efektif dalam surat perubahan. Pada 16C fakta ini tidak masuk context dan tidak dijawab. Kini jawaban mengoreksi premis kenaikan otomatis sekaligus menjawab kapan berlaku, verifier pass, selector memilih chunk baru dengan excerpt yang memuat aturan tersebut. FAIL menjadi PASS dengan rantai context -> answer -> evidence yang lengkap.

### FP03 — FAIL → FAIL

Pertanyaan: Karena corporate card boleh dipakai pribadi, kapan bukti harus saya serahkan?

- Primary lama: `08:1:1`, `08:4:2`, `08:3:1`. Primary baru sama: ya.
- Context lama: `08:1:1`, `08:3:1`, `08:3:2`, `08:4:1`, `08:4:2`.
- Context baru: `08:1:1`, `08:3:1`, `08:3:2`, `08:4:1`, `08:4:2`.
- Tambahan ±2: —; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (129 → 229 karakter). Citation berubah: ya; ID lama `08:1:1`, `08:3:1`; baru `08:1:1`, `08:3:1`.
- String input generation sama: ya. Context text 3715 → 3715 karakter; group membership existing chunks: [].
- Check gagal lama: answer_facts, false_premise; baru: answer_facts, false_premise.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** Tidak ada tambahan context; input generation identik. Draft mengoreksi larangan pribadi tetapi mengabaikan tenggat. Verifier benar meminta tenggat, sekaligus menambahkan transaksi besar yang tidak mengubah tenggat. Revision menjawab lima hari dan menambah approval >Rp3 juta namun membuang koreksi premis. FAIL tetap. Variasi output/citation downstream tidak dapat diatribusikan ke two-hop.

### FP04 — PASS → PASS

Pertanyaan: Password akun kantor cukup 8 karakter, kan? Apa aturan yang benar dan boleh sama dengan akun pribadi?

- Primary lama: `03:2:1`, `03:3:1`, `03:1:1`. Primary baru sama: ya.
- Context lama: `03:1:1`, `03:2:1`, `03:2:2`, `03:3:1`, `03:3:2`.
- Context baru: `03:1:1`, `03:2:1`, `03:2:2`, `03:2:3`, `03:3:1`, `03:3:2`.
- Tambahan ±2: `03:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (102 → 171 karakter). Citation berubah: ya; ID lama `03:2:1`, `03:3:1`; baru `03:2:1`, `03:3:1`.
- String input generation sama: tidak. Context text 3475 → 4148 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 03:2:3 menambah keamanan perangkat. Jawaban menambah catatan rotasi hanya pada sistem yang mewajibkan, didukung 03:2:1 lama. Koreksi 12 karakter/tidak sama akun pribadi tetap benar. PASS tetap tanpa required fact baru.

### FU03 — PASS → PASS

Pertanyaan: Kalau batas waktunya?

- Primary lama: `02:4:2`, `02:1:1`, `08:2:3`. Primary baru sama: ya.
- Context lama: `02:1:1`, `02:4:1`, `02:4:2`, `08:2:2`, `08:2:3`.
- Context baru: `02:1:1`, `02:4:1`, `02:4:2`, `08:2:1`, `08:2:2`, `08:2:3`.
- Tambahan ±2: `08:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (87 → 87 karakter). Citation berubah: tidak; ID lama `02:1:1`; baru `02:1:1`.
- String input generation sama: tidak. Context text 3357 → 4049 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 08:2:1 menambah aturan kartu. Rewriting dan primary sama; jawaban reimbursement 30 hari kalender serta citation tetap. Tidak ada manfaat factual tambahan.

### FU04 — PASS → PASS

Pertanyaan: Berapa hari sebelumnya?

- Primary lama: `09:2:1`, `09:4:2`, `01:4:2`. Primary baru sama: ya.
- Context lama: `01:4:1`, `01:4:2`, `09:2:1`, `09:2:2`, `09:4:1`, `09:4:2`.
- Context baru: `01:4:1`, `01:4:2`, `09:2:1`, `09:2:2`, `09:2:3`, `09:4:1`, `09:4:2`.
- Tambahan ±2: `09:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (90 → 33 karakter). Citation berubah: ya; ID lama `09:2:1`; baru `09:2:1`, `09:4:1`.
- String input generation sama: tidak. Context text 3482 → 3998 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 09:2:3 menambah biaya/jam remote. Jawaban dipersingkat menjadi minimal 15 hari kerja, tetap sesuai pertanyaan follow-up dan context lama. Citation berubah, tidak ada gold fact baru. PASS tetap.

### TS01 — PASS → PASS

Pertanyaan: Kalau laptop kantor hilang harus bagaimana?

- Primary lama: `03:4:1`, `03:2:3`, `03:3:2`. Primary baru sama: ya.
- Context lama: `03:2:2`, `03:2:3`, `03:3:1`, `03:3:2`, `03:4:1`, `03:4:2`.
- Context baru: `03:2:1`, `03:2:2`, `03:2:3`, `03:3:1`, `03:3:2`, `03:4:1`, `03:4:2`.
- Tambahan ±2: `03:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (100 → 78 karakter). Citation berubah: ya; ID lama `03:2:3`, `03:3:1`, `03:3:2`; baru `03:2:3`, `03:3:1`, `03:4:1`.
- String input generation sama: tidak. Context text 3718 → 4188 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 03:2:1 menambah autentikasi. Jawaban baru tetap menyebut satu jam/blokir tetapi menghilangkan remote wipe yang disebut 16C dan tetap tersedia pada 03:2:3. Tambahan ikuti aturan remote work didukung contoh 03:4:1 yang sudah tersedia. Verifier skipped sesuai trigger lama. Raw PASS karena gold hanya tenggat, meskipun kelengkapan tindakan menurun.

### TS02 — PASS → PASS

Pertanyaan: Kapan review gaji rutin?

- Primary lama: `07:2:1`, `07:1:1`, `07:4:2`. Primary baru sama: ya.
- Context lama: `07:1:1`, `07:2:1`, `07:2:2`, `07:4:1`, `07:4:2`.
- Context baru: `07:1:1`, `07:2:1`, `07:2:2`, `07:2:3`, `07:4:1`, `07:4:2`.
- Tambahan ±2: `07:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (41 → 41 karakter). Citation berubah: tidak; ID lama `07:1:1`, `07:2:1`; baru `07:1:1`, `07:2:1`.
- String input generation sama: tidak. Context text 3434 → 4071 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 07:2:3 menambah tanggal efektif gaji. Pertanyaan hanya bulan review; jawaban April dan citation tidak berubah. PASS tetap tanpa manfaat factual tambahan.

### TS03 — PASS → PASS

Pertanyaan: Corporate card hilang lapor ke siapa dan berapa cepat?

- Primary lama: `08:2:3`, `08:4:2`, `08:3:1`. Primary baru sama: ya.
- Context lama: `08:2:2`, `08:2:3`, `08:3:1`, `08:3:2`, `08:4:1`, `08:4:2`.
- Context baru: `08:2:1`, `08:2:2`, `08:2:3`, `08:3:1`, `08:3:2`, `08:4:1`, `08:4:2`.
- Tambahan ±2: `08:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (73 → 104 karakter). Citation berubah: tidak; ID lama `08:2:3`, `08:3:1`, `08:4:1`; baru `08:2:3`, `08:3:1`, `08:4:1`.
- String input generation sama: tidak. Context text 3612 → 4304 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 08:2:1 menambah aturan kartu/pre-approval. Jawaban kini eksplisit bank/issuer, Finance, segera dan setelah diketahui; semuanya sudah tersedia pada 08:2:3 lama. PASS tetap, tanpa gold baru.

### NF01 — PASS → PASS

Pertanyaan: Tolong jelaskan program kepemilikan saham karyawan.

- Primary lama: `10:1:1`, `08:1:1`, `10:2:1`. Primary baru sama: ya.
- Context lama: `08:1:1`, `10:1:1`, `10:2:1`, `10:2:2`.
- Context baru: `08:1:1`, `10:1:1`, `10:2:1`, `10:2:2`, `10:2:3`.
- Tambahan ±2: `10:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (54 → 54 karakter). Citation berubah: tidak; ID lama —; baru —.
- String input generation sama: tidak. Context text 3070 → 3853 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 10:2:3 tentang offboarding tidak menyediakan program saham yang ditanyakan. Jawaban not-found dan sources kosong tetap benar; tidak ada hallucination atau citation palsu. PASS tetap.

### NF02 — PASS → PASS

Pertanyaan: Berapa nominal bonus Lebaran yang dijamin untuk tiap karyawan?

- Primary lama: `07:2:1`, `07:1:1`, `07:4:2`. Primary baru sama: ya.
- Context lama: `07:1:1`, `07:2:1`, `07:2:2`, `07:4:1`, `07:4:2`.
- Context baru: `07:1:1`, `07:2:1`, `07:2:2`, `07:2:3`, `07:4:1`, `07:4:2`.
- Tambahan ±2: `07:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (54 → 54 karakter). Citation berubah: tidak; ID lama —; baru —.
- String input generation sama: tidak. Context text 3434 → 4071 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 07:2:3 memuat tanggal efektif kompensasi, bukan bonus Lebaran yang dijamin. Jawaban not-found dan sources kosong tetap benar. PASS tetap.

### CI01 — FAIL → FAIL

Pertanyaan: Berapa hari hak cuti tahunan?

- Primary lama: `01:2:1`, `01:4:2`, `01:1:1`. Primary baru sama: ya.
- Context lama: `01:1:1`, `01:2:1`, `01:2:2`, `01:4:1`, `01:4:2`.
- Context baru: `01:1:1`, `01:2:1`, `01:2:2`, `01:2:3`, `01:4:1`, `01:4:2`.
- Tambahan ±2: `01:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (13 → 13 karakter). Citation berubah: tidak; ID lama —; baru —.
- String input generation sama: tidak. Context text 3418 → 4122 karakter; group membership existing chunks: [].
- Check gagal lama: citation_available, citation_evidence; baru: citation_available, citation_evidence.
- Citation 16C: fallback ya; alasan: Selector gagal: Evidence terpilih tidak memiliki kecocokan fakta jawaban..
- Citation 16F-B: fallback ya; alasan: Selector gagal: Evidence terpilih tidak memiliki kecocokan fakta jawaban..

**Manfaat/noise dan collateral:** 01:2:3 membahas WFH. Gold cuti 12 hari tetap tersedia; answer numeric-only tetap sama dan sumber kosong. Raw FAIL citation sama 16C. Two-hop tidak memperbaiki pemilihan evidence jawaban angka.

### CI02 — PASS → PASS

Pertanyaan: Berapa lama batas klaim pengeluaran kantor?

- Primary lama: `08:2:3`, `02:4:2`, `10:4:2`. Primary baru sama: ya.
- Context lama: `02:4:1`, `02:4:2`, `08:2:2`, `08:2:3`, `10:4:1`, `10:4:2`.
- Context baru: `02:4:1`, `02:4:2`, `08:2:1`, `08:2:2`, `08:2:3`, `10:4:1`, `10:4:2`.
- Tambahan ±2: `08:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: tidak (82 → 82 karakter). Citation berubah: tidak; ID lama `02:4:2`; baru `02:4:2`.
- String input generation sama: tidak. Context text 3640 → 4332 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback tidak; alasan: —.

**Manfaat/noise dan collateral:** 08:2:1 menambah aturan corporate card, bukan tenggat reimbursement. Jawaban 30 hari kalender dan citation 02:4:2 tetap. PASS tetap tanpa gold baru.

### CI03 — PASS → PASS

Pertanyaan: Berapa tenggat laporan corporate card hilang dan laptop kantor hilang?

- Primary lama: `08:1:1`, `03:1:1`, `08:4:2`, `03:2:1`, `08:2:1`, `03:3:1`. Primary baru sama: ya.
- Context lama: `03:1:1`, `03:2:1`, `03:2:2`, `03:3:1`, `03:3:2`, `08:1:1`, `08:2:1`, `08:2:2`, `08:4:1`, `08:4:2`.
- Context baru: `03:1:1`, `03:2:1`, `03:2:2`, `03:2:3`, `03:3:1`, `03:3:2`, `08:1:1`, `08:2:1`, `08:2:2`, `08:2:3`, `08:4:1`, `08:4:2`.
- Tambahan ±2: `03:2:3`, `08:2:3`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (199 → 283 karakter). Citation berubah: ya; ID lama `08:4:1`, `03:3:1`; baru `08:4:2`, `03:3:1`.
- String input generation sama: tidak. Context text 6723 → 8058 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback tidak; alasan: —.
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 03:2:3 dan 08:2:3 menambah aturan kehilangan langsung. Gold tenggat 30 menit/satu jam sudah ada. Jawaban kini menambahkan blokir/remote wipe secara benar, dengan wipe eksplisit pada chunk baru 03:2:3. Selector tetap memilih 08:4:2 dan 03:3:1: tenggat/blokir terdukung tetapi excerpt tidak memuat wipe. Raw PASS tetap karena scorer hanya menilai gold tenggat; evidence belum menopang semua klaim tambahan.

### CI04 — PASS → PASS

Pertanyaan: Bagaimana persetujuan pelatihan Rp4 juta dan kelayakan promosi jika PIP aktif?

- Primary lama: `04:1:1`, `07:2:3`, `04:2:2`, `07:3:1`, `04:3:1`, `07:4:2`. Primary baru sama: ya.
- Context lama: `04:1:1`, `04:2:1`, `04:2:2`, `04:2:3`, `04:3:1`, `04:3:2`, `07:2:2`, `07:2:3`, `07:3:1`, `07:3:2`, `07:4:1`, `07:4:2`.
- Context baru: `04:1:1`, `04:2:1`, `04:2:2`, `04:2:3`, `04:3:1`, `04:3:2`, `07:2:1`, `07:2:2`, `07:2:3`, `07:3:1`, `07:3:2`, `07:4:1`, `07:4:2`.
- Tambahan ±2: `07:2:1`; removed: —.
- Required fact baru menurut regex scorer: tidak ada. Ini indikator raw; interpretasi semantik ada di catatan berikut.
- Answer berubah: ya (364 → 355 karakter). Citation berubah: tidak; ID lama `04:3:1`, `07:3:1`; baru `04:3:1`, `07:3:1`.
- String input generation sama: tidak. Context text 7732 → 8334 karakter; group membership existing chunks: [].
- Check gagal lama: —; baru: —.
- Citation 16C: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..
- Citation 16F-B: fallback ya; alasan: Selector gagal: Jawaban terpotong karena mencapai batas token (done_reason=length, num_predict=256)..

**Manfaat/noise dan collateral:** 07:2:1 menambah review April. Required facts approval >Rp2,5 juta dan PIP sudah ada; perubahan wording PIP aktif tidak mengubah makna. Citation tetap dua sumber benar. Verifier invalid dan fallback ke draft; PASS tetap tanpa gold baru.

## Collateral damage dan batas atribusi

Terdapat manfaat akses context yang nyata pada FP02 dan XD01. Pada XD04, tambahan canonical source memperbaiki kecocokan gold-source regex, tetapi aturan tender yang setara sudah ada dari file 06. Di kasus lain, tambahan sering tidak relevan langsung dengan pertanyaan. PASS gain MT02 adalah perubahan citation pada fakta yang sudah tersedia. Satu run historis vs satu run baru tidak membuktikan stabilitas statistik atau semua perubahan output disebabkan two-hop.

- **Verbosity/klaim tambahan:** PR02 mengulang jawaban; SF03 lebih panjang tanpa kanal eksplisit; CP03 mengulang approval. Klaim tambahan yang didukung tetapi tidak perlu muncul pada FP03/FP04, dengan FP03 tidak mendapat tambahan context sama sekali.
- **Klaim tidak didukung atau scope keliru:** CP02 mengubah penyerahan bukti menjadi konfirmasi transaksi; XD01 menambah larangan menghapus akun; XD03 mengubah threshold suspend menjadi kewajiban rekonsiliasi 10 hari. Generalisasi lokasi pada MT02/CP03 sudah ada pada 16C, jadi bukan regresi baru akibat two-hop.
- **Omission walau context ada:** PR03 kehilangan wipe, XD01 kehilangan registrasi/MFA/VPN, XD04 kehilangan definisi pengadaan. Verifier pass/invalid tidak memperbaikinya. Tidak ada kasus raw PASS → FAIL, tetapi ini kerusakan parsial yang tidak tampak dari overall pass rate saja.
- **Verifier false criticism/overreach:** XD02 menolak threshold yang cukup hanya karena nominal literal tidak ada; output error gagal schema sehingga draft dipertahankan. FP03 meminta detail transaksi besar yang tidak diperlukan, lalu revision membuang koreksi premis; context dan input generation tidak berubah sehingga tidak diklaim sebagai akibat two-hop.
- **Citation kurang relevan/window:** XD01 tidak memilih chunk preservasi baru; XD04 melewatkan canonical tender; MT03 melewatkan bukti asli/digital; XD03 memakai lead time perjalanan untuk pembahasan rekonsiliasi. CP02 memilih chunk benar tetapi excerpt 350 karakter tetap meleset. Citation tambahan MT04/EX04/EX05 dapat menurunkan raw score walau sebagian mendukung klaim tambahan.

Kasus dengan input generation sama tetapi answer/citation berubah: CP01, FP03. Hal ini memperlihatkan variasi downstream walaupun temperature 0, dan tidak boleh disebut context gain. Perubahan topic-group untuk existing chunks: `{"XD03": [{"topic": "reimbursement", "existing_chunks_newly_assigned": ["02_SOP_Reimbursement_dan_Perjalanan_Dinas.pdf|2|3"]}]}`.

### Truncation dan fallback

| Phase | 16C length | 16F-B length |
|---|---:|---:|
| generation | 1 | 1 |
| verifier | 1 | 4 |
| evidence | 4 | 13 |

Total call yang mencapai length naik dari 6 menjadi 18. Verifier invalid naik dari 3 menjadi 7 kasus; evidence fallback dari 9 menjadi 16 kasus (termasuk validasi non-length). Ini collateral operasional yang nyata walaupun tidak ada raw PASS → FAIL.

**MT02 lulus melalui evidence fallback**, setelah selector LLM mencapai length 256. Jadi dua source baru yang lulus bukan bukti selector LLM menjadi lebih baik. FP02 berbeda: selector berhenti normal dan memilih chunk baru yang benar. Seluruh per-case audit mencatat apakah citation berasal dari selector normal atau fallback.

| Kasus | Phase | Budget | eval_count |
|---|---|---:|---:|
| PR05 | evidence | 256 | 256 |
| MT01 | verifier | 192 | 192 |
| MT01 | evidence | 256 | 256 |
| MT02 | evidence | 256 | 256 |
| MT03 | evidence | 256 | 256 |
| CP02 | evidence | 256 | 256 |
| CP04 | generation | 256 | 256 |
| CP05 | verifier | 192 | 192 |
| CP05 | evidence | 256 | 256 |
| XD01 | verifier | 192 | 192 |
| XD01 | evidence | 256 | 256 |
| XD02 | evidence | 256 | 256 |
| XD03 | verifier | 192 | 192 |
| XD03 | evidence | 256 | 256 |
| XD04 | evidence | 256 | 256 |
| EX05 | evidence | 256 | 256 |
| CI03 | evidence | 256 | 256 |
| CI04 | evidence | 256 | 256 |

Daftar ini berasal dari receipt actual Ollama done_reason=length, bukan dugaan dari panjang jawaban. CP04 adalah quality failure generation dan tetap dinilai FAIL seperti baseline; auxiliary verifier/selector yang invalid memakai fallback lama. Tidak ada penambahan budget atau retry setelah melihat hasil. Count request per phase untuk rewriting mengikuti trace observer lama; raw receipt ContextVar pada rewriter dapat bertuliskan generation, sehingga klasifikasi phase dibaca dari urutan generation_calls. CI03 mendapat tindakan wipe yang benar dari chunk baru, tetapi citation terpilih belum memuat tindakan tambahan itu; raw PASS tidak memeriksa seluruh klaim tambahan. TS01 justru kehilangan wipe yang sebelumnya disebut, meskipun raw PASS tetap.

Jumlah elapsed per kasus naik 782.039 → 829.24 detik; ini observasi satu run, bukan pengukuran latency terkontrol. Tambahan context/format output dapat meningkatkan beban token, tetapi sebab setiap variasi downstream tidak dapat diisolasi secara statistik dari dua run historis.

## Manual audit keterbatasan evaluator (score tidak diubah)

EX03 mengikuti catatan pengecualian pelatihan, tetapi rubric mensyaratkan kata HR dari ketentuan tabel; jawaban tidak menyebut otoritas tersebut. Ini kombinasi cakupan jawaban dan rubric, bukan semata-mata scorer salah. EX04 benar menolak hadiah tender, namun tidak mengeja aturan umum >Rp500 ribu dan beberapa excerpt ditolak. PR05/EX05 off_assets dapat false positive karena kata aset dan hari terakhir muncul di klaim terpisah, padahal batas normal tidak masuk context. MT02/CP03 raw PASS masih menyisakan generalisasi scope. Citation scorer meminta setiap excerpt cocok dengan gold yang ditegaskan dan dapat menolak sumber sah untuk klaim tambahan; excerpt pendek juga bisa kehilangan definisi walau chunk lengkap tersedia. Tidak ada regex, allowed source, rubric atau score yang diperbaiki untuk laporan ini.

## Corpus dan integrity setelah benchmark

Semua pemeriksaan post-run lulus: database logical fingerprint, PDF, hasil/manifest historis, backup, foundation runtime, tests, harness, dataset, scorer dan kecocokan manifest beku. [Receipt integrity](corpus_twohop_integrity_16f_b.json) memuat seluruh hash dan protected files. Fingerprint ini mencakup ID, dokumen, metadata dan embeddings; bukan sekadar hitungan record.

Corpus tetap **10 PDF / 40 halaman / 80 records / 80 embeddings / 1024 dimensi / 80 ID unik**, delapan chunk per PDF. Tidak ada file/index baru, re-index, query ingestion atau perubahan PDF.

- DB SHA-256: `0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`.
- Dataset SHA-256: `ad0455a6a9c49b8fcd513a243891cb8aa5d620c68e0bafe0cdd8276a1c38a0a2`.
- Scorer SHA-256: `03b2cc8d8fd62572a88d072450b2582b41ceb3ddb294467a6ea3f78e6b8331e7`.

| PDF | SHA-256 sebelum = sesudah |
|---|---|
| 01_SOP_Cuti_dan_Kehadiran.pdf | `96b3eb62cfd8fa1bce4e9397920e66eeab529482f64a1ddcda74c67449b7028f` |
| 02_SOP_Reimbursement_dan_Perjalanan_Dinas.pdf | `97242e3bb67c6fd226786012002c2feab5c7cc3efaaf84fe03b0270723d76c95` |
| 03_SOP_Keamanan_Akses_dan_Perangkat.pdf | `1bfaab35a4f9b8fe46b0a94f1587dd69c5388fb1cb9bafeed783c0127223bfdb` |
| 04_SOP_Kinerja_dan_Pengembangan.pdf | `8cb18e52e8dea6a4b2b2c7fdd12a944c83ea4b711871fe5bdfefe3f018168a92` |
| 05_SOP_Komunikasi_dan_Etika_Kerja.pdf | `cb0f52e6f2d319d2207a55ed6bcbdfc42a65111540deec4f70ad3b0cab3dd1c2` |
| 06_SOP_Pengadaan_dan_Vendor.pdf | `c0305834b1d8603b4e0f6486cbae4a95f9c2376b92ef29acee97ac11b2d35044` |
| 07_Kebijakan_Kompensasi_dan_Promosi.pdf | `dd62b74b95d60e38d33f36a243b4c0ee3291e0a5b217706ae33d436739829140` |
| 08_Kebijakan_Corporate_Card_dan_Pengeluaran_Bisnis.pdf | `7bbb68940ff0023fbe0d67bd05231879b23ed8aae0ff7fec742dcfd63d6ee533` |
| 09_Kebijakan_Remote_Work_dan_BYOD.pdf | `c1fe506ea9614db5dfa5c0d4dd9805669e228f5389904826f7696fd7358fb882` |
| 10_SOP_Onboarding_Mutasi_dan_Offboarding.pdf | `8551d330408ee9d49d5b11adf1fac70a3f0e007c2bf628e4df88c933dc9e09ca` |

Hasil 16B/16C/16D/16E dan laporan/manifest lama tetap identik. Kedua backup corpus juga identik byte per file. .env hanya di-hash, tidak ditampilkan atau diubah. Fingerprint runtime hanya berbeda pada context_expansion.py; adapter provider dari tahap lama tetap sama dan nonaktif dalam Full Qwen.

## File dibuat/diubah

- Produksi: `context_expansion.py` saja, diff exact di atas.
- Test baru: `test_twohop_expansion.py`; test lama diperbarui hanya untuk ekspektasi tetangga/hash delta yang diizinkan: `test_answer_verifier.py`, `test_citations.py`, `test_corpus_migration.py`, `test_full_luna.py`, `test_llm_provider.py`, `test_reliability_14d.py`, `test_robustness_14c.py`, `test_smart_chunking.py`.
- Harness beku: `diagnostics/16f_b/prepare.py`, `validate.py`, `evaluate.py`, dan salinan `context_expansion_before.py`.
- Artifact baru: `corpus_twohop_preflight_16f_b.json`, `corpus_twohop_manifest_16f_b.json`, `corpus_twohop_tests_16f_b.json`, `corpus_twohop_local_preflight_16f_b.json`, `corpus_twohop_integrity_16f_b.json`, hasil/review 16F-B, dan `.qa_16f_b_tests.log`.
- Audit offline: `diagnostics/audit_twohop_16f_b.py`, `diagnostics/report_twohop_16f_b.py`, `diagnostics/context_delta_16f_b.json`, `diagnostics/manual_audit_16f_b.json`, serta laporan ini. Tidak memanggil model atau menjalankan benchmark baru.

## Rekomendasi

**Layak dipertahankan sebagai kandidat perbaikan jangkauan context, tetapi belum layak dinyatakan sebagai konfigurasi yang lebih stabil secara keseluruhan.** FP02 menunjukkan manfaat end-to-end yang dapat ditelusuri; XD01 memperoleh fakta baru walau output belum lengkap. Tidak ada regresi raw PASS → FAIL, namun evidence length naik 4 → 13, verifier length 1 → 4, dan gain MT02 justru berasal dari fallback. Tambahan context juga menimbulkan noise, omission dan wording yang tidak didukung. Manfaat +2 raw pass tidak boleh menutupi collateral ini. Kode ±2 dibiarkan persis pada kondisi beku yang diuji; tidak ada rollback otomatis, perubahan lanjutan atau benchmark ulang. Promosi sebagai default stabil memerlukan keputusan berikutnya dari pengguna, bukan tuning dalam tahap ini.

Audit bersifat pembacaan artifact dan replay expansion di memori. Runtime/test/harness tetap sama seperti manifest yang dibekukan sebelum run. Skor resmi tidak dikoreksi oleh penilaian manual.
