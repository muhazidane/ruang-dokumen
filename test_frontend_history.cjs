// Uji payload/history UI tanpa framework atau koneksi ke model.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class Element {
  constructor() {
    this.children = [];
    this.listeners = {};
    this.style = {};
    this.value = "";
    this.scrollHeight = 100;
    this.scrollTop = 0;
    this.clientHeight = 100;
    this.disabled = false;
    this.attributes = {};
    this.scrollCalls = [];
    this.dataset = {};
    this.open = false;
    this.files = [];
  }
  addEventListener(type, handler) { this.listeners[type] = handler; }
  append(...children) {
    children.forEach((child) => { child.parent = this; this.children.push(child); });
  }
  prepend(child) { child.parent = this; this.children.unshift(child); }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  showModal() { this.open = true; }
  close() { this.open = false; }
  click() { return this.listeners.click?.(); }
  remove() { this.parent.children = this.parent.children.filter((child) => child !== this); }
  querySelector(selector) { return this.children.find((child) => child.className === selector.slice(1)); }
  setAttribute(name, value) { this.attributes[name] = value; }
  removeAttribute(name) { delete this.attributes[name]; }
  scrollTo(options) { this.scrollCalls.push(options); this.scrollTop = Math.max(0, Math.min(options.top, this.scrollHeight - this.clientHeight)); }
  getBoundingClientRect() { return { top: 0 }; }
  focus() { this.focused = true; }
}

function memoryStorage(initial = null) {
  const values = new Map(initial === null ? [] : [["ruang-dokumen.conversations.v1", initial]]);
  return { values, getItem: (key) => values.get(key) ?? null, setItem: (key, value) => values.set(key, value) };
}

function setup(options = {}) {
  const elements = Object.fromEntries([
    "chat-form", "question", "send-button", "send-label", "messages", "conversation", "welcome", "input-error",
    "conversation-select", "new-conversation", "rename-conversation", "delete-conversation", "conversation-storage-status",
    "conversation-dialog", "conversation-dialog-form", "conversation-dialog-title", "conversation-dialog-description",
    "conversation-rename-fields", "conversation-title-input", "conversation-title-error", "conversation-dialog-cancel", "conversation-dialog-confirm",
  ].map((id) => [id, new Element()]));
  const requests = [];
  const html = fs.readFileSync(path.join(__dirname, "frontend/index.html"), "utf8");
  for (const match of html.matchAll(/\bid="([^"]+)"/g)) elements[match[1]] ||= new Element();
  const suggestions = [...html.matchAll(/data-question="([^"]+)"/g)].map((match) => {
    const button = new Element();
    button.dataset = { question: match[1] };
    return button;
  });
  const requestHeaders = [];
  const responses = [];
  const diagnosticRequests = [];
  const diagnosticReplies = [];
  const headerReads = [];
  const storage = options.storage || memoryStorage();
  // Horloge deterministic: tidak ada sleep atau timer wall-clock dalam UX tests.
  let now = 0;
  let timerId = 0;
  const timers = new Map();
  const clock = {
    get pending() { return timers.size; },
    get now() { return now; },
    advance(milliseconds) {
      const end = now + milliseconds;
      while (true) {
        const next = [...timers.entries()].sort((a, b) => a[1].at - b[1].at).find(([, timer]) => timer.at <= end);
        if (!next) break;
        now = next[1].at;
        timers.delete(next[0]);
        next[1].callback();
      }
      now = end;
    },
  };
  const context = vm.createContext({
    localStorage: storage,
    setTimeout: (callback, delay) => { const id = ++timerId; timers.set(id, { callback, at: now + delay }); return id; },
    clearTimeout: (id) => timers.delete(id),
    document: {
      querySelector: (selector) => elements[selector.slice(1)],
      querySelectorAll: (selector) => selector === ".suggestion" ? suggestions : [],
      createElement: () => new Element(),
    },
    FormData: class { append() {} },
    fetch: async (url, options = {}) => {
      if (url === "/documents") return { ok: true, status: 200, json: async () => ({ documents: [{ source_file: "Cuti.pdf", page_count: 2, chunk_count: 4 }], upload_limit_bytes: 10485760 }) };
      if (url.startsWith("/diagnostics/")) {
        diagnosticRequests.push({ url, options });
        const next = diagnosticReplies.shift() || { status: 404 };
        if (next.wait) await next.wait;
        if (next.error) throw new TypeError("Private diagnostics transport error");
        return { ok: (next.status ?? 200) < 400, status: next.status ?? 200, json: async () => {
          if (next.jsonError) throw new Error("Private non-JSON body");
          return next.data;
        } };
      }
      requestHeaders.push({ ...options.headers });
      requests.push({ url, ...JSON.parse(options.body) });
      const next = responses.shift() || { ok: true, answer: "Jawaban uji.", sources: [] };
      if (next.wait) await next.wait;
      return { ok: next.ok, status: next.status ?? (next.ok ? 200 : 500), headers: { get(name) { headerReads.push(name); return name === "X-Request-ID" ? next.requestId ?? null : null; } }, json: async () => {
        if (next.jsonError) throw new Error("upstream HTML instead of JSON");
        return next;
      } };
    },
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname, "frontend/conversations.js"), "utf8"), context);
  if (options.includeDiagnostics) vm.runInContext(fs.readFileSync(path.join(__dirname, "frontend/explainability.js"), "utf8"), context);
  vm.runInContext(fs.readFileSync(path.join(__dirname, "frontend/app.js"), "utf8"), context);
  if (options.includeDocuments) vm.runInContext(fs.readFileSync(path.join(__dirname, "frontend/documents.js"), "utf8"), context);
  async function send(question) {
    elements.question.value = question;
    await elements["chat-form"].listeners.submit({ preventDefault() {} });
  }
  const store = vm.runInContext("conversations", context);
  const snapshot = () => JSON.parse(JSON.stringify(store.snapshot()));
  const select = (id) => { elements["conversation-select"].value = id; elements["conversation-select"].listeners.change(); };
  const newChat = () => elements["new-conversation"].listeners.click();
  const rename = (title) => {
    elements["rename-conversation"].listeners.click();
    elements["conversation-title-input"].value = title;
    elements["conversation-dialog-form"].listeners.submit({ preventDefault() {} });
  };
  const confirm = () => elements["conversation-dialog-form"].listeners.submit({ preventDefault() {} });
  return { elements, requests, responses, send, clock, requestHeaders, suggestions, storage, store, snapshot, select, newChat, rename, confirm, factory: context.ConversationStore, diagnosticRequests, diagnosticReplies, headerReads };
}

test("empty state memiliki empat saran yang mengisi composer tanpa request otomatis", () => {
  const ui = setup();
  assert.equal(ui.suggestions.length, 4);
  for (const button of ui.suggestions) {
    button.listeners.click();
    assert.equal(ui.elements.question.value, button.dataset.question);
    assert.equal(ui.elements.question.focused, true);
    assert.equal(ui.requests.length, 0);
  }
});

test("batas 4000 karakter menolak input programatik sebelum message, history, dan loading", async () => {
  const ui = setup();
  await ui.send("a".repeat(4001));
  assert.equal(ui.requests.length, 0);
  assert.equal(ui.elements.messages.children.length, 0);
  assert.equal(ui.clock.pending, 0);
  assert.equal(ui.elements.question.attributes["aria-invalid"], "true");
  assert.equal(ui.elements["send-button"].disabled, false);
  await ui.send("a".repeat(4000));
  assert.equal(ui.requests.length, 1);
  assert.deepEqual(ui.requests[0].history, []);
});

test("jawaban panjang mempertahankan paragraf, daftar, dan teks mirip HTML secara literal", async () => {
  const ui = setup();
  const answer = ("Paragraf pembuka.\n\n1. Tahap pertama\n- Bukti pengeluaran\n\n<code>data & nilai</code>\n\n").repeat(40);
  ui.responses.push({ ok: true, answer, sources: [] });
  await ui.send("Jelaskan lengkap");
  const message = ui.elements.messages.children.at(-1);
  assert.equal(message.querySelector(".message-text").textContent, answer);
  assert.equal(message.querySelector(".message-text").children.length, 0);
  assert.equal(message.className.includes("message--error"), false);
});

test("not-found tenang tanpa sumber, jawaban normal tanpa badge sukses", async () => {
  const ui = setup();
  ui.responses.push({ ok: true, answer: "Informasi tidak ditemukan dalam dokumen yang tersedia.", sources: [] });
  await ui.send("Hal di luar dokumen");
  const message = ui.elements.messages.children.at(-1);
  assert.ok(message.className.includes("message--not-found"));
  assert.equal(descendants(message).some((node) => /source-link|sources/.test(node.className)), false);
  await ui.send("Pertanyaan berikut");
  assert.equal(ui.elements.messages.children.at(-1).className.includes("message--not-found"), false);
});

test("Enter submit, Shift Enter dan IME tidak submit", () => {
  const ui = setup();
  let submitted = 0;
  let prevented = 0;
  ui.elements["chat-form"].requestSubmit = () => { submitted++; };
  const keydown = ui.elements.question.listeners.keydown;
  keydown({ key: "Enter", shiftKey: true, preventDefault() { prevented++; } });
  keydown({ key: "Enter", isComposing: true, preventDefault() { prevented++; } });
  assert.equal(submitted, 0);
  keydown({ key: "Enter", preventDefault() { prevented++; } });
  assert.equal(submitted, 1);
  assert.equal(prevented, 1);
});

