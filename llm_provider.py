"""Adapter LLM. Aplikasi tetap Ollama; Luna hanya dipilih scope benchmark.

Tidak memuat .env saat import, tidak membuat network request saat import, dan
tidak memilih model fallback. Mode16D generator_only; mode16E full_luna.
"""
import os
import logging
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from hashlib import sha256


ALLOWED_MODEL = "gpt-6-luna"
FULL_LUNA = "full_luna"
ACTIVE_GENERATOR = ContextVar("active_generator", default=None)


class ProviderFatalError(ValueError):
    """Error aman untuk log; benchmark harus berhenti, bukan pindah model."""


@dataclass(frozen=True)
class OpenAISettings:
    api_key: str = field(repr=False)
    model: str = ALLOWED_MODEL

    @classmethod
    def from_environment(cls):
        if os.getenv("OPENAI_MODEL") != ALLOWED_MODEL:
            raise ProviderFatalError("Refusing to run benchmark: only gpt-6-luna is allowed for Tahap 16D.")
        key = os.getenv("OPENAI_API_KEY", "").strip()
        if not key:
            raise ProviderFatalError("OPENAI_API_KEY belum tersedia; benchmark dihentikan.")
        return cls(key)


def usage_fields(response):
    usage = getattr(response, "usage", None)
    def integer(value):
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
    return {
        "input_tokens": integer(getattr(usage, "input_tokens", None)),
        "cached_input_tokens": integer(getattr(getattr(usage, "input_tokens_details", None), "cached_tokens", None)),
        "output_tokens": integer(getattr(usage, "output_tokens", None)),
        "reasoning_tokens": integer(getattr(getattr(usage, "output_tokens_details", None), "reasoning_tokens", None)),
    }


def aggregate_usage(requests):
    fields = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_tokens")
    return {"total_requests": len(requests),
            "responses_with_usage": sum(row.get("input_tokens") is not None for row in requests),
            "usage_missing_requests": sum(row.get("input_tokens") is None for row in requests),
            **{key: sum(row.get(key) or 0 for row in requests) for key in fields}}


def redact(value, secret):
    """Defense in depth pada artifact writer; tidak menyimpan credential."""
    if isinstance(value, str):
        return value.replace(secret, "[REDACTED]") if secret else value
    if isinstance(value, dict):
        return {redact(key, secret): redact(item, secret) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item, secret) for item in value]
    return value


