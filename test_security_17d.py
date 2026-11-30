"""HTTP boundary tests: mocks/temp databases only, no live AI or active writes."""
import asyncio
import json
import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.parse import quote

from fastapi.testclient import TestClient

import api
import security
from document_admin import ADMIN_HEADER, DocumentAdminConfig
import test_document_upload as fixtures


class SecurityHttpTests(unittest.TestCase):
    def setUp(self):
        self.clock = [0.0]
        self.settings = security.SecuritySettings(rate_limit_chat=2, rate_limit_upload=2, rate_limit_replace=2, rate_limit_delete=2)
        for name, value in (("security_settings", self.settings),
                            ("rate_limiter", security.InMemoryRateLimiter(lambda: self.clock[0]))):
            patcher = patch.object(api.app.state, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(api.app)
        self.addCleanup(self.client.close)
        db = MagicMock()
        db.count.return_value = 80
        self.opened = self.patch("api.buka_collection", return_value=db)
        self.rag = self.patch("api.jawab_pertanyaan", return_value={"answer":"Jawaban.", "sources":[]})
        self.admin_token = secrets.token_urlsafe(32)
        self.admin_headers = {ADMIN_HEADER: self.admin_token}
        self.patch("api.app.state.document_admin", new=DocumentAdminConfig(self.admin_token.encode("ascii")))

    def patch(self, target, **kwargs):
        patcher = patch(target, **kwargs)
        result = patcher.start()
        self.addCleanup(patcher.stop)
        return result

    def chat(self, **kwargs):
        return self.client.post("/chat", json={"question":"  Berapa cuti?  ", **kwargs})

    def test_normal_chat_trim_and_budget_pipeline_untouched(self):
        self.assertEqual(self.chat().status_code,200)
        self.assertEqual(self.rag.call_args.args[0],"Berapa cuti?")
        self.assertFalse(self.rag.call_args.kwargs["debug"])

    def test_empty_long_and_history_limits_do_not_call_rag(self):
        self.assertEqual(self.chat(question="  \n").status_code,400)
        self.clock[0] += 60
        response=self.chat(question="x"*(self.settings.chat_max_chars+1))
        self.assertEqual(response.status_code,413)
        self.assertEqual(response.json()["code"],"CHAT_TOO_LONG")
        self.clock[0] += 60
        response=self.chat(history=[{"role":"user","content":"x"}]*25)
        self.assertEqual(response.status_code,422)
        self.opened.assert_not_called()

    def test_char_limit_configurable_and_boundary_accepted(self):
        with patch.object(api.app.state,"security_settings",replace(self.settings,chat_max_chars=4)):
            self.assertEqual(self.chat(question=" abcd ").status_code,200)
            self.assertEqual(self.chat(question="abcde").status_code,413)

    def test_rate_limit_and_reset_retry_after_log_once_no_user_content(self):
        self.assertEqual(self.chat().status_code,200)
        self.assertEqual(self.chat().status_code,200)
        with self.assertLogs(security.logger,level="WARNING") as logs:
            response=self.chat(question="SECRET question")
            again=self.chat()
        self.assertEqual(response.status_code,429)
        self.assertEqual(response.json()["code"],"RATE_LIMITED")
        self.assertEqual(response.headers["retry-after"],"60")
        self.assertEqual(response.headers["x-request-id"],response.json()["request_id"])
        self.assertEqual(len(logs.output),1)
        self.assertNotIn("SECRET",str(logs.output))
        self.assertEqual(again.status_code,429)
        self.clock[0]=60
        self.assertEqual(self.chat().status_code,200)
        self.assertEqual(self.rag.call_count,3)

    def test_untrusted_forwarded_headers_do_not_bypass_peer_limit(self):
        for i in range(2):
            self.assertEqual(self.client.post("/chat",json={"question":"a"},headers={"X-Forwarded-For":f"1.2.3.{i}","X-Request-ID":"untrusted"}).status_code,200)
        self.assertEqual(self.client.post("/chat",json={"question":"a"},headers={"X-Forwarded-For":"9.9.9.9"}).status_code,429)

    def test_repeated_invalid_file_names_do_not_flood_logs(self):
        with self.assertLogs(security.logger,level="WARNING") as logs:
            responses=[self.client.get("/documents/file/%2e%2e%2fSecret.pdf") for _ in range(5)]
        self.assertTrue(all(r.status_code==400 for r in responses))
        self.assertEqual(len(logs.output),1)

    def test_mutation_rates_upload_replace_delete_before_side_effect(self):
        pdf=fixtures.make_pdf(["test"])
        for operation,method,url,target,answer in (
            ("upload","post","/documents/upload","api.ingest_pdf",{"source_file":"X.pdf","chunk_count":1}),
            ("replace","put","/documents/X.pdf","api.replace_document",{"filename":"X.pdf","new_chunk_count":1}),
            ("delete","delete","/documents/X.pdf","api.delete_document",{"filename":"X.pdf","deleted_chunk_count":1})):
            with self.subTest(operation=operation),patch(target,return_value=answer) as action:
                options={"headers":self.admin_headers}
                if method!="delete": options["files"]={"file":("X.pdf",pdf,"application/pdf")}
                responses=[getattr(self.client,method)(url,**options) for _ in range(3)]
                self.assertTrue(all(r.status_code<300 for r in responses[:2]))
                self.assertEqual(responses[2].status_code,429)
                self.assertEqual(action.call_count,2)

    def test_oversized_http_body_stops_before_pipeline_or_multipart(self):
        with patch.object(api.app.state,"security_settings",replace(self.settings,request_max_bytes=64,upload_request_max_bytes=128)),patch("api.ingest_pdf") as ingest:
            self.assertEqual(self.client.post("/chat",content=b"x"*65).status_code,413)
            response=self.client.post("/documents/upload",files={"file":("A.pdf",b"%PDF-"+b"x"*200,"application/pdf")},headers=self.admin_headers)
            self.assertEqual(response.status_code,413)
        ingest.assert_not_called()
        self.opened.assert_not_called()

    def test_validation_errors_never_echo_input_or_secret(self):
        marker="fake-private-key-DO-NOT-ECHO"
        for body in ({"question":{"secret":marker}}, {"question":"a","history":[{"role":"system","content":marker}]}):
            with self.assertLogs(security.logger) as logs:
                response=self.client.post("/chat",json=body)
            self.assertEqual(response.status_code,422)
            self.assertEqual(response.json()["code"],"INVALID_REQUEST")
            self.assertNotIn(marker,response.text+str(logs.output))
        self.opened.assert_not_called()

    def test_malformed_json_non_json_and_null_are_safe(self):
        for content in ('{"question":', 'null', 'not json'):
            self.clock[0]+=60
            response=self.client.post("/chat",content=content,headers={"content-type":"application/json"})
            self.assertEqual(response.status_code,422)
            self.assertNotIn("input",response.text)
        self.opened.assert_not_called()

    def test_unknown_fields_and_malformed_multipart_are_safe(self):
        marker="private-secret-marker"
        response=self.chat(unrecognized=marker)
        self.assertEqual(response.status_code,422)
        self.assertNotIn(marker,response.text)
        response=self.client.post("/documents/upload",content=b"not a multipart body",headers={**self.admin_headers,"Content-Type":"multipart/form-data"})
        self.assertEqual(response.status_code,400)
        self.assertNotIn("Traceback",response.text)

    def test_file_dependency_failure_masks_raw_detail_and_logs_safe_type(self):
        from document_ingestion import DocumentError
        with patch("api.buka_pdf_aktif",side_effect=DocumentError(503,"Traceback C:/private secret")),self.assertLogs(api.logger) as logs:
            response=self.client.get("/documents/file/A.pdf")
        self.assertEqual(response.status_code,503)
        self.assertNotIn("private",response.text+str(logs.output))
        self.assertIn(response.json()["request_id"],str(logs.output))

    def test_safe_unexpected_exception_and_known_dependency_logs(self):
        for error in (RuntimeError("Traceback C:/private OPENAI_API_KEY=secret-token"),ValueError("secret-token entire context")):
            self.clock[0]+=60
            self.rag.side_effect=error
            with self.assertLogs(security.logger) as logs:
                response=self.chat()
            self.assertIn(response.status_code,(500,502))
            self.assertNotIn("secret-token",response.text+str(logs.output))
            self.assertNotIn("Traceback",response.text)
            self.assertIn(type(error).__name__,str(logs.output))
            self.assertIn(response.json()["request_id"],str(logs.output))

    def test_cors_allowed_preflight_and_security_error(self):
        origin=self.settings.allowed_origins[0]
        response=self.client.options("/chat",headers={"Origin":origin,"Access-Control-Request-Method":"POST","Access-Control-Request-Headers":"Content-Type"})
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers["access-control-allow-origin"],origin)
        self.assertNotIn("access-control-allow-credentials",response.headers)
        for _ in range(2):self.chat()
        response=self.client.post("/chat",json={"question":"a"},headers={"Origin":origin})
        self.assertEqual(response.status_code,429)
        self.assertEqual(response.headers["access-control-allow-origin"],origin)

    def test_disallowed_cors_and_simple_multipart_cannot_mutate(self):
        origin="https://untrusted.invalid"
        response=self.client.get("/health",headers={"Origin":origin})
        self.assertNotIn("access-control-allow-origin",response.headers)
        self.assertEqual(self.client.options("/chat",headers={"Origin":origin,"Access-Control-Request-Method":"POST"}).status_code,400)
        with patch("api.ingest_pdf") as ingest:
            response=self.client.post("/documents/upload",files={"file":("A.pdf",b"%PDF-","application/pdf")},headers={"Origin":origin})
        self.assertEqual(response.status_code,403)
        self.assertNotIn("access-control-allow-origin",response.headers)
        ingest.assert_not_called()

    def test_security_headers_health_frontend_assets_error_and_preflight(self):
        for url in ("/health","/","/static/app.js","/not-found"):
            response=self.client.get(url)
            self.assertEqual(response.headers["x-content-type-options"],"nosniff")
            self.assertEqual(response.headers["referrer-policy"],"no-referrer")
            self.assertEqual(response.headers["x-frame-options"],"SAMEORIGIN")
            self.assertIn("frame-ancestors 'self'",response.headers["content-security-policy"])
        self.assertIn("script-src 'self'",self.client.get("/").headers["content-security-policy"])
        self.assertEqual(self.client.get("/health").json(),{"status":"ok"})
        self.assertEqual(self.client.get("/.env").status_code,404)
        self.assertEqual(self.client.get("/static/../.env").status_code,404)


