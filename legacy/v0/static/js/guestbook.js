/**
 * Digital Guestbook & Spatial Memory Anchors Module
 * Implements physical proximity unlocking and time-traveling bonds
 */
const StratumGuestbook = {
  currentNotes: [],
  activeEpoch: "all",
  activeCategory: "all",
  activeSort: "distance_asc",

  init() {
    this.setupFilters();
    this.setupTraceModal();
    this.loadNotes();
  },

  setupFilters() {
    // Epoch filter buttons
    document.querySelectorAll(".epoch-btn").forEach(btn => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".epoch-btn").forEach(b => b.classList.remove("active"));
        btn.classList.add("active");
        this.activeEpoch = btn.dataset.epoch;
        this.loadNotes();
      });
    });

    // Category filter dropdown
    const catSelect = document.getElementById("guestbook-category-filter");
    if (catSelect) {
      catSelect.addEventListener("change", (e) => {
        this.activeCategory = e.target.value;
        this.loadNotes();
      });
    }

    // Distance & attribute sort dropdown
    const sortSelect = document.getElementById("guestbook-sort-select");
    if (sortSelect) {
      sortSelect.addEventListener("change", (e) => {
        this.activeSort = e.target.value;
        this.renderNotes();
      });
    }
  },

  setupTraceModal() {
    const modal = document.getElementById("leave-trace-modal");
    const openBtn = document.getElementById("btn-open-trace-modal");
    const closeBtn = document.getElementById("btn-close-trace-modal");
    const form = document.getElementById("leave-trace-form");

    if (openBtn && modal) {
      openBtn.addEventListener("click", () => {
        document.getElementById("trace-latlng-display").textContent = 
          formatCoords(StratumState.coords.lat, StratumState.coords.lng);
        modal.classList.add("active");
      });
    }

    if (closeBtn && modal) {
      closeBtn.addEventListener("click", () => {
        modal.classList.remove("active");
      });
    }

    if (form) {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        await this.createTrace();
        modal.classList.remove("active");
      });
    }
  },

  unlockedCache: new Set(),

  async loadNotes() {
    try {
      const url = `/api/guestbook?lat=${StratumState.coords.lat}&lng=${StratumState.coords.lng}&district_id=${StratumState.district ? StratumState.district.id : ''}&epoch=${this.activeEpoch}&category=${this.activeCategory}&sort=${this.activeSort}`;
      const res = await fetch(url);
      const data = await res.json();
      const newNotes = data.notes || [];

      // Detect newly decrypted memory capsules to trigger spatial audio chime!
      newNotes.forEach(n => {
        if (n.is_unlocked && !this.unlockedCache.has(n.id)) {
          this.unlockedCache.add(n.id);
          if (window.StratumAudio) {
            window.StratumAudio.playUnlockChime();
          }
          showToast(`🔓 Spatial Memory Decrypted at ${n.location_name}!`);
        }
      });

      this.currentNotes = newNotes;
      this.renderNotes();
      
      // Update pins on map
      if (window.StratumMap) {
        window.StratumMap.renderNotesOnMap();
      }
    } catch (err) {
      console.error("Failed to load guestbook notes:", err);
    }
  },

  renderNotes() {
    const container = document.getElementById("guestbook-notes-container");
    if (!container) return;

    if (this.currentNotes.length === 0) {
      container.innerHTML = `
        <div style="text-align: center; padding: 40px; color: var(--text-muted);">
          <p>No spatial traces match this temporal filter.</p>
          <p style="font-size: 0.75rem; margin-top: 8px;">Be the first to anchor a memory at these coordinates!</p>
        </div>
      `;
      return;
    }

    container.innerHTML = "";

    // Sort notes dynamically according to activeSort
    const notesToRender = [...this.currentNotes];
    if (this.activeSort === "distance_asc") {
      notesToRender.sort((a, b) => (a.distance_m ?? Infinity) - (b.distance_m ?? Infinity));
    } else if (this.activeSort === "distance_desc") {
      notesToRender.sort((a, b) => (b.distance_m ?? 0) - (a.distance_m ?? 0));
    } else if (this.activeSort === "resonances") {
      notesToRender.sort((a, b) => (b.resonances ?? 0) - (a.resonances ?? 0));
    } else if (this.activeSort === "newest") {
      notesToRender.sort((a, b) => (b.id ?? 0) - (a.id ?? 0));
    }

    notesToRender.forEach(note => {
      const card = document.createElement("div");
      card.className = `spatial-note-card ${note.is_unlocked ? "unlocked" : "locked"}`;

      const isUnlocked = note.is_unlocked;
      const statusIcon = isUnlocked ? "🔓 Decrypted" : "🔒 Proximity Locked";
      const statusClass = isUnlocked ? "unlocked" : "locked";

      // Calculate proximity bar percent (100% when within unlock radius)
      const maxRange = note.unlock_radius_m * 3.5;
      const progress = Math.min(100, Math.max(10, Math.round((1 - Math.max(0, note.distance_m - note.unlock_radius_m) / maxRange) * 100)));

      card.innerHTML = `
        <div class="note-proximity-bar">
          <span class="lock-status ${statusClass}">${statusIcon}</span>
          <span class="distance-tag">
            ${note.distance_m}m away (Unlock: ≤${note.unlock_radius_m}m)
          </span>
        </div>

        ${!isUnlocked ? `
          <div style="margin: 4px 0;">
            <div style="display: flex; justify-content: space-between; font-size: 0.65rem; color: var(--amber); margin-bottom: 2px;">
              <span>Proximity Decryption Progress</span>
              <span>${progress}%</span>
            </div>
            <div style="width: 100%; height: 4px; background: rgba(255,255,255,0.08); border-radius: 2px; overflow: hidden;">
              <div style="width: ${progress}%; height: 100%; background: linear-gradient(90deg, var(--amber), var(--cyan)); border-radius: 2px;"></div>
            </div>
          </div>
        ` : ""}

        <div class="note-location-name" style="display: flex; justify-content: space-between; align-items: center;">
          <span>📍 ${note.location_name}</span>
          <button class="pronounce-btn" title="Pronounce location in Japanese" onclick="StratumAudio.speakJapanese('${note.location_name}')" style="background: transparent; border: none; font-size: 0.85rem; cursor: pointer;">
            🗣️
          </button>
        </div>

        <div class="note-author-row">
          <span>By <b>${note.author_handle}</b></span>
          <span>•</span>
          <span>Origin: ${note.author_origin}</span>
          <span>•</span>
          <span>${note.created_at}</span>
        </div>

        <div class="note-text ${isUnlocked ? '' : 'redacted'}">
          ${note.display_text}
        </div>

        ${isUnlocked && note.photo_url ? `
          <div style="border-radius: 8px; overflow: hidden; margin-top: 4px; max-height: 140px;">
            <img src="${note.photo_url}" style="width: 100%; height: 100%; object-fit: cover;" alt="Memory Photo">
          </div>
        ` : ""}

        <div style="display: flex; justify-content: space-between; align-items: center; margin-top: 6px;">
          <button class="resonate-btn" onclick="StratumGuestbook.resonateNote(${note.id}, this)">
            ❤️ Resonate (<span class="resonance-count">${note.resonances}</span>)
          </button>
          <div style="display: flex; gap: 6px;">
            <button class="btn-ctrl" style="font-size: 0.7rem; padding: 3px 8px;" onclick="StratumMap.drawGuideRoute(${note.lat}, ${note.lng}, '${note.location_name}')">
              Show Path ↗
            </button>
            ${!isUnlocked ? `
              <button class="btn-ctrl" style="font-size: 0.7rem; padding: 3px 8px; background: rgba(0, 240, 255, 0.15); border-color: var(--cyan); color: #fff;" onclick="StratumGPS.teleportTo(${note.lat}, ${note.lng})">
                Walk Here
              </button>
            ` : ""}
          </div>
        </div>
      `;

      container.appendChild(card);
    });
  },

  async resonateNote(noteId, btnEl) {
    try {
      const res = await fetch(`/api/guestbook/${noteId}/resonate`, { method: "POST" });
      const data = await res.json();
      if (data.status === "success") {
        const countSpan = btnEl.querySelector(".resonance-count");
        if (countSpan) {
          countSpan.textContent = data.resonances;
        }
        btnEl.style.color = "#ff007f";
        btnEl.style.borderColor = "#ff007f";
        showToast("✨ Left a temporal resonance bond at this anchor.");
      }
    } catch (err) {
      console.error("Resonance error:", err);
    }
  },

  async createTrace() {
    const locName = document.getElementById("trace-location-name").value.trim();
    const memText = document.getElementById("trace-memory-text").value.trim();
    const category = document.getElementById("trace-category").value;
    const origin = document.getElementById("trace-origin").value.trim() || "Wanderer";

    if (!locName || !memText) {
      showToast("Please fill in location name and memory reflection.");
      return;
    }

    try {
      const res = await fetch("/api/guestbook/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          lat: StratumState.coords.lat,
          lng: StratumState.coords.lng,
          location_name: locName,
          memory_text: memText,
          category: category,
          author_origin: origin,
          unlock_radius_m: 40.0
        })
      });
      const data = await res.json();
      if (data.status === "success") {
        showToast("✨ Persistent Spatial Anchor dropped at your coordinates!");
        this.loadNotes();
      }
    } catch (err) {
      console.error("Failed to create trace:", err);
      showToast("Error creating trace.");
    }
  }
};

window.StratumGuestbook = StratumGuestbook;
