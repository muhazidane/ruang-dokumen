const uploadForm = document.querySelector("#upload-form");
const pdfInput = document.querySelector("#pdf-file");
const uploadButton = document.querySelector("#upload-button");
const uploadStatus = document.querySelector("#upload-status");
const pdfSelection = document.querySelector("#pdf-selection");
const pdfLimit = document.querySelector("#pdf-limit");
const documentList = document.querySelector("#document-list");
const documentCount = document.querySelector("#document-count");
const documentListStatus = document.querySelector("#document-list-status");
const documentLibrary = document.querySelector("#document-library");
const knowledgePanel = document.querySelector("#knowledge-panel");
// Native details: visible sidebar on desktop, compact disclosure on smaller screens.
// A user's manual toggle is retained until the layout crosses this breakpoint.
if (knowledgePanel && typeof window !== "undefined" && window.matchMedia) {
  const compactLayout = window.matchMedia("(max-width: 960px)");
  const syncKnowledgeLayout = () => { knowledgePanel.open = !compactLayout.matches; };
  syncKnowledgeLayout();
  compactLayout.addEventListener("change", syncKnowledgeLayout);
}
const replacementInput = document.querySelector("#replace-file");
const documentDialog = document.querySelector("#document-dialog");
const dialogTitle = document.querySelector("#document-dialog-title");
const dialogDescription = document.querySelector("#document-dialog-description");
const dialogConfirm = document.querySelector("#document-dialog-confirm");
const dialogCancel = document.querySelector("#document-dialog-cancel");
const adminDetails = document.querySelector("#document-admin");
const adminForm = document.querySelector("#document-admin-form");
const adminInput = document.querySelector("#document-admin-token");
const adminApply = document.querySelector("#document-admin-apply");
const adminForget = document.querySelector("#document-admin-forget");
const adminStatus = document.querySelector("#document-admin-status");
const ADMIN_HEADER = "X-Admin-Token";
const ADMIN_PERMISSION_MESSAGE = "Anda tidak memiliki izin untuk mengubah dokumen.";
// This tab's memory only. Never include it in URL, FormData, history or storage.
let documentAdminToken = "";
let needsAdminFocus = false;
// Batas diambil dari backend /documents; backend tetap memvalidasi setiap file.
let maxPdfBytes = null;
const documentActionButtons = [];
const documentRows = new Map();
let isDocumentBusy = false;
let replacementTarget = null;
let confirmation = null;
let documentLoadVersion = 0;

function showUploadStatus(text, state) {
  uploadStatus.textContent = text;
  uploadStatus.dataset.state = state;
}

function requestAdminToken() {
  showUploadStatus(ADMIN_PERMISSION_MESSAGE, "error");
  adminDetails.open = true;
  if (isDocumentBusy) needsAdminFocus = true;
  else adminInput.focus();
}

function requireDocumentAdmin() {
  if (documentAdminToken) return true;
  requestAdminToken();
  return false;
}

function forgetDocumentAdmin() {
  documentAdminToken = "";
  adminInput.value = "";
  adminForget.disabled = true;
  adminStatus.textContent = "Belum ada token admin di tab ini.";
}

adminForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (isDocumentBusy) return;
  const token = adminInput.value.trim();
  adminInput.value = "";
  if (!token || /[^\x21-\x7e]/.test(token)) {
    forgetDocumentAdmin(); requestAdminToken(); return;
  }
  documentAdminToken = token;
  adminForget.disabled = false;
  adminStatus.textContent = "Token disimpan sementara di tab ini. Izin diperiksa saat dokumen diubah.";
  showUploadStatus("Token siap digunakan. Coba kembali operasi dokumen Anda.", "idle");
});

adminForget.addEventListener("click", () => {
  if (isDocumentBusy) return;
  forgetDocumentAdmin();
  showUploadStatus("Token admin telah dilupakan dari tab ini.", "idle");
});

function permissionFailure() {
  forgetDocumentAdmin();
  requestAdminToken();
  return new Error(ADMIN_PERMISSION_MESSAGE);
}

function formatFileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  const divisor = bytes < 1024 * 1024 ? 1024 : 1024 * 1024;
  return `${(bytes / divisor).toLocaleString("id-ID", { maximumFractionDigits: 1 })} ${divisor === 1024 ? "KB" : "MB"}`;
}

async function readDocumentResponse(response) {
  let data;
  try { data = await response.json(); }
  catch {
    if ([401, 403].includes(response.status)) throw permissionFailure();
    throw new Error(response.status === 429 ? "Terlalu banyak permintaan. Silakan tunggu sebentar dan coba lagi."
      : response.status === 413 ? "Ukuran permintaan melebihi batas yang diizinkan."
      : "Layanan dokumen belum dapat dihubungi. Silakan coba lagi.");
  }
  if (!response.ok) {
    if (data?.code === "DOCUMENT_ADMIN_REQUIRED" || response.status === 401
        || (response.status === 403 && data?.code !== "ORIGIN_NOT_ALLOWED")) throw permissionFailure();
    const message = response.status === 429 ? "Terlalu banyak permintaan. Silakan tunggu sebentar dan coba lagi."
      : data?.code === "INVALID_REQUEST" ? "Permintaan tidak valid. Periksa isian Anda dan coba lagi."
      : data?.code === "AI_UNAVAILABLE" ? "Layanan AI sedang tidak tersedia."
      : data?.code === "DOCUMENT_ROLLBACK_INCOMPLETE" ? "Operasi gagal dan pemulihan belum lengkap. Periksa daftar dokumen sebelum mencoba lagi."
      : response.status >= 500 ? "Layanan dokumen sedang tidak tersedia. Silakan coba lagi."
      : typeof data?.detail === "string" ? data.detail : "Dokumen gagal diproses. Silakan coba lagi.";
    const error = new Error(message);
    error.code = data?.code;
    error.status = response.status;
    throw error;
  }
  return data;
}

async function loadDocuments() {
  const version = ++documentLoadVersion;
  documentListStatus.textContent = "Memuat daftar dokumen...";
  try {
    const data = await readDocumentResponse(await fetch("/documents"));
    if (version !== documentLoadVersion) return;
    if (!Array.isArray(data?.documents)) throw new Error("Daftar dokumen belum dapat dibaca. Silakan coba lagi.");
    if (Number.isSafeInteger(data.upload_limit_bytes) && data.upload_limit_bytes > 0) {
      maxPdfBytes = data.upload_limit_bytes;
      pdfLimit.textContent = `PDF lokal · Maks. ${formatFileSize(maxPdfBytes)}`;
    }
    documentList.replaceChildren();
    documentActionButtons.length = 0;
    documentRows.clear();
    for (const item of data.documents) {
      const row = document.createElement("li");
      const name = document.createElement("span");
      name.className = "document-name";
      name.textContent = item.source_file;
      name.title = item.source_file;
      const info = document.createElement("div");
      info.className = "document-info";
      const status = document.createElement("span");
      status.className = "document-item-status";
      status.setAttribute("role", "status");
      if (Number.isInteger(item.page_count)) status.textContent = `${item.page_count} halaman berteks`;
      info.append(name, status);
      documentRows.set(item.source_file, { row, status });
      const actions = document.createElement("div");
      actions.className = "document-actions";
      for (const action of ["Ganti", "Hapus"]) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = action === "Hapus" ? "document-action document-action--delete" : "document-action";
        button.textContent = action;
        button.setAttribute("aria-label", `${action} ${item.source_file}`);
        button.disabled = isDocumentBusy;
        button.addEventListener("click", () => {
          if (isDocumentBusy || confirmation) return;
          if (!requireDocumentAdmin()) return;
          if (action === "Hapus") return askConfirmation(item.source_file, "DELETE", null, button);
          replacementTarget = { filename: item.source_file, trigger: button };
          replacementInput.value = "";
          showUploadStatus(`Pilih PDF pengganti untuk ${item.source_file}.`, "idle");
          replacementInput.click();
        });
        documentActionButtons.push(button);
        actions.append(button);
      }
      row.append(info, actions);
      documentList.append(row);
    }
    documentCount.textContent = `(${data.documents.length})`;
    documentListStatus.textContent = data.documents.length ? ""
      : "Belum ada dokumen. Tambahkan PDF agar Ruang Dokumen dapat menjawab berdasarkan dokumen tersebut.";
  } catch (error) {
    if (version !== documentLoadVersion) return;
    documentListStatus.textContent = error instanceof TypeError
      ? "Daftar dokumen belum dapat dimuat. Periksa koneksi ke server." : error.message;
  }
}

