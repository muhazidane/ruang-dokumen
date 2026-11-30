# Tahap 17E-C1 — Infrastructure Selection Summary

Tanggal: 21 Oktober 2026. **AUDIT / DECISION SUPPORT ONLY.** Tidak deploy, memilih vendor, membeli resource, SSH, install package, atau mengubah code/config/runtime.

Keputusan awal: **8 vCPU, RAM 16 GiB, CPU-only, persistent SSD 60 GB, Linux x86_64**, satu worker dan satu chat aktif. Ini pilihan awal untuk demo bertraffic rendah dengan prioritas biaya; kelayakan latency harus dibuktikan pada kandidat server sebelum dianggap memenuhi target UX. GPU bukan persyaratan fungsional aplikasi.

Dasar: [DEPLOYMENT_READINESS_AUDIT_17E_A.md](DEPLOYMENT_READINESS_AUDIT_17E_A.md), terutama bagian3–6, dan [PRODUCTION_PACKAGING_17E_B.md](PRODUCTION_PACKAGING_17E_B.md), terutama bagian4–6,13–15,19–20. Semua rentang resource di bawah diambil dari17E-A. Angka pilihan final adalah titik dalam rentang tersebut, bukan benchmark atau minimum resmi model.

## 1. Extracted resource evidence

**Measured / historical evidence dari17E-A, tidak diukur ulang pada tahap ini:**

| Komponen | Hasil audit | Batas interpretasi |
|---|---|---|
| CPU development | Ryzen7 4800H, 8core/16logical processors | Bukan bukti8vCPU VPS setara laptop; generasi CPU, alokasi dan contention berbeda |
| RAM development | 15,36GiB fisik | Bukan peak RAM atau minimum memory inference |
| GPU development | RTX2060, VRAM6.144MiB = 6GiB | Keberadaan GPU tidak membuktikan historical benchmark seluruhnya berjalan di GPU |
| Ollama ketika17E-A | Metadata endpoint tidak tersedia; daemon tidak berjalan | Versi daemon dan live CPU/GPU residency saat itu tidak terverifikasi |
| Project snapshot17E-A | 28.047.600byte, sekitar26,75MiB | Termasuk benchmark/backup lama; mengecualikan cache/.env dan dependency di luar project. Bukan ukuran production installation |
| PDFs aktif | 516.731byte, sekitar504,62KiB | Corpus saat itu10PDF/40halaman |
| Chroma aktif | 1.616.036byte, sekitar1,54MiB |80record/80embedding/dim1024; jangan proyeksikan growth index linear tanpa data |
| Seluruh model store lokal |12.029.271.941byte, sekitar11,20GiB | Termasuk Qwen lama dan Gemma yang tidak dibutuhkan runtime saat ini |
| Historical17C-1,55case | Respons mean14,955s; median14,519s; max27,795s | Bukan CPU-only benchmark, capacity test atau SLA server baru |
| Draft generation53call | Mean4,952s elapsed/call | Bukan total RAG latency; rewrite/verifier/selector dapat menambah call |

**Current local model requirement:**

| Requirement | Footprint dalam manifest audit | Penggunaan |
|---|---:|---|
| `qwen3:4b-instruct` |2.497.293.803byte, sekitar2,50GB | Generation dan auxiliary RAG |
| `qwen3-embedding:0.6b` |639.150.858byte, sekitar0,64GB | Embedding query dan document ingestion |
| Ollama native | Ukuran instalasi daemon belum diinventaris terpisah | Menjalankan kedua model pada server yang sama |

Jumlah referensi blob/config kedua manifest sekitar **3,14GB**, hasil penjumlahan angka audit; bukan peak RAM/VRAM atau pengukuran baru unique allocated disk. Layer bisa dibagi, dan model store penuh11,20GiB tidak sama dengan kebutuhan dua model runtime. Ukuran isi blob cocok dengan manifest pada audit; hash ulang seluruh weight multi-GB tidak dilakukan.

Pertahankan exact manifest/template/parameter/blob, khususnya tag instruct lokal; jangan berasumsi tag publik dengan nama mirip identik. ModelQwen lama/Gemma tidak perlu ikut diprovision untuk aplikasi ini. RAM/VRAM inference juga membutuhkan context/KV cache, runtime, OS, FastAPI dan Chroma; tidak dapat disamakan dengan3,14GB disk.

**Estimated / planning evidence:** tiga profil bagian2–4 adalah estimasi resource17E-A. Tidak tersedia peak RAM/VRAM, throughput per CPU, cold-start latency atau kapasitas concurrent yang sudah terukur. Hasil453automated tests PASS adalah bukti fungsional packaging17E-B, bukan bukti kapasitas hardware.

## 2. Minimum / personal demo

