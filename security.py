"""HTTP safeguards for a local, single-process demo; no RAG/model changes."""
import asyncio
import logging
import math
import os
import tempfile
import time
from dataclasses import dataclass
from threading import Lock
from urllib.parse import urlsplit
from uuid import uuid4
from backend_diagnostics import (ACTIVE_TRACE, REQUEST_ID, ChatDiagnosticTrace,
                                 event, mark_failure)
from time import perf_counter

from starlette.datastructures import MutableHeaders
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from document_ingestion import MAX_PDF_BYTES
from document_admin import (ADMIN_HEADER, ADMIN_PERMISSION_MESSAGE, DocumentAdminConfig,
                            DocumentAdminDenied, require_document_admin)


logger = logging.getLogger("uvicorn.error")
RATE_MESSAGE = "Terlalu banyak permintaan. Silakan tunggu sebentar dan coba lagi."
LONG_MESSAGE = "Pesan terlalu panjang. Silakan ringkas pertanyaan Anda."
INVALID_MESSAGE = "Permintaan tidak valid. Periksa isian Anda dan coba lagi."


@dataclass(frozen=True)
class SecuritySettings:
    chat_max_chars: int = 4000
    history_max_messages: int = 24
    request_max_bytes: int = 128 * 1024
    upload_request_max_bytes: int = MAX_PDF_BYTES + 64 * 1024
    body_timeout_seconds: int = 30
    rate_window_seconds: int = 60
    rate_limit_chat: int = 20
    rate_limit_upload: int = 5
    rate_limit_replace: int = 5
    rate_limit_delete: int = 10
    rate_max_keys: int = 4096
    allowed_origins: tuple = ("http://localhost:8000", "http://127.0.0.1:8000")

    @classmethod
    def from_environment(cls):
        defaults = cls()
        values = {}
        for name in cls.__dataclass_fields__:
            if name == "allowed_origins":
                continue
            raw = os.getenv(name.upper(), str(getattr(defaults, name)))
            try:
                value = int(raw)
            except ValueError:
                raise ValueError(f"Konfigurasi {name.upper()} harus bilangan bulat positif.") from None
            if not 1 <= value <= 1024 * 1024 * 1024:
                raise ValueError(f"Konfigurasi {name.upper()} di luar batas yang diizinkan.")
            values[name] = value
        origins = tuple(x.strip() for x in os.getenv("ALLOWED_ORIGINS", ",".join(defaults.allowed_origins)).split(",") if x.strip())
        for origin in origins:
            try:
                parsed = urlsplit(origin)
                valid = (parsed.scheme in ("http", "https") and parsed.hostname and parsed.port != 0
                         and not parsed.username and not parsed.password and not parsed.path
                         and not parsed.query and not parsed.fragment and "*" not in origin)
            except ValueError:
                valid = False
            if not valid:
                raise ValueError("ALLOWED_ORIGINS harus berisi origin HTTP/HTTPS eksplisit tanpa path atau wildcard.")
        return cls(**values, allowed_origins=origins)


