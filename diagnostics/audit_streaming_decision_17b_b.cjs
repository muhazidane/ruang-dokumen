// Offline diagnostic only. Built-in modules; no application imports or network/model calls.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '..');
const prefix = 'diagnostics/streaming_decision_17b_b_';
const outputs = new Set([
  `${prefix}preflight.json`, `${prefix}stats.json`, `${prefix}integrity.json`,
  'STREAMING_DECISION_AUDIT_17B_B.md',
]);
const read = (name) => JSON.parse(fs.readFileSync(path.join(root, name), 'utf8'));
const hash = (name) => crypto.createHash('sha256').update(fs.readFileSync(path.join(root, name))).digest('hex');
const write = (name, value) => fs.writeFileSync(path.join(root, name), JSON.stringify(value, null, 2) + '\n');

function snapshot(directory = root) {
  const result = {};
  for (const entry of fs.readdirSync(directory, { withFileTypes: true })) {
    if (entry.isSymbolicLink() || ['__pycache__', '.git', '.venv', 'node_modules', '.agents', '.codex'].includes(entry.name)) continue;
    const full = path.join(directory, entry.name);
    if (entry.isDirectory()) Object.assign(result, snapshot(full));
    else if (entry.isFile()) {
      const name = path.relative(root, full).split(path.sep).join('/');
      if (!outputs.has(name)) result[name] = hash(name);
    }
  }
  return result;
}

const count = (values) => values.reduce((out, value) => { out[value] = (out[value] || 0) + 1; return out; }, {});
const round = (number) => Math.round(number * 1000) / 1000;
function describe(values) {
  if (!values.length) return { n: 0 };
  const sorted = [...values].sort((a, b) => a - b);
  const quantile = (q) => {
    const p = (sorted.length - 1) * q, low = Math.floor(p), high = Math.ceil(p);
    return round(sorted[low] + (sorted[high] - sorted[low]) * (p - low));
  };
  return { n: values.length, min: round(sorted[0]), median: quantile(.5), p90: quantile(.9),
    max: round(sorted.at(-1)), mean: round(values.reduce((a, b) => a + b, 0) / values.length),
    sum: round(values.reduce((a, b) => a + b, 0)) };
}