function validPdfSelection(file) {
  let error;
  if (!file) error = "Pilih file PDF terlebih dahulu.";
  else if (!file.name.toLowerCase().endsWith(".pdf")
      || (file.type && !["application/pdf", "application/octet-stream"].includes(file.type))) error = "Hanya file PDF yang dapat ditambahkan.";
  else if (file.size === 0) error = "File PDF kosong.";
  else if (maxPdfBytes !== null && file.size > maxPdfBytes) error = "Ukuran file melebihi batas yang diizinkan.";
  if (error) { showUploadStatus(error, "error"); return false; }
  return true;
}

pdfInput.addEventListener("change", () => {
  const file = pdfInput.files[0];
  pdfSelection.textContent = file ? `${file.name} · ${formatFileSize(file.size)}` : "Pilih PDF untuk ditambahkan.";
  if (validPdfSelection(file)) {
    pdfSelection.textContent += " · Siap diproses";
    showUploadStatus("File siap diproses. Tekan Upload PDF untuk menambahkan.", "idle");
  }
});

function setDocumentBusy(busy) {
  isDocumentBusy = busy;
  uploadButton.disabled = busy;
  pdfInput.disabled = busy;
  replacementInput.disabled = busy;
  adminInput.disabled = busy;
  adminApply.disabled = busy;
  adminForget.disabled = busy || !documentAdminToken;
  uploadForm.setAttribute("aria-busy", String(busy));
  uploadButton.textContent = busy ? "Memproses..." : "Upload PDF";
  for (const button of documentActionButtons) button.disabled = busy;
  if (!busy && needsAdminFocus) { needsAdminFocus = false; adminInput.focus(); }
}

function askConfirmation(filename, method, file, trigger) {
  if (isDocumentBusy || confirmation) return;
  if (!requireDocumentAdmin()) return;
  confirmation = { filename, method, file, trigger };
  dialogTitle.textContent = method === "DELETE" ? `Hapus “${filename}”?` : `Ganti “${filename}”?`;
  dialogDescription.textContent = method === "DELETE" ? "Dokumen ini akan dihapus dari basis pengetahuan Ruang Dokumen."
    : `${file.name} · ${formatFileSize(file.size)} akan menggantikan dokumen ini. Nama dokumen tetap sama. Pengganti akan diproses sebelum perubahan disimpan.`;
  dialogConfirm.textContent = method === "DELETE" ? "Hapus" : "Ganti dokumen";
  dialogConfirm.className = method === "DELETE" ? "document-action document-action--delete" : "document-action";
  documentDialog.showModal();
  dialogCancel.focus();
}

function cancelConfirmation() {
  const previous = confirmation;
  confirmation = null;
  documentDialog.close();
  replacementInput.value = "";
  showUploadStatus(previous?.method === "DELETE" ? "Penghapusan dokumen dibatalkan." : "Penggantian dokumen dibatalkan.", "idle");
  previous?.trigger?.focus();
}

dialogCancel.addEventListener("click", cancelConfirmation);
documentDialog.addEventListener("cancel", (event) => { event.preventDefault(); cancelConfirmation(); });
dialogConfirm.addEventListener("click", () => {
  if (isDocumentBusy || !confirmation) return;
  const action = confirmation;
  confirmation = null;
  documentDialog.close();
  return runDocumentAction(action.filename, action.method, action.file);
});

function resetUploadSelection() {
  pdfInput.value = "";
  pdfSelection.textContent = "Pilih PDF untuk ditambahkan.";
}

uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (isDocumentBusy || confirmation) return;
  const file = pdfInput.files[0];
  if (!validPdfSelection(file)) return;
  if (!requireDocumentAdmin()) return;
  replacementTarget = null;
  setDocumentBusy(true);
  showUploadStatus(`Mengunggah dan memproses ${file.name}...`, "loading");
  const body = new FormData();
  body.append("file", file);
  let duplicate = false;
  try {
    const data = await readDocumentResponse(await fetch("/documents/upload", {
      method: "POST", headers: { [ADMIN_HEADER]: documentAdminToken }, body,
    }));
    if (typeof data?.source_file !== "string" || !Number.isInteger(data.chunk_count) || data.chunk_count < 1) {
      throw new Error("Hasil pemrosesan belum dapat dikonfirmasi. Periksa daftar dokumen sebelum mencoba lagi.");
    }
    showUploadStatus(`Dokumen berhasil ditambahkan: ${data.source_file}. Siap ditanyakan.`, "success");
    resetUploadSelection();
    documentLibrary.open = true;
  } catch (error) {
    duplicate = error.status === 409 && error.code === "DOCUMENT_EXISTS";
    showUploadStatus(duplicate ? "Dokumen dengan nama ini sudah tersedia. Pilih Batal atau Ganti dokumen."
      : error instanceof TypeError ? "Koneksi ke server terputus. Periksa daftar dokumen sebelum mencoba lagi." : error.message, "error");
  } finally {
    if (!duplicate) await loadDocuments();
    setDocumentBusy(false);
  }
  if (duplicate) askConfirmation(file.name, "PUT", file, uploadButton);
});

async function runDocumentAction(filename, method, file = null) {
  if (isDocumentBusy) return;
  if (!requireDocumentAdmin()) return;
  replacementTarget = null;
  setDocumentBusy(true);
  const item = documentRows.get(filename);
  const oldStatus = item?.status.textContent;
  if (item) { item.row.setAttribute("aria-busy", "true"); item.status.textContent = method === "DELETE" ? "Menghapus..." : "Memproses pengganti..."; }
  showUploadStatus(`${method === "DELETE" ? "Menghapus" : "Memproses pengganti"} ${filename}...`, "loading");
  const options = { method, headers: { [ADMIN_HEADER]: documentAdminToken } };
  if (file) { options.body = new FormData(); options.body.append("file", file); }
  try {
    const data = await readDocumentResponse(await fetch(`/documents/${encodeURIComponent(filename)}`, options));
    const sameName = typeof data?.filename === "string" && data.filename.toLowerCase() === filename.toLowerCase();
    if (!sameName || (method === "DELETE" && (!Number.isInteger(data.deleted_chunk_count) || data.deleted_chunk_count < 0))
        || (method === "PUT" && (!Number.isInteger(data.new_chunk_count) || data.new_chunk_count < 1))) {
      throw new Error("Hasil operasi belum dapat dikonfirmasi. Periksa daftar dokumen.");
    }
    showUploadStatus(method === "DELETE" ? `Dokumen berhasil dihapus: ${data.filename}.`
      : `Dokumen berhasil diperbarui: ${data.filename}. Siap ditanyakan.`, "success");
    if (method === "PUT" && pdfInput.files[0] === file) resetUploadSelection();
    documentLibrary.open = true;
  } catch (error) {
    showUploadStatus(error instanceof TypeError ? "Koneksi ke server terputus. Periksa daftar dokumen sebelum mencoba lagi." : error.message, "error");
  } finally {
    replacementInput.value = "";
    if (item) { item.row.setAttribute("aria-busy", "false"); item.status.textContent = oldStatus; }
    await loadDocuments();
    setDocumentBusy(false);
  }
}

replacementInput.addEventListener("change", () => {
  const target = replacementTarget;
  replacementTarget = null;
  if (isDocumentBusy || !target) return;
  const file = replacementInput.files[0];
  if (!validPdfSelection(file)) return;
  askConfirmation(target.filename, "PUT", file, target.trigger);
});
replacementInput.addEventListener("cancel", () => {
  replacementTarget = null;
  if (!isDocumentBusy) showUploadStatus("Penggantian dokumen dibatalkan.", "idle");
});
forgetDocumentAdmin();
loadDocuments();
