import re

from knowledge_catalog import buat_catalog
from retriever import TOP_K, cari_chunk


MAX_CONTEXT_CHUNKS = 8

# Beberapa topik berbagi PDF yang sama, tetapi bisa perlu pencarian terpisah.
TOPICS = [
    {"name": "cuti", "keywords": ["cuti", "kehadiran", "absensi", "absen", "keterlambatan", "jatah libur", "libur tahunan", "libur setahun"],
     "subquery": "Apa ketentuan cuti tahunan dan kehadiran karyawan?"},
    {"name": "WFH", "keywords": ["wfh", "work from home", "kerja dari rumah"],
     "subquery": "Apa ketentuan dan prosedur Work From Home (WFH)?"},
    {"name": "reimbursement", "keywords": ["reimbursement", "reimburse", "klaim", "pengeluaran kantor", "penggantian biaya", "talangan", "ganti biaya", "penggantian pengeluaran"],
     "subquery": "Bagaimana ketentuan dan pengajuan reimbursement pengeluaran kantor?"},
    {"name": "perjalanan dinas", "keywords": ["perjalanan dinas", "dinas", "uang muka", "perjalanan internasional", "perjalanan domestik", "tugas luar negeri", "tugas luar kota"],
     "subquery": "Bagaimana ketentuan dan pengajuan perjalanan dinas karyawan?"},
    {"name": "keamanan akun", "keywords": ["keamanan", "akun", "akses", "perangkat", "laptop", "password", "kata sandi", "otp", "phishing"],
     "subquery": "Apa ketentuan keamanan akun, akses, kata sandi, dan perangkat kantor?"},
    {"name": "kinerja", "keywords": ["kinerja", "evaluasi", "penilaian", "performance"],
     "subquery": "Bagaimana evaluasi dan penilaian kinerja karyawan?"},
    {"name": "pengembangan karyawan", "keywords": ["pengembangan", "pelatihan", "training", "karier", "kompetensi", "kursus"],
     "subquery": "Bagaimana ketentuan pengembangan dan pelatihan karyawan?"},
    {"name": "komunikasi dan etika kerja", "keywords": ["komunikasi", "etika", "rapat", "email", "sopan", "perilaku"],
     "subquery": "Apa ketentuan komunikasi dan etika kerja karyawan?"},
    {"name": "pengadaan dan vendor", "keywords": ["pengadaan", "invoice", "vendor", "pemasok", "purchase order", "pembelian barang"],
     "subquery": "Apa ketentuan pengadaan barang, persetujuan pembelian, dan invoice vendor?"},
    {"name": "kompensasi", "keywords": ["gaji", "salary", "upah", "kompensasi", "remunerasi"],
     "subquery": "Apa kebijakan gaji dan kompensasi karyawan?"},
    {"name": "promosi", "keywords": ["promosi", "naik jabatan", "kenaikan jabatan"],
     "subquery": "Apa kebijakan dan persyaratan promosi atau kenaikan jabatan karyawan?"},
    {"name": "corporate card", "keywords": ["corporate card", "kartu perusahaan", "kartu korporat", "pengeluaran bisnis"],
     "subquery": "Apa aturan penggunaan corporate card atau kartu perusahaan untuk pengeluaran bisnis?"},
    {"name": "remote work dan BYOD", "keywords": ["remote work", "kerja remote", "kerja jarak jauh", "byod", "bring your own device", "perangkat pribadi", "laptop pribadi"],
     "subquery": "Apa kebijakan remote work dan BYOD atau penggunaan perangkat pribadi?"},
    {"name": "onboarding, mutasi dan offboarding", "keywords": ["onboarding", "karyawan baru", "mutasi", "offboarding", "resign", "pengunduran diri", "keluar perusahaan", "keluar dari perusahaan"],
     "subquery": "Apa prosedur onboarding, mutasi, dan offboarding atau keluar dari perusahaan?"},
]

OVERVIEW_PATTERNS = [
    r"\btopik apa saja\b",
    r"\bapa(?: saja)? yang (?:bisa|dapat) saya (?:tanyakan|tanya)\b",
    r"\b(?:dokumen|knowledge base|basis pengetahuan)\b.*\b(?:membahas|berisi|mencakup|isinya)\b.*\bapa\b",
    r"\bapa(?: saja)?\b.*\b(?:isi|cakupan|topik|kategori)\b.*\b(?:dokumen|knowledge base|basis pengetahuan)\b",
    r"\b(?:daftar|ringkasan|rangkuman|gambaran|sebutkan|jelaskan)\b.*\b(?:semua|seluruh)\b.*\b(?:dokumen|topik|kategori|knowledge base)\b",
]


