const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

class Element {
  constructor() { this.children = []; this.listeners = {}; this.dataset = {}; this.files = []; this.value = ""; this.disabled = false; this.attributes = {}; this.open = false; }
  addEventListener(type, handler) { this.listeners[type] = handler; }
  append(...children) { this.children.push(...children); }
  replaceChildren() { this.children = []; }
  setAttribute(name, value) { this.attributes[name] = value; }
  click() { this.clicks = (this.clicks || 0) + 1; }
  focus() { this.focused = true; }
  showModal() { this.open = true; }
  close() { this.open = false; }
}

async function setup(initial = {}, adminToken = "mock-admin-for-frontend-tests", compact = false) {
  const elements = Object.fromEntries([
    "upload-form", "pdf-file", "upload-button", "upload-status", "document-list", "document-count", "document-list-status", "replace-file",
    "pdf-selection", "pdf-limit", "document-library", "document-dialog", "document-dialog-title", "document-dialog-description",
    "document-dialog-confirm", "document-dialog-cancel", "send-button", "question",
    "document-admin", "document-admin-form", "document-admin-token", "document-admin-apply", "document-admin-forget", "document-admin-status", "knowledge-panel",
  ].map((id) => [id, new Element()]));
  const requests = [];
  const uploadReplies = [];
  const catalog = { documents: [{ source_file: "Baru.pdf", chunk_count: 3, page_count: 2 }], upload_limit_bytes: 10 * 1024 * 1024, ...initial };
  const documentReplies = [];
  const media = { matches: compact, addEventListener(type, listener) { this.listener = listener; } };
  const context = vm.createContext({
    window: { matchMedia(query) { assert.equal(query, "(max-width: 960px)"); return media; } },
    localStorage: { setItem() { throw new Error("Persistent token storage forbidden"); }, getItem() { throw new Error("Persistent token storage forbidden"); } },
    sessionStorage: { setItem() { throw new Error("Token storage forbidden"); }, getItem() { throw new Error("Token storage forbidden"); } },
    document: {
      querySelector: (selector) => elements[selector.slice(1)],
      createElement: () => new Element(),
    },
    FormData: class { constructor() { this.fields = []; } append(name, value) { this.fields.push([name, value]); } },
    fetch: async (url, options = {}) => {
      requests.push({ url, options });
      const result = await (url === "/documents"
        ? documentReplies.shift() || { ok: true, data: catalog }
        : uploadReplies.shift() || { ok: true, data: { source_file: "Baru.pdf", chunk_count: 3 } });
      if (result instanceof Error) throw result;
      return { ok: result.ok, status: result.status ?? (result.ok ? 200 : 500), json: async () => {
        if (result.nonJson) throw new Error("raw proxy traceback");
        return result.data;
      } };
    },
    TypeError,
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname, "frontend/documents.js"), "utf8"), context);
  await new Promise(setImmediate); // Tunggu GET daftar awal selesai.
  const enterAdminToken = (value) => {
    elements["document-admin-token"].value = value;
    return elements["document-admin-form"].listeners.submit({ preventDefault() {} });
  };
  if (adminToken) enterAdminToken(adminToken);
  elements["pdf-file"].files = [{ name: "Baru.pdf", size: 100 }];
  elements["pdf-file"].value = "C:\\fakepath\\Baru.pdf";
  const submit = () => elements["upload-form"].listeners.submit({ preventDefault() {} });
  const actions = () => elements["document-list"].children[0].children[1].children;
  const chooseReplacement = async (file = { name: "Pengganti.pdf", size: 200 }) => {
    actions()[0].listeners.click();
    elements["replace-file"].files = [file];
    elements["replace-file"].listeners.change();
    if (elements["document-dialog"].open) return elements["document-dialog-confirm"].listeners.click();
  };
  const confirm = () => elements["document-dialog-confirm"].listeners.click();
  const cancel = () => elements["document-dialog-cancel"].listeners.click();
  const deleteDocument = () => { actions()[1].listeners.click(); return confirm(); };
  return { elements, requests, uploadReplies, documentReplies, submit, actions, chooseReplacement, confirm, cancel, deleteDocument, enterAdminToken, media };
}

