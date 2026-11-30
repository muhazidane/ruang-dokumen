import logging
import traceback
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.error import HTTPError, URLError
from uuid import uuid4

from chromadb.errors import ChromaError, NotFoundError
from fastapi import FastAPI, File, HTTPException, UploadFile, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StrictStr, ConfigDict
from document_admin import DocumentAdminConfig
from runtime_config import RUNTIME_CONFIG
from service_readiness import check_readiness
from chat_capacity import ChatCapacity, BUSY_MESSAGE
from backend_diagnostics import (ACTIVE_TRACE, REQUEST_ID, LastChatStore, observe,
                                 mark_failure, is_local_client, runtime_snapshot, classify_error)
from security import (BasicSecurityMiddleware, InMemoryRateLimiter, SecuritySettings,
                      INVALID_MESSAGE, LONG_MESSAGE, safe_error)

from query_rewriter import MAX_HISTORY_CONTENT
import document_ingestion as documents_service
from document_ingestion import DocumentError, daftar_dokumen, delete_document, ingest_pdf, replace_document
from document_files import buka_pdf_aktif

from rag_chat import (
    ModelTidakTersediaError,
    buka_collection,
    jawab_pertanyaan,
)


@asynccontextmanager
async def lifespan(app):
    RUNTIME_CONFIG.validate_directories()
    # A new server lifespan gets a fresh process-local limiter (not per request).
    app.state.rate_limiter = InMemoryRateLimiter()
    app.state.chat_capacity = ChatCapacity(RUNTIME_CONFIG.max_concurrent_chats)
    app.state.diagnostics_enabled = RUNTIME_CONFIG.enable_diagnostics
    app.state.last_chat_trace = LastChatStore()
    app.state.initialized = True
    try:
        yield
    finally:
        app.state.initialized = False


app = FastAPI(title="RAG Chatbot Lokal", lifespan=lifespan)
app.state.security_settings = SecuritySettings.from_environment()
app.state.document_admin = DocumentAdminConfig.from_environment()
app.state.rate_limiter = InMemoryRateLimiter()
app.state.chat_capacity = ChatCapacity(RUNTIME_CONFIG.max_concurrent_chats)
app.state.initialized = False
app.state.diagnostics_enabled = RUNTIME_CONFIG.enable_diagnostics
app.state.last_chat_trace = LastChatStore()
app.add_middleware(BasicSecurityMiddleware, state=app.state)
logger = logging.getLogger("uvicorn.error")
AI_UNAVAILABLE = "Layanan AI sedang tidak tersedia."
FRONTEND_FOLDER = Path(__file__).resolve().parent / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND_FOLDER), name="static")


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    mark_failure("INVALID_REQUEST")
    request_id = request.state.security_request_id
    logger.warning("security_event event=invalid_request request_id=%s", request_id)
    # FastAPI's default includes invalid input; never echo a body/history here.
    return safe_error(request_id, 422, "INVALID_REQUEST", INVALID_MESSAGE)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(FRONTEND_FOLDER / "index.html")


class HistoryMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    content: StrictStr = Field(min_length=1, max_length=MAX_HISTORY_CONTENT)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: StrictStr
    history: list[HistoryMessage] = Field(default_factory=list)


class Source(BaseModel):
    source_file: str
    page_number: int
    # Nullable untuk metadata overview/katalog lama yang tidak memakai generation.
    chunk_number: int | None = Field(default=None, ge=1)
    excerpt: str = ""
    evidence_id: str | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]


@app.get("/health")
def health():
    # Liveness backend saja; Ollama dan ChromaDB diperiksa saat /chat dipanggil.
    return {"status": "ok"}


@app.get("/ready")
def ready(request: Request):
    try:
        if not app.state.initialized:
            raise ValueError("Application not initialized")
        check_readiness(buka_collection)
    except Exception as error:
        logger.warning("readiness_failure request_id=%s error_type=%s",
                       request.state.security_request_id, type(error).__name__)
        return safe_error(request.state.security_request_id, 503, "SERVICE_NOT_READY",
                          "Layanan belum siap. Silakan coba lagi sebentar.", {"Retry-After": "3"})
    return {"status": "ready"}


