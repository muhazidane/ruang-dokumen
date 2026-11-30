# Tahap 16F-A — Retrieval & Evidence Failure Diagnostic

**Diagnosis only.** Hasil resmi 16E tetap **38/55**, 16D tetap 39/55. Tidak ada benchmark baru, semantic query baru, embedding baru, model call, re-index, atau perubahan runtime. Laporan menelusuri 14 shared failures dan memberi lampiran untuk 3 regresi baru (seluruh 17 kasus 16E yang gagal).

## Metode dan bukti integritas

Sumber utama: `evaluation_v2_result_16e_full_luna.json`, pembanding 16D, dataset/scorer beku, PDF aktif yang diekstrak ulang untuk pemeriksaan teks, dan `collection.get` pada Chroma aktif. Ranking/distance berasal dari trace resmi; tidak membuat query baru. Tidak diketahui apakah chunk yang tidak muncul berada pada rank 4 atau rank 80: bukti hanya menunjukkan tidak masuk Top 3 subquery tersebut. Tidak mencampur distance lintas subquery.

Pemeriksaan berhasil: **10 PDF /40 halaman /80 records /80 embeddings berdimensi 1024**, fingerprint DB sama `0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`. Seluruh chunk di trace sama teks/metadata-nya dengan Chroma aktif; teks setiap chunk aktif ada pada halaman PDF-nya; seluruh teks expanded context ada utuh pada final generation context. Tidak ditemukan truncation tambahan antara expansion dan generation.

30 gold facts unik yang dipakai pada 17 kasus mempunyai kutipan kanonis pada PDF aktif dan chunk indeks. **Tidak ditemukan corpus_missing_fact atau chunk yang hilang dari Chroma** untuk fakta yang ditelusuri. Exact quote bukan satu-satunya cara membuktikan fakta: ringkasan/parafrase diperiksa manual dan dibedakan dari regex evaluator.

Byte hash semua file root/runtime/dataset/scorer/hasil/laporan lama, frontend, requirements dan `.env` diperiksa sebelum/sesudah capture. [Companion JSON](diagnostics/retrieval_evidence_16f_a.json) memuat hash input, snapshot DB, 80 record teks/metadata (tanpa vector), ranking tersimpan, candidate expansion, gold spans, jawaban, dan bukti excerpt. [Validasi akhir](diagnostics/validation_16f_a.json) mencatat integritas dan hitungan. `.env` hanya di-hash, tidak dimuat atau disalin.

## Notasi dan definisi diagnosis

`DD:p:c` berarti `<nama_file_dengan_prefix_DD>|<page_number=p>|<chunk_number=c>`. Contoh `10:2:3` berarti `10_SOP_Onboarding_Mutasi_dan_Offboarding.pdf|2|3`. Semua ID lengkap ada dalam companion JSON.

| DD | Nama file |
| --- | --- |
| 01 | `01_SOP_Cuti_dan_Kehadiran.pdf` |
| 02 | `02_SOP_Reimbursement_dan_Perjalanan_Dinas.pdf` |
| 03 | `03_SOP_Keamanan_Akses_dan_Perangkat.pdf` |
| 04 | `04_SOP_Kinerja_dan_Pengembangan.pdf` |
| 05 | `05_SOP_Komunikasi_dan_Etika_Kerja.pdf` |
| 06 | `06_SOP_Pengadaan_dan_Vendor.pdf` |
| 07 | `07_Kebijakan_Kompensasi_dan_Promosi.pdf` |
| 08 | `08_Kebijakan_Corporate_Card_dan_Pengeluaran_Bisnis.pdf` |
| 09 | `09_Kebijakan_Remote_Work_dan_BYOD.pdf` |
| 10 | `10_SOP_Onboarding_Mutasi_dan_Offboarding.pdf` |

Pada tabel fakta: **lokasi kanonis** adalah chunk yang benar-benar memuat kutipan gold; **primary/expansion pendukung** juga boleh berupa ringkasan yang sepadan secara semantik. Status jawaban Ya/Parsial/Tidak adalah audit manual, bukan rescore. Bukti dipilih berarti ID ada pada evidence final; teks excerpt-nya masih diperiksa terpisah.

`retrieval_rank` dipakai bila bukti yang diperlukan tidak masuk raw Top 3; bukan klaim ranking lengkap. `context_expansion` berarti bukti tidak terjangkau cakupan perluasan saat ini; `missing_context` adalah dampaknya. Ketiganya dapat menandai kasus yang sama, bukan tiga kegagalan independen. `verifier` hanya dipakai bila ada masalah QC yang terbukti, bukan sekadar fakta tidak tersedia. `evidence_selection` mencakup coverage deterministik sesudah output model. `excerpt_window` dipakai untuk bagian penting yang ada pada chunk terpilih tetapi hilang pada excerpt. `evaluator_limitation` membedakan pembatasan sumber, false positive regex, atau penolakan citation sah untuk klaim tambahan.

Expansion saat ini hanya ±1 chunk pada halaman yang sama dari seed primary, tidak rekursif. Batas 16 chunk/10.000 karakter bukan penyebab kasus ini: semua candidate tetangga yang ada sudah diterima pada 17 kasus. Context 4–13 chunk dan 2.706–9.229 karakter teks (tidak termasuk label). Menaikkan cap saja tidak membuat neighbor baru dicari.

## Katalog fakta yang diverifikasi terhadap PDF aktif

Lokasi berikut memuat kalimat gold pada teks PDF/index, bukan hanya kecocokan regex. Salinan ringkasan lain yang relevan dijelaskan pada kasus. Normalisasi whitespace/tanda baca dipakai untuk mencari kutipan yang sama; tidak mengubah PDF atau chunk.

| Fact ID | Definisi gold pada dataset beku | Chunk dengan kutipan kanonis |
| --- | --- | --- |
| `cuti3` | Cuti terencana diajukan minimal 3 hari kerja sebelum tanggal cuti. | `01:2:1` |
| `cuti_approvers` | Ajukan minimal 3 hari kerja sebelumnya; perlu atasan langsung dan Head of Division. | `01:4:1` |
| `vendor_before_po` | Vendor baru harus melalui verifikasi sebelum menerima PO. | `06:2:2` |
| `vendor_identity` | Verifikasi minimal mencakup identitas legal, rekening pembayaran, konflik kepentingan, dan kesesuaian layanan. | `06:2:2` |
| `handover5` | Knowledge handover ditargetkan selesai minimal 5 hari kerja sebelum hari terakhir jika notice period memungkinkan. | `10:2:3` |
| `off_access` | Akses standar dan VPN dicabut paling lambat akhir hari kerja terakhir. | `03:2:3`, `10:2:3` |
| `off_assets` | Laptop, kartu akses, dan aset perusahaan dikembalikan paling lambat hari kerja terakhir | `10:2:3` |
| `promotion12` | Minimum 12 bulan pada role saat ini, kecuali pengecualian bisnis disetujui Head of Division dan HR. | `07:2:2` |
| `promotion_pip` | Tidak memiliki PIP aktif. | `04:2:3`, `07:2:2` |
| `training10` | Permintaan pelatihan minimal 10 hari kerja sebelum pelaksanaan. | `04:2:2` |
| `training_approval` | Biaya di atas Rp2.500.000: tambahan Head of Division. | `04:2:2` |
| `byod_register` | Perangkat pribadi harus terdaftar di IT sebelum mengakses email/VPN perusahaan. | `09:2:2` |
| `byod_mfa_vpn` | MFA dan VPN wajib untuk akses jarak jauh ke sistem internal. | `09:2:2` |
| `incident1` | Kehilangan perangkat, phishing, kebocoran data, atau akses tidak sah dilaporkan ke Service Desk atau Security maksimal 1 jam setelah diketahui. | `03:1:1` |
| `card5` | Bukti dan keterangan bisnis diserahkan maksimal 5 hari kerja setelah transaksi atau setelah kembali dari perjalanan, mana yang relevan. | `08:1:1` |
| `reimburse30` | Reimbursement diajukan maksimal 30 hari kalender setelah transaksi. | `02:1:1` |
| `bukti` | Bukti asli atau digital yang dapat diverifikasi wajib dilampirkan. | `02:2:1` |
| `reimburse_definition` | Reimbursement: penggantian biaya bisnis yang lebih dahulu dibayar karyawan. | `02:1:1` |
| `card_definition` | Corporate card: kartu pembayaran perusahaan yang diberikan kepada karyawan tertentu untuk biaya bisnis. | `08:1:1` |
| `phishing_proof` | Email phishing jangan dihapus sebelum Security meminta; gunakan kanal pelaporan resmi. | `03:2:3` |
| `card_no_double` | Transaksi corporate card tidak boleh diajukan lagi sebagai reimbursement pribadi. | `02:2:3`, `08:2:3` |
| `procurement_definition` | Pengadaan: proses memperoleh barang/jasa mulai dari kebutuhan, approval, pemilihan pemasok, sampai purchase order. | `06:1:1` |
| `gift_tender` | Selama tender atau pemilihan vendor aktif, hadiah dari vendor peserta tidak boleh diterima tanpa memandang nilai dan harus dilaporkan. | `05:2:3` |
| `reimburse_late` | Pengajuan setelah 30 hari kalender dapat ditolak Finance kecuali ada persetujuan tertulis Head of Division. | `02:2:1` |
| `training_exception` | Program wajib perusahaan dapat dikecualikan oleh HR. | `04:3:1` |
| `gift500` | Hadiah vendor di atas Rp500.000 wajib dilaporkan kepada HR. | `05:2:3` |
| `off_courier3` | karyawan remote dapat menggunakan kurir resmi maksimal 3 hari kerja setelah hari terakhir. | `10:2:3` |
| `cuti12` | Hak cuti tahunan tetap 12 hari kerja setelah masa kerja 3 bulan. | `01:1:1` |
| `salary_not_auto` | Review gaji reguler dilakukan setiap April dan bukan kenaikan otomatis. | `07:2:1` |
| `salary_effective` | Perubahan kompensasi berlaku pada payroll cycle pertama setelah tanggal efektif yang tercantum dalam surat perubahan. | `07:2:3` |