test("panel dokumen mobile tertutup; toggle manual bertahan sampai crossing breakpoint", async () => {
  const ui = await setup({}, "", true);
  assert.equal(ui.elements["knowledge-panel"].open, false);
  ui.elements["knowledge-panel"].open = true;
  await ui.submit();
  assert.equal(ui.elements["knowledge-panel"].open, true);
  ui.media.matches = false;
  ui.media.listener();
  assert.equal(ui.elements["knowledge-panel"].open, true);
  ui.media.matches = true;
  ui.media.listener();
  assert.equal(ui.elements["knowledge-panel"].open, false);
});

test("desktop sidebar terbuka, admin tetap disclosure dengan input password tanpa nama", async () => {
  const ui = await setup({}, "");
  assert.equal(ui.elements["knowledge-panel"].open, true);
  assert.equal(ui.elements["document-admin"].open, false);
  const html = fs.readFileSync(path.join(__dirname, "frontend/index.html"), "utf8");
  assert.match(html, /<details id="document-admin"[^>]*>/);
  const token = html.match(/<input id="document-admin-token"[^>]*>/)[0];
  assert.match(token, /type="password"/);
  assert.doesNotMatch(token, /\bname=/);
  assert.match(html, /aria-labelledby="document-dialog-title"/);
  assert.match(html, /aria-describedby="document-dialog-description"/);
});

test("upload multipart mengunci form sampai indexing sukses dan memuat ulang daftar", async () => {
  const ui = await setup();
  let finish;
  ui.uploadReplies.push(new Promise((resolve) => { finish = resolve; }));
  const waiting = ui.submit();
  assert.equal(ui.elements["upload-button"].disabled, true);
  assert.equal(ui.elements["pdf-file"].disabled, true);
  assert.equal(ui.elements["upload-status"].dataset.state, "loading");
  await ui.submit();
  assert.equal(ui.requests.filter((request) => request.url === "/documents/upload").length, 1);
  const request = ui.requests[1];
  assert.equal(request.options.method, "POST");
  assert.equal(request.options.headers["X-Admin-Token"], "mock-admin-for-frontend-tests");
  assert.equal(request.options.headers["Content-Type"], undefined); // Boundary diatur browser.
  assert.equal(request.options.body.fields[0][0], "file");
  assert.equal(request.options.body.fields[0][1].name, "Baru.pdf");
  finish({ ok: true, data: { source_file: "Baru.pdf", chunk_count: 3 } });
  await waiting;
  assert.equal(ui.elements["upload-status"].dataset.state, "success");
  assert.match(ui.elements["upload-status"].textContent, /berhasil ditambahkan.*Baru.pdf/);
  assert.equal(ui.elements["upload-button"].disabled, false);
  assert.equal(ui.elements["pdf-file"].value, "");
  assert.equal(ui.requests.filter((request) => request.url === "/documents").length, 2);
  assert.match(ui.elements["document-list"].children[0].children[0].children[0].textContent, /Baru.pdf/);
});

test("file belum dipilih, non-PDF, kosong, atau terlalu besar tidak dikirim", async () => {
  const ui = await setup();
  for (const files of [[], [{ name: "catatan.txt", size: 100 }], [{ name: "kosong.pdf", size: 0 }],
    [{ name: "besar.pdf", size: 11 * 1024 * 1024 }]]) {
    ui.elements["pdf-file"].files = files;
    await ui.submit();
    assert.equal(ui.elements["upload-status"].dataset.state, "error");
  }
  assert.equal(ui.requests.filter((request) => request.url === "/documents/upload").length, 0);
});

test("duplikat menampilkan pesan backend dan mempertahankan pilihan file", async () => {
  const ui = await setup();
  ui.uploadReplies.push({ ok: false, status: 409, data: { code: "DOCUMENT_EXISTS", detail: "File Baru.pdf sudah tersedia." } });
  await ui.submit();
  assert.equal(ui.elements["upload-status"].dataset.state, "error");
  assert.match(ui.elements["upload-status"].textContent, /sudah tersedia/);
  assert.equal(ui.elements["document-dialog"].open, true);
  assert.equal(ui.elements["upload-button"].disabled, false);
  assert.notEqual(ui.elements["pdf-file"].value, "");
  assert.equal(ui.requests.filter((request) => request.url === "/documents").length, 1);
});

