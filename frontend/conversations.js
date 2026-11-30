/* Browser-local, versioned chat data only. No document/admin/application config. */
(() => {
  "use strict";
  const KEY = "ruang-dokumen.conversations.v1";
  const LIMITS = Object.freeze({ conversations: 20, messages: 40, title: 80, content: 24000, sources: 20, storageChars: 1500000 });
  const DEFAULT_TITLE = "Percakapan baru";
  const clone = (value) => JSON.parse(JSON.stringify(value));
  const validId = (id) => typeof id === "string" && /^[\w-]{1,100}$/.test(id);

  function citations(sources) {
    if (!Array.isArray(sources)) return [];
    return sources.slice(0, LIMITS.sources).flatMap((source) => {
      if (!source || typeof source.source_file !== "string" || !source.source_file.trim()) return [];
      const item = { source_file: source.source_file.slice(0, 255) };
      for (const key of ["page_number", "chunk_number"]) {
        if (Number.isInteger(source[key]) && source[key] > 0) item[key] = source[key];
      }
      if (typeof source.excerpt === "string") item.excerpt = source.excerpt.slice(0, 2000);
      return [item];
    });
  }

  function create(options = {}) {
    const now = options.now || (() => new Date().toISOString());
    let sequence = 0;
    const id = () => globalThis.crypto?.randomUUID?.()
      || `chat-${Date.now().toString(36)}-${++sequence}-${Math.random().toString(36).slice(2)}`;
    let state = { version: 1, activeConversationId: null, conversations: [] };
    let storage;
    let writable = true;
    let warning = "";
    let info = "";
    const memoryWarning = () => { writable = false; warning = "Penyimpanan browser tidak tersedia. Percakapan baru/perubahan hanya tersimpan selama tab ini terbuka."; };
    const active = () => state.conversations.find((row) => row.id === state.activeConversationId);
    const oldest = (protectedIds = []) => state.conversations.filter((row) => row.id !== state.activeConversationId && !protectedIds.includes(row.id))
      .sort((a, b) => a.updatedAt.localeCompare(b.updatedAt) || a.id.localeCompare(b.id))[0];
    function pruneConversation(protectedIds = []) {
      const row = oldest(protectedIds);
      if (!row) return false;
      state.conversations = state.conversations.filter((item) => item.id !== row.id);
      info = "Batas penyimpanan tercapai. Percakapan tidak aktif yang paling lama telah dihapus.";
      return true;
    }
    function limitMessages(row) {
      while (row.messages.length > LIMITS.messages) {
        const removed = row.messages.shift();
        // Remove the whole turn, even when an older failed question was retried later.
        row.messages = row.messages.filter((message) => message.replyTo !== removed.id);
        info = "Riwayat dibatasi 40 pesan per percakapan. Pesan paling lama telah dihapus.";
      }
    }
    function save(protectedIds = []) {
      if (!writable) return;
      try {
        let json = JSON.stringify(state);
        while (json.length > LIMITS.storageChars && pruneConversation(protectedIds)) json = JSON.stringify(state);
        if (json.length > LIMITS.storageChars) throw new Error("Local history limit");
        storage.setItem(KEY, json);
      } catch { memoryWarning(); }
    }
    function empty() {
      const date = now();
      return { id: id(), title: DEFAULT_TITLE, createdAt: date, updatedAt: date, messages: [] };
    }
    function restore(raw) {
      if (raw.length > LIMITS.storageChars) throw new Error("Oversized history");
      const data = JSON.parse(raw);
      if (data?.version !== 1 || !Array.isArray(data.conversations) || data.conversations.length > 100) throw new Error("Unsupported history");
      const used = new Set();
      const rows = data.conversations.map((row) => {
        if (!row || !validId(row.id) || used.has(row.id) || typeof row.title !== "string" || !row.title.trim()
          || !Array.isArray(row.messages) || row.messages.length > 1000
          || !Number.isFinite(Date.parse(row.createdAt)) || !Number.isFinite(Date.parse(row.updatedAt))) throw new Error("Invalid conversation");
        used.add(row.id);
        const ids = new Set();
        const messages = row.messages.map((message) => {
          if (!message || !validId(message.id) || ids.has(message.id) || !["user", "assistant"].includes(message.role)
            || typeof message.content !== "string" || !message.content.trim() || message.content.length > LIMITS.content) throw new Error("Invalid message");
          ids.add(message.id);
          const clean = { id: message.id, role: message.role, content: message.content };
          if (message.role === "assistant") {
            if (!validId(message.replyTo)) throw new Error("Missing question reference");
            clean.replyTo = message.replyTo;
            clean.sources = citations(message.sources);
          }
          return clean;
        });
        const users = new Set(messages.filter((m) => m.role === "user").map((m) => m.id));
        const replies = new Set();
        for (const message of messages.filter((m) => m.role === "assistant")) {
          if (!users.has(message.replyTo) || replies.has(message.replyTo)) throw new Error("Invalid turn");
          replies.add(message.replyTo);
        }
        const clean = { id: row.id, title: row.title.trim().slice(0, LIMITS.title), createdAt: new Date(row.createdAt).toISOString(), updatedAt: new Date(row.updatedAt).toISOString(), messages };
        limitMessages(clean);
        return clean;
      });
      return { version: 1, activeConversationId: used.has(data.activeConversationId) ? data.activeConversationId : rows[0]?.id, conversations: rows };
    }
    try {
      storage = options.storage || globalThis.localStorage;
      const raw = storage.getItem(KEY);
      if (raw !== null) {
        try { state = restore(raw); }
        catch { writable = false; warning = "Riwayat browser tidak dapat dibaca. Data lama tidak ditimpa; percakapan sesi ini hanya tersimpan di tab ini."; }
      }
    } catch { memoryWarning(); }
    if (!state.conversations.length) {
      const row = empty();
      state.conversations.push(row);
      state.activeConversationId = row.id;
    }
    while (state.conversations.length > LIMITS.conversations) pruneConversation();
    save();

    return Object.freeze({
      snapshot: () => clone(state),
      active: () => clone(active()),
      notice: () => ({ text: warning || info || "Percakapan tersimpan di browser ini.", warning: !!warning }),
      list: () => state.conversations.map(({ id, title }) => ({ id, title })),
      select(conversationId) {
        if (!state.conversations.some((row) => row.id === conversationId)) return false;
        state.activeConversationId = conversationId;
        save();
        return true;
      },
      newChat() {
        if (!active().messages.length) return active().id;
        const previous = active().id;
        let row = state.conversations.find((item) => !item.messages.length);
        if (!row) { row = empty(); state.conversations.unshift(row); }
        state.activeConversationId = row.id;
        while (state.conversations.length > LIMITS.conversations) pruneConversation([previous]);
        save([previous]);
        return row.id;
      },
      rename(conversationId, title) {
        const row = state.conversations.find((item) => item.id === conversationId);
        if (!row || typeof title !== "string" || !title.trim() || title.trim().length > LIMITS.title) return false;
        row.title = title.trim(); row.updatedAt = now(); save(); return true;
      },
      remove(conversationId) {
        if (!state.conversations.some((row) => row.id === conversationId)) return false;
        state.conversations = state.conversations.filter((row) => row.id !== conversationId);
        if (!active()) {
          if (!state.conversations.length) state.conversations.push(empty());
          state.activeConversationId = state.conversations[0].id;
        }
        save(); return true;
      },
      addUser(content) {
        const row = active();
        const question = { id: id(), role: "user", content: content.slice(0, 4000) };
        if (!row.messages.length && row.title === DEFAULT_TITLE) {
          const title = content.trim().replace(/\s+/g, " ");
          row.title = title.length > 48 ? title.slice(0, 47).trimEnd() + "…" : title;
        }
        row.messages.push(question); row.updatedAt = now(); limitMessages(row); save();
        return question.id;
      },
      complete(questionId, question, answer, sources) {
        const row = active();
        if (row.messages.some((message) => message.replyTo === questionId)) return;
        // An old retry may outlive message pruning in the current tab.
        if (!row.messages.some((message) => message.id === questionId)) row.messages.push({ id: questionId, role: "user", content: question.slice(0, 4000) });
        row.messages.push({ id: id(), role: "assistant", replyTo: questionId, content: answer.slice(0, LIMITS.content), sources: citations(sources) });
        row.updatedAt = now(); limitMessages(row); save();
      },
      history() {
        const row = active();
        const users = new Map(row.messages.filter((message) => message.role === "user").map((message) => [message.id, message]));
        return row.messages.filter((message) => message.role === "assistant" && users.has(message.replyTo)).slice(-3)
          .flatMap((message) => [{ role: "user", content: users.get(message.replyTo).content.slice(0, 2000) }, { role: "assistant", content: message.content.slice(0, 2000) }]);
      },
    });
  }
  globalThis.ConversationStore = Object.freeze({ create, KEY, LIMITS });
})();