test("struktur portfolio tetap berlabel, max length, reduced motion, tanpa raw endpoint/credential", () => {
  const read = (name) => fs.readFileSync(path.join(__dirname, "frontend", name), "utf8");
  const html = read("index.html");
  const css = read("style.css");
  assert.match(html, /<aside[^>]*class="knowledge-area"/);
  assert.match(html, /<details id="knowledge-panel"[^>]*open>/);
  assert.match(html, /<label for="question"/);
  assert.match(html, /id="question"[^>]*maxlength="4000"/);
  assert.match(html, /href="#question"/);
  assert.match(html, /Qwen · Local/);
  assert.match(css, /prefers-reduced-motion/);
  assert.match(css, /max-width:\s*68ch/);
  assert.match(css, /white-space:\s*pre-wrap/);
  for (const code of [html, read("app.js"), read("documents.js")]) {
    assert.doesNotMatch(code, /\/diagnostics\//);
    assert.doesNotMatch(code, /\b(?:localStorage|sessionStorage)\./);
  }
});

function pendingResponse(ui, response = { ok: true, answer: "Jawaban uji.", sources: [] }) {
  let release;
  const wait = new Promise((resolve) => { release = resolve; });
  ui.responses.push({ ...response, wait });
  return release;
}

function progress(ui) {
  return descendants(ui.elements.messages).find((node) => node.className === "progress-status");
}

test("pertanyaan kedua membawa pasangan pesan sebelumnya, tanpa mengulang pertanyaan baru", async () => {
  const ui = setup();
  ui.responses.push({ ok: true, answer: "Ajukan reimbursement.", sources: [] });
  await ui.send("Bagaimana cara reimbursement?");
  await ui.send("Kalau batas waktunya?");
  assert.deepEqual(ui.requests[0].history, []);
  assert.deepEqual(ui.requests[1], {
    url: "/chat", question: "Kalau batas waktunya?",
    history: [
      { role: "user", content: "Bagaimana cara reimbursement?" },
      { role: "assistant", content: "Ajukan reimbursement." },
    ],
  });
  assert.equal(ui.elements["send-button"].disabled, false);
});

test("history backend dibatasi tiga turn dan browser dengan storage baru mulai kosong", async () => {
  const ui = setup();
  for (let index = 0; index < 6; index++) await ui.send(`Pertanyaan ${index}`);
  assert.equal(ui.requests[5].history.length, 6);
  assert.equal(ui.requests[5].history[0].content, "Pertanyaan 2");
  assert.equal(ui.requests[5].history[5].role, "assistant");
  const reloaded = setup();
  await reloaded.send("Kalau batas waktunya?");
  assert.deepEqual(reloaded.requests[0].history, []);
});

test("input kosong dan jawaban error tidak masuk history", async () => {
  const ui = setup();
  await ui.send("  ");
  assert.equal(ui.requests.length, 0);
  await ui.send("Pertanyaan berhasil");
  ui.responses.push({ ok: false, detail: "Ollama tidak aktif." });
  await ui.send("Pertanyaan gagal");
  await ui.send("Coba lagi");
  assert.deepEqual(ui.requests[2].history, ui.requests[1].history);
  assert.equal(ui.elements["send-button"].disabled, false);
});

test("Ollama mati: loading berhenti, pesan aman, tombol pulih dan gagal tidak masuk history", async () => {
  const ui = setup();
  let release;
  const wait = new Promise((resolve) => { release = resolve; });
  ui.responses.push({ ok: false, status: 503, code: "AI_UNAVAILABLE",
    detail: "connection refused localhost:11434", request_id: "developer-only-id", wait });
  const pending = ui.send("Berapa cuti tahunan?");
  assert.equal(ui.elements["send-button"].disabled, true);
  assert.equal(ui.elements["send-label"].textContent, "Menunggu");
  assert.ok(ui.elements.messages.children.some((node) => node.className.includes("message--loading")));
  // Submit ganda saat pending tidak mengirim request kedua.
  await ui.elements["chat-form"].listeners.submit({ preventDefault() {} });
  assert.equal(ui.requests.length, 1);
  release();
  await pending;
  assert.equal(ui.elements["send-button"].disabled, false);
  assert.equal(ui.elements["send-label"].textContent, "Kirim");
  assert.equal(ui.elements.question.value, "Berapa cuti tahunan?");
  assert.equal(ui.elements.messages.children.some((node) => node.className.includes("message--loading")), false);
  const message = ui.elements.messages.children.at(-1);
  assert.ok(message.className.includes("message--error"));
  assert.equal(message.querySelector(".message-text").textContent, "Layanan AI sedang tidak tersedia.");
  assert.equal(descendants(message).some((node) => node.className === "sources"), false);
  await ui.send("Coba lagi");
  assert.deepEqual(ui.requests[1].history, []);
  assert.equal(ui.elements.messages.children.at(-1).querySelector(".message-text").textContent, "Jawaban uji.");
});

test("HTTP dependency error non-JSON/legacy tetap aman dan loading berhenti", async () => {
  for (const status of [502, 503, 504]) {
    for (const jsonError of [false, true]) {
      const ui = setup();
      ui.responses.push({ ok: false, status, detail: "Ollama internal error localhost:11434", jsonError });
      await ui.send("Pertanyaan");
      assert.equal(ui.elements.messages.children.at(-1).querySelector(".message-text").textContent,
        "Layanan AI sedang tidak tersedia.");
      assert.equal(ui.elements["send-button"].disabled, false);
      assert.equal(ui.elements.messages.children.some((node) => node.className.includes("message--loading")), false);
    }
  }
});

test("kode knowledge base dan validasi input tetap menampilkan pesan yang sesuai", async () => {
  const ui = setup();
  ui.responses.push({ ok: false, status: 503, code: "KNOWLEDGE_BASE_UNAVAILABLE", detail: "Layanan dokumen sedang tidak tersedia." });
  await ui.send("Pertanyaan");
  assert.equal(ui.elements.messages.children.at(-1).querySelector(".message-text").textContent,
    "Layanan dokumen sedang tidak tersedia.");
  ui.responses.push({ ok: false, status: 400, detail: "Pertanyaan tidak boleh kosong." });
  await ui.send("Pertanyaan lain");
  assert.equal(ui.elements.messages.children.at(-1).querySelector(".message-text").textContent,
    "Pertanyaan tidak boleh kosong.");
});

test("isi history panjang dipotong sebelum dikirim", async () => {
  const ui = setup();
  ui.responses.push({ ok: true, answer: "a".repeat(3000), sources: [] });
  await ui.send("q".repeat(3000));
  await ui.send("Lalu?");
  assert.equal(ui.requests[1].history[0].content.length, 2000);
  assert.equal(ui.requests[1].history[1].content.length, 2000);
});

function descendants(element) {
  return element.children.flatMap((child) => [child, ...descendants(child)]);
}

test("sumber menampilkan file, halaman, chunk dan excerpt sebagai teks aman", async () => {
  const ui = setup();
  const quote = '<img src=x onerror=alert(1)> Hak cuti 14 hari kerja.';
  ui.responses.push({ ok: true, answer: "Hak cuti 14 hari kerja.", sources: [
    { source_file: "Cuti.pdf", page_number: 2, chunk_number: 3, excerpt: quote },
  ] });
  await ui.send("Berapa cuti tahunan?");
  const nodes = descendants(ui.elements.messages);
  assert.equal(nodes.find((node) => node.className === "source-name").textContent, "Cuti.pdf");
  assert.equal(nodes.find((node) => node.className === "source-page").textContent, "Halaman 2 · Chunk 3");
  const excerpt = nodes.find((node) => node.className === "source-excerpt");
  assert.equal(excerpt.textContent, quote);
  assert.equal(excerpt.children.length, 0);
});

test("source lama tanpa excerpt tetap ditampilkan dan not-found tidak memiliki sumber", async () => {
  const ui = setup();
  ui.responses.push({ ok: true, answer: "Katalog dokumen.", sources: [{ source_file: "Cuti.pdf", page_number: 1 }] });
  await ui.send("Dokumen apa saja?");
  assert.equal(descendants(ui.elements.messages).filter((node) => node.className === "source-excerpt").length, 0);
  assert.equal(descendants(ui.elements.messages).filter((node) => node.className === "source-link").length, 0);
  ui.responses.push({ ok: true, answer: "Informasi tidak ditemukan dalam dokumen yang tersedia.", sources: [] });
  await ui.send("Berapa bonus Lebaran?");
  const last = ui.elements.messages.children.at(-1);
  assert.equal(descendants(last).filter((node) => node.className === "sources").length, 0);
  assert.equal(descendants(last).filter((node) => node.className === "source-link").length, 0);
});

test("Buka sumber memakai filename terencode dan fragment halaman di tab baru", async () => {
  const ui = setup();
  ui.responses.push({ ok: true, answer: "Hak cuti 14 hari kerja.", sources: [
    { source_file: "SOP Cuti Café.pdf", page_number: 3, chunk_number: 2, excerpt: "Hak cuti 14 hari kerja." },
  ] });
  await ui.send("Berapa cuti tahunan?");
  const link = descendants(ui.elements.messages).find((node) => node.className === "source-link");
  assert.equal(link.textContent, "Buka sumber");
  assert.equal(link.href, "/documents/file/SOP%20Cuti%20Caf%C3%A9.pdf#page=3");
  assert.equal(link.target, "_blank");
  assert.equal(link.rel, "noopener noreferrer");
});

test("citation malformed atau non-PDF tidak membuat link arbitrary", async () => {
  const ui = setup();
  const valid = { source_file: "Cuti.pdf", page_number: 1, chunk_number: 2, excerpt: "Hak cuti." };
  const sources = [
    { ...valid, source_file: "../../rahasia.pdf" },
    { ...valid, source_file: "javascript:alert(1)" },
    { ...valid, source_file: "x.pdf#page=999" },
    { ...valid, source_file: "x.txt" },
    { ...valid, page_number: 0 },
    { ...valid, page_number: "1#x" },
    { ...valid, chunk_number: null },
    { ...valid, excerpt: "" },
  ];
  ui.responses.push({ ok: true, answer: "Jawaban uji.", sources });
  await ui.send("Pertanyaan uji?");
  assert.equal(descendants(ui.elements.messages).filter((node) => node.className === "source-link").length, 0);
});

test("17B-A user dan progress muncul segera sebelum backend selesai", async () => {
  const ui = setup();
  const release = pendingResponse(ui);
  const pending = ui.send("Berapa hari cuti?");
  assert.equal(ui.elements.messages.children[0].querySelector(".message-text").textContent, "Berapa hari cuti?");
  assert.equal(ui.elements.question.value, "");
  assert.equal(progress(ui).textContent, "Sedang memproses pertanyaan...");
  assert.equal(descendants(ui.elements.messages).filter((node) => node.className === "loading-dot").length, 3);
  assert.equal(progress(ui).attributes.role, "status");
  assert.equal(progress(ui).attributes["aria-live"], "polite");
  assert.equal(progress(ui).attributes["aria-atomic"], "true");
  assert.equal(ui.elements["chat-form"].attributes["aria-busy"], "true");
  assert.equal(ui.elements["send-button"].disabled, true);
  assert.equal(ui.elements.question.disabled, false);
  // Enter berulang tidak memanggil requestSubmit saat request aktif.
  ui.elements.question.listeners.keydown({ key: "Enter", preventDefault() {} });
  assert.equal(ui.requests.length, 1);
  release();
  await pending;
});

test("17B-A tiga status generik berubah pada 3 dan 10 detik tanpa polling", async () => {
  const ui = setup();
  const release = pendingResponse(ui);
  const pending = ui.send("Pertanyaan");
  assert.equal(ui.clock.pending, 2);
  ui.clock.advance(2999);
  assert.equal(progress(ui).textContent, "Sedang memproses pertanyaan...");
  ui.clock.advance(1);
  assert.equal(progress(ui).textContent, "Ruang Dokumen sedang mencari informasi dan menyusun jawaban...");
  ui.clock.advance(6999);
  assert.ok(!progress(ui).textContent.startsWith("Masih"));
  ui.clock.advance(1);
  assert.equal(progress(ui).textContent, "Masih memproses. Terima kasih sudah menunggu.");
  ui.clock.advance(90000);
  assert.equal(ui.requests.length, 1);
  assert.equal(ui.clock.pending, 0);
  release();
  await pending;
});

test("17B-A sukses membersihkan timer/progress dan mempertahankan citation", async () => {
  const ui = setup();
  const release = pendingResponse(ui, { ok: true, answer: "12 hari kerja.", sources: [
    { source_file: "Cuti.pdf", page_number: 2, chunk_number: 1, excerpt: "12 hari kerja.", evidence_id: "Cuti.pdf|2|1" },
  ] });
  const pending = ui.send("Berapa cuti?");
  ui.clock.advance(3500);
  release();
  await pending;
  assert.equal(progress(ui), undefined);
  assert.equal(ui.clock.pending, 0);
  assert.equal(ui.elements["send-button"].disabled, false);
  assert.equal(ui.elements.question.disabled, false);
  assert.equal(ui.elements["chat-form"].attributes["aria-busy"], "false");
  assert.equal(ui.elements["send-label"].textContent, "Kirim");
  assert.equal(descendants(ui.elements.messages).find((node) => node.className === "source-link").href, "/documents/file/Cuti.pdf#page=2");
  const lastMessage = ui.elements.messages.children.at(-1);
  ui.clock.advance(100000);
  assert.equal(ui.elements.messages.children.at(-1), lastMessage);
  assert.equal(progress(ui), undefined);
});

test("17B-A error 503 membersihkan timer/progress dan menawarkan retry aman", async () => {
  const ui = setup();
  const release = pendingResponse(ui, { ok: false, status: 503, code: "AI_UNAVAILABLE", detail: "internal error" });
  const pending = ui.send("Pertanyaan gagal");
  ui.clock.advance(3000);
  release();
  await pending;
  assert.equal(progress(ui), undefined);
  assert.equal(ui.clock.pending, 0);
  assert.equal(ui.elements["send-button"].disabled, false);
  assert.equal(ui.elements.question.disabled, false);
  assert.equal(ui.elements["chat-form"].attributes["aria-busy"], "false");
  const error = ui.elements.messages.children.at(-1);
  assert.equal(error.querySelector(".message-text").textContent, "Layanan AI sedang tidak tersedia.");
  assert.equal(error.querySelector(".retry-button").textContent, "Coba lagi");
  ui.clock.advance(100000);
  assert.equal(progress(ui), undefined);
  assert.equal(ui.elements.messages.children[0].querySelector(".message-text").textContent, "Pertanyaan gagal");
});

test("17B-A respons cepat selesai tanpa minimum delay dan timer tidak tertinggal", async () => {
  const ui = setup();
  await ui.send("Pertanyaan cepat");
  assert.equal(ui.clock.now, 0);
  assert.equal(ui.clock.pending, 0);
  assert.equal(ui.elements.messages.children.length, 2);
  assert.equal(progress(ui), undefined);
});

test("17B-A timer request lama tidak mengubah status request berikutnya", async () => {
  const ui = setup();
  const firstRelease = pendingResponse(ui);
  const first = ui.send("Pertama");
  ui.clock.advance(2000);
  firstRelease();
  await first;
  const secondRelease = pendingResponse(ui);
  const second = ui.send("Kedua");
  ui.clock.advance(1000);
  assert.equal(progress(ui).textContent, "Sedang memproses pertanyaan...");
  ui.clock.advance(2000);
  assert.equal(progress(ui).textContent, "Ruang Dokumen sedang mencari informasi dan menyusun jawaban...");
  secondRelease();
  await second;
  assert.equal(ui.clock.pending, 0);
});

test("17B-A retry memakai pertanyaan/history sama tanpa duplicate user atau request", async () => {
  const ui = setup();
  await ui.send("Bagaimana reimbursement?");
  ui.responses.push({ ok: false, status: 503, code: "AI_UNAVAILABLE" });
  await ui.send("Kalau batas waktunya?");
  const retry = ui.elements.messages.children.at(-1).querySelector(".retry-button");
  const release = pendingResponse(ui);
  ui.elements.question.value = "Draf baru";
  const pending = retry.listeners.click();
  await retry.listeners.click();
  assert.equal(ui.requests.length, 3);
  assert.deepEqual(ui.requests[2], ui.requests[1]);
  assert.equal(ui.elements.messages.children.filter((node) => node.className.includes("message--user")).length, 2);
  assert.equal(ui.elements.question.value, "Draf baru");
  release();
  await pending;
  assert.equal(ui.elements.messages.children.some((node) => node.className.includes("message--error")), false);
  await ui.send("Lanjut");
  assert.deepEqual(ui.requests[3].history.map((message) => message.content),
    ["Bagaimana reimbursement?", "Jawaban uji.", "Kalau batas waktunya?", "Jawaban uji."]);
});

test("17B-A retry lama memakai history aslinya meski ada turn baru", async () => {
  const ui = setup();
  ui.responses.push({ ok: false, status: 503, code: "AI_UNAVAILABLE" });
  await ui.send("Pertanyaan gagal");
  const retry = ui.elements.messages.children.at(-1).querySelector(".retry-button");
  const release = pendingResponse(ui);
  const another = ui.send("Topik baru");
  assert.equal(retry.disabled, true);
  await retry.listeners.click();
  assert.equal(ui.requests.length, 2);
  release();
  await another;
  assert.equal(retry.disabled, false);
  await retry.listeners.click();
  assert.deepEqual(ui.requests[2].history, []);
  assert.equal(ui.requests[2].question, "Pertanyaan gagal");
});

test("17B-A tidak memaksa scroll saat user membaca pesan lama", async () => {
  const ui = setup();
  const release = pendingResponse(ui);
  const pending = ui.send("Pertanyaan");
  const conversation = ui.elements.conversation;
  conversation.scrollHeight = 1600;
  conversation.clientHeight = 300;
  conversation.scrollTop = 0;
  conversation.listeners.scroll();
  const before = conversation.scrollCalls.length;
  ui.clock.advance(11000);
  release();
  await pending;
  assert.equal(conversation.scrollCalls.length, before);
  assert.equal(conversation.scrollTop, 0);
});

test("17B-A final answer mengarahkan ke awal jawaban bukan akhir citation", async () => {
  const ui = setup();
  await ui.send("Pertanyaan");
  const calls = ui.elements.conversation.scrollCalls;
  assert.equal(calls[0].top, 100); // scroll segera menuju progress saat submit.
  assert.equal(calls.at(-1).top, 0); // awal answer, tanpa scroll-bottom pada finally.
});

test("17B-A CSS menjaga teks status dapat membungkus dan reduced-motion tetap ada", () => {
  const css = fs.readFileSync(path.join(__dirname, "frontend/style.css"), "utf8");
  assert.match(css, /\.progress-status\s*\{[^}]*min-width:\s*0;[^}]*overflow-wrap:\s*anywhere/);
  assert.match(css, /prefers-reduced-motion:\s*reduce/);
  assert.match(css, /animation:\s*none\s*!important/);
});