def deteksi_topik(pertanyaan):
    """Alias yang sama dipakai router dan pemeriksaan subject pada rewriting."""
    teks = re.sub(r"[^a-z0-9]+", " ", pertanyaan.casefold()).strip()
    matches = []
    for topic in TOPICS:
        # Frasa panjang didahulukan, termasuk jika ada alias yang saling mencakup.
        aliases = sorted(topic["keywords"], key=len, reverse=True)
        pattern = r"\b(?:" + "|".join(re.escape(word) for word in aliases) + r")(?:nya)?\b"
        for match in re.finditer(pattern, teks):
            prefix = teks[max(0, match.start() - 80):match.start()]
            # 'Bukan klaim' menyebut pembanding, bukan meminta topik kedua.
            # 'Bukan hanya klaim' tetap meminta klaim; kata 'hanya' sengaja
            # tidak termasuk penghubung negasi berikut.
            negated = re.search(
                r"\b(?:bukan|tidak (?:sedang )?(?:menanyakan|membahas)|jangan (?:bahas|membahas))\s+"
                r"(?:(?:tentang|soal|mengenai|topik|aturan|ketentuan)\s+)*$", prefix)
            if not negated:
                matches.append((match.start(), match.end(), topic))
    terdeteksi, seen = [], set()
    for start, end, topic in sorted(matches, key=lambda item: item[0]):
        # 'perangkat pribadi' adalah BYOD; alias generik 'perangkat' yang
        # berada DI DALAM frasa tersebut tidak otomatis menjadi topik kedua.
        # Penyebutan keamanan di tempat lain tetap dihitung secara independen.
        contained = any(other_start <= start and end <= other_end
                        and other_end - other_start > end - start
                        for other_start, other_end, _ in matches)
        if not contained and topic["name"] not in seen:
            terdeteksi.append((start, topic))
            seen.add(topic["name"])
    # Ikuti urutan penyebutan topik dalam pertanyaan.
    terdeteksi.sort(key=lambda item: item[0])
    return [topic for _, topic in terdeteksi]


def klasifikasi_query(pertanyaan):
    pertanyaan = pertanyaan.strip()
    if not pertanyaan:
        raise ValueError("Pertanyaan tidak boleh kosong.")
    teks = re.sub(r"[^a-z0-9]+", " ", pertanyaan.casefold()).strip()
    topics = deteksi_topik(pertanyaan)
    overview = any(re.search(pattern, teks) for pattern in OVERVIEW_PATTERNS)
    global_scope = re.search(r"\b(?:semua|seluruh) (?:dokumen|topik|kategori)\b", teks)

    # Pertanyaan tentang satu topik spesifik tidak menjadi overview seluruh KB.
    if overview and (not topics or global_scope):
        return {"query_type": "overview", "topics": [], "subqueries": [], "retrieval_used": "knowledge_catalog"}
    if len(topics) >= 2:
        return {
            "query_type": "multi_topic",
            "topics": [topic["name"] for topic in topics],
            "subqueries": [topic["subquery"] for topic in topics],
            "retrieval_used": "top_3_per_topic",
        }
    return {
        "query_type": "single_topic",
        "topics": [topic["name"] for topic in topics],
        "subqueries": [pertanyaan],
        "retrieval_used": "normal_top_3",
    }


def log_route(route):
    print(f"[router] query_type: {route['query_type']}", flush=True)
    print(f"[router] detected topics: {route['topics']}", flush=True)
    print(f"[router] subqueries: {route['subqueries']}", flush=True)
    print(f"[router] retrieval: {route['retrieval_used']}", flush=True)


def ambil_retrieval(collection, route, debug=False, trace=None):
    if route["query_type"] == "overview":
        raise ValueError("Overview memakai knowledge catalog, bukan semantic search.")

    semua_hasil = []
    for subquery in route["subqueries"]:
        # Fungsi lama tetap membuat satu embedding pertanyaan dan memakai TOP_K=3.
        hasil = cari_chunk(collection, subquery)
        semua_hasil.append(hasil)
        if trace is not None:
            # Provenance saja; query, ranking, deduplikasi dan batas tidak berubah.
            index = len(semua_hasil) - 1
            trace.append({"topic": route["topics"][index] if route["topics"] else "pertanyaan",
                          "subquery": subquery, "primary_ids": list(hasil["ids"][0])})
        if debug:
            print(f"[retrieval] subquery: {subquery}", flush=True)
            for index, record_id in enumerate(hasil["ids"][0]):
                metadata = hasil["metadatas"][0][index]
                print(
                    f"  #{index + 1} {record_id} | file={metadata['source_file']}"
                    f" | page={metadata['page_number']} | chunk={metadata['chunk_number']}"
                    f" | distance={hasil['distances'][0][index]:.6f}", flush=True,
                )

    if route["query_type"] == "single_topic":
        return semua_hasil[0]

    gabungan = {"ids": [[]], "documents": [[]], "metadatas": [[]], "distances": [[]]}
    seen = set()
    # Ambil ranking #1 dari tiap topik, lalu #2, dst. Jangan urutkan distance
    # lintas sub-query karena masing-masing memakai embedding pertanyaan berbeda.
    for rank in range(TOP_K):
        for hasil in semua_hasil:
            if rank >= len(hasil["ids"][0]):
                continue
            record_id = hasil["ids"][0][rank]
            if record_id in seen:
                continue
            seen.add(record_id)
            for key in gabungan:
                gabungan[key][0].append(hasil[key][0][rank])
            if len(seen) == MAX_CONTEXT_CHUNKS:
                return gabungan
    return gabungan


def buat_overview(collection, debug=False):
    catalog = buat_catalog(collection)
    if not catalog:
        return "Belum ada dokumen yang tersedia dalam knowledge base.", []
    sources = []
    lines = [f"Anda dapat bertanya tentang {len(catalog)} dokumen berikut:"]
    for index, entry in enumerate(catalog, start=1):
        nama_file = entry["source_file"]
        lines.append(f"{index}. {entry['topic']}")
        sources.append({"source_file": nama_file, "page_number": entry["page_number"]})
        if debug:
            print(f"[catalog] {entry['topic']} | {nama_file} | page={entry['page_number']}", flush=True)
    return "\n".join(lines), sources