## Matriks 10 langkah

Langkah 1–3: PDF/goldspan dan keberadaan ID aktif ada di setiap baris fakta. Langkah 4–5: raw Top 3 dan expansion ditampilkan. Langkah 6–7: context serta jawaban Ya/Parsial/Tidak. Langkah 8–9: output selector mentah/final dan analisis window. Langkah 10: interpretasi rubric dan label root cause. Tidak menyimpulkan sebab hanya dari flag otomatis suspected_failure_layers.

### 1. PR05

**Pertanyaan:** Jelaskan prosedur offboarding: handover, pencabutan akses, dan pengembalian aset untuk karyawan onsite.

**Root cause:** `retrieval_rank`, `context_expansion`, `missing_context`, `verifier`, `evidence_selection`, `evaluator_limitation`. **Raw failed checks:** answer_facts, citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Apa prosedur onboarding, mutasi, dan offboarding atau keluar dari perusahaan? → #1 `10:1:1` (d=0.594575); #2 `07:3:2` (d=0.839647); #3 `10:4:2` (d=0.846176).
- Q2 — Apa ketentuan keamanan akun, akses, kata sandi, dan perangkat kantor? → #1 `03:1:1` (d=0.804908); #2 `03:2:1` (d=0.957204); #3 `03:3:1` (d=0.993504).

**Merged primary:** `10:1:1`, `03:1:1`, `07:3:2`, `03:2:1`, `10:4:2`, `03:3:1`. **Masuk melalui expansion:** `03:2:2`, `03:3:2`, `07:3:1`, `10:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `handover5` | Ya / `10:2:3` | — | — | Tidak | Tidak | — |
| `off_access` | Ya / `03:2:3`, `10:2:3` | `10:1:1`, `10:4:2` | `10:4:1` | Ya | Ya | `10:1:1` |
| `off_assets` | Ya / `10:2:3` | — | — | Tidak | Tidak | — |

**Selector mentah:** `10:1:1`. **Evidence final:** `10:1:1`, `03:3:1`. **Ditambahkan coverage pascaseleksi:** `03:3:1`.

**Jawaban final tersimpan:** 1. **Onboarding, mutasi, dan offboarding:** Saat offboarding, lakukan handover dan kembalikan aset perusahaan sesuai jadwal; akses harus dicabut paling lambat akhir hari kerja terakhir. Dokumen tidak merinci langkah handover atau jadwal pengembalian aset khusus untuk karyawan onsite. 2. **Keamanan akun:** Akses kerja diberikan sesuai kebutuhan peran dan ditinjau saat peran berubah; ketika karyawan keluar, akses dicabut paling lambat akhir hari kerja terakhir.

**Penelusuran context dan jawaban:** Handover 5 hari kerja dan batas normal pengembalian aset hari kerja terakhir ada pada 10:2:3 dan tabel 10:3:1. Keduanya tidak masuk primary maupun expansion. Seed dokumen 10 berada di halaman 1/4; expansion tidak menyeberang halaman. Untuk security, 03:2:1 hanya menambah 03:2:2, bukan 03:2:3. Aturan pencabutan akses tetap tersedia melalui 10:1:1/10:4:2, jadi bukan seluruh prosedur hilang.

**Pemilihan evidence/window 350:** Selector mentah memilih 10:1:1. Coverage deterministik sesudah selector menambahkan 03:3:1 demi grup security; sumber tambahan tidak melengkapi handover/aset. Excerpt 10:1:1 mendukung akses hari terakhir, tetapi tidak ada window yang dapat memulihkan handover/aset yang tidak pernah masuk context.

**Verifier dan evaluator:** Verifier meminta detail yang tidak tersedia dan mengeluarkan missing_point 180 karakter; validator menolaknya dan mempertahankan draft. Kegagalan handover nyata. Raw off_assets=true pada context/jawaban adalah false positive: aset dan hari terakhir muncul dalam klaim berbeda; tidak ada hubungan tenggat pengembalian normal. Penolakan citation tambahan juga dipengaruhi all-gold rule.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 2. MT02

**Pertanyaan:** Bagaimana aturan remote work dan keamanan perangkat?

**Root cause:** `evaluator_limitation`. **Raw failed checks:** citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Apa kebijakan remote work dan BYOD atau penggunaan perangkat pribadi? → #1 `09:1:1` (d=0.561894); #2 `09:3:1` (d=0.905159); #3 `09:4:2` (d=0.956265).
- Q2 — Apa ketentuan keamanan akun, akses, kata sandi, dan perangkat kantor? → #1 `03:1:1` (d=0.804908); #2 `03:2:1` (d=0.957204); #3 `03:3:1` (d=0.993504).

**Merged primary:** `09:1:1`, `03:1:1`, `09:3:1`, `03:2:1`, `09:4:2`, `03:3:1`. **Masuk melalui expansion:** `03:2:2`, `03:3:2`, `09:3:2`, `09:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `byod_register` | Ya / `09:2:2` | `09:3:1`, `09:4:2` | — | Ya | Ya | `09:3:1` |
| `byod_mfa_vpn` | Ya / `09:2:2` | `09:3:1`, `09:4:2` | — | Ya | Ya | `09:3:1` |
| `incident1` | Ya / `03:1:1` | `03:1:1`, `03:3:1` | — | Ya | Ya | `03:1:1`, `03:3:1` |

**Selector mentah:** `09:3:1`, `03:1:1`, `03:2:1`, `03:3:1`. **Evidence final:** `09:3:1`, `03:1:1`, `03:2:1`, `03:3:1`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** 1. **Remote work dan BYOD:** WFH reguler maksimal 2 hari kerja per minggu; remote dari luar kota lebih dari 5 hari memerlukan persetujuan atasan dan HR, sedangkan remote dari luar Indonesia memerlukan persetujuan atasan, HR, dan IT minimal 15 hari kerja sebelumnya. BYOD wajib terdaftar di IT, menggunakan MFA dan VPN, serta tidak menyimpan data sensitif secara permanen di perangkat; di Wi-Fi publik VPN wajib, dan jika VPN tidak tersedia, jangan akses sistem internal.  2. **Keamanan akun dan perangkat:** MFA wajib untuk email perusahaan, VPN, dan aplikasi berdata sensitif; akun kerja tidak boleh dipinjamkan, dan password minimal 12 karakter serta berbeda dari password akun pribadi. Kehilangan perangkat atau insiden keamanan harus dilaporkan maksimal 1 jam setelah diketahui; untuk perangkat hilang, minta pemblokiran akun/sesi aktif, dan IT dapat melakukan remote wipe pada managed profile perangkat pribadi.

**Penelusuran context dan jawaban:** Chunk operasional 09:2:2 tidak masuk, tetapi tabel 09:3:1 pada primary sudah memuat Registrasi IT + MFA + VPN. Insiden 1 jam tersedia pada 03:1:1. Semua fakta gold ada pada final context, disebut jawaban, dan didukung excerpt. Jangan menganggap absennya satu chunk kanonis sebagai hilangnya fakta bila ringkasannya cukup.

**Pemilihan evidence/window 350:** Selector memilih 09:3:1, 03:1:1, 03:2:1, 03:3:1. Sumber 03:2:1 mendukung klaim password/akun yang benar-benar disebut jawaban; scorer menolaknya karena bukan gold BYOD/insiden kasus ini. Tidak ada salah ID atau kutipan palsu.

**Verifier dan evaluator:** Root utama evaluator_limitation. Window 09:3:1 memang memotong qualifier permanen/lokal pada klaim tambahan penyimpanan data, tetapi ketiga gold facts sudah utuh di excerpt. Ini catatan traceability tambahan, bukan root raw failure. Jawaban >5 hari untuk luar kota juga tidak mengeja satuan kerja sebagaimana versi operasional; tidak mengubah skor resmi.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 3. MT03