test("17D security errors are safe, clear progress/timers and never enter history", async () => {
  const cases = [
    [429, "Terlalu banyak permintaan. Silakan tunggu sebentar dan coba lagi."],
    [413, "Pesan terlalu panjang. Silakan ringkas pertanyaan Anda."],
    [422, "Permintaan tidak valid. Periksa isian Anda dan coba lagi."],
  ];
  for (const [status, expected] of cases) {
    for (const jsonError of [false, true]) {
      const ui = setup();
      const release = pendingResponse(ui, { ok: false, status, detail: "Traceback secret internal/path", jsonError });
      const pending = ui.send("Pertanyaan asli");
      ui.clock.advance(11000);
      release();
      await pending;
      assert.equal(ui.elements.messages.children.at(-1).querySelector(".message-text").textContent, expected);
      assert.equal(progress(ui), undefined);
      assert.equal(ui.clock.pending, 0);
      assert.equal(ui.elements["send-button"].disabled, false);
      await ui.send("Pertanyaan berikut");
      assert.deepEqual(ui.requests[1].history, []);
    }
  }
});

test("17D retry after 429 reuses one user message and the original history", async () => {
  const ui = setup();
  ui.responses.push({ ok: false, status: 429, detail: "unsafe limiter internals" });
  await ui.send("Tanyakan lagi");
  const retry = descendants(ui.elements.messages).find(node => node.className === "retry-button");
  await retry.listeners.click();
  assert.equal(ui.requests.length, 2);
  assert.equal(ui.requests[0].question, ui.requests[1].question);
  assert.equal(ui.elements.messages.children.filter(node => node.className.includes("message--user")).length, 1);
});

