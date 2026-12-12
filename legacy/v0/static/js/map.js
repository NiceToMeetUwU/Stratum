/**
 * Leaflet Interactive Map Module for Stratum
 */
const StratumMap = {
  map: null,
  userMarker: null,
  radarCircle: null,
  districtLayers: {},
  notesLayerGroup: null,
  guidebookLayerGroup: null,

  init() {
    // Create Leaflet map centered on Shibuya
    this.map = L.map("map", {
      zoomControl: false,
      attributionControl: false
    }).setView([StratumState.coords.lat, StratumState.coords.lng], 16);

    // Zoom controls at bottom left
    L.control.zoom({ position: "bottomleft" }).addTo(this.map);

    // Base Layers (100% Free, NO API keys, NO watermarks)
    const osmDarkLayer = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      className: "osm-dark-tiles",
      attribution: "© OpenStreetMap contributors"
    });

    const esriDarkBase = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 16,
      attribution: "© Esri"
    });
    const esriDarkRef = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Reference/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 16
    });
    const esriDarkGroup = L.layerGroup([esriDarkBase, esriDarkRef]);

    const satelliteLayer = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 18,
      attribution: "© Esri World Imagery"
    });

    // Add OpenStreetMap Dark as default active layer
    osmDarkLayer.addTo(this.map);

    // Optional layer switcher in bottom left
    const baseMaps = {
      "🌃 Tokyo Dark (OSM)": osmDarkLayer,
      "🌑 Minimal Dark (Esri)": esriDarkGroup,
      "🛰️ Satellite View": satelliteLayer
    };
    L.control.layers(baseMaps, null, { position: "bottomleft" }).addTo(this.map);

    this.notesLayerGroup = L.layerGroup().addTo(this.map);
    this.guidebookLayerGroup = L.layerGroup().addTo(this.map);

    this.drawDistricts();
    this.createUserMarker(StratumState.coords.lat, StratumState.coords.lng);

    // Map click allows manual coordinate repositioning
    this.map.on("click", (e) => {
      StratumGPS.teleportTo(e.latlng.lat, e.latlng.lng);
    });
  },

  drawDistricts() {
    StratumState.districtsList.forEach(d => {
      const polygon = L.polygon(d.polygon, {
        color: d.id === "shibuya" ? "#00f0ff" : "#9d4edd",
        weight: 2,
        fillColor: d.id === "shibuya" ? "#00f0ff" : "#9d4edd",
        fillOpacity: 0.08,
        dashArray: "4, 6"
      }).addTo(this.map);

      polygon.bindTooltip(`<b>${d.name}</b><br><span style="color:#00f0ff">${d.japanese_name}</span>`, {
        permanent: false,
        direction: "center",
        className: "district-tooltip"
      });

      this.districtLayers[d.id] = polygon;
    });
  },

  createUserMarker(lat, lng) {
    const pulseIcon = L.divIcon({
      className: "user-marker-container",
      html: '<div class="user-marker-pulse"></div>',
      iconSize: [24, 24],
      iconAnchor: [12, 12]
    });

    this.userMarker = L.marker([lat, lng], { icon: pulseIcon }).addTo(this.map);

    // Draw radar unlock range (40m radius around user)
    this.radarCircle = L.circle([lat, lng], {
      radius: 40,
      color: "#00f0ff",
      weight: 1,
      fillColor: "#00f0ff",
      fillOpacity: 0.12,
      dashArray: "3, 5"
    }).addTo(this.map);
  },

  updateUserPosition(lat, lng) {
    if (this.userMarker) {
      this.userMarker.setLatLng([lat, lng]);
    }
    if (this.radarCircle) {
      this.radarCircle.setLatLng([lat, lng]);
    }
    if (this.map) {
      this.map.panTo([lat, lng], { animate: true, duration: 0.5 });
    }

    // Refresh guestbook note markers relative to new proximity
    this.renderNotesOnMap();
  },

  renderNotesOnMap() {
    if (!this.notesLayerGroup) return;
    this.notesLayerGroup.clearLayers();

    const notes = StratumGuestbook.currentNotes || [];
    notes.forEach(note => {
      const isUnlocked = note.is_unlocked;
      const color = isUnlocked ? "#00f0ff" : "#ffaa00";
      const iconSymbol = isUnlocked ? "🔓" : "🔒";

      const noteIcon = L.divIcon({
        className: "custom-note-pin",
        html: `
          <div style="
            background: rgba(10, 14, 24, 0.9);
            border: 2px solid ${color};
            border-radius: 50%;
            width: 28px;
            height: 28px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 13px;
            box-shadow: 0 0 10px ${color}88;
            cursor: pointer;
          ">
            ${iconSymbol}
          </div>
        `,
        iconSize: [28, 28],
        iconAnchor: [14, 14]
      });

      const marker = L.marker([note.lat, note.lng], { icon: noteIcon });
      
      const popupContent = `
        <div style="font-family: inherit; min-width: 180px;">
          <h4 style="color: ${color}; margin-bottom: 4px; font-size: 0.85rem;">
            ${iconSymbol} ${note.location_name}
          </h4>
          <p style="font-size: 0.72rem; color: #94a3b8; margin-bottom: 6px;">
            Distance: <b>${note.distance_m}m</b> (Radius: ${note.unlock_radius_m}m)
          </p>
          <p style="font-size: 0.75rem; color: #fff; line-height: 1.35;">
            ${isUnlocked ? note.memory_text.substring(0, 120) + '...' : '<i>Locked. Walk closer to decrypt.</i>'}
          </p>
        </div>
      `;

      marker.bindPopup(popupContent);
      this.notesLayerGroup.addLayer(marker);
    });
  },

  renderGuidebookStopsOnMap(stops) {
    if (!this.guidebookLayerGroup) return;
    this.guidebookLayerGroup.clearLayers();

    stops.forEach((stop, index) => {
      const stopIcon = L.divIcon({
        className: "custom-stop-pin",
        html: `
          <div style="
            background: #9d4edd;
            color: #fff;
            border: 2px solid #fff;
            border-radius: 50%;
            width: 24px;
            height: 24px;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 11px;
            font-weight: bold;
            box-shadow: 0 0 12px rgba(157, 78, 221, 0.7);
          ">
            ${index + 1}
          </div>
        `,
        iconSize: [24, 24],
        iconAnchor: [12, 12]
      });

      const marker = L.marker([stop.lat, stop.lng], { icon: stopIcon });
      marker.bindPopup(`
        <div style="font-family: inherit; min-width: 180px;">
          <span style="color: #9d4edd; font-size: 0.7rem; font-weight: bold;">STOP ${index + 1}</span>
          <h4 style="color: #fff; font-size: 0.85rem; margin: 2px 0 4px 0;">${stop.title}</h4>
          <p style="font-size: 0.72rem; color: #cbd5e1;">${stop.insider_tip}</p>
        </div>
      `);
      this.guidebookLayerGroup.addLayer(marker);
    });
  },

  drawGuideRoute(toLat, toLng, destinationName) {
    if (this.currentRouteLine) {
      this.map.removeLayer(this.currentRouteLine);
    }
    const fromLatLng = [StratumState.coords.lat, StratumState.coords.lng];
    const toLatLng = [toLat, toLng];

    // Pulsing cyber navigation dashed path
    this.currentRouteLine = L.polyline([fromLatLng, toLatLng], {
      color: "#00f0ff",
      weight: 3.5,
      dashArray: "8, 12",
      opacity: 0.95
    }).addTo(this.map);

    this.map.fitBounds([fromLatLng, toLatLng], { padding: [50, 50], maxZoom: 18 });
    showToast(`🧭 Navigation guide plotted to ${destinationName}`);
  }
};

window.StratumMap = StratumMap;
