import re

from pdf_reader import baca_pdf, cari_pdf


CHUNK_SIZE = 900                 # target, bukan pemotongan tepat pada karakter ini
SOFT_MAX = 1200                  # paragraph/sentence boleh melewati target
MIN_CHUNK_SIZE = 250             # upayakan gabungkan tail pendek dalam section
CHUNK_OVERLAP = 160              # batas panjang SATU kalimat overlap, bukan slice


def _numbered_heading(line):
    return (len(line) <= 100 and not re.search(r"[.!?]$", line)
            and bool(re.match(r"^\d+\.(?:\d+\.?\s+|\s+)\S", line)))


def _plain_heading(line):
    words = line.split()
    connectors = {"dan", "atau", "vs", "di", "ke", "dari", "untuk", "dengan", "&", "/"}
    return (0 < len(words) <= 9 and len(line) <= 85 and not re.search(r"[.!?:;]$", line)
            and not re.search(r"\d", line) and all(word in connectors or word[0].isupper() for word in words))


def _sections(text):
    """Numbered section adalah batas kuat; heading tanpa nomor menjadi subjudul.

    Preface/heading induk tanpa isi ditempel ke section pertama, sehingga header
    PDF tidak menjadi chunk sendiri. Semua teks dipertahankan; tidak ada
    inheritance antarhalaman atau heading yang dibuat dari nama file.
    """
    lines = [line.strip() for line in text.splitlines()]
    numbered = any(_numbered_heading(line) for line in lines)
    groups, title, body, has_body = [], "", [], False
    for line in lines:
        heading = _numbered_heading(line) or (not numbered and _plain_heading(line))
        if heading:
            # Nomor heading induk diikuti subheading tanpa isi bukan section kosong.
            if title and has_body:
                groups.append((title, body))
                body = []
            title = line
            has_body = False
        elif line and title:
            has_body = True
        body.append(line)
    if any(line for line in body):
        groups.append((title, body))
    return groups


def _paragraphs(lines):
    paragraphs, current = [], []
    def flush():
        if current:
            paragraphs.append(" ".join(current))
            current.clear()
    for line in lines:
        if not line:
            flush()
            continue
        bullet = bool(re.match(r"^[\u2022\u25cf\u25aa\ufffd*\-]\s", line))
        if bullet or _numbered_heading(line) or _plain_heading(line):
            flush()
        current.append(line)
    flush()
    # Jangan meninggalkan heading tanpa kalimat/body pada ujung chunk.
    combined, pending = [], ""
    for paragraph in paragraphs:
        if _numbered_heading(paragraph) or _plain_heading(paragraph):
            pending = (pending + " " + paragraph).strip()
        else:
            combined.append((pending + " " + paragraph).strip())
            pending = ""
    if pending:
        if combined:
            combined[-1] += " " + pending
        else:
            combined.append(pending)
    return combined


def _sentences(text):
    # Tidak memecah nominal seperti Rp1.000.000 karena tak ada whitespace.
    return re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\u2022\ufffd*\-])", text)


def _split_large(paragraph, maximum):
    if len(paragraph) <= maximum:
        return [paragraph]
    units = []
    for sentence in _sentences(paragraph):
        if len(sentence) <= maximum:
            units.append(sentence)
            continue
        # Hanya untuk kalimat yang sendiri melebihi soft maximum: batas kata.
        current = ""
        for word in sentence.split():
            if current and len(current) + 1 + len(word) > maximum:
                units.append(current)
                current = ""
            # Token tunggal patologis boleh melebihi soft cap; tidak dipotong.
            current = (current + " " + word).strip()
        if current:
            units.append(current)
    return units


def _pack(paragraphs, target, maximum, overlap):
    units = [part for paragraph in paragraphs for part in _split_large(paragraph, maximum)]
    result, current = [], []
    def length(parts):
        return len("\n\n".join(parts))
    for index, unit in enumerate(units):
        remaining = length(units[index:])
        overflow = current and length(current + [unit]) > maximum
        enough = length(current) >= target and remaining > MIN_CHUNK_SIZE
        if overflow or enough:
            # Main rule + exception yang langsung bersebelahan dapat dipindah
            # bersama, daripada meninggalkan exception tanpa rule.
            exception = re.match(r"^(?:pengecualian|catatan pengecualian|kecuali|namun|akan tetapi)\b", unit, re.I)
            moved = current.pop() if exception and len(current) > 1 and length([current[-1], unit]) <= maximum else None
            previous = "\n\n".join(current)
            result.append(previous)
            last = _sentences(current[-1])[-1] if current else ""
            carry = last if overlap and len(last) <= overlap and len(last) < len(previous) / 2 and re.search(r"[.!?]$", last) else ""
            current = [moved] if moved else ([carry] if carry and length([carry, unit]) <= maximum else [])
        current.append(unit)
    if current:
        result.append("\n\n".join(current))
    return result


def chunk_halaman(teks, nama_file, nomor_halaman,
                  chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP):
    if chunk_size <= 0 or not 0 <= chunk_overlap < chunk_size:
        raise ValueError("Ukuran chunk harus positif dan overlap antara 0 sampai ukuran chunk - 1.")

    maximum = max(chunk_size, round(chunk_size * SOFT_MAX / CHUNK_SIZE))
    daftar_chunk = []
    for title, lines in _sections(teks):
        for text in _pack(_paragraphs(lines), chunk_size, maximum, chunk_overlap):
            if text.strip():
                daftar_chunk.append({"nama_file": nama_file, "nomor_halaman": nomor_halaman,
                                     "nomor_chunk": len(daftar_chunk) + 1, "teks": text,
                                     "section_title": title})
    return daftar_chunk


def metadata_chunk(chunk):
    return {"source_file": chunk["nama_file"], "page_number": chunk["nomor_halaman"],
            "chunk_number": chunk["nomor_chunk"], "section_title": chunk.get("section_title") or ""}


def main():
    daftar_pdf = cari_pdf()
    if not daftar_pdf:
        return

    jumlah_pdf = 0
    total_halaman = 0
    semua_chunk = []  # Hasil disimpan dalam memori selama program berjalan.

    for file_pdf in daftar_pdf:
        print("\n" + "=" * 60)
        print(f"Nama PDF: {file_pdf.name}")
        try:
            teks_halaman = baca_pdf(file_pdf)
        except Exception as error:
            print(f"Gagal membaca PDF: {error}")
            continue

        # Setiap halaman diproses sendiri; teks antarhalaman tidak digabung.
        for nomor_halaman, teks in enumerate(teks_halaman, start=1):
            chunks = chunk_halaman(teks, file_pdf.name, nomor_halaman)
            semua_chunk.extend(chunks)

            if not chunks:
                print(f"\n--- Halaman {nomor_halaman}: tidak ada teks, tidak dibuat chunk ---")

            for chunk in chunks:
                print(f"\nPDF: {chunk['nama_file']}")
                print(f"--- Halaman {chunk['nomor_halaman']} | Chunk {chunk['nomor_chunk']} ---")
                print(f"Panjang chunk: {len(chunk['teks'])} karakter")
                print(f"Section: {chunk['section_title'] or '(tidak dikenali)'}")
                print(chunk["teks"])

        jumlah_pdf += 1
        total_halaman += len(teks_halaman)

    print("\n" + "=" * 60)
    print("Ringkasan chunking")
    print(f"PDF diproses: {jumlah_pdf} dari {len(daftar_pdf)}")
    print(f"Total halaman: {total_halaman}")
    print(f"Total chunk: {len(semua_chunk)}")


if __name__ == "__main__":
    main()
