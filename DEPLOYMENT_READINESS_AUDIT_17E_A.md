# Tahap 17E-A — Deployment Readiness Audit

Tanggal: 21 Oktober 2026. **AUDIT ONLY; belum deploy dan belum siap dinyatakan public-ready.**

Rekomendasi awal: **satu Linux server, Python 3.11 venv, satu worker Uvicorn, frontend tetap disajikan FastAPI, Ollama native pada loopback, Chroma embedded dan PDF pada persistent disk, Caddy untuk HTTPS, systemd untuk startup/restart.** Ini keputusan desain untuk demo publik kecil; bukan klaim high availability atau kapasitas concurrency yang sudah teruji.

Penghalang utama sebelum internet exposure: HTTPS/domain; origin dan trusted proxy/IP limiter yang benar; provisioning model identik dan data persisten; secret admin bila mutation diaktifkan; service supervision; readiness/monitoring dan backup/restore konsisten. Belum ada deployment configuration yang menerapkan hal-hal tersebut.

Metode: membaca source dan artifact lama, AST import inventory tanpa mengimpor aplikasi, hashing file, ukuran filesystem, CIM Windows, `nvidia-smi`, dan tiga percobaan GET metadata Ollama. Tidak menjalankan FastAPI, SDK Chroma, ingestion, model inference, embedding, benchmark, instalasi, atau perubahan network/service. Semua rekomendasi berikut **belum diterapkan**.

## 1. Current architecture

```text
Browser (HTML/CSS/plain JS; history dan admin token hanya memori tab)
  | GET /, /static/*                     | POST /chat {question, history}
  +---------------------> FastAPI api:app <--------------------------+
                           | security middleware: origin, quota,
                           | body/filename validation, admin mutation gate
                           |
                           +--> buka_collection(): embedded Chroma persistent
                           |
                           +--> jawab_pertanyaan()
                                optional rewrite --+-> Ollama /api/generate
                                deterministic route|
                                query embedding ---+-> Ollama /api/embed
                                primary Top K=3 ------> Chroma query
                                same-page +/-2 -------> Chroma get
                                draft generation --+-> Ollama /api/generate
                                optional verifier -+
                                optional 1 revision+
                                evidence selector -+
                                final answer + citation
                           |
                           +--> final HTTP JSON {answer, sources}

Public GET /documents -------------> metadata Chroma
Public GET /documents/file/{name} -> registry Chroma + original documents/*.pdf
Admin POST/PUT/DELETE documents ---> PDF validation/extraction/chunking
                                    -> embedding Ollama -> PDF + Chroma commit

Persistent disk: documents/ + chroma_data/
Separate Ollama storage: model manifests + blobs
```

Source utama: `api.py:177 chat`, `rag_chat.py:141 jawab_pertanyaan`, `retriever.py:14 buka_collection`, `retriever.py:30 cari_chunk`, `document_files.py:7 buka_pdf_aktif`. `/chat` mengirim satu respons setelah seluruh pipeline selesai; tidak ada token streaming. Overview membaca katalog deterministik, tidak selalu memerlukan model, tetapi `/chat` tetap memeriksa collection terlebih dahulu. Follow-up overview masih dapat memanggil rewrite.

## 2. Runtime dependency map dan startup

| Komponen | Sifat | Kebutuhan nyata |
|---|---|---|
| Browser + frontend | State sementara per tab | HTML, CSS, `app.js`, `documents.js`; tidak ada build/Node server |
| FastAPI/Uvicorn/Pydantic/multipart/security | Mayoritas stateless; limiter/lock/config dalam proses | Python dan dependency terpasang, frontend tersedia, env valid |
| RAG/router/rewriter/verifier/selector | Compute per request; tidak persistent | Modul Python lokal pada closure import; prompt/config tetap |
| Ollama | Compute-heavy; model weights persistent | Daemon dapat dihubungi dan dua model runtime tersedia |
| Chroma embedded | Persistent + RAM/index/CPU | Seluruh folder `chroma_data`, collection `dokumen_latihan`, writable |
| PDF | Persistent | `documents/`; diperlukan untuk source viewer dan lifecycle, bukan pembacaan teks setiap chat |
| Admin secret/origin/limit | Persistent configuration; dibaca saat import | Environment proses; restart untuk menerapkan konfigurasi baru |
| Temp upload/rollback | Sementara; RAM + disk | OS temp dan staging dalam `documents/`, ruang bebas dan permission |
| OpenAI adapter/SDK dan dotenv | Optional benchmark pathway | Default API tidak mengaktifkan provider cloud; tidak diperlukan credential OpenAI untuk local chat |
| Evaluation JSON, diagnostic, Node test | Development/benchmark | Tidak dibaca oleh runtime `/chat` |

Entry point adalah **`api:app`**, bukan `main.py` (script percobaan lama memakai model lain). Startup tidak menjalankan ingestion atau memuat model. `StaticFiles` memerlukan folder frontend pada startup. Lifespan hanya mereset limiter. Ollama/collection baru diperiksa pada operasi yang memerlukannya; backend bisa hidup saat AI mati.

Command lokal terdokumentasi di `DOCUMENT_ADMIN_PROTECTION_17D1.md:221`: `python -m uvicorn api:app --env-file .env --host 127.0.0.1 --port 8000 --no-proxy-headers`. Ini referensi command yang ada, **tidak dijalankan pada audit**. Penggunaan `--reload` hanya untuk pengembangan. Import `api` harus menemukan modul project: launch dari direktori app atau tetapkan app-dir/WorkingDirectory secara eksplisit.

## 3. Current resource evidence

Pengukuran live 21 Oktober 2026 sekitar 20:39 WIB; receipt di `diagnostics/deployment_audit_17e_a_evidence.json`. GiB/MiB memakai basis 1024; GB memakai basis desimal.

| Resource | Evidence |
|---|---|
| OS / Python | Windows build 26200; Python 3.11.9 x64 |
| CPU | AMD Ryzen 7 4800H; 8 core / 16 logical processors |
| RAM fisik | 16.495.435.776 byte = 15,36 GiB; bukan pengukuran peak RAM aplikasi |
| GPU | NVIDIA GeForce RTX 2060, **6.144 MiB VRAM**, driver 592.82; 0 MiB used saat snapshot |
| Integrated GPU | AMD Radeon Graphics; CIM melaporkan 512 MiB adapter memory; bukan kapasitas inference yang dibuktikan |
| Project sebelum audit | 279 file / 28.047.600 byte = 26,75 MiB, mengecualikan `.env`, cache, `.git`, node_modules; termasuk hasil benchmark dan dua backup lama |
| Active Chroma | 5 file / 1.616.036 byte = 1,54 MiB |
| Active PDFs | 10 file / 516.731 byte = 504,62 KiB |
| Frontend | 4 file / 47.141 byte |
| Dua backup Chroma lama | 1.255.588 dan 1.906.852 byte; bukan runtime aktif |
| Model store lokal | 12.029.271.941 byte = 11,20 GiB, termasuk model di luar runtime |
| Ruang bebas C: | Sekitar 44,0 GiB pada snapshot; bukan persistent capacity server target |

