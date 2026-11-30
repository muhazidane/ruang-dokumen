const form = document.querySelector("#chat-form");
const questionInput = document.querySelector("#question");
const sendButton = document.querySelector("#send-button");
const sendLabel = document.querySelector("#send-label");
const messages = document.querySelector("#messages");
const conversation = document.querySelector("#conversation");
const welcome = document.querySelector("#welcome");
const inputError = document.querySelector("#input-error");
let isSending = false;
let followLatest = true;
const retryButtons = new Set();
// Public chat state only. Admin credentials remain isolated in documents.js.
const conversations = ConversationStore.create();
const conversationSelect = document.querySelector("#conversation-select");
const newConversation = document.querySelector("#new-conversation");
const renameConversation = document.querySelector("#rename-conversation");
const deleteConversation = document.querySelector("#delete-conversation");
const storageStatus = document.querySelector("#conversation-storage-status");
const chatDialog = document.querySelector("#conversation-dialog");
const chatDialogForm = document.querySelector("#conversation-dialog-form");
const chatDialogTitle = document.querySelector("#conversation-dialog-title");
const chatDialogDescription = document.querySelector("#conversation-dialog-description");
const renameFields = document.querySelector("#conversation-rename-fields");
const titleInput = document.querySelector("#conversation-title-input");
const titleError = document.querySelector("#conversation-title-error");
const chatDialogCancel = document.querySelector("#conversation-dialog-cancel");
const chatDialogConfirm = document.querySelector("#conversation-dialog-confirm");
const workspacePositions = new Map(); // Draft/scroll are temporary, never serialized.
let chatDialogAction = null;
let chatDialogTrigger = null;
const AI_UNAVAILABLE_MESSAGE = "Layanan AI sedang tidak tersedia.";
const RATE_LIMIT_MESSAGE = "Terlalu banyak permintaan. Silakan tunggu sebentar dan coba lagi.";
const CHAT_TOO_LONG_MESSAGE = "Pesan terlalu panjang. Silakan ringkas pertanyaan Anda.";
const INVALID_REQUEST_MESSAGE = "Permintaan tidak valid. Periksa isian Anda dan coba lagi.";
const MAX_QUESTION_CHARS = 4000;
let ragDemo = null;
try { ragDemo = globalThis.RagExplainability?.create(); } catch { /* Optional diagnostics cannot block chat. */ }
function updateRagDemo(action, ...args) {
  try { ragDemo?.[action](...args); } catch { /* Metadata UI is independent of answer/history. */ }
}

function refreshConversationControls() {
  const activeId = conversations.active().id;
  conversationSelect.replaceChildren();
  for (const row of conversations.list()) {
    const option = document.createElement("option");
    option.value = row.id;
    option.textContent = row.title;
    option.selected = row.id === activeId;
    conversationSelect.append(option);
  }
  conversationSelect.value = activeId;
  for (const control of [newConversation, conversationSelect, renameConversation, deleteConversation]) control.disabled = isSending;
  const notice = conversations.notice();
  storageStatus.textContent = notice.text;
  storageStatus.dataset.warning = String(notice.warning);
}

function rememberWorkspace() {
  workspacePositions.set(conversations.active().id, { draft: questionInput.value, scroll: conversation.scrollTop });
  const ids = new Set(conversations.list().map((row) => row.id));
  for (const key of workspacePositions.keys()) if (!ids.has(key)) workspacePositions.delete(key);
}

function restoreConversation(focus = true) {
  retryButtons.clear();
  messages.replaceChildren();
  const row = conversations.active();
  for (const saved of row.messages) {
    const notFound = saved.content.trim() === "Informasi tidak ditemukan dalam dokumen yang tersedia.";
    const message = addMessage(saved.role, saved.content, saved.role === "assistant" && notFound ? "message--not-found" : "");
    if (saved.role === "user") message.storedUserId = saved.id;
    else addSources(message, saved.sources);
  }
  welcome.hidden = row.messages.length > 0;
  const position = workspacePositions.get(row.id);
  questionInput.value = position?.draft || "";
  inputError.hidden = true;
  questionInput.removeAttribute("aria-invalid");
  resizeInput();
  followLatest = true;
  if (position) conversation.scrollTo({ top: position.scroll, behavior: "auto" });
  else if (row.messages.length) scrollToLatest(true);
  else conversation.scrollTop = 0;
  refreshConversationControls();
  updateRagDemo("select", row.id, row.messages.filter((message) => message.role === "assistant").at(-1)?.id);
  if (focus) questionInput.focus({ preventScroll: true });
}

