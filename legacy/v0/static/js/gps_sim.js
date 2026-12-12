/**
 * GPS Simulation, Walking Controls & Geolocation Hook
 */
const StratumGPS = {
  STEP_DELTA: 0.00018, // ~20 meters per step

  init() {
    this.setupDPad();
    this.setupWalkToggle();
    this.setupRealGPS();
  },

  async teleportTo(lat, lng) {
    StratumState.coords.lat = lat;
    StratumState.coords.lng = lng;
    await verifyPresence(lat, lng);
    StratumGuestbook.loadNotes();
  },

  setupDPad() {
    const btnN = document.getElementById("dpad-n");
    const btnS = document.getElementById("dpad-s");
    const btnE = document.getElementById("dpad-e");
    const btnW = document.getElementById("dpad-w");

    if (btnN) btnN.addEventListener("click", () => this.step(this.STEP_DELTA, 0));
    if (btnS) btnS.addEventListener("click", () => this.step(-this.STEP_DELTA, 0));
    if (btnE) btnE.addEventListener("click", () => this.step(0, this.STEP_DELTA));
    if (btnW) btnW.addEventListener("click", () => this.step(0, -this.STEP_DELTA));

    // Keyboard arrow keys when not typing in chat input
    window.addEventListener("keydown", (e) => {
      const activeEl = document.activeElement;
      if (activeEl && (activeEl.tagName === "INPUT" || activeEl.tagName === "TEXTAREA")) {
        return;
      }
      if (e.key === "ArrowUp") { e.preventDefault(); this.step(this.STEP_DELTA, 0); }
      if (e.key === "ArrowDown") { e.preventDefault(); this.step(-this.STEP_DELTA, 0); }
      if (e.key === "ArrowRight") { e.preventDefault(); this.step(0, this.STEP_DELTA); }
      if (e.key === "ArrowLeft") { e.preventDefault(); this.step(0, -this.STEP_DELTA); }
    });
  },

  async step(deltaLat, deltaLng) {
    StratumState.coords.lat += deltaLat;
    StratumState.coords.lng += deltaLng;
    await verifyPresence(StratumState.coords.lat, StratumState.coords.lng);
    StratumGuestbook.loadNotes();
  },

  setupWalkToggle() {
    const btnWalk = document.getElementById("btn-sim-walk");
    if (!btnWalk) return;

    btnWalk.addEventListener("click", () => {
      StratumState.isWalking = !StratumState.isWalking;
      btnWalk.classList.toggle("active", StratumState.isWalking);
      btnWalk.innerHTML = StratumState.isWalking ? "⏸ Stop Walk" : "🚶 Simulate Walk";

      if (StratumState.isWalking) {
        showToast("Simulating slow stroll through neighborhood...");
        let angle = 0;
        StratumState.walkInterval = setInterval(async () => {
          angle += 0.35;
          const dLat = Math.sin(angle) * 0.00012;
          const dLng = Math.cos(angle) * 0.00012;
          StratumState.coords.lat += dLat;
          StratumState.coords.lng += dLng;
          await verifyPresence(StratumState.coords.lat, StratumState.coords.lng);
          StratumGuestbook.loadNotes();
        }, 2200);
      } else {
        clearInterval(StratumState.walkInterval);
        showToast("Simulation paused.");
      }
    });
  },

  setupRealGPS() {
    const btnReal = document.getElementById("btn-real-gps");
    if (!btnReal) return;

    btnReal.addEventListener("click", () => {
      if ("geolocation" in navigator) {
        showToast("Requesting device GPS coordinates...");
        navigator.geolocation.getCurrentPosition(
          async (pos) => {
            await this.teleportTo(pos.coords.latitude, pos.coords.longitude);
            showToast(`Device GPS locked: ${formatCoords(pos.coords.latitude, pos.coords.longitude)}`);
          },
          (err) => {
            console.warn("GPS error:", err);
            showToast("GPS access unavailable or denied. Using Tokyo simulated coordinates.");
          },
          { enableHighAccuracy: true }
        );
      } else {
        showToast("Geolocation not supported by this browser.");
      }
    });
  }
};

window.StratumGPS = StratumGPS;
