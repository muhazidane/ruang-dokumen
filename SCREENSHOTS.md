# Galeri portfolio — bukti UI existing

Semua gambar terpilih berasal dari **browser QA fixture lokal**, bukan inference atau pengukuran performa model. Gambar tidak diedit/disalin pada 17F-E. Screenshot 17F-B/17F-C adalah snapshot iterasi tersebut; toolbar explainability baru ada pada 17F-D. Jangan memakai screenshot sebagai bukti ingestion atau quality benchmark.

| Kegunaan | Gambar | Label yang harus menyertai |
|---|---|---|
| Main chat dan navigation percakapan | [17F-C empty desktop](diagnostics/17f_c_empty_desktop.png) | UI 17F-C, fixture katalog; belum ada tombol explainability. |
| Jawaban + citation | [17F-B answer/citation](diagnostics/17f_b_answer_citation_desktop.png) | Jawaban dan excerpt sintetis untuk QA rendering; UI iterasi 17F-B. |
| Conversation management / follow-up | [17F-C restored citations](diagnostics/17f_c_restored_citations_desktop.png) | Percakapan hasil fixture yang direstore; bukan hasil inference baru. |
| Document management | [17F-B document management](diagnostics/17f_b_document_management_desktop.png) | Admin field kosong dan file fixture dipilih; **belum membuktikan upload/indexing berhasil**. |
| RAG explainability | [17F-D process desktop](diagnostics/17f_d_process_desktop.png) | Metadata/timing/token fixture/demo, bukan measured runtime. |
| Budget vs actual | [17F-D generation](diagnostics/17f_d_generation_desktop.png) | Angka sintetis, menunjukkan perbedaan budget dan output aktual yang dilaporkan fixture. |
| Responsif/mobile | [17F-D process mobile](diagnostics/17f_d_process_mobile.png) | Viewport 375×812 DPR1, fixture/demo. |

![Main chat — fixture UI 17F-C](diagnostics/17f_c_empty_desktop.png)

*Main chat 17F-C, katalog fixture, bukan tangkapan runtime terbaru.*

![RAG process — metadata fixture 17F-D](diagnostics/17f_d_process_desktop.png)

*Panel 17F-D. Seluruh angka diagnostics pada gambar adalah fixture, bukan hasil model/latency mesin.*

Gambar percakapan/citation/admin di atas telah ditinjau untuk pemilihan portfolio; tidak ada credential nyata yang tampak. Metadata PNG/dimensi/hash diperiksa di receipt 17F-E. Pemindaian nilai secret pada file teks/binary melengkapi peninjauan, bukan OCR atau jaminan semua screenshot historis telah diperiksa manual.

Untuk bukti QA lebih lengkap: [17F-B](FRONTEND_PORTFOLIO_POLISH_17F_B.md), [17F-C](CONVERSATION_EXPERIENCE_17F_C.md), [17F-D](RAG_EXPLAINABILITY_17F_D.md). Tidak ada live screenshot baru pada tahap packaging.