test("koneksi terputus atau hasil indexing belum dikonfirmasi tidak ditampilkan sebagai sukses", async () => {
  const ui = await setup();
  for (const reply of [new TypeError("offline"), { ok: true, data: { source_file: "Baru.pdf", chunk_count: 0 } }]) {
    ui.uploadReplies.push(reply);
    await ui.submit();
    assert.equal(ui.elements["upload-status"].dataset.state, "error");
    assert.equal(ui.elements["upload-button"].disabled, false);
  }
});

test("gagal refresh daftar tidak mengubah status upload yang sudah berhasil", async () => {
  const ui = await setup();
  ui.documentReplies.push({ ok: false, data: { detail: "raw Chroma traceback" } });
  await ui.submit();
  assert.equal(ui.elements["upload-status"].dataset.state, "success");
  assert.equal(ui.elements["document-list-status"].textContent, "Layanan dokumen sedang tidak tersedia. Silakan coba lagi.");
});

test("delete dibatalkan melalui confirmation dialog tanpa request", async () => {
  const ui = await setup();
  await ui.actions()[1].listeners.click();
  assert.equal(ui.elements["document-dialog"].open, true);
  assert.match(ui.elements["document-dialog-title"].textContent, /Hapus.*Baru.pdf/);
  assert.match(ui.elements["document-dialog-description"].textContent, /basis pengetahuan/);
  ui.cancel();
  assert.equal(ui.requests.length, 1);
  assert.equal(ui.elements["upload-button"].disabled, false);
});

test("delete terkonfirmasi mengunci semua aksi, menghapus, lalu refresh daftar", async () => {
  const ui = await setup();
  let finish;
  ui.uploadReplies.push(new Promise((resolve) => { finish = resolve; }));
  ui.documentReplies.push({ ok: true, data: { documents: [] } });
  const buttons = ui.actions();
  const deleting = ui.deleteDocument();
  assert.equal(ui.requests[1].url, "/documents/Baru.pdf");
  assert.equal(ui.requests[1].options.method, "DELETE");
  assert.equal(buttons[0].disabled, true);
  assert.equal(buttons[1].disabled, true);
  assert.equal(ui.elements["upload-button"].disabled, true);
  await buttons[1].listeners.click();
  await ui.submit();
  assert.equal(ui.requests.length, 2); // Request kedua tidak terkirim.
  finish({ ok: true, data: { filename: "Baru.pdf", deleted_chunk_count: 3 } });
  await deleting;
  assert.equal(ui.elements["upload-status"].dataset.state, "success");
  assert.match(ui.elements["upload-status"].textContent, /berhasil dihapus.*Baru.pdf/);
  assert.equal(ui.elements["document-list"].children.length, 0);
  assert.equal(ui.elements["upload-button"].disabled, false);
});

test("delete gagal menampilkan error backend dan mengaktifkan kembali tombol", async () => {
  const ui = await setup();
  ui.uploadReplies.push({ ok: false, data: { detail: "Delete gagal; kondisi lama dipulihkan." } });
  await ui.deleteDocument();
  assert.equal(ui.elements["upload-status"].dataset.state, "error");
  assert.match(ui.elements["upload-status"].textContent, /Layanan dokumen/);
  assert.equal(ui.actions()[1].disabled, false);
  assert.equal(ui.requests.filter((request) => request.url === "/documents").length, 2);
});

