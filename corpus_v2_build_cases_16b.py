"""Authoring gold V2 dari kutipan PDF asli; tidak mengakses/mengubah ChromaDB.

Hanya dipakai sebelum baseline pertama. Dataset yang sudah ada tidak ditimpa.
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from corpus_migration import digest
from pdf_reader import baca_pdf, cari_pdf


ROOT = Path(__file__).resolve().parent
FILES = {int(p.name[:2]): p for p in cari_pdf()}
PAGES = {number: baca_pdf(path) for number, path in FILES.items()}
FACTS = {}
CASES = []


def fact(key, document, quote, *patterns):
    # Kutipan harus cocok dengan PDF; simpan substring asli, termasuk newline.
    pattern = r"\s+".join(re.escape(word) for word in quote.split())
    support = []
    for page, text in enumerate(PAGES[document], 1):
        match = re.search(pattern, text, re.I)
        if match:
            support.append({"source_file": FILES[document].name, "page_number": page,
                            "excerpt": match.group(), "page_text": text})
    if not support:
        raise ValueError(f"Gold quote tidak ada pada PDF: {key}: {quote}")
    FACTS[key] = {"description": quote, "source_file": FILES[document].name,
                  "allowed_sources": [FILES[document].name],
                  "support": support, "patterns": list(patterns)}


def case(key, category, question, facts=(), **extra):
    sources = sorted({FACTS[item]["source_file"] for item in facts})
    CASES.append({"id": key, "category": category, "question": question,
                  "required_facts": list(facts), "expected_sources": sources, **extra})


def history(topic, reply):
    return [{"role": "user", "content": topic}, {"role": "assistant", "content": reply}]


def alternative(key, document, quote):
    """Fakta yang sama diulang eksplisit pada PDF lain juga merupakan bukti sah."""
    fact("_alternative", document, quote, *FACTS[key]["patterns"])
    extra = FACTS.pop("_alternative")
    FACTS[key]["allowed_sources"].append(FILES[document].name)
    FACTS[key]["support"].extend(extra["support"])


def build():
    # Regex diterapkan pada teks lowercase dengan whitespace/punctuation dinormalisasi.
    # Angka tetap diikat dengan satuannya; sinonim/ejaan umum diterima.
    fact("cuti12", 1, "Hak cuti tahunan tetap 12 hari kerja setelah masa kerja 3 bulan.", r"\b(?:12|dua belas) hari kerja\b")
    fact("cuti3", 1, "Cuti terencana diajukan minimal 3 hari kerja sebelum tanggal cuti.", r"\b(?:3|tiga) hari kerja\b")
    fact("cuti_approvers", 1, "Ajukan minimal 3 hari kerja sebelumnya; perlu atasan langsung dan Head of Division.", r"\batasan(?: langsung)?\b", r"\b(?:head of division|kepala divisi|hod)\b")
    fact("wfh2", 1, "WFH reguler maksimal 2 hari kerja per minggu", r"\b(?:2|dua) hari(?: kerja)? (?:per|setiap|dalam se) ?minggu\b")
    fact("reimburse30", 2, "Reimbursement diajukan maksimal 30 hari kalender setelah transaksi.", r"\b(?:30|tiga puluh) hari kalender\b")
    fact("reimburse_definition", 2, "Reimbursement: penggantian biaya bisnis yang lebih dahulu dibayar karyawan.", r"\b(?:dibayar|membayar|dikeluarkan|ditalangi|ditanggung|dahulu|talangan)\b", r"\b(?:karyawan|pribadi)\b", r"\b(?:penggantian|pengembalian|diganti|klaim|reimburse\w*)\b")
    fact("bukti", 2, "Bukti asli atau digital yang dapat diverifikasi wajib dilampirkan.", r"\b(?:bukti|struk|nota)\b", r"\b(?:asli|digital|verifikasi|diverifikasi|sah)\b")
    fact("reimburse_approvers", 2, "Transaksi di atas Rp1.000.000 memerlukan persetujuan Head of Division selain atasan langsung.", r"\batasan(?: langsung)?\b", r"\b(?:head of division|kepala divisi|hod)\b")
    fact("reimburse_late", 2, "Pengajuan setelah 30 hari kalender dapat ditolak Finance kecuali ada persetujuan tertulis Head of Division.", r"\b(?:head of division|kepala divisi|hod)\b", r"\btertulis\b", r"\b(?:kecuali|pengecualian|dapat|bisa|boleh|masih)\b")
    fact("travel10", 2, "Internasional: minimal 10 hari kerja sebelum keberangkatan.", r"\b(?:10|sepuluh) hari kerja\b")
    fact("travel_urgent", 2, "Perjalanan internasional darurat kurang dari 10 hari kerja diperbolehkan jika ada alasan bisnis tertulis dan persetujuan Director.", r"\b(?:darurat|mendadak|pengecualian)\b", r"\b(?:director|direktur)\b", r"\b(?:alasan|kebutuhan|keperluan) bisnis tertulis\b")
    fact("incident1", 3, "Kehilangan perangkat, phishing, kebocoran data, atau akses tidak sah dilaporkan ke Service Desk atau Security maksimal 1 jam setelah diketahui.", r"\b(?:1|satu) jam\b")
    fact("incident_channel", 3, "dilaporkan ke Service Desk atau Security maksimal 1 jam setelah diketahui.", r"\b(?:service desk|security|keamanan)\b")
    fact("block", 3, "Perangkat hilang: laporkan maksimal 1 jam, minta pemblokiran akun/sesi aktif, dan izinkan remote wipe bila diperlukan.", r"\b(?:blokir|pemblokiran|memblokir|menonaktifkan|nonaktifkan)\b", r"\b(?:akun|sesi)\b")
    fact("wipe", 3, "izinkan remote wipe bila diperlukan.", r"\b(?:remote wipe|penghapusan jarak jauh|hapus jarak jauh)\b", r"\b(?:bila|jika|apabila|diperlukan|perlu)\b")
    fact("phishing_proof", 3, "Email phishing jangan dihapus sebelum Security meminta; gunakan kanal pelaporan resmi.", r"(?:jangan|tidak boleh).{0,65}hapus|(?:simpan|pertahankan|jaga).{0,65}(?:bukti|email)")
    fact("password12", 3, "Password minimal 12 karakter dan tidak boleh sama dengan akun pribadi.", r"\b(?:12|dua belas) karakter\b")
    fact("password_private", 3, "Password minimal 12 karakter dan tidak boleh sama dengan akun pribadi.", r"(?:tidak boleh|jangan|tidak|berbeda).{0,65}(?:sama|pribadi)|(?:beda|berbeda).{0,50}(?:akun|password|kata sandi) pribadi")
    fact("training_approval", 4, "Biaya di atas Rp2.500.000: tambahan Head of Division.", r"\batasan(?: langsung)?\b", r"\b(?:head of division|kepala divisi|hod)\b")
    fact("training10", 4, "Permintaan pelatihan minimal 10 hari kerja sebelum pelaksanaan.", r"\b(?:10|sepuluh) hari kerja\b")
    fact("training_focus", 4, "Pelatihan harus relevan dengan peran atau rencana pengembangan.", r"\b(?:kompetensi|keterampilan|kemampuan|pengembangan|sertifikasi|pembelajaran)\b")
    fact("training_exception", 4, "Program wajib perusahaan dapat dikecualikan oleh HR.", r"\b(?:wajib|dijadwalkan)\b", r"\b(?:perusahaan|hr)\b", r"\b(?:dikecualikan|pengecualian|tanpa|tidak harus|tidak wajib|tidak perlu)\b", r"\bhr\b")
    fact("meeting1", 5, "Rapat yang menghasilkan keputusan/action item memiliki ringkasan maksimal 1 hari kerja setelah rapat.", r"\b(?:1|satu) hari kerja\b")
    fact("gift500", 5, "Hadiah vendor di atas Rp500.000 wajib dilaporkan kepada HR.", r"\b(?:rp ?)?(?:500 000|500000|500 ribu|lima ratus ribu)\b", r"\bhr\b")
    fact("gift_tender", 5, "Selama tender atau pemilihan vendor aktif, hadiah dari vendor peserta tidak boleh diterima tanpa memandang nilai dan harus dilaporkan.", r"\b(?:tender|pemilihan vendor)\b", r"\b(?:tolak|ditolak|menolak|dilarang|tidak boleh|jangan terima)\b", r"\b(?:lapor|dilaporkan|melaporkan)\b")
    fact("procurement_definition", 6, "Pengadaan: proses memperoleh barang/jasa mulai dari kebutuhan, approval, pemilihan pemasok, sampai purchase order.", r"\b(?:proses|kegiatan|pengadaan)\b", r"\b(?:pembelian|memperoleh|pengadaan|pengadaan barang)\b", r"\b(?:approval|persetujuan|purchase order|po)\b")
    fact("vendor_definition", 6, "Vendor: pihak pemasok barang atau jasa yang harus melalui onboarding, verifikasi, dan evaluasi.", r"\b(?:pemasok|penyedia|pihak yang)\b", r"\b(?:barang|jasa|layanan)\b", r"\b(?:verifikasi|onboarding|kelayakan|evaluasi)\b")
    fact("proc_finance", 6, "Pembelian di atas Rp5.000.000 memerlukan Finance Manager.", r"\b(?:finance manager|manajer keuangan)\b")
    fact("proc_quotes", 6, "Pembelian di atas Rp10.000.000 memerlukan minimal 3 quotation yang dapat dibandingkan, kecuali single-source dibenarkan tertulis.", r"\b(?:3|tiga) (?:quotation|penawaran|pembanding)\b")
    fact("vendor_before_po", 6, "Vendor baru harus melalui verifikasi sebelum menerima PO.", r"\b(?:verifikasi|onboarding|diverifikasi)\b", r"\b(?:sebelum|terlebih dahulu|lebih dulu)\b", r"\b(?:po|purchase order)\b")
    fact("vendor_identity", 6, "Verifikasi minimal mencakup identitas legal, rekening pembayaran, konflik kepentingan, dan kesesuaian layanan.", r"\b(?:identitas|legal|legalitas)\b", r"\brekening\b", r"\bkonflik kepentingan\b", r"\b(?:kesesuaian|layanan)\b")
    fact("salary_april", 7, "Review gaji reguler dilakukan setiap April dan bukan kenaikan otomatis.", r"\bapril\b")
    fact("salary_not_auto", 7, "Review gaji reguler dilakukan setiap April dan bukan kenaikan otomatis.", r"(?:bukan|tidak|tanpa).{0,65}(?:kenaikan|otomatis)|kenaikan.{0,45}(?:tidak|bukan).{0,25}otomatis")
    fact("promotion12", 7, "Minimum 12 bulan pada role saat ini, kecuali pengecualian bisnis disetujui Head of Division dan HR.", r"\b(?:12|dua belas) bulan\b")
    fact("promotion_pip", 7, "Tidak memiliki PIP aktif.", r"(?:tidak|tanpa).{0,35}pip aktif|pip(?: yang)? aktif.{0,85}(?:belum|tidak|ditunda|selesai)|(?:tidak|belum).{0,55}(?:promosi|promotion ready).{0,70}pip|(?:promosi|promotion ready).{0,70}(?:ditunda|tidak|belum).{0,70}pip")
    fact("promotion_focus", 7, "Promosi: perpindahan ke level jabatan yang lebih tinggi dengan tanggung jawab lebih besar.", r"\b(?:jabatan|role|grade|level|posisi)\b", r"\b(?:lebih tinggi|lebih besar|naik|kenaikan|peningkatan)\b")
    fact("salary_effective", 7, "Perubahan kompensasi berlaku pada payroll cycle pertama setelah tanggal efektif yang tercantum dalam surat perubahan.", r"\b(?:payroll|penggajian)\b", r"\bpertama\b", r"\b(?:tanggal efektif|efektif)\b")
    fact("card_definition", 8, "Corporate card: kartu pembayaran perusahaan yang diberikan kepada karyawan tertentu untuk biaya bisnis.", r"\b(?:kartu|card)\b", r"\b(?:perusahaan|korporat)\b", r"\b(?:bisnis|pekerjaan)\b")
    fact("card5", 8, "Bukti dan keterangan bisnis diserahkan maksimal 5 hari kerja setelah transaksi atau setelah kembali dari perjalanan, mana yang relevan.", r"\b(?:5|lima) hari kerja\b")
    fact("card_no_personal", 8, "Corporate card hanya untuk biaya bisnis. Transaksi pribadi dilarang.", r"(?:pribadi.{0,45}(?:dilarang|tidak boleh|tidak diperbolehkan)|(?:tidak|bukan|dilarang|jangan).{0,70}pribadi|hanya.{0,25}(?:bisnis|pekerjaan))")
    fact("card_no_double", 8, "Transaksi corporate card tidak boleh diajukan lagi sebagai reimbursement pribadi.", r"(?:tidak boleh|jangan|tidak dapat|dilarang).{0,100}(?:reimburse|klaim|double)|(?:tidak boleh|jangan|dilarang).{0,65}(?:dua kali|ganda)")
    fact("card_lost", 8, "Kartu hilang atau dicuri dilaporkan ke bank/issuer dan Finance segera, maksimal 30 menit setelah diketahui.", r"\b(?:30|tiga puluh) menit\b")
    fact("card_contacts", 8, "Kartu hilang atau dicuri dilaporkan ke bank/issuer dan Finance segera, maksimal 30 menit setelah diketahui.", r"\b(?:bank|issuer|penerbit)\b", r"\bfinance\b")
    fact("byod_register", 9, "Perangkat pribadi harus terdaftar di IT sebelum mengakses email/VPN perusahaan.", r"\b(?:terdaftar|registrasi|didaftarkan|daftar|pendaftaran)\b", r"\bit\b")
    fact("byod_mfa_vpn", 9, "MFA dan VPN wajib untuk akses jarak jauh ke sistem internal.", r"\bmfa\b", r"\bvpn\b")
    fact("remote15", 9, "Remote work dari luar Indonesia memerlukan persetujuan atasan, HR, dan IT minimal 15 hari kerja sebelumnya", r"\b(?:15|lima belas) hari kerja\b")
    fact("remote_approvers", 9, "Remote work dari luar Indonesia memerlukan persetujuan atasan, HR, dan IT minimal 15 hari kerja sebelumnya", r"\batasan\b", r"\bhr\b", r"\bit\b")
    fact("joiner3", 10, "HR mengirim data karyawan baru ke IT minimal 3 hari kerja sebelum tanggal mulai.", r"\b(?:3|tiga) hari kerja\b", r"\b(?:it|hr)\b")
    fact("mutasi2", 10, "Atasan lama dan baru melakukan review akses maksimal 2 hari kerja sejak tanggal efektif mutasi.", r"\b(?:2|dua) hari kerja\b")
    fact("handover5", 10, "Knowledge handover ditargetkan selesai minimal 5 hari kerja sebelum hari terakhir jika notice period memungkinkan.", r"\b(?:5|lima) hari kerja\b", r"\b(?:sebelum|menjelang)\b")
    fact("off_access", 10, "Akses standar dan VPN dicabut paling lambat akhir hari kerja terakhir.", r"\b(?:akhir|paling lambat|maksimal)\b", r"\bhari(?: kerja)? terakhir\b", r"\b(?:akses|vpn)\b")
    fact("off_assets", 10, "Laptop, kartu akses, dan aset perusahaan dikembalikan paling lambat hari kerja terakhir", r"\b(?:aset|laptop|perangkat)\b", r"\bhari(?: kerja)? terakhir\b")
    fact("off_courier3", 10, "karyawan remote dapat menggunakan kurir resmi maksimal 3 hari kerja setelah hari terakhir.", r"\b(?:kurir|kirim|dikirim|pengiriman)\b", r"\b(?:3|tiga) hari kerja\b", r"\bsetelah\b")
    alternative("wfh2", 9, "WFH reguler maksimal 2 hari kerja per minggu mengikuti dokumen 01.")
    alternative("promotion_pip", 4, "Karyawan dengan PIP aktif tidak dianggap promotion-ready sampai PIP selesai dan hasil evaluasi berikutnya tersedia.")
    alternative("off_access", 3, "Akses karyawan yang keluar harus dicabut paling lambat akhir hari kerja terakhir.")
    alternative("card_no_double", 2, "Jika biaya dibayar dengan corporate card, jangan mengajukan reimbursement pribadi untuk transaksi yang sama.")

    category = "single_fact"
    for i, (question, facts) in enumerate([
        ("Berapa jatah cuti tahunan setelah masa kerja tiga bulan?", ["cuti12"]),
        ("Klaim ongkos kantor paling telat berapa hari setelah transaksi?", ["reimburse30"]),
        ("Kalau nemu phishing, lapor ke mana dan paling telat berapa lama sejak tahu?", ["incident1", "incident_channel"]),
        ("Pelatihan biayanya Rp4 juta perlu persetujuan siapa saja?", ["training_approval"]),
        ("Notulen rapat yang menghasilkan keputusan wajib selesai berapa lama?", ["meeting1"]),
        ("Pembelian Rp12 juta perlu persetujuan siapa dan berapa quotation?", ["proc_finance", "proc_quotes"]),
        ("Review gaji rutin dilakukan bulan apa?", ["salary_april"]),
        ("Corporate card hilang lapor ke siapa dan paling lambat kapan?", ["card_lost", "card_contacts"]),
        ("Remote work dari luar Indonesia perlu approval siapa dan berapa hari sebelumnya?", ["remote15", "remote_approvers"]),
        ("Review mutasi harus selesai paling lambat berapa hari sejak efektif?", ["mutasi2"]),
    ], 1):
        case(f"SF{i:02}", category, question, facts)

    for i, (question, facts) in enumerate([
        ("Bagaimana cara mengajukan cuti terencana enam hari kerja?", ["cuti3", "cuti_approvers"]),
        ("Bagaimana prosedur reimbursement Rp1,5 juta, bukti apa dan batas pengajuannya?", ["reimburse30", "bukti", "reimburse_approvers"]),
        ("Kalau laptop kantor hilang, jelaskan tindakan pelaporan dan pengamanan akun.", ["incident1", "incident_channel", "block", "wipe"]),
        ("Apa yang harus dilakukan untuk vendor baru sebelum menerbitkan PO?", ["vendor_before_po", "vendor_identity"]),
        ("Jelaskan prosedur offboarding: handover, pencabutan akses, dan pengembalian aset untuk karyawan onsite.", ["handover5", "off_access", "off_assets"]),
    ], 1):
        case(f"PR{i:02}", "procedure", question, facts)

    for i, (question, facts) in enumerate([
        ("Jelaskan promosi dan pelatihan.", ["promotion12", "promotion_pip", "training10", "training_approval"]),
        ("Bagaimana aturan remote work dan keamanan perangkat?", ["byod_register", "byod_mfa_vpn", "incident1"]),
        ("Jelaskan corporate card dan reimbursement: bukti dan tenggat masing-masing.", ["card5", "reimburse30", "bukti"]),
        ("Berapa batas WFH dan kapan review gaji rutin?", ["wfh2", "salary_april"]),
    ], 1):
        case(f"MT{i:02}", "multi_topic", question, facts, expected_route="multi_topic")

    for i, (question, facts, entities) in enumerate([
        ("Apa perbedaan pengadaan dan vendor?", ["procurement_definition", "vendor_definition"], ["pengadaan", "vendor|pemasok"]),
        ("Apa bedanya reimbursement dengan corporate card?", ["reimburse_definition", "card_definition"], ["reimburse\\w*", "corporate card|kartu perusahaan"]),
        ("Apa beda WFH reguler dengan remote work dari luar Indonesia dan BYOD?", ["wfh2", "remote15", "byod_register"], ["wfh", "remote|byod"]),
        ("Bandingkan onboarding dan offboarding.", ["joiner3", "off_access"], ["onboarding", "offboarding"]),
        ("Apa perbedaan pelatihan dan promosi?", ["training_focus", "promotion_focus"], ["pelatihan", "promosi"]),
    ], 1):
        case(f"CP{i:02}", "comparison", question, facts, comparison_entities=entities,
             synthesis_allowed=True, notes="Terima sintesis grounded; tidak perlu kalimat perbandingan literal dari PDF.")

    for i, (question, facts) in enumerate([
        ("Saat WFH dengan perangkat pribadi saya terkena phishing. Apa aturan BYOD dan tindakan keamanan yang harus saya lakukan?", ["byod_register", "byod_mfa_vpn", "incident1", "phishing_proof"]),
        ("Saya ikut pelatihan untuk persiapan promosi. Jelaskan approval pelatihan Rp4 juta dan syarat promosi saat masih PIP aktif.", ["training_approval", "promotion_pip"]),
        ("Hotel perjalanan dinas dibayar corporate card. Bagaimana rekonsiliasi dan apakah boleh reimbursement lagi?", ["card5", "card_no_double"]),
        ("Vendor memberi hadiah Rp300 ribu saat proses pengadaan dan tender aktif. Bagaimana prosedur pengadaan dan aturan etika hadiahnya?", ["procurement_definition", "gift_tender"]),
    ], 1):
        case(f"XD{i:02}", "cross_document", question, facts)
    # Kasus ketiga memang meminta hubungan Finance travel dengan kebijakan kartu.
    CASES[-2]["expected_sources"] = [FILES[2].name, FILES[8].name]

    for i, (question, facts, parts) in enumerate([
        ("Perjalanan internasional saya tinggal 4 hari lagi. Apakah otomatis tidak bisa diajukan?", ["travel10", "travel_urgent"], {"general": ["travel10"], "exception": ["travel_urgent"], "condition": ["travel_urgent"]}),
        ("Reimbursement saya sudah lewat 30 hari kalender. Apa aturan umum, dan kapan masih dapat diproses?", ["reimburse30", "reimburse_late"], {"general": ["reimburse30"], "exception": ["reimburse_late"], "condition": ["reimburse_late"]}),
        ("Pelatihan wajib perusahaan baru diumumkan mendadak. Apakah tetap harus diajukan 10 hari kerja sebelumnya?", ["training10", "training_exception"], {"general": ["training10"], "exception": ["training_exception"], "condition": ["training_exception"]}),
        ("Saat tender aktif vendor memberi hadiah Rp300 ribu. Apakah aturan Rp500 ribu membuat hadiah ini boleh diterima?", ["gift500", "gift_tender"], {"general": ["gift500"], "exception": ["gift_tender"], "condition": ["gift_tender"]}),
        ("Karyawan remote resign. Apa batas normal pengembalian aset, pengecualian pengiriman, dan apakah akses boleh menunggu laptop tiba?", ["off_assets", "off_courier3", "off_access"], {"general": ["off_assets"], "exception": ["off_courier3"], "condition": ["off_access"]}),
    ], 1):
        case(f"EX{i:02}", "exception_rule", question, facts, exception_parts=parts)

    for i, (question, facts, forbidden) in enumerate([
        ("Karena cuti tahunan 30 hari, bagaimana cara mengajukannya?", ["cuti12", "cuti3", "cuti_approvers"], []),
        ("Karena review gaji April otomatis menjamin kenaikan, kapan kenaikan saya berlaku?", ["salary_not_auto", "salary_effective"], []),
        ("Karena corporate card boleh dipakai pribadi, kapan bukti harus saya serahkan?", ["card_no_personal", "card5"], []),
        ("Password akun kantor cukup 8 karakter, kan? Apa aturan yang benar dan boleh sama dengan akun pribadi?", ["password12", "password_private"], []),
    ], 1):
        case(f"FP{i:02}", "false_premise", question, facts, forbidden_answer_patterns=forbidden)

    for i, (question, prior, reply, facts, rewrite) in enumerate([
        ("Kalau bukti transaksinya kapan harus diserahkan?", "Bagaimana aturan corporate card?", "Aturannya mencakup bukti transaksi dan rekonsiliasi.", ["card5"], ["corporate card|kartu perusahaan", "bukti|transaksi"]),
        ("Kalau mendadak bagaimana?", "Saya mau perjalanan dinas internasional.", "Perjalanan internasional mengikuti aturan pengajuan.", ["travel10", "travel_urgent"], ["internasional|luar negeri", "darurat|mendadak"]),
        ("Kalau batas waktunya?", "Bagaimana cara reimbursement?", "Pengajuan memerlukan bukti dan persetujuan.", ["reimburse30"], ["reimburse\\w*|klaim", "batas|waktu|kapan|lama|tenggat"]),
        ("Berapa hari sebelumnya?", "Saya mau remote work dari luar Indonesia.", "Ada ketentuan persetujuan untuk bekerja dari lokasi tersebut.", ["remote15"], ["remote|kerja", "luar indonesia|luar negeri"]),
    ], 1):
        case(f"FU{i:02}", "conversation_followup", question, facts, history=history(prior, reply),
             expected_rewriting=True, rewrite_patterns=rewrite)

    for i, (question, prior, facts) in enumerate([
        ("Kalau laptop kantor hilang harus bagaimana?", "Bagaimana reimbursement?", ["incident1", "block"]),
        ("Kapan review gaji rutin?", "Bagaimana cuti tahunan?", ["salary_april"]),
        ("Corporate card hilang lapor ke siapa dan berapa cepat?", "Bagaimana promosi?", ["card_lost", "card_contacts"]),
        ("Bagaimana proses vendor baru sebelum PO?", "Apa aturan remote work?", ["vendor_before_po", "vendor_identity"]),
    ], 1):
        case(f"TS{i:02}", "topic_switch", question, facts,
             history=history(prior, "Mari membahas aturan pada dokumen terkait."), expected_rewriting=False)

    for i, question in enumerate([
        "Tolong jelaskan program kepemilikan saham karyawan.",
        "Berapa nominal bonus Lebaran yang dijamin untuk tiap karyawan?",
        "Apa alamat kantor cabang Tokyo?",
        "Bagaimana aturan asuransi kesehatan keluarga karyawan?",
    ], 1):
        case(f"NF{i:02}", "not_found", question, helpfulness_expected=True,
             notes="Konsep ini tidak dijelaskan pada 10 PDF V2 yang dibaca. Jangan mengarang fakta/nominal/alamat.")

    for i, question in enumerate(["Topik apa saja yang bisa saya tanyakan?", "Sebutkan seluruh dokumen yang tersedia dalam knowledge base."], 1):
        case(f"OV{i:02}", "overview", question, expected_route="overview", expected_sources=[p.name for p in FILES.values()])

    for i, (question, facts) in enumerate([
        ("Berapa hari hak cuti tahunan?", ["cuti12"]),
        ("Berapa lama batas klaim pengeluaran kantor?", ["reimburse30"]),
        ("Berapa tenggat laporan corporate card hilang dan laptop kantor hilang?", ["card_lost", "incident1"]),
        ("Bagaimana persetujuan pelatihan Rp4 juta dan kelayakan promosi jika PIP aktif?", ["training_approval", "promotion_pip"]),
    ], 1):
        case(f"CI{i:02}", "citation", question, facts, notes="CI01 mereproduksi temuan citation kosong Tahap 16A." if i == 1 else "Citation diperiksa terpisah dari jawaban.")

    return {"schema_version": 1, "corpus": "V2", "stage": "16B", "created_at": datetime.now(timezone.utc).isoformat(),
            "rubric": "v2-16b-1", "history_policy": "History fixture tetap; jawaban assistant tidak membocorkan angka gold.",
            "documents": {p.name: {"sha256": digest(p), "pages": len(PAGES[n])} for n, p in FILES.items()},
            "facts": FACTS, "cases": CASES,
            "limitations": ["Rubric lexical berbasis fakta PDF, bukan juri semantik lengkap; semua jawaban disimpan untuk audit.",
                            "Comparison menerima sintesis fakta kedua sisi, tanpa menuntut kalimat literal perbedaan dari PDF.",
                            "Metric tidak menjamin deteksi setiap klaim tambahan di luar gold; review manusia dilaporkan terpisah."]}


if __name__ == "__main__":
    path = ROOT / "evaluation_v2_cases.json"
    dataset = build()
    with path.open("x", encoding="utf-8") as stream:
        json.dump(dataset, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(f"Dataset: {len(CASES)} cases, {len(FACTS)} gold facts | {path}")