test("17D1 chat stays public and history contains no admin credential state", async () => {
  const ui = setup();
  await ui.send("Pertanyaan public");
  await ui.send("Lalu?");
  assert.ok(ui.requestHeaders.every(headers => Object.keys(headers).length === 1 && headers["Content-Type"] === "application/json"));
  assert.equal(JSON.stringify(ui.requests).includes("X-Admin-Token"), false);
  assert.equal(fs.readFileSync(path.join(__dirname, "frontend/app.js"), "utf8").includes("documentAdminToken"), false);
  assert.deepEqual(ui.requests[1].history.map(message => message.role), ["user", "assistant"]);
});

test("17E-B busy response clears progress, enables controls and keeps history clean", async () => {
  const ui = setup();
  const release = pendingResponse(ui, { ok: false, status: 503, code: "SERVICE_BUSY", detail: "SECRET internal exception" });
  const pending = ui.send("Pertanyaan asli");
  ui.clock.advance(11000);
  release();
  await pending;
  assert.equal(ui.elements.messages.children.at(-1).querySelector(".message-text").textContent,
    "Layanan sedang sibuk. Silakan coba lagi sebentar.");
  assert.equal(progress(ui), undefined);
  assert.equal(ui.clock.pending, 0);
  assert.equal(ui.elements["send-button"].disabled, false);
  const retry = descendants(ui.elements.messages).find(node => node.className === "retry-button");
  await retry.listeners.click();
  assert.deepEqual(ui.requests[1], ui.requests[0]);
  assert.deepEqual(ui.requests[1].history, []);
  assert.equal(ui.elements.messages.children.filter(node => node.className.includes("message--user")).length, 1);
  await ui.send("Lanjut");
  assert.deepEqual(ui.requests[2].history.map(message => message.content), ["Pertanyaan asli", "Jawaban uji."]);
});

test("17F-C first load versioned empty conversation dan new-chat kosong tidak menumpuk", () => {
  const ui = setup();
  const first = ui.snapshot();
  assert.equal(first.version, 1);
  assert.equal(first.conversations.length, 1);
  assert.equal(first.activeConversationId, first.conversations[0].id);
  assert.equal(first.conversations[0].title, "Percakapan baru");
  assert.deepEqual(first.conversations[0].messages, []);
  for (let i = 0; i < 10; i++) ui.newChat();
  assert.equal(ui.snapshot().conversations.length, 1);
  assert.equal(ui.elements.welcome.hidden, false);
  assert.equal(ui.requests.length, 0);
});

test("17F-C pertanyaan pertama memberi auto-title deterministik tanpa model call tambahan", async () => {
  const ui = setup();
  const question = "Jelaskan prosedur cuti dan persetujuan secara lengkap untuk seluruh karyawan";
  const release = pendingResponse(ui);
  const pending = ui.send(question);
  assert.equal(ui.store.active().title, question.slice(0, 47).trimEnd() + "…");
  assert.equal(ui.requests.length, 1);
  release(); await pending;
  await ui.send("Judul tidak berganti pada pertanyaan kedua");
  assert.equal(ui.store.active().title, question.slice(0, 47).trimEnd() + "…");
});

test("17F-C new chat mereset workspace/history tanpa reset panel dokumen", async () => {
  const ui = setup();
  await ui.send("Tentang reimbursement");
  const previous = ui.store.active().id;
  ui.elements["document-admin-token"].value = "fixture-only";
  ui.newChat();
  assert.notEqual(ui.store.active().id, previous);
  assert.equal(ui.elements.messages.children.length, 0);
  assert.equal(ui.elements.welcome.hidden, false);
  assert.equal(ui.elements["document-admin-token"].value, "fixture-only");
  await ui.send("Tentang cuti");
  assert.deepEqual(ui.requests[1].history, []);
});

test("17F-C switch memulihkan pesan/citation tanpa API dan follow-up terisolasi", async () => {
  const ui = setup();
  ui.responses.push({ ok: true, answer: "Reimbursement 30 hari.", sources: [{ source_file: "Klaim Kantor.pdf", page_number: 2, chunk_number: 3, excerpt: "Maksimal 30 hari." }] });
  await ui.send("Bagaimana reimbursement?");
  const a = ui.store.active().id;
  ui.newChat();
  await ui.send("Bagaimana cuti?");
  const b = ui.store.active().id;
  ui.select(a);
  assert.equal(ui.requests.length, 2);
  assert.equal(ui.elements.messages.children[0].querySelector(".message-text").textContent, "Bagaimana reimbursement?");
  assert.equal(descendants(ui.elements.messages).find((node) => node.className === "source-link").href, "/documents/file/Klaim%20Kantor.pdf#page=2");
  await ui.send("Kalau batas waktunya?");
  assert.deepEqual(ui.requests[2].history.map((m) => m.content), ["Bagaimana reimbursement?", "Reimbursement 30 hari."]);
  ui.select(b);
  await ui.send("Berapa hari?");
  assert.deepEqual(ui.requests[3].history.map((m) => m.content), ["Bagaimana cuti?", "Jawaban uji."]);
});

test("17F-C reload storage sama memulihkan active/title/citation dan tiga turn backend", async () => {
  const ui = setup();
  for (let i = 0; i < 5; i++) {
    ui.responses.push({ ok: true, answer: `Jawaban ${i}`, sources: [{ source_file: "Cuti.pdf", page_number: 1, chunk_number: 1, excerpt: "12 hari kerja" }] });
    await ui.send(`Pertanyaan ${i}`);
  }
  ui.rename("Riwayat cuti");
  const restored = setup({ storage: ui.storage });
  assert.equal(restored.store.active().id, ui.store.active().id);
  assert.equal(restored.store.active().title, "Riwayat cuti");
  assert.equal(restored.elements.messages.children.length, 10);
  assert.equal(descendants(restored.elements.messages).filter((n) => n.className === "source-link").length, 5);
  assert.equal(restored.requests.length, 0);
  await restored.send("Lanjutkan");
  assert.deepEqual(restored.requests[0].history.map((m) => m.content), ["Pertanyaan 2", "Jawaban 2", "Pertanyaan 3", "Jawaban 3", "Pertanyaan 4", "Jawaban 4"]);
});

test("17F-C rename trim, empty/max ditolak, dan tetap tidak ada network", () => {
  const ui = setup();
  ui.rename("  Topik karyawan  ");
  assert.equal(ui.store.active().title, "Topik karyawan");
  assert.equal(ui.elements["conversation-dialog"].open, false);
  ui.rename("   ");
  assert.equal(ui.store.active().title, "Topik karyawan");
  assert.equal(ui.elements["conversation-title-error"].hidden, false);
  assert.equal(ui.elements["conversation-dialog"].open, true);
  ui.rename("x".repeat(81));
  assert.equal(ui.store.active().title, "Topik karyawan");
  ui.rename("x".repeat(80));
  assert.equal(ui.store.active().title.length, 80);
  assert.equal(ui.requests.length, 0);
});

test("17F-C HTML/script title dirender sebagai text pada selector/dialog/reload", () => {
  const ui = setup();
  const title = '<img src=x onerror="alert(1)"> & <script>bad()</script>';
  ui.rename(title);
  const restored = setup({ storage: ui.storage });
  const option = restored.elements["conversation-select"].children[0];
  assert.equal(option.textContent, title);
  assert.equal(option.children.length, 0);
  restored.elements["delete-conversation"].listeners.click();
  assert.ok(restored.elements["conversation-dialog-description"].textContent.includes(title));
  assert.equal(restored.elements["conversation-dialog-description"].children.length, 0);
});