`Win32_VideoController.AdapterRAM` memberi angka sekitar 4 GiB untuk NVIDIA; diprioritaskan hasil `nvidia-smi` 6 GiB karena field CIM tidak representatif untuk VRAM ini. Tidak menyimpulkan GPU sedang dipakai inference dari keberadaan perangkat.

Inventaris **manifest di disk**, bukan hasil live `/api/tags`:

| Tag/name lokal | Referensi blob/config per manifest | Dipakai runtime API |
|---|---:|---|
| `qwen3:4b-instruct` | 2.497.293.803 byte, sekitar 2,50 GB | Ya: generation + auxiliary |
| `qwen3-embedding:0.6b` | 639.150.858 byte, sekitar 0,64 GB | Ya: embedding |
| `qwen3:4b` | 2.497.293.931 byte | Tidak; script lama |
| `huggingface.co/bartowski/google_gemma-4-E4B-it-GGUF:Q4_K_M` | 6.395.541.576 byte | Tidak |

Semua blob yang direferensikan ditemukan dengan ukuran cocok; **integritas isi multi-GB blob tidak di-hash ulang**. Ukuran per manifest tidak boleh dijumlahkan sembarang sebagai kebutuhan disk unik karena layer dapat dibagi. Dua weight Qwen lokal ini justru memiliki digest berbeda; jangan berasumsi tag instruct hanya alias identik.

Manifest SHA-256 runtime:

- Instruct: `0edcdef34593eac1aa2be9c7d06c432dcf81945adca5eca2f27662c18f168ba0`.
- Embedding: `ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d`.

Tidak mengasumsikan `qwen3:4b-instruct` dapat dipulihkan hanya dengan menarik tag publik bernama sama. Migrasi harus mempertahankan manifest, template, parameter, dan blob yang tepat.

**Status saat audit:** tidak terdeteksi listener TCP pada 80/443/8000/8879/11434. GET `/api/version`, `/api/tags`, `/api/ps` gagal `URLError`. Ollama tidak tersedia, versi daemon dan CPU/GPU allocation live tidak dapat dikonfirmasi. Tidak menyalakan daemon. Pemeriksaan port terpilih bukan audit firewall atau bukti tidak ada service pada port lain.

Historical latency offline, **bukan benchmark baru**:

| Metric 17C-1 | Nilai |
|---|---:|
| 55 case end-to-end | mean 14,955 s; median 14,519 s; max 27,795 s |
| Draft generation HTTP elapsed, 53 call | mean 4,952 s; median 4,204 s; max 9,721 s |
| Verifier, 28 call | mean 4,632 s |
| Evidence selector, 48 call | mean 5,475 s |
| Rewrite, 5 call | mean 2,747 s |
| Revision, 1 call | 4,061 s |
| Answer generation/revision output, 54 call | mean 71,89 token; max 369; seluruhnya stop |
| Final answer length, 55 case | median 147 karakter; max 1.305 |

Durasi per phase adalah elapsed request dari artifact, termasuk overhead/load/queue yang mungkin ada; bukan decode-only. Ada 135 generation/auxiliary call untuk 55 case; embedding tidak tercakup dalam hitungan tersebut. Dua overview tidak menjalankan generation. Auxiliary `length` tetap tercatat 14 call (2 verifier, 12 selector) dengan fallback existing. Tidak mengubah budget atau menafsirkan fallback sebagai outage.

17C-1 tetap **34/55**, pembanding 16F-B **35/55**; adaptive budget adalah product capability, bukan quality improvement. Data serial lama tidak mengukur throughput concurrent, uptime, peak memory, cold start server target, atau CPU-only versus GPU. Progress UX 3/10 detik berguna pada rentang wait historis, tetapi bukan jaminan request timeout/capacity.

## 4. CPU versus GPU