function analyze() {
  const preflightPath = `${prefix}preflight.json`;
  assert(!fs.existsSync(path.join(root, preflightPath)), 'Existing diagnostic preflight must not be overwritten.');
  write(preflightPath, { stage: '17B-B', created_at: new Date().toISOString(), files: snapshot() });
  const run = read('evaluation_v2_result_16f_b_twohop.json');
  assert.equal(run.status, 'complete');
  assert.equal(run.cases.length, 55);
  const records = run.cases.map((row) => {
    const trace = row.trace, qc = trace.verification;
    const receipts = trace.local_requests || [], calls = trace.generation_calls || [];
    assert.equal(receipts.length, calls.length, `${row.id}: phase/receipt alignment`);
    const requests = receipts.map((receipt, i) => ({ ...receipt,
      phase: calls[i].phase, duration_seconds: typeof receipt.total_duration === 'number' ? receipt.total_duration / 1e9 : null,
      error: calls[i].error || null }));
    const answer = trace.response.answer;
    return { id: row.id, category: row.category, question: row.question, http_status: trace.http_status,
      passed: row.score.passed, elapsed_seconds: trace.elapsed_seconds,
      verifier_status: qc?.verifier_verdict || 'not_reached', verification_required: qc?.verification_required ?? null,
      draft_answer: qc?.draft_answer ?? null, final_answer: qc?.final_answer ?? null,
      draft_differs_from_final: qc ? qc.draft_answer !== qc.final_answer : null,
      revision_used: qc?.revision_used ?? false, revision_succeeded: qc?.revision_succeeded ?? false,
      verifier_error: qc?.error ?? null, missing_points: qc?.missing_points ?? [],
      not_reached_reason: qc ? null : trace.http_status !== 200 ? 'generation_failed' : trace.route?.query_type === 'overview' ? 'overview_bypass' : 'other_bypass',
      answer_characters: typeof answer === 'string' ? [...answer].length : null,
      answer_words_approx: typeof answer === 'string' ? answer.trim().split(/\s+/).length : null,
      sources_count: Array.isArray(trace.response.sources) ? trace.response.sources.length : 0,
      evidence_fallback: trace.pipeline_result?.citation?.fallback_used ?? null,
      requests };
  });
  const requests = records.flatMap((row) => row.requests.map((r) => ({ case_id: row.id, ...r })));
  const successful = records.filter((row) => row.http_status === 200);
  const factual = successful.filter((row) => !['not_found', 'overview'].includes(row.category));
  const phaseStats = Object.fromEntries([...new Set(requests.map((r) => r.phase))].map((phase) => {
    const rows = requests.filter((r) => r.phase === phase);
    return [phase, { request_count: rows.length, ollama_total_duration_seconds: describe(rows.map((r) => r.duration_seconds).filter((v) => v !== null)),
      eval_count: describe(rows.map((r) => r.eval_count).filter((v) => typeof v === 'number')),
      done_reason: count(rows.map((r) => r.done_reason)), cases: rows.map((r) => r.case_id) }];
  }));
  const statuses = count(records.map((row) => row.verifier_status));
  const statusCases = Object.fromEntries(Object.keys(statuses).map((status) => [status, records.filter((row) => row.verifier_status === status).map((row) => row.id)]));
  const stats = { stage: '17B-B', artifact: 'evaluation_v2_result_16f_b_twohop.json', artifact_sha256: hash('evaluation_v2_result_16f_b_twohop.json'),
    status: run.status, total_cases: 55, official_score: run.passed,
    quantile_method: 'Linear interpolation on sorted values, index (n-1)*q; rounded to 3 decimals.',
    verifier: { counts: statuses, case_ids: statusCases, reached: records.filter((r) => r.verifier_status !== 'not_reached').length,
      attempted: records.filter((r) => r.verification_required === true).length,
      revision_used_cases: records.filter((r) => r.revision_used).map((r) => r.id),
      revision_succeeded_cases: records.filter((r) => r.revision_succeeded).map((r) => r.id),
      changed_answer_cases: records.filter((r) => r.draft_differs_from_final).map((r) => r.id),
      invalid_length_cases: records.filter((r) => r.verifier_status === 'invalid' && r.requests.some((q) => q.phase === 'verifier' && q.done_reason === 'length')).map((r) => r.id),
      skipped_but_failed_cases: records.filter((r) => r.verifier_status === 'skipped' && !r.passed).map((r) => r.id) },
    latency_seconds: { all_cases: describe(records.map((r) => r.elapsed_seconds)),
      http_200: describe(successful.map((r) => r.elapsed_seconds)),
      successful_non_overview: describe(successful.filter((r) => r.category !== 'overview').map((r) => r.elapsed_seconds)),
      groups: { below_3: records.filter((r) => r.elapsed_seconds < 3).map((r) => r.id),
        from_3_to_below_10: records.filter((r) => r.elapsed_seconds >= 3 && r.elapsed_seconds < 10).map((r) => r.id),
        at_least_10: records.filter((r) => r.elapsed_seconds >= 10).map((r) => r.id) } },
    output: { successful_characters: describe(successful.map((r) => r.answer_characters)),
      successful_words_approx: describe(successful.map((r) => r.answer_words_approx)),
      successful_non_overview_non_not_found_characters: describe(factual.map((r) => r.answer_characters)),
      category_names: [...new Set(records.map((r) => r.category))] },
    phase_stats: phaseStats, llm_request_count_excluding_preflight: requests.length,
    evidence_fallback_cases: records.filter((r) => r.evidence_fallback).map((r) => r.id),
    records, model_calls_in_audit: 0, benchmarks_run: 0, production_imports: 0 };
  write(`${prefix}stats.json`, stats);
  console.log(JSON.stringify({ total_cases: 55, verifier: statuses, latency: stats.latency_seconds.all_cases,
    wait_groups: Object.fromEntries(Object.entries(stats.latency_seconds.groups).map(([k, v]) => [k, v.length])),
    output_characters: stats.output.successful_characters, llm_requests: requests.length,
    output: `${prefix}stats.json`, model_calls_in_audit: 0 }, null, 2));
}

function finalize() {
  const before = read(`${prefix}preflight.json`).files, after = snapshot();
  const changed = Object.keys(before).filter((name) => before[name] !== after[name]);
  const added = Object.keys(after).filter((name) => !(name in before));
  assert.deepEqual(changed, [], 'No preexisting file may change in a diagnostic-only stage.');
  assert.deepEqual(added, [], 'Unexpected files appeared outside the diagnostic outputs.');
  const db = Object.keys(before).filter((name) => name.startsWith('chroma_data/'));
  const pdfs = Object.keys(before).filter((name) => name.startsWith('documents/') && name.toLowerCase().endsWith('.pdf'));
  const expectedPdf = read('corpus_twohop_manifest_16f_b.json').pdf_hashes;
  assert.equal(pdfs.length, 10);
  assert(pdfs.every((name) => hash(name) === expectedPdf[path.basename(name)]));
  const result = { stage: '17B-B', checked_at: new Date().toISOString(), preexisting_files_checked: Object.keys(before).length,
    changed_files: changed, unexpected_files: added, active_database_files_checked: db.length,
    pdf_files_checked: pdfs.length, active_pdf_hashes_match_historical_manifest: true,
    checks: { all_preexisting_files_unchanged: true, backend_and_frontend_unchanged: true,
      tests_unchanged: true, historical_artifacts_unchanged: true, active_database_bytes_unchanged: true,
      backups_unchanged: true, prompts_models_and_pipeline_unchanged: true },
    current_stage_outputs: [...outputs], model_calls_in_audit: 0, benchmarks_run: 0,
    database_client_opened: false, tests_run_in_this_diagnostic: false,
    report_sha256: hash('STREAMING_DECISION_AUDIT_17B_B.md'), stats_sha256: hash(`${prefix}stats.json`) };
  write(`${prefix}integrity.json`, result);
  console.log(JSON.stringify(result, null, 2));
}

if (process.argv.includes('--finalize')) finalize(); else analyze();
