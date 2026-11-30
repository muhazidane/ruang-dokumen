"""Melayani PDF aktif memakai validasi dan registry lifecycle yang sudah ada."""
from fastapi.responses import FileResponse

import document_ingestion as documents


def buka_pdf_aktif(filename):
    # Helper lifecycle menolak path, reserved filename Windows dan non-PDF.
    documents.validasi_nama(filename)
    with documents.UPLOAD_LOCK:
        folder = documents.DOCUMENTS_FOLDER
        if not folder.is_dir():
            raise documents.DocumentError(404, "Folder dokumen tidak ditemukan.")
        collection = documents.collection_tersedia()
        registry = documents.daftar_dokumen(collection)["documents"]
        if not any(item["source_file"].casefold() == filename.casefold() for item in registry):
            raise documents.DocumentError(404, "PDF tidak tersedia sebagai dokumen aktif.")
        # active_document juga memakai target_aman: hanya basename di folder
        # documents, bukan symbolic link atau target di luar folder.
        canonical, target = documents.active_document(folder, collection, filename)
        if not target.is_file():
            raise documents.DocumentError(404, "File PDF dokumen aktif tidak ditemukan.")
        try:
            with target.open("rb") as pdf:
                if pdf.read(5) != b"%PDF-":
                    raise documents.DocumentError(415, "File dokumen bukan PDF yang valid.")
        except FileNotFoundError as error:
            raise documents.DocumentError(404, "File PDF tidak ditemukan.") from error
    # Baca file asli saat request, bukan copy/cache. no-store memastikan URL
    # yang sama mengambil file terbaru sesudah replace, dan 404 sesudah delete.
    return FileResponse(
        target, media_type="application/pdf", filename=canonical,
        content_disposition_type="inline",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