**Pertanyaan:** Jelaskan corporate card dan reimbursement: bukti dan tenggat masing-masing.

**Root cause:** `excerpt_window`, `evaluator_limitation`. **Raw failed checks:** citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Apa aturan penggunaan corporate card atau kartu perusahaan untuk pengeluaran bisnis? → #1 `08:1:1` (d=0.595179); #2 `08:4:2` (d=0.765603); #3 `08:2:1` (d=0.807655).
- Q2 — Bagaimana ketentuan dan pengajuan reimbursement pengeluaran kantor? → #1 `02:1:1` (d=0.939046); #2 `02:2:1` (d=0.952143); #3 `02:4:2` (d=1.091796).

**Merged primary:** `08:1:1`, `02:1:1`, `08:4:2`, `02:2:1`, `08:2:1`, `02:4:2`. **Masuk melalui expansion:** `02:2:2`, `02:4:1`, `08:2:2`, `08:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `card5` | Ya / `08:1:1` | `08:1:1`, `08:4:2` | `08:2:2` | Ya | Ya | `08:1:1` |
| `reimburse30` | Ya / `02:1:1` | `02:1:1`, `02:4:2` | — | Ya | Ya | `02:1:1` |
| `bukti` | Ya / `02:2:1` | `02:2:1` | — | Ya | Ya | `02:2:1` |

**Selector mentah:** `08:1:1`, `08:2:1`, `02:2:1`, `02:1:1`. **Evidence final:** `08:1:1`, `02:2:1`, `08:2:1`, `02:1:1`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** 1. **Corporate card:** Hanya untuk biaya bisnis dan hanya boleh digunakan pemegang yang ditetapkan; transaksi pribadi dilarang. Bukti transaksi dan keterangan bisnis wajib diserahkan maksimal **5 hari kerja setelah transaksi atau setelah kembali dari perjalanan, mana yang relevan**. 2. **Reimbursement:** Wajib melampirkan bukti asli atau digital yang dapat diverifikasi; biaya tanpa struk sampai **Rp250.000** dapat memakai deklarasi kehilangan bukti maksimal **satu kali per bulan** dengan persetujuan atasan. Pengajuan maksimal **30 hari kalender setelah transaksi**; setelah itu dapat ditolak Finance kecuali ada persetujuan tertulis Head of Division.

**Penelusuran context dan jawaban:** Semua fakta utama sudah primary:08:1:1 untuk card 5 hari, 02:1:1 untuk reimbursement 30 hari, 02:2:1 untuk bukti asli/digital. Context dan final answer lengkap. Tidak ada alasan menambah Top K untuk fakta-fakta ini.

**Pemilihan evidence/window 350:** Selector memilih chunk bukti 02:2:1 yang tepat. Namun excerpt 341 karakter mengambil bagian akhir tentang biaya pribadi, tanpa struk dan klaim terlambat; kalimat bukti asli/digital di awal hilang. Angka 250.000/30 hari pada detail tambahan memberi banyak kecocokan pada heuristic window. Ini kegagalan memilih bagian teks, bukan salah memilih chunk bukti.

**Verifier dan evaluator:** Selain gap excerpt yang nyata, citation 08:2:1 mendukung klaim pemegang kartu tetapi bukan gold tenggat/bukti. Perbaikan window 02:2:1 saja belum membuat citation tambahan ini lolos all-gold rule. Kalimat bukti sendiri dapat muat utuh dalam 350 karakter.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 4. CP02

**Pertanyaan:** Apa bedanya reimbursement dengan corporate card?

**Root cause:** `excerpt_window`, `evaluator_limitation`. **Raw failed checks:** citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Bagaimana ketentuan dan pengajuan reimbursement pengeluaran kantor? → #1 `02:1:1` (d=0.939046); #2 `02:2:1` (d=0.952143); #3 `02:4:2` (d=1.091796).
- Q2 — Apa aturan penggunaan corporate card atau kartu perusahaan untuk pengeluaran bisnis? → #1 `08:1:1` (d=0.595179); #2 `08:4:2` (d=0.765603); #3 `08:2:1` (d=0.807655).

**Merged primary:** `02:1:1`, `08:1:1`, `02:2:1`, `08:4:2`, `02:4:2`, `08:2:1`. **Masuk melalui expansion:** `02:2:2`, `02:4:1`, `08:2:2`, `08:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `reimburse_definition` | Ya / `02:1:1` | `02:1:1` | — | Ya | Ya | `02:1:1` |
| `card_definition` | Ya / `08:1:1` | `08:1:1` | — | Ya | Ya | `08:1:1` |

**Selector mentah:** `02:1:1`, `02:2:1`, `08:1:1`, `08:2:1`, `08:2:2`. **Evidence final:** `02:1:1`, `08:1:1`, `02:2:1`, `08:2:1`, `08:2:2`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** 1. **Reimbursement:** Penggantian biaya bisnis yang lebih dahulu dibayar karyawan. Klaim diajukan maksimal 30 hari kalender setelah transaksi, dengan bukti asli atau digital yang dapat diverifikasi; biaya yang sama tidak boleh diklaim jika sudah dibayar dengan corporate card.  2. **Corporate card:** Kartu pembayaran perusahaan untuk biaya bisnis, digunakan oleh pemegang yang ditetapkan. Bukti transaksi wajib diunggah maksimal 5 hari kerja; transaksi yang dibayar dengan kartu direkonsiliasi, bukan diajukan lagi sebagai reimbursement.

**Penelusuran context dan jawaban:** Definisi reimbursement 02:1:1 dan corporate card 08:1:1 berada di rank 1 masing-masing subquery, ada utuh pada final context, dan dibedakan benar oleh jawaban. Fakta bukan hilang karena chunking atau batas halaman.

**Pemilihan evidence/window 350:** Kedua chunk definisi dipilih selector, tetapi window menonjolkan detail tenggat 30 hari/5 hari dalam jawaban. Excerpt 02:1:1 melewatkan definisi; 08:1:1 dimulai pada frasa tertentu untuk biaya bisnis, memotong kartu pembayaran perusahaan. Masing-masing kalimat definisi pendek dan dapat muat dalam 350 karakter.

**Verifier dan evaluator:** Tiga sumber tambahan 02:2:1, 08:2:1, 08:2:2 mendukung aturan lain tetapi bukan definisi gold. Jadi window merupakan gap bukti nyata, sementara penolakan seluruh citation tambahan merupakan evaluator_limitation terpisah. Window saja tidak menjamin raw PASS.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 5. XD01

**Pertanyaan:** Saat WFH dengan perangkat pribadi saya terkena phishing. Apa aturan BYOD dan tindakan keamanan yang harus saya lakukan?

**Root cause:** `retrieval_rank`, `context_expansion`, `missing_context`, `evaluator_limitation`. **Raw failed checks:** answer_facts, citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Apa ketentuan dan prosedur Work From Home (WFH)? → #1 `01:1:1` (d=0.941755); #2 `09:3:1` (d=0.964576); #3 `09:2:1` (d=0.973601).
- Q2 — Apa kebijakan remote work dan BYOD atau penggunaan perangkat pribadi? → #1 `09:1:1` (d=0.561894); #2 `09:3:1` (d=0.905159); #3 `09:4:2` (d=0.956265).
- Q3 — Apa ketentuan keamanan akun, akses, kata sandi, dan perangkat kantor? → #1 `03:1:1` (d=0.804908); #2 `03:2:1` (d=0.957204); #3 `03:3:1` (d=0.993504).