test("replace memakai identitas aktif dan PDF pilihan sebagai field multipart", async () => {
  const ui = await setup();
  let finish;
  ui.uploadReplies.push(new Promise((resolve) => { finish = resolve; }));
  const replacing = ui.chooseReplacement();
  assert.equal(ui.elements["replace-file"].clicks, 1);
  assert.equal(ui.requests[1].url, "/documents/Baru.pdf");
  assert.equal(ui.requests[1].options.method, "PUT");
  assert.equal(ui.requests[1].options.body.fields[0][0], "file");
  assert.equal(ui.requests[1].options.body.fields[0][1].name, "Pengganti.pdf");
  assert.equal(ui.requests[1].options.headers["X-Admin-Token"], "mock-admin-for-frontend-tests");
  assert.equal(ui.requests[1].options.headers["Content-Type"], undefined);
  assert.equal(ui.actions()[1].disabled, true);
  finish({ ok: true, data: { filename: "Baru.pdf", old_chunk_count: 3, new_chunk_count: 1 } });
  await replacing;
  assert.equal(ui.elements["upload-status"].dataset.state, "success");
  assert.match(ui.elements["upload-status"].textContent, /berhasil diperbarui.*Baru.pdf/);
  assert.equal(ui.actions()[0].disabled, false);
});

test("replace invalid atau dibatalkan tidak mengirim request", async () => {
  const ui = await setup();
  await ui.chooseReplacement({ name: "bukan.txt", size: 100 });
  assert.equal(ui.elements["upload-status"].dataset.state, "error");
  assert.equal(ui.requests.length, 1);
  ui.actions()[0].listeners.click();
  ui.elements["replace-file"].listeners.cancel();
  assert.equal(ui.requests.length, 1);
  assert.match(ui.elements["upload-status"].textContent, /dibatalkan/);
});

test("replace gagal tidak mengaku sukses dan tetap refresh daftar", async () => {
  const ui = await setup();
  ui.uploadReplies.push({ ok: false, data: { detail: "Commit gagal; versi lama dipulihkan." } });
  await ui.chooseReplacement();
  assert.equal(ui.elements["upload-status"].dataset.state, "error");
  assert.match(ui.elements["upload-status"].textContent, /Layanan dokumen/);
  assert.equal(ui.elements["upload-button"].disabled, false);
  assert.equal(ui.requests.filter((request) => request.url === "/documents").length, 2);
});

test("17C pilihan valid menampilkan nama, ukuran, siap diproses dan limit backend", async () => {
  const ui = await setup({ upload_limit_bytes: 2 * 1024 * 1024 });
  ui.elements["pdf-file"].files = [{ name: "SOP Baru.pdf", size: 1024, type: "application/pdf" }];
  ui.elements["pdf-file"].listeners.change();
  assert.equal(ui.elements["pdf-selection"].textContent, "SOP Baru.pdf · 1 KB · Siap diproses");
  assert.match(ui.elements["pdf-limit"].textContent, /2 MB/);
  assert.equal(ui.requests.length, 1);
  ui.elements["pdf-file"].files = [{ name: "Besar.pdf", size: 3 * 1024 * 1024 }];
  await ui.submit();
  assert.equal(ui.requests.length, 1);
  assert.match(ui.elements["upload-status"].textContent, /melebihi batas/);
});

test("17C MIME non-PDF dan input kosong tidak mengunci control", async () => {
  const ui = await setup();
  for (const file of [{ name: "Palsu.pdf", size: 123, type: "text/html" }, { name: "Kosong.pdf", size: 0 }]) {
    ui.elements["pdf-file"].files = [file];
    ui.elements["pdf-file"].listeners.change();
    await ui.submit();
    assert.equal(ui.elements["upload-status"].dataset.state, "error");
    assert.equal(ui.elements["upload-button"].disabled, false);
  }
  assert.equal(ui.requests.length, 1);
});

test("17C duplikat hanya mengganti setelah konfirmasi eksplisit, tanpa POST kedua", async () => {
  const ui = await setup();
  ui.uploadReplies.push({ ok: false, status: 409, data: { code: "DOCUMENT_EXISTS", detail: "Sudah tersedia." } });
  await ui.submit();
  assert.equal(ui.requests.length, 2);
  assert.equal(ui.elements["document-dialog-confirm"].textContent, "Ganti dokumen");
  let finish;
  ui.uploadReplies.push(new Promise((resolve) => { finish = resolve; }));
  const replacing = ui.confirm();
  await ui.confirm();
  await ui.submit();
  assert.equal(ui.requests.length, 3);
  assert.equal(ui.requests[2].options.method, "PUT");
  assert.equal(ui.requests[2].url, "/documents/Baru.pdf");
  assert.equal(ui.requests[2].options.body.fields[0][1].name, "Baru.pdf");
  finish({ ok: true, data: { filename: "Baru.pdf", new_chunk_count: 2 } });
  await replacing;
  assert.equal(ui.elements["upload-status"].dataset.state, "success");
  assert.equal(ui.elements["pdf-file"].value, "");
  assert.equal(ui.elements["document-library"].open, true);
  assert.equal(ui.requests.filter((r) => r.url === "/documents").length, 2);
});

