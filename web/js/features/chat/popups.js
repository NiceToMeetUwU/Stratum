// features/chat/popups.js — pop-up chat bubbles on the map (layer 'chat.popups', discover mode,
// signed-in users only) and the card a bubble opens. docs/API.md "Pop-up chats".
//
//   const bubbles = createPopupBubbles(ctx, { onJoin(popup), onList(popups) });
//   bubbles.refresh()            refetch GET /chat/popups around the current position (seq-guarded)
//   bubbles.scheduleRefresh()    the same, debounced (position moves, "popups_changed" hints)
//   bubbles.setMembers(id, n)    update one bubble's member count (WebSocket)
//   bubbles.remove(id)           drop a bubble that ended
//   bubbles.show() / hide() / clear()
//
// Bubbles also disappear on their own once expires_at passes (a 1 s tick), even if no
// refetch or WebSocket frame says so (the server forgets its timers on restart).

const LAYER_NAME = 'chat.popups';
const LIST_RADIUS_M = 5000;
const REFRESH_DEBOUNCE_MS = 600;
const REFRESH_EVERY_MS = 60000;
const BUBBLE_SIZE = [44, 44];

function pad2(n) {
  return (n < 10 ? '0' : '') + n;
}

/** Time left until iso: "12:05" (minutes:seconds), from an hour on "11:59:05"; '' once it has passed. */
export function timeLeft(iso) {
  const ms = new Date(iso).getTime() - Date.now();
  if (!(ms > 0)) return '';
  const s = Math.ceil(ms / 1000);
  const hours = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const rest = s % 60;
  if (hours) return hours + ':' + pad2(m) + ':' + pad2(rest);
  return m + ':' + pad2(rest);
}

export function hasEnded(popup) {
  return !timeLeft(popup.expires_at);
}

