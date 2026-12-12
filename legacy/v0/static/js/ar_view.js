/**
 * Stratum AR Lens Module
 * Spatial holographic camera overlay showing persistent notes anchored to the physical world
 * Features 360° pan controls, gyroscope orientation, and depth-scaled holographic capsules
 */
const StratumAR = {
  stream: null,
  active: false,
  compassHeading: 45,
  panX: 0,
  isDragging: false,
  startX: 0,

  init() {
    const btnOpen = document.getElementById("btn-open-ar");
    const btnClose = document.getElementById("btn-close-ar");
    const modal = document.getElementById("ar-modal");

    if (btnOpen && modal) {
      btnOpen.addEventListener("click", () => {
        this.openAR();
      });
    }

    if (btnClose && modal) {
      btnClose.addEventListener("click", () => {
        this.closeAR();
      });
    }

    this.setupPanAndGyro();
  },

  setupPanAndGyro() {
    const modal = document.getElementById("ar-modal");
    if (!modal) return;

    // Mouse drag for 360 pan on desktop
    modal.addEventListener("mousedown", (e) => {
      if (e.target.closest(".ar-controls-top") || e.target.closest(".ar-floating-anchor")) return;
      this.isDragging = true;
      this.startX = e.clientX;
    });

    window.addEventListener("mousemove", (e) => {
      if (!this.active || !this.isDragging) return;
      const dx = e.clientX - this.startX;
      this.startX = e.clientX;
      this.updatePan(dx);
    });

    window.addEventListener("mouseup", () => {
      this.isDragging = false;
    });

    // Touch drag for mobile
    modal.addEventListener("touchstart", (e) => {
      if (e.target.closest(".ar-controls-top") || e.target.closest(".ar-floating-anchor")) return;
      if (e.touches.length === 1) {
        this.isDragging = true;
        this.startX = e.touches[0].clientX;
      }
    });

    modal.addEventListener("touchmove", (e) => {
      if (!this.active || !this.isDragging || e.touches.length !== 1) return;
      const dx = e.touches[0].clientX - this.startX;
      this.startX = e.touches[0].clientX;
      this.updatePan(dx);
    });

    modal.addEventListener("touchend", () => {
      this.isDragging = false;
    });

    // Device orientation gyroscope for mobile devices
    if (window.DeviceOrientationEvent) {
      window.addEventListener("deviceorientation", (e) => {
        if (!this.active) return;
        if (e.alpha !== null) {
          this.compassHeading = Math.round(e.alpha);
          this.panX = -(this.compassHeading * 4);
          this.applyPanTransform();
        }
      });
    }
  },

  updatePan(deltaX) {
    this.panX += deltaX * 1.5;
    // Update compass heading
    this.compassHeading = Math.floor((-this.panX / 4) % 360);
    if (this.compassHeading < 0) this.compassHeading += 360;
    this.applyPanTransform();
  },

  applyPanTransform() {
    const scene = document.getElementById("ar-simulated-scene");
    if (scene) {
      scene.style.backgroundPosition = `${this.panX * 0.5}px center`;
    }

    const compassEl = document.getElementById("ar-compass-heading");
    if (compassEl) {
      compassEl.textContent = `${String(this.compassHeading).padStart(3, '0')}° ${this.getDirection(this.compassHeading)}`;
    }

    // Shift floating anchors according to pan
    const layer = document.getElementById("ar-anchors-layer");
    if (layer) {
      layer.style.transform = `translateX(${this.panX * 0.8}px)`;
    }
  },

  getDirection(heading) {
    const dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
    return dirs[Math.round(heading / 45) % 8];
  },

  async openAR() {
    const modal = document.getElementById("ar-modal");
    if (!modal) return;

    modal.classList.add("active");
    this.active = true;

    if (window.StratumAudio) {
      window.StratumAudio.playUnlockChime();
    }

    const videoEl = document.getElementById("ar-video");
    const sceneEl = document.getElementById("ar-simulated-scene");

    // Attempt to access rear/environment camera
    if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
      try {
        this.stream = await navigator.mediaDevices.getUserMedia({
          video: { facingMode: "environment" }
        });
        videoEl.srcObject = this.stream;
        videoEl.style.display = "block";
        sceneEl.style.display = "none";
      } catch (err) {
        console.log("Camera access not available, using simulated Tokyo AR environment.");
        videoEl.style.display = "none";
        sceneEl.style.display = "block";
      }
    } else {
      videoEl.style.display = "none";
      sceneEl.style.display = "block";
    }

    this.renderFloatingAnchors();
    showToast("👓 AR Lens Active. Drag to look 360° around the district!");
  },

  closeAR() {
    const modal = document.getElementById("ar-modal");
    if (modal) {
      modal.classList.remove("active");
    }
    this.active = false;

    if (this.stream) {
      this.stream.getTracks().forEach(track => track.stop());
      this.stream = null;
    }
  },

  renderFloatingAnchors() {
    const container = document.getElementById("ar-anchors-layer");
    if (!container) return;

    container.innerHTML = "";
    const notes = StratumGuestbook.currentNotes || [];

    // Spread across 360 degree panoramic horizontal span
    const basePositions = [
      { top: "34%", left: "15%" },
      { top: "46%", left: "45%" },
      { top: "60%", left: "78%" },
      { top: "28%", left: "115%" },
      { top: "52%", left: "145%" }
    ];

    notes.slice(0, 5).forEach((note, idx) => {
      const pos = basePositions[idx % basePositions.length];
      const anchorEl = document.createElement("div");
      anchorEl.className = "ar-floating-anchor";
      anchorEl.style.top = pos.top;
      anchorEl.style.left = pos.left;

      const isUnlocked = note.is_unlocked;
      const statusIcon = isUnlocked ? "🔓" : "🔒";

      // Scale and opacity according to depth distance
      let scale = 1.0;
      let opacity = 0.95;
      if (note.distance_m < 35) {
        scale = 1.15;
      } else if (note.distance_m > 100) {
        scale = 0.85;
        opacity = 0.75;
      }

      anchorEl.style.transform = `scale(${scale})`;
      anchorEl.style.opacity = opacity;

      anchorEl.innerHTML = `
        <div style="font-weight: 700; color: ${isUnlocked ? 'var(--cyan)' : 'var(--amber)'}; display: flex; align-items: center; justify-content: space-between; gap: 4px;">
          <span>${statusIcon} ${note.location_name}</span>
          ${isUnlocked ? `<span style="font-size: 0.65rem; background: rgba(0,240,255,0.2); color: var(--cyan); padding: 1px 5px; border-radius: 4px;">DECRYPTED</span>` : ''}
        </div>
        <div style="font-size: 0.72rem; color: #cbd5e1; margin-top: 3px;">
          📍 <b>${note.distance_m}m</b> away • ${note.epoch_category.replace('_', ' ')}
        </div>
        <div style="font-size: 0.68rem; color: var(--text-muted); margin-top: 2px;">
          "${isUnlocked ? note.memory_text.substring(0, 52) + '...' : 'Proximity locked spatial capsule'}"
        </div>
      `;

      anchorEl.addEventListener("click", () => {
        if (window.StratumAudio) {
          window.StratumAudio.playChirp();
        }
        if (isUnlocked) {
          showToast(`Decrypted AR Memory: "${note.memory_text.substring(0, 90)}..."`);
        } else {
          showToast(`🔒 Locked. Stand within ${int(note.unlock_radius_m)}m to decrypt.`);
        }
      });

      container.appendChild(anchorEl);
    });
  }
};

window.StratumAR = StratumAR;
