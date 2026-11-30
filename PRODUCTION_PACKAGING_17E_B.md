# Tahap 17E-B — Production Packaging & Configuration

Status: **SELESAI di code/config/template/tests; belum deploy.** Tanggal: 21 Oktober 2026.

Baseline adalah [audit 17E-A](DEPLOYMENT_READINESS_AUDIT_17E_A.md): satu Linux host, native Python venv + Ollama, satu worker Uvicorn, Caddy/HTTPS, PDF dan embedded Chroma persistent. Tidak menambah Docker, remote service, model baru, atau quality tuning.

## 1. Changes made dan pre-implementation check

Blocker yang ditangani di codebase: path data masih menyatu dengan source, URL Ollama hardcoded, startup tidak memvalidasi writable storage, tidak ada readiness dependency, belum ada batas concurrent chat, belum ada deployment/backup runbook. Trusted proxy/origin/secrets disiapkan melalui template dan dokumentasi, bukan diaktifkan pada mesin ini.

Ditambahkan `runtime_config.py`, `service_readiness.py`, `chat_capacity.py`, `/ready`, fail-fast chat admission, safe busy UX serta `deploy/`. Tidak mengubah HTTP success contract `/chat` (`answer`, `sources`), pipeline inference, document lifecycle atau normal progress/retry/history UX.

## 2. Portable path strategy

`RuntimeConfig.from_environment()` memakai pathlib; `PROJECT_ROOT` berasal dari lokasi source. Absolute path digunakan langsung; relative override selalu di-anchor ke project root sehingga launch dari CWD lain tidak mengubah data target. Default development tetap folder `documents` dan `chroma_data` yang ada sekarang. Tidak ada drive/user Windows dalam konfigurasi runtime baru atau template Linux.

`pdf_reader.DOCUMENTS_FOLDER` dan `vector_store.CHROMA_FOLDER` mengambil konfigurasi terpusat. Semua downstream ingestion/retrieval/PDF serving tetap memakai konstanta/helper existing. Tidak ada file/database aktif yang dipindah. `main.py` script percobaan lama tidak disentuh dan bukan entry point production.

## 3. Persistent data configuration

| Config | Development default | Contoh production |
|---|---|---|
| `DOCUMENTS_DIR` | `<project>/documents` | `/var/lib/ruang-dokumen/documents` |
| `CHROMA_DIR` | `<project>/chroma_data` | `/var/lib/ruang-dokumen/chroma` |

Kedua direktori harus sudah tersedia, berbeda dan tidak nested. Aplikasi tidak membuat direktori DB kosong ketika mount salah/hilang. Startup melakukan create/write/delete probe kecil untuk memastikan permission; tidak menulis record Chroma. Error konfigurasi menyebut nama setting tanpa mencetak raw env, secret, URL bercredential atau isi dokumen. File DB/collection existing tetap diverifikasi oleh helper buka_collection/readiness, tidak dibuat ulang.

Persistent directories, OS temp dan staging upload harus writable oleh service user; code/venv/frontend tidak perlu writable. Disk-full/rollback semantics document lifecycle 17C dipertahankan: best effort rollback saat exception, dengan `DOCUMENT_ROLLBACK_INCOMPLETE` bila pemulihan gagal. Tidak menjanjikan atomic transaction PDF+Chroma ketika power loss/process kill/disk penuh. Startup write probe dan readiness `os.access` bukan disk monitoring atau jaminan ruang cukup untuk upload berikutnya.

## 4. Ollama configuration dan model freeze

`OLLAMA_BASE_URL` default **`http://localhost:11434`**, mempertahankan URL development persis. Production template **`http://127.0.0.1:11434`**. Dari base tersebut dibangun `/api/embed`, `/api/generate`, dan GET metadata `/api/tags`. Validasi mengizinkan origin HTTP/HTTPS tanpa credential/path/query/fragment; bind wildcard 0.0.0.0/:: ditolak sebagai target. Tidak ada konfigurasi listen Ollama yang diubah.

Model names tetap fixed, bukan env baru: generation `qwen3:4b-instruct`, embedding `qwen3-embedding:0.6b`. Tidak mengganti manifest/template/model. Budget jawaban **384/768/1024**, rewrite256/verifier192/selector256, temperature0, thinkFalse, timeout model300 detik semuanya tetap. Perubahan `rag_chat.py` dan `embedder.py` hanya import config + assignment URL; path modules juga hanya import + assignment konstanta. Test reverse-transform membuktikan source selain dua perubahan tersebut kembali ke hash sebelum packaging, termasuk seluruh prompt/function.