test("17C cancel duplicate replace mempertahankan pilihan dan tidak mengubah dokumen", async () => {
  const ui = await setup();
  ui.uploadReplies.push({ ok: false, status: 409, data: { code: "DOCUMENT_EXISTS" } });
  await ui.submit();
  ui.cancel();
  assert.equal(ui.requests.length, 2);
  assert.equal(ui.elements["document-dialog"].open, false);
  assert.notEqual(ui.elements["pdf-file"].value, "");
  assert.match(ui.elements["upload-status"].textContent, /dibatalkan/);
});

test("17C replace via picker juga memerlukan konfirmasi dan Escape membatalkan", async () => {
  const ui = await setup();
  ui.actions()[0].listeners.click();
  ui.elements["replace-file"].files = [{ name: "Pengganti.pdf", size: 1024 }];
  ui.elements["replace-file"].listeners.change();
  assert.equal(ui.elements["document-dialog"].open, true);
  assert.equal(ui.elements["document-dialog-cancel"].focused, true);
  assert.equal(ui.requests.length, 1);
  ui.elements["document-dialog"].listeners.cancel({ preventDefault() {} });
  assert.equal(ui.requests.length, 1);
  assert.equal(ui.elements["document-dialog"].open, false);
});

test("17C delete pending ada di item, chat tetap usable, error mempertahankan item", async () => {
  const ui = await setup();
  let finish;
  ui.uploadReplies.push(new Promise((resolve) => { finish = resolve; }));
  const deleting = ui.deleteDocument();
  const row = ui.elements["document-list"].children[0];
  assert.equal(row.attributes["aria-busy"], "true");
  assert.equal(row.children[0].children[1].textContent, "Menghapus...");
  assert.equal(ui.elements["send-button"].disabled, false);
  assert.equal(ui.elements.question.disabled, false);
  finish({ ok: false, status: 500, data: { detail: "C:\\private\\database Chroma traceback" } });
  await deleting;
  assert.equal(ui.elements["document-list"].children.length, 1);
  assert.equal(ui.actions()[1].disabled, false);
  assert.doesNotMatch(ui.elements["upload-status"].textContent, /private|Chroma|traceback/);
});

test("17C error sistem, corrupt/no-text dan AI unavailable memakai feedback aman", async () => {
  const ui = await setup();
  for (const reply of [
    { ok: false, status: 503, data: { detail: "Traceback raw Ollama /private/file" } },
    { ok: false, status: 503, code: "AI_UNAVAILABLE", data: { code: "AI_UNAVAILABLE", detail: "raw" } },
    { ok: false, status: 422, data: { code: "PDF_NO_TEXT", detail: "PDF tidak memiliki teks yang dapat diproses." } },
    { ok: false, status: 422, data: { code: "PDF_UNREADABLE", detail: "PDF tidak dapat dibaca." } },
    { ok: false, status: 502, nonJson: true },
  ]) {
    ui.uploadReplies.push(reply);
    await ui.submit();
    assert.equal(ui.elements["upload-status"].dataset.state, "error");
    assert.doesNotMatch(ui.elements["upload-status"].textContent, /Traceback|private|raw|Ollama/);
    assert.equal(ui.elements["upload-button"].disabled, false);
    assert.equal(ui.elements["upload-form"].attributes["aria-busy"], "false");
  }
});

