// features/discover/countdown.js — the big "Ends in 2d 04:12:33" block at the top of an
// event's detail panel (ARCHITECTURE §1 "Events").
//
// It ticks once a second on the second boundary, recomputing from the clock each time (a
// throttled background tab catches up on its next tick). In the event's last 24 hours it
// gets .is-last-day (a soft glow plus "Last day!"); at zero it shows "Ended" and stops.
// The map drops the pin at the same moment (discover/index.js scheduleEventTick), the
// panel stays open. The owner calls stop() when the panel closes or re-renders; a tick
// that finds its element detached stops by itself as well.

import { eventTiming, formatEnd } from './shared.js';

const SECOND_MS = 1000;
const MINUTE_S = 60;
const HOUR_S = 60 * MINUTE_S;
const DAY_S = 24 * HOUR_S;

function pad2(n) {
  return n < 10 ? '0' + n : String(n);
}

/**
 * Remaining time → {days, clock}: "04:12:33" plus whole days. Seconds are rounded up, so the
 * display reads 00:00:01 in the final second and 00:00:00 only at the end. Days only show
 * above 24 h, so the last day (eventTiming's lastDay, <= 24 h) starts at "24:00:00".
 */
export function countdownParts(ms) {
  const total = Math.max(0, Math.ceil(ms / SECOND_MS));
  const days = total > DAY_S ? Math.floor(total / DAY_S) : 0;
  const rest = total - days * DAY_S;
  const hours = Math.floor(rest / HOUR_S);
  const minutes = Math.floor((rest - hours * HOUR_S) / MINUTE_S);
  const seconds = rest - hours * HOUR_S - minutes * MINUTE_S;
  return { days: days, clock: pad2(hours) + ':' + pad2(minutes) + ':' + pad2(seconds) };
}

/** The countdown block for an event place, or null for any other place. → {el, stop()} */
export function createEventCountdown(ctx, place) {
  const timing = eventTiming(place);
  if (!timing) return null;
  const h = ctx.dom.h;
  const t = ctx.t;
  const label = h('p', { class: 'discover-countdown-label' });
  const days = h('span', { class: 'discover-countdown-days' });
  const clock = h('span', { class: 'discover-countdown-clock' });
  const time = h('p', { class: 'discover-countdown-time' }, days, clock);
  const until = h('p', { class: 'discover-countdown-until' }, t('discover.event.until', { date: formatEnd(ctx, place.expires_at) }));
  const el = h('section', { class: 'discover-countdown', role: 'timer' }, label, time, until);
  let timer = null;
  let stopped = false;

  function update() {
    const now = Date.now();
    const e = eventTiming(place, now);
    el.classList.toggle('is-last-day', !e.ended && e.lastDay);
    el.classList.toggle('is-ended', e.ended);
    if (e.ended) {
      label.textContent = '🎉 ' + t('discover.event.endedLabel');
      days.textContent = '';
      days.hidden = true;
      clock.textContent = t('discover.event.ended');
      return null;
    }
    label.textContent = '🎉 ' + (e.lastDay ? t('discover.event.lastDay') + ' · ' : '') + t('discover.event.endsIn');
    const left = e.endsAt - now;
    const parts = countdownParts(left);
    days.hidden = !parts.days;
    days.textContent = parts.days ? t('discover.event.countdownDays', { n: parts.days }) : '';
    clock.textContent = parts.clock;
    // Next tick just after the displayed second changes (ceil: when `left` crosses a whole second).
    return (left % SECOND_MS || SECOND_MS) + 20;
  }

  function tick() {
    timer = null;
    if (stopped) return;
    if (!el.isConnected) { // the panel re-rendered or closed without calling stop()
      stopped = true;
      return;
    }
    schedule(update());
  }

  function schedule(delay) {
    if (delay !== null && !stopped) timer = window.setTimeout(tick, delay);
  }

  function stop() {
    stopped = true;
    if (timer) window.clearTimeout(timer);
    timer = null;
  }

  schedule(update());
  return { el: el, stop: stop };
}
