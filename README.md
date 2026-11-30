
# Ruang Dokumen V1

### Local Retrieval-Augmented Generation Chatbot

![Version](https://img.shields.io/badge/Version-V1-blue)
![Python](https://img.shields.io/badge/Python-3.11-blue)
![FastAPI](https://img.shields.io/badge/Backend-FastAPI-009688)
![ChromaDB](https://img.shields.io/badge/Database-ChromaDB-orange)
![Ollama](https://img.shields.io/badge/AI-Ollama%20%2F%20Qwen-green)
![Testing](https://img.shields.io/badge/Frontend%20Tests-125%20Passed-brightgreen)
![Status](https://img.shields.io/badge/Status-Local%20Prototype-lightgrey)

## Project Overview

Ruang Dokumen adalah aplikasi chatbot berbasis Retrieval-Augmented Generation (RAG) yang membantu pengguna menemukan informasi dari kumpulan dokumen PDF melalui percakapan dalam Bahasa Indonesia.

Sistem mencari konteks dokumen yang relevan, menghasilkan jawaban menggunakan model AI lokal, serta menyertakan citation yang dapat ditelusuri kembali ke sumber PDF asli.

Proyek ini dikembangkan sebagai portofolio pembelajaran dan pengembangan sistem AI, dengan fokus pada analisis kebutuhan, perancangan arsitektur, implementasi RAG, integrasi sistem, pengujian, dan evaluasi kualitas.

![Ruang Dokumen Interface](diagnostics/17f_c_restored_citations_desktop.png)

*Screenshot QA sintetis tahap 17F-C, bukan hasil inference langsung. Lihat [galeri screenshot](SCREENSHOTS.md) untuk informasi lebih lanjut.*

## 1. Background & Problem Statement

Pencarian informasi secara manual pada kumpulan dokumen kebijakan dapat membutuhkan waktu, terutama ketika informasi yang dibutuhkan tersebar pada beberapa dokumen.

Beberapa permasalahan yang menjadi dasar pengembangan:

- Pengguna harus membaca atau mencari informasi pada banyak dokumen.
- Informasi terkait dapat tersebar pada beberapa halaman dan dokumen.
- Jawaban chatbot tanpa referensi sumber sulit diverifikasi.
- Pengelolaan dokumen memerlukan mekanisme pembaruan knowledge base.
- Model AI dapat menghasilkan jawaban yang tidak sesuai dengan sumber.

Ruang Dokumen dirancang untuk membantu mengatasi permasalahan tersebut melalui antarmuka percakapan yang menyediakan jawaban berbasis konteks dokumen dan referensi sumber.

## 2. Project Objectives

- Mempermudah pencarian informasi dalam dokumen PDF.
- Menghasilkan jawaban berdasarkan konteks dokumen.
- Meningkatkan keterlacakan informasi melalui citation.
- Mendukung pengelolaan knowledge base lokal.
- Mengintegrasikan frontend, backend, vector database, dan model AI.
- Mengevaluasi kualitas, perilaku, dan keterbatasan sistem RAG.
- Mendemonstrasikan proses pengembangan sistem secara terstruktur.

## 3. System Analysis & Requirements

Bagian ini merangkum kebutuhan dan kemampuan yang tercermin dalam implementasi Ruang Dokumen V1.

### 3.1 Functional Requirements

| ID | Requirement |
|---|---|
| FR-01 | Pengguna dapat mengajukan pertanyaan dalam Bahasa Indonesia. |
| FR-02 | Sistem dapat mencari konteks dokumen yang relevan. |
| FR-03 | Sistem dapat menghasilkan jawaban berdasarkan konteks dokumen. |
| FR-04 | Sistem dapat menampilkan citation beserta tautan PDF sumber. |
| FR-05 | Sistem dapat memahami pertanyaan lanjutan melalui riwayat pendek. |
| FR-06 | Pengguna dapat membuat, memilih, mengganti nama, dan menghapus percakapan. |
| FR-07 | Pengguna dapat melihat daftar dokumen aktif. |
| FR-08 | Administrator dapat menambah, mengganti, dan menghapus dokumen. |
| FR-09 | Sistem melindungi perubahan dokumen menggunakan admin token. |
| FR-10 | Sistem dapat menampilkan metadata proses RAG melalui mode diagnostics lokal. |

### 3.2 Non-Functional Requirements

| Aspect | Implementation Approach |
|---|---|
| Usability | Antarmuka responsif, progress indicator, dan feedback yang mudah dipahami. |
| Security | Admin token, validasi input, pembatasan upload, dan safe error handling. |
| Reliability | Automated testing, dependency error handling, dan busy protection. |
| Traceability | Citation, request ID, dan metadata proses RAG. |
| Maintainability | Pemisahan komponen backend, frontend, dan pipeline RAG. |
| Privacy | Inference lokal dan penyimpanan riwayat pada browser, dengan batasan yang dijelaskan dalam dokumentasi. |
| Performance | Adaptive generation budget dan pembatasan concurrent chat. |

Kebutuhan tersebut merupakan rangkuman retrospektif implementasi, bukan dokumen SRS formal yang terpisah.

## 4. Project Scope

Ruang Dokumen V1 merupakan prototipe fungsional untuk demonstrasi lokal.

Aplikasi bukan layanan production, sistem multi-user, maupun sistem kebijakan perusahaan sungguhan.

### Knowledge Base

Corpus awal menggunakan dokumen simulasi kebijakan perusahaan fiktif.

| Component | Quantity |
|---|---:|
| PDF Documents | 10 |
| Text Pages | 40 |
| Chunk / Vector Records | 80 |
| Embedding Dimensions | 1024 |

Topik dokumen mencakup cuti, kehadiran, reimbursement, keamanan akses, pengembangan karyawan, pengadaan, kompensasi, remote work, dan administrasi karyawan.

Jumlah tersebut merupakan kondisi corpus benchmark asli.

## 5. Key Features

### Document-Based Question Answering

Pengguna dapat mengajukan pertanyaan terhadap kumpulan dokumen PDF dan menerima jawaban berbasis konteks dokumen.

### Source Citation

Jawaban dapat menyertakan:

- Nama dokumen.
- Nomor halaman.
- Nomor chunk.
- Kutipan sumber.
- Tautan untuk membuka PDF asli.

Jawaban not-found dapat dikembalikan tanpa citation.

### Conversational Context

Sistem mendukung pertanyaan lanjutan melalui riwayat percakapan pendek dan conditional query rewriting.

Riwayat percakapan membantu memperjelas pertanyaan, bukan menjadi sumber fakta dokumen.

### Document Management

Administrator dapat melakukan:

- Upload PDF baru.
- Replace dokumen dengan nama yang sama.
- Delete dokumen.
- Pembaruan index untuk dokumen terkait.

Operasi perubahan dokumen membutuhkan shared admin token.

### Conversation Management

Pengguna dapat membuat, memilih, mengganti nama, menghapus, dan memulihkan percakapan setelah reload.

Riwayat disimpan secara lokal pada browser.

### RAG Explainability

Mode diagnostics lokal menampilkan metadata seperti routing, retrieval, context, generation, verifier, evidence selection, dan timing.

Panel ini tidak menampilkan chain-of-thought, prompt lengkap, atau full context model.

### Error Handling

Sistem menyediakan progress indicator, retry, safe error messages, validasi input, dan perlindungan terhadap request bersamaan.

## 6. System Architecture

```mermaid
flowchart TD
    U[User] --> F[Browser Frontend]
    F --> A[FastAPI Backend]
    A --> Q[Query Rewrite - Optional]
    Q --> R[Query Router]
    R -->|Overview| O[Document Catalog]
    R -->|Single or Multi Topic| E[Query Embedding]
    E --> V[(ChromaDB)]
    V --> T[Top 3 Retrieval per Subquery]
    T --> C[Deduplication and Context Expansion]
    C --> G[Qwen Generation via Ollama]
    G --> W[Conditional Verification and Revision]
    W --> S[Evidence Selection]
    S --> X[Answer and Citation]
    O --> X
    X --> F
    F --> P[Original PDF Source]
```

### 6.1 Architecture Components

| Component | Responsibility |
|---|---|
| Frontend | Antarmuka percakapan, citation, document management, dan history. |
| FastAPI | HTTP API, request validation, dan orkestrasi layanan. |
| RAG Pipeline | Query processing, retrieval, generation, verification, dan evidence selection. |
| Ollama | Menjalankan model embedding dan generation secara lokal. |
| ChromaDB | Menyimpan dan mencari vector embedding dokumen. |
| PDF Storage | Menyimpan dokumen sumber yang dapat dibuka kembali. |

### 6.2 RAG Pipeline

1. **Query Rewrite**  
   Memperjelas pertanyaan lanjutan yang ambigu berdasarkan riwayat pendek.

2. **Query Routing**  
   Mengidentifikasi single-topic, multi-topic, atau overview.

3. **Query Embedding**  
   Mengubah pertanyaan menjadi vector menggunakan model embedding Qwen.

4. **Semantic Retrieval**  
   Mengambil Top 3 chunk per sub-query berdasarkan kedekatan embedding.

5. **Context Expansion**  
   Melakukan deduplikasi dan menambahkan chunk tetangga ±2 pada halaman yang sama.

6. **Answer Generation**  
   Menghasilkan draft jawaban berdasarkan konteks menggunakan Qwen lokal.

7. **Conditional Verification**  
   Memeriksa kasus yang memerlukan quality control. Maksimal satu revision dapat dilakukan.

8. **Evidence Selection**  
   Memilih evidence yang mendukung jawaban final, dengan validasi dan fallback.

9. **Answer & Citation**  
   Mengembalikan jawaban dan referensi dokumen kepada pengguna.

Untuk pertanyaan overview, sistem dapat menggunakan katalog dokumen tanpa menjalankan generation jawaban biasa.

### 6.3 Generation Budget

| Complexity | Configured Budget |
|---|---:|
| Simple | 384 |
| Medium | 768 |
| Complex | 1024 |

Budget query rewrite, verifier, dan evidence selector masing-masing adalah 256, 192, dan 256 token.

Configured budget merupakan batas maksimum yang dikonfigurasi, bukan jumlah token yang selalu digunakan.

## 7. Technology Stack

| Layer | Technology |
|---|---|
| Programming Language | Python 3.11 |
| Backend Framework | FastAPI |
| ASGI Server | Uvicorn |
| Request Validation | Pydantic |
| Frontend | HTML, CSS, Vanilla JavaScript |
| AI Runtime | Ollama |
| Generation Model | qwen3:4b-instruct |
| Embedding Model | qwen3-embedding:0.6b |
| Vector Database | ChromaDB |
| PDF Processing | pypdf |
| Configuration | python-dotenv |
| File Upload | python-multipart |
| Backend Testing | unittest, unittest.mock, FastAPI TestClient |
| Frontend Testing | Node.js node:test |

OpenAI SDK tersedia untuk eksperimen historis. API key OpenAI tidak diperlukan untuk runtime lokal default.

Versi dependency tersedia di [requirements.txt](requirements.txt).

## 8. Software Testing & Evaluation

### 8.1 Software Testing

Hasil regression testing historis pada tahap 17F-D:

| Test Category | Passed |
|---|---:|
| Python Testing | 424 |
| Frontend Testing | 125 |
| Transport Testing | 5 |
| Total | 554 |

Hasil historis: **554 PASS, 0 FAIL**.

Lihat [historical validation receipt](diagnostics/explainability_17f_d_validation.json).

### Public Edition Validation

| Test | Passed | Failed | Status |
|---|---:|---:|---|
| Original V1 Regression | 554 | 0 | Historical |
| Public Edition Frontend | 125 | 0 | Verified |
| Public Edition Backend Smoke | 8 | 0 | Verified |
| JavaScript Syntax Check | 4 | 0 | Verified |
| Full Public Edition Regression | - | - | Not verified |

Pengujian frontend Public Edition dilakukan setelah sanitasi artefak menggunakan Node.js built-in test runner.

Pengujian mencakup document management, conversation history, citation, error handling, admin token isolation, conversation storage, dan RAG explainability.

Software testing tidak sama dengan pengujian akurasi jawaban AI.

### 8.2 Historical RAG Evaluation

Evaluasi historis dilakukan menggunakan dataset Corpus V2 yang terdiri dari 55 kasus.

| Configuration | Passed | Score |
|---|---:|---:|
| [16B Baseline](evaluation_v2_result_16b.json) | 29/55 | 52.73% |
| [16C Smart Chunking](evaluation_v2_result_16c.json) | 33/55 | 60.00% |
| [16D Luna Generator Only](evaluation_v2_result_16d_luna.json) | 39/55 | 70.91% |
| [16E Full Luna](evaluation_v2_result_16e_full_luna.json) | 38/55 | 69.09% |
| [16F-B Qwen Expansion ±2](evaluation_v2_result_16f_b_twohop.json) | 35/55 | 63.64% |
| [17C-1 Qwen Adaptive Budget](evaluation_v2_result_17c1_adaptive_budget.json) | 34/55 | 61.82% |

### 8.3 Evaluation Findings

- Smart chunking meningkatkan hasil dibandingkan baseline historis.
- Eksperimen Luna generator-only menghasilkan skor historis tertinggi.
- Qwen dengan context expansion ±2 menghasilkan 35/55 kasus lulus.
- Konfigurasi Qwen adaptive budget menghasilkan 34/55 kasus lulus.
- Adaptive budget dipertahankan sebagai kemampuan produk, bukan sebagai peningkatan kualitas jawaban yang terbukti.
- Runtime default Ruang Dokumen V1 menggunakan Qwen lokal, bukan Luna.

Skor historis konfigurasi runtime saat ini adalah **34/55 (61.82%)**.

Angka tersebut berasal dari artefak evaluasi tersimpan, bukan benchmark baru pada Public Edition.

Evaluator berbasis rubric memiliki keterbatasan. Hasil tersebut tidak dapat digeneralisasikan menjadi akurasi terhadap seluruh kemungkinan pertanyaan.

## 9. Repository Structure

```text
Ruang_Dokumen/
|
|-- frontend/
|-- documents/
|-- diagnostics/
|-- deploy/
|-- screenshots_demo_2026-11-30/
|
|-- api.py
|-- rag_chat.py
|-- query_rewriter.py
|-- query_router.py
|-- retriever.py
|-- context_expansion.py
|-- generation_context.py
|-- answer_verifier.py
|-- evidence_selector.py
|-- pdf_reader.py
|-- chunker.py
|-- embedder.py
|-- vector_store.py
|-- document_ingestion.py
|-- document_files.py
|-- document_admin.py
|-- runtime_config.py
|-- security.py
|-- backend_diagnostics.py
|
|-- test_*.py
|-- test_*.cjs
|-- evaluation_*.json
|-- requirements.txt
|-- .env.example
|-- .gitignore
|-- run_local_demo.ps1
|-- README.md
|-- DEMO_GUIDE.md
|-- PORTFOLIO_NOTES.md
|-- SCREENSHOTS.md
```

Struktur di atas merupakan ringkasan komponen utama, bukan daftar seluruh file repository.

Database ChromaDB, environment lokal, dan backup tidak disertakan dalam Public Edition.

## 10. Installation & Configuration

### 10.1 Prerequisites

- Python 3.11.
- Ollama.
- Model embedding dan generation yang sesuai.
- Snapshot index ChromaDB yang sesuai dengan corpus.
- Node.js, jika ingin menjalankan frontend testing.

Panduan berikut menggunakan Windows dan PowerShell.

### 10.2 Python Environment

Jalankan dari root repository:

```powershell
py -3.11 -m venv .venv

.\.venv\Scripts\python.exe -m pip install -r requirements.txt

if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
}
```

Tinjau konfigurasi `.env` menggunakan editor lokal.

Jangan menimpa konfigurasi yang sudah ada dan jangan mengunggah kredensial asli ke repository.

Shell environment memiliki prioritas terhadap konfigurasi `.env`.

### 10.3 Ollama Setup

Unduh Ollama melalui:

https://ollama.com/download

Periksa model lokal:

```powershell
ollama list
```

Jika embedding model belum tersedia:

```powershell
ollama pull qwen3-embedding:0.6b
```

Generation model yang digunakan proyek asli adalah:

```text
qwen3:4b-instruct
```

Tag generation tersebut harus tersedia sesuai konfigurasi proyek asli.

Ketersediaan artefak model exact pada registry publik belum diverifikasi. Gunakan artefak model yang sama apabila tersedia.

Jangan menganggap `qwen3:4b` atau alias model lain identik dengan konfigurasi benchmark asli.

Distribusi model generation exact belum dibundel dalam repository.

Jika daemon Ollama belum berjalan, buka aplikasi Ollama atau jalankan `ollama serve` pada terminal terpisah apabila tidak ada daemon yang sudah aktif.

### 10.4 Corpus & Vector Database

Folder `documents/` berisi corpus PDF latihan.

Index ChromaDB menggunakan:

```text
Directory  : chroma_data/
Collection : dokumen_latihan
```

Index persistent tersebut tidak disertakan dalam Public Edition.

Oleh karena itu, clone source code saja belum menghasilkan knowledge base yang siap digunakan untuk chat.

Untuk mereproduksi demo asli, diperlukan pasangan snapshot PDF dan ChromaDB yang sesuai.

Lihat [Restore Procedure](deploy/RESTORE.md).

Jangan menjalankan ingestion atau reindex seluruh corpus sebagai langkah startup otomatis.

### 10.5 Environment Configuration

Gunakan [.env.example](.env.example) sebagai template.

| Variable | Default / Example |
|---|---|
| DOCUMENT_ADMIN_TOKEN | Empty |
| ENABLE_DIAGNOSTICS | false |
| ALLOWED_ORIGINS | http://localhost:8000,http://127.0.0.1:8000 |
| OLLAMA_BASE_URL | http://localhost:11434 |
| DOCUMENTS_DIR | documents |
| CHROMA_DIR | chroma_data |
| MAX_CONCURRENT_CHATS | 1 |

Catatan:

- Isi admin token dengan secret milik sendiri apabila membutuhkan operasi perubahan dokumen.
- Diagnostics dinonaktifkan secara default.
- Helper lokal hanya menerima Ollama host loopback.
- Gunakan satu worker untuk konfigurasi demo ini.
- Restart aplikasi setelah perubahan konfigurasi.
- API key cloud tidak diperlukan untuk runtime lokal default.

## 11. Running the Application

Setelah seluruh prerequisite tersedia:

```powershell
.\run_local_demo.ps1
```

Untuk mengaktifkan mode diagnostics lokal:

```powershell
.\run_local_demo.ps1 -Diagnostics
```

Untuk pemeriksaan offline tanpa server dan inference:

```powershell
.\run_local_demo.ps1 -CheckOnly -OfflineCheck
```

Helper tidak menginstal dependency, mengunduh model, menjalankan reindex, atau menyalakan Ollama secara otomatis.

Preflight normal dapat membaca metadata model melalui Ollama `/api/tags`. Pemeriksaan tersebut bukan jaminan kesiapan inference.

Jika kebijakan PowerShell tidak mengizinkan script, gunakan perintah berikut tanpa mengubah system execution policy:

```powershell
$env:ENABLE_DIAGNOSTICS = "false"

.\.venv\Scripts\python.exe -m uvicorn api:app --env-file .env --host 127.0.0.1 --port 8000 --workers 1 --no-proxy-headers
```

Buka aplikasi pada:

http://127.0.0.1:8000

Gunakan Ctrl+C untuk menghentikan FastAPI.

Ollama dikelola secara terpisah.

## 12. Using the Application

### 12.1 Chat

1. Masukkan pertanyaan.
2. Tekan Enter atau tombol Kirim.
3. Tunggu hingga pipeline RAG selesai.
4. Baca jawaban dan citation.
5. Klik Buka sumber untuk memeriksa PDF asli.
6. Ajukan pertanyaan lanjutan apabila diperlukan.

Jawaban dikirim secara utuh setelah pipeline selesai, tanpa token streaming.

### 12.2 Conversation History

Riwayat disimpan dalam localStorage browser.

Batas penyimpanan:

- Maksimal 20 percakapan.
- Maksimal 40 pesan per percakapan.
- Tiga turn lengkap terakhir dapat dikirim ke backend.
- Terdapat batas ukuran penyimpanan keseluruhan.

Menghapus browser storage atau mengganti origin maupun profil browser dapat menghilangkan riwayat.

Tidak terdapat account atau cloud sync.

### 12.3 Document Administration

Masukkan admin token melalui panel Akses admin dokumen.

Administrator dapat melakukan upload, replace, dan delete.

Batas upload PDF adalah 10 MiB.

Duplicate filename ditolak pada upload. Replace mempertahankan nama dan URL dokumen. Delete menyebabkan tautan dokumen lama tidak lagi tersedia.

Operasi administrasi mengubah knowledge base.

Gunakan corpus disposable untuk demonstrasi perubahan dokumen dan jangan mengubah corpus benchmark jika ingin mempertahankan reproducibility.

### 12.4 RAG Diagnostics

Aktifkan mode diagnostics, ajukan pertanyaan, kemudian buka panel Lihat proses RAG.

Metadata yang tersedia dapat mencakup:

- Query routing.
- Query rewriting.
- Retrieval dan context count.
- Configured generation budget.
- Actual output tokens.
- Verification dan revision status.
- Evidence selection.
- Timing.

Diagnostics hanya menyimpan metadata request terakhir secara global per proses.

Frontend memeriksa kecocokan X-Request-ID agar trace tidak dikaitkan dengan jawaban yang salah.

Setelah reload, citation dapat dipulihkan tetapi asosiasi trace tidak dipersist.

## 13. API Documentation

| Method | Endpoint | Description |
|---|---|---|
| GET | `/` | Application interface |
| GET | `/static/...` | Frontend static assets |
| GET | `/health` | Liveness check |
| GET | `/ready` | Dependency readiness |
| POST | `/chat` | Process user question |
| GET | `/documents` | List active documents |
| GET | `/documents/file/{filename}` | Open PDF source |
| POST | `/documents/upload` | Upload PDF |
| PUT | `/documents/{filename}` | Replace PDF |
| DELETE | `/documents/{filename}` | Delete PDF |
| GET | `/diagnostics/runtime` | Runtime metadata |
| GET | `/diagnostics/last-chat` | Latest RAG trace |

### Example Chat Request

```json
{
  "question": "Berapa hak cuti tahunan karyawan?",
  "history": []
}
```

Response utama memiliki field `answer` dan `sources`.

Endpoint upload, replace, dan delete membutuhkan admin header.

Endpoint diagnostics bersifat opt-in dan loopback-only.

Readiness memeriksa dependency dan metadata yang relevan, bukan melakukan inference.

## 14. Running Automated Tests

### Frontend Tests

```powershell
node --test test_frontend_documents.cjs test_frontend_history.cjs
```

Hasil validasi Public Edition: 125 PASS, 0 FAIL.

Pengujian menggunakan simulasi dan tidak membutuhkan inference model AI.

### Historical Regression Commands

Perintah berikut digunakan pada workspace pengembangan asli yang memiliki prerequisite dan artefak historis yang sesuai:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v

.\.venv\Scripts\python.exe diagnostics/test_json_transport_candidate.py

.\.venv\Scripts\python.exe diagnostics/smoke_portfolio_17f_e.py
```

Full regression Public Edition belum diverifikasi.

Pemeriksaan yang bergantung pada fingerprint artefak historis dapat gagal karena sanitasi publikasi. Beberapa pemeriksaan juga memerlukan prerequisite lokal yang tidak disertakan.

Jangan menjalankan skrip `evaluate_*.py` atau ingestion sebagai smoke test.

## 15. Security & Privacy

Mekanisme perlindungan yang diimplementasikan mencakup:

- Shared admin token untuk perubahan dokumen.
- Token disimpan sementara dalam memori tab.
- Token tidak dimasukkan ke conversation history.
- Validasi input dan filename.
- Pembatasan ukuran file upload.
- Safe error messages.
- Pembatasan concurrent chat.
- Diagnostics lokal yang dinonaktifkan secara default.
- Pemisahan konfigurasi dan kredensial lokal dari source code.

Shared admin token bukan sistem autentikasi multi-user.

Endpoint read, chat, dan PDF tidak menyediakan data access control multi-tenant.

Inference lokal juga bukan jaminan bahwa seluruh dependency dan ekosistem bersifat sepenuhnya offline atau private.

Jangan menggunakan dokumen rahasia untuk demonstrasi publik.

## 16. About This Public Edition

Repository ini merupakan salinan publikasi dari Ruang Dokumen V1 yang dikembangkan secara lokal.

### Publication Adjustments

- File `.env` lokal tidak disertakan.
- Database ChromaDB dan backup lokal tidak disertakan.
- Dependency cache, raw log tertentu, dan temporary build dikecualikan.
- Alamat direktori pribadi pada 22 artefak JSON telah disamarkan.
- Fingerprint historis dipertahankan sebagai catatan kondisi proyek asli.

Sanitasi menyebabkan perubahan SHA-256 pada artefak terkait.

Oleh karena itu, fingerprint historis tidak selalu merepresentasikan fingerprint file Public Edition.

Pemeriksaan integritas yang mengharapkan artefak asli dapat gagal pada salinan publikasi.

Hasil evaluasi historis tidak dianggap sebagai hasil benchmark baru.

Proyek asli dan artefak historis lengkap dipertahankan secara terpisah.

## 17. Limitations

- Sistem merupakan prototipe lokal, bukan production-ready service.
- Satu chat aktif secara default.
- Latency bergantung pada hardware dan model lokal.
- Retrieval dan generation masih dapat menghasilkan jawaban yang salah atau tidak lengkap.
- Verifier tidak menjamin jawaban selalu benar.
- Tidak tersedia OCR untuk PDF scan.
- Tidak tersedia token streaming.
- Tidak tersedia autentikasi multi-user.
- Tidak tersedia account atau cloud synchronization.
- Diagnostics hanya mencakup request terakhir.
- Model exact dan index ChromaDB belum dibundel.
- Full regression Public Edition belum diverifikasi.
- Tidak ada benchmark kualitas AI baru pada tahap publikasi.

Pengguna tetap perlu memeriksa jawaban melalui dokumen sumber.

## 18. Future Development

Potensi pengembangan berikut belum diimplementasikan:

- Improved retrieval dan reranking.
- Model generation yang lebih kuat.
- Improved evaluation methodology.
- OCR untuk scanned documents.
- Token streaming.
- Persistent diagnostics dan tracing.
- Multi-user authentication.
- Role-based access control.
- Deployment dan scalability.

## 19. Supporting Documentation

| Documentation | Description |
|---|---|
| [Demo Guide](DEMO_GUIDE.md) | Panduan demonstrasi aplikasi. |
| [Portfolio Notes](PORTFOLIO_NOTES.md) | Catatan teknis untuk pembahasan portofolio dan interview. |
| [Screenshots](SCREENSHOTS.md) | Galeri dan keterangan screenshot. |
| [RAG Explainability](RAG_EXPLAINABILITY_17F_D.md) | Dokumentasi panel explainability. |
| [Restore Procedure](deploy/RESTORE.md) | Prosedur pemulihan pasangan corpus dan index. |
| [Requirements](requirements.txt) | Daftar dependency Python. |
| [Environment Template](.env.example) | Contoh konfigurasi environment lokal. |

---

**Ruang Dokumen V1**

A local RAG chatbot prototype for document-based question answering, system analysis, software engineering, and AI evaluation.

Developed as a learning and professional portfolio project.