class DocumentSecurityTests(unittest.TestCase):
    setUp=fixtures.DocumentUploadTests.setUp
    old_fingerprint=fixtures.DocumentUploadTests.old_fingerprint
    upload=fixtures.DocumentUploadTests.upload

    def test_file_serving_and_mutations_reject_traversal_variants(self):
        secret=fixtures.make_pdf(["Private outside document folder"])
        (self.root/"Secret.pdf").write_bytes(secret)
        names=("../Secret.pdf", "..\\Secret.pdf", "/Secret.pdf", "C:\\Secret.pdf", "C:/Secret.pdf", "\\\\host\\Secret.pdf", "%2e%2e%2fSecret.pdf", "..%255cSecret.pdf", "a\x00.pdf")
        before=self.old_fingerprint()
        for name in names:
            encoded=quote(name,safe="")
            for method,url in (("get",f"/documents/file/{encoded}"),("delete",f"/documents/{encoded}"),("put",f"/documents/{encoded}")):
                with self.subTest(name=name,method=method):
                    options={"files":{"file":("X.pdf",self.pdf,"application/pdf")}} if method=="put" else {}
                    response=getattr(self.client,method)(url,**options)
                    self.assertIn(response.status_code,(400,404,415))
                    self.assertNotEqual(response.content,secret)
        self.assertEqual(self.old_fingerprint(),before)
        self.assertEqual((self.root/"Secret.pdf").read_bytes(),secret)
        self.embed.assert_not_called()

    def test_backend_file_cap_cannot_be_bypassed_and_pdf_range_still_works(self):
        with patch("document_ingestion.MAX_PDF_BYTES",128):
            self.assertEqual(self.upload().status_code,413)
        self.assertEqual(self.old_fingerprint(),self.before)
        response=self.client.get("/documents/file/Lama.pdf",headers={"Range":"bytes=0-4"})
        self.assertEqual(response.status_code,206)
        self.assertEqual(response.content,b"%PDF-")
        self.assertEqual(response.headers["content-type"],"application/pdf")
        self.assertEqual(response.headers["x-frame-options"],"SAMEORIGIN")
        self.assertEqual(self.client.get("/documents/file/Unknown.pdf").status_code,404)
        self.assertEqual(self.client.get("/documents/file/main.py").status_code,415)