test("17F-C delete membutuhkan confirm; Escape dan Batal mempertahankan data/focus", async () => {
  const ui = setup();
  await ui.send("Jangan hapus tanpa konfirmasi");
  const before = ui.snapshot();
  ui.elements["delete-conversation"].listeners.click();
  assert.equal(ui.elements["conversation-dialog"].open, true);
  assert.equal(ui.elements["conversation-dialog-cancel"].focused, true);
  assert.deepEqual(ui.snapshot(), before);
  ui.elements["conversation-dialog"].listeners.cancel({ preventDefault() {} });
  assert.deepEqual(ui.snapshot(), before);
  assert.equal(ui.elements["delete-conversation"].focused, true);
  ui.elements["delete-conversation"].listeners.click();
  ui.elements["conversation-dialog-cancel"].listeners.click();
  assert.deepEqual(ui.snapshot(), before);
});

test("17F-C delete active memilih fallback; delete terakhir membuat satu empty state", async () => {
  const ui = setup();
  await ui.send("Pertama"); const a = ui.store.active().id;
  ui.newChat(); await ui.send("Kedua");
  ui.elements["delete-conversation"].listeners.click(); ui.confirm();
  assert.equal(ui.store.active().id, a);
  assert.equal(ui.elements.messages.children[0].querySelector(".message-text").textContent, "Pertama");
  ui.elements["delete-conversation"].listeners.click(); ui.confirm();
  assert.equal(ui.snapshot().conversations.length, 1);
  assert.equal(ui.store.active().messages.length, 0);
  assert.equal(ui.elements.welcome.hidden, false);
  assert.equal(ui.requests.length, 2);
});

test("17F-C semua navigation/mutation conversation terkunci selama chat aktif", async () => {
  const ui = setup();
  await ui.send("A"); const a = ui.store.active().id;
  ui.newChat(); const b = ui.store.active().id;
  const release = pendingResponse(ui); const pending = ui.send("B");
  for (const id of ["new-conversation", "conversation-select", "rename-conversation", "delete-conversation"]) assert.equal(ui.elements[id].disabled, true);
  ui.newChat(); ui.select(a); ui.elements["delete-conversation"].listeners.click(); ui.elements["rename-conversation"].listeners.click();
  assert.equal(ui.store.active().id, b);
  assert.equal(ui.elements["conversation-dialog"].open, false);
  release(); await pending;
  assert.equal(ui.snapshot().conversations.length, 2);
  assert.equal(ui.elements["conversation-select"].disabled, false);
});

test("17F-C reload ketika pending memulihkan user tanpa loading/error atau phantom history", async () => {
  const ui = setup(); await ui.send("Turn sukses");
  const release = pendingResponse(ui); const pending = ui.send("Sedang diminta");
  const raw = ui.storage.getItem(ui.factory.KEY);
  assert.doesNotMatch(raw, /progress-status|loading|timer|AbortController/);
  const restored = setup({ storage: memoryStorage(raw) });
  assert.equal(restored.elements.messages.children.length, 3);
  assert.equal(progress(restored), undefined);
  assert.equal(restored.elements["send-button"].disabled, false);
  await restored.send("Pertanyaan baru");
  assert.deepEqual(restored.requests[0].history.map((m) => m.content), ["Turn sukses", "Jawaban uji."]);
  release(); await pending;
});

test("17F-C SERVICE_BUSY/AI_UNAVAILABLE tidak menjadi permanent assistant atau history", async () => {
  for (const code of ["SERVICE_BUSY", "AI_UNAVAILABLE"]) {
    const ui = setup(); await ui.send("Sukses awal");
    ui.responses.push({ ok: false, status: 503, code }); await ui.send("Gagal sementara");
    assert.equal(ui.store.active().messages.length, 3); // two successful + unanswered user
    assert.equal(ui.store.active().messages.filter((m) => m.role === "assistant").length, 1);
    const restored = setup({ storage: ui.storage });
    assert.equal(descendants(restored.elements.messages).some((n) => n.className.includes("message--error")), false);
    await restored.send("Berikutnya");
    assert.deepEqual(restored.requests[0].history.map((m) => m.content), ["Sukses awal", "Jawaban uji."]);
  }
});

test("17F-C retry memperbarui satu user/assistant dan persistence tanpa duplicate conversation", async () => {
  const ui = setup(); ui.responses.push({ ok: false, status: 503, code: "AI_UNAVAILABLE" });
  await ui.send("Coba reimbursement");
  await ui.elements.messages.children.at(-1).querySelector(".retry-button").listeners.click();
  assert.equal(ui.snapshot().conversations.length, 1);
  assert.deepEqual(ui.store.active().messages.map((m) => m.role).join(","), "user,assistant");
  const restored = setup({ storage: ui.storage });
  assert.equal(restored.elements.messages.children.length, 2);
  assert.equal(ui.requests[1].question, ui.requests[0].question);
});

test("17F-C detached retry tidak bisa mengirim ke conversation lain", async () => {
  const ui = setup(); ui.responses.push({ ok: false, status: 503, code: "AI_UNAVAILABLE" });
  await ui.send("Gagal A");
  const retry = ui.elements.messages.children.at(-1).querySelector(".retry-button");
  ui.newChat(); await retry.listeners.click();
  assert.equal(ui.requests.length, 1);
  assert.equal(ui.store.active().messages.length, 0);
});

test("17F-C corrupt JSON fallback memory tanpa menimpa data lama atau merusak chat", async () => {
  const storage = memoryStorage("{ broken json"); const ui = setup({ storage });
  assert.equal(ui.elements["conversation-storage-status"].dataset.warning, "true");
  await ui.send("Tetap bisa bertanya");
  assert.equal(ui.store.active().messages.length, 2);
  assert.equal(storage.getItem(ui.factory.KEY), "{ broken json");
  assert.equal(ui.elements["send-button"].disabled, false);
});

test("17F-C future version/invalid message schema tidak ditimpa", () => {
  for (const raw of ['{"version":2,"conversations":[]}', '{"version":1,"conversations":[{"id":"bad","title":"Oops","messages":[]}]}']) {
    const ui = setup({ storage: memoryStorage(raw) });
    assert.equal(ui.store.notice().warning, true);
    assert.equal(ui.storage.getItem(ui.factory.KEY), raw);
    assert.equal(ui.snapshot().conversations.length, 1);
  }
});

test("17F-C quota failure beralih memory dan history tetap dapat dipakai", async () => {
  let attempts = 0;
  const storage = { getItem: () => null, setItem() { attempts++; throw new Error("QuotaExceededError"); } };
  const ui = setup({ storage });
  await ui.send("Reimbursement"); await ui.send("Batas waktunya?");
  assert.equal(attempts, 1);
  assert.deepEqual(ui.requests[1].history.map((m) => m.content), ["Reimbursement", "Jawaban uji."]);
  assert.equal(ui.store.notice().warning, true);
  assert.equal(ui.elements["send-button"].disabled, false);
});

test("17F-C storage read disabled tidak mencegah first load/new chat/send", async () => {
  const ui = setup({ storage: { getItem() { throw new Error("SecurityError"); }, setItem() { throw new Error("Disabled"); } } });
  await ui.send("Pertanyaan"); ui.newChat(); await ui.send("Topik baru");
  assert.equal(ui.requests.length, 2);
  assert.deepEqual(ui.requests[1].history, []);
  assert.equal(ui.store.notice().warning, true);
});

test("17F-C hanya key milik conversation yang ditulis; key browser lainnya utuh", async () => {
  const storage = memoryStorage(); storage.values.set("other-app-key", "other-data");
  const ui = setup({ storage }); await ui.send("Percakapan");
  ui.elements["delete-conversation"].listeners.click(); ui.confirm();
  assert.equal(storage.getItem("other-app-key"), "other-data");
  assert.deepEqual([...storage.values.keys()].sort(), ["other-app-key", ui.factory.KEY].sort());
});

test("17F-C whitelist sources tidak menyimpan vectors/context/config/traces/evidence IDs", async () => {
  const ui = setup();
  ui.responses.push({ ok: true, answer: "Jawaban aman.", request_id: "internal-trace", context: "FULL_CONTEXT_SECRET", sources: [{ source_file: "A.pdf", page_number: 1, chunk_number: 2, excerpt: "Bukti", embedding: [1,2,3], context: "FULL_CONTEXT_SECRET", evidence_id: "internal-evidence", source_url: "javascript:bad()", admin_token: "token-fixture" }] });
  await ui.send("Apa aturannya?");
  const raw = ui.storage.getItem(ui.factory.KEY);
  assert.doesNotMatch(raw, /embedding|FULL_CONTEXT_SECRET|token-fixture|request_id|internal-trace|internal-evidence|source_url/);
  assert.deepEqual(ui.snapshot().conversations[0].messages[1].sources, [{ source_file: "A.pdf", page_number: 1, chunk_number: 2, excerpt: "Bukti" }]);
});

test("17F-C admin integration: token tab-memory tidak masuk storage/title/message/history", async () => {
  const ui = setup({ includeDocuments: true });
  await new Promise(setImmediate);
  const token = "qa-credential-not-for-conversation";
  ui.elements["document-admin-token"].value = token;
  ui.elements["document-admin-form"].listeners.submit({ preventDefault() {} });
  await ui.send("Percakapan publik"); ui.newChat(); await ui.send("Topik lain");
  assert.equal(ui.elements["document-admin-token"].value, "");
  assert.equal(ui.storage.getItem(ui.factory.KEY).includes(token), false);
  assert.equal(JSON.stringify(ui.requests).includes(token), false);
  assert.equal(JSON.stringify(ui.elements.messages.children.map((n) => n.querySelector(".message-text").textContent)).includes(token), false);
  ui.elements["document-admin-forget"].listeners.click();
  assert.equal(ui.elements["document-admin-forget"].disabled, true);
  const restored = setup({ storage: ui.storage, includeDocuments: true });
  assert.equal(restored.elements["document-admin-forget"].disabled, true);
});

