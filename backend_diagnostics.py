"""Metadata-only observation. Never changes pipeline output, retries or prompts."""
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps
import ipaddress
import json
import logging
from threading import Lock
from time import perf_counter
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

REQUEST_ID = ContextVar("diagnostic_request_id", default=None)
ACTIVE_TRACE = ContextVar("chat_diagnostic_trace", default=None)
logger = logging.getLogger("ruang_dokumen.diagnostics")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False


def event(name, request_id, **metadata):
    # All callers supply fixed field names and sanitized metadata, never payloads.
    try:
        logger.info(json.dumps({"event": name, "request_id": request_id, **metadata}, allow_nan=False))
    except Exception:
        pass  # Observability must never turn a successful request into a failure.


def classify_error(stage, error=None, code=None):
    if code == "INTERNAL_ERROR":
        return "INTERNAL_ERROR"
    if code == "SERVICE_BUSY":
        return "SERVICE_BUSY"
    if code in ("INVALID_REQUEST", "CHAT_TOO_LONG", "RATE_LIMITED", "ORIGIN_NOT_ALLOWED"):
        return "INVALID_REQUEST"
    if code == "AI_UNAVAILABLE" or isinstance(error, (HTTPError, URLError, TimeoutError)):
        return "AI_UNAVAILABLE"
    if stage in ("storage", "retrieval", "context", "context_preparation", "overview") or code == "KNOWLEDGE_BASE_UNAVAILABLE":
        return "RETRIEVAL_FAILURE"
    if stage in ("verification", "quality_control"):
        return "VERIFICATION_FAILURE"
    if stage in ("evidence", "evidence_request"):
        return "EVIDENCE_FAILURE"
    if stage in ("generation", "revision", "rewrite") or code == "AI_GENERATION_FAILED":
        return "GENERATION_FAILURE"
    if code and code.startswith("DOCUMENT_"):
        return "DOCUMENT_ERROR"
    return "INTERNAL_ERROR"


class LastChatStore:
    """One completed snapshot, never a shared in-progress mutable trace."""
    def __init__(self):
        self.lock = Lock()
        self.value = None

    def publish(self, trace):
        snapshot = trace.snapshot()
        with self.lock:
            self.value = snapshot

    def read(self):
        with self.lock:
            return deepcopy(self.value)


class ChatDiagnosticTrace:
    def __init__(self, request_id):
        self.request_id = request_id
        self.started = perf_counter()
        self.stack = []
        self.failure_stage = None
        self.data = {
            "request_id": request_id, "status": "running", "query_chars": None,
            "rewrite": {"used": None, "attempts": 0, "fallback_used": False},
            "route": None, "retrieval": {}, "context": {},
            "generation": {"status": "not_run", "model": "qwen3:4b-instruct", "budget": None},
            "verification": {"status": "not_run", "required": None, "revision_used": False},
            "revision": {"status": "not_run"}, "evidence": {"status": "not_run"},
            "model_calls": [], "timing_ms": {}, "errors": [],
        }

    def error(self, stage, error=None, code=None, recovered=False):
        category = classify_error(stage, error, code)
        row = {"stage": stage, "category": category, "recovered": recovered}
        if error is not None:
            row["exception_type"] = type(error).__name__
        if row not in self.data["errors"] and len(self.data["errors"]) < 12:
            self.data["errors"].append(row)
        return category

    def capture(self, stage, result):
        # Whitelist scalars/counts. Never retain any original result container.
        if stage == "query_preparation":
            self.data["rewrite"] = {"used": bool(result["rewriting_used"]),
                "attempts": len(result.get("rewrite_attempts", [])),
                "fallback_used": bool(result.get("rewrite_fallback_used"))}
        elif stage == "routing":
            from query_router import TOPICS
            allowed = {topic["name"] for topic in TOPICS}
            self.data["route"] = {
                "query_type": result["query_type"] if result["query_type"] in ("single_topic", "multi_topic", "overview") else "unknown",
                "topics": [topic for topic in result.get("topics", []) if isinstance(topic, str) and topic in allowed],
                "topic_count": len(result.get("topics", [])), "subquery_count": len(result.get("subqueries", []))}
        elif stage in ("retrieval", "context"):
            count = len(result["ids"][0])
            if stage == "retrieval":
                self.data["retrieval"]["primary_chunks"] = count
            else:
                self.data["context"] = {"chunks": count, "source_count": len({
                    row["source_file"] for row in result["metadatas"][0]})}
        elif stage == "generation":
            self.data["generation"]["status"] = "completed"
        elif stage == "quality_control":
            verdict = result.get("verifier_verdict")
            self.data["verification"].update({"status": verdict if verdict in ("skipped", "pass", "revise", "invalid") else "failed",
                "required": bool(result["verification_required"]), "revision_used": bool(result["revision_used"])})
            if result["revision_used"]:
                self.data["revision"]["status"] = "completed" if result["revision_succeeded"] else "failed"
                if not result["revision_succeeded"]:
                    self.error("revision", recovered=True)
            if verdict == "invalid":
                self.error("verification", recovered=True)
        elif stage == "evidence":
            _, detail = result
            selected = len(detail.get("selected_ids", []))
            fallback = bool(detail.get("fallback_used"))
            self.data["evidence"] = {"status": "fallback" if fallback else "selected" if selected else "empty",
                "candidates": len(detail.get("candidate_ids", [])), "selected": selected, "fallback_used": fallback}
            if fallback:
                self.error("evidence", recovered=True)

    def finish(self, status):
        self.data["http_status"] = status
        self.data["status"] = "completed" if status < 400 else "failed"
        if status >= 400 and not self.data.get("failure"):
            category = "INVALID_REQUEST" if status < 500 else "INTERNAL_ERROR"
            self.data["failure"] = {"category": category, "stage": self.failure_stage or "http"}
        self.data["timing_ms"]["total"] = round((perf_counter() - self.started) * 1000, 3)
        # Recoverable auxiliary errors are marked only when the HTTP request succeeds.
        if status < 400:
            for row in self.data["errors"]:
                row["recovered"] = True
        event("chat_completed" if status < 400 else "chat_failed", self.request_id, **{
            key: value for key, value in self.data.items() if key != "request_id"})

    def snapshot(self):
        return deepcopy(self.data)