def require_local_diagnostics(request):
    if not app.state.diagnostics_enabled or not is_local_client(request):
        raise HTTPException(status_code=404, detail="Not Found")


@app.get("/diagnostics/runtime", include_in_schema=False)
def diagnostics_runtime(request: Request):
    require_local_diagnostics(request)
    return runtime_snapshot(RUNTIME_CONFIG, buka_collection, app.state.initialized)


@app.get("/diagnostics/last-chat", include_in_schema=False)
def diagnostics_last_chat(request: Request):
    require_local_diagnostics(request)
    return {"trace": app.state.last_chat_trace.read()}


@app.get("/documents")
def documents():
    return document_response("list", lambda: {
        **daftar_dokumen(), "upload_limit_bytes": documents_service.MAX_PDF_BYTES,
    })


def document_response(operation, action, filename=None, status=200):
    request_id = REQUEST_ID.get() or uuid4().hex
    try:
        safe_name = documents_service.validasi_nama(filename) if filename else "-"
    except DocumentError:
        safe_name = "[invalid filename]"
    try:
        result = action()
    except Exception as error:
        status = error.status_code if isinstance(error, DocumentError) else 500
        code = getattr(error, "code", None) or (
            "DOCUMENT_VALIDATION_ERROR" if status < 500 else "DOCUMENT_OPERATION_FAILED")
        if code == "AI_UNAVAILABLE":
            message = AI_UNAVAILABLE
        elif code == "DOCUMENT_ROLLBACK_INCOMPLETE":
            message = "Operasi gagal dan pemulihan belum lengkap. Periksa daftar dokumen sebelum mencoba lagi."
        elif status >= 500:
            message = "Layanan dokumen sedang tidak tersedia. Silakan coba lagi."
        else:
            message = error.detail
        # Log type/cause and stack locations, never exception payloads (PDF/text/vectors).
        cause, types, frames = error, [], []
        while cause is not None and len(types) < 8:
            types.append(type(cause).__name__)
            frames.extend(f"{frame.filename}:{frame.lineno}:{frame.name}\n"
                          for frame in traceback.extract_tb(cause.__traceback__))
            cause = cause.__cause__
        logger.error("document_operation operation=%s result=failure request_id=%s filename=%s code=%s category=%s causes=%s stack=%s",
                     operation, request_id, safe_name, code, classify_error("document", error, "DOCUMENT_ERROR"), "/".join(types), "".join(frames))
        return JSONResponse(status_code=status, content={"detail": message, "code": code, "request_id": request_id},
                            headers={"X-Request-ID": request_id})
    if operation != "list":
        logger.info("document_operation operation=%s result=success request_id=%s filename=%s",
                    operation, request_id, safe_name)
    return JSONResponse(status_code=status, content=result, headers={"X-Request-ID": request_id})


@app.post("/documents/upload", status_code=201)
def upload_document(file: UploadFile = File(...)):
    try:
        return document_response("upload", lambda: ingest_pdf(file.filename, file.file, file.content_type), file.filename, 201)
    finally:
        file.file.close()


@app.get("/documents/file/{filename}")
def document_file(filename: str, request: Request):
    try:
        return buka_pdf_aktif(filename)
    except DocumentError as error:
        if error.status_code >= 500:
            logger.error("document_file_failure request_id=%s error_type=%s",
                         request.state.security_request_id, type(error).__name__)
            return safe_error(request.state.security_request_id, error.status_code,
                              "KNOWLEDGE_BASE_UNAVAILABLE", "Layanan dokumen sedang tidak tersedia.")
        raise HTTPException(status_code=error.status_code, detail=error.detail) from error
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail="File PDF tidak ditemukan.") from error
    except OSError as error:
        raise HTTPException(status_code=503, detail="File PDF lokal tidak dapat diakses.") from error


@app.delete("/documents/{filename}")
def remove_document(filename: str):
    return document_response("delete", lambda: delete_document(filename), filename)


