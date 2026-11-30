"""Render the manually reviewed diagnostic, without changing runtime or scores."""
import json
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import corpus_migration as migration
from retriever import buka_collection

NOTES = {
"PR05": (
"Handover 5 hari kerja dan batas normal pengembalian aset hari kerja terakhir ada pada 10:2:3 dan tabel 10:3:1. Keduanya tidak masuk primary maupun expansion. Seed dokumen10 berada di halaman1/4; expansion tidak menyeberang halaman. Untuk security,03:2:1 hanya menambah03:2:2, bukan03:2:3. Aturan pencabutan akses tetap tersedia melalui10:1:1/10:4:2, jadi bukan seluruh prosedur hilang.",
"Selector mentah memilih10:1:1. Coverage deterministik sesudah selector menambahkan03:3:1 demi grup security; sumber tambahan tidak melengkapi handover/aset. Excerpt10:1:1 mendukung akses hari terakhir, tetapi tidak ada window yang dapat memulihkan handover/aset yang tidak pernah masuk context.",
"Verifier meminta detail yang tidak tersedia dan mengeluarkan missing_point180karakter; validator menolaknya dan mempertahankan draft. Kegagalan handover nyata. Raw off_assets=true pada context/jawaban adalah false positive: aset dan hari terakhir muncul dalam klaim berbeda; tidak ada hubungan tenggat pengembalian normal. Penolakan citation tambahan juga dipengaruhi all-gold rule."),
"MT02": (
"Chunk operasional09:2:2 tidak masuk, tetapi tabel09:3:1 pada primary sudah memuat Registrasi IT + MFA + VPN. Insiden1jam tersedia pada03:1:1. Semua fakta gold ada pada final context, disebut jawaban, dan didukung excerpt. Jangan menganggap absennya satu chunk kanonis sebagai hilangnya fakta bila ringkasannya cukup.",
"Selector memilih09:3:1,03:1:1,03:2:1,03:3:1. Sumber03:2:1 mendukung klaim password/akun yang benar-benar disebut jawaban; scorer menolaknya karena bukan gold BYOD/insiden kasus ini. Tidak ada salah ID atau kutipan palsu.",
"Root utama evaluator_limitation. Window09:3:1 memang memotong qualifier permanen/lokal pada klaim tambahan penyimpanan data, tetapi ketiga gold facts sudah utuh di excerpt. Ini catatan traceability tambahan, bukan root rawfailure. Jawaban >5hari untuk luar kota juga tidak mengeja satuan kerja sebagaimana versi operasional; tidak mengubah skor resmi."),
"MT03": (
"Semua fakta utama sudah primary:08:1:1 untuk card5hari,02:1:1 untuk reimbursement30hari,02:2:1 untuk bukti asli/digital. Context dan final answer lengkap. Tidak ada alasan menambah TopK untuk fakta-fakta ini.",
"Selector memilih chunk bukti02:2:1 yang tepat. Namun excerpt341karakter mengambil bagian akhir tentang biaya pribadi, tanpa struk dan klaim terlambat; kalimat bukti asli/digital di awal hilang. Angka250.000/30hari pada detail tambahan memberi banyak kecocokan pada heuristic window. Ini kegagalan memilih bagian teks, bukan salah memilih chunk bukti.",
"Selain gap excerpt yang nyata, citation08:2:1 mendukung klaim pemegang kartu tetapi bukan gold tenggat/bukti. Perbaikan window02:2:1 saja belum membuat citation tambahan ini lolos all-gold rule. Kalimat bukti sendiri dapat muat utuh dalam350karakter."),
"CP02": (
"Definisi reimbursement02:1:1 dan corporate card08:1:1 berada di rank1 masing-masing subquery, ada utuh pada final context, dan dibedakan benar oleh jawaban. Fakta bukan hilang karena chunking atau batas halaman.",
"Kedua chunk definisi dipilih selector, tetapi window menonjolkan detail tenggat30hari/5hari dalam jawaban. Excerpt02:1:1 melewatkan definisi;08:1:1 dimulai pada frasa tertentu untuk biaya bisnis, memotong kartu pembayaran perusahaan. Masing-masing kalimat definisi pendek dan dapat muat dalam350karakter.",
"Tiga sumber tambahan02:2:1,08:2:1,08:2:2 mendukung aturan lain tetapi bukan definisi gold. Jadi window merupakan gap bukti nyata, sementara penolakan seluruh citation tambahan merupakan evaluator_limitation terpisah. Window saja tidak menjamin rawPASS."),
"XD01": (
"Aturan jangan menghapus email/bukti phishing ada di03:2:3 dan contoh03:4:1. Subquery keamanan yang generik mendapat03:1:1,03:2:1,03:3:1; kata phishing dari pertanyaan asli tidak dipertahankan dalam subquery topik. Kedua chunk preservasi bukti tidak muncul pada rawTop3 atau merged primary.",
"Expansion menambah03:2:2, tetapi tidak rekursif sehingga tidak mencapai03:2:3. Sebaliknya09:2:2 berhasil ditambahkan dari09:2:1 dan dipilih untuk BYOD. Bukti phishing hilang sebelum generation, bukan dipotong window; selector tidak punya candidate yang bisa dipilih untuk fakta itu.",
"Verifier melakukan satu revisi tentang tindakan segera dan cakupan MFA/VPN, tetapi tidak dapat mengambil fakta di luar context. Tidak diklasifikasikan verifier sebagai akar gap preservasi bukti. Raw answer_facts failure valid; penolakan citation WFH/password yang mendukung klaim tambahan merupakan keterbatasan all-gold rule."),
"XD03": (
"Larangan klaim ganda tersedia melalui expansion pada02:2:3 dan08:4:1. Card5hari sudah tersedia pada08:1:1 dan08:2:2. Jawaban memuat rekonsiliasi dan larangan reimbursement ulang. Absennya versi08:2:3 tidak berarti fakta hilang: versi02 dan contoh08 sudah ada.02:4:2 muncul di rawTop3 subquery reimbursement tetapi dibuang saat merge dibatasi8primary, sehingga02:4:1 bukan bagian expanded context kasus ini.",
"Selector mentah memilih02:2:3 dan08:2:2. Fullchunk02:2:3 mendukung larangan ganda, tetapi excerpt344karakter berhenti sebelum bagian Corporate Card di akhir. Coverage sesudah selector juga menambahkan02:1:1 untuk grup reimbursement; sumber ini tidak membuktikan larangan ganda yang dijawab.",
"allowed_sources untuk card_no_double mencakup dokumen02 DAN08, sehingga ini BUKAN source restriction hanya08. Koreksi atas diagnosis yang terlalu menyederhanakan itu penting. Root: excerpt_window, evidence_selection pada penambahan coverage yang lemah, serta all-gold rule untuk citation hotel/ekstra. Jangan menjalankan retrieval ulang untuk menutup fakta yang sebenarnya sudah ada."),
"XD04": (
"Gold kanonis gift_tender di05:2:3 tidak terambil: seed05:2:1 hanya menambah05:2:2. Tetapi06:4:1 ditambahkan dari06:4:2 dan secara eksplisit menyebut hadiah peserta tender ditolak/dilaporkan tanpa melihat nilai. Jadi fakta tender ada di final context, jawaban, dan excerpt06:4:1.",
"Evaluator memberi context_fact_hits=false karena allowed_sources gift_tender hanya dokumen05. Ini source restriction, bukan semantic missing_context. Jangan menyebut jawaban tender sebagai hallucination. Definisi pengadaan06:1:1 juga ada di primary; jawaban memakai subset prosedur approval/pemilihan/PO/invoice, bukan definisi utuh kebutuhan sampai perolehan barang/jasa. Raw regex procurement_definition tetaptrue; kesepadanan golddefinisi dengan pertanyaan prosedur perlu dicatat, bukan diasumsikan.",
"Selector memilih06:2:3 untuk prosedurPO/invoice,06:4:1 untuk tender,05:1:1 untuk pelaporan konflik. Excerpt06:4:1 sudah utuh untuk klaim tender. Excerpt05:1:1 hanya header/scope dan melewatkan prinsip pelaporan di akhir; gap traceability klaim tambahan ini bukan bukti gift_tender hilang. Root dominan evaluator_limitation; tidak menambahkan label missing_context hanya karena versi05 absen."),
"EX02": (
"Pengecualian klaim terlambat dengan persetujuan tertulis Head of Division ada di02:2:1 dan tabel02:3:1. Query asli sudah menyebut lewat30hari, tetapi Top3 mendapat02:4:2,04:3:2,02:1:1. Source04 tentang pelatihan bukan bagian pengecualian reimbursement yang diperlukan.",
"Expansion hanya mengambil02:4:1 dan04:3:1; tidak menyeberang ke halaman2/3 dokumen02. Final context memuat aturan30hari tetapi tidak pengecualiannya. Jawaban menyatakan pengecualian tidak tersedia. Selector tepat mendukung aturan yang sempat dijawab; window tidak dapat menciptakan fakta yang absen.",
"Failure exception nyata. Verifier memang skipped oleh trigger lama, bukan API failure. Kalimat dokumen tidak menyebut terlalu luas jika dimaknai seluruhPDF: yang tidak memuat pengecualian hanyalah final context, sedangkan corpus/index memilikinya. Prioritas perbaikan adalah akses context operasional, bukan excerpt."),
"EX03": (
"04:3:1 masuk melalui expansion dari04:3:2. Kalimat Program wajib perusahaan dapat dikecualikan oleh HR berada utuh di final generation context. Generator menjawab pengecualian10hari dan pencatatan biaya/kehadiran tetapi menghilangkan HR sebagai otoritas pengecualian.",
"Verifier memberi pass dan tidak memperbaiki approver yang hilang. Selector memilih04:3:2 yang mendukung waiver yang disebut jawaban, tetapi fullchunk itu sendiri tidak menyebutHR. Jadi ini bukan window yang memotongHR dan bukan retrieval yang gagal.",
"KondisiHR substantif dan tersedia; kegagalan completeness valid. Selector tidak bertanggung jawab mengutip fakta yang belum diklaim jawaban. Root generation + verifier; context/TopK tidak perlu ditambah untuk kasus ini."),
"EX04": (
"05:2:3 sudah primaryrank1 dan memuat aturan umum >Rp500.000 wajiblaporHR serta larangan hadiah peserta tender tanpa melihat nilai. Tabel05:3:1 dan contoh05:4:1 juga masuk via expansion. Jawaban menolak hadiah300ribu, memerintahkan tolak/laporkan, dan menyatakan threshold500ribu bukan izin.",
"Selector memilih05:2:3 dan excerpt348karakter memuat larangan tender secara jelas. Window melewatkan kalimat umum >500ribu laporHR, tetapi kalimat itu memang tidak diklaim jawaban. Bukti untuk jawaban skenario tender sudah cukup.",
"RawFAIL terjadi karena goldgift500 menuntut kataHR di samping threshold, meskipun pertanyaan menanyakan apakah hadiah300ribu saat tender boleh diterima. Root evaluator_limitation; tidak menambah label generation/verifier/window utama hanya untuk memaksa jawaban aturan umum yang tidak diperlukan bagi keputusan skenario ini. Skor resmi tetapFAIL."),
"EX05": (
"Primary dan expansion identikPR05. Batas normal aset hari kerja terakhir di10:2:3/10:3:1 absen; contoh/ringkasan10:4:1/10:4:2 hanya cukup untuk pengecualian remote dan pencabutan akses. Jawaban menyebut kurir3hari setelah hari terakhir dan akses tidak menunggu laptop, tetapi batas normal aset hanya sesuai jadwal.",
"Selector memilih10:4:1,10:1:1,03:2:2. Excerpt10:4:1 berakhir pada3hari kerja, memotong setelahnya/pemicu waktu;10:1:1 mengambil header/scope dan melewatkan prinsip akses di akhir. Tambahan SLA pemberian akses1hari dari03:2:2 ada dalam context, tetapi tidak relevan dengan pencabutan akses saat resign.",
"Raw off_assets=true menggabungkan aset dan hari terakhir pada hubungan yang salah; exception metricPASS tidak membuktikan batas normal dijawab. Root missing_context untuk normalaset, excerpt_window untuk aturan remote yang sudah tersedia, serta evaluator_limitation. Verifierpass dicatat, tetapi tidak diperlakukan sebagai penyebab utama fakta normalaset yang tidak pernah diterimanya."),
"FP01": (
"01:4:1 masuk melalui expansion01:4:2 dan memuat approver atasan langsung + Head of Division. Context cukup. Jawaban mengoreksi30hari menjadi12hari, menjelaskan leadtime3hari dan tambahan Head of Division untuk5hari berturut-turut, tetapi tidak menyebut atasan langsung.",
"Verifier memberi pass. Selector01:2:1 mendukung fakta yang benar-benar diklaim; tidak ada klaim atasan langsung yang dapat ditutup dengan citation. Fullchunk01:2:1 juga tidak menyebut atasan langsung sehingga memperpanjang window tidak mengatasi omission jawaban.",
"Root generation + verifier. RawFAIL completeness valid. Pada16D jawaban menyebut atasan langsung; pada16E hilang walaupun primary/context sama. Ini perubahan output model dalam run yang berbeda, bukan bukti perubahan algoritma retrieval atau kekurangan corpus."),
"FP02": (
"Aturan berlaku pada payrollcycle pertama setelah tanggal efektif dalam suratHR ada pada07:2:3 dan tabel07:3:1. Primary07:4:2,07:2:1,07:1:1 hanya cukup mengoreksi reviewApril bukan kenaikan otomatis.",
"Expansion07:2:1 menambah07:2:2, tetapi bukan07:2:3 karena tidak rekursif. Tidak ada seed halaman3 untuk tabel07:3:1. Final answer mengoreksi premis namun menyatakan tanggal efektif tidak tersedia; selector/window hanya dapat mendukung koreksi yang tersedia.",
"Root retrieval_rank → context_expansion → missing_context, bukan excerpt350. Verifierpass sesuai context terbatas tidak berarti dapat memulihkan fakta dari luar context. Dua-hop pada halaman2 berpotensi membawa07:2:3 tanpa mengubah TopK."),
"TS04": (
"Kedua goldfact vendor_before_po dan vendor_identity ada pada primaryrank1,06:2:2. Jawaban dan excerpt348karakter memuat verifikasi sebelumPO, legalitas, rekening, konflik kepentingan, dan kesesuaian layanan.",
"Extra06:2:3 mendukung klaim yang benar-benar disebut:PO diterbitkan setelah approval dan pemilihan vendor lengkap. Scorer menolaknya karena bukan requiredgold verifikasi vendor. Tidak ada goldfact yang terpotong, salahID, atau citation dari luarcontext.",
"Root evaluator_limitation. Topic switch juga berjalan tanpa rewriting. Menambah retrieval atau membuang citation sah semata demi goldscore bukan perbaikan grounding yang dibuktikan oleh kasus ini."),
"PR01": (
"Seluruh fakta ada pada context dan jawaban:leadtime3hari, atasan langsung,Head of Division.01:4:1 yang memuat kedua approver berhasil ditambahkan dari01:4:2.",
"Selector hanya memilih01:2:1. Fullchunk itu menyebut tambahan Head of Division tetapi tidak atasan langsung; candidate01:4:1 tidak dipilih. Tidak ada window350 pada01:2:1 yang dapat menambah informasi yang memang tidak ada di chunk itu.",
"Root evidence_selection murni. Ini berbeda dariFP01 yang sudah kehilangan atasan langsung pada jawaban. Regresi citation16D→16E valid; bukan factualanswer regression atau batas kapasitascontext."),
"PR04": (
"Verifikasi vendor dan empat unsur pemeriksaan sudah primary06:2:2, dijawab benar, dipilih, dan dikutip lengkap.",
"Sama sepertiTS04, tambahan06:2:3 membuktikan kalimatPOsetelahapproval/pemilihan vendor. Rawscorer menolaknya karena tidak memuat goldfact verifikasi vendor, walaupun citation mendukung klaim tambahan yang sah.",
"Root evaluator_limitation. Tidak ada alasan tuning retrieval atau memperbesarwindow untuk goldfact kasusini."),
"MT01": (
"Keempat goldfacts promosi/pelatihan ada dalam context, jawaban, dan excerpt.07:2:2/04:2:3 masuk via expansion untuk eligibility/PIP;04:2:2/04:3:1 sudah primary untuk training. Semua cakupan gold selesai.",
"Selector mengembalikan6ID dengan satu duplikat07:3:2; validator lama mendeduplikasinya menjadi5, bukan schemafailure. Extra07:3:2 mendukung klaim promosi luar siklus/CHRO/kalibrasi, tetapi ditolak karena bukan requiredgoldcase.",
"Root evaluator_limitation. Window07:3:2 juga memotong akhir proses kalibrasi pada klaim tambahan, tetapi bukan penyebab hilangnya empatgoldfacts (semuanya tercakup). Ini dicatat sebagai traceability tambahan, bukan menambah hitungan rootexcerpt utama.")
}


