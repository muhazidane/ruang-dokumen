from pathlib import Path

from pypdf import PdfReader
from runtime_config import RUNTIME_CONFIG


# Cari documents di sebelah script ini, meskipun dijalankan dari folder lain.
DOCUMENTS_FOLDER = RUNTIME_CONFIG.documents_dir


def cari_pdf(folder=DOCUMENTS_FOLDER):
    if not folder.is_dir():
        print(f"Folder documents tidak ditemukan: {folder}")
        return []

    try:
        # Urutkan nama file dan terima ekstensi .pdf maupun .PDF.
        daftar_pdf = sorted(
            file for file in folder.iterdir()
            if file.is_file() and file.suffix.lower() == ".pdf"
        )
    except OSError as error:
        print(f"Folder documents gagal diakses: {error}")
        return []

    if not daftar_pdf:
        print("Tidak ada file PDF di folder documents.")
    return daftar_pdf


def baca_pdf(file_pdf):
    # Kembalikan satu teks per halaman agar batas halaman tetap terjaga.
    teks_halaman = []
    # Mode rb membuka PDF sebagai data biner; with menutup file otomatis.
    with file_pdf.open("rb") as file:
        reader = PdfReader(file)
        for halaman in reader.pages:
            teks_halaman.append(halaman.extract_text() or "")
    return teks_halaman


def main():
    daftar_pdf = cari_pdf()
    if not daftar_pdf:
        return

    jumlah_pdf = 0
    total_halaman = 0

    for file_pdf in daftar_pdf:
        print("\n" + "=" * 60)
        print(f"Nama file: {file_pdf.name}")

        try:
            teks_halaman = baca_pdf(file_pdf)
        except Exception as error:
            # PDF yang bermasalah dilewati agar file berikutnya tetap dibaca.
            print(f"Gagal membaca PDF: {error}")
            continue

        jumlah_halaman = len(teks_halaman)
        print(f"Jumlah halaman: {jumlah_halaman}")
        for nomor, teks in enumerate(teks_halaman, start=1):
            print(f"\n--- Halaman {nomor} dari {jumlah_halaman} ---")
            print(teks.strip() or "[Tidak ada teks yang dapat diekstrak.]")

        # Hitung hanya PDF yang seluruh halamannya selesai dibaca tanpa error.
        jumlah_pdf += 1
        total_halaman += jumlah_halaman

    print("\n" + "=" * 60)
    print("Ringkasan hasil baca")
    print(f"PDF berhasil dibaca: {jumlah_pdf} dari {len(daftar_pdf)}")
    print(f"Total halaman berhasil dibaca: {total_halaman}")


if __name__ == "__main__":
    main()