| Field | Profil asli17E-A |
|---|---|
| vCPU |4–8 |
| RAM |16GiB |
| GPU requirement |CPU-only memungkinkan; GPU opsional |
| VRAM |Tidak diperlukan pada pilihan CPU-only; audit tidak menetapkan ukuran GPU untuk profil ini |
| Persistent disk |40–60GB SSD |
| Expected concurrency / use case |Penggunaan personal atau demo jarang; current app tetap **1chat aktif** |
| Limitation |Terima kemungkinan latency lebih lama; belum ada CPU-only performance measurement atau jaminan public concurrency |

Ini baseline ekonomis, bukan ukuran minimum matematis model. Batas bawah tidak otomatis menjadi pembelian yang paling tepat bila CPU shared/burstable menghasilkan latency tidak stabil.

## 3. Recommended / small public demo

| Field | Profil asli17E-A |
|---|---|
| vCPU |8–12 |
| RAM |16–32GiB |
| GPU requirement |Profil audit menyarankan GPU yang didukung Ollama untuk headroom/UX; bukan requirement fungsional |
| VRAM jika GPU |8–12GiB |
| Persistent disk |60–100GB SSD |
| Expected concurrency / use case |Demo publik kecil, resource headroom lebih besar; konfigurasi sekarang tetap **1chat aktif** |
| Limitation |Performa/parallel capacity belum terukur; GPU tidak otomatis mengubah guard, limiter atau jumlah worker |

17E-A memilih profil ini sebagai sasaran demo publik yang lebih nyaman. Tahap17E-C1 mempertahankan profil tersebut sebagai jalur upgrade, sambil memilih CPU-only lebih dahulu untuk prioritas biaya dan traffic awal rendah. Jika UX cepat menjadi syarat wajib sejak hari pertama, profil ini lebih tepat untuk dievaluasi sebelum pembelian.

## 4. Comfortable / higher concurrency

| Field | Profil asli17E-A |
|---|---|
| vCPU |12–16 |
| RAM |32–64GiB |
| GPU requirement |GPU yang didukung Ollama |
| VRAM jika GPU |16–24GiB |
| Persistent disk |100–200GB SSD |
| Expected concurrency / use case |Headroom lebih besar untuk kebutuhan pertumbuhan; **deployment unchanged masih dibatasi1chat aktif** |
| Limitation |Nama profil bukan janji jumlah chat parallel. Memanfaatkan parallelism kelak perlu capacity validation dan persetujuan perubahan konfigurasi; hardware tidak menyelesaikan locking/limiter antar proses |

Tidak memilih profil ini untuk deployment pertama karena belum ada bukti workload yang memerlukannya. Tidak menaikkan MAX_CONCURRENT_CHATS atau jumlah worker pada tahap ini.

## 5. CPU-only feasibility