## 5. Readiness design dan startup validation

Startup/lifespan memvalidasi direktori storage, menginisialisasi limiter/ChatCapacity, lalu menandai initialized. Admin/security config tetap divalidasi saat import dengan mekanisme 17D/17D-1. Tidak ada generation/embedding/model load/network call saat startup. Missing mount atau unwritable directory menghasilkan startup error yang jelas dan aman; service tidak berpura-pura siap.

`GET /health` tetap liveness: 200 `{"status":"ok"}`, tanpa dependency. `GET /ready` terpisah:

1. Pastikan lifespan initialized.
2. Pastikan storage directories ada dan accessible R/W/X.
3. Buka existing Chroma collection dengan helper lama dan pastikan count > 0.
4. GET `/api/tags` (timeout 3 detik, baca maksimal 1 MiB) dan periksa kedua model required terdaftar.

Success: 200 `{"status":"ready"}`. Failure: **503**, `code=SERVICE_NOT_READY`, safe detail `Layanan belum siap. Silakan coba lagi sebentar.`, `request_id`, `X-Request-ID`, `Retry-After: 3`. Log hanya request ID dan tipe exception; tidak path/env/model server dump. Ollama mati tidak mematikan `/health`.

Tidak ada inference/embedding pada readiness. Metadata presence tidak membuktikan VRAM cukup atau generation berikutnya berhasil. Readiness juga belum memvalidasi seluruh PDF/index atau logical fingerprint per probe. SDK Chroma dapat mengubah storage internal ketika dibuka; untuk integrity audit byte-identical digunakan copy, bukan live `/ready`. Timeout 3s berlaku transport metadata, bukan hard deadline seluruh filesystem/Chroma check.

## 6. Concurrency guard / no waiting queue

`MAX_CONCURRENT_CHATS` default **1**, valid integer 1–16. `ChatCapacity` memakai `threading.BoundedSemaphore` dengan acquire nonblocking sesuai sync route existing. Slot diambil sesudah input validation, sebelum membuka database, lalu mencakup seluruh expensive request: rewrite → embedding/retrieval → generation → QC/revision → selector → response construction. `finally` melepas slot pada success, error response, timeout maupun exception tak terduga.

Jika penuh, langsung **503 SERVICE_BUSY**:

```json
{
  "detail": "Layanan sedang sibuk. Silakan coba lagi sebentar.",
  "code": "SERVICE_BUSY",
  "request_id": "<server-generated-id>"
}
```

Header Retry-After 3 detik; tidak melakukan auto retry. **Active limit = 1, application waiting queue = 0** secara default. Tidak ada infinite semaphore wait/job framework. Thread-pool/network scheduling backlog tetap berbeda dari antrean inference; ini tidak mengklaim semua request internet diterima/diproses instan. Nilai >1 bukan rekomendasi tanpa capacity test server.

Per-IP rate limiting tetap sebelum admission; request busy tetap dihitung quota. Limit hanya per proses: **ONE worker** wajib untuk batas agregat yang dimaksud. Upload/replace embedding tidak menggunakan slot chat dan lock mutation belum menjadi transaksi sepanjang chat; lakukan administrasi dokumen saat maintenance agar tidak bersaing resource atau mengganti context saat request berlangsung. Tidak mengubah ingestion demi global queue.

## 7. Trusted proxy design

Tidak menambahkan pembacaan X-Forwarded-For ke aplikasi. Limiter tetap memakai peer scope yang diberikan server ASGI. Exact expectation production:

- Caddy satu edge menerima internet; tidak ada CDN/proxy lain di depan dalam template ini.
- Caddy overwrite X-Forwarded-For dari `remote_host`, Proto dari scheme, Host dari host; tidak mempercayai claim IP arbitrary dari client.
- Uvicorn bind **127.0.0.1:8000**, `--proxy-headers --forwarded-allow-ips=127.0.0.1`; tidak wildcard trust.
- Backend direct port tidak dapat dicapai publik. Jika topology/proxy address berubah, trust chain harus ditinjau dan diuji kembali.