newConversation.addEventListener("click", () => {
  if (isSending) return;
  rememberWorkspace();
  const id = conversations.newChat();
  workspacePositions.delete(id); // New chat starts with a clean composer.
  restoreConversation();
});
conversationSelect.addEventListener("change", () => {
  if (isSending) { conversationSelect.value = conversations.active().id; return; }
  rememberWorkspace();
  if (conversations.select(conversationSelect.value)) restoreConversation();
});
function closeChatDialog() {
  chatDialog.close();
  chatDialogAction = null;
  chatDialogTrigger?.focus();
}
function openChatDialog(action, trigger) {
  if (isSending) return;
  chatDialogAction = action;
  chatDialogTrigger = trigger;
  const row = conversations.active();
  const renaming = action === "rename";
  chatDialogTitle.textContent = renaming ? "Ganti nama percakapan" : "Hapus percakapan?";
  chatDialogDescription.textContent = renaming ? "Nama ini hanya digunakan dalam daftar percakapan di browser ini."
    : `“${row.title}” akan dihapus dari riwayat browser ini. Dokumen knowledge base tidak berubah.`;
  renameFields.hidden = !renaming;
  titleInput.value = row.title;
  titleError.hidden = true;
  titleInput.removeAttribute("aria-invalid");
  chatDialogConfirm.textContent = renaming ? "Simpan nama" : "Hapus percakapan";
  chatDialog.showModal();
  if (renaming) titleInput.focus();
  else chatDialogCancel.focus();
}
renameConversation.addEventListener("click", () => openChatDialog("rename", renameConversation));
deleteConversation.addEventListener("click", () => openChatDialog("delete", deleteConversation));
chatDialogCancel.addEventListener("click", closeChatDialog);
chatDialog.addEventListener("cancel", (event) => { event.preventDefault(); closeChatDialog(); });
chatDialogForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (isSending || !chatDialogAction) return;
  const id = conversations.active().id;
  if (chatDialogAction === "rename") {
    if (!conversations.rename(id, titleInput.value)) {
      titleError.textContent = "Isi nama percakapan (maksimal 80 karakter).";
      titleError.hidden = false;
      titleInput.setAttribute("aria-invalid", "true");
      titleInput.focus();
      return;
    }
    refreshConversationControls();
  } else {
    conversations.remove(id);
    workspacePositions.delete(id);
    restoreConversation(false);
  }
  closeChatDialog();
});

function securityMessage(status, data) {
  if (data?.code === "SERVICE_BUSY") return "Layanan sedang sibuk. Silakan coba lagi sebentar.";
  if (status === 429) return RATE_LIMIT_MESSAGE;
  if (status === 413 || data?.code === "CHAT_TOO_LONG") return CHAT_TOO_LONG_MESSAGE;
  if (status === 422 || data?.code === "INVALID_REQUEST") return INVALID_REQUEST_MESSAGE;
  if (data?.code === "ORIGIN_NOT_ALLOWED") return "Permintaan dari halaman ini tidak diizinkan.";
  return null;
}

function resizeInput() {
  questionInput.style.height = "auto";
  questionInput.style.height = `${Math.min(questionInput.scrollHeight, 144)}px`;
}

conversation.addEventListener("scroll", () => {
  followLatest = conversation.scrollHeight - conversation.scrollTop - conversation.clientHeight < 80;
});

function scrollToLatest(force = false) {
  if (force || followLatest) {
    conversation.scrollTo({ top: conversation.scrollHeight, behavior: "auto" });
  }
}

function revealAnswer(message) {
  if (!followLatest) return;
  // Awal jawaban panjang tetap terlihat, bukan langsung melompat ke citation.
  const top = conversation.scrollTop + message.getBoundingClientRect().top
    - conversation.getBoundingClientRect().top - 16;
  conversation.scrollTo({ top: Math.max(0, top), behavior: "auto" });
}

function addMessage(role, text, extraClass = "") {
  const message = document.createElement("article");
  message.className = `message message--${role} ${extraClass}`;
  const label = document.createElement("p");
  label.className = "message-label";
  label.textContent = role === "user" ? "Anda" : "Ruang Dokumen";
  const content = document.createElement("p");
  content.className = "message-text";
  // Semua isi API dan input diperlakukan sebagai teks, bukan HTML.
  content.textContent = text;
  message.append(label, content);
  messages.append(message);
  return message;
}