test("17F-C restore membuang unknown fields dari schema tanpa menyalin raw config", async () => {
  const ui = setup(); await ui.send("Pertanyaan");
  const state = ui.snapshot();
  state.secret = "SECRET_CONFIG"; state.conversations[0].trace = "SECRET_CONFIG";
  state.conversations[0].messages[0].diagnostics = "SECRET_CONFIG";
  const restored = setup({ storage: memoryStorage(JSON.stringify(state)) });
  assert.equal(restored.storage.getItem(ui.factory.KEY).includes("SECRET_CONFIG"), false);
  assert.equal(restored.store.active().messages.length, 2);
});

test("17F-C conversation count pruning deterministic; active/previous active dilindungi", () => {
  const ui = setup(); let time = 0;
  const store = ui.factory.create({ storage: memoryStorage(), now: () => new Date(1700000000000 + time++ * 1000).toISOString() });
  const ids = [];
  for (let i = 0; i < 20; i++) { ids.push(store.active().id); store.addUser(`Question ${i}`); if (i < 19) store.newChat(); }
  store.select(ids[0]); // deliberately select the oldest conversation
  store.newChat(); const active = store.active().id;
  const saved = JSON.parse(JSON.stringify(store.snapshot()));
  assert.equal(saved.conversations.length, 20);
  assert.equal(saved.activeConversationId, active);
  assert.ok(saved.conversations.some((row) => row.id === ids[0]));
  assert.ok(!saved.conversations.some((row) => row.id === ids[1]));
  assert.match(store.notice().text, /paling lama/);
});

test("17F-C message pruning menghapus whole turns; history tetap tiga turn", async () => {
  const ui = setup();
  for (let i = 0; i < 25; i++) await ui.send(`Q${i}`);
  const saved = ui.store.active().messages;
  assert.equal(saved.length, 40);
  assert.equal(saved[0].content, "Q5");
  const userIds = new Set(saved.filter((m) => m.role === "user").map((m) => m.id));
  assert.ok(saved.filter((m) => m.role === "assistant").every((m) => userIds.has(m.replyTo)));
  const restored = setup({ storage: ui.storage });
  assert.equal(restored.store.notice().warning, false);
  await restored.send("Q25");
  assert.deepEqual(restored.requests[0].history.map((m) => m.content), ["Q22", "Jawaban uji.", "Q23", "Jawaban uji.", "Q24", "Jawaban uji."]);
});

test("17F-C total storage budget prunes inactive conversations, never active", () => {
  const ui = setup(); const storage = memoryStorage(); const store = ui.factory.create({ storage });
  for (let conversationIndex = 0; conversationIndex < 5; conversationIndex++) {
    if (conversationIndex) store.newChat();
    for (let i = 0; i < 20; i++) { const id = store.addUser(`Q${i}`); store.complete(id, `Q${i}`, "a".repeat(24000), []); }
  }
  const saved = JSON.parse(storage.getItem(ui.factory.KEY));
  assert.ok(storage.getItem(ui.factory.KEY).length <= ui.factory.LIMITS.storageChars);
  assert.ok(saved.conversations.length < 5);
  assert.ok(saved.conversations.some((row) => row.id === saved.activeConversationId));
  assert.equal(store.notice().warning, false);
});

test("17F-C switch menjaga draft/scroll per percakapan tanpa serialization sementara", async () => {
  const ui = setup(); await ui.send("A"); const a = ui.store.active().id;
  ui.elements.question.value = "Draf belum dikirim"; ui.elements.conversation.scrollTop = 37;
  ui.newChat(); assert.equal(ui.elements.question.value, "");
  ui.select(a);
  assert.equal(ui.elements.question.value, "Draf belum dikirim");
  assert.equal(ui.elements.conversation.scrollCalls.at(-1).top, 37);
  assert.equal(ui.storage.getItem(ui.factory.KEY).includes("Draf belum dikirim"), false);
});