Deployment 17E-C perlu menguji dua IP nyata dan forged forwarding headers; unit test 17D masih memastikan header client arbitrary tidak dibaca langsung untuk melewati limiter. Tidak mengklaim konfigurasi edge sudah teruji pada Caddy aktif.

## 8. Production environment / secret handling

Template lengkap: [deploy/environment.example](deploy/environment.example). Tidak ada credential asli.

**Operator required:** isi ALLOWED_ORIGINS dengan actual HTTPS origin tanpa trailing slash/path. Default development tetap dua localhost origins; production template sengaja kosong agar browser POST gagal closed sampai dikonfigurasi. Admin token required **hanya bila mutation diaktifkan**; kosong berarti upload/replace/delete tetap 403, public read/chat hidup. Tetap `DOCUMENT_ADMIN_TOKEN` dan `X-Admin-Token`, memori tab saja.

Config tambahan: DOCUMENTS_DIR, CHROMA_DIR, OLLAMA_BASE_URL, MAX_CONCURRENT_CHATS. Security defaults existing dicantumkan: chat4000chars/history24input, body128KiB, uploadbody10551296bytes/file10MiB, bodyreceive30s, fixedwindow60s, quota20/5/5/10, keycap4096. Tidak ada OPENAI_API_KEY atau RAG_DEBUG dalam template production. Model/budget/Top K tidak menjadi knob baru.

Environment dibaca sebelum import; restart untuk menerapkan perubahan. `.env` lokal tetap ignored dan tidak berubah; aplikasi tidak otomatis membacanya. systemd memakai protected EnvironmentFile, development dapat memakai --env-file. Jangan menyimpan actual production env di folder deploy/repo atau menempel token ke CLI/log/frontend. Rotasi credential tetap ubah environment dan restart/manual entry ulang di tab.

## 9. Uvicorn production command

Contoh server nanti, environment harus telah diberikan oleh service:

```sh
cd /opt/ruang-dokumen/app
/opt/ruang-dokumen/venv/bin/python -m uvicorn api:app \
  --host 127.0.0.1 --port 8000 --workers 1 \
  --proxy-headers --forwarded-allow-ips=127.0.0.1 \
  --timeout-graceful-shutdown 540
```

Tanpa --reload, tanpa Gunicorn/multi-worker tambahan. Graceful shutdown 540s bukan total request deadline; untuk backup tunggu semua operasi selesai, jangan mengandalkan timeout/paksa kill sebagai consistent checkpoint. Command tidak dijalankan pada tahap ini.

## 10. systemd template

[deploy/ruang-dokumen.service](deploy/ruang-dokumen.service): generic dedicated user/group, WorkingDirectory, EnvironmentFile, explicit one-worker command, network/Ollama ordering, Restart=on-failure, backoff/start limit, TimeoutStopSec600, UMask0077, NoNewPrivileges, PrivateTmp, ProtectSystem/Home dan ReadWritePaths dua data directories. Output journal. Direktori/user harus diprovision operator; jika env path berbeda, ReadWritePaths ikut disesuaikan.

Wants/After tidak membuktikan model siap dan sengaja bukan dependency yang mematikan liveness ketika Ollama down. Tidak menjalankan systemctl atau memasang unit. Template belum diuji systemd Linux; validator tidak tersedia pada mesin Windows audit ini.

## 11. Caddy template

[deploy/Caddyfile.example](deploy/Caddyfile.example): reserved **example.com hanya placeholder**, reverse_proxy127.0.0.1:8000, max_size10551296bytes, sanitized forwarding, dial timeout3s. Tidak cache/replay POST, tidak menambahkan file_server yang melewati registry. Default forwarding meneruskan admin header dan Range; API tetap mengontrol source aktif.

`response_header_timeout 0` disengaja karena app tidak streaming dan dapat menjalankan beberapa model calls300s secara berurutan. **Tidak mengklaim total chat selesai dalam 300s.** Slot tetap terpakai sampai backend benar-benar selesai. Ini trade-off yang didokumentasikan; tidak menambah deadline/prompt/budget baru. FastAPI tetap membatasi body dan file lebih spesifik daripada edge ceiling.

