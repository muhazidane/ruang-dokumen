/* Ephemeral, read-only diagnostics. Never serialized into conversation storage. */
(() => {
  "use strict";
  const REQUEST_ID = /^[a-f0-9]{32}$/i;
  const TOPICS = ["cuti", "WFH", "reimbursement", "perjalanan dinas", "keamanan akun", "kinerja", "pengembangan karyawan", "komunikasi dan etika kerja", "pengadaan dan vendor", "kompensasi", "promosi", "corporate card", "remote work dan BYOD", "onboarding, mutasi dan offboarding"];
  const TIMINGS = [
    ["storage", "Storage"], ["query_preparation", "Persiapan query (inklusif)"], ["rewrite", "Rewrite"], ["routing", "Routing"],
    ["retrieval", "Retrieval"], ["context", "Context"], ["context_preparation", "Persiapan context"], ["overview", "Overview"],
    ["generation", "Generation awal"], ["quality_control", "Quality control (inklusif)"], ["verification", "Verification"],
    ["revision", "Revision"], ["evidence", "Evidence (inklusif)"], ["evidence_request", "Request selector (bagian evidence)"], ["finalization", "Finalisasi"],
  ];
  const object = (value) => !!value && typeof value === "object" && !Array.isArray(value);
  const number = (value) => typeof value === "number" && Number.isFinite(value) && value >= 0 && value <= Number.MAX_SAFE_INTEGER ? value : null;
  const integer = (value) => Number.isInteger(value) ? number(value) : null;
  const boolean = (value) => typeof value === "boolean" ? value : null;
  const choice = (value, allowed) => allowed.includes(value) ? value : null;
  const yesNo = (value) => value === true ? "Ya" : value === false ? "Tidak" : "—";
  const duration = (value) => value === null ? "—" : value < 1000 ? `${value.toLocaleString("id-ID", { maximumFractionDigits: 3 })} ms` : `${(value / 1000).toLocaleString("id-ID", { maximumFractionDigits: 2 })} s`;
  function phase(raw) {
    raw = object(raw) ? raw : {};
    return {
      status: choice(raw.status, ["not_run", "completed", "skipped", "failed", "pass", "revise", "invalid", "fallback", "selected", "empty", "not_applicable"]),
      model: choice(raw.model, ["qwen3:4b-instruct"]), budget: integer(raw.budget), eval_count: integer(raw.eval_count),
      done_reason: choice(raw.done_reason, ["stop", "length", "load", "unload"]), revision_used: boolean(raw.revision_used),
      candidates: integer(raw.candidates), selected: integer(raw.selected), fallback_used: boolean(raw.fallback_used),
    };
  }
  function traceData(data) {
    if (!object(data) || !("trace" in data)) throw new Error("Invalid diagnostics");
    if (data.trace === null) return null;
    const raw = data.trace;
    if (!object(raw) || typeof raw.request_id !== "string" || !REQUEST_ID.test(raw.request_id)
      || !["completed", "failed"].includes(raw.status) || !object(raw.rewrite) || !object(raw.retrieval)
      || !object(raw.context) || !object(raw.generation) || !object(raw.verification) || !object(raw.revision)
      || !object(raw.evidence) || !object(raw.timing_ms) || !(raw.route === null || object(raw.route))) throw new Error("Invalid diagnostics");
    const route = raw.route || {};
    return {
      request_id: raw.request_id, status: raw.status,
      rewrite: { used: boolean(raw.rewrite.used), fallback_used: boolean(raw.rewrite.fallback_used), attempts: integer(raw.rewrite.attempts) },
      route: { query_type: choice(route.query_type, ["single_topic", "multi_topic", "overview", "unknown"]),
        topics: Array.isArray(route.topics) ? route.topics.filter((topic) => TOPICS.includes(topic)).slice(0, TOPICS.length) : [], subquery_count: integer(route.subquery_count) },
      retrieval: { primary_chunks: integer(raw.retrieval.primary_chunks) },
      context: { chunks: integer(raw.context.chunks), source_count: integer(raw.context.source_count) },
      generation: phase(raw.generation), verification: phase(raw.verification), revision: phase(raw.revision), evidence: phase(raw.evidence),
      timing: Object.fromEntries([...TIMINGS, ["total", "Total"]].filter(([key]) => number(raw.timing_ms[key]) !== null).map(([key]) => [key, raw.timing_ms[key]])),
    };
  }
  function runtimeData(raw) {
    if (!object(raw) || raw.diagnostics_enabled !== true || typeof raw.ollama_reachable !== "boolean" || typeof raw.chroma_accessible !== "boolean") throw new Error("Invalid runtime");
    return {
      generation_model: choice(raw.generation_model, ["qwen3:4b-instruct"]), embedding_model: choice(raw.embedding_model, ["qwen3-embedding:0.6b"]),
      ollama_reachable: boolean(raw.ollama_reachable), required_models_available: boolean(raw.required_models_available), chroma_accessible: boolean(raw.chroma_accessible),
      document_count: integer(raw.document_count), vector_record_count: integer(raw.vector_record_count), embedding_dimension: integer(raw.embedding_dimension),
      max_concurrent_chats: integer(raw.max_concurrent_chats),
      budgets: Object.fromEntries(["simple", "medium", "complex"].map((key) => [key, integer(raw.adaptive_answer_budgets?.[key])])),
    };
  }

  function create() {
    const find = (id) => document.querySelector(`#${id}`);
    const button = find("rag-process-open"), dialog = find("rag-process-dialog"), closeButton = find("rag-process-close");
    const stateText = find("rag-process-status"), body = find("rag-process-body"), runtimeBody = find("rag-runtime-body"), badge = find("rag-demo-badge"), runtimeDetails = find("rag-runtime-details");
    if (![button, dialog, closeButton, stateText, body, runtimeBody, badge, runtimeDetails].every(Boolean)) return { remember() {}, select() {} };
    const bindings = new Map();
    let target = null;
    let availability = "unknown";
    let ticket = 0;
    let runtimeCache = null;
    let runtimePending = null;
    const key = (conversationId, messageId) => `${conversationId}/${messageId}`;
    function refresh() {
      button.hidden = !target || availability === "disabled";
      button.disabled = !target || !bindings.has(target);
      button.title = button.disabled ? "Detail proses untuk jawaban ini tidak tersedia setelah reload atau tanpa request ID." : "Lihat proses untuk jawaban terakhir di percakapan ini";
      badge.hidden = availability !== "enabled";
    }
    const element = (tag, className, text) => {
      const node = document.createElement(tag);
      if (className) node.className = className;
      if (text !== undefined) node.textContent = text;
      return node;
    };
    function section(parent, title, caption) {
      const node = element("section", "rag-section");
      node.append(element("h3", "", title));
      if (caption) node.append(element("p", "rag-caption", caption));
      parent.append(node);
      return node;
    }
    function facts(parent, items) {
      const list = element("dl", "rag-facts");
      for (const [label, value] of items) list.append(element("dt", "", label), element("dd", "", value === null || value === undefined ? "—" : String(value)));
      parent.append(list);
    }
    function renderRuntime(runtime) {
      runtimeBody.replaceChildren();
      if (!runtime) { runtimeBody.append(element("p", "rag-caption", "Informasi runtime sedang tidak tersedia. Trace jawaban tetap diperiksa secara terpisah.")); return; }
      facts(runtimeBody, [
        ["Model generation", runtime.generation_model], ["Model embedding", runtime.embedding_model], ["Ollama terjangkau", yesNo(runtime.ollama_reachable)],
        ["Model wajib terkonfirmasi", yesNo(runtime.required_models_available)], ["Chroma terakses", yesNo(runtime.chroma_accessible)],
        ["Dokumen aktif", runtime.document_count], ["Vector records", runtime.vector_record_count], ["Dimensi embedding", runtime.embedding_dimension],
        ["Chat bersamaan maksimum", runtime.max_concurrent_chats], ...Object.entries(runtime.budgets).map(([name, value]) => [`Budget ${name.toUpperCase()}`, value]),
      ]);
    }
    function renderTrace(trace) {
      const summary = section(body, "Request terakhir yang cocok", "Trace ini berasal dari backend, bukan rekonstruksi dari isi percakapan.");
      facts(summary, [["Request ID", trace.request_id], ["Total backend", duration(trace.timing.total ?? null)], ["Status respons", trace.status === "completed" ? "Selesai" : "Gagal"]]);
      const phases = section(body, "Alur RAG", "Status menunjukkan apa yang tercatat, termasuk tahap yang dilewati.");
      const status = (value) => ({ completed: "Selesai", skipped: "Dilewati", not_run: "Belum dijalankan", failed: "Gagal", pass: "Pass", revise: "Meminta revisi", invalid: "Fallback · hasil tidak valid", selected: "Selesai", fallback: "Fallback", empty: "Tanpa evidence terpilih", not_applicable: "Tidak berlaku" }[value] || "Tidak tercatat");
      const list = element("ol", "rag-stages");
      const rows = [
        ["Rewrite", trace.rewrite.fallback_used ? "Fallback" : trace.rewrite.used === false ? "Dilewati" : trace.rewrite.used === true ? "Selesai" : "Tidak tercatat"],
      ];
      if (trace.route.query_type || trace.timing.routing !== undefined) rows.push(["Routing", trace.route.query_type ? "Selesai" : "Tidak tercatat"]);
      if (trace.retrieval.primary_chunks !== null || trace.timing.retrieval !== undefined) rows.push(["Retrieval", trace.retrieval.primary_chunks !== null ? "Selesai" : "Tidak tercatat"]);
      if (trace.context.chunks !== null || trace.timing.context !== undefined) rows.push(["Context", trace.context.chunks !== null ? "Selesai" : "Tidak tercatat"]);
      rows.push(["Generation", status(trace.generation.status)], ["Verification", status(trace.verification.status)]);
      if (trace.verification.revision_used === true || ["completed", "failed"].includes(trace.revision.status)) rows.push(["Revision", status(trace.revision.status)]);
      rows.push(["Evidence", status(trace.evidence.status)], ["Answer", trace.status === "completed" ? "Respons selesai" : "Respons gagal"]);
      for (const [name, value] of rows) {
        const row = element("li", "rag-stage");
        row.append(element("span", "rag-stage-name", name), element("span", "rag-stage-status", value));
        list.append(row);
      }
      phases.append(list);
      const routing = section(body, "Routing", "Rewrite membuat pertanyaan mandiri bila context percakapan diperlukan.");
      facts(routing, [["Query type", trace.route.query_type], ["Topik", trace.route.topics.length ? trace.route.topics.join(", ") : null], ["Subquery", trace.route.subquery_count], ["Rewrite digunakan", yesNo(trace.rewrite.used)]]);
      const retrieval = section(body, "Retrieval & context", "Retrieval mencari bagian relevan; expansion dapat menambahkan bagian pada halaman yang sama.");
      facts(retrieval, [["Primary chunks", trace.retrieval.primary_chunks], ["Context chunks tercatat", trace.context.chunks], ["Dokumen dalam context", trace.context.source_count]]);
      retrieval.append(element("p", "rag-caption", "Filename, halaman, chunk ID, dan distance tidak disimpan pada trace backend ini. Sumber jawaban tetap tersedia pada citation."));
      const generation = section(body, "Generation", "Budget adalah batas maksimum, bukan token yang digunakan. Actual berasal dari eval_count backend.");
      const revised = trace.verification.revision_used === true;
      facts(generation, [["Model", trace.generation.model], ["Configured budget", trace.generation.budget], [revised ? "Actual output awal (token)" : "Actual output (token)", trace.generation.eval_count], ["Done reason", trace.generation.done_reason], ["Durasi generation awal", duration(trace.timing.generation ?? null)]]);
      const verification = section(body, "Verification", "Verifier memeriksa draft sebelum jawaban akhir; fallback bukan otomatis kegagalan chat.");
      facts(verification, [["Verdict", trace.verification.status], ["Revision digunakan", yesNo(trace.verification.revision_used)]]);
      if (revised) facts(verification, [["Status revision", trace.revision.status], ["Actual output revision (token)", trace.revision.eval_count], ["Done reason revision", trace.revision.done_reason]]);
      const evidence = section(body, "Evidence", "Evidence selector memilih sumber untuk mendukung citation.");
      facts(evidence, [["Status selector", trace.evidence.status], ["Candidates", trace.evidence.candidates], ["Selected", trace.evidence.selected], ["Fallback digunakan", yesNo(trace.evidence.fallback_used)]]);
      if (trace.evidence.fallback_used) evidence.append(element("p", "rag-caption", "Evidence selector menggunakan fallback. Citation mengikuti hasil pipeline existing."));
      const timing = section(body, "Durasi pipeline", "Durasi menunjukkan waktu yang tercatat backend. Sebagian tahap bersarang/inklusif; jangan dijumlahkan. Ini bukan waktu decoding model saja.");
      const entries = TIMINGS.filter(([name]) => trace.timing[name] !== undefined);
      const maximum = Math.max(1, ...Object.values(trace.timing));
      for (const [name, label] of entries) {
        const row = element("div", "rag-timing-row");
        const heading = element("div", "rag-timing-heading");
        heading.append(element("span", "", label), element("span", "", duration(trace.timing[name])));
        const track = element("div", "rag-timing-track");
        track.setAttribute("aria-hidden", "true");
        const bar = element("span", "rag-timing-bar");
        bar.style.width = `${Math.min(100, trace.timing[name] / maximum * 100)}%`;
        track.append(bar); row.append(heading, track); timing.append(row);
      }
      if (!entries.length) timing.append(element("p", "rag-caption", "Durasi tahap tidak tercatat."));
      facts(timing, [["Total backend (terpisah)", duration(trace.timing.total ?? null)]]);
    }
    async function read(url) {
      const response = await fetch(url, { method: "GET", cache: "no-store" });
      if (response.status === 404) return { disabled: true };
      if (!response.ok) throw new Error("Unavailable diagnostics");
      return { data: await response.json() };
    }
    async function runtime() {
      if (runtimeCache) return { data: runtimeCache };
      if (!runtimePending) runtimePending = read("/diagnostics/runtime").then((result) => {
        if (result.disabled) return result;
        runtimeCache = runtimeData(result.data);
        return { data: runtimeCache };
      }).finally(() => { runtimePending = null; });
      return runtimePending;
    }
    function close() {
      ++ticket;
      dialog.close(); body.replaceChildren(); runtimeBody.replaceChildren(); stateText.textContent = "";
      if (!button.hidden && !button.disabled) button.focus({ preventScroll: true });
      else document.querySelector("#question")?.focus({ preventScroll: true });
    }
    async function open() {
      if (!target || !bindings.has(target) || availability === "disabled") return;
      const currentTicket = ++ticket, currentTarget = target, expected = bindings.get(target);
      body.replaceChildren(); runtimeBody.replaceChildren();
      runtimeDetails.open = false;
      stateText.textContent = "Memuat detail proses...";
      dialog.showModal(); closeButton.focus();
      let system;
      try { system = await runtime(); } catch { system = {}; }
      if (currentTicket !== ticket || currentTarget !== target) return;
      if (system.disabled) {
        availability = "disabled"; refresh(); stateText.textContent = "Mode demo RAG tidak aktif."; renderRuntime(null); return;
      }
      renderRuntime(system.data || null);
      if (system.data) { availability = "enabled"; refresh(); }
      try {
        const result = await read("/diagnostics/last-chat");
        if (currentTicket !== ticket || currentTarget !== target) return;
        if (result.disabled) { availability = "disabled"; refresh(); stateText.textContent = "Mode demo RAG tidak aktif."; return; }
        const trace = traceData(result.data);
        availability = "enabled"; refresh();
        if (!trace) { stateText.textContent = "Belum ada trace request terakhir pada runtime ini."; return; }
        if (trace.request_id !== expected) { stateText.textContent = "Detail proses untuk jawaban ini tidak tersedia. Trace terakhir pada runtime ini milik request lain."; return; }
        stateText.textContent = "Request ID cocok dengan jawaban terakhir pada percakapan yang dipilih.";
        renderTrace(trace);
      } catch {
        if (currentTicket === ticket && currentTarget === target) stateText.textContent = "Detail proses sedang tidak tersedia atau respons tidak dapat dibaca. Chat tetap dapat digunakan.";
      }
    }
    button.addEventListener("click", open);
    closeButton.addEventListener("click", close);
    dialog.addEventListener("cancel", (event) => { event.preventDefault(); close(); });
    refresh();
    return Object.freeze({
      remember(conversationId, messageId, requestId) {
        if (typeof requestId !== "string" || !REQUEST_ID.test(requestId)) return;
        bindings.set(key(conversationId, messageId), requestId);
        while (bindings.size > 200) bindings.delete(bindings.keys().next().value);
      },
      select(conversationId, messageId) {
        const next = messageId ? key(conversationId, messageId) : null;
        if (next !== target) { if (dialog.open) close(); else ++ticket; }
        target = next; refresh();
      },
    });
  }
  globalThis.RagExplainability = Object.freeze({ create });
})();
