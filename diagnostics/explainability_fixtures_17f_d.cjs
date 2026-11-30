// Synthetic metadata for offline tests/browser QA, not model measurements.
const ID_A = "a".repeat(32);
const ID_B = "b".repeat(32);
function runtimeFixture() {
  return { diagnostics_enabled: true, app_initialized: true, generation_model: "qwen3:4b-instruct", embedding_model: "qwen3-embedding:0.6b",
    max_concurrent_chats: 1, adaptive_answer_budgets: { simple: 384, medium: 768, complex: 1024 },
    ollama_reachable: true, required_models_available: true, chroma_accessible: true, document_count: 10, vector_record_count: 80, embedding_dimension: 1024 };
}
function traceFixture(id = ID_A) {
  return { trace: { request_id: id, status: "completed", query_chars: 30, rewrite: { used: false, attempts: 0, fallback_used: false },
    route: { query_type: "single_topic", topics: ["cuti"], topic_count: 1, subquery_count: 1 }, retrieval: { primary_chunks: 3 }, context: { chunks: 7, source_count: 1 },
    generation: { status: "completed", model: "qwen3:4b-instruct", budget: 384, eval_count: 83, prompt_eval_count: 1200, done_reason: "stop" },
    verification: { status: "skipped", required: false, revision_used: false }, revision: { status: "not_run" },
    evidence: { status: "selected", candidates: 7, selected: 2, fallback_used: false }, model_calls: [], errors: [], http_status: 200,
    timing_ms: { storage: 2, query_preparation: 1, routing: 0.4, retrieval: 180, context: 40, context_preparation: 2, generation: 6320, quality_control: 0.2, evidence: 1760, evidence_request: 1710, finalization: 0.5, total: 11420 } } };
}
module.exports = { ID_A, ID_B, runtimeFixture, traceFixture };