test("17C empty catalog memberi arahan dan nama panjang tetap teks tanpa field internal", async () => {
  const empty = await setup({ documents: [] });
  assert.match(empty.elements["document-list-status"].textContent, /Belum ada dokumen.*Tambahkan PDF/);
  const name = "Dokumen Sangat Panjang ".repeat(7) + ".pdf";
  const ui = await setup({ documents: [{ source_file: name, page_count: 4, chunk_count: 99 }] });
  const info = ui.elements["document-list"].children[0].children[0];
  assert.equal(info.children[0].textContent, name);
  assert.equal(info.children[0].title, name);
  assert.equal(info.children[1].textContent, "4 halaman berteks");
  assert.doesNotMatch(info.children[1].textContent, /chunk|99/);
  const css = fs.readFileSync(path.join(__dirname, "frontend/style.css"), "utf8");
  assert.match(css, /\.document-name\s*\{[^}]*overflow-wrap:\s*anywhere/);
  assert.match(css, /\.document-dialog\s*\{[^}]*calc\(100% - 32px\)/);
});

test("17C konflik non-duplicate tidak menawarkan replace dan state dialog berlabel", async () => {
  const ui = await setup();
  ui.uploadReplies.push({ ok: false, status: 409, data: { code: "DOCUMENT_CONFLICT", detail: "Identitas dokumen bermasalah." } });
  await ui.submit();
  assert.equal(ui.elements["document-dialog"].open, false);
  const html = fs.readFileSync(path.join(__dirname, "frontend/index.html"), "utf8");
  assert.match(html, /<dialog[^>]*aria-labelledby="document-dialog-title"[^>]*aria-describedby="document-dialog-description"/);
  assert.match(html, /id="pdf-selection"[^>]*aria-live="polite"/);
});

test("17D document 429 is friendly and always releases pending controls", async () => {
  for (const nonJson of [false, true]) {
    const ui = await setup();
    ui.uploadReplies.push({ ok: false, status: 429, nonJson, data: { detail: "unsafe limiter state" } });
    await ui.submit();
    assert.equal(ui.elements["upload-status"].textContent, "Terlalu banyak permintaan. Silakan tunggu sebentar dan coba lagi.");
    assert.equal(ui.elements["upload-button"].disabled, false);
    assert.equal(ui.elements["document-dialog"].open, false);
    assert.equal(ui.elements["send-button"].disabled, false);
  }
});

test("17D1 missing token blocks upload/replace/delete locally with permission feedback", async () => {
  const ui = await setup({}, null);
  await ui.submit();
  ui.actions()[0].listeners.click();
  ui.actions()[1].listeners.click();
  assert.equal(ui.requests.length, 1); // public catalog only
  assert.equal(ui.elements["upload-status"].textContent, "Anda tidak memiliki izin untuk mengubah dokumen.");
  assert.equal(ui.elements["document-admin"].open, true);
  assert.equal(ui.elements["document-admin-token"].focused, true);
  assert.equal(ui.elements["document-dialog"].open, false);
});

test("17D1 token entry clears password field and does not claim server authorization", async () => {
  const ui = await setup({}, null);
  ui.enterAdminToken("test-only-manually-entered");
  assert.equal(ui.elements["document-admin-token"].value, "");
  assert.equal(ui.elements["document-admin-forget"].disabled, false);
  assert.match(ui.elements["document-admin-status"].textContent, /Izin diperiksa/);
  assert.equal(ui.requests.length, 1);
  ui.enterAdminToken("invalid\u2603header");
  assert.equal(ui.elements["document-admin-forget"].disabled, true);
  assert.equal(ui.elements["document-admin-token"].value, "");
  assert.equal(ui.elements["upload-status"].textContent, "Anda tidak memiliki izin untuk mengubah dokumen.");
});

test("17D1 all mutations send token only in custom header with unchanged multipart boundary", async () => {
  for (const operation of ["upload", "replace", "delete"]) {
    const token = `mock-private-${operation}`;
    const ui = await setup({}, token);
    if (operation === "upload") await ui.submit();
    if (operation === "replace") {
      ui.uploadReplies.push({ ok: true, data: { filename: "Baru.pdf", new_chunk_count: 2 } });
      await ui.chooseReplacement();
    }
    if (operation === "delete") {
      ui.uploadReplies.push({ ok: true, data: { filename: "Baru.pdf", deleted_chunk_count: 3 } });
      await ui.deleteDocument();
    }
    const request = ui.requests.find(r => r.options.method);
    assert.equal(request.options.headers["X-Admin-Token"], token);
    assert.equal(request.options.headers["Content-Type"], undefined);
    assert.equal(request.url.includes(token), false);
    assert.equal(JSON.stringify(request.options.body?.fields || []).includes(token), false);
    assert.ok(ui.requests.filter(r => r.url === "/documents").every(r => r.options.headers === undefined));
  }
});