@app.put("/documents/{filename}")
def replace_existing_document(filename: str, file: UploadFile = File(...)):
    try:
        return document_response("replace", lambda: replace_document(filename, file.filename, file.file, file.content_type), filename)
    finally:
        file.file.close()


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest, http_request: Request):
    question = request.question.strip()
    trace = ACTIVE_TRACE.get()
    if trace is not None:
        trace.data["query_chars"] = len(question)
    if not question:
        raise HTTPException(status_code=400, detail="Pertanyaan tidak boleh kosong.")
    request_id = http_request.state.security_request_id
    settings = app.state.security_settings
    if len(question) > settings.chat_max_chars:
        logger.warning("security_event event=chat_too_long request_id=%s", request_id)
        return safe_error(request_id, 413, "CHAT_TOO_LONG", LONG_MESSAGE)
    if len(request.history) > settings.history_max_messages:
        logger.warning("security_event event=history_too_long request_id=%s", request_id)
        return safe_error(request_id, 422, "INVALID_REQUEST", INVALID_MESSAGE)

    capacity = app.state.chat_capacity
    if not capacity.acquire():
        mark_failure("SERVICE_BUSY")
        logger.warning("chat_busy request_id=%s", request_id)
        return safe_error(request_id, 503, "SERVICE_BUSY", BUSY_MESSAGE, {"Retry-After": "3"})
    try:
        return run_chat(request, question, request_id)
    finally:
        # Covers success, known error responses, timeouts and unexpected errors.
        capacity.release()


def run_chat(request, question, request_id):

    def failure(status, code, message, dependency, error=None):
        mark_failure(code, error)
        # Detail teknis hanya di log server, tanpa question/history/context.
        logger.error(
            "chat_failure request_id=%s code=%s dependency=%s error_type=%s",
            request_id, code, dependency, type(error).__name__ if error is not None else "none",
        )
        return JSONResponse(
            status_code=status,
            content={"detail": message, "code": code, "request_id": request_id},
            headers={"X-Request-ID": request_id},
        )

    try:
        # Buka database yang sudah ada, tanpa ingestion atau membuat collection.
        collection = observe("storage", buka_collection)
        if collection.count() == 0:
            return failure(503, "KNOWLEDGE_BASE_UNAVAILABLE",
                           "Dokumen belum tersedia untuk pencarian.", "chromadb")
    except (FileNotFoundError, NotFoundError, ChromaError, OSError, ValueError) as error:
        return failure(503, "KNOWLEDGE_BASE_UNAVAILABLE",
                       "Layanan dokumen sedang tidak tersedia.", "chromadb", error)

    try:
        # Riwayat hanya berlaku untuk request ini, tidak disimpan di backend.
        result = jawab_pertanyaan(
            question, collection, debug=False,  # HTTP logs must not contain question/context.
            history=[message.model_dump() for message in request.history],
        )
        return observe("finalization", ChatResponse, answer=result["answer"], sources=result["sources"])
    except ModelTidakTersediaError as error:
        return failure(503, "AI_UNAVAILABLE", AI_UNAVAILABLE, "ollama", error)
    except HTTPError as error:
        return failure(502, "AI_UNAVAILABLE", AI_UNAVAILABLE, "ollama", error)
    except URLError as error:
        return failure(503, "AI_UNAVAILABLE", AI_UNAVAILABLE, "ollama", error)
    except TimeoutError as error:
        return failure(504, "AI_UNAVAILABLE", AI_UNAVAILABLE, "ollama", error)
    except ChromaError as error:
        return failure(503, "KNOWLEDGE_BASE_UNAVAILABLE",
                       "Layanan dokumen sedang tidak tersedia.", "chromadb", error)
    except OSError as error:
        return failure(503, "AI_UNAVAILABLE", AI_UNAVAILABLE, "local_runtime", error)
    except (ValueError, KeyError, TypeError) as error:
        return failure(502, "AI_GENERATION_FAILED",
                       "Jawaban belum dapat diproses. Silakan coba lagi.", "rag", error)