class OpenAIProvider:
    name = "openai"
    model = ALLOWED_MODEL

    def __init__(self, settings, client=None, sleep=time.sleep, *, mode="generator_only"):
        if mode not in ("generator_only", FULL_LUNA):
            raise ValueError("Mode provider tidak dikenal.")
        self.mode = mode
        if settings.model != ALLOWED_MODEL:
            raise ProviderFatalError("Refusing to run benchmark: only gpt-6-luna is allowed for Tahap 16D.")
        if not settings.api_key:
            raise ProviderFatalError("OPENAI_API_KEY belum tersedia; benchmark dihentikan.")
        if client is None:
            from openai import OpenAI
            # Abaikan debug logging SDK dari environment pada live benchmark.
            for name in ("openai", "openai._base_client", "httpx", "httpx2", "httpcore"):
                logging.getLogger(name).setLevel(logging.WARNING)
            client = OpenAI(api_key=settings.api_key, base_url="https://api.openai.com/v1",
                            timeout=120, max_retries=0)
        self.client, self.sleep = client, sleep
        self.requests = []
        self.fatal_error = None

    def _fatal(self, message):
        self.fatal_error = message
        raise ProviderFatalError(message) from None

    def generate(self, system, prompt, max_output_tokens, purpose="generation"):
        from openai import APIConnectionError, APIStatusError, APITimeoutError, APIError
        # Legacy validation/fallback boleh menangkap ValueError, tetapi tidak
        # boleh mengirim request baru sesudah fatal API error pada FULL_LUNA.
        if self.mode == FULL_LUNA and self.fatal_error:
            raise ProviderFatalError(self.fatal_error)
        # Diperiksa lagi sebelum SETIAP live call; tidak ada strip/fallback model.
        if os.getenv("OPENAI_MODEL") != ALLOWED_MODEL or self.model != ALLOWED_MODEL:
            self._fatal("Refusing to run benchmark: only gpt-6-luna is allowed for Tahap 16D.")
        allowed = {"preflight", "generation", "revision"}
        if self.mode == FULL_LUNA:
            allowed |= {"rewriter", "rewriter_retry", "verifier", "evidence"}
        if purpose not in allowed:
            self._fatal("Mode generator_only menolak penggantian komponen LLM selain generator.")
        if not isinstance(max_output_tokens, int) or not 16 <= max_output_tokens <= 512:
            self._fatal("Batas output benchmark tidak valid; maksimum 512 token.")
        for attempt in range(1, 4):
            record = {"phase": purpose, "provider": self.name, "requested_model": ALLOWED_MODEL,
                      "attempt": attempt, "max_output_tokens": max_output_tokens,
                      "system_sha256": sha256(system.encode()).hexdigest(),
                      "prompt_sha256": sha256(prompt.encode()).hexdigest()}
            self.requests.append(record)
            try:
                options = {"instructions": system, "input": prompt}
                if purpose in ("verifier", "evidence"):
                    # JSON mode requires 'json' in input messages. Keep the
                    # existing system/user text exactly, without duplication.
                    options = {"input": [{"role": "system", "content": system},
                                         {"role": "user", "content": prompt}],
                               "text": {"format": {"type": "json_object"}}}
                response = self.client.responses.create(
                    model=ALLOWED_MODEL,
                    max_output_tokens=max_output_tokens, temperature=0,
                    reasoning={"effort": "none"}, stream=False, store=False, **options,
                )
            except (APIConnectionError, APITimeoutError, APIStatusError) as error:
                status = getattr(error, "status_code", None)
                transient = isinstance(error, APIConnectionError) or status in (408, 409, 429) or (isinstance(status, int) and status >= 500)
                if getattr(error, "code", None) == "insufficient_quota":
                    transient = False
                record.update(status="api_error", http_status=status,
                              error="transient_api_error" if transient else "api_request_rejected")
                # Jangan log error body, headers, raw exception, atau credential.
                if not transient or attempt == 3:
                    self._fatal(f"OpenAI request gagal (HTTP {status or 'connection/timeout'}, attempts={attempt}); benchmark dihentikan tanpa fallback.")
                self.sleep(2 ** (attempt - 1))
                continue
            except APIError:
                record.update(status="api_error", error="invalid_api_response")
                self._fatal("OpenAI API response tidak valid; benchmark dihentikan tanpa fallback.")
            record.update(status=getattr(response, "status", None), **usage_fields(response))
            actual = getattr(response, "model", "")
            if (not isinstance(actual, str) or not re.fullmatch(r"gpt-6-luna(?:-\d{4}-\d{2}-\d{2})?", actual)
                    or (self.mode == FULL_LUNA and actual != ALLOWED_MODEL)):
                record["error"] = "unexpected_response_model"
                self._fatal("OpenAI response model bukan gpt-6-luna; benchmark dihentikan.")
            record["response_model"] = actual
            reason = getattr(getattr(response, "incomplete_details", None), "reason", None)
            if record["status"] != "completed":
                record["done_reason"] = "length" if reason == "max_output_tokens" else "incomplete"
                raise ValueError(f"OpenAI generation tidak lengkap (done_reason={record['done_reason']}, max_output_tokens={max_output_tokens}).")
            text = getattr(response, "output_text", None)
            if not isinstance(text, str) or not text.strip():
                record["error"] = "empty_output"
                raise ValueError("OpenAI tidak memberikan teks jawaban.")
            record.update(done_reason="stop", output=text.strip())
            return text.strip()

    def close(self):
        self.client.close()


@contextmanager
def generation_provider(provider):
    """Scope ContextVar; provider.mode memilih generator_only atau full_luna."""
    if provider is not None and not isinstance(provider, OpenAIProvider):
        raise ValueError("Provider generator tidak dikenal.")
    token = ACTIVE_GENERATOR.set(provider)
    try:
        yield
    finally:
        ACTIVE_GENERATOR.reset(token)


def generate_text(system, prompt, max_output_tokens, purpose, ollama):
    provider = ACTIVE_GENERATOR.get()
    if provider is None:
        return ollama(system, prompt)  # Ollama mempertahankan payload/budget lama.
    return provider.generate(system, prompt, max_output_tokens, purpose)


def auxiliary_text(system, prompt, max_output_tokens, purpose, ollama):
    provider = ACTIVE_GENERATOR.get()
    if provider is not None and provider.mode == FULL_LUNA:
        return provider.generate(system, prompt, max_output_tokens, purpose)
    return ollama(system, prompt)
