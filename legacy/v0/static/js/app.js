/**
 * Stratum Core Application State and Lifecycle
 */
const StratumState = {
  // Current user GPS coordinates (default: Shibuya Crossing)
  coords: {
    lat: 35.6595,
    lng: 139.7005
  },
  district: null,
  zkProof: null,
  ephemeralHandle: "Wanderer #---",
  isInsideGeofence: true,
  districtsList: [],
  activeTab: "chat", // "chat" | "guidebooks" | "guestbook"
  autoTranslate: true,
  isWalking: false,
  walkInterval: null
};

// UI Notification Helper
function showToast(message, duration = 3200) {
  let toast = document.getElementById("stratum-toast");
  if (!toast) {
    toast = document.createElement("div");
    toast.id = "stratum-toast";
    toast.className = "stratum-toast";
    document.body.appendChild(toast);
  }
  toast.innerHTML = `<span class="pulse-dot"></span> ${message}`;
  toast.classList.add("show");
  setTimeout(() => {
    toast.classList.remove("show");
  }, duration);
}

// Format coordinates nicely
function formatCoords(lat, lng) {
  return `${lat.toFixed(4)}° N, ${lng.toFixed(4)}° E`;
}

// Verify physical presence with Zero-Knowledge verification
async function verifyPresence(lat, lng) {
  try {
    const res = await fetch("/api/presence/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        lat: lat,
        lng: lng,
        client_nonce: "browser-" + (window.crypto.randomUUID ? window.crypto.randomUUID() : Math.random())
      })
    });
    const data = await res.json();
    
    const prevDistrictId = StratumState.district ? StratumState.district.id : null;
    StratumState.district = data.district;
    StratumState.zkProof = data.zk_proof;
    StratumState.ephemeralHandle = data.ephemeral_handle;
    StratumState.isInsideGeofence = data.is_inside_geofence;
    
    // Update Header UI
    document.getElementById("hud-coords").textContent = formatCoords(lat, lng);
    document.getElementById("hud-zk-proof").textContent = data.zk_proof;
    document.getElementById("hud-handle").textContent = data.ephemeral_handle;
    
    // Update district name in summary
    document.getElementById("current-district-name").textContent = data.district.name;
    document.getElementById("current-district-ja").textContent = data.district.japanese_name;
    document.getElementById("current-district-vibe").textContent = data.district.vibe_tag;
    document.getElementById("citizens-count").textContent = data.district.active_citizens_count;
    
    // If district boundary shifted, trigger room transition and notify user
    if (prevDistrictId && prevDistrictId !== data.district.id) {
      showToast(`Boundary Crossed: Entering ${data.district.name}`);
      // Re-connect WebSocket and reload tabs
      StratumChat.connectWebSocket(data.district.id);
      StratumChat.loadMessages();
      StratumGuidebooks.loadGuidebooks();
      StratumGuestbook.loadNotes();
    }
    
    // Update Map User marker
    if (window.StratumMap) {
      StratumMap.updateUserPosition(lat, lng);
    }

    return data;
  } catch (err) {
    console.error("Presence verification failed:", err);
  }
}

// Tab Switching
function setupTabs() {
  const tabs = document.querySelectorAll(".tab-btn");
  tabs.forEach(tab => {
    tab.addEventListener("click", () => {
      tabs.forEach(t => t.classList.remove("active"));
      tab.classList.add("active");
      
      const tabKey = tab.dataset.tab;
      StratumState.activeTab = tabKey;
      
      document.querySelectorAll(".tab-content").forEach(c => c.classList.remove("active"));
      const activeContent = document.getElementById(`tab-${tabKey}`);
      if (activeContent) {
        activeContent.classList.add("active");
      }
      
      if (tabKey === "guestbook") {
        StratumGuestbook.loadNotes();
      } else if (tabKey === "guidebooks") {
        StratumGuidebooks.loadGuidebooks();
      } else if (tabKey === "chat") {
        StratumChat.scrollToBottom();
      }
    });
  });
}

// Fetch all districts on start
async function fetchDistricts() {
  try {
    const res = await fetch("/api/districts");
    const data = await res.json();
    StratumState.districtsList = data.districts;
    
    const selector = document.getElementById("district-select");
    selector.innerHTML = "";
    data.districts.forEach(d => {
      const opt = document.createElement("option");
      opt.value = d.id;
      opt.textContent = `${d.name} (${d.japanese_name})`;
      selector.appendChild(opt);
    });
    
    selector.addEventListener("change", (e) => {
      const chosen = StratumState.districtsList.find(d => d.id === e.target.value);
      if (chosen) {
        StratumGPS.teleportTo(chosen.center.lat, chosen.center.lng);
      }
    });
  } catch (err) {
    console.error("Failed to load districts:", err);
  }
}

// App Initialization
document.addEventListener("DOMContentLoaded", async () => {
  setupTabs();
  await fetchDistricts();
  
  // Initialize Leaflet Map
  StratumMap.init();
  
  // Initial Presence Verification at default coordinates
  await verifyPresence(StratumState.coords.lat, StratumState.coords.lng);
  
  // Initialize Modules
  StratumChat.init();
  StratumGuidebooks.init();
  StratumGuestbook.init();
  StratumGPS.init();
  StratumAR.init();
  
  showToast("📍 Physical Location verified as Login Key. Welcome to Stratum.");
});
