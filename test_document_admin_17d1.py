"""Admin HTTP authorization: generated test credentials and temporary corpus."""
import asyncio
import os
import secrets
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

import api
import document_admin as admin
import security
import test_document_upload as fixtures


class DocumentAdminTests(unittest.TestCase):
    setUp = fixtures.DocumentUploadTests.setUp
    old_fingerprint = fixtures.DocumentUploadTests.old_fingerprint

    def public_client(self):
        client=TestClient(api.app)
        self.addCleanup(client.close)
        return client

    def mutate(self, client, operation, token=None, **kwargs):
        headers={} if token is None else {admin.ADMIN_HEADER:token}
        if operation=="upload":
            return client.post("/documents/upload",files={"file":("New.pdf",self.pdf,"application/pdf")},headers=headers,**kwargs)
        if operation=="replace":
            return client.put("/documents/Lama.pdf",files={"file":("Replacement.pdf",self.pdf,"application/pdf")},headers=headers,**kwargs)
        return client.delete("/documents/Lama.pdf",headers=headers,**kwargs)

    def assert_denials(self, operation):
        client=self.public_client()
        wrong=secrets.token_urlsafe(32)
        with self.assertLogs(security.logger) as logs:
            responses=[self.mutate(client,operation,token) for token in (None,wrong)]
        for response in responses:
            self.assertEqual(response.status_code,403)
            self.assertEqual(response.json()["code"],"DOCUMENT_ADMIN_REQUIRED")
            self.assertEqual(response.json()["detail"],admin.ADMIN_PERMISSION_MESSAGE)
            self.assertEqual(response.headers["x-request-id"],response.json()["request_id"])
            self.assertNotIn(self.admin_token,response.text)
            self.assertNotIn(wrong,response.text)
        self.assertNotIn(self.admin_token,str(logs.output))
        self.assertNotIn(wrong,str(logs.output))
        self.assertEqual(self.old_fingerprint(),self.before)
        self.assertEqual((self.folder/"Lama.pdf").read_bytes(),self.old_pdf)
        self.assertFalse((self.folder/"New.pdf").exists())
        self.embed.assert_not_called()

    def test_upload_missing_and_wrong_denied(self):
        self.assert_denials("upload")

    def test_replace_missing_and_wrong_denied(self):
        self.assert_denials("replace")

    def test_delete_missing_and_wrong_denied(self):
        self.assert_denials("delete")

    def test_correct_upload_indexes_new_file_only(self):
        response=self.mutate(self.public_client(),"upload",self.admin_token)
        self.assertEqual(response.status_code,201)
        self.assertTrue((self.folder/"New.pdf").is_file())
        self.assertTrue(self.collection.get(where={"source_file":"New.pdf"})["ids"])
        self.assertEqual(self.old_fingerprint(),self.before)

    def test_correct_replace_uses_existing_identity_and_latest_pdf(self):
        response=self.mutate(self.public_client(),"replace",self.admin_token)
        self.assertEqual(response.status_code,200)
        self.assertEqual((self.folder/"Lama.pdf").read_bytes(),self.pdf)
        self.assertFalse((self.folder/"Replacement.pdf").exists())

    def test_correct_delete_removes_temporary_file_and_records(self):
        response=self.mutate(self.public_client(),"delete",self.admin_token)
        self.assertEqual(response.status_code,200)
        self.assertFalse((self.folder/"Lama.pdf").exists())
        self.assertEqual(self.collection.count(),0)

    def test_unconfigured_secret_disables_all_mutations_uniformly(self):
        with patch.object(api.app.state,"document_admin",admin.DocumentAdminConfig()):
            for operation in ("upload","replace","delete"):
                response=self.mutate(self.public_client(),operation,self.admin_token)
                self.assertEqual(response.status_code,403)
                self.assertEqual(response.json()["detail"],admin.ADMIN_PERMISSION_MESSAGE)
        self.assertEqual(self.old_fingerprint(),self.before)
        self.embed.assert_not_called()

    def test_all_read_endpoints_chat_health_remain_public_even_if_unconfigured(self):
        client=self.public_client()
        self.assertNotIn(admin.ADMIN_HEADER,client.headers)
        with patch.object(api.app.state,"document_admin",admin.DocumentAdminConfig()),patch("api.buka_collection",return_value=self.collection),patch("api.jawab_pertanyaan",return_value={"answer":"Jawaban.","sources":[]}) as rag:
            for path in ("/health","/documents","/documents/file/Lama.pdf","/"):
                response=client.get(path)
                self.assertEqual(response.status_code,200)
                self.assertNotIn(self.admin_token,response.text)
            response=client.post("/chat",json={"question":"Berapa cuti?"})
            self.assertEqual(response.status_code,200)
            rag.assert_called_once()
        self.embed.assert_not_called()

    def test_query_form_or_bearer_cannot_substitute_for_custom_header(self):
        client=self.public_client()
        responses=[client.post("/documents/upload",params={"token":self.admin_token},files={"file":("New.pdf",self.pdf,"application/pdf")}),
                   client.post("/documents/upload",data={"X-Admin-Token":self.admin_token},files={"file":("New.pdf",self.pdf,"application/pdf")}),
                   client.delete("/documents/Lama.pdf",headers={"Authorization":"Bearer "+self.admin_token})]
        self.assertTrue(all(r.status_code==403 for r in responses))
        self.assertTrue(all(self.admin_token not in r.text for r in responses))
        self.embed.assert_not_called()

    def test_duplicate_and_oversized_header_denied_without_disclosure(self):
        client=self.public_client()
        for headers in ([(admin.ADMIN_HEADER,self.admin_token),(admin.ADMIN_HEADER,self.admin_token)],
                        {admin.ADMIN_HEADER:"x"*(admin.MAX_TOKEN_BYTES+1)}):
            response=client.delete("/documents/Lama.pdf",headers=headers)
            self.assertEqual(response.status_code,403)
            self.assertNotIn(self.admin_token,response.text)

    def test_cors_admin_header_allowed_only_for_allowed_origin(self):
        client=self.public_client()
        origin=api.app.state.security_settings.allowed_origins[0]
        headers={"Origin":origin,"Access-Control-Request-Method":"POST","Access-Control-Request-Headers":"X-Admin-Token,Content-Type"}
        response=client.options("/documents/upload",headers=headers)
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers["access-control-allow-origin"],origin)
        self.assertIn("x-admin-token",response.headers["access-control-allow-headers"].lower())
        self.assertNotIn("access-control-allow-credentials",response.headers)
        headers["Origin"]="https://untrusted.invalid"
        response=client.options("/documents/upload",headers=headers)
        self.assertEqual(response.status_code,400)
        self.assertNotIn("access-control-allow-origin",response.headers)
        response=client.delete("/documents/Lama.pdf",headers={admin.ADMIN_HEADER:self.admin_token,"Origin":headers["Origin"]})
        self.assertEqual(response.status_code,403)
        self.assertEqual(response.json()["code"],"ORIGIN_NOT_ALLOWED")
        self.assertEqual(self.old_fingerprint(),self.before)

    def test_rate_limits_still_apply_after_successful_authorization(self):
        settings=replace(api.app.state.security_settings,rate_limit_delete=1)
        with patch.object(api.app.state,"security_settings",settings),patch("api.delete_document",return_value={"filename":"Lama.pdf","deleted_chunk_count":1}) as deleted:
            first=self.mutate(self.public_client(),"delete",self.admin_token)
            second=self.mutate(self.public_client(),"delete",self.admin_token)
        self.assertEqual(first.status_code,200)
        self.assertEqual(second.status_code,429)
        self.assertEqual(deleted.call_count,1)

    def test_authorized_traversal_remains_rejected(self):
        response=self.client.delete("/documents/%2e%2e%2fSecret.pdf")
        self.assertEqual(response.status_code,400)
        response=self.client.put("/documents/C%3A%5CSecret.pdf",files={"file":("X.pdf",self.pdf,"application/pdf")})
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.old_fingerprint(),self.before)
        self.embed.assert_not_called()

    def test_success_logs_responses_and_public_assets_never_include_secret(self):
        with self.assertLogs(security.logger,level="INFO") as logs:
            response=self.mutate(self.public_client(),"upload",self.admin_token)
        self.assertEqual(response.status_code,201)
        self.assertNotIn(self.admin_token,str(logs.output)+response.text)
        self.assertNotIn(self.admin_token,repr(api.app.state.document_admin))
        for path in ("/","/static/documents.js","/openapi.json","/documents"):
            self.assertNotIn(self.admin_token,self.public_client().get(path).text)