CPU-only secara arsitektur memungkinkan: kode Python tidak mensyaratkan CUDA dan Ollama mendukung eksekusi CPU. Keuntungannya provisioning lebih sederhana; kekurangannya compute inference bersaing dengan extraction/index/OS dan latency perlu diukur pada host target. GPU berpotensi mempercepat inference serta mengurangi beban CPU, dengan biaya operasional driver/VRAM dan memory pressure. **Tidak ada angka speedup yang diukur dalam audit ini.** RTX 2060 tercantum pada dukungan hardware Ollama; keberadaan GPU lokal tidak membuktikan seluruh model/contexts pernah resident di GPU. [Ollama hardware support](https://docs.ollama.com/gpu).

Pasangan weight runtime sekitar 3,14 GB di disk. Kebutuhan RAM/VRAM lebih besar: context/KV cache, model runtime, Python, Chroma, temporary arrays dan OS. Disk size bukan rumus peak VRAM. Untuk mengonfirmasi residency nanti, gunakan metadata running model ketika service memang sudah aktif; endpoint tersebut tidak melakukan inference. [Ollama running models](https://docs.ollama.com/api/ps).

## 5. Suggested server profiles

**Planning ranges**, bukan minimum resmi model atau janji jumlah user/SLA. Disk mencakup OS, venv, dua model, data, logs dan headroom; backup di luar mesin dihitung terpisah. Kapasitas saat ini kecil; compute/model lebih menentukan dibanding 80 record Chroma.

| Profile | vCPU | RAM | GPU / dedicated VRAM | Persistent SSD | Use case / limitation |
|---|---|---|---|---|---|
| 1 Minimum/personal demo | 4–8 | 16 GiB | CPU-only; GPU opsional | 40–60 GB | Penggunaan personal jarang, terima waiting lebih lama; belum layak menjanjikan concurrency |
| 2 Recommended/small public demo | 8–12 | 16–32 GiB | GPU yang didukung, 8–12 GiB VRAM | 60–100 GB | Headroom dua model/context; satu app worker, admission/concurrency terukur tetap diperlukan |
| 3 Comfortable/higher concurrency | 12–16 | 32–64 GiB | GPU yang didukung, 16–24 GiB VRAM | 100–200 GB | Lebih banyak headroom; kapasitas parallel wajib divalidasi. Hardware saja tidak memperbaiki limiter/lock antar proses |

Profile 2 adalah sasaran awal yang disarankan. Batas bawah bisa cukup untuk corpus sekarang tetapi belum dibuktikan di server. Tidak ada rekomendasi provider/harga; vCPU tidak identik dengan core laptop ini. Sebelum pembelian, validasi GPU support, persistent disk dan available memory pada kandidat yang dipilih.

## 6. Concurrency actual

`api.chat`, upload, replace, delete dan health memakai **`def` sinkron**, bukan async route yang mengubah inference menjadi parallel secara otomatis. FastAPI menjalankan sync route melalui thread pool; transport `urllib.request.urlopen` tetap blocking per call. Source package lokal dapat memverifikasi `fastapi.routing.run_endpoint_function` memanggil `run_in_threadpool` untuk non-coroutine. Tidak ada global semaphore/admission queue aplikasi.

Satu chat menjalankan rewrite/retrieval/draft/QC/selector secara berurutan; multi-topic retrieval juga berurutan. Antar chat dari browser berbeda dapat overlap pada thread berbeda. `ContextVar` budget/provider memisahkan state request; itu tidak membatasi compute atau memesan VRAM.

Ollama menentukan model residency, parallel execution dan antrean. Permintaan bersamaan meningkatkan context memory; model yang tidak muat bisa menunggu/unload-reload, dan overload dapat ditolak. Konfigurasi daemon efektif tidak diketahui ketika service mati. **Kemampuan FastAPI menerima request berbeda dari kapasitas Qwen menyelesaikan generation bersamaan.** [Ollama concurrency FAQ](https://docs.ollama.com/faq#how-does-ollama-handle-concurrent-requests).

`UPLOAD_LOCK` adalah `threading.RLock`: lifecycle memegangnya sepanjang persiapan termasuk embedding. Katalog, PDF validation, dan pembacaan neighbor expansion juga memakai lock ini. Primary vector query tidak memegangnya; chat tidak mendapat snapshot atomic sepanjang RAG. Akibatnya upload panjang dapat menahan katalog/PDF/expansion, dan mutation bersamaan dengan chat masih bisa menghasilkan context/sumber lintas waktu. Jangan mengklaim single-worker meniadakan race: satu worker masih banyak thread. Awal deployment sebaiknya jadwalkan mutation pada maintenance window dan jangan izinkan CLI writer kedua berjalan bersamaan.

Rate quota per menit bukan batas in-flight. Bahkan satu IP bisa mengirim beberapa chat sekaligus; UI `isSending` hanya melindungi satu tab. Timeout/retry browser tidak menjamin request backend pertama berhenti. Readiness dan overload policy harus direncanakan; tidak ditambahkan pada audit.

## 7. Persistent data versus development artifacts

**Harus survive restart/release:** seluruh `documents/`, seluruh `chroma_data/` (SQLite serta index/segment), model manifest+blob yang digunakan Ollama, environment/secret, versi dependency dan source release. Backup/provenance operasi perlu disimpan terpisah. Limiter, temp file dan history tab bukan persistent data yang harus direstore. Token tetap hanya memori tab frontend; nilai server berasal dari secret proses.

**Tidak dibutuhkan untuk menjalankan `/chat`:** `evaluation*.json`, `.qa*.log`, `diagnostics/`, report tahap lama, dua `chroma_data_backup_*`, corpus migration scripts/receipts, tests Node/Python, `.vscode`, `__pycache__`, PDF tersendiri di root workspace. Simpan artifact historis untuk audit di tempat lain; jangan expose dengan static mount atau ikut menyalin seluruh workspace secara membabi buta.

Closure modul lokal runtime terdiri dari 19 modul pada bagian 29. `chunker.py`, `embedder.py`, `vector_store.py`, `pdf_reader.py` tetap diperlukan karena import dan document administration; menghapusnya hanya karena chat membaca index akan merusak startup/import. Tidak menjalankan `vector_store.py`/reindex sebagai langkah startup.

## 8. Chroma deployment model

`retriever.buka_collection()` memanggil **`chromadb.PersistentClient(path=CHROMA_FOLDER, Settings(anonymized_telemetry=False))`** lalu `get_collection(..., embedding_function=None)`. Ini embedded local persistent Chroma, bukan HTTP server; tidak ada port Chroma yang perlu dibuka. Folder/SQLite harus sudah ada; tidak membuat collection baru untuk menggantikan missing index.

Satu instance kecil dapat mempertahankan model ini dengan filesystem lokal persistent, writer terkontrol dan backup offline. Ini pilihan sederhana yang membatasi scope; **dokumentasi Chroma merekomendasikan server-backed untuk production**, sehingga embedded pada demo awal adalah trade-off yang diterima secara eksplisit, bukan sertifikasi production Chroma. [Chroma PersistentClient](https://docs.trychroma.com/reference/python), [deployment modes](https://docs.trychroma.com/docs/overview/architecture).

RLock hanya intra-process, bukan distributed lock atau transaksi PDF+DB. Jangan membagi direktori data embedded ke beberapa app replica/network filesystem tanpa desain dan pengujian khusus. `PersistentClient` dibuka oleh helper request; lifecycle/cleanup client belum dikelola eksplisit oleh lifespan. Audit tidak membuktikan leak ataupun jaminan cross-process consistency dari SDK. Tidak membuka SDK Chroma selama audit karena pembacaan SDK sebelumnya terbukti mengubah byte internal storage.

## 9. Ollama deployment model

`embedder.py`: `http://localhost:11434/api/embed`, model `qwen3-embedding:0.6b`, `truncate=False`, timeout 300 detik. `rag_chat.py:75 minta_generation`: `http://localhost:11434/api/generate`, `qwen3:4b-instruct`, `stream=False`, `think=False`, temperature 0, timeout 300 detik per call. Budget jawaban/revision 384/768/1024; rewrite 256, verifier 192, selector 256. Tidak ada `num_ctx` atau `keep_alive` explicit pada payload; nilai efektif bergantung template/daemon, jangan menyamakannya dengan `num_predict`.

| Pattern | Implication |
|---|---|
| A Same host | URL localhost yang ada langsung cocok; sedikit komponen; resource app dan model berbagi mesin; satu titik gagal |
| B Separate hosts/private network | Bisa memisah compute, tetapi butuh konfigurasi URL aplikasi yang sekarang belum ada, ACL/TLS atau jaringan privat terkontrol, latency network, secret/service monitoring tambahan |

**Pilih A untuk deployment pertama.** `OLLAMA_HOST` adalah pengaturan listen daemon, bukan override outgoing URL Python yang hardcoded. Menyetelnya saja tidak membuat app menunjuk host remote.

Default model loading Ollama on demand; aplikasi tidak melakukan warmup dan tidak menetapkan keep-alive sendiri. Cold request dapat mencakup model load; persaingan dua model bisa menambah waktu. Kebijakan keep-alive/load daemon perlu dicatat dan dipertahankan saat provisioning; tidak dituning di sini. [Ollama FAQ](https://docs.ollama.com/faq).

## 10. Backup dan restore konsisten

Unit backup adalah **PDF + seluruh direktori Chroma + metadata release/config/model digest** pada titik waktu sama. Model weights dapat dibackup terpisah karena relatif statis; secret disimpan dengan akses terbatas, bukan masuk arsip publik.

Prosedur yang disarankan untuk 17E-B: masuk maintenance, hentikan app dan seluruh writer/CLI, tunggu proses lepas dan tidak ada mutation; snapshot/copy keseluruhan kedua direktori dalam keadaan quiescent. Jangan menyalin SQLite saja dari DB aktif atau hanya beberapa file HNSW. Buat manifest hash/count dan simpan salinan di luar mesin, terenkripsi bila sensitif; tetapkan retention dan pemilik backup. Tidak ada automation dibuat.

Restore ke instance terisolasi dan berhenti terlebih dahulu, gunakan pasangan snapshot yang sama dan versi aplikasi/Chroma yang tercatat, pulihkan permissions lalu validasi ID/count/metadata/vector dimension serta PDF matching sebelum traffic. Restore DB saja bisa membuat citation 404; restore PDF saja bisa membuat jawaban lama atau dokumen tak terindeks. Rollback lifecycle dalam RAM bukan backup durable: proses mati/disk full saat commit bisa mencegah pemulihan. Uji restore harus menjadi gate deployment mendatang, tidak dilakukan terhadap corpus aktif pada audit ini.

## 11. Network exposure

Public entry point hanya HTTPS reverse proxy 443, dan 80 untuk redirect/certificate challenge jika diperlukan. FastAPI bind loopback, Ollama loopback; Chroma tidak memiliki network service. Admin SSH hanya jalur pengelolaan yang dibatasi. Port internal 8000/11434 jangan dibuka ke internet. Saat ini command lokal bind 127.0.0.1; source tidak menjalankan listener otomatis.

Root/static/chat/health/katalog/PDF adalah public sesuai desain; `/docs`, `/redoc`, `/openapi.json` juga default FastAPI tersedia, perlu keputusan edge policy. CORS bukan firewall atau autentikasi dan tidak menghalangi non-browser client tanpa Origin. Audit port lokal tidak mengevaluasi firewall, NAT, DNS, cloud security group atau exposure mesin target.

## 12. HTTPS requirement

**BLOCKER BEFORE PUBLIC:** HTTP biasa tidak mengenkripsi `X-Admin-Token`, pertanyaan, history, jawaban dan PDF. HTTPS melindungi jalur browser–entry point; HTTP loopback proxy–app hanya diterima bila benar-benar satu host terkontrol. Jangan mengetik credential admin pada URL HTTP publik, jangan taruh dalam query string atau redirect yang dapat mengirim ulang token. Setelah TLS berfungsi, tetapkan kebijakan redirect dan pertimbangkan HSTS dengan hati-hati. Sertifikat/HTTPS belum dipasang.

## 13. Reverse proxy: Caddy versus Nginx

| Aspek | Caddy | Nginx |
|---|---|---|
| HTTPS | Otomatis mengelola sertifikat untuk site yang sesuai | TLS didukung; provisioning/renewal certificate perlu alur terpisah |
| Proxy | Konfigurasi ringkas untuk satu upstream | Sangat fleksibel; lebih banyak directive eksplisit |
| Body/timeouts/log | Tetap harus ditetapkan/ditinjau sesuai app | Tetap harus ditetapkan/ditinjau sesuai app |
| Beginner maintenance | Lebih sederhana untuk satu domain/server baru | Masuk akal jika operator sudah menguasai Nginx |

Rekomendasi **Caddy**, tetap tanpa static server terpisah; proxy semua route ke FastAPI. Automatic HTTPS mensyaratkan domain/reachability/persistent certificate state yang benar. [Caddy HTTPS](https://caddyserver.com/docs/quick-starts/https), [reverse proxy behavior](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy).

Proxy wajib meneruskan method/body, `X-Admin-Token`, Range/Content-Range, request ID dan Retry-After, mengendalikan forwarded headers, serta tidak cache `/chat` atau PDF (`Cache-Control: no-store` sudah dari app). Proxy tidak boleh langsung mengekspor folder `documents/`, karena akan melewati active-registry/filename validation.

Ukuran request perlu route-specific: chat 128 KiB, upload/replace 10 MiB + 64 KiB envelope. Nginx default `client_max_body_size` 1m akan memblokir upload yang sah bila tidak disesuaikan. [Nginx body limit](https://nginx.org/en/docs/http/ngx_http_core_module.html#client_max_body_size).

**Timeout penting:** Nginx default `proxy_read_timeout` 60s dapat memutus request diam sebelum app selesai; current pipeline belum streaming dan 300 detik adalah timeout **per model call**, bukan total chat. Proxy end-to-end policy tidak boleh disamakan begitu saja dengan 300s; rewrite/retry, embedding multi-topik, draft, QC/revision/selector dapat menumpuk. Tentukan batas total/overload operasional yang eksplisit sebelum public, lalu cocokkan timeout upstream/edge. Tidak menaikkan budget/timeout RAG di sini. [Nginx proxy timeouts](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_read_timeout).

Access log jangan merekam admin header, request body/history atau context. Query string arbitrer juga dapat berisi data sensitif; pilih log field minimal, request ID, status dan latency dengan retention. Jangan otomatis retry POST chat atau document mutation di proxy: bisa menduplikasi compute/operasi setelah response hilang.

## 14. Uvicorn/process model

Pilih **satu worker**, tanpa reload, supervised. Thread pool tetap memungkinkan concurrency; ini bukan mode satu chat saja. Multi-worker akan menggandakan RAM app/Chroma handles, limiter, lock dan kontensi Ollama, tanpa memberi GPU baru. Mutation lock antar worker tidak berbagi sehingga file/DB rollback dapat berlomba. Gunicorn tidak wajib ditambahkan untuk target satu worker dengan systemd.

`--no-proxy-headers` aman untuk command loopback development, tetapi di belakang proxy semua user terlihat sebagai IP proxy bila tetap demikian. Untuk deployment, trust hanya alamat proxy lokal/terkontrol, sanitasi forwarded header di edge, dan larang direct backend access. Jangan memakai trust-all tanpa jaminan tersebut. Uji dua client berbeda serta forged X-Forwarded-For sebelum public. [Uvicorn deployment/proxy headers](https://www.uvicorn.org/deployment/).

## 15. Limiter per proses

`security.InMemoryRateLimiter`: fixed-window per peer IP + operasi, 60 detik; chat 20, upload 5, replace 5, delete 10; state dibatasi 4.096 key. Reset pada restart/lifespan. Lock melindungi dict antar thread, tidak antar worker/server.

Satu instance/satu worker dapat mempertahankan baseline ini dengan keterbatasan jelas. NAT menggabungkan quota beberapa user; rotasi IP dapat menghindarinya. Multi-worker/server memberi quota berbeda per proses dan bukan limit global. Tidak ada concurrency reservation, global budget compute, atau proteksi DDoS yang lengkap. Redis/shared limiter dapat menunggu kebutuhan scale; jangan scale worker sebelum desain lock dan quota diperbarui.

## 16. Admin secret deployment

`document_admin.DocumentAdminConfig.from_environment()` membaca `DOCUMENT_ADMIN_TOKEN` saat import. Token kosong: mutation fail-closed 403; public read/chat tetap hidup. Invalid token config bisa menggagalkan startup. Nilai ASCII printable tanpa whitespace, maksimal 1.024 karakter; komparasi backend `hmac.compare_digest`.

Berikan token kuat melalui environment service/secret mechanism dengan permission minimal, misalnya file environment milik administrator yang hanya dapat dibaca pengelola service. Bukan frontend constant, URL, command line history, image layer, repo atau log. Tidak mencetak nilai pada audit. Rotation berarti ubah secret proses dan restart, kemudian admin memasukkan ulang di UI. Cloud secret manager dapat menunggu. Untuk public read-only demo, sengaja tidak menyetel token juga aman asalkan mutation memang ingin dinonaktifkan.

Snapshot shell saat audit tidak memiliki DOCUMENT_ADMIN_TOKEN; `.env` hanya terdeteksi dua nama variabel OpenAI yang berisi nilai, **nilainya tidak disalin**. Tidak mengasumsikan file `.env` lokal sudah menyediakan credential deployment admin. `.gitignore` mengecualikan `.env`; itu tidak menggantikan audit history/permission atau pengelolaan secret server.

## 17. Environment/config inventory

Nama berikut benar-benar diimplementasikan, tidak ada config URL/model/data path baru yang diciptakan.

| Nama | Default / makna | Kategori |
|---|---|---|
| `DOCUMENT_ADMIN_TOKEN` | Absent => mutation 403 | REQUIRED bila admin mutation ingin diaktifkan; optional untuk read-only |
| `ALLOWED_ORIGINS` | Dua origin localhost:8000 | REQUIRED disesuaikan untuk browser pada domain publik; comma-separated origin eksplisit, tanpa path/wildcard |
| `CHAT_MAX_CHARS` | 4000 | OPTIONAL tuning security, bukan RAG |
| `HISTORY_MAX_MESSAGES` | 24 input messages | OPTIONAL; RAG tetap membatasi 6 message/3 turn |
| `REQUEST_MAX_BYTES` | 131072 | OPTIONAL |
| `UPLOAD_REQUEST_MAX_BYTES` | 10551296 | OPTIONAL; validasi file tetap max 10 MiB |
| `BODY_TIMEOUT_SECONDS` | 30 | OPTIONAL; timeout penerimaan body, bukan model |
| `RATE_WINDOW_SECONDS` | 60 | OPTIONAL |
| `RATE_LIMIT_CHAT` / `UPLOAD` / `REPLACE` / `DELETE` dengan prefix lengkap `RATE_LIMIT_` | 20 / 5 / 5 / 10 | OPTIONAL; nama lengkap: `RATE_LIMIT_CHAT`, `RATE_LIMIT_UPLOAD`, `RATE_LIMIT_REPLACE`, `RATE_LIMIT_DELETE` |
| `RATE_MAX_KEYS` | 4096 | OPTIONAL |
| `RAG_DEBUG` | CLI RAG debug | DEVELOPMENT ONLY; API mengirim debug=False |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | Adapter benchmark optional | DEVELOPMENT/BENCHMARK ONLY untuk deployment local default; jangan kirim ke server bila tidak digunakan |

Environment app tidak otomatis membaca `.env`. `--env-file` Uvicorn/loader service harus memasukkannya ke environment sebelum import. SecuritySettings dan admin config dibaca sekali; parameter numerik harus positif dan valid, kesalahan config menggagalkan import. Riwayat tab bukan environment.

**Hardcoded, bukan environment yang tersedia:** generation model, embedding model, URL kedua endpoint localhost, folder data relatif script, collection, adaptive budget, auxiliary budgets dan timeout 300. Jangan mendokumentasikan `OLLAMA_URL`, `CHROMA_PATH`, atau `DOCUMENTS_PATH` sebagai app knob yang sudah bekerja.

**Konfigurasi service upstream, bukan fitur env app:** Uvicorn host/port/workers/proxy flags dan `FORWARDED_ALLOW_IPS`; Ollama `OLLAMA_HOST`, `OLLAMA_MODELS`, `OLLAMA_NUM_PARALLEL`, `OLLAMA_MAX_LOADED_MODELS`, `OLLAMA_CONTEXT_LENGTH`, `OLLAMA_MAX_QUEUE`, `OLLAMA_KEEP_ALIVE`. Nilai shell tidak membuktikan environment daemon Windows/service lain. Audit tidak mengubah satu pun; dokumentasi Ollama/Uvicorn pada bagian 6/9/14 mendasari pemisahan ini.

## 18. Windows → Linux portability

| Kelas | Temuan dan implikasi |
|---|---|
| BLOCKER untuk layout terpisah yang diusulkan | `documents` dan `chroma_data` hardcoded di sebelah script. Folder `/var/lib/...` tidak otomatis dipakai; perlu bind mount pada path yang sudah ada atau perubahan config terotorisasi nanti |
| BLOCKER provisioning | `.venv`/Python Windows dan model store akun Windows tidak dapat diasumsikan tersedia pada service user Linux. Buat venv Linux dari pins, sediakan exact manifest/blob dua model, data matching dan permissions |
| BLOCKER bila Python terlalu lama | `asyncio.timeout` memerlukan Python >=3.11; pilih 3.11 sebagai baseline yang saat ini terukur |
| SHOULD FIX / validate | Install pinned native Chroma dependencies pada target Linux/arsitektur; belum diuji wheel/driver/startup/import/test di Linux |
| SHOULD FIX | WorkingDirectory/app import, writable data/temp, read-only code, secret permissions, model owner dan service env eksplisit |
| SHOULD FIX | Linux case-sensitive; registry menggunakan casefold/collision checks, tetapi inventaris transfer tetap perlu memeriksa ejaan filename/segment yang persis sama |
| SHOULD FIX | Receipt/diagnostic lama berisi absolute Windows paths/backslash dan command PowerShell; jangan dijadikan startup/runtime dependency atau dianggap portable deployment script |
| OK source runtime | `Path(__file__).resolve().parent` untuk frontend, PDF dan Chroma; tidak bergantung current working directory untuk lokasi data |
| OK source runtime | Pathlib, UTF-8 JSON transport, relative fetch dan filename URL encoding; tidak ada drive Windows atau shell/subprocess OS command dalam closure runtime yang diperiksa |
| OK default topology | localhost cocok bila app dan Ollama native satu host; Linux tetap perlu memastikan loopback resolution/listening sesuai |

CIM/nvidia/PowerShell audit ini memang Windows-only dan tidak dikirim sebagai runtime Linux. Jangan menjalankan migration/benchmark script Windows untuk menggantikan deployment. Audit portability ini static, bukan pernyataan seluruh regression test sudah lulus di Linux.

## 19. Frontend serving topology

FastAPI `index()` mengembalikan `frontend/index.html`; mount `/static` melayani empat asset frontend. Fetch `/chat`, `/documents` dan URL PDF relatif; tidak ada hostname development yang harus diganti dalam JavaScript. Rekomendasi satu origin HTTPS, proxy ke FastAPI untuk semua route. Tidak perlu React/build tooling, Node runtime, server static terpisah atau CORS wildcard.

`ALLOWED_ORIGINS` tetap harus memasukkan public origin: middleware secara eksplisit menolak request mutation/chat dengan Origin yang tidak cocok, termasuk same-origin domain baru bila allowlist masih localhost. Jangan hanya mengandalkan fakta frontend dan API satu server.

## 20. Health/readiness gaps

`GET /health` hanya `{"status":"ok"}` dan tidak mengecek model, daemon, collection, data writable, PDF atau disk. Ini **liveness**, bukan readiness chat. Saat thread pool penuh oleh sync route, health sinkron juga dapat terlambat meskipun event loop hidup.

Deployment perlu readiness terpisah/preflight operasional: daemon dapat dijangkau, exact model tersedia, collection tidak kosong/dimensi cocok, folder PDF matching, permission dan disk cukup. GET tags/ps tidak menjamin inference sukses; pengujian terkontrol pada host target baru dibahas dalam deployment tahap berikutnya. Jangan restart FastAPI berulang hanya karena Ollama sedang cold/unavailable. Monitor dependency dan gunakan safe failure 17A. Tidak menambah endpoint/health call baru di runtime sekarang.

## 21. Startup/restart strategy

Pilih systemd untuk app, Ollama, dan proxy pada Linux: startup saat boot, dedicated user, env file, WorkingDirectory, restart on failure, restart delay/start-limit, graceful shutdown dan log journal. `After=` atau process active tidak membuktikan model readiness; provisioning/preflight tetap diperlukan. Restart tidak melanjutkan request yang terputus atau memulihkan rollback RAM. [systemd service supervision](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html), [Ollama Linux service](https://docs.ollama.com/linux).

Docker restart policy dapat menghidupkan ulang container, tetapi tidak otomatis memulihkan data, dependensi siap atau mesin host. Bila suatu saat container dipilih, gunakan restart policy dan daemon startup yang sesuai; jangan menganggap `on-failure` saja menyelesaikan reboot. [Docker restart policies](https://docs.docker.com/engine/containers/start-containers-automatically/). Tidak membuat service/container sekarang.

## 22. Native versus Docker decision

| Dimensi | Native Linux + venv + systemd | Docker/Compose |
|---|---|---|
| Pemahaman beginner | Proses/port/log langsung, komponen lebih sedikit | Perlu image/build/network/volume lifecycle |
| GPU/Ollama | Driver host + Ollama native | Tetap driver host, ditambah GPU/container integration |
| Persistent data | Direktori host dan ownership eksplisit | Volume/bind mount wajib; salah mount bisa data ephemeral |
| Reproducibility | Pin Python/dependency/Ollama/model manifest dan runbook | Image membantu userland reproducibility; tidak membekukan driver/model data otomatis |
| Backup/troubleshooting | Akses file/log langsung | Tetap backup matching; tambah inspeksi container/volume |

**Rekomendasi native untuk awal.** Docker dapat menunggu kebutuhan distribusi/deploy repeatability yang lebih besar; tidak diperlukan hanya karena target 24/7. Ini tidak menghapus kebutuhan version pinning, isolation user, patching dan restore drill pada native.

## 23. Security deployment gaps dan public visibility

| Kelas | Temuan |
|---|---|
| BLOCKER BEFORE PUBLIC | Domain/HTTPS/certificate renewal belum disiapkan; jangan mengirim admin credential melalui HTTP publik |
| BLOCKER BEFORE PUBLIC | Bind/firewall harus hanya membuka entry point; Ollama/Uvicorn internal, Chroma embedded tidak diekspos |
| BLOCKER BEFORE PUBLIC | Tetapkan production Origin dan trusted proxy policy; uji real client IP serta spoofing untuk limiter |
| BLOCKER BEFORE PUBLIC bila mutation aktif | Secret admin kuat, hanya server environment dan memori tab; backup serta maintenance mutation policy |
| BLOCKER BEFORE PUBLIC | Pastikan seluruh PDF memang boleh public; katalog dan source viewer **sengaja public**. Dokumen confidential memerlukan authorization tambahan sebelum diupload |
| BLOCKER BEFORE PUBLIC | Batas traffic/concurrency demo, proxy body/timeout, monitoring disk/dependency dan recovery/runbook sebelum mengiklankan layanan tersedia 24/7 |
| RECOMMENDED | Safe access log/request ID/status/latency, rotation/retention, host allowlist di proxy, security updates dan least privilege |
| RECOMMENDED | Tinjau exposure `/docs`/`redoc`/OpenAPI; jangan menyamakan menyembunyikan docs dengan autentikasi |
| RECOMMENDED | Monitoring disk growth, backup off-host, restore validation, alert certificate expiry/model missing, keputusan HSTS |
| ACCEPTABLE CURRENT LIMITATION | Limiter per proses dengan satu worker; shared admin token tanpa akun/role; public synthetic corpus |
| ACCEPTABLE CURRENT LIMITATION | Satu host/embedded Chroma, downtime maintenance, belum HA, generation non-streaming; hanya demo dengan traffic terkontrol |

UI/admin protection 17D-1 tidak memberi authorization read. Tidak boleh menaruh dokumen riil rahasia lalu mengandalkan token upload untuk melindungi PDF. Rate limit saat ini juga tidak menjamin tahan abuse banyak IP; exposure luas tanpa batas compute merupakan risiko biaya/resource meski seluruh inference lokal.

## 24. Deployment failure modes

| Failure | Actual existing behavior / batas bukti | Mitigasi deployment yang diperlukan |
|---|---|---|
| Ollama down | Primary embed/generation transport biasanya 503 `AI_UNAVAILABLE`, safe text + request_id; 504 untuk timeout, HTTP error lain 502. UI menghentikan loading saat fetch selesai/gagal. Overview mandiri mungkin tetap bekerja | Supervise daemon; readiness/alert; jangan automatic retry/loop model tanpa kebijakan |
| Qwen/embedding missing | 404 pada primary call dipetakan model missing/503. Rewriter/verifier/selector punya fallback existing, jadi kegagalan auxiliary tidak selalu menggagalkan chat | Provision exact model manifests; cek availability kedua tag, jangan auto-switch model |
| Chroma missing/collection kosong | `/chat` 503 `KNOWLEDGE_BASE_UNAVAILABLE`; katalog/PDF butuh registry juga | Persistent mount yang benar, readiness, restore matching; jangan create DB kosong otomatis |
| Chroma corrupt | Chroma/OSError/ValueError saat open masuk safe 503; error tak terpetakan dapat menjadi generic 500. Tidak ada auto-repair terbukti | Hentikan writer; diagnosis/snapshot aman dan restore; jangan reindex otomatis |
| Disk penuh/permission | Lifecycle mencoba rollback; bisa 500/503 dan `DOCUMENT_ROLLBACK_INCOMPLETE` bila recovery juga gagal. Read/open Chroma bisa gagal; endpoint tidak secara spesifik mendiagnosis disk full | Free-space alert/headroom, permission preflight, maintenance dan restore runbook |
| PDF folder/file hilang | Citation viewer 404, katalog dari Chroma masih bisa menyebut file, factual chat tetap bisa menjawab indexed text | Monitor pasangan file/index, restore konsisten; jangan menyebut chat sehat sebagai bukti PDF lengkap |
| App crash / power loss saat mutation | Koneksi putus; rollback RAM tidak durable; potensi PDF/index tak sinkron. Tidak ada background resume/job database | systemd restart + consistency check/manual recovery sebelum mutation/traffic lanjut |
| Server reboot | Tanpa supervisor tidak ada jaminan service hidup. UI request/history tab tidak dipulihkan server | Enable boot services, persistent mount ordering, cold readiness dan pemeriksaan ulang |
| TLS/proxy timeout/config | Browser dapat menerima HTML 502/504 atau network failure, bukan JSON request_id dari app; UI punya safe non-JSON/network error + retry. Backend lama mungkin masih bekerja | Monitor proxy/cert/DNS, jangan log credential, cocokkan timeout, jangan auto replay POST |
| Client tab tutup/network putus | Frontend berhenti menunggu tidak menjamin blocking `urlopen` backend/Ollama dibatalkan; ada potensi kerja sisa | Capacity policy dan timeout lintas layer; cancellation dapat menjadi tahap terpisah |

Timeout body 30 detik tidak menutup seluruh RAG dalam 30 detik. Request ID app tersedia untuk request yang mencapai middleware; error TLS/DNS sebelum app tidak memiliki ID app. Log proxy harus membantu korelasi tanpa menjanjikan ID end-to-end yang belum diimplementasikan. PDF file transfer gagal setelah header tidak dapat diubah menjadi respons JSON baru.

## 25. Proposed production directories

```text
/opt/ruang-dokumen/app/                source release + frontend, read-only
/opt/ruang-dokumen/venv/               Python 3.11 environment
/var/lib/ruang-dokumen/documents/      active PDFs + same-filesystem staging
/var/lib/ruang-dokumen/chroma_data/    entire embedded database
/var/lib/ollama/                      chosen model storage (service-owned)
/etc/ruang-dokumen/environment        protected app config/admin secret
/var/lib/caddy/                       certificate state (service-managed path)
off-host backup storage              matching PDF + Chroma snapshots
journal / rotated proxy access log   bounded operational logs
```

Ini **konsep**, bukan path yang aplikasi saat ini otomatis membaca. Default Linux Ollama storage/service home dan Caddy package paths harus diverifikasi pada instalasi yang dipilih. Bila memilih `/var/lib/ollama`, gunakan konfigurasi daemon yang tepat, bukan menganggap app mengatur model store.

Dengan source sekarang, `app/documents` dan `app/chroma_data` harus merujuk writable persistent directories tersebut melalui **bind mounts** yang disiapkan deployment, atau kelak tambahkan path config secara terpisah dengan persetujuan. Jangan hanya mengubah WorkingDirectory; data paths script-relative. Jangan jadikan seluruh app writable agar upload bekerja. Tidak membuat mount/symlink/memindahkan file pada audit.

## 26. ONE recommended initial architecture

```text
Internet
   | HTTPS 443 (HTTP 80 redirect/challenge bila dibutuhkan)
   v
Caddy (domain/TLS, minimal safe logs, request/time limits)
   | loopback, sanitized trusted forwarding
   v
FastAPI/Uvicorn — ONE worker, dedicated user, no reload
   |-- serves existing frontend + /chat + public catalog/PDF
   |-- admin mutation gate remains X-Admin-Token
   |-- embedded Chroma + PDFs -> persistent local disk
   +-- loopback :11434 -> native Ollama
                           qwen3:4b-instruct
                           qwen3-embedding:0.6b

systemd supervises app / Ollama / proxy
off-host matching backup; readiness + disk/service monitoring
```

Pilih satu Linux server profile 2, satu origin, tanpa Chroma server/Redis/Docker tambahan pada deployment pertama. Batasi demo traffic dan lakukan mutation saat maintenance. Alasan: sesuai localhost/runtime yang ada, meminimalkan perpindahan komponen, mempertahankan limiter/lock satu proses, dan tetap memakai local Qwen. Trade-off: single point of failure, embedded Chroma bukan rekomendasi production upstream, concurrency belum dibuktikan, tidak memberi confidential document access control. Bila target berubah menjadi banyak user atau dokumen rahasia, keputusan ini harus ditinjau lagi.

## 27. MUST FIX BEFORE DEPLOY — gate Tahap 17E-B

- [ ] Konfirmasi scope demo publik dan seluruh dokumen memang boleh diakses publik; jangan membawa confidential PDF/secret/benchmark ke static directory.
- [ ] Pilih Linux/Python 3.11/GPU yang didukung dan persistent disk; validasi dependency pins pada target, jangan menyalin venv Windows.
- [ ] Provision dua model **persis** manifest/template/params/blob runtime; dokumentasikan versi Ollama; jangan mengganti model/budget demi deployment.
- [ ] Salin pasangan PDF+seluruh Chroma secara quiescent; tentukan bind mounts/path yang benar dan least-privilege ownership; jangan reindex.
- [ ] Siapkan domain/DNS/HTTPS, certificate state/renewal, proxy host allowlist; hanya entry point publik, backend/Ollama loopback.
- [ ] Set `ALLOWED_ORIGINS` ke origin HTTPS publik; pastikan validasi Origin tidak memblokir browser resmi.
- [ ] Putuskan read-only demo atau admin aktif. Jika aktif, provision secret kuat lewat service environment dan pastikan token tidak masuk log/URL/asset.
- [ ] Satu Uvicorn worker tanpa reload; trusted proxy IP hanya edge; uji real IP/forwarded spoofing dan effective limiter.
- [ ] Tetapkan body/upload limits dan upstream timeout end-to-end, overload/in-flight bound serta kebijakan traffic demo. Jangan menganggap quota per menit cukup melindungi compute.
- [ ] Supervisor restart/boot/graceful stop; dependency/mount ordering; readiness/preflight yang memeriksa kedua model, collection dan file/index matching. Liveness dipakai sesuai fungsinya.
- [ ] Backup PDF+Chroma matching off-host, retention dan restore drill pada lokasi terisolasi; runbook disk full/crash during mutation.
- [ ] Logging aman dengan rotation, request_id bila tersedia, dependency/disk/TLS monitoring dan operator yang merespons alert.
- [ ] Validasi startup dan smoke QA terkontrol di server target, termasuk safe AI failure, citation/PDF, upload/replace/delete admin, 403/429, reboot/restart dan maintenance. Model calls atau mutation hanya pada tahap deployment yang kelak diotorisasi; audit ini tidak menjalankannya.

Ini daftar pekerjaan yang perlu dirancang/diterapkan pada tahap berikutnya, **bukan persetujuan otomatis untuk mengubah runtime, infrastructure, corpus atau RAG**.

## 28. CAN WAIT UNTIL AFTER FIRST DEPLOY

- Docker/Compose, remote Ollama dan pemisahan host compute.
- Chroma server migration, Redis/global limiter, distributed document lock dan multi-worker/replica, sampai skala benar-benar membutuhkan; diperlukan lebih awal bila single-instance constraints tidak dapat dipatuhi.
- Streaming token, cancel yang benar-benar membatalkan inference, background ingestion/job queue dan progress lebih rinci.
- Akun/roles/document-read authorization selama corpus benar-benar synthetic/public; **tidak dapat menunggu** jika dokumen confidential hendak dipakai.
- Advanced metrics/tracing, HA/multi-region, CDN dan static server terpisah. Basic alert/log/backup tidak termasuk yang bisa ditunda.
- Optimasi quality/latency, tuning model/context dan model pengganti hanya melalui tahap eksperimen yang terpisah; tidak bagian audit/deployment ini.

## 29. Files inspected dan evidence

Runtime source yang dibaca/static-inventoried:

- `api.py`, `security.py`, `document_admin.py`: lifecycle, HTTP contract, exception mapping, env, per-IP quota, body cap, token gate.
- `rag_chat.py`, `llm_provider.py`, `generation_context.py`: sequential RAG/QC, provider default, transport/timeout/budget.
- `query_rewriter.py`, `query_router.py`, `context_expansion.py`: rewriting/routing, bounded multi-topic/context, shared read lock.
- `answer_verifier.py`, `evidence_selector.py`: one-revision/fallback, final citation timing.
- `retriever.py`, `vector_store.py`, `embedder.py`, `pdf_reader.py`, `chunker.py`, `knowledge_catalog.py`: persistence, model/path assumptions, ingestion dependencies.
- `document_ingestion.py`, `document_files.py`: validation/registry, lock/staging/rollback, source PDF FileResponse.
- `frontend/index.html`, `style.css`, `app.js`, `documents.js`: static inventory/hashes; JS fetch/history/retry/progress/admin state inspection, no browser/server launch.
- `requirements.txt`, `.gitignore`; `.env` inspected **names/presence only**, secret values not output; `main.py` checked only to distinguish legacy entry point.

Historical sources read offline:

- `DOCUMENT_ADMIN_PROTECTION_17D1.md`, `BASIC_SECURITY_17D.md` and `diagnostics/document_admin_validation_17d1.json`.
- `diagnostics/adaptive_budget_analysis_17c1.json`, `evaluation_v2_result_17c1_adaptive_budget.json`; analysis includes comparison to 16F-B. No need rerun older benchmark to compute deployment metrics.
- Local Ollama model manifests/config references and blob sizes, CIM/nvidia/listener/disk metadata; no weights loaded or downloaded.

Audit artifacts added:

- `DEPLOYMENT_READINESS_AUDIT_17E_A.md` — this report.
- `diagnostics/deployment_audit_17e_a.py` — standalone read-only collector, never imports app/Chroma; Windows audit helper, not runtime.
- `diagnostics/deployment_audit_17e_a_before.json` — pre-audit hash inventory (excluding cache; `.env` digest separately).
- `diagnostics/deployment_audit_17e_a_evidence.json` — measured resources, manifest inventory, env presence, offline historical metrics.
- `diagnostics/deployment_audit_17e_a_validation.json` — final before/after/secret-leak/coverage validation receipt.

External references are linked at their relevant findings. They describe upstream behavior, not a guarantee of the stopped daemon's effective configuration. No generic vendor pricing or fabricated performance measurements were used.

## 30. Proof runtime/RAG/database/historical artifacts unchanged

Hash inventory covers **279 preexisting non-cache files plus `.env` digest separately**. Final validation menunjukkan **0 changed, 0 missing**, `.env` identik, seluruh 30 section tersedia, tidak ada secret terkonfigurasi yang tersalin ke artifact, dan hanya file audit yang ditambahkan (**5/5 diagnostic checks pass**). It includes every Python runtime/test, frontend, all active PDFs, all five active Chroma files, datasets/scorers/evaluation results and old backups. No Git repository is present, so integrity uses SHA-256 rather than a clean-working-tree claim. Newly added audit artifacts are listed separately; cache/OS metadata are outside byte-comparison scope.

Active database SQLite/length hashes also match the **post-17D-1** physical hashes in the prior receipt. Last verified logical snapshot: **10 PDFs / 40 pages / 80 records / 80 embeddings / 1.024 dimensions / 80 unique IDs**, fingerprint `0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`. Record/vector counts and logical fingerprint are **prior verified evidence**, supported by current byte identity; not claimed as a freshly recomputed Chroma query. PDF count/size are measured now; no text extraction/reindex is performed.

Tests are **not rerun** because this stage adds only audit/report/helper files and opening Chroma test/integrity utilities can change storage bytes. Latest existing receipt reports **422 PASS / 0 FAIL** (362 Python, 55 frontend, 5 transport); that is the 17D-1 result, not a new 17E-A test run. Current diagnostic validation covers unchanged-file hashes, resource evidence and report completeness, not product regression re-execution.

Zero inference/embedding/model download/paid API/benchmark/ingestion calls; zero new service processes, firewall changes, proxy installs, cloud resources or runtime edits. Only GET metadata probes were attempted against an unavailable local Ollama. Adaptive 384/768/1024, rewrite256/verifier192/selector256, temperature, prompts, models, retrieval/Top K3, same-page +/-2, citation selection, corpus and API/frontend behavior remain unchanged.

**STOP setelah audit. Tahap 17E-B menunggu persetujuan; tidak ada deployment yang dilakukan.**
