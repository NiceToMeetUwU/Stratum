/**
 * Resident Curated Guidebooks Module (Anti-Overtourism & Wisdom Monetization)
 */
const StratumGuidebooks = {
  guidebooks: [],
  currentPlayingStopId: null,

  init() {
    this.setupCreateModal();
    this.loadGuidebooks();
  },

  setupCreateModal() {
    const btnOpen = document.getElementById("btn-open-create-gb-modal");
    const btnClose = document.getElementById("btn-close-create-gb-modal");
    const modal = document.getElementById("create-guidebook-modal");
    const form = document.getElementById("create-guidebook-form");

    if (btnOpen && modal) {
      btnOpen.addEventListener("click", () => {
        document.getElementById("gb-form-district-label").textContent = 
          StratumState.district ? `${StratumState.district.name} (${StratumState.district.japanese_name})` : "Shibuya Commons";
        modal.classList.add("active");
      });
    }

    if (btnClose && modal) {
      btnClose.addEventListener("click", () => {
        modal.classList.remove("active");
      });
    }

    if (form) {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        await this.submitGuidebook();
        modal.classList.remove("active");
      });
    }
  },

  async loadGuidebooks() {
    if (!StratumState.district) return;
    try {
      const res = await fetch(`/api/guidebooks?district_id=${StratumState.district.id}`);
      const data = await res.json();
      this.guidebooks = data.guidebooks || [];
      this.renderGuidebooks();
    } catch (err) {
      console.error("Failed to load guidebooks:", err);
    }
  },

  renderGuidebooks() {
    const container = document.getElementById("guidebooks-container");
    if (!container) return;

    if (this.guidebooks.length === 0) {
      container.innerHTML = `
        <div style="text-align: center; padding: 40px; color: var(--text-muted);">
          <p>No local resident guidebooks for this district yet.</p>
          <button class="btn-ctrl" style="margin: 12px auto;" onclick="document.getElementById('btn-open-create-gb-modal').click()">
            Become the First Resident Curator
          </button>
        </div>
      `;
      return;
    }

    container.innerHTML = "";

    this.guidebooks.forEach(gb => {
      const card = document.createElement("div");
      card.className = "guidebook-card";

      // Stops list HTML
      const stopsHtml = gb.stops.map((stop, idx) => `
        <div class="gb-stop-item">
          <div class="gb-stop-header">
            <span onclick="StratumGuidebooks.focusStop(${stop.lat}, ${stop.lng}, '${stop.title}')" style="cursor: pointer;">
              <b>${idx + 1}.</b> ${stop.title}
            </span>
            <div style="display: flex; align-items: center; gap: 4px;">
              <button class="pronounce-btn" title="Pronounce in Japanese" onclick="StratumAudio.speakJapanese('${stop.japanese_title || stop.title}')" style="background: transparent; border: none; font-size: 0.8rem; cursor: pointer;">
                🗣️
              </button>
              <span class="crowd-pill">${stop.crowd_level}</span>
            </div>
          </div>
          <div class="gb-stop-tip">
            💡 <i>${stop.insider_tip}</i>
          </div>
          ${stop.audio_note_title ? `
            <div class="audio-clip-banner" onclick="StratumGuidebooks.playAudioClip('${stop.id}', '${stop.audio_note_title}', '${gb.curator_name}')">
              <span class="audio-play-icon">${this.currentPlayingStopId === stop.id ? '⏸' : '▶'}</span>
              <span>Curator Voice Note: "${stop.audio_note_title}"</span>
              <div class="audio-wave-bars ${this.currentPlayingStopId === stop.id ? 'active' : ''}">
                <span></span><span></span><span></span><span></span>
              </div>
            </div>
          ` : ""}
        </div>
      `).join("");

      card.innerHTML = `
        <div class="gb-banner" style="background-image: url('${gb.cover_image}')">
          <div class="gb-banner-overlay">
            <span class="dispersion-badge">
              🛡️ ${gb.dispersion_score}% Anti-Overtourism Dispersion
            </span>
            <div class="gb-curator-row">
              <img src="${gb.curator_avatar}" class="curator-thumb" alt="${gb.curator_name}">
              <div class="curator-meta">
                <h4>${gb.curator_name}</h4>
                <span>${gb.curator_role}</span>
              </div>
            </div>
          </div>
        </div>

        <div class="gb-body">
          <h3>${gb.title}</h3>
          <div class="gb-ja-title">${gb.japanese_title}</div>
          <p class="gb-summary">${gb.summary}</p>

          <div style="font-size: 0.75rem; font-weight: 700; color: #fff; margin-bottom: 6px; display: flex; justify-content: space-between;">
            <span>Curated Stops (${gb.stops.length})</span>
            <span style="color: var(--cyan); cursor: pointer;" onclick="StratumGuidebooks.showAllStopsOnMap('${gb.id}')">View Route on Map ↗</span>
          </div>

          <div class="gb-stops-accordion">
            ${stopsHtml}
          </div>

          <div class="gb-actions">
            <span style="font-size: 0.72rem; color: var(--text-muted);">
              🔓 Unlocked by <b id="unlock-count-${gb.id}">${gb.unlocked_by_count}</b> wanderers
            </span>
            <button class="tip-curator-btn" onclick="StratumGuidebooks.tipCurator('${gb.id}', '${gb.curator_name}')">
              Support Curator (¥${gb.tip_amount_yen})
            </button>
          </div>
        </div>
      `;

      container.appendChild(card);
    });
  },

  playAudioClip(stopId, title, curatorName) {
    if (this.currentPlayingStopId === stopId) {
      this.currentPlayingStopId = null;
      showToast("Audio note paused");
    } else {
      this.currentPlayingStopId = stopId;
      if (window.StratumAudio) {
        window.StratumAudio.playUnlockChime();
      }
      showToast(`🎙️ Playing ${curatorName}'s insider commentary: "${title}"`);
    }
    this.renderGuidebooks();
  },

  focusStop(lat, lng, title) {
    if (window.StratumMap && window.StratumMap.map) {
      window.StratumMap.map.flyTo([lat, lng], 18, { duration: 1.2 });
      window.StratumMap.drawGuideRoute(lat, lng, title);
    }
  },

  showAllStopsOnMap(guidebookId) {
    const gb = this.guidebooks.find(g => g.id === guidebookId);
    if (!gb || !window.StratumMap) return;

    window.StratumMap.renderGuidebookStopsOnMap(gb.stops);
    showToast(`Plotted ${gb.stops.length} curated stops on your map`);
  },

  async tipCurator(guidebookId, curatorName) {
    try {
      const res = await fetch(`/api/guidebooks/${guidebookId}/tip`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ amount_yen: 300 })
      });
      const data = await res.json();
      if (data.status === "success") {
        const countEl = document.getElementById(`unlock-count-${guidebookId}`);
        if (countEl) {
          countEl.textContent = data.unlocked_by_count;
        }
        if (window.StratumAudio) {
          window.StratumAudio.playUnlockChime();
        }
        showToast(`🎉 Sent ¥300 directly to ${curatorName}! Secret audio unlocked.`);
      }
    } catch (err) {
      console.error("Tip failed:", err);
    }
  },

  async submitGuidebook() {
    const title = document.getElementById("gb-form-title").value.trim();
    const jaTitle = document.getElementById("gb-form-ja-title").value.trim();
    const curatorName = document.getElementById("gb-form-curator-name").value.trim();
    const curatorRole = document.getElementById("gb-form-curator-role").value.trim();
    const summary = document.getElementById("gb-form-summary").value.trim();
    const stop1Title = document.getElementById("gb-form-stop1-title").value.trim();
    const stop1Tip = document.getElementById("gb-form-stop1-tip").value.trim();

    if (!title || !curatorName || !stop1Title) {
      showToast("Please fill in required guidebook title, curator, and stop info.");
      return;
    }

    const payload = {
      district_id: StratumState.district ? StratumState.district.id : "shibuya",
      title: title,
      japanese_title: jaTitle || title,
      curator_name: curatorName,
      curator_role: curatorRole || "Local Resident",
      curator_avatar: "https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=150&q=80",
      curator_bio: `Lifelong local sharing anti-overtourism secrets in ${StratumState.district.name}.`,
      summary: summary || "Curated hidden local circuit designed to redistribute foot traffic into artisan businesses.",
      cover_image: "https://images.unsplash.com/photo-1503899036084-c55cdd92da26?auto=format&fit=crop&w=600&q=80",
      dispersion_score: 97,
      tip_amount_yen: 300,
      stops: [
        {
          id: `user-stop-${Date.now()}`,
          title: stop1Title,
          japanese_title: stop1Title,
          lat: StratumState.coords.lat,
          lng: StratumState.coords.lng,
          category: "Hidden Gem",
          insider_tip: stop1Tip || "Unlisted entrance. Cash only, respect quiet hours.",
          photo_url: "https://images.unsplash.com/photo-1557872943-16a5ac26437e?auto=format&fit=crop&w=500&q=80",
          crowd_level: "Quiet & Secret",
          audio_note_title: `Why ${curatorName} loves this spot`
        }
      ]
    };

    try {
      const res = await fetch("/api/guidebooks/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      const data = await res.json();
      if (data.status === "success") {
        showToast("✨ Resident Guidebook published to district!");
        if (window.StratumAudio) {
          window.StratumAudio.playUnlockChime();
        }
        await this.loadGuidebooks();
      }
    } catch(err) {
      console.error("Failed to create guidebook:", err);
      showToast("Error publishing guidebook.");
    }
  }
};

window.StratumGuidebooks = StratumGuidebooks;