function startProgress() {
  const message = addMessage("assistant", "", "message--loading");
  const content = message.querySelector(".message-text");
  const typing = document.createElement("span");
  typing.className = "typing-indicator";
  typing.setAttribute("aria-hidden", "true");
  for (let index = 0; index < 3; index++) {
    const dot = document.createElement("span");
    dot.className = "loading-dot";
    typing.append(dot);
  }
  const status = document.createElement("span");
  status.className = "progress-status";
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  status.setAttribute("aria-atomic", "true");
  status.textContent = "Sedang memproses pertanyaan...";
  content.append(typing, status);
  // Waktu tunggu saja: frontend tidak mengetahui tahap pipeline sebenarnya.
  const timers = [
    setTimeout(() => {
      status.textContent = "Ruang Dokumen sedang mencari informasi dan menyusun jawaban...";
    }, 3000),
    setTimeout(() => {
      status.textContent = "Masih memproses. Terima kasih sudah menunggu.";
    }, 10000),
  ];
  return () => {
    timers.forEach(clearTimeout);
    message.remove();
  };
}

function sourceUrl(source) {
  // Metadata overview lama tetap ditampilkan tanpa diperlakukan sebagai bukti.
  if (!Number.isInteger(source.page_number) || source.page_number < 1
      || !Number.isInteger(source.chunk_number) || source.chunk_number < 1
      || typeof source.excerpt !== "string" || !source.excerpt.trim()
      || typeof source.source_file !== "string"
      || !/^[\p{L}\p{N}_][\p{L}\p{N}_ .()-]*\.pdf$/iu.test(source.source_file)) return null;
  return `/documents/file/${encodeURIComponent(source.source_file)}#page=${source.page_number}`;
}

function addSources(message, sources) {
  if (!Array.isArray(sources) || sources.length === 0) return;
  const section = document.createElement("div");
  section.className = "sources";
  const title = document.createElement("p");
  title.className = "sources-title";
  title.textContent = "Sumber dokumen";
  const list = document.createElement("ul");
  list.className = "sources-list";
  for (const source of sources) {
    const item = document.createElement("li");
    item.className = "source";
    const filename = document.createElement("span");
    filename.className = "source-name";
    filename.textContent = source.source_file;
    const page = document.createElement("span");
    page.className = "source-page";
    page.textContent = `Halaman ${source.page_number}`;
    const heading = document.createElement("div");
    heading.className = "source-heading";
    heading.append(filename, page);
    item.append(heading);
    if (Number.isInteger(source.chunk_number)) {
      page.textContent += ` · Chunk ${source.chunk_number}`;
    }
    if (typeof source.excerpt === "string" && source.excerpt.trim()) {
      const excerpt = document.createElement("blockquote");
      excerpt.className = "source-excerpt";
      excerpt.textContent = source.excerpt;
      item.append(excerpt);
    }
    const url = sourceUrl(source);
    if (url) {
      const link = document.createElement("a");
      link.className = "source-link";
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.textContent = "Buka sumber";
      link.setAttribute("aria-label", `Buka ${source.source_file}, halaman ${source.page_number} (tab baru)`);
      item.append(link);
    }
    list.append(item);
  }
  section.append(title, list);
  message.append(section);
}

questionInput.addEventListener("input", () => {
  inputError.hidden = true;
  questionInput.removeAttribute("aria-invalid");
  resizeInput();
});

questionInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!isSending) form.requestSubmit();
  }
});

document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => {
    questionInput.value = button.dataset.question;
    inputError.hidden = true;
    questionInput.removeAttribute("aria-invalid");
    resizeInput();
    questionInput.focus();
  });
});

