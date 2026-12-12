/**
 * Live Commons Chat Module with AI Language Bridge
 */
const StratumChat = {
  ws: null,
  messages: [],

  init() {
    this.setupEventListeners();
    if (StratumState.district) {
      this.connectWebSocket(StratumState.district.id);
      this.loadMessages();
    }
  },

  setupEventListeners() {
    // Chat submit
    const form = document.getElementById("chat-form");
    if (form) {
      form.addEventListener("submit", (e) => {
        e.preventDefault();
        this.sendMessage();
      });
    }

    // Quick Prompt Chips
    document.querySelectorAll(".chip").forEach(chip => {
      chip.addEventListener("click", () => {
        const input = document.getElementById("chat-input");
        const promptText = chip.dataset.prompt;
        if (input && promptText) {
          input.value = promptText;
          input.focus();
        }
      });
    });

    // AI Bridge Toggle
    const aiToggle = document.getElementById("ai-bridge-toggle");
    if (aiToggle) {
      aiToggle.addEventListener("click", () => {
        StratumState.autoTranslate = !StratumState.autoTranslate;
        aiToggle.classList.toggle("active", StratumState.autoTranslate);
        document.getElementById("ai-toggle-status").textContent = 
          StratumState.autoTranslate ? "AI Bridge ON" : "AI Bridge OFF";
        this.renderMessages();
      });
    }
  },

  connectWebSocket(districtId) {
    if (this.ws) {
      try { this.ws.close(); } catch(e) {}
    }

    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws/district/${districtId}`;

    try {
      this.ws = new WebSocket(wsUrl);

      this.ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.type === "new_message") {
          this.messages.push(data.message);
          this.renderMessages();
          this.scrollToBottom();
        }
      };

      this.ws.onclose = () => {
        // Reconnect after brief backoff
        setTimeout(() => {
          if (StratumState.district && StratumState.district.id === districtId) {
            this.connectWebSocket(districtId);
          }
        }, 3000);
      };
    } catch (err) {
      console.warn("WebSocket init error:", err);
    }
  },

  async loadMessages() {
    if (!StratumState.district) return;
    try {
      const res = await fetch(`/api/chat/${StratumState.district.id}`);
      const data = await res.json();
      this.messages = data.messages || [];
      this.renderMessages();
      this.scrollToBottom();
    } catch (err) {
      console.error("Failed to load chat messages:", err);
    }
  },

  renderMessages() {
    const container = document.getElementById("chat-messages");
    if (!container) return;

    container.innerHTML = "";

    this.messages.forEach(msg => {
      const msgEl = document.createElement("div");
      msgEl.className = `chat-msg ${msg.is_resident_verified ? "resident-verified" : ""}`;

      let badgeClass = "wanderer";
      if (msg.user_badge.toLowerCase().includes("resident")) badgeClass = "resident";
      else if (msg.user_badge.toLowerCase().includes("keeper")) badgeClass = "keeper";

      const showTranslation = StratumState.autoTranslate && msg.translated_text && msg.translated_text !== msg.original_text;

      // Time formatting
      let timeStr = "Just now";
      if (msg.created_at) {
        try {
          const d = new Date(msg.created_at);
          timeStr = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        } catch(e) {}
      }

      msgEl.innerHTML = `
        <div class="chat-msg-header">
          <div class="msg-author">
            <span>${msg.user_handle}</span>
            <span class="badge-tag ${badgeClass}">${msg.user_badge}</span>
          </div>
          <span class="msg-time">${timeStr}</span>
        </div>
        
        <div class="msg-content-original" style="display: flex; justify-content: space-between; align-items: flex-start; gap: 8px;">
          <span>${this.escapeHtml(msg.original_text)}</span>
          ${msg.original_lang === "ja" ? `
            <button class="pronounce-btn" title="Listen to Japanese pronunciation" onclick="StratumAudio.speakJapanese('${this.escapeHtml(msg.original_text).replace(/'/g, "\\'")}')" style="background: transparent; border: none; font-size: 0.82rem; cursor: pointer; flex-shrink: 0; opacity: 0.75;">
              🗣️
            </button>
          ` : ""}
        </div>

        ${showTranslation ? `
          <div class="msg-content-translated">
            <span style="font-size: 0.65rem; text-transform: uppercase; letter-spacing: 0.5px; opacity: 0.8;">🌐 AI Bridge [${msg.target_lang.toUpperCase()}]:</span><br>
            ${this.escapeHtml(msg.translated_text)}
          </div>
        ` : ""}

        <div class="chat-msg-footer">
          <span class="pulse-type-tag">#${msg.tag || "pulse"}</span>
          <button class="upvote-btn" onclick="StratumChat.upvoteMessage(${msg.id}, this)">
            ▲ Helpful (<span class="upvote-count">${msg.upvotes || 0}</span>)
          </button>
        </div>
      `;

      container.appendChild(msgEl);
    });
  },

  async sendMessage() {
    const input = document.getElementById("chat-input");
    const text = input.value.trim();
    if (!text || !StratumState.district) return;

    input.value = "";

    try {
      const res = await fetch("/api/chat/send", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          district_id: StratumState.district.id,
          user_handle: StratumState.ephemeralHandle,
          user_badge: "Wanderer",
          text: text,
          is_resident: false
        })
      });
      const data = await res.json();
      if (data.status === "success") {
        // If websocket didn't already append it:
        if (!this.messages.some(m => m.id === data.message.id)) {
          this.messages.push(data.message);
          this.renderMessages();
          this.scrollToBottom();
        }
      }
    } catch (err) {
      console.error("Failed to send message:", err);
      showToast("Error sending message. Check connection.");
    }
  },

  async upvoteMessage(msgId, btnEl) {
    try {
      const res = await fetch(`/api/chat/upvote/${msgId}`, { method: "POST" });
      const data = await res.json();
      if (data.status === "success") {
        const countSpan = btnEl.querySelector(".upvote-count");
        if (countSpan) {
          countSpan.textContent = data.upvotes;
        }
        btnEl.style.color = "#ff007f";
        btnEl.style.borderColor = "#ff007f";
      }
    } catch (err) {
      console.error("Failed to upvote:", err);
    }
  },

  scrollToBottom() {
    const container = document.getElementById("chat-messages");
    if (container) {
      setTimeout(() => {
        container.scrollTop = container.scrollHeight;
      }, 50);
    }
  },

  escapeHtml(str) {
    if (!str) return "";
    return str
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }
};

window.StratumChat = StratumChat;