export function createPopupBubbles(ctx, opts) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const layer = ctx.map.layer(LAYER_NAME);
  let popups = []; // ChatPopup[] currently shown
  const markers = {}; // id -> L.Marker
  let seq = 0;
  let refreshTimer = null;
  let periodicTimer = null;
  let tickTimer = null;
  let visible = false;

  /** Bubble markup is static apart from the member count (a number): never user text. */
  function icon(popup) {
    const n = Math.max(0, Math.round(Number(popup.member_count) || 0));
    return L.divIcon({
      className: 'chat-popup-marker' + (popup.is_event ? ' chat-popup-marker--event' : ''),
      html: '<span class="chat-popup-bubble"><span class="chat-popup-glyph" aria-hidden="true">'
        + (popup.is_event ? '🎉' : '💬') + '</span>'
        + (n ? '<span class="chat-popup-count">' + n + '</span>' : '') + '</span>',
      iconSize: BUBBLE_SIZE,
      iconAnchor: [22, 40],
      popupAnchor: [0, -38],
    });
  }

  /** The card: topic, creator + role, members, time left, distance and Join. User text via h(). */
  function card(popup) {
    const left = h('span', { class: 'chat-popup-card-left' });
    function tick() {
      const v = timeLeft(popup.expires_at);
      left.textContent = v ? t('chat.popup.timeLeft', { t: v }) : t('chat.popup.ended');
    }
    tick();
    const timer = window.setInterval(function () {
      if (!document.contains(left)) window.clearInterval(timer);
      else tick();
    }, 1000);
    return h('div', { class: 'chat-popup-card' },
      popup.is_event ? h('span', { class: 'chat-popup-event-label' }, t('chat.popup.event')) : null,
      h('strong', { class: 'chat-popup-card-topic' }, popup.topic),
      h('div', { class: 'chat-popup-card-by' },
        ctx.ui.avatar(popup.creator, 22),
        h('span', null, popup.creator.display_name || '?'),
        ctx.ui.roleBadge(popup.creator_role)),
      h('div', { class: 'chat-popup-card-meta' },
        h('span', null, t('chat.popup.members', { n: popup.member_count })),
        left,
        h('span', null, ctx.geo.formatDistance(popup.distance_m))),
      popup.can_post ? null : h('div', { class: 'chat-popup-card-far' }, t('chat.popup.readOnlyHint')),
      h('button', {
        type: 'button',
        class: 'btn btn--primary btn--sm chat-popup-join',
        'on:click': function () {
          ctx.map.leaflet.closePopup();
          opts.onJoin(popup);
        },
      }, t('chat.popup.join')));
  }

  function addMarker(popup) {
    const marker = L.marker([popup.lat, popup.lng], {
      icon: icon(popup),
      title: popup.topic, // Leaflet sets it via setAttribute (safe for user text)
      alt: popup.topic,
      riseOnHover: true,
      zIndexOffset: popup.is_event ? 700 : 650,
    });
    marker.bindPopup(function () { return card(popup); }, { className: 'chat-popup-leaflet', minWidth: 220 });
    marker.on('click', function (e) {
      if (ctx.store.get().pickingLocation) { // a location pick is in progress
        marker.closePopup();
        if (e && e.originalEvent) e.originalEvent.stopPropagation();
      }
    });
    marker.addTo(layer);
    markers[popup.id] = marker;
  }

  function render(list) {
    const open = Object.keys(markers).filter(function (id) { return markers[id].isPopupOpen(); })[0];
    layer.clearLayers();
    Object.keys(markers).forEach(function (id) { delete markers[id]; });
    popups = list.filter(function (p) { return !hasEnded(p); });
    popups.forEach(addMarker);
    if (open && markers[open]) markers[open].openPopup(); // a refetch must not close the card
    if (opts.onList) opts.onList(popups);
  }

  function refresh() {
    window.clearTimeout(refreshTimer);
    const s = ctx.store.get();
    if (!s.me || !s.position) { clear(); return; }
    const mySeq = ++seq;
    ctx.api.get('/chat/popups', { lat: s.position.lat, lng: s.position.lng, radius_m: LIST_RADIUS_M })
      .then(function (res) {
        if (mySeq === seq) render(res.popups || []);
      })
      .catch(function (err) {
        if (mySeq === seq) console.error(err); // bubbles are a bonus: fail quietly
      });
  }

  function scheduleRefresh() {
    seq += 1; // a response for the previous position must not land
    window.clearTimeout(refreshTimer);
    refreshTimer = window.setTimeout(refresh, REFRESH_DEBOUNCE_MS);
  }

  function setMembers(id, n) {
    popups.forEach(function (p) {
      if (p.id !== id) return;
      p.member_count = n;
      if (markers[id]) markers[id].setIcon(icon(p));
    });
  }

  function remove(id) {
    if (markers[id]) {
      layer.removeLayer(markers[id]);
      delete markers[id];
    }
    const before = popups.length;
    popups = popups.filter(function (p) { return p.id !== id; });
    if (popups.length !== before && opts.onList) opts.onList(popups);
  }

  function clear() {
    seq += 1;
    window.clearTimeout(refreshTimer);
    layer.clearLayers();
    Object.keys(markers).forEach(function (id) { delete markers[id]; });
    popups = [];
    if (opts.onList) opts.onList(popups);
  }

  function tick() {
    popups.filter(hasEnded).forEach(function (p) { remove(p.id); });
  }

  return {
    refresh: refresh,
    scheduleRefresh: scheduleRefresh,
    setMembers: setMembers,
    remove: remove,
    clear: clear,
    list: function () { return popups.slice(); },
    show: function () {
      if (visible) return;
      visible = true;
      if (ctx.map.leaflet && !ctx.map.leaflet.hasLayer(layer)) layer.addTo(ctx.map.leaflet);
      periodicTimer = window.setInterval(refresh, REFRESH_EVERY_MS);
      tickTimer = window.setInterval(tick, 1000);
      refresh();
    },
    hide: function () {
      if (!visible) return;
      visible = false;
      layer.remove();
      window.clearInterval(periodicTimer);
      window.clearInterval(tickTimer);
      seq += 1;
    },
  };
}