class InMemoryRateLimiter:
    """Fixed window per peer IP + operation, bounded keys; monotonic clock."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.entries = {}
        self.lock = Lock()

    def check(self, key, limit, window, max_keys):
        now = self.clock()
        with self.lock:
            entry = self.entries.get(key)
            if entry is None or now - entry[0] >= window:
                if entry is None and len(self.entries) >= max_keys:
                    self.entries = {k: v for k, v in self.entries.items() if now - v[0] < window}
                    if len(self.entries) >= max_keys:
                        return False, window, False  # fail closed, don't evict live limits
                entry = [now, 0, False]
                self.entries[key] = entry
            if entry[1] >= limit:
                first_hit = not entry[2]
                entry[2] = True
                return False, max(1, math.ceil(window - (now - entry[0]))), first_hit
            entry[1] += 1
            return True, 0, False


def safe_error(request_id, status, code, detail, headers=None):
    return JSONResponse(status_code=status, content={"detail": detail, "code": code, "request_id": request_id},
                        headers={"X-Request-ID": request_id, **(headers or {})})


class BasicSecurityMiddleware:
    def __init__(self, app, state):
        self.app, self.state = app, state
        # CORS wraps checked responses too (429/413/403); outer send adds headers
        # to normal responses and CORS preflights alike.
        self.cors = CORSMiddleware(self.checked, allow_origins=list(state.security_settings.allowed_origins),
            allow_credentials=False, allow_methods=["GET", "HEAD", "POST", "PUT", "DELETE"],
            allow_headers=["Content-Type", "Range", ADMIN_HEADER], expose_headers=["X-Request-ID", "Retry-After", "Content-Range", "Accept-Ranges"])

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = uuid4().hex  # never accept an untrusted header as a log ID
        scope.setdefault("state", {})["security_request_id"] = request_id
        request_token = REQUEST_ID.set(request_id)
        trace = ChatDiagnosticTrace(request_id) if scope["method"] == "POST" and scope["path"].rstrip("/") == "/chat" else None
        trace_token = ACTIVE_TRACE.set(trace)
        request_start = perf_counter()
        status = 500
        if trace is not None:
            event("chat_started", request_id)
        started = False
        async def secure_send(message):
            nonlocal started, status
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Frame-Options"] = "SAMEORIGIN"
                headers["X-Request-ID"] = request_id
                headers["Content-Security-Policy"] = (
                    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                    "img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; "
                    "base-uri 'self'; frame-ancestors 'self'; form-action 'self'"
                    if scope["path"] == "/" else "frame-ancestors 'self'; base-uri 'none'")
            await send(message)
        try:
            await self.cors(scope, receive, secure_send)
        except Exception as error:
            mark_failure("INTERNAL_ERROR", error)
            logger.error("security_event event=request_failure request_id=%s error_type=%s", request_id, type(error).__name__)
            if not started:
                response = safe_error(request_id, 500, "INTERNAL_ERROR", "Layanan sedang bermasalah. Silakan coba lagi.")
                # Apply the same CORS contract even for unexpected failures.
                await CORSMiddleware(response, allow_origins=list(self.state.security_settings.allowed_origins))(scope, receive, secure_send)
            # A file-transfer failure after headers cannot become a second HTTP
            # response. Close it without logging exception payloads.
        finally:
            try:
                if trace is not None:
                    trace.finish(status)
                    if getattr(self.state, "diagnostics_enabled", False):
                        self.state.last_chat_trace.publish(trace)
                else:
                    # Fixed operation labels, never raw URLs/filenames/query strings.
                    operation = ("health" if scope["path"] == "/health" else
                                 "ready" if scope["path"] == "/ready" else
                                 "diagnostics" if scope["path"].startswith("/diagnostics/") else
                                 "documents" if scope["path"].startswith("/documents") else "other")
                    event("request_completed", request_id, operation=operation, http_status=status,
                          elapsed_ms=round((perf_counter() - request_start) * 1000, 3))
            except Exception:
                pass  # A diagnostics sink failure must not change HTTP behavior.
            finally:
                ACTIVE_TRACE.reset(trace_token)
                REQUEST_ID.reset(request_token)

    async def checked(self, scope, receive, send):
        settings = self.state.security_settings
        request_id = scope["state"]["security_request_id"]
        method, path = scope["method"], scope["path"]
        headers = {}
        for name, value in scope["headers"]:
            headers.setdefault(name.lower(), []).append(value)
        operation = ("chat" if method == "POST" and path.rstrip("/") == "/chat" else
                     "upload" if method == "POST" and path.rstrip("/") == "/documents/upload" else
                     "replace" if method == "PUT" and path.startswith("/documents/") else
                     "delete" if method == "DELETE" and path.startswith("/documents/") else None)

        async def reject(status, code, message, event, extra=None, log=True):
            mark_failure(code)
            peer = (scope.get("client") or ("unknown",))[0]
            log_allowed = self.state.rate_limiter.check((peer, "log:" + event), 1,
                settings.rate_window_seconds, settings.rate_max_keys)[0] if log else False
            if log_allowed:
                # No raw URL, Origin, IP, body, filename or exception payload.
                logger.warning("security_event event=%s operation=%s request_id=%s", event, operation or "other", request_id)
            await safe_error(request_id, status, code, message, extra)(scope, receive, send)

        if method in ("POST", "PUT", "DELETE", "PATCH") and b"origin" in headers:
            origins = headers[b"origin"]
            if len(origins) != 1 or origins[0].decode("latin-1") not in settings.allowed_origins:
                return await reject(403, "ORIGIN_NOT_ALLOWED", "Permintaan dari halaman ini tidak diizinkan.", "origin_rejected")
        if operation:
            peer = (scope.get("client") or ("unknown",))[0]
            allowed, retry_after, log = self.state.rate_limiter.check((peer, operation),
                getattr(settings, f"rate_limit_{operation}"), settings.rate_window_seconds, settings.rate_max_keys)
            if not allowed:
                return await reject(429, "RATE_LIMITED", RATE_MESSAGE, "rate_limit", {"Retry-After": str(retry_after)}, log)
        if operation in ("upload", "replace", "delete"):
            try:
                require_document_admin(getattr(self.state, "document_admin", DocumentAdminConfig()),
                                       headers.get(ADMIN_HEADER.lower().encode("ascii"), []))
            except DocumentAdminDenied:
                return await reject(403, "DOCUMENT_ADMIN_REQUIRED", ADMIN_PERMISSION_MESSAGE, "document_admin_denied")
        # Catch traversal variants even when the router would otherwise 404.
        if path.startswith("/documents/") and (operation in ("replace", "delete") or path.startswith("/documents/file/")):
            prefix = "/documents/file/" if path.startswith("/documents/file/") else "/documents/"
            filename = path[len(prefix):]
            from document_ingestion import DocumentError, validasi_nama
            try:
                validasi_nama(filename)
            except DocumentError as error:
                return await reject(error.status_code, "DOCUMENT_VALIDATION_ERROR", error.detail, "invalid_filename")
        maximum = settings.upload_request_max_bytes if operation in ("upload", "replace") else settings.request_max_bytes
        lengths = headers.get(b"content-length", [])
        if len(lengths) > 1 or (lengths and (not lengths[0].isdigit() or len(lengths[0]) > 20)):
            return await reject(400, "INVALID_REQUEST", INVALID_MESSAGE, "invalid_length")
        if lengths and int(lengths[0]) > maximum:
            return await reject(413, "REQUEST_TOO_LARGE", "Ukuran permintaan melebihi batas yang diizinkan.", "oversized_request")
        # Read before multipart/JSON parsing, so chunked bodies cannot bypass the
        # cap. Spill >1 MiB to a temporary file, always closed on every exit.
        with tempfile.SpooledTemporaryFile(max_size=1024 * 1024) as body:
            received = 0
            try:
                async with asyncio.timeout(settings.body_timeout_seconds):
                    while True:
                        message = await receive()
                        if message["type"] == "http.disconnect":
                            return
                        data = message.get("body", b"")
                        received += len(data)
                        if received > maximum:
                            return await reject(413, "REQUEST_TOO_LARGE", "Ukuran permintaan melebihi batas yang diizinkan.", "oversized_request")
                        body.write(data)
                        if not message.get("more_body", False):
                            break
            except TimeoutError:
                return await reject(408, "REQUEST_TIMEOUT", "Pengiriman permintaan terlalu lama. Silakan coba lagi.", "body_timeout")
            if lengths and received != int(lengths[0]):
                return await reject(400, "INVALID_REQUEST", INVALID_MESSAGE, "invalid_length")
            body.seek(0)
            exhausted = False
            async def replay():
                nonlocal exhausted
                if exhausted:
                    return await receive()
                data = body.read(64 * 1024)
                more = body.tell() < received
                exhausted = not more
                return {"type": "http.request", "body": data, "more_body": more}
            await self.app(scope, replay, send)