async function sendQuestion(question, userMessage = null, previousError = null, history = null) {
  if (isSending) return;
  if (!question) {
    inputError.textContent = "Tulis pertanyaan terlebih dahulu.";
    inputError.hidden = false;
    questionInput.setAttribute("aria-invalid", "true");
    questionInput.focus();
    return;
  }
  if (question.length > MAX_QUESTION_CHARS) {
    inputError.textContent = CHAT_TOO_LONG_MESSAGE;
    inputError.hidden = false;
    questionInput.setAttribute("aria-invalid", "true");
    questionInput.focus();
    return;
  }

  inputError.hidden = true;
  questionInput.removeAttribute("aria-invalid");
  isSending = true;
  sendButton.disabled = true;
  retryButtons.forEach((button) => { button.disabled = true; });
  form.setAttribute("aria-busy", "true");
  sendLabel.textContent = "Menunggu";
  welcome.hidden = true;
  // Retry tidak menimpa draf pertanyaan lain yang sudah diketik.
  if (!userMessage || questionInput.value.trim() === question) questionInput.value = "";
  resizeInput();
  const originalMessage = userMessage || addMessage("user", question);
  if (!originalMessage.storedUserId) originalMessage.storedUserId = conversations.addUser(question);
  const requestConversationId = conversations.active().id;
  refreshConversationControls();
  if (previousError) previousError.remove();
  const stopProgress = startProgress();
  followLatest = true;
  scrollToLatest(true);
  // Simpan snapshot agar retry follow-up memakai history request aslinya.
  const requestHistory = history || conversations.history();

  try {
    // URL relatif: frontend dan API disajikan oleh FastAPI yang sama.
    // Pertanyaan baru dipisahkan dari history; simpan pasangan pesan setelah sukses.
    const response = await fetch("/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history: requestHistory }),
    });
    let data;
    try {
      data = await response.json();
    } catch {
      const security = securityMessage(response.status);
      if (security) throw new Error(security);
      if ([502, 503, 504].includes(response.status)) {
        throw new Error(AI_UNAVAILABLE_MESSAGE);
      }
      throw new Error("Respons server tidak dapat dibaca. Silakan coba lagi.");
    }
    if (!response.ok) {
      const unavailable = data?.code === "AI_UNAVAILABLE"
        || (!data?.code && [502, 503, 504].includes(response.status));
      const detail = securityMessage(response.status, data) || (unavailable ? AI_UNAVAILABLE_MESSAGE
        : data?.code === "KNOWLEDGE_BASE_UNAVAILABLE" ? "Layanan dokumen sedang tidak tersedia."
        : response.status >= 500 ? "Layanan jawaban sedang bermasalah. Silakan coba lagi."
        : typeof data?.detail === "string" ? data.detail : "Layanan jawaban sedang bermasalah. Silakan coba lagi.");
      throw new Error(detail);
    }
    if (typeof data.answer !== "string" || !data.answer.trim()) {
      throw new Error("Server belum memberikan jawaban. Silakan coba lagi.");
    }
    stopProgress();
    const notFound = data.answer.trim() === "Informasi tidak ditemukan dalam dokumen yang tersedia.";
    const answer = addMessage("assistant", data.answer, notFound ? "message--not-found" : "");
    addSources(answer, data.sources);
    revealAnswer(answer);
    conversations.complete(originalMessage.storedUserId, question, data.answer, data.sources);
    // Association is tab-memory only; never add tracing fields to stored messages.
    try {
      const saved = conversations.active().messages.find((message) => message.replyTo === originalMessage.storedUserId);
      if (saved) {
        updateRagDemo("select", requestConversationId, saved.id);
        const requestId = response.headers?.get?.("X-Request-ID");
        updateRagDemo("remember", requestConversationId, saved.id, requestId);
        updateRagDemo("select", requestConversationId, saved.id);
      }
    } catch { /* Missing/malformed optional headers do not change chat success. */ }
  } catch (error) {
    stopProgress();
    const explanation = error instanceof TypeError
      ? "Tidak dapat terhubung ke server. Pastikan aplikasi masih berjalan, lalu coba lagi."
      : error.message;
    const message = addMessage("assistant", explanation, "message--error");
    message.querySelector(".message-label").textContent = "Belum bisa menjawab";
    const retry = document.createElement("button");
    retry.className = "retry-button";
    retry.type = "button";
    retry.textContent = "Coba lagi";
    retry.setAttribute("aria-label", `Coba lagi pertanyaan: ${question}`);
    retry.addEventListener("click", () => {
      if (isSending || conversations.active().id !== requestConversationId) return;
      retryButtons.delete(retry);
      return sendQuestion(question, originalMessage, message, requestHistory);
    });
    retryButtons.add(retry);
    message.append(retry);
    revealAnswer(message);
    // Kembalikan pertanyaan untuk dicoba lagi, tanpa menimpa draf baru user.
    if (!questionInput.value.trim()) questionInput.value = question;
    resizeInput();
  } finally {
    stopProgress();
    isSending = false;
    sendButton.disabled = false;
    retryButtons.forEach((button) => { button.disabled = false; });
    form.setAttribute("aria-busy", "false");
    sendLabel.textContent = "Kirim";
    refreshConversationControls();
    questionInput.focus({ preventScroll: true });
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  return sendQuestion(questionInput.value.trim());
});

restoreConversation(false);