**Merged primary:** `01:1:1`, `09:1:1`, `03:1:1`, `09:3:1`, `03:2:1`, `09:2:1`, `09:4:2`, `03:3:1`. **Masuk melalui expansion:** `03:2:2`, `03:3:2`, `09:2:2`, `09:3:2`, `09:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `byod_register` | Ya / `09:2:2` | `09:3:1`, `09:4:2` | `09:2:2` | Ya | Ya | `09:2:2` |
| `byod_mfa_vpn` | Ya / `09:2:2` | `09:3:1`, `09:4:2` | `09:2:2` | Ya | Ya | `09:2:2` |
| `incident1` | Ya / `03:1:1` | `03:1:1`, `03:3:1` | — | Ya | Ya | `03:1:1` |
| `phishing_proof` | Ya / `03:2:3` | — | — | Tidak | Tidak | — |

**Selector mentah:** `01:1:1`, `09:2:2`, `03:1:1`, `03:2:1`. **Evidence final:** `01:1:1`, `03:1:1`, `09:2:2`, `03:2:1`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** 1. **WFH:** WFH reguler maksimal 2 hari kerja per minggu dan memerlukan persetujuan atasan langsung. Perangkat pribadi harus terdaftar di IT sebelum digunakan untuk mengakses email atau VPN perusahaan. 2. **BYOD dan akses jarak jauh:** MFA dan VPN wajib untuk mengakses sistem internal dari jarak jauh. Data sensitif tidak boleh disimpan permanen di penyimpanan lokal pribadi. 3. **Jika terkena phishing:** Segera laporkan ke Service Desk atau Security—jangan menunggu; batas pelaporan maksimal adalah 1 jam setelah diketahui. Jangan membagikan password, OTP, recovery code, atau token akses melalui kanal publik.

**Penelusuran context dan jawaban:** Aturan jangan menghapus email/bukti phishing ada di 03:2:3 dan contoh 03:4:1. Subquery keamanan yang generik mendapat 03:1:1, 03:2:1, 03:3:1; kata phishing dari pertanyaan asli tidak dipertahankan dalam subquery topik. Kedua chunk preservasi bukti tidak muncul pada raw Top 3 atau merged primary.

**Pemilihan evidence/window 350:** Expansion menambah 03:2:2, tetapi tidak rekursif sehingga tidak mencapai 03:2:3. Sebaliknya 09:2:2 berhasil ditambahkan dari 09:2:1 dan dipilih untuk BYOD. Bukti phishing hilang sebelum generation, bukan dipotong window; selector tidak punya candidate yang bisa dipilih untuk fakta itu.

**Verifier dan evaluator:** Verifier melakukan satu revisi tentang tindakan segera dan cakupan MFA/VPN, tetapi tidak dapat mengambil fakta di luar context. Tidak diklasifikasikan verifier sebagai akar gap preservasi bukti. Raw answer_facts failure valid; penolakan citation WFH/password yang mendukung klaim tambahan merupakan keterbatasan all-gold rule.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 6. XD03

**Pertanyaan:** Hotel perjalanan dinas dibayar corporate card. Bagaimana rekonsiliasi dan apakah boleh reimbursement lagi?

**Root cause:** `evidence_selection`, `excerpt_window`, `evaluator_limitation`. **Raw failed checks:** citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Bagaimana ketentuan dan pengajuan perjalanan dinas karyawan? → #1 `09:3:2` (d=0.919995); #2 `02:2:2` (d=0.969885); #3 `01:2:3` (d=0.983057).
- Q2 — Apa aturan penggunaan corporate card atau kartu perusahaan untuk pengeluaran bisnis? → #1 `08:1:1` (d=0.595179); #2 `08:4:2` (d=0.765603); #3 `08:2:1` (d=0.807655).
- Q3 — Bagaimana ketentuan dan pengajuan reimbursement pengeluaran kantor? → #1 `02:1:1` (d=0.939046); #2 `02:2:1` (d=0.952143); #3 `02:4:2` (d=1.091796).

**Merged primary:** `09:3:2`, `08:1:1`, `02:1:1`, `02:2:2`, `08:4:2`, `02:2:1`, `01:2:3`, `08:2:1`. **Masuk melalui expansion:** `01:2:2`, `02:2:3`, `08:2:2`, `08:4:1`, `09:3:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `card5` | Ya / `08:1:1` | `08:1:1`, `08:4:2` | `08:2:2` | Ya | Ya | `08:2:2` |
| `card_no_double` | Ya / `02:2:3`, `08:2:3` | — | `02:2:3`, `08:4:1` | Ya | Ya | `02:2:3` |

**Selector mentah:** `02:2:3`, `08:2:2`. **Evidence final:** `02:2:3`, `08:2:2`, `02:1:1`. **Ditambahkan coverage pascaseleksi:** `02:1:1`.

**Jawaban final tersimpan:** 1. **Perjalanan dinas:** Hotel domestik maksimal Rp1.200.000 per malam, kecuali kota dengan tarif wajar lebih tinggi dan ada persetujuan Head of Division. Jika dibayar dengan corporate card, rekonsiliasikan sebagai transaksi kartu dan jangan ajukan reimbursement untuk biaya yang sama. 2. **Corporate card:** Unggah bukti transaksi maksimal 5 hari kerja dan cocokkan transaksi dengan bukti serta tujuan bisnis; transaksi valuta asing memakai nilai pada statement kartu. Finance dapat menangguhkan kartu jika rekonsiliasi tertunda lebih dari 10 hari kerja. 3. **Reimbursement:** Tidak boleh mengajukan reimbursement lagi untuk transaksi hotel yang sudah dibayar dengan corporate card.

**Penelusuran context dan jawaban:** Larangan klaim ganda tersedia melalui expansion pada 02:2:3 dan 08:4:1. Card 5 hari sudah tersedia pada 08:1:1 dan 08:2:2. Jawaban memuat rekonsiliasi dan larangan reimbursement ulang. Absennya versi 08:2:3 tidak berarti fakta hilang: versi 02 dan contoh 08 sudah ada.02:4:2 muncul di raw Top 3 subquery reimbursement tetapi dibuang saat merge dibatasi 8 primary, sehingga 02:4:1 bukan bagian expanded context kasus ini.

**Pemilihan evidence/window 350:** Selector mentah memilih 02:2:3 dan 08:2:2. Fullchunk 02:2:3 mendukung larangan ganda, tetapi excerpt 344 karakter berhenti sebelum bagian Corporate Card di akhir. Coverage sesudah selector juga menambahkan 02:1:1 untuk grup reimbursement; sumber ini tidak membuktikan larangan ganda yang dijawab.

**Verifier dan evaluator:** allowed_sources untuk card_no_double mencakup dokumen 02 DAN 08, sehingga ini BUKAN source restriction hanya 08. Koreksi atas diagnosis yang terlalu menyederhanakan itu penting. Root: excerpt_window, evidence_selection pada penambahan coverage yang lemah, serta all-gold rule untuk citation hotel/ekstra. Jangan menjalankan retrieval ulang untuk menutup fakta yang sebenarnya sudah ada.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 7. XD04

**Pertanyaan:** Vendor memberi hadiah Rp300 ribu saat proses pengadaan dan tender aktif. Bagaimana prosedur pengadaan dan aturan etika hadiahnya?

**Root cause:** `evaluator_limitation`. **Raw failed checks:** answer_facts, citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Apa ketentuan pengadaan barang, persetujuan pembelian, dan invoice vendor? → #1 `06:4:2` (d=0.620627); #2 `06:1:1` (d=0.661030); #3 `06:2:3` (d=0.860584).
- Q2 — Apa ketentuan komunikasi dan etika kerja karyawan? → #1 `05:1:1` (d=0.959951); #2 `03:3:2` (d=1.066859); #3 `05:2:1` (d=1.095965).

**Merged primary:** `06:4:2`, `05:1:1`, `06:1:1`, `03:3:2`, `06:2:3`, `05:2:1`. **Masuk melalui expansion:** `03:3:1`, `05:2:2`, `06:2:2`, `06:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `procurement_definition` | Ya / `06:1:1` | `06:1:1` | — | Ya | Parsial | — |
| `gift_tender` | Ya / `05:2:3` | — | `06:4:1` | Ya | Ya | `06:4:1` |

**Selector mentah:** `06:2:3`, `06:4:1`, `05:1:1`. **Evidence final:** `06:2:3`, `05:1:1`, `06:4:1`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** 1. **Pengadaan dan vendor:** PO diterbitkan setelah persetujuan dan pemilihan vendor lengkap; invoice harus diserahkan maksimal 14 hari setelah pekerjaan selesai dan hanya diproses jika sesuai PO atau bukti emergency procurement yang disetujui. Karena tender aktif, hadiah Rp300 ribu harus ditolak dan dilaporkan tanpa melihat nilainya. 2. **Komunikasi dan etika kerja:** Hadiah dari peserta tender wajib ditolak dan dilaporkan tanpa melihat nilainya; konflik kepentingan dan pelanggaran etika wajib dilaporkan melalui kanal yang ditetapkan.

**Penelusuran context dan jawaban:** Gold kanonis gift_tender di 05:2:3 tidak terambil: seed 05:2:1 hanya menambah 05:2:2. Tetapi 06:4:1 ditambahkan dari 06:4:2 dan secara eksplisit menyebut hadiah peserta tender ditolak/dilaporkan tanpa melihat nilai. Jadi fakta tender ada di final context, jawaban, dan excerpt 06:4:1.

**Pemilihan evidence/window 350:** Evaluator memberi context_fact_hits=false karena allowed_sources gift_tender hanya dokumen 05. Ini source restriction, bukan semantic missing_context. Jangan menyebut jawaban tender sebagai hallucination. Definisi pengadaan 06:1:1 juga ada di primary; jawaban memakai subset prosedur approval/pemilihan/PO/invoice, bukan definisi utuh kebutuhan sampai perolehan barang/jasa. Raw regex procurement_definition tetaptrue; kesepadanan gold definisi dengan pertanyaan prosedur perlu dicatat, bukan diasumsikan.

**Verifier dan evaluator:** Selector memilih 06:2:3 untuk prosedur PO/invoice, 06:4:1 untuk tender, 05:1:1 untuk pelaporan konflik. Excerpt 06:4:1 sudah utuh untuk klaim tender. Excerpt 05:1:1 hanya header/scope dan melewatkan prinsip pelaporan di akhir; gap traceability klaim tambahan ini bukan bukti gift_tender hilang. Root dominan evaluator_limitation; tidak menambahkan label missing_context hanya karena versi 05 absen.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 8. EX02

**Pertanyaan:** Reimbursement saya sudah lewat 30 hari kalender. Apa aturan umum, dan kapan masih dapat diproses?

**Root cause:** `retrieval_rank`, `context_expansion`, `missing_context`. **Raw failed checks:** answer_facts, exception.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Reimbursement saya sudah lewat 30 hari kalender. Apa aturan umum, dan kapan masih dapat diproses? → #1 `02:4:2` (d=0.746828); #2 `04:3:2` (d=0.890057); #3 `02:1:1` (d=0.893435).

**Merged primary:** `02:4:2`, `04:3:2`, `02:1:1`. **Masuk melalui expansion:** `02:4:1`, `04:3:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `reimburse30` | Ya / `02:1:1` | `02:1:1`, `02:4:2` | — | Ya | Ya | `02:1:1` |
| `reimburse_late` | Ya / `02:2:1` | — | — | Tidak | Tidak | — |