class AdminConfigTests(unittest.TestCase):
    def test_environment_loading_missing_blank_and_invalid_without_echo(self):
        for value in ("","  "):
            with patch.dict(os.environ,{"DOCUMENT_ADMIN_TOKEN":value},clear=True):
                with self.assertRaises(admin.DocumentAdminDenied):
                    admin.require_document_admin(admin.DocumentAdminConfig.from_environment(),[b"anything"])
        secret=secrets.token_urlsafe(32)
        with patch.dict(os.environ,{"DOCUMENT_ADMIN_TOKEN":secret},clear=True):
            config=admin.DocumentAdminConfig.from_environment()
            admin.require_document_admin(config,[secret.encode("ascii")])
            self.assertNotIn(secret,repr(config))
        invalid="invalid whitespace secret"
        with patch.dict(os.environ,{"DOCUMENT_ADMIN_TOKEN":invalid},clear=True):
            with self.assertRaises(ValueError) as caught:admin.DocumentAdminConfig.from_environment()
        self.assertNotIn(invalid,str(caught.exception))

    def test_comparison_uses_standard_library_compare_digest(self):
        secret=secrets.token_urlsafe(32).encode("ascii")
        config=admin.DocumentAdminConfig(secret)
        with patch.object(admin.hmac,"compare_digest",wraps=admin.hmac.compare_digest) as compare:
            admin.require_document_admin(config,[secret])
        compare.assert_called_once_with(secret,secret)


class AdminEarlyGateTests(unittest.IsolatedAsyncioTestCase):
    async def test_unauthorized_request_never_reads_body_or_calls_app(self):
        called=[];sent=[]
        async def app(scope,receive,send):called.append(True)
        async def receive():self.fail("Unauthorized request body must not be read")
        async def send(message):sent.append(message)
        state=SimpleNamespace(security_settings=security.SecuritySettings(),rate_limiter=security.InMemoryRateLimiter(),document_admin=admin.DocumentAdminConfig())
        middleware=security.BasicSecurityMiddleware(app,state)
        scope={"type":"http","method":"POST","path":"/documents/upload","headers":[],"state":{},"client":("peer",1)}
        await middleware(scope,receive,send)
        self.assertEqual(sent[0]["status"],403)
        self.assertFalse(called)


if __name__=="__main__":
    unittest.main()
