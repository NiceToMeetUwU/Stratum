// features/session/device.js — the position of a normal (non-developer) account: it
// follows the device's real GPS from boot (ARCHITECTURE §5 "Feature behaviour notes").
// Developers get the location simulator instead (simulator.js), never this.
//
// The first fix flies the map there; later fixes closer than MIN_MOVE_M to the last
// applied one are skipped, so GPS jitter does not refetch the map every second. A
// timeout or a lost signal keeps watching; a denied permission stops with one toast.

import { setPosition } from './position.js';

const MIN_MOVE_M = 10;

export function createDeviceLocation(ctx) {
  const t = ctx.t;
  if (!navigator.geolocation) {
    ctx.ui.toast(t('session.device.unsupported'), { type: 'warning' });
    return;
  }

  let watchId = null;
  let lastFix = null;
  let warned = false; // one "no signal" toast per page, not one per error

  function onFix(pos) {
    if (watchId === null) return;
    const here = { lat: pos.coords.latitude, lng: pos.coords.longitude };
    const first = !lastFix;
    if (!first && ctx.geo.distanceM(lastFix, here) < MIN_MOVE_M) return;
    lastFix = here;
    setPosition(ctx, here.lat, here.lng, 'gps', first ? { fly: true, zoom: 16 } : null);
  }

  function onError(err) {
    if (watchId === null) return;
    if (err.code === err.PERMISSION_DENIED) {
      navigator.geolocation.clearWatch(watchId);
      watchId = null;
      ctx.ui.toast(t('session.device.denied'), { type: 'warning' });
      return;
    }
    // Timeout or no signal: the watch goes on and may recover. Say so once, and only
    // while we have never had a fix (afterwards the dot simply stays where it was).
    if (!lastFix && !warned && err.code !== err.TIMEOUT) {
      warned = true;
      ctx.ui.toast(t('session.device.unavailable'), { type: 'warning' });
    }
  }

  watchId = navigator.geolocation.watchPosition(onFix, onError,
    { enableHighAccuracy: true, timeout: 20000, maximumAge: 5000 });
}