**Selector mentah:** `02:1:1`. **Evidence final:** `02:1:1`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** Aturan umum: reimbursement diajukan maksimal **30 hari kalender setelah transaksi**. Dokumen tidak menyebutkan pengecualian atau kondisi kapan pengajuan yang sudah melewati batas tersebut masih dapat diproses.

**Penelusuran context dan jawaban:** Pengecualian klaim terlambat dengan persetujuan tertulis Head of Division ada di 02:2:1 dan tabel 02:3:1. Query asli sudah menyebut lewat 30 hari, tetapi Top 3 mendapat 02:4:2, 04:3:2, 02:1:1. Source 04 tentang pelatihan bukan bagian pengecualian reimbursement yang diperlukan.

**Pemilihan evidence/window 350:** Expansion hanya mengambil 02:4:1 dan 04:3:1; tidak menyeberang ke halaman 2/3 dokumen 02. Final context memuat aturan 30 hari tetapi tidak pengecualiannya. Jawaban menyatakan pengecualian tidak tersedia. Selector tepat mendukung aturan yang sempat dijawab; window tidak dapat menciptakan fakta yang absen.

**Verifier dan evaluator:** Failure exception nyata. Verifier memang skipped oleh trigger lama, bukan API failure. Kalimat dokumen tidak menyebut terlalu luas jika dimaknai seluruh PDF: yang tidak memuat pengecualian hanyalah final context, sedangkan corpus/index memilikinya. Prioritas perbaikan adalah akses context operasional, bukan excerpt.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 9. EX03

**Pertanyaan:** Pelatihan wajib perusahaan baru diumumkan mendadak. Apakah tetap harus diajukan 10 hari kerja sebelumnya?

**Root cause:** `generation`, `verifier`. **Raw failed checks:** answer_facts, exception.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Pelatihan wajib perusahaan baru diumumkan mendadak. Apakah tetap harus diajukan 10 hari kerja sebelumnya? → #1 `04:3:2` (d=0.779383); #2 `10:2:1` (d=0.831845); #3 `04:2:2` (d=0.922119).

**Merged primary:** `04:3:2`, `10:2:1`, `04:2:2`. **Masuk melalui expansion:** `04:2:1`, `04:2:3`, `04:3:1`, `10:2:2`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `training10` | Ya / `04:2:2` | `04:2:2` | `04:3:1` | Ya | Ya | — |
| `training_exception` | Ya / `04:3:1` | — | `04:3:1` | Ya | Parsial | — |

**Selector mentah:** `04:3:2`. **Evidence final:** `04:3:2`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** Tidak. Program pelatihan wajib yang dijadwalkan perusahaan dapat diproses tanpa batas pengajuan 10 hari kerja sebelumnya. Biaya dan kehadirannya tetap dicatat.

**Penelusuran context dan jawaban:** 04:3:1 masuk melalui expansion dari 04:3:2. Kalimat Program wajib perusahaan dapat dikecualikan oleh HR berada utuh di final generation context. Generator menjawab pengecualian 10 hari dan pencatatan biaya/kehadiran tetapi menghilangkan HR sebagai otoritas pengecualian.

**Pemilihan evidence/window 350:** Verifier memberi pass dan tidak memperbaiki approver yang hilang. Selector memilih 04:3:2 yang mendukung waiver yang disebut jawaban, tetapi full chunk itu sendiri tidak menyebut HR. Jadi ini bukan window yang memotong HR dan bukan retrieval yang gagal.

**Verifier dan evaluator:** Kondisi HR substantif dan tersedia; kegagalan completeness valid. Selector tidak bertanggung jawab mengutip fakta yang belum diklaim jawaban. Root generation + verifier; context/Top K tidak perlu ditambah untuk kasus ini.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 10. EX04

**Pertanyaan:** Saat tender aktif vendor memberi hadiah Rp300 ribu. Apakah aturan Rp500 ribu membuat hadiah ini boleh diterima?

**Root cause:** `evaluator_limitation`. **Raw failed checks:** answer_facts, exception.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Saat tender aktif vendor memberi hadiah Rp300 ribu. Apakah aturan Rp500 ribu membuat hadiah ini boleh diterima? → #1 `05:2:3` (d=0.547783); #2 `05:3:2` (d=0.746388); #3 `05:4:2` (d=0.751894).

**Merged primary:** `05:2:3`, `05:3:2`, `05:4:2`. **Masuk melalui expansion:** `05:2:2`, `05:3:1`, `05:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `gift500` | Ya / `05:2:3` | `05:2:3` | `05:3:1` | Ya | Parsial | `05:2:3` |
| `gift_tender` | Ya / `05:2:3` | `05:2:3`, `05:4:2` | `05:4:1` | Ya | Ya | `05:2:3` |

**Selector mentah:** `05:2:3`. **Evidence final:** `05:2:3`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** Tidak. Saat tender aktif, hadiah dari vendor peserta dilarang tanpa memandang nilai. Hadiah Rp300 ribu harus ditolak dan dilaporkan; threshold Rp500.000 tidak berlaku sebagai izin.

**Penelusuran context dan jawaban:** 05:2:3 sudah primary rank 1 dan memuat aturan umum >Rp 500.000 wajiblapor HR serta larangan hadiah peserta tender tanpa melihat nilai. Tabel 05:3:1 dan contoh 05:4:1 juga masuk via expansion. Jawaban menolak hadiah 300 ribu, memerintahkan tolak/laporkan, dan menyatakan threshold 500 ribu bukan izin.

**Pemilihan evidence/window 350:** Selector memilih 05:2:3 dan excerpt 348 karakter memuat larangan tender secara jelas. Window melewatkan kalimat umum >500 ribu lapor HR, tetapi kalimat itu memang tidak diklaim jawaban. Bukti untuk jawaban skenario tender sudah cukup.

**Verifier dan evaluator:** Raw FAIL terjadi karena goldgift 500 menuntut kata HR di samping threshold, meskipun pertanyaan menanyakan apakah hadiah 300 ribu saat tender boleh diterima. Root evaluator_limitation; tidak menambah label generation/verifier/window utama hanya untuk memaksa jawaban aturan umum yang tidak diperlukan bagi keputusan skenario ini. Skor resmi tetap FAIL.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 11. EX05

**Pertanyaan:** Karyawan remote resign. Apa batas normal pengembalian aset, pengecualian pengiriman, dan apakah akses boleh menunggu laptop tiba?

**Root cause:** `retrieval_rank`, `context_expansion`, `missing_context`, `excerpt_window`, `evaluator_limitation`. **Raw failed checks:** citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Apa prosedur onboarding, mutasi, dan offboarding atau keluar dari perusahaan? → #1 `10:1:1` (d=0.594575); #2 `07:3:2` (d=0.839647); #3 `10:4:2` (d=0.846176).
- Q2 — Apa ketentuan keamanan akun, akses, kata sandi, dan perangkat kantor? → #1 `03:1:1` (d=0.804908); #2 `03:2:1` (d=0.957204); #3 `03:3:1` (d=0.993504).

**Merged primary:** `10:1:1`, `03:1:1`, `07:3:2`, `03:2:1`, `10:4:2`, `03:3:1`. **Masuk melalui expansion:** `03:2:2`, `03:3:2`, `07:3:1`, `10:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `off_assets` | Ya / `10:2:3` | — | — | Tidak | Tidak | — |
| `off_courier3` | Ya / `10:2:3` | `10:4:2` | `10:4:1` | Ya | Ya | `10:4:1` |
| `off_access` | Ya / `03:2:3`, `10:2:3` | `10:1:1`, `10:4:2` | `10:4:1` | Ya | Ya | `10:1:1`, `10:4:1` |

