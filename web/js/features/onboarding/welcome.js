// features/onboarding/welcome.js — the welcome sheet: three short cards in one panel
// (ui.openPanel: a bottom sheet on phones, the right-hand panel on desktop), so the map
// stays visible. The buttons are built once and only relabelled, so keyboard focus
// stays put while the cards change; the card itself is a polite live region.

export const WELCOME_PANEL = 'onboarding-welcome';

/** The three cards for the signed-in account (docs/design/onboarding.md "Copy"). */
function cardsFor(t, me) {
  const third = me && me.account_type === 'merchant'
    ? { title: t('onboarding.card3.merchantTitle'), body: [t('onboarding.card3.merchant')] }
    : {
      title: t('onboarding.card3.title'),
      body: [
        t('onboarding.card3.body'),
        me && me.home_label ? t('onboarding.card3.hasHome', { home: me.home_label }) : t('onboarding.card3.noHome'),
      ],
    };
  return [
    { icon: '🗺️', title: t('onboarding.card1.title'), body: [t('onboarding.card1.body')] },
    { icon: '🔓', title: t('onboarding.card2.title'), body: [t('onboarding.card2.body')] },
    { icon: me && me.account_type === 'merchant' ? '🏪' : '🏠', title: third.title, body: third.body },
  ];
}

/**
 * Open the sheet. onCard(index, sheetEl) runs whenever a card shows (index 0-2), so the
 * caller can point at the real UI it talks about. onClose() runs once however it ends
 * (Skip, ✕, Escape, swipe down, Start exploring, or another panel replacing it). → {close()}
 */
export function openWelcome(ctx, onCard, onClose) {
  const h = ctx.dom.h;
  const t = ctx.t;
  const cards = cardsFor(t, ctx.store.get().me);
  let index = 0;

  const dots = h('div', { class: 'onboarding-dots', 'aria-hidden': 'true' },
    cards.map(function () { return h('span', { class: 'onboarding-dot' }); }));
  const step = h('p', { class: 'sr-only' });
  const card = h('div', { class: 'onboarding-card', 'aria-live': 'polite' });
  const backBtn = h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { go(index - 1); } }, t('onboarding.back'));
  const nextBtn = h('button', { type: 'button', class: 'btn btn--primary', 'on:click': onNext });
  const skipBtn = h('button', { type: 'button', class: 'btn btn--ghost onboarding-skip', 'on:click': close }, t('onboarding.skip'));

  const content = h('div', { class: 'onboarding-welcome' },
    dots, step, card,
    h('div', { class: 'onboarding-actions' }, skipBtn, h('span', { class: 'onboarding-spacer' }), backBtn, nextBtn));

  const panel = ctx.ui.openPanel({
    id: WELCOME_PANEL,
    title: t('onboarding.welcome.title'),
    content: content,
    onClose: onClose,
  });

  function render() {
    const c = cards[index];
    const last = index === cards.length - 1;
    ctx.dom.clear(card);
    card.appendChild(h('div', { class: 'onboarding-card-inner' },
      h('h3', { class: 'onboarding-card-title' },
        h('span', { class: 'onboarding-card-icon', 'aria-hidden': 'true' }, c.icon), c.title),
      c.body.map(function (text, i) {
        return h('p', { class: i ? 'onboarding-card-note' : 'onboarding-card-body' }, text);
      })));
    Array.prototype.forEach.call(dots.children, function (dot, i) {
      dot.classList.toggle('is-active', i === index);
    });
    step.textContent = t('onboarding.progress', { n: index + 1, total: cards.length });
    backBtn.hidden = index === 0;
    skipBtn.hidden = last;
    nextBtn.textContent = last ? t('onboarding.done') : t('onboarding.next');
    if (onCard) onCard(index, panel.el);
  }

  function go(i) {
    if (i < 0 || i >= cards.length) return;
    index = i;
    render();
    // Back disappears on the first card: keep focus inside the sheet.
    if (document.activeElement === backBtn && backBtn.hidden) nextBtn.focus();
  }

  function onNext() {
    if (index === cards.length - 1) close();
    else go(index + 1);
  }

  function close() {
    panel.close();
  }

  render();
  nextBtn.focus();
  return { close: close };
}