class LimiterConfigTests(unittest.TestCase):
    def test_window_clock_keys_capacity_and_atomic_concurrency(self):
        clock=[0.0];limiter=security.InMemoryRateLimiter(lambda:clock[0])
        with ThreadPoolExecutor(max_workers=8) as pool:
            results=list(pool.map(lambda _:limiter.check(("peer","chat"),3,60,2)[0],range(20)))
        self.assertEqual(sum(results),3)
        self.assertTrue(limiter.check(("other","chat"),3,60,2)[0])
        self.assertFalse(limiter.check(("third","chat"),3,60,2)[0])
        clock[0]=60
        self.assertTrue(limiter.check(("third","chat"),3,60,2)[0])
        self.assertLessEqual(len(limiter.entries),2)

    def test_configuration_centralized_and_invalid_values_fail_closed(self):
        with patch.dict(os.environ,{"CHAT_MAX_CHARS":"100","RATE_LIMIT_CHAT":"3","ALLOWED_ORIGINS":"http://localhost:9000"},clear=True):
            config=security.SecuritySettings.from_environment()
        self.assertEqual(config.chat_max_chars,100)
        self.assertEqual(config.rate_limit_chat,3)
        self.assertEqual(config.allowed_origins,("http://localhost:9000",))
        for name,value in (("RATE_LIMIT_CHAT","0"),("CHAT_MAX_CHARS","private-secret"),("ALLOWED_ORIGINS","*"),("ALLOWED_ORIGINS","https://user:pass@host"),("ALLOWED_ORIGINS","http://localhost:8000/path")):
            with self.subTest(name=name,value=value),patch.dict(os.environ,{name:value},clear=True):
                with self.assertRaises(ValueError) as caught:security.SecuritySettings.from_environment()
                self.assertNotIn("private-secret",str(caught.exception))

    def test_secret_not_in_frontend_and_env_is_ignored(self):
        root=Path(__file__).resolve().parent
        self.assertIn(".env",(root/".gitignore").read_text().splitlines())
        for p in (root/"frontend").iterdir():
            if p.is_file():
                content=p.read_text(encoding="utf-8")
                self.assertNotIn("OPENAI_API_KEY",content)
                self.assertNotIn("sk-proj-",content)