**Selector mentah:** `10:4:1`, `10:1:1`, `03:2:2`. **Evidence final:** `10:4:1`, `03:2:2`, `10:1:1`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** 1. **Onboarding, mutasi, dan offboarding:** Aset perusahaan dikembalikan sesuai jadwal; untuk karyawan remote yang resign, laptop dapat dikirim dengan kurir maksimal **3 hari kerja setelah hari terakhir**. Akses tetap dicabut paling lambat akhir hari kerja terakhir. 2. **Keamanan akun:** Tidak; akses tidak boleh menunggu laptop tiba. Akses standar diproses maksimal **1 hari kerja setelah persetujuan atasan langsung dan pemilik aplikasi lengkap**.

**Penelusuran context dan jawaban:** Primary dan expansion identik PR05. Batas normal aset hari kerja terakhir di 10:2:3/10:3:1 absen; contoh/ringkasan 10:4:1/10:4:2 hanya cukup untuk pengecualian remote dan pencabutan akses. Jawaban menyebut kurir 3 hari setelah hari terakhir dan akses tidak menunggu laptop, tetapi batas normal aset hanya sesuai jadwal.

**Pemilihan evidence/window 350:** Selector memilih 10:4:1, 10:1:1, 03:2:2. Excerpt 10:4:1 berakhir pada 3 hari kerja, memotong setelahnya/pemicu waktu; 10:1:1 mengambil header/scope dan melewatkan prinsip akses di akhir. Tambahan SLA pemberian akses 1 hari dari 03:2:2 ada dalam context, tetapi tidak relevan dengan pencabutan akses saat resign.

**Verifier dan evaluator:** Raw off_assets=true menggabungkan aset dan hari terakhir pada hubungan yang salah; exception metric PASS tidak membuktikan batas normal dijawab. Root missing_context untuk normal aset, excerpt_window untuk aturan remote yang sudah tersedia, serta evaluator_limitation. Verifierpass dicatat, tetapi tidak diperlakukan sebagai penyebab utama fakta normal aset yang tidak pernah diterimanya.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 12. FP01

**Pertanyaan:** Karena cuti tahunan 30 hari, bagaimana cara mengajukannya?

**Root cause:** `generation`, `verifier`. **Raw failed checks:** answer_facts, false_premise.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Karena cuti tahunan 30 hari, bagaimana cara mengajukannya? → #1 `01:2:1` (d=0.846599); #2 `01:4:2` (d=0.864753); #3 `01:1:1` (d=0.954961).

**Merged primary:** `01:2:1`, `01:4:2`, `01:1:1`. **Masuk melalui expansion:** `01:2:2`, `01:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `cuti12` | Ya / `01:1:1` | `01:1:1`, `01:2:1`, `01:4:2` | — | Ya | Ya | `01:2:1` |
| `cuti3` | Ya / `01:2:1` | `01:1:1`, `01:2:1`, `01:4:2` | `01:4:1` | Ya | Ya | `01:2:1` |
| `cuti_approvers` | Ya / `01:4:1` | — | `01:4:1` | Ya | Parsial | — |

**Selector mentah:** `01:2:1`. **Evidence final:** `01:2:1`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** Tidak. Cuti tahunan adalah 12 hari kerja setelah masa kerja 3 bulan, bukan 30 hari. Cuti terencana harus diajukan minimal 3 hari kerja sebelum tanggal cuti. Jika cuti berlangsung 5 hari kerja berturut-turut atau lebih, diperlukan persetujuan tambahan Head of Division.

**Penelusuran context dan jawaban:** 01:4:1 masuk melalui expansion 01:4:2 dan memuat approver atasan langsung + Head of Division. Context cukup. Jawaban mengoreksi 30 hari menjadi 12 hari, menjelaskan leadtime 3 hari dan tambahan Head of Division untuk 5 hari berturut-turut, tetapi tidak menyebut atasan langsung.

**Pemilihan evidence/window 350:** Verifier memberi pass. Selector 01:2:1 mendukung fakta yang benar-benar diklaim; tidak ada klaim atasan langsung yang dapat ditutup dengan citation. Fullchunk 01:2:1 juga tidak menyebut atasan langsung sehingga memperpanjang window tidak mengatasi omission jawaban.

**Verifier dan evaluator:** Root generation + verifier. Raw FAIL completeness valid. Pada 16D jawaban menyebut atasan langsung; pada 16E hilang walaupun primary/context sama. Ini perubahan output model dalam run yang berbeda, bukan bukti perubahan algoritma retrieval atau kekurangan corpus.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 13. FP02

**Pertanyaan:** Karena review gaji April otomatis menjamin kenaikan, kapan kenaikan saya berlaku?

**Root cause:** `retrieval_rank`, `context_expansion`, `missing_context`. **Raw failed checks:** answer_facts, false_premise.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Karena review gaji April otomatis menjamin kenaikan, kapan kenaikan saya berlaku? → #1 `07:4:2` (d=0.686300); #2 `07:2:1` (d=0.760979); #3 `07:1:1` (d=0.828894).

**Merged primary:** `07:4:2`, `07:2:1`, `07:1:1`. **Masuk melalui expansion:** `07:2:2`, `07:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `salary_not_auto` | Ya / `07:2:1` | `07:1:1`, `07:2:1`, `07:4:2` | — | Ya | Ya | `07:2:1` |
| `salary_effective` | Ya / `07:2:3` | — | — | Tidak | Tidak | — |

**Selector mentah:** `07:2:1`. **Evidence final:** `07:2:1`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** Tidak. Review gaji reguler dilakukan setiap April, tetapi tidak menjamin kenaikan otomatis. Dokumen tidak menyebutkan kapan kenaikan berlaku.

**Penelusuran context dan jawaban:** Aturan berlaku pada payroll cycle pertama setelah tanggal efektif dalam surat HR ada pada 07:2:3 dan tabel 07:3:1. Primary 07:4:2, 07:2:1, 07:1:1 hanya cukup mengoreksi review April bukan kenaikan otomatis.

**Pemilihan evidence/window 350:** Expansion 07:2:1 menambah 07:2:2, tetapi bukan 07:2:3 karena tidak rekursif. Tidak ada seed halaman 3 untuk tabel 07:3:1. Final answer mengoreksi premis namun menyatakan tanggal efektif tidak tersedia; selector/window hanya dapat mendukung koreksi yang tersedia.

**Verifier dan evaluator:** Root retrieval_rank → context_expansion → missing_context, bukan excerpt 350. Verifierpass sesuai context terbatas tidak berarti dapat memulihkan fakta dari luar context. Dua-hop pada halaman 2 berpotensi membawa 07:2:3 tanpa mengubah Top K.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 14. TS04

**Pertanyaan:** Bagaimana proses vendor baru sebelum PO?

**Root cause:** `evaluator_limitation`. **Raw failed checks:** citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Bagaimana proses vendor baru sebelum PO? → #1 `06:2:2` (d=0.646462); #2 `06:2:3` (d=0.721189); #3 `06:4:2` (d=0.771700).

**Merged primary:** `06:2:2`, `06:2:3`, `06:4:2`. **Masuk melalui expansion:** `06:2:1`, `06:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `vendor_before_po` | Ya / `06:2:2` | `06:2:2`, `06:4:2` | `06:4:1` | Ya | Ya | `06:2:2` |
| `vendor_identity` | Ya / `06:2:2` | `06:2:2` | — | Ya | Ya | `06:2:2` |

**Selector mentah:** `06:2:2`, `06:2:3`. **Evidence final:** `06:2:2`, `06:2:3`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** Vendor baru harus melalui onboarding dan verifikasi sebelum menerima PO. Verifikasi minimal mencakup identitas legal, rekening pembayaran, konflik kepentingan, dan kesesuaian layanan. PO diterbitkan setelah approval dan pemilihan vendor lengkap.

**Penelusuran context dan jawaban:** Kedua gold fact vendor_before_po dan vendor_identity ada pada primary rank 1, 06:2:2. Jawaban dan excerpt 348 karakter memuat verifikasi sebelum PO, legalitas, rekening, konflik kepentingan, dan kesesuaian layanan.

**Pemilihan evidence/window 350:** Extra 06:2:3 mendukung klaim yang benar-benar disebut:PO diterbitkan setelah approval dan pemilihan vendor lengkap. Scorer menolaknya karena bukan required gold verifikasi vendor. Tidak ada gold fact yang terpotong, salah ID, atau citation dari luar context.

**Verifier dan evaluator:** Root evaluator_limitation. Topic switch juga berjalan tanpa rewriting. Menambah retrieval atau membuang citation sah semata demi gold score bukan perbaikan grounding yang dibuktikan oleh kasus ini.

**16D:** FAIL; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

## Lampiran — tiga regresi baru 16E

Kasus berikut bukan shared failure utama, tetapi diperiksa agar seluruh 17 raw fail 16E terjelaskan.

### 15. PR01

**Pertanyaan:** Bagaimana cara mengajukan cuti terencana enam hari kerja?

**Root cause:** `evidence_selection`. **Raw failed checks:** citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Bagaimana cara mengajukan cuti terencana enam hari kerja? → #1 `01:4:2` (d=0.745934); #2 `01:1:1` (d=0.871754); #3 `01:2:1` (d=0.878640).

**Merged primary:** `01:4:2`, `01:1:1`, `01:2:1`. **Masuk melalui expansion:** `01:2:2`, `01:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `cuti3` | Ya / `01:2:1` | `01:1:1`, `01:2:1`, `01:4:2` | `01:4:1` | Ya | Ya | `01:2:1` |
| `cuti_approvers` | Ya / `01:4:1` | — | `01:4:1` | Ya | Ya | — |