def observe(stage, function, *args, **kwargs):
    trace = ACTIVE_TRACE.get()
    if trace is None:
        return function(*args, **kwargs)
    started = perf_counter()
    trace.stack.append(stage)
    try:
        result = function(*args, **kwargs)
    except Exception as error:
        try:
            trace.failure_stage = stage
            trace.error(stage, error)
            if stage in ("generation", "revision", "verification", "evidence"):
                trace.data[stage]["status"] = "failed"
        except Exception:
            pass
        raise
    else:
        try:
            trace.capture(stage, result)
        except Exception:
            pass
        return result
    finally:
        elapsed = (perf_counter() - started) * 1000
        trace.data["timing_ms"][stage] = round(trace.data["timing_ms"].get(stage, 0) + elapsed, 3)
        trace.stack.pop()


def quality_callback(function):
    if ACTIVE_TRACE.get() is None:
        return function
    @wraps(function)
    def call(system, prompt, phase):
        return observe("verification" if phase == "verifier" else "revision", function, system, prompt, phase)
    return call


def traced_pipeline(function):
    @wraps(function)
    def call(*args, **kwargs):
        trace = ACTIVE_TRACE.get()
        question = args[0] if args else kwargs.get("pertanyaan")
        if trace is not None and isinstance(question, str):
            trace.data["query_chars"] = len(question.strip())
        result = function(*args, **kwargs)
        if trace is not None:
            try:
                if result["routing"]["query_type"] == "overview":
                    trace.data["generation"]["status"] = "skipped"
                    trace.data["verification"].update(status="skipped", required=False)
                    trace.data["evidence"]["status"] = "not_applicable"
                elif not result.get("context_chunk_ids"):
                    trace.data["generation"]["status"] = "skipped"
                    trace.data["verification"].update(status="skipped", required=False)
            except Exception:
                pass
        return result
    return call


def record_budget(budget):
    trace = ACTIVE_TRACE.get()
    if trace is not None:
        trace.data["generation"]["budget"] = budget


def record_model_response(response, phase, budget):
    trace = ACTIVE_TRACE.get()
    if trace is None or not isinstance(response, dict):
        return
    try:
        if "rewrite" in trace.stack:
            phase = "rewrite"
        if phase not in ("generation", "verifier", "revision", "evidence", "rewrite"):
            return
        row = {"phase": phase, "model": "qwen3:4b-instruct", "budget": budget}
        for key in ("eval_count", "prompt_eval_count"):
            if type(response.get(key)) is int and response[key] >= 0:
                row[key] = response[key]
        if response.get("done_reason") in ("stop", "length", "load", "unload"):
            row["done_reason"] = response["done_reason"]
        if len(trace.data["model_calls"]) < 16:
            trace.data["model_calls"].append(row)
        target = "verification" if phase == "verifier" else phase
        if target in trace.data:
            trace.data[target].update({key: row[key] for key in ("eval_count", "prompt_eval_count", "done_reason") if key in row})
    except Exception:
        pass


def mark_failure(code, error=None):
    trace = ACTIVE_TRACE.get()
    if trace is not None:
        stage = trace.failure_stage or "http"
        trace.data["failure"] = {"category": trace.error(stage, error, code), "stage": stage}


def is_local_client(request):
    try:
        return ipaddress.ip_address(request.client.host).is_loopback
    except (ValueError, AttributeError):
        return False


def runtime_snapshot(config, open_collection, initialized):
    from embedder import MODEL
    from rag_chat import MODEL_JAWABAN
    from generation_context import ANSWER_BUDGETS
    # Only an explicit enabled/local diagnostics request performs these reads.
    result = {"app_initialized": bool(initialized), "diagnostics_enabled": True,
        "generation_model": MODEL_JAWABAN, "embedding_model": MODEL,
        "max_concurrent_chats": config.max_concurrent_chats,
        "adaptive_answer_budgets": dict(ANSWER_BUDGETS),
        "ollama_reachable": False, "required_models_available": False, "chroma_accessible": False,
        "document_count": None, "vector_record_count": None, "embedding_dimension": None}
    try:
        request = Request(config.ollama_base_url + "/api/tags", method="GET")
        with urlopen(request, timeout=3) as response:
            raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError()
        models = {row["name"] for row in json.loads(raw)["models"]}
        result["ollama_reachable"] = True
        result["required_models_available"] = {result["generation_model"], result["embedding_model"]} <= models
    except Exception:
        pass
    try:
        collection = open_collection()
        count = collection.count()
        metadata = collection.get(include=["metadatas"])["metadatas"]
        vectors = collection.get(limit=1, include=["embeddings"])["embeddings"]
        dimension = len(vectors[0]) if vectors is not None and len(vectors) else None
        result.update(chroma_accessible=True, vector_record_count=count,
                      document_count=len({row["source_file"] for row in metadata}), embedding_dimension=dimension)
    except Exception:
        pass
    return result