Tidak mengaktifkan raw access log agar token/header/body/URL arbitrary tidak tersimpan. Safe app logging existing menuju journald; log retention dan reviewed redacted status/latency log masih perlu disiapkan operator. Tidak install/start Caddy, meminta domain, menerbitkan certificate, atau mengaktifkan HTTPS nyata. Template mengikuti [Caddy reverse_proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy) dan [request_body](https://caddyserver.com/docs/caddyfile/directives/request_body); `caddy validate` harus dijalankan pada target dengan placeholder diganti.

## 12. Network exposure

Public: Caddy80/443 setelah deployment terotorisasi. Internal: Uvicorn8000 dan Ollama11434 loopback/private. Chroma embedded tanpa public port. Public chat, health/readiness, katalog/PDF dan frontend tetap public. Dokumentasi API bawaan FastAPI masih ada; edge policy dapat ditinjau saat deployment. CORS bukan authentication/firewall. Tidak membuka port/firewall di tahap ini.

## 13. Production directory layout

```text
/opt/ruang-dokumen/app                    code + frontend + deploy templates
/opt/ruang-dokumen/venv                   Python3.11 dependencies
/var/lib/ruang-dokumen/documents          active PDFs, writable, staging same FS
/var/lib/ruang-dokumen/chroma             entire existing embedded index
/etc/ruang-dokumen/environment           protected env/secret
/var/backups/ruang-dokumen               paired snapshots; copy off-host later
Ollama service-owned model store         provision exact two runtime models
Caddy persistent certificate state       managed when installed later
journald                                 safe operational logs/retention
```

Tidak ada directory move/bind mount/reindex lokal. Data paths kini dapat diarahkan langsung lewat env, sehingga layout ini tidak memerlukan code writable atau bind mounts di source. Model store/Caddy package paths disesuaikan dengan Linux install yang nanti dipilih.

## 14. Backup strategy

[deploy/backup.py](deploy/backup.py) adalah script stdlib offline, **tidak dijadwalkan/tidak dijalankan terhadap active corpus**. Operator harus menghentikan app dan semua writer lebih dahulu; flag `--confirm-application-stopped` adalah attestation, bukan bukti otomatis service berhenti. RLock in-process tidak melindungi backup eksternal.

Script membuat satu snapshot baru dengan timestamp/UUID, folder documents+chroma utuh dan manifest SHA256. Hash dibaca streaming; source sebelum/sesudah dan salinan harus cocok. Symlink, output nested/overlap, stale staging, source kosong dan unexpected secret file ditolak. Staging temporary hanya dipublish sebagai snapshot sukses setelah validasi; copy failure/disk full tidak memodifikasi source atau mengaku sukses. Tidak backup .env/token/API keys, tidak hapus snapshot lama. Operator menyiapkan free disk/permissions/retention/off-host copy dan backup model/config secara terpisah. Deteksi perubahan bukan transaksi online dan tidak menggantikan syarat offline.

## 15. Restore strategy

[deploy/RESTORE.md](deploy/RESTORE.md) memuat prosedur: stop app/semua writer → preserve pasangan data sekarang → verifikasi manifest pasangan snapshot di staging → periksa logical ID/text/metadata/vector/PDF → restore **kedua direktori matching** selama maintenance → permission/env → restart → health/ready/citation smoke → buka traffic.

Jangan restore DB tanpa PDF atau sebaliknya, jangan reindex otomatis, jangan hapus current state lebih dahulu. SDK logical validation dilakukan pada copy agar snapshot asli tetap utuh. Replace dua folder bukan satu atomic transaction lintas direktori; jika separuh gagal, jangan start service. Tidak menjalankan restore pada active state tahap ini.

## 16. Frontend changes

Satu branch dalam `securityMessage` mengenali `SERVICE_BUSY` dan memakai teks sibuk yang aman, tanpa mempercayai detail exception backend. Existing catch/finally menghentikan progress dan timer, mengaktifkan kontrol serta menawarkan retry. Retry tetap membawa pertanyaan/history snapshot yang sama tanpa duplicate user message; error tidak masuk history. Normal progress 0/3/10s, sumber/citation, scroll, admin memory dan successful chat behavior tidak diubah. Semua fetch tetap same-origin relative; tidak ada build system atau readiness polling.

## 17. Automated tests

**453 PASS / 0 FAIL**:

| Suite | Hasil | Evidence |
|---|---:|---|
| Python unittest discover | 392 PASS | `diagnostics/packaging_17e_b_regression.log` |
| Node frontend history/documents | 56 PASS | `diagnostics/packaging_17e_b_frontend.log` |
| Historical JSON transport mock | 5 PASS | `diagnostics/packaging_17e_b_transport.log` |

Tambahan **30 Python + 1 frontend** test dibanding baseline422. Tidak ada paid/live AI call. Integration DB menggunakan temp PersistentClient; startup tests memakai mock/temp storage, tidak membuka active DB. Selain tests, integrity diagnostic membuka **copy sementara** KB aktif.

Coverage minimum:

| Area request | Bukti pengujian |
|---|---|
| Development default/custom paths/CWD/portable path | ConfigTests default, relative anchor, import subprocess dan real temp PDF+Chroma |
| Configurable Ollama URL/validation/no secret echo | ConfigTests endpoints pada subprocess, invalid config/capacity/directory cases |
| Startup writable/missing storage | Write probe, tidak membuat DB, PermissionError safe, failed startup not initialized |
| Liveness dan ready success/unavailable/model missing | ReadinessTests HTTP + helper tests, metadata GET-only, no generation/embed, malformed/oversized JSON |
| Capacity max/overflow/finally cleanup | CapacityTests: dua concurrent aktif + request ketiga immediate503, success/DB error/generation error/timeout/unexpected exception release |
| Admin/rate/CORS | Existing test_document_admin_17d1, test_security_17d tetap pass |
| PDF range/lifecycle/temp storage | Existing test_document_files, test_document_upload/lifecycle; partial write/rollback regressions tetap pass |
| Secret safety | Public errors/log tidak mengandung mock secret; full configured-secret scan0match; .env unchanged |
| Busy cleanup/retry/history | New frontend test dengan deterministic3/10s timer, duplicate guard, safe text, controls/history |
| RAG/quality freeze | Existing RAG unit suites + reverse-transform source hashes; historical guard exact authorized packaging delta |
| Backup | Offline confirmation, hash matching/no-source-mutation, no overwrite, secret/staging rejection, simulated disk/copy error, mutation detection |

Initial regression menemukan tujuh historical hash guard failures karena penambahan/perubahan file packaging. Guard diperbarui dengan **manifest delta baru yang eksplisit** `production_packaging_delta_17e_b.json`; seluruh historical dataset/scorer/manifest/result tidak diedit. Tidak menghapus assert/skip test atau mengubah expected quality. Final regression392pass. Satu invalid-config test sempat gagal karena OS melarang NUL masuk environment; test diperbaiki memakai mapping mock tanpa menulis OS environment.

Linux/Caddy/systemd executable validation belum dilakukan: `caddy` dan `systemd-analyze` tidak tersedia. Tidak memasang tool tersebut. Tidak menyebut mock tests sebagai bukti deployment Linux sudah berjalan atau speed/capacity telah diukur.

## 18. Files added/changed

Production files berubah: `api.py` (lifespan, ready, capacity wrapper), `pdf_reader.py`/`vector_store.py` (path constants), `embedder.py`/`rag_chat.py` (URL constant), `frontend/app.js` (busy code). File baru: `runtime_config.py`, `service_readiness.py`, `chat_capacity.py`.

Deployment baru: `deploy/environment.example`, `ruang-dokumen.service`, `Caddyfile.example`, `backup.py`, `README.md`, `RESTORE.md`. Tidak mengubah requirements atau `.gitignore` karena dependency sudah cukup dan .env sudah ignored.

Tests: tambah `test_production_packaging_17e_b.py`; update `test_frontend_history.cjs` untuk busy; `test_api.py`/`test_twohop_expansion.py` hanya provenance guard delta packaging. Diagnostic: `check_packaging_17e_b.py`, preflight/delta/validation JSON dan logs di `diagnostics/`. Report ini ditambahkan. Tidak ada produksi file lain, ingestion logic, prompts, models atau corpus yang berubah.

## 19. RAG/database integrity

Preflight mencatat285file existing termasuk .env; setelah implementasi hanya **9 file lama terotorisasi** berubah (6 production/3 tests). Semua file lama lainnya identik, termasuk protected algorithm/prompt modules, requirements/admin/security/lifecycle, dataset/scorer/evaluation/artifact/backup lama dan .env. Cache/OS metadata tidak termasuk scope hash. Tidak ada Git repo; proof memakai SHA256.

**Kelima file Chroma aktif byte-identical** sebelum/sesudah tests/verification; seluruh10PDF identik. Logical snapshot direkomputasi pada copy sementara dan divalidasi terhadap freshly extracted/chunked PDF copy (tanpa embedding baru):

- 10 PDFs / **40 pages**.
- **80 records / 80 embeddings / 1.024 dimensions / 80 unique IDs**.
- Semua source masing-masing8records; text/metadata sesuai PDF.
- Fingerprint tetap **`0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`**.
- Configured secret matches di source/artifact: **0**.

Receipt: `diagnostics/production_packaging_17e_b_validation.json`. Tidak membuka active Chroma via SDK untuk audit, tidak reindex, tidak restore/backup active corpus, tidak menjalankan benchmark. Adaptive mapping tetap capability product; tidak mengklaim quality improvement dari packaging. Baseline kualitas tidak diukur ulang.

## 20. Remaining blockers before real deployment

- Server/domain/DNS/HTTPS/firewall, actual origin dan admin-secret policy belum disiapkan; tidak meminta/membuat resource pada tahap ini.
- Provision dedicated user/permission/persistent mounts/venvLinux/driver/Ollama dan exact model blobs; validasi pinned dependency compatibility di target.
- Deploy templates belum dieksekusi Linux: systemd/Caddy syntax, sandbox path, correct client-IP chain dan PDF Range perlu diuji nyata.
- Consistent offline copy dataset, trusted off-host backups/retention dan isolated restore drill perlu dilakukan pada deployment terotorisasi.
- Readiness cukup untuk availability dasar, bukan full PDF integrity, inference test, disk capacity/VRAM guarantee atau hard total request deadline.
- One-worker guard hanya membatasi chat per proses. Mutation maintenance window tetap perlu; tidak ada distributed quota/queue, cancellation nyata atau cross-process mutation transaction.
- Journal retention, safe operational metrics/alerts, disk/dependency/TLS monitoring dan restart/reboot acceptance belum dioperasionalkan.
- Public catalog/PDF sengaja tetap public. Confidential corpus bukan target yang aman tanpa read authorization tambahan. Single host bukan HA.

## 21. Exact recommended steps for 17E-C

Urutan untuk **setelah persetujuan deployment berikutnya**, belum dilakukan:

1. Konfirmasi scope demo/public corpus dan operator/server yang diizinkan; pilih actual host dan domain di luar tahap ini.
2. Siapkan Linux/Python3.11/dedicated service user/venv/dependency pins; verifikasi driver/GPU dan native Ollama sesuai model runtime yang dibekukan.
3. Provision exact generation/embedding manifests+blobs; pertahankan model/budget/context/prompt existing. Ollama hanya loopback, validasi GET model availability.
4. Dalam maintenance offline, buat paired snapshot sumber lalu transfer **copy** matching PDF+Chroma ke dua persistent directories server; jangan memindahkan/menghapus local active data atau reindex.
5. Isi protected environment dari template: actual directories/baseURL, maxConcurrent1, actual HTTPS origin; set admin secret hanya jika mutation memang diaktifkan. Cocokkan service ReadWritePaths/ownership/temp paths.
6. Ganti placeholder Caddy dengan actual domain, validasi unit memakai systemd-analyze dan Caddyfile memakai caddy validate. Konfirmasi backend loopback/one-worker/explicit trust dan tidak ada proxy auto retry/cache.
7. Setelah izin networking, siapkan DNS/TLS/firewall untuk edge saja. Pasang supervision/boot ordering dan log retention; start services sesuai runbook, bukan --reload.
8. Uji health vs ready pada dependency sehat/mati/model missing; verifikasi safe errors dan no secrets. Uji trusted proxy spoofing/real peer IP, quota dan capacity overflow, original chat/citation/PDF Range, admin403 serta lifecycle pada isolated training storage.
9. Lakukan paired backup dan restore drill terisolasi, crash/rollback recovery review, restart/reboot serta disk permissions; pastikan restored PDF/index matching sebelum traffic.
10. Lakukan limited host capacity/latency check terotorisasi untuk traffic demo, tanpa mengubah RAG quality configuration. Jangan menaikkan workers/capacity atas dugaan. Buka traffic secara terkontrol hanya setelah acceptance dan rollback path jelas.

**STOP: packaging selesai. Tidak deploy, SSH, create resource, install server software, configure DNS/TLS/firewall, expose port, migrate remote data, atau menjalankan model/benchmark.**