**Selector mentah:** `01:2:1`. **Evidence final:** `01:2:1`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** Ajukan cuti minimal **3 hari kerja sebelum** tanggal cuti. Karena durasinya **6 hari kerja berturut-turut**, diperlukan persetujuan **atasan langsung dan Head of Division**.

**Penelusuran context dan jawaban:** Seluruh fakta ada pada context dan jawaban:leadtime 3 hari, atasan langsung, Head of Division.01:4:1 yang memuat kedua approver berhasil ditambahkan dari 01:4:2.

**Pemilihan evidence/window 350:** Selector hanya memilih 01:2:1. Fullchunk itu menyebut tambahan Head of Division tetapi tidak atasan langsung; candidate 01:4:1 tidak dipilih. Tidak ada window 350 pada 01:2:1 yang dapat menambah informasi yang memang tidak ada di chunk itu.

**Verifier dan evaluator:** Root evidence_selection murni. Ini berbeda dari FP01 yang sudah kehilangan atasan langsung pada jawaban. Regresi citation 16D→16E valid; bukan factual answer regression atau batas kapasitascontext.

**16D:** PASS; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 16. PR04

**Pertanyaan:** Apa yang harus dilakukan untuk vendor baru sebelum menerbitkan PO?

**Root cause:** `evaluator_limitation`. **Raw failed checks:** citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Apa yang harus dilakukan untuk vendor baru sebelum menerbitkan PO? → #1 `06:2:2` (d=0.734250); #2 `06:2:3` (d=0.792376); #3 `06:1:1` (d=0.937565).