**Ya, current app secara arsitektur dapat berjalan CPU-only.** GPU tidak menjadi syarat pada kode RAG/FastAPI; inference dilakukan oleh Ollama. Dokumentasi Ollama membedakan model yang berjalan100%CPU,100%GPU, atau campuran CPU/GPU. [Ollama FAQ: processor residency](https://docs.ollama.com/faq#how-can-i-tell-if-my-model-was-loaded-onto-the-gpu).

Resource CPU-only berdasarkan audit: **4–8vCPU,16GiBRAM,40–60GB persistent SSD**. Untuk pilihan awal yang lebih masuk akal dalam rentang itu, pilih **8vCPU/16GiB/60GB**. Bukan menurunkan model, context, budget atau pipeline agar muat.

Trade-off: CPU melakukan embedding dan generation serta berbagi resource dengan OS/API/Chroma. Satu pertanyaan dapat membutuhkan beberapa model calls berurutan, sehingga latency draft bukan keseluruhan waktu tunggu. CPU-only berpotensi membuat slot chat tertahan lebih lama dan meningkatkan peluang SERVICE_BUSY. Cold model load, model swapping dan CPU contention juga perlu diperiksa pada host target. **Tidak ada angka detik/token-per-second/speedup CPU-only yang dapat dijanjikan dari evidence saat ini.**

Pilihan ini layak sebagai titik awal demo yang jarang dipakai, dengan kesediaan menerima waktu tunggu dan menguji kandidat server. Belum cukup bukti untuk menyebutnya memenuhi UX publik bertraffic ramai. Stabilitas service, memory headroom dan latency harus dibedakan; cukup RAM tidak otomatis berarti respons cepat.

## 6. GPU benefit

GPU layak dievaluasi jika generation menjadi bottleneck latency, slot1chat terlalu lama terpakai, atau waktu tunggu mengganggu demo/user experience. GPU dapat memberi headroom compute inference; manfaat aktual bergantung GPU, VRAM, context, model residency dan driver. Tidak ada persentase/perbandingan kecepatan yang diukur di sini.

Untuk upgrade demo kecil, gunakan rentang **8–12GiBVRAM** dari profil2. Local RTX2060 6GiB adalah evidence perangkat development, bukan rekomendasi bahwa semua deployment hanya membutuhkan6GiB. Pastikan kandidat/driver didukung Ollama sebelum dipilih. [Ollama hardware support](https://docs.ollama.com/gpu).

GPU tidak menaikkan concurrency aplikasi secara otomatis: guard tetap1. Ia mungkin mengurangi waktu slot sibuk bila inference memang bottleneck, tetapi besarnya penurunan SERVICE_BUSY belum diketahui. Parallel inference juga membutuhkan memory context tambahan; kapasitas parallel tidak boleh disimpulkan dari VRAM saja. [Ollama concurrency FAQ](https://docs.ollama.com/faq#how-does-ollama-handle-concurrent-requests).

Tidak perlu GPU bila demo bertraffic rendah pada CPU-only sudah memenuhi waktu tunggu yang disepakati. Jangan membeli GPU hanya karena label production.

## 7. Storage requirement

| Kategori | Evidence / kebutuhan |
|---|---|
| Application | Snapshot project26,75MiB mencakup artifact non-runtime. Ukuran clean app+venv+Ollama binary/OS belum diaudit terpisah; jangan menyebutnya instalasi26,75MiB |
| Ollama models | Referensi dua model runtime sekitar3,14GB; jangan wajibkan seluruh model store development11,20GiB |
| PDFs | Sekitar504,62KiB untuk10PDF saat audit; upload berikutnya menambah storage |
| Chroma | Sekitar1,54MiB saat audit; simpan **seluruh** SQLite/index folder, bukan SQLite saja |
| Operational data | OS, dependency wheels/venv, temp upload/staging, logs dan certificate state membutuhkan ruang tambahan yang belum diukur rinci |
| Backup/restore headroom | Ruang untuk matching snapshot PDF+Chroma, staging dan preserved current state ketika restore; jumlah retained copies menentukan kebutuhan. Backup model terpisah dapat jauh lebih besar |

Rentang disk tetap dari17E-A: **40–60GB minimum,60–100GB recommended,100–200GB comfortable**. Pilihan awal **60GB persistent SSD**, bukan ephemeral instance disk. Ini planning capacity dengan headroom, bukan hasil pengukuran konsumsi production total. Backup di luar mesin dan retention-nya dipilih terpisah, tidak dianggap sudah termasuk resource yang dibeli.

PDF+Chroma harus dibackup sebagai pasangan konsisten setelah app/semua writer berhenti, sesuai packaging17E-B. Jangan memasukkan secret/.env ke snapshot. Sisakan ruang untuk backup/restore dan pertumbuhan sebelum disk hampir penuh; disk yang cukup untuk model saja belum cukup untuk operasi24/7. Jangan membawa seluruh benchmark/artifact lama sebagai runtime payload.

## 8. Recommended first server

**Recommended first server:**

```text
vCPU:                       8
RAM:                        16 GiB
GPU:                        Tidak diperlukan untuk awal; CPU-only
Persistent disk:            60 GB SSD
OS:                         Linux x86_64 dengan systemd; Python 3.11 venv
Expected concurrent chats:  1 active chat; excess request -> 503 SERVICE_BUSY
Reason:                     Titik atas profil minimum17E-A; sesuai biaya/traffic
                            awal rendah, tetap model/pipeline existing dan
                            sederhana untuk dipindahkan ke host lebih kuat.
```

Ini **satu rekomendasi final awal**, bukan dua deployment path. Angka8/16/60 sudah ada dalam rentang audit. Pemilihan CPU-only mempertimbangkan MAX_CONCURRENT_CHATS=1 dan tidak mengklaim GPU wajib untuk fungsi RAG. Ini juga bukan klaim biaya termurah antar provider karena belum ada penawaran/harga yang dibandingkan.

Tetap gunakan arsitektur:

```text
Internet
  -> Caddy HTTPS
  -> FastAPI + frontend (ONE Uvicorn worker)
  -> Ollama native, same server (generation + embedding)
  -> embedded Chroma + PDFs pada persistent disk
```

Supervisor systemd dan same-origin frontend mengikuti packaging. Uvicorn/Ollama tetap loopback; embedded Chroma tidak diberi public port. Tidak redesign, containerization atau pemisahan host.

Sebelum komitmen resource jangka panjang, pastikan tersedia jalur upgrade RAM/vCPU/disk atau pemindahan paired data ke mesin GPU tanpa mengganti model/RAG. Kemudahan upgrade itu kriteria kandidat yang harus diverifikasi, bukan capability provider yang sudah dipastikan. Pemilihan distro/versi Linux spesifik menunggu kandidat dan compatibility check; tidak menambahkan versi OS yang belum diaudit.

## 9. Upgrade triggers

Indikator keputusan; **tidak memasang monitoring atau angka threshold baru**:

| Indikator | Langkah penilaian / resource yang relevan |
|---|---|
| RAM pressure, swap berat atau OOM | Periksa model residency/context/runtime; pertimbangkan RAM menuju rentang16–32GiB profil2. Jangan mengurangi budget/RAG diam-diam |
| CPU saturation/CPU contention selama inference | Bandingkan hardware/alokasi CPU dan waktu generation pada workload sama; pilih CPU lebih kuat atau GPU bila inference menjadi bottleneck |
| Latency tidak memenuhi waktu tunggu yang disepakati | Pisahkan embedding/load/generation/QC/I/O; bila compute dominan, evaluasi GPU profil2 sebelum menganggap RAM/disk sebagai solusi |
| Frequent SERVICE_BUSY untuk traffic sah | Bedakan burst request dari request lama; ukur waktu slot aktif dan kebutuhan user. Mesin lebih cepat mungkin membantu, tetapi tidak otomatis mengizinkan>1chat |
| Makin banyak user bertanya bersamaan | Profil2/3 dapat dievaluasi; concurrency config memerlukan tahap terpisah dan pengujian. Tetap one-worker/arsitektur existing sampai ada persetujuan lain |
| Free disk tidak cukup untuk growth dan satu siklus backup/restore | Perbesar persistent disk dalam rentang audit dan tinjau retention/log growth; jangan menghapus corpus/index/backup tanpa keputusan operator |
| PDF/index/model loading I/O lambat | Periksa storage persistent/latency I/O sebelum membeli lebih banyak vCPU/GPU |

SERVICE_BUSY juga dapat berasal dari pola pemakaian atau slot tertahan karena dependency bermasalah; diagnosis dahulu sebelum membeli resource. Administrasi dokumen tetap dijadwalkan saat maintenance karena embedding upload dan lock lifecycle dapat bersaing dengan chat.

## 10. Uncertainties

- Belum ada CPU-only benchmark current corpus pada host target; historical14,519s median tidak dapat dipakai sebagai prediksi CPU-only VPS.
- Belum ada peak RAM/VRAM atau multi-user throughput terukur. Profile3 tidak memberikan angka kapasitas concurrent yang sah.
- Alokasi8vCPU tidak menjelaskan CPU generation, dedicated/shared entitlement, throttling, memory bandwidth atau disk I/O; perlu diperiksa pada kandidat nyata.
- Ukuran venv/OS/daemon, retention log/snapshot, pertumbuhan upload serta model cold-load belum diukur sebagai total production footprint.
- Harga, upgrade path, persistent storage guarantees, uptime dan GPU availability belum dibandingkan antar provider. Tidak memberi estimasi biaya tanpa penawaran nyata.
- Validasi Linux/Caddy/systemd, model compatibility, actual origin/admin secret, DNS/TLS/firewall, restore drill dan readiness/UX acceptance tetap pekerjaan deployment berikutnya, sesuai17E-B.
- Seluruh corpus/katalog/PDF tetap public. Single-server/embedded Chroma bukan HA atau desain akses dokumen confidential.

Readiness memastikan availability dasar tanpa inference; ia tidak menyelesaikan uncertainty latency/peak memory. CPU-only first deployment tetap keputusan dengan validasi kandidat yang belum dilakukan, bukan kualitas layanan yang telah terbukti.

## 11. Confirmation: no existing files/runtime/database changed

**Satu-satunya file baru tahap ini adalah `INFRASTRUCTURE_SELECTION_17E_C1.md`.** Kalimat “no files changed” berarti tidak ada **file existing** yang diubah; laporan baru ini memang dibuat sesuai permintaan.

Pemeriksaan SHA256 sebelum/sesudah mencakup **304file existing**, termasuk source/config/templates/tests, `.env` (digest saja), PDFs, seluruh file active Chroma dan historical artifacts. Hasil: **0changed,0missing**; hanya laporan ini ditambahkan. Cache/OS metadata berada di luar scope pembandingan byte. Database tidak dibuka melalui SDK; tidak perlu recompute fingerprint atau menjalankan regression/quality benchmark untuk laporan saja. Bukti logical snapshot dan453PASS tetap berasal dari hasil17E-B, bukan pengujian baru17E-C1.

Tidak ada model call/download, startup service, deploy, VPS/account creation, pembelian, SSH, instalasi package, backup/restore/reindex, firewall/port/DNS/TLS change, atau perubahan budget/model/prompt/RAG/database. Pemeriksaan online hanya dokumentasi resmi Ollama untuk konfirmasi kemampuan CPU/GPU; tidak mengakses server aplikasi atau provider resource.

**STOP setelah laporan; pemilihan/pembelian/deployment resource nyata menunggu keputusan berikutnya.**