test("17D1 entered token never appears as visible value, status, catalog or static HTML", async () => {
  const token = "mock-private-not-visible";
  const ui = await setup({}, token);
  await ui.submit();
  const visible = Object.values(ui.elements).map(e => ({ text: e.textContent, value: e.value, attributes: e.attributes }));
  assert.equal(JSON.stringify(visible).includes(token), false);
  const html = fs.readFileSync(path.join(__dirname, "frontend/index.html"), "utf8");
  assert.match(html, /<input id="document-admin-token"[^>]*type="password"/);
  assert.equal(/<input id="document-admin-token"[^>]*\bname=/.test(html), false);
  assert.equal(html.includes(token), false);
});

test("17D1 token survives only page memory and is absent after a fresh page setup", async () => {
  const ui = await setup({}, "mock-tab-only");
  await ui.submit(); // storage stubs throw if read or written
  const reloaded = await setup({}, null);
  await reloaded.submit();
  assert.equal(reloaded.requests.length, 1);
  assert.equal(reloaded.elements["document-admin-forget"].disabled, true);
});

test("17D1 manual admin upload success still resets selection and refreshes public catalog", async () => {
  const ui = await setup({}, null);
  ui.enterAdminToken("mock-for-success");
  await ui.submit();
  assert.equal(ui.elements["upload-status"].dataset.state, "success");
  assert.equal(ui.elements["pdf-file"].value, "");
  assert.equal(ui.requests.filter(r => r.url === "/documents").length, 2);
  assert.equal(ui.elements["upload-button"].disabled, false);
});

test("17D1 rejected token clears memory and pending controls even with non-JSON response", async () => {
  for (const nonJson of [false, true]) {
    const ui = await setup({}, "mock-wrong-token");
    ui.uploadReplies.push({ ok: false, status: 403, nonJson, data: { code: "DOCUMENT_ADMIN_REQUIRED", detail: "unsafe secret error" } });
    await ui.submit();
    assert.equal(ui.elements["upload-status"].textContent, "Anda tidak memiliki izin untuk mengubah dokumen.");
    assert.equal(ui.elements["upload-button"].disabled, false);
    assert.equal(ui.elements["document-admin-apply"].disabled, false);
    assert.equal(ui.elements["document-admin-forget"].disabled, true);
    assert.equal(ui.elements["document-admin-token"].value, "");
    assert.equal(ui.elements["document-admin-token"].focused, true);
    await ui.submit();
    assert.equal(ui.requests.filter(r => r.options.method).length, 1);
  }
});

test("17D1 retry after entering a replacement credential requires an explicit new action", async () => {
  const ui = await setup({}, "mock-old");
  ui.uploadReplies.push({ ok: false, status: 403, data: { code: "DOCUMENT_ADMIN_REQUIRED" } });
  await ui.submit();
  ui.enterAdminToken("mock-new");
  assert.equal(ui.requests.filter(r => r.options.method).length, 1);
  await ui.submit();
  const requests = ui.requests.filter(r => r.options.method);
  assert.equal(requests.length, 2);
  assert.equal(requests[1].options.headers["X-Admin-Token"], "mock-new");
  assert.equal(ui.elements["upload-status"].dataset.state, "success");
});

test("17D1 forget token immediately blocks further mutations without disabling chat", async () => {
  const ui = await setup({}, "mock-forget");
  ui.elements["document-admin-forget"].listeners.click();
  await ui.submit();
  assert.equal(ui.requests.length, 1);
  assert.equal(ui.elements["send-button"].disabled, false);
  assert.equal(ui.elements["question"].disabled, false);
});