def render():
    captured = json.loads((ROOT / "diagnostics/retrieval_evidence_16f_a.json").read_text(encoding="utf-8"))
    annotations_path = ROOT / "diagnostics/analysis_16f_a.json"
    annotations = json.loads(annotations_path.read_text(encoding="utf-8"))
    records = captured["records"]
    aliases = {f"{row['source_file'][:2]}:{row['page_number']}:{row['chunk_number']}": key for key,row in records.items()}
    def short(key):
        file,page,chunk=key.split("|")
        return f"{file[:2]}:{page}:{chunk}"
    def fmt(ids):
        return ", ".join(f"`{short(key)}`" for key in ids) or "—"
    def clean(value):
        # Prose spacing only, no runtime strings or citations are modified.
        import re
        value = re.sub(r"(?<=[a-zA-Z])(?=\d{2}:\d+:\d+)", " ", value)
        value = re.sub(r"(?<=\d)(?=[a-z])", " ", value)
        value = re.sub(r"(?<=[a-z])(?=\d)", " ", value)
        for a,b in {"rawfailure":"raw failure", "rawFAIL":"raw FAIL", "rawPASS":"raw PASS", "rawscore":"raw score", "Rawscorer":"Raw scorer", "goldfact":"gold fact", "goldcase":"gold case", "golddefinisi":"gold definisi", "requiredgold":"required gold", "fullchunk":"full chunk", "TopK":"Top K", "primaryrank":"primary rank", "Top3":"Top 3", "rawTop":"raw Top", "payrollcycle":"payroll cycle", "schemafailure":"schema failure", "model_calls":"model_calls", "finalanswer":"final answer", "factualanswer":"factual answer", "normalaset":"normal aset", "context.":"context.", "outsidecontext":"outside context", "luarcontext":"luar context", "goldscore":"gold score", "tenggat30":"tenggat 30", "card5":"card 5", "laporHR":"lapor HR", "dokumen10":"dokumen 10", "seed05":"seed 05", "Context/Top":"Context/Top"}.items():
            value = value.replace(a,b)
        return value
    labels=["retrieval_rank","context_expansion","missing_context","generation","verifier","evidence_selection","excerpt_window","evaluator_limitation","corpus_missing_fact"]
    groups={key: [] for key in labels}
    focus=set(captured["focus_cases"])
    lines=["# Tahap 16F-A — Retrieval & Evidence Failure Diagnostic", "",
        "**Diagnosis only.** Hasil resmi16E tetap **38/55**,16D tetap39/55. Tidak ada benchmark baru, semantic query baru, embedding baru, model call, re-index, atau perubahan runtime. Laporan menelusuri14 shared failures dan memberi lampiran untuk3 regresi baru (seluruh17 kasus16E yang gagal).", "",
        "## Metode dan bukti integritas", "",
        "Sumber utama: `evaluation_v2_result_16e_full_luna.json`, pembanding16D, dataset/scorer beku, PDF aktif yang diekstrak ulang untuk pemeriksaan teks, dan `collection.get` pada Chroma aktif. Ranking/distance berasal dari trace resmi; tidak membuat query baru. Tidak diketahui apakah chunk yang tidak muncul berada pada rank4 atau rank80: bukti hanya menunjukkan tidak masukTop3 subquery tersebut. Tidak mencampur distance lintas subquery.", "",
        "Pemeriksaan berhasil: **10PDF /40halaman /80records /80embeddings berdimensi1024**, fingerprintDB sama `0424e05dc5916cd4aeacc6c4b34a033cb9b164ff8610ea1acb79fb425024f683`. Seluruh chunk di trace sama teks/metadata-nya dengan Chroma aktif; teks setiap chunk aktif ada pada halaman PDF-nya; seluruh teks expanded context ada utuh pada final generation context. Tidak ditemukan truncation tambahan antara expansion dan generation.", "",
        "30 goldfacts unik yang dipakai pada17kasus mempunyai kutipan kanonis pada PDF aktif dan chunk indeks. **Tidak ditemukan corpus_missing_fact atau chunk yang hilang dari Chroma** untuk fakta yang ditelusuri. Exactquote bukan satu-satunya cara membuktikan fakta: ringkasan/parafrase diperiksa manual dan dibedakan dari regex evaluator.", "",
        "Byte hash semua file root/runtime/dataset/scorer/hasil/laporan lama,frontend,requirements dan `.env` diperiksa sebelum/sesudah capture. [CompanionJSON](diagnostics/retrieval_evidence_16f_a.json) memuat hash input, snapshotDB,80record teks/metadata (tanpa vector), ranking tersimpan, candidate expansion, goldspans, jawaban, dan bukti excerpt. [Validasi akhir](diagnostics/validation_16f_a.json) mencatat integritas dan hitungan. `.env` hanya di-hash, tidak dimuat atau disalin.", "",
        "## Notasi dan definisi diagnosis", "",
        "`DD:p:c` berarti `<nama_file_dengan_prefix_DD>|<page_number=p>|<chunk_number=c>`. Contoh `10:2:3` berarti `10_SOP_Onboarding_Mutasi_dan_Offboarding.pdf|2|3`. SemuaID lengkap ada dalam companionJSON.", "", "| DD | Nama file |", "| --- | --- |"]
    for file in sorted({r["source_file"] for r in records.values()}):
        lines.append(f"| {file[:2]} | `{file}` |")
    lines += ["", "Pada tabel fakta: **lokasi kanonis** adalah chunk yang benar-benar memuat kutipan gold; **primary/expansion pendukung** juga boleh berupa ringkasan yang sepadan secara semantik. Status jawaban Ya/Parsial/Tidak adalah audit manual, bukan rescore. Bukti dipilih berarti ID ada pada evidence final; teks excerpt-nya masih diperiksa terpisah.", "",
        "`retrieval_rank` dipakai bila bukti yang diperlukan tidak masuk rawTop3; bukan klaim ranking lengkap. `context_expansion` berarti bukti tidak terjangkau cakupan perluasan saat ini; `missing_context` adalah dampaknya. Ketiganya dapat menandai kasus yang sama, bukan tiga kegagalan independen. `verifier` hanya dipakai bila ada masalah QC yang terbukti, bukan sekadar fakta tidak tersedia. `evidence_selection` mencakup coverage deterministik sesudah output model. `excerpt_window` dipakai untuk bagian penting yang ada pada chunk terpilih tetapi hilang pada excerpt. `evaluator_limitation` membedakan pembatasan sumber, falsepositive regex, atau penolakan citation sah untuk klaim tambahan.", "",
        "Expansion saat ini hanya ±1 chunk pada halaman yang sama dari seedprimary, tidak rekursif. Batas16chunk/10.000karakter bukan penyebab kasus ini: semua candidate tetangga yang ada sudah diterima pada17kasus. Context4–13chunk dan2.706–9.229karakter teks (tidak termasuk label). Menaikkan cap saja tidak membuat neighbor baru dicari.", "",
        "## Katalog fakta yang diverifikasi terhadap PDF aktif", "", "Lokasi berikut memuat kalimat gold pada teks PDF/index, bukan hanya kecocokan regex. Salinan ringkasan lain yang relevan dijelaskan pada kasus. Normalisasi whitespace/tanda baca dipakai untuk mencari kutipan yang sama; tidak mengubah PDF atau chunk.", "", "| Fact ID | Definisi gold pada dataset beku | Chunk dengan kutipan kanonis |", "| --- | --- | --- |"]
    for fact_id,fact in captured["facts"].items():
        lines.append(f"| `{fact_id}` | {fact['description']} | {fmt(fact['live_chunks_exact_quote'])} |")
    lines += ["", "## Matriks 10 langkah", "",
        "Langkah1–3: PDF/goldspan dan keberadaan ID aktif ada di setiap baris fakta. Langkah4–5: rawTop3 dan expansion ditampilkan. Langkah6–7: context serta jawaban Ya/Parsial/Tidak. Langkah8–9: output selector mentah/final dan analisis window. Langkah10: interpretasi rubric dan label root cause. Tidak menyimpulkan sebab hanya dari flag otomatis suspected_failure_layers.", ""]
    order=captured["focus_cases"] + captured["additional_regression_cases"]
    cases={case["id"]:case for case in captured["cases"]}
    normalized={}
    for number,key in enumerate(order,1):
        case=cases[key]
        note=annotations[key]
        for label in note["root_causes"]:
            assert label in groups
            groups[label].append(key)
        if number==15:
            lines += ["## Lampiran — tiga regresi baru16E", "", "Kasus berikut bukan shared failure utama, tetapi diperiksa agar seluruh17 rawfail16E terjelaskan.", ""]
        lines += [f"### {number}. {key}", "", f"**Pertanyaan:** {case['case']['question']}", "",
            f"**Root cause:** {', '.join('`'+x+'`' for x in note['root_causes'])}. **Raw failed checks:** {', '.join(case['official_score']['failed_checks'])}.", "",
            "**PrimaryTop3 aktual, berurutan per subquery:**", ""]
        for q in case["retrieval"]:
            ranked = "; ".join(f"#{r['rank']} `{short(r['id'])}` (d={r['distance']:.6f})" for r in q["top3"])
            lines.append(f"- Q{q['query_index']} — {q['subquery']} → {ranked}.")
        lines += ["", f"**Merged primary:** {fmt(case['primary_ids'])}. **Masuk melalui expansion:** {fmt(case['expanded_ids'])}.", "",
            "| Gold fact | PDF/Chroma: lokasi kanonis terverifikasi | Primary pendukung | Via expansion pendukung | Final context | Jawaban | Evidence final yang mendukung fact |",
            "| --- | --- | --- | --- | --- | --- | --- |"]
        normalized_facts={}
        for fact_id in case["case"]["required_facts"]:
            annotation=note["facts"][fact_id]
            witnesses=[aliases[x] for x in annotation["witnesses"]]
            assert all(x in case["context_ids"] for x in witnesses), (key,fact_id)
            answer=annotation.get("answer_status") or ("Parsial" if annotation["answer"].startswith("Parsial") else "Ya" if annotation["answer"].startswith("Ya") else "Tidak")
            chosen=[x for x in witnesses if x in case["final_evidence_ids"]]
            canonical=captured["facts"][fact_id]["live_chunks_exact_quote"]
            assert canonical and all(x in records for x in canonical)
            lines.append(f"| `{fact_id}` | Ya / {fmt(canonical)} | {fmt([x for x in witnesses if x in case['primary_ids']])} | {fmt([x for x in witnesses if x in case['expanded_ids']])} | {'Ya' if witnesses else 'Tidak'} | {answer} | {fmt(chosen)} |")
            normalized_facts[fact_id]={"witnesses":annotation["witnesses"], "answer_status":answer}
        lines += ["", f"**Selector mentah:** {fmt(case['raw_selector_ids'])}. **Evidence final:** {fmt(case['final_evidence_ids'])}. **Ditambahkan coverage pascaseleksi:** {fmt(case['post_selector_added_ids'])}.", "",
            f"**Jawaban final tersimpan:** {case['answer'].replace(chr(10), ' ')}", "",
            "**Penelusuran context dan jawaban:** " + clean(NOTES[key][0]), "",
            "**Pemilihan evidence/window350:** " + clean(NOTES[key][1]), "",
            "**Verifier dan evaluator:** " + clean(NOTES[key][2]), "",
            f"**16D:** {'PASS' if case['previous_16d_score']['passed'] else 'FAIL'};16E:FAIL. Himpunan primary/context identik16D: **{'ya' if case['primary_context_ids_same_as_16d'] else 'tidak'}**. Perubahan output model/selector bukan bukti perubahan corpus atau algoritma retrieval.", ""]
        normalized[key]={"root_causes":note["root_causes"], "facts":normalized_facts,
            "context_and_answer":clean(NOTES[key][0]), "evidence_and_window":clean(NOTES[key][1]), "verifier_and_rubric":clean(NOTES[key][2])}
    annotations_path.write_text(json.dumps(normalized,ensure_ascii=False,indent=2),encoding="utf-8")
    lines += ["## Contoh potongan bukti dan batas window", "", "Berikut lokasi karakter zero-based `[start,end)` pada teks chunk asli. Ini pengukuran artefak tersimpan, bukan implementasi algoritma window baru. Offset dan teks lengkap tersedia pada companionJSON.", "",
        "| Kasus | Chunk | Excerpt tersimpan: offset / panjang | Bagian penting yang terlewat |", "| --- | --- | --- | --- |"]
    targets={"MT03":("02:2:1","Bukti asli atau digital yang dapat diverifikasi wajib dilampirkan."),
        "CP02":("02:1:1","Reimbursement: penggantian biaya bisnis yang lebih dahulu dibayar karyawan."),
        "CP02-card":("08:1:1","Corporate card: kartu pembayaran perusahaan yang diberikan kepada karyawan tertentu untuk biaya bisnis."),
        "XD03":("02:2:3","Jika biaya dibayar dengan corporate card, jangan mengajukan reimbursement pribadi untuk transaksi yang sama."),
        "EX05":("10:4:1","setelahnya.")}
    measured=[]
    for name,(alias,target) in targets.items():
        key="CP02" if name=="CP02-card" else name
        record=records[aliases[alias]]
        source=next(s for s in cases[key]["sources"] if s["evidence_id"]==record["id"])
        start=record["text"].index(source["excerpt"])
        target_start=record["text"].index(target)
        assert len(target)<=350 and target not in source["excerpt"]
        measured.append({"case_id":key,"chunk_id":record["id"],"excerpt_start":start,"excerpt_end":start+len(source["excerpt"]),"excerpt_length":len(source["excerpt"]),"omitted_target":target,"target_start":target_start,"target_end":target_start+len(target)})
        lines.append(f"| {key} | `{alias}` | [{start},{start+len(source['excerpt'])}) / {len(source['excerpt'])} | `{target}` pada[{target_start},{target_start+len(target)}) |")
    lines += ["", "UntukEX05, setelahnya merujuk hari terakhir pada kalimat sebelumnya; menjaga satu kata tanpa antecedent juga belum cukup. UntukPR01, masalah berbeda: atasan langsung tidak ada di fullchunk01:2:1 yang dipilih, sehingga tidak dapat disembuhkan dengan pemilihan window pada chunk itu.", "",
        "## Ringkasan akhir dan rekomendasi16F-B — belum diimplementasikan", "",
        "### 1–2. Jumlah failure dan daftar kasus per root cause", "",
        "Unit hitung adalah kasus unik perlabel; satu kasus dapat memiliki beberapa label. Kolom14fokus adalah denominator utama, kolom17 mencakup tiga regresi baru. Jangan menjumlahkan kolom sebagai jumlah gagal, dan jangan menghitung retrieval_rank/context_expansion/missing_context sebagai tiga bottleneck independen.", "",
        "| Root cause | 14 shared failures | 17 seluruh failures16E | Daftar kasus fokus | Tambahan regresi |", "| --- | ---: | ---: | --- | --- |"]
    counts={}
    for label,ids in groups.items():
        main=[x for x in ids if x in focus]
        extra=[x for x in ids if x not in focus]
        counts[label]={"focus_count":len(main),"all_failures_count":len(ids),"focus_case_ids":main,"additional_case_ids":extra}
        lines.append(f"| `{label}` | {len(main)}/14 | {len(ids)}/17 | {', '.join(main) or '—'} | {', '.join(extra) or '—'} |")
    lines += ["", "Batas label: PR05 diberi verifier karena kritik detail tak tersedia dan output invalid180karakter;EX03/FP01 karena QCpass melewatkan approver yang tersedia. MT02/EX04/MT01 mempunyai pemotongan detail tambahan tetapi tidak dihitung rootexcerpt utama karena semua goldfacts yang dijawab sudah tercakup. XD04 tidak diberi missing_context semantik karena aturan tender dari dokumen06 sudah tersedia.", "",
        "### 3. Tiga bottleneck terbesar", "",
        "1. **Ketidaksesuaian ukuran keberhasilan evaluator terhadap dukungan klaim:10/14fokus,12/17total.** Ini bukan seluruhnya pipelinefailure. Kasus paling jelas MT02,XD04,EX04,TS04 serta regresiPR04/MT01. Falsepositive juga menutupi kekurangan nyataPR05/EX05. Skor resmi tetap dipertahankan; menambah sumber saja tidak menyelesaikan aturan all-gold atau source whitelist yang sempit.",
        "2. **Akses ke context operasional yang tidak terjangkau:5/14fokus,5/17total** — PR05,XD01,EX02,EX05,FP02. Rank tidak membawa seluruh span, lalu expansion satu-hop/satu-halaman tidak menjangkaunya. Tidak ada bukti masalah corpus, indeks kosong, capcontext, atau pemotongan generationcontext.",
        "3. **Pemilihan window setelah chunk benar sudah tersedia:4/14fokus,4/17total** — MT03,CP02,XD03,EX05. Kalimat inti pendek dapat muat dalam350karakter, tetapi heuristic overlap angka/kata dari jawaban multi-klaim memilih bagian lain. PR01 adalah jenis lain: salah cakupan antar-chunk oleh selector, bukanwindow.", "",
        "### 4. Rekomendasi perubahan paling kecil untuk16F-B", "",
        "**Usulan pertama: satu eksperimen terisolasi pada context expansion.** Izinkan maksimum dua-hop tetangga pada halaman yang sama, dengan deduplikasi, provenance, dan cap16chunk/10.000karakter tetap. PrimaryTopK3,embedding,router,chunking,model,prompt,scorer,dataset tetap. Ini langsung menguji hambatan yang teramati padaXD01/FP02 tanpa menambah modelcall atau membuat retriever baru. Perhitungan ukuran statis: XD019229+target03:2:3 sepanjang673=9902karakter;FP023434+target07:2:3 sepanjang637=4071karakter. Jadi masing-masing target dapat muat bila hanya ditambahkan ke context tersimpan; belum membuktikan kebijakan urutan baru pasti memilihnya. Sebelum menjalankan evaluation baru, review diff dan freeze manifest baru. **Belum diimplementasikan.**", "",
        "Jika cakupan yang diinginkan juga mencakupPR05/EX02/EX05, buat eksperimen terpisah setelah hasil pertama ditinjau: context lookup terbatas ke sectionoperasional/exception dari dokumen yang sudah terpilih, memakai metadata section yang ada. Tidak hardcodecaseID atau goldanswer; tidak re-index. Ini lebih luas dari dua-hop dan belum boleh dicampur ke eksperimen pertama. Sekadar menaikkan cap atau menyeberang hanya satu batas halaman tidak menjamin menemukan10:2:3 dari seedhalaman4/1.", "",
        "**Usulan kedua, terpisah:** window tetap350, pilih berdasarkan cakupan klaim/kalimat lengkap pada chunk terpilih dan pertahankan angka+satuan+pemicu. Tidak membuat kutipan baru; wajib substring asli. Fokus MT03,CP02,XD03,EX05. Jangan sekaligus mengubah selector/prompts atau menambah panjang excerpt. Ini rekomendasi, bukan algoritma yang sudah diterapkan atau counterfactual score.", "",
        "Evidence coverage pascaseleksi yang memaksakan satu sumber pergrup perlu ditinjau secara terpisah untukPR05/XD03; selectorcoveragePR01 perlu validasi bahwa setiap klaim approver punya sumber. EX03/FP01 memerlukan pekerjaan kelengkapanjawaban/QC, sehingga bukan target eksperimen retrieval pertama. Jangan mengubah verifier demi membenahi fakta yang memang absen dari inputnya.", "",
        "Untuk evaluator, cukup tandai keterbatasan dalam audit ini. Jika kelak disetujui, buat rubricversi baru yang mengecek dukungan setiap klaim dan menerima sumber setara yang terbukti; jangan menimpa dataset/scorer/skor55kasus historis. Jangan membuang citation valid hanya untuk menaikkan frozen score.", "",
        "### 5. Estimasi realistis dampak — bukan hasil benchmark", "",
        "| Usulan | Fakta/kasus yang mungkin terbantu | Batas estimasi terhadap rawPASS |", "| --- | --- | --- |",
        "| Dua-hop halaman sama | XD01:03:2:3 danFP02:07:2:3 menjadi terjangkau;2kasus | FP02 kandidat paling bersih untuk fullPASS;XD01 masih mempunyai masalah citation/evaluator. Perkiraan0–1fullPASS baru dari dua-hop saja; tidak dijamin karena jawaban/selector akan berubah. |",
        "| Lookup section operasional/exception, eksperimen terpisah | PR05 danEX05:10:2:3/10:3:1;EX02:02:2:1/02:3:1;3kasus tambahan | EX02 kandidat paling bersih;PR05/EX05 juga punya gap bukti/rubric. Semua5missingcontext dapat dibantu cakupannya, tetapi tidak menjanjikan5PASS. |",
        "| Window claim-aware tetap350 | MT03,CP02,XD03,EX05:4kasus untuk kelengkapan excerpt | Tidak satu pun dari4rawfail ini terbukti dapat fullPASS dengan window saja: semuanya masih memiliki citation nongold/coverage/missingcontext lain. Estimasi0jaminanfullPASS; peningkatan coverage bukti lebih realistis daripada klaim kenaikan skor. |",
        "| Coverage antar-chunk/evidence, eksperimen terpisah | PR01 paling langsung:01:4:1 sudah ada dan fakta approver sudah dijawab | Potensi1rawPASS untukPR01 jika bukti approver dipilih dengan benar; bukan efek perubahan retrieval. PR05/XD03 hanya perbaikan parsial. |",
        "| Kelengkapan generation/QC, bukan bagian rekomendasi retrieval pertama | EX03(HR) danFP01(atasan langsung) | Kedua fakta sudah tersedia; perubahan retrieval/window tidak mengatasi omission. Tidak mengestimasi kenaikan skor tanpa eksperimen yang disetujui. |", "",
        "Rentang di atas adalah hipotesis berbasis trace, bukan hasil rescore, simulasi model, atau janji skor. Tidak dijumlahkan karena target eksperimen saling tumpang-tindih. Tidak ada implementasi16F-B dalam pekerjaan ini.", ""]
    def typography(line):
        import re
        # Keep evidence quotes, exact questions, identifiers, paths and hashes intact.
        if line.startswith(("**Jawaban final tersimpan:**", "**Pertanyaan:**", "- Q")) or line.startswith("| `"):
            return line
        saved=[]
        def protect(match):
            saved.append(match.group())
            return f"\uFFF0{len(saved)-1}\uFFF1"
        line=re.sub(r"`[^`]+`|(?<=\]\()[^)]+(?=\))|https?://[^ )]+|(?:PR|MT|CP|XD|EX|FP|TS)\d{2}|16[BCDEF](?:-[AB])?|\d{2}:\d+:\d+",protect,line)
        replacements={"goldfacts":"gold facts", "goldspans":"gold spans", "Exactquote":"Exact quote", "rank4":"rank 4", "rank80":"rank 80", "perlabel":"per label", "pergrup":"per grup", "rawfail":"raw fail", "rawPASS":"raw PASS", "fullPASS":"full PASS", "rootexcerpt":"root excerpt", "empatgold":"empat gold", "missingcontext":"missing context", "bukanwindow":"bukan window", "kelengkapanjawaban":"kelengkapan jawaban", "pipelinefailure":"pipeline failure", "capcontext":"cap context", "generationcontext":"generation context", "sectionoperasional":"section operasional", "seedhalaman":"seed halaman", "hardcodecase":"hardcode case", "modelcall":"model call", "goldanswer":"gold answer", "rubricversi":"rubric versi", "seedprimary":"seed primary", "falsepositive":"false positive", "rawscore":"raw score", "normalaset":"normal aset", "golddefinisi":"gold definisi", "rawFAIL":"raw FAIL", "fullchunk":"full chunk", "TopK":"Top K", "PrimaryTop":"Primary Top", "CompanionJSON":"Companion JSON", "snapshotDB":"snapshot DB", "fingerprintDB":"fingerprint DB", "QCpass":"QC pass", "spanlangkah":"span langkah"}
        for a,b in replacements.items():
            line=line.replace(a,b)
        line=re.sub(r"(?<=[a-z])(?=[A-Z])", " ", line)
        line=re.sub(r"(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])", " ", line)
        line=re.sub(r"(?<=[A-Za-z0-9])(?=\uFFF0)|(?<=\uFFF1)(?=[A-Za-z0-9])", " ", line)
        line=re.sub(r"\uFFF0(\d+)\uFFF1",lambda m:saved[int(m.group(1))],line)
        line=re.sub(r"([,;])(?=[A-Za-z0-9])",r"\1 ",line)
        return line
    report=ROOT/"RETRIEVAL_EVIDENCE_DIAGNOSTIC_16F_A.md"
    report.write_text("\n".join(typography(line) for line in lines),encoding="utf-8")
    import re
    for target in re.findall(r"\]\(([^)]+)\)",report.read_text(encoding="utf-8")):
        assert (ROOT/target).exists(), target
    assert captured["frozen_source_sha256"] == {name:sha256((ROOT/name).read_bytes()).hexdigest() for name in captured["frozen_source_sha256"]}
    current=migration.snapshot(buka_collection())
    assert current == captured["knowledge_base"]
    assert len(cases)==17 and len(focus)==14 and set(cases)==set(annotations)==set(NOTES)
    result={"stage":"16F-A","diagnosis_only":True,"report":report.name,"model_calls":0,"embedding_calls":0,"new_queries":0,"benchmark_runs":0,
        "focus_cases":captured["focus_cases"],"additional_cases":captured["additional_regression_cases"],"root_cause_counts":counts,
        "excerpt_measurements":measured,"protected_files_unchanged":True,"database_fingerprint_unchanged":True,
        "official_16e_score":"38/55","corpus_missing_facts":[],"report_sha256":sha256(report.read_bytes()).hexdigest(),
        "runtime_changed":False,"recommendations_implemented":False}
    (ROOT/"diagnostics/validation_16f_a.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    render()
