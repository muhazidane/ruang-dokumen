"""17C reliability tests: temporary PDF/Chroma only; embeddings are mocked."""
import unittest
from unittest.mock import patch
from urllib.error import URLError

import api
import document_ingestion as ingestion
import test_document_upload as fixtures
import test_document_lifecycle as lifecycle


class DocumentExperienceTests(unittest.TestCase):
    setUp = fixtures.DocumentUploadTests.setUp
    old_fingerprint = fixtures.DocumentUploadTests.old_fingerprint
    upload = fixtures.DocumentUploadTests.upload
    assert_clean = fixtures.DocumentUploadTests.assert_clean
    capture = lifecycle.DocumentLifecycleTests.capture
    replace = lifecycle.DocumentLifecycleTests.replace

    def test_size_limit_is_backend_source_of_truth_and_oversize_cleans_staging(self):
        with patch.object(ingestion, "MAX_PDF_BYTES", 128):
            self.assertEqual(self.client.get("/documents").json()["upload_limit_bytes"], 128)
            response = self.upload()
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json()["code"], "PDF_TOO_LARGE")
        self.assert_clean()
        self.assertFalse(any(p.name.startswith(".ingest-") for p in self.folder.iterdir()))
        self.embed.assert_not_called()

    def test_corrupt_no_text_and_empty_have_safe_errors_and_no_records(self):
        for content, code, status in ((b"%PDF-1.7\ncorrupt", "PDF_UNREADABLE", 422),
                                      (fixtures.make_pdf(["", " "]), "PDF_NO_TEXT", 422), (b"", "DOCUMENT_VALIDATION_ERROR", 400)):
            response = self.upload(data=content)
            self.assertEqual(response.status_code, status)
            self.assertEqual(response.json()["code"], code)
            self.assertNotIn("Traceback", response.text)
            self.assert_clean()
        self.embed.assert_not_called()

    def test_duplicate_has_explicit_code_without_overwrite(self):
        before = self.capture()
        response = self.upload("LAMA.PDF")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "DOCUMENT_EXISTS")
        self.assertEqual(self.capture(), before)
        self.embed.assert_not_called()

    def test_dependency_failure_has_safe_contract_and_correlated_logs(self):
        self.embed.side_effect = URLError("private internal address")
        with self.assertLogs(api.logger) as logs:
            response = self.upload()
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"], "Layanan AI sedang tidak tersedia.")
        self.assertEqual(response.headers["x-request-id"], response.json()["request_id"])
        self.assertIn(response.json()["request_id"], logs.output[0])
        self.assertIn("URLError", logs.output[0])
        self.assertNotIn("private internal address", response.text)
        self.assert_clean()

    def test_chunk_failure_and_internal_exception_do_not_leak_or_write(self):
        marker = "private/path extracted-PDF-content credential-vector"
        with patch.object(ingestion, "chunk_halaman", side_effect=RuntimeError(marker)), self.assertLogs(api.logger) as logs:
            response = self.upload()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn(marker, response.text)
        self.assertNotIn(marker, "\n".join(logs.output))
        self.assert_clean()
        self.embed.assert_not_called()

    def test_http_boundary_masks_unexpected_document_error_body(self):
        with patch("api.ingest_pdf", side_effect=ingestion.DocumentError(500, "Traceback C:/secret Chroma vector")), self.assertLogs(api.logger):
            response = self.upload()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("secret", response.text)
        self.assertNotIn("Chroma", response.text)
        self.assert_clean()

    def test_replace_corrupt_or_no_text_preserves_existing_pdf_vectors_and_catalog(self):
        before = self.capture()
        for content in (b"%PDF-1.7\ncorrupt", fixtures.make_pdf([""])):
            response = self.replace(content)
            self.assertEqual(response.status_code, 422)
            self.assertEqual(self.capture(), before)
            self.assertEqual(self.client.get("/documents").json()["documents"][0]["source_file"], "Lama.pdf")
        self.embed.assert_not_called()

    def test_success_logging_has_operation_id_without_pdf_contents(self):
        with self.assertLogs(api.logger, level="INFO") as logs:
            response = self.upload()
        self.assertEqual(response.status_code, 201)
        self.assertIn("operation=upload result=success", "\n".join(logs.output))
        self.assertIn(response.headers["x-request-id"], "\n".join(logs.output))
        self.assertNotIn("Kebijakan untuk dokumen baru", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