test("17F-C responsive controls/dialog berlabel dan conversation store tidak mengakses diagnostics", () => {
  const html = fs.readFileSync(path.join(__dirname, "frontend/index.html"), "utf8");
  const css = fs.readFileSync(path.join(__dirname, "frontend/style.css"), "utf8");
  assert.match(html, /<nav[^>]*aria-label="Kelola percakapan"/);
  assert.match(html, /<select id="conversation-select"/);
  assert.match(html, /<label for="conversation-select"/);
  assert.match(html, /<label for="conversation-title-input"/);
  assert.match(html, /aria-label="Hapus percakapan aktif"/);
  assert.match(html, /id="conversation-dialog"[^>]*aria-labelledby="conversation-dialog-title"/);
  assert.match(css, /#conversation-select\s*\{[^}]*flex-basis:\s*100%/);
  assert.doesNotMatch(html, /\/diagnostics\//);
  const store = fs.readFileSync(path.join(__dirname, "frontend/conversations.js"), "utf8");
  assert.doesNotMatch(store, /innerHTML|fetch\(|sessionStorage|documentAdminToken|X-Admin-Token/);
});

test("17F-C metadata overview dan not-found survive reload tanpa citation palsu", async () => {
  const ui = setup();
  ui.responses.push({ ok: true, answer: "Topik dokumen yang tersedia.", sources: [{ source_file: "Cuti.pdf", page_number: 1 }] });
  await ui.send("Topik apa saja?");
  ui.responses.push({ ok: true, answer: "Informasi tidak ditemukan dalam dokumen yang tersedia.", sources: [] });
  await ui.send("Hal yang tidak tersedia");
  const restored = setup({ storage: ui.storage });
  assert.equal(descendants(restored.elements.messages).filter((n) => n.className === "source-name")[0].textContent, "Cuti.pdf");
  assert.equal(descendants(restored.elements.messages).filter((n) => n.className === "source-link").length, 0);
  assert.ok(restored.elements.messages.children.at(-1).className.includes("message--not-found"));
});

const { ID_A, ID_B, runtimeFixture, traceFixture } = require("./diagnostics/explainability_fixtures_17f_d.cjs");
const panelText = (ui, id = "rag-process-body") => descendants(ui.elements[id]).map((node) => node.textContent || "").join("\n");
function panelFact(ui, label, id = "rag-process-body") {
  for (const node of descendants(ui.elements[id]).filter((node) => node.className === "rag-facts")) {
    const index = node.children.findIndex((child) => child.textContent === label);
    if (index >= 0) return node.children[index + 1].textContent;
  }
}
function panelStage(ui, name) {
  return descendants(ui.elements["rag-process-body"]).find((node) => node.className === "rag-stage" && node.children[0].textContent === name)?.children[1].textContent;
}
async function demoUI() {
  const ui = setup({ includeDiagnostics: true });
  ui.responses.push({ ok: true, answer: "Cuti 12 hari.", sources: [], requestId: ID_A });
  await ui.send("Berapa cuti tahunan?");
  return ui;
}
function queuePanel(ui, trace = traceFixture(), system = runtimeFixture()) {
  ui.diagnosticReplies.push({ data: system }, { data: trace });
  return ui.elements["rag-process-open"].listeners.click();
}

test("17F-D empty/restored controls hidden or disabled without probing diagnostics", async () => {
  const ui = setup({ includeDiagnostics: true });
  assert.equal(ui.elements["rag-process-open"].hidden, true);
  await ui.send("No optional request ID");
  assert.equal(ui.elements["rag-process-open"].disabled, true);
  await ui.elements["rag-process-open"].listeners.click();
  assert.equal(ui.diagnosticRequests.length, 0);
});

test("17F-D enabled panel uses matching X-Request-ID and shows sanitized trace", async () => {
  const ui = await demoUI();
  assert.equal(ui.elements["rag-process-open"].disabled, false);
  await queuePanel(ui);
  assert.equal(ui.elements["rag-process-dialog"].open, true);
  assert.equal(ui.elements["rag-demo-badge"].hidden, false);
  assert.equal(panelFact(ui, "Request ID"), ID_A);
  assert.match(ui.elements["rag-process-status"].textContent, /cocok/);
  assert.deepEqual(ui.headerReads, ["X-Request-ID"]);
});

test("17F-D 404/disabled diagnostics hides controls and never becomes chat error", async () => {
  const ui = await demoUI();
  await ui.elements["rag-process-open"].listeners.click();
  assert.equal(ui.elements["rag-process-open"].hidden, true);
  assert.match(ui.elements["rag-process-status"].textContent, /Mode demo RAG tidak aktif/);
  assert.equal(ui.elements["rag-process-body"].children.length, 0);
  ui.elements["rag-process-close"].listeners.click();
  assert.equal(ui.elements.question.focused, true);
  await ui.send("Chat tetap bisa");
  assert.equal(ui.requests.length, 2);
  assert.equal(ui.elements["send-button"].disabled, false);
  assert.ok(!ui.elements.messages.children.at(-1).className.includes("error"));
});

test("17F-D runtime fields render independently including actual configured budgets", async () => {
  const ui = await demoUI(); await queuePanel(ui);
  assert.equal(panelFact(ui, "Model generation", "rag-runtime-body"), "qwen3:4b-instruct");
  assert.equal(panelFact(ui, "Model embedding", "rag-runtime-body"), "qwen3-embedding:0.6b");
  assert.equal(panelFact(ui, "Dokumen aktif", "rag-runtime-body"), "10");
  assert.equal(panelFact(ui, "Vector records", "rag-runtime-body"), "80");
  assert.equal(panelFact(ui, "Dimensi embedding", "rag-runtime-body"), "1024");
  assert.equal(panelFact(ui, "Budget SIMPLE", "rag-runtime-body"), "384");
  assert.equal(panelFact(ui, "Budget MEDIUM", "rag-runtime-body"), "768");
  assert.equal(panelFact(ui, "Budget COMPLEX", "rag-runtime-body"), "1024");
});

test("17F-D request ID mismatch hides all other request trace content", async () => {
  const ui = await demoUI(); await queuePanel(ui, traceFixture(ID_B));
  assert.equal(ui.elements["rag-process-body"].children.length, 0);
  assert.match(ui.elements["rag-process-status"].textContent, /milik request lain/);
  assert.ok(!panelText(ui).includes(ID_B));
});

test("17F-D routing and rewrite metadata are actual fields, not conversation text", async () => {
  const ui = await demoUI(); const data = traceFixture();
  Object.assign(data.trace.route, { query_type: "multi_topic", topics: ["cuti", "reimbursement"], subquery_count: 2 });
  data.trace.rewrite.used = true; data.trace.timing_ms.rewrite = 42;
  await queuePanel(ui, data);
  assert.equal(panelFact(ui, "Query type"), "multi_topic");
  assert.equal(panelFact(ui, "Topik"), "cuti, reimbursement");
  assert.equal(panelFact(ui, "Subquery"), "2");
  assert.equal(panelFact(ui, "Rewrite digunakan"), "Ya");
  assert.equal(panelStage(ui, "Rewrite"), "Selesai");
  assert.ok(!panelText(ui).includes("Berapa cuti tahunan?"));
});

test("17F-D retrieval/context counts render without inventing filenames/pages", async () => {
  const ui = await demoUI(); const data = traceFixture();
  data.trace.retrieval.sources = [{ source_file: "PRIVATE_FILE.pdf", page_number: 99, text: "PRIVATE_CONTEXT" }];
  await queuePanel(ui, data);
  assert.equal(panelFact(ui, "Primary chunks"), "3");
  assert.equal(panelFact(ui, "Context chunks tercatat"), "7");
  assert.equal(panelFact(ui, "Dokumen dalam context"), "1");
  assert.match(panelText(ui), /Filename, halaman, chunk ID, dan distance tidak disimpan/);
  assert.doesNotMatch(panelText(ui), /PRIVATE_FILE|PRIVATE_CONTEXT/);
});

test("17F-D generation model budget and actual tokens are different facts", async () => {
  const ui = await demoUI(); await queuePanel(ui);
  assert.equal(panelFact(ui, "Model"), "qwen3:4b-instruct");
  assert.equal(panelFact(ui, "Configured budget"), "384");
  assert.equal(panelFact(ui, "Actual output (token)"), "83");
  assert.equal(panelFact(ui, "Done reason"), "stop");
  assert.match(panelText(ui), /Budget adalah batas maksimum, bukan token yang digunakan/);
});

test("17F-D missing token usage/done_reason stay absent instead of budget or zero", async () => {
  const ui = await demoUI(); const data = traceFixture();
  delete data.trace.generation.eval_count; delete data.trace.generation.done_reason;
  await queuePanel(ui, data);
  assert.equal(panelFact(ui, "Actual output (token)"), "—");
  assert.equal(panelFact(ui, "Done reason"), "—");
});

test("17F-D verifier pass renders without claiming revision or correctness", async () => {
  const ui = await demoUI(); const data = traceFixture(); data.trace.verification.status = "pass";
  await queuePanel(ui, data);
  assert.equal(panelStage(ui, "Verification"), "Pass");
  assert.equal(panelFact(ui, "Revision digunakan"), "Tidak");
  assert.equal(panelStage(ui, "Revision"), undefined);
});

test("17F-D skipped verifier/rewrite have no fabricated duration rows", async () => {
  const ui = await demoUI(); await queuePanel(ui);
  assert.equal(panelStage(ui, "Verification"), "Dilewati");
  assert.equal(panelStage(ui, "Rewrite"), "Dilewati");
  const labels = descendants(ui.elements["rag-process-body"]).filter((n) => n.className === "rag-timing-heading").map((n) => n.children[0].textContent);
  assert.ok(!labels.includes("Rewrite")); assert.ok(!labels.includes("Verification"));
});

test("17F-D verifier revise shows actual revision and separate output counts", async () => {
  const ui = await demoUI(); const data = traceFixture();
  Object.assign(data.trace.verification, { status: "revise", revision_used: true });
  Object.assign(data.trace.revision, { status: "completed", eval_count: 52, done_reason: "stop" });
  data.trace.timing_ms.revision = 300;
  await queuePanel(ui, data);
  assert.equal(panelStage(ui, "Verification"), "Meminta revisi");
  assert.equal(panelStage(ui, "Revision"), "Selesai");
  assert.equal(panelFact(ui, "Revision digunakan"), "Ya");
  assert.equal(panelFact(ui, "Actual output awal (token)"), "83");
  assert.equal(panelFact(ui, "Actual output revision (token)"), "52");
});

test("17F-D invalid verifier and recovered revision failure are explicit", async () => {
  const ui = await demoUI(); const data = traceFixture(); data.trace.verification.status = "invalid";
  await queuePanel(ui, data); assert.equal(panelStage(ui, "Verification"), "Fallback · hasil tidak valid");
  ui.elements["rag-process-close"].listeners.click();
  Object.assign(data.trace.verification, { status: "revise", revision_used: true }); data.trace.revision.status = "failed";
  ui.diagnosticReplies.push({ data }); await ui.elements["rag-process-open"].listeners.click();
  assert.equal(panelStage(ui, "Revision"), "Gagal");
});

test("17F-D evidence normal has selected and candidate counts", async () => {
  const ui = await demoUI(); await queuePanel(ui);
  assert.equal(panelStage(ui, "Evidence"), "Selesai");
  assert.equal(panelFact(ui, "Candidates"), "7");
  assert.equal(panelFact(ui, "Selected"), "2");
  assert.equal(panelFact(ui, "Fallback digunakan"), "Tidak");
});

test("17F-D evidence fallback is informative, not a failed chat", async () => {
  const ui = await demoUI(); const data = traceFixture(); Object.assign(data.trace.evidence, { status: "fallback", fallback_used: true });
  await queuePanel(ui, data);
  assert.equal(panelStage(ui, "Evidence"), "Fallback");
  assert.match(panelText(ui), /Evidence selector menggunakan fallback/);
  assert.equal(ui.elements["send-button"].disabled, false);
  assert.equal(ui.elements.messages.children.length, 2);
});

test("17F-D timing bars have textual values and nested timing warning", async () => {
  const ui = await demoUI(); await queuePanel(ui);
  const timing = descendants(ui.elements["rag-process-body"]).filter((n) => n.className === "rag-timing-heading");
  const generation = timing.find((n) => n.children[0].textContent === "Generation awal");
  assert.match(generation.children[1].textContent, /6,32 s/);
  assert.match(panelFact(ui, "Total backend (terpisah)"), /11,42 s/);
  assert.match(panelText(ui), /bersarang\/inklusif; jangan dijumlahkan/);
  assert.ok(descendants(ui.elements["rag-process-body"]).filter((n) => n.className === "rag-timing-track").every((n) => n.attributes["aria-hidden"] === "true"));
});

test("17F-D runtime 503 does not prevent an independently valid matching trace", async () => {
  const ui = await demoUI(); ui.diagnosticReplies.push({ status: 503 }, { data: traceFixture() });
  await ui.elements["rag-process-open"].listeners.click();
  assert.match(panelText(ui, "rag-runtime-body"), /Informasi runtime sedang tidak tersedia/);
  assert.equal(panelFact(ui, "Request ID"), ID_A);
});

test("17F-D null last trace shows empty state, not fake pipeline", async () => {
  const ui = await demoUI(); await queuePanel(ui, { trace: null });
  assert.match(ui.elements["rag-process-status"].textContent, /Belum ada trace/);
  assert.equal(ui.elements["rag-process-body"].children.length, 0);
});

test("17F-D last trace HTTP/JSON/schema failures stay safe and independent", async () => {
  for (const failure of [{ status: 503 }, { jsonError: true }, { data: { trace: [] } }, { data: {} }, { error: true }]) {
    const ui = await demoUI(); ui.diagnosticReplies.push({ data: runtimeFixture() }, failure);
    await ui.elements["rag-process-open"].listeners.click();
    assert.match(ui.elements["rag-process-status"].textContent, /sedang tidak tersedia|tidak dapat dibaca/);
    assert.equal(ui.elements["rag-process-body"].children.length, 0);
    assert.equal(ui.elements["send-button"].disabled, false);
    assert.ok(!panelText(ui).includes("Private"));
  }
});

test("17F-D last endpoint 404 hides entry without leaking stale trace", async () => {
  const ui = await demoUI(); ui.diagnosticReplies.push({ data: runtimeFixture() }, { status: 404 });
  await ui.elements["rag-process-open"].listeners.click();
  assert.equal(ui.elements["rag-process-open"].hidden, true);
  assert.equal(ui.elements["rag-process-body"].children.length, 0);
});

test("17F-D malformed runtime does not invent values or block valid trace", async () => {
  const ui = await demoUI(); await queuePanel(ui, traceFixture(), { diagnostics_enabled: true });
  assert.match(panelText(ui, "rag-runtime-body"), /tidak tersedia/);
  assert.equal(panelFact(ui, "Request ID"), ID_A);
});

test("17F-D no trace/request ID/runtime metadata is persisted to conversation storage", async () => {
  const ui = await demoUI(); const before = ui.storage.getItem(ui.factory.KEY); await queuePanel(ui);
  const after = ui.storage.getItem(ui.factory.KEY);
  assert.equal(after, before);
  assert.doesNotMatch(after, /aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa|timing_ms|Configured budget|diagnostics|model_calls/);
});

test("17F-D A cannot display B trace after switching back; B can match", async () => {
  const ui = await demoUI(); const a = ui.store.active().id;
  ui.newChat(); ui.responses.push({ ok: true, answer: "B answer", sources: [], requestId: ID_B }); await ui.send("B question"); const b = ui.store.active().id;
  ui.select(a); await queuePanel(ui, traceFixture(ID_B));
  assert.match(ui.elements["rag-process-status"].textContent, /request lain/);
  assert.equal(ui.elements["rag-process-body"].children.length, 0);
  ui.elements["rag-process-close"].listeners.click(); ui.select(b);
  ui.diagnosticReplies.push({ data: traceFixture(ID_B) }); await ui.elements["rag-process-open"].listeners.click();
  assert.equal(panelFact(ui, "Request ID"), ID_B);
});

test("17F-D reload restores conversation/citation but discards trace association", async () => {
  const ui = setup({ includeDiagnostics: true });
  ui.responses.push({ ok: true, requestId: ID_A, answer: "Cuti", sources: [{ source_file: "A.pdf", page_number: 1, chunk_number: 1, excerpt: "Bukti" }] }); await ui.send("Cuti?"); await queuePanel(ui);
  const restored = setup({ includeDiagnostics: true, storage: ui.storage });
  assert.equal(restored.elements.messages.children.length, 2);
  assert.ok(descendants(restored.elements.messages).some((n) => n.className === "source-link"));
  assert.equal(restored.elements["rag-process-open"].disabled, true);
  assert.equal(restored.diagnosticRequests.length, 0);
});

test("17F-D unknown secret/path/header/query/context fields never enter panel", async () => {
  const ui = await demoUI(); const data = traceFixture(), system = runtimeFixture();
  data.trace.full_query = "PRIVATE_QUERY"; data.trace.context.text = "PRIVATE_CONTEXT"; data.trace.headers = { "X-Admin-Token": "PRIVATE_TOKEN" };
  data.trace.generation.prompt = "PRIVATE_PROMPT"; data.trace.errors = [{ message: "PRIVATE_STACK" }];
  data.trace.route.topics.push("PRIVATE_TOPIC"); system.documents_path = "C:\\PRIVATE_PATH"; system.environment = "PRIVATE_ENV"; system.cookies = "PRIVATE_COOKIE";
  await queuePanel(ui, data, system);
  assert.doesNotMatch(panelText(ui) + panelText(ui, "rag-runtime-body"), /PRIVATE_|X-Admin-Token/);
});

test("17F-D optional metadata JSON injection is plain or rejected, never HTML", async () => {
  const ui = await demoUI(); const data = traceFixture(), system = runtimeFixture();
  data.trace.generation.model = '<img src=x onerror="bad()">'; system.embedding_model = "/private/model/path";
  data.trace.route.query_type = "<script>bad()</script>";
  await queuePanel(ui, data, system);
  assert.equal(panelFact(ui, "Model"), "—");
  assert.equal(panelFact(ui, "Model embedding", "rag-runtime-body"), "—");
  assert.doesNotMatch(panelText(ui) + panelText(ui, "rag-runtime-body"), /<script>|<img|\/private/);
});

test("17F-D no startup/polling requests and runtime cached, last trace fresh per open", async () => {
  const ui = await demoUI(); assert.equal(ui.diagnosticRequests.length, 0);
  ui.clock.advance(90000); assert.equal(ui.diagnosticRequests.length, 0);
  await queuePanel(ui); ui.elements["rag-process-close"].listeners.click();
  ui.clock.advance(90000); assert.equal(ui.diagnosticRequests.length, 2);
  ui.diagnosticReplies.push({ data: traceFixture() }); await ui.elements["rag-process-open"].listeners.click();
  assert.deepEqual(ui.diagnosticRequests.map((r) => r.url), ["/diagnostics/runtime", "/diagnostics/last-chat", "/diagnostics/last-chat"]);
  assert.ok(ui.diagnosticRequests.every((r) => r.options.method === "GET" && !r.options.body && !r.options.headers));
});

test("17F-D close/Escape restores focus and late response cannot reopen panel", async () => {
  const ui = await demoUI(); let release;
  ui.diagnosticReplies.push({ data: runtimeFixture(), wait: new Promise((resolve) => { release = resolve; }) });
  const pending = ui.elements["rag-process-open"].listeners.click();
  assert.equal(ui.elements["rag-process-close"].focused, true);
  ui.elements["rag-process-dialog"].listeners.cancel({ preventDefault() {} });
  release(); await pending;
  assert.equal(ui.elements["rag-process-dialog"].open, false);
  assert.equal(ui.elements["rag-process-body"].children.length, 0);
  assert.equal(ui.elements["rag-process-open"].focused, true);
});

test("17F-D conversation switch invalidates an in-flight diagnostics read", async () => {
  const ui = await demoUI(); let release;
  ui.diagnosticReplies.push({ data: runtimeFixture(), wait: new Promise((resolve) => { release = resolve; }) });
  const pending = ui.elements["rag-process-open"].listeners.click(); ui.newChat(); release(); await pending;
  assert.equal(ui.elements["rag-process-dialog"].open, false);
  assert.equal(ui.elements["rag-process-body"].children.length, 0);
  assert.equal(ui.elements["rag-process-open"].hidden, true);
});

test("17F-D response body ID alone does not establish association", async () => {
  const ui = setup({ includeDiagnostics: true }); ui.responses.push({ ok: true, request_id: ID_A, answer: "Answer", sources: [] });
  await ui.send("Q"); assert.equal(ui.elements["rag-process-open"].disabled, true);
  await ui.elements["rag-process-open"].listeners.click(); assert.equal(ui.diagnosticRequests.length, 0);
});

test("17F-D overview trace shows skipped generation with no fake calls/timings", async () => {
  const ui = await demoUI(); const data = traceFixture();
  data.trace.route.query_type = "overview"; data.trace.generation = { status: "skipped", model: "qwen3:4b-instruct", budget: null };
  data.trace.retrieval = {}; data.trace.context = {}; data.trace.evidence = { status: "not_applicable" };
  data.trace.timing_ms = { routing: 1, overview: 3, total: 4 };
  await queuePanel(ui, data);
  assert.equal(panelStage(ui, "Generation"), "Dilewati");
  assert.equal(panelStage(ui, "Evidence"), "Tidak berlaku");
  assert.equal(panelFact(ui, "Actual output (token)"), "—");
  assert.equal(panelFact(ui, "Primary chunks"), "—");
  assert.equal(panelStage(ui, "Retrieval"), undefined);
  assert.equal(panelStage(ui, "Context"), undefined);
  assert.ok(!descendants(ui.elements["rag-process-body"]).filter((n) => n.className === "rag-timing-heading").some((n) => n.children[0].textContent === "Generation awal"));
});

test("17F-D dialog/mobile semantics, short labels, no raw JSON or trace storage", () => {
  const html = fs.readFileSync(path.join(__dirname, "frontend/index.html"), "utf8");
  const css = fs.readFileSync(path.join(__dirname, "frontend/style.css"), "utf8");
  const code = fs.readFileSync(path.join(__dirname, "frontend/explainability.js"), "utf8");
  assert.match(html, /id="rag-process-dialog"[^>]*aria-labelledby="rag-process-title"/);
  assert.match(html, /id="rag-process-close"[^>]*type="button"/);
  assert.match(html, /id="rag-process-status"[^>]*role="status"/);
  assert.match(css, /\.rag-process-dialog\s*\{[^}]*calc\(100% - 32px\)/);
  assert.match(css, /\.rag-dialog-scroll\s*\{[^}]*overflow-y:\s*auto/);
  assert.doesNotMatch(code, /innerHTML|localStorage|sessionStorage|setInterval|setTimeout|\/api\/generate|\/api\/embed/);
  assert.doesNotMatch(html, /Dump trace|Debug JSON/);
});

test("17F-D live admin tab credential remains separate while diagnostics open", async () => {
  const ui = setup({ includeDiagnostics: true, includeDocuments: true }); await new Promise(setImmediate);
  const secret = "qa-admin-isolation-17fd";
  ui.elements["document-admin-token"].value = secret;
  ui.elements["document-admin-form"].listeners.submit({ preventDefault() {} });
  ui.responses.push({ ok: true, answer: "Public answer", sources: [], requestId: ID_A }); await ui.send("Public question");
  await queuePanel(ui);
  assert.ok(!(panelText(ui) + panelText(ui, "rag-runtime-body") + ui.storage.getItem(ui.factory.KEY)).includes(secret));
  assert.ok(ui.diagnosticRequests.every((r) => !r.options.headers));
  ui.elements["document-admin-forget"].listeners.click();
  assert.equal(ui.elements["document-admin-forget"].disabled, true);
});