class BodyStreamTests(unittest.IsolatedAsyncioTestCase):
    async def request(self, chunks, headers=None, delay=False):
        called=[];sent=[]
        async def app(scope,receive,send):
            called.append(True)
            await security.JSONResponse({"ok":True})(scope,receive,send)
        settings=security.SecuritySettings(request_max_bytes=8,body_timeout_seconds=0.01)
        middleware=security.BasicSecurityMiddleware(app,SimpleNamespace(security_settings=settings,rate_limiter=security.InMemoryRateLimiter()))
        events=iter(chunks)
        async def receive():
            if delay:await asyncio.sleep(1)
            return next(events)
        async def send(message):sent.append(message)
        scope={"type":"http","method":"POST","path":"/chat","headers":headers or [],"client":("1.2.3.4",123),"state":{}}
        await middleware(scope,receive,send)
        return sent,called

    async def test_chunked_oversize_without_content_length_or_with_false_length(self):
        for headers in ([],[(b"content-length",b"2")]):
            sent,called=await self.request([{"type":"http.request","body":b"12345","more_body":True},{"type":"http.request","body":b"6789","more_body":False}],headers)
            self.assertEqual(sent[0]["status"],413)
            self.assertFalse(called)

    async def test_invalid_content_length_and_small_mismatch(self):
        for headers in ([(b"content-length",b"x")],[(b"content-length",b"1"),(b"content-length",b"1")],[(b"content-length",b"4")]):
            sent,called=await self.request([{"type":"http.request","body":b"x"}],headers)
            self.assertEqual(sent[0]["status"],400)
            self.assertFalse(called)

    async def test_timeout_and_disconnect_do_not_start_pipeline(self):
        sent,called=await self.request([],delay=True)
        self.assertEqual(sent[0]["status"],408)
        self.assertFalse(called)
        sent,called=await self.request([{"type":"http.disconnect"}])
        self.assertEqual(sent,[])
        self.assertFalse(called)


if __name__ == "__main__":
    unittest.main()
