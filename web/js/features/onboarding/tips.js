// features/onboarding/tips.js — the one-time tip card. It sits in its own slot at the
// end of the mode toolbar (under the top bar and the mode's filter bar), not next to
// the button it talks about, so a FAB that moves or disappears cannot break it. One tip
// at a time; it never takes focus (a polite live region reads it out) and never times
// out: "Got it" closes it, and so does a mode change (index.js).
//
// On phones an open panel (bottom sheet) would cover that slot, and the toolbar sits
// below panels. While one is open the slot moves out of the toolbar and floats over the
// top bar, above the sheet (the chat tip is triggered by opening one).

export const TIP_IDS = ['footprints', 'chat', 'stamps'];

const TIP_ICONS = { footprints: '👣', chat: '💬', stamps: '★' };

/** onChange(id|null, el|null) runs when a tip shows or goes away.
 *  → {show(id, onDismiss), hide(), current() → id|null} */
export function createTipHost(ctx, onChange) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const host = h('div', { class: 'onboarding-tip-host', 'aria-live': 'polite' });
  const toolbar = ctx.dom.qs('#mode-toolbar') || document.body;
  const shell = ctx.dom.qs('#app') || document.body;
  const desktop = window.matchMedia ? window.matchMedia('(min-width: 900px)') : null;
  let shown = null; // {id, el}

  /** In the toolbar, or floating above an open bottom sheet (phones). */
  function place() {
    const over = document.body.classList.contains('has-panel') && !(desktop && desktop.matches);
    const parent = over ? shell : toolbar;
    host.classList.toggle('onboarding-tip-host--over', over);
    if (host.parentNode !== parent) parent.appendChild(host);
  }
  place();
  // ui.openPanel / closePanel toggle body.has-panel; there is no panel event.
  new MutationObserver(place).observe(document.body, { attributes: true, attributeFilter: ['class'] });
  if (desktop && desktop.addEventListener) desktop.addEventListener('change', place);
  else if (desktop && desktop.addListener) desktop.addListener(place);

  function show(id, onDismiss) {
    hide();
    const el = h('div', { class: 'card onboarding-tip', role: 'status' },
      h('span', { class: 'onboarding-tip-icon', 'aria-hidden': 'true' }, TIP_ICONS[id] || '💡'),
      h('p', { class: 'onboarding-tip-text' },
        h('span', { class: 'sr-only' }, t('onboarding.tip.label') + ': '),
        t('onboarding.tip.' + id)),
      h('button', {
        type: 'button',
        class: 'btn btn--sm btn--primary onboarding-tip-ok',
        'on:click': function () {
          hide();
          if (onDismiss) onDismiss();
        },
      }, t('onboarding.tip.dismiss')));
    host.appendChild(el);
    window.requestAnimationFrame(function () { el.classList.add('is-open'); });
    shown = { id: id, el: el };
    if (onChange) onChange(id, el);
  }

  function hide() {
    if (!shown) return;
    shown.el.remove();
    shown = null;
    if (onChange) onChange(null, null);
  }

  return {
    show: show,
    hide: hide,
    current: function () { return shown ? shown.id : null; },
  };
}