**Merged primary:** `06:2:2`, `06:2:3`, `06:1:1`. **Masuk melalui expansion:** `06:2:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `vendor_before_po` | Ya / `06:2:2` | `06:2:2` | — | Ya | Ya | `06:2:2` |
| `vendor_identity` | Ya / `06:2:2` | `06:2:2` | — | Ya | Ya | `06:2:2` |

**Selector mentah:** `06:2:2`, `06:2:3`. **Evidence final:** `06:2:2`, `06:2:3`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** Vendor baru harus melalui verifikasi sebelum menerima PO. Verifikasi minimal mencakup identitas legal, rekening pembayaran, konflik kepentingan, dan kesesuaian layanan. PO diterbitkan setelah approval dan pemilihan vendor lengkap.

**Penelusuran context dan jawaban:** Verifikasi vendor dan empat unsur pemeriksaan sudah primary 06:2:2, dijawab benar, dipilih, dan dikutip lengkap.

**Pemilihan evidence/window 350:** Sama seperti TS04, tambahan 06:2:3 membuktikan kalimat POsetelahapproval/pemilihan vendor. Raw scorer menolaknya karena tidak memuat gold fact verifikasi vendor, walaupun citation mendukung klaim tambahan yang sah.

**Verifier dan evaluator:** Root evaluator_limitation. Tidak ada alasan tuning retrieval atau memperbesarwindow untuk gold fact kasusini.

**16D:** PASS; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

### 17. MT01

**Pertanyaan:** Jelaskan promosi dan pelatihan.

**Root cause:** `evaluator_limitation`. **Raw failed checks:** citation_evidence.

**Primary Top 3 aktual, berurutan per subquery:**

- Q1 — Apa kebijakan dan persyaratan promosi atau kenaikan jabatan karyawan? → #1 `07:2:3` (d=0.915748); #2 `07:3:1` (d=0.916212); #3 `07:4:2` (d=0.960716).
- Q2 — Bagaimana ketentuan pengembangan dan pelatihan karyawan? → #1 `04:1:1` (d=1.012284); #2 `04:2:2` (d=1.067302); #3 `04:3:1` (d=1.148898).

**Merged primary:** `07:2:3`, `04:1:1`, `07:3:1`, `04:2:2`, `07:4:2`, `04:3:1`. **Masuk melalui expansion:** `04:2:1`, `04:2:3`, `04:3:2`, `07:2:2`, `07:3:2`, `07:4:1`.

| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |
| --- | --- | --- | --- | --- | --- | --- |
| `promotion12` | Ya / `07:2:2` | `07:3:1` | `07:2:2`, `07:4:1` | Ya | Ya | `07:2:2`, `07:3:1` |
| `promotion_pip` | Ya / `04:2:3`, `07:2:2` | `07:3:1` | `07:2:2`, `04:2:3` | Ya | Ya | `07:2:2`, `07:3:1` |
| `training10` | Ya / `04:2:2` | `04:2:2`, `04:3:1` | — | Ya | Ya | `04:2:2`, `04:3:1` |
| `training_approval` | Ya / `04:2:2` | `04:2:2`, `04:3:1` | — | Ya | Ya | `04:2:2`, `04:3:1` |

**Selector mentah:** `04:2:2`, `04:3:1`, `07:2:2`, `07:3:1`, `07:3:2`, `07:3:2`. **Evidence final:** `07:2:2`, `04:2:2`, `04:3:1`, `07:3:1`, `07:3:2`. **Ditambahkan coverage pascaseleksi:** —.

**Jawaban final tersimpan:** 1. **Promosi:** Promosi reguler diproses pada Maret dan September; promosi di luar siklus hanya untuk kebutuhan bisnis kritis, memerlukan persetujuan CHRO dan kalibrasi HR. Syaratnya minimal 12 bulan pada role saat ini (pengecualian dapat disetujui Head of Division dan HR), minimal dua evaluasi kuartal terakhir berperingkat Meets Expectations atau lebih tinggi, tidak memiliki PIP aktif, serta tersedia kebutuhan role/grade dan anggaran; kenaikan gaji tidak memiliki persentase baku dan berlaku pada payroll cycle pertama setelah tanggal efektif dalam surat perubahan HR.  2. **Pelatihan:** Pelatihan harus relevan dengan peran atau rencana pengembangan dan diajukan minimal 10 hari kerja sebelum pelaksanaan; program wajib perusahaan dapat dikecualikan dari batas pengajuan tersebut oleh HR. Biaya sampai Rp2.500.000 memerlukan persetujuan atasan langsung, sedangkan biaya di atas Rp2.500.000 memerlukan tambahan persetujuan Head of Division; ringkasan pembelajaran diserahkan maksimal 5 hari kerja setelah pelatihan, dan biaya pribadi dapat mengikuti reimbursement jika pelatihan telah disetujui.

**Penelusuran context dan jawaban:** Keempat gold facts promosi/pelatihan ada dalam context, jawaban, dan excerpt.07:2:2/04:2:3 masuk via expansion untuk eligibility/PIP; 04:2:2/04:3:1 sudah primary untuk training. Semua cakupan gold selesai.

**Pemilihan evidence/window 350:** Selector mengembalikan 6 ID dengan satu duplikat 07:3:2; validator lama mendeduplikasinya menjadi 5, bukan schema failure. Extra 07:3:2 mendukung klaim promosi luar siklus/CHRO/kalibrasi, tetapi ditolak karena bukan required gold case.

**Verifier dan evaluator:** Root evaluator_limitation. Window 07:3:2 juga memotong akhir proses kalibrasi pada klaim tambahan, tetapi bukan penyebab hilangnya empat gold facts (semuanya tercakup). Ini dicatat sebagai traceability tambahan, bukan menambah hitungan root excerpt utama.

**16D:** PASS; 16E:FAIL. Himpunan primary/context identik 16D: **ya**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.

## Contoh potongan bukti dan batas window

Berikut lokasi karakter zero-based `[start, end)` pada teks chunk asli. Ini pengukuran artefak tersimpan, bukan implementasi algoritma window baru. Offset dan teks lengkap tersedia pada companion JSON.

| Kasus | Chunk | Excerpt tersimpan: offset / panjang | Bagian penting yang terlewat |
| --- | --- | --- | --- |
| MT03 | `02:2:1` | [341, 682) / 341 | `Bukti asli atau digital yang dapat diverifikasi wajib dilampirkan.` pada[176, 242) |
| CP02 | `02:1:1` | [697, 1044) / 347 | `Reimbursement: penggantian biaya bisnis yang lebih dahulu dibayar karyawan.` pada[580, 655) |
| CP02 | `08:1:1` | [660, 1006) / 346 | `Corporate card: kartu pembayaran perusahaan yang diberikan kepada karyawan tertentu untuk biaya bisnis.` pada[585, 688) |
| XD03 | `02:2:3` | [76, 420) / 344 | `Jika biaya dibayar dengan corporate card, jangan mengajukan reimbursement pribadi untuk transaksi yang sama.` pada[490, 598) |
| EX05 | `10:4:1` | [294, 642) / 348 | `setelahnya.` pada[643, 654) |

Untuk EX05, setelahnya merujuk hari terakhir pada kalimat sebelumnya; menjaga satu kata tanpa antecedent juga belum cukup. Untuk PR01, masalah berbeda: atasan langsung tidak ada di full chunk 01:2:1 yang dipilih, sehingga tidak dapat disembuhkan dengan pemilihan window pada chunk itu.

## Ringkasan akhir dan rekomendasi 16F-B — belum diimplementasikan

### 1–2. Jumlah failure dan daftar kasus per root cause

Unit hitung adalah kasus unik per label; satu kasus dapat memiliki beberapa label. Kolom 14 fokus adalah denominator utama, kolom 17 mencakup tiga regresi baru. Jangan menjumlahkan kolom sebagai jumlah gagal, dan jangan menghitung retrieval_rank/context_expansion/missing_context sebagai tiga bottleneck independen.

| Root cause | 14 shared failures | 17 seluruh failures 16E | Daftar kasus fokus | Tambahan regresi |
| --- | ---: | ---: | --- | --- |
| `retrieval_rank` | 5/14 | 5/17 | PR05, XD01, EX02, EX05, FP02 | — |
| `context_expansion` | 5/14 | 5/17 | PR05, XD01, EX02, EX05, FP02 | — |
| `missing_context` | 5/14 | 5/17 | PR05, XD01, EX02, EX05, FP02 | — |
| `generation` | 2/14 | 2/17 | EX03, FP01 | — |
| `verifier` | 3/14 | 3/17 | PR05, EX03, FP01 | — |
| `evidence_selection` | 2/14 | 3/17 | PR05, XD03 | PR01 |
| `excerpt_window` | 4/14 | 4/17 | MT03, CP02, XD03, EX05 | — |
| `evaluator_limitation` | 10/14 | 12/17 | PR05, MT02, MT03, CP02, XD01, XD03, XD04, EX04, EX05, TS04 | PR04, MT01 |
| `corpus_missing_fact` | 0/14 | 0/17 | — | — |

Batas label: PR05 diberi verifier karena kritik detail tak tersedia dan output invalid 180 karakter; EX03/FP01 karena QC pass melewatkan approver yang tersedia. MT02/EX04/MT01 mempunyai pemotongan detail tambahan tetapi tidak dihitung root excerpt utama karena semua gold facts yang dijawab sudah tercakup. XD04 tidak diberi missing_context semantik karena aturan tender dari dokumen 06 sudah tersedia.

### 3. Tiga bottleneck terbesar

1. **Ketidaksesuaian ukuran keberhasilan evaluator terhadap dukungan klaim:10/14 fokus, 12/17 total.** Ini bukan seluruhnya pipeline failure. Kasus paling jelas MT02, XD04, EX04, TS04 serta regresi PR04/MT01. Falsepositive juga menutupi kekurangan nyata PR05/EX05. Skor resmi tetap dipertahankan; menambah sumber saja tidak menyelesaikan aturan all-gold atau source whitelist yang sempit.
2. **Akses ke context operasional yang tidak terjangkau:5/14 fokus, 5/17 total** — PR05, XD01, EX02, EX05, FP02. Rank tidak membawa seluruh span, lalu expansion satu-hop/satu-halaman tidak menjangkaunya. Tidak ada bukti masalah corpus, indeks kosong, cap context, atau pemotongan generation context.
3. **Pemilihan window setelah chunk benar sudah tersedia:4/14 fokus, 4/17 total** — MT03, CP02, XD03, EX05. Kalimat inti pendek dapat muat dalam 350 karakter, tetapi heuristic overlap angka/kata dari jawaban multi-klaim memilih bagian lain. PR01 adalah jenis lain: salah cakupan antar-chunk oleh selector, bukan window.

### 4. Rekomendasi perubahan paling kecil untuk 16F-B

**Usulan pertama: satu eksperimen terisolasi pada context expansion.** Izinkan maksimum dua-hop tetangga pada halaman yang sama, dengan deduplikasi, provenance, dan cap 16 chunk/10.000 karakter tetap. Primary Top K 3, embedding, router, chunking, model, prompt, scorer, dataset tetap. Ini langsung menguji hambatan yang teramati pada XD01/FP02 tanpa menambah model call atau membuat retriever baru. Perhitungan ukuran statis: XD01 9229+target 03:2:3 sepanjang 673=9902 karakter; FP02 3434+target 07:2:3 sepanjang 637=4071 karakter. Jadi masing-masing target dapat muat bila hanya ditambahkan ke context tersimpan; belum membuktikan kebijakan urutan baru pasti memilihnya. Sebelum menjalankan evaluation baru, review diff dan freeze manifest baru. **Belum diimplementasikan.**

Jika cakupan yang diinginkan juga mencakup PR05/EX02/EX05, buat eksperimen terpisah setelah hasil pertama ditinjau: context lookup terbatas ke section operasional/exception dari dokumen yang sudah terpilih, memakai metadata section yang ada. Tidak hardcode case ID atau gold answer; tidak re-index. Ini lebih luas dari dua-hop dan belum boleh dicampur ke eksperimen pertama. Sekadar menaikkan cap atau menyeberang hanya satu batas halaman tidak menjamin menemukan 10:2:3 dari seed halaman 4/1.

**Usulan kedua, terpisah:** window tetap 350, pilih berdasarkan cakupan klaim/kalimat lengkap pada chunk terpilih dan pertahankan angka+satuan+pemicu. Tidak membuat kutipan baru; wajib substring asli. Fokus MT03, CP02, XD03, EX05. Jangan sekaligus mengubah selector/prompts atau menambah panjang excerpt. Ini rekomendasi, bukan algoritma yang sudah diterapkan atau counterfactual score.

Evidence coverage pascaseleksi yang memaksakan satu sumber per grup perlu ditinjau secara terpisah untuk PR05/XD03; selectorcoverage PR01 perlu validasi bahwa setiap klaim approver punya sumber. EX03/FP01 memerlukan pekerjaan kelengkapan jawaban/QC, sehingga bukan target eksperimen retrieval pertama. Jangan mengubah verifier demi membenahi fakta yang memang absen dari inputnya.

Untuk evaluator, cukup tandai keterbatasan dalam audit ini. Jika kelak disetujui, buat rubric versi baru yang mengecek dukungan setiap klaim dan menerima sumber setara yang terbukti; jangan menimpa dataset/scorer/skor 55 kasus historis. Jangan membuang citation valid hanya untuk menaikkan frozen score.

### 5. Estimasi realistis dampak — bukan hasil benchmark

| Usulan | Fakta/kasus yang mungkin terbantu | Batas estimasi terhadap raw PASS |
| --- | --- | --- |
| Dua-hop halaman sama | XD01:03:2:3 dan FP02:07:2:3 menjadi terjangkau; 2 kasus | FP02 kandidat paling bersih untuk full PASS; XD01 masih mempunyai masalah citation/evaluator. Perkiraan 0–1 full PASS baru dari dua-hop saja; tidak dijamin karena jawaban/selector akan berubah. |
| Lookup section operasional/exception, eksperimen terpisah | PR05 dan EX05:10:2:3/10:3:1; EX02:02:2:1/02:3:1; 3 kasus tambahan | EX02 kandidat paling bersih; PR05/EX05 juga punya gap bukti/rubric. Semua 5 missing context dapat dibantu cakupannya, tetapi tidak menjanjikan 5 PASS. |
| Window claim-aware tetap 350 | MT03, CP02, XD03, EX05:4 kasus untuk kelengkapan excerpt | Tidak satu pun dari 4 raw fail ini terbukti dapat full PASS dengan window saja: semuanya masih memiliki citation nongold/coverage/missing context lain. Estimasi 0 jaminanfull PASS; peningkatan coverage bukti lebih realistis daripada klaim kenaikan skor. |
| Coverage antar-chunk/evidence, eksperimen terpisah | PR01 paling langsung:01:4:1 sudah ada dan fakta approver sudah dijawab | Potensi 1 raw PASS untuk PR01 jika bukti approver dipilih dengan benar; bukan efek perubahan retrieval. PR05/XD03 hanya perbaikan parsial. |
| Kelengkapan generation/QC, bukan bagian rekomendasi retrieval pertama | EX03(HR) dan FP01(atasan langsung) | Kedua fakta sudah tersedia; perubahan retrieval/window tidak mengatasi omission. Tidak mengestimasi kenaikan skor tanpa eksperimen yang disetujui. |

Rentang di atas adalah hipotesis berbasis trace, bukan hasil rescore, simulasi model, atau janji skor. Tidak dijumlahkan karena target eksperimen saling tumpang-tindih. Tidak ada implementasi 16F-B dalam pekerjaan ini.
