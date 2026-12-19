// core/ui.js — shared UI building blocks (ARCHITECTURE §5).
//   toast, openPanel/openFrom/closePanel, openModal/closeModal, confirm, addFab,
//   addAccountItem/accountItems, roleBadge, avatar, timeAgo, stars, starInput, formatDate.
// Hosts (#panel-host, #modal-host, #toast-host, #fab-stack) live in index.html.

import { store } from './store.js';
import { h, qs } from './dom.js';
import { t, getLang } from './i18n.js';

const ANIM_MS = 240;

let panelState = null; // {id, el, onClose, returnFocus}
let modalState = null; // {el, dialog, onClose, returnFocus}
const fabs = new Map(); // id -> {el, modes}
const accountEntries = new Map(); // id -> {id, group, icon, label, onClick, visible, order, seq}
let accountSeq = 0;              // registration counter: ties in `order` keep this order

function reducedMotion() {
  return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
}

function isMobile() {
  return !window.matchMedia || !window.matchMedia('(min-width: 900px)').matches;
}

function host(id) {
  return qs('#' + id) || document.body;
}

/** Remove an element after its closing animation. */
function animateOut(el) {
  el.classList.remove('is-open');
  el.classList.add('is-closing');
  window.setTimeout(function () { el.remove(); }, reducedMotion() ? 0 : ANIM_MS);
}

function restoreFocus(el) {
  if (el && typeof el.focus === 'function' && document.contains(el)) {
    try { el.focus({ preventScroll: true }); } catch (err) { /* ignore */ }
  }
}

function callSafely(fn) {
  if (typeof fn !== 'function') return;
  try { fn(); } catch (err) { console.error('[ui] onClose failed', err); }
}

/** Wire global listeners. Called once by main.js after map init. */
function initShell() {
  document.addEventListener('keydown', onKeyDown);
  store.subscribe(function (state, changed) {
    if (changed.indexOf('mode') >= 0) updateFabVisibility();
  });
}

function onKeyDown(e) {
  // Focus trap, handled on document so it also runs when focus has left the dialog
  // (e.g. after clicking its non-focusable text, activeElement is <body>).
  if (e.key === 'Tab' && modalState) {
    trapFocus(e, modalState.dialog);
    return;
  }
  if (e.key !== 'Escape' || e.defaultPrevented) return;
  if (modalState) {
    e.preventDefault();
    closeModal();
  } else if (panelState) {
    e.preventDefault();
    closePanel();
  }
}

// ---- toast ---------------------------------------------------------------

const TOAST_ICONS = { info: 'ℹ️', success: '✅', error: '⚠️', warning: '⚠️' };
const MAX_TOASTS = 4;

/** ui.toast(msg, {type: 'info'|'success'|'error'|'warning', duration}) */
function toast(msg, opts) {
  const options = opts || {};
  const type = TOAST_ICONS[options.type] ? options.type : 'info';
  const hostEl = host('toast-host');
  const el = h(
    'div',
    { class: 'toast toast--' + type, role: type === 'error' ? 'alert' : 'status' },
    h('span', { class: 'toast-icon', 'aria-hidden': 'true' }, options.icon || TOAST_ICONS[type]),
    h('span', { class: 'toast-text' }, String(msg))
  );
  while (hostEl.children.length >= MAX_TOASTS) hostEl.firstChild.remove();
  hostEl.appendChild(el);
  window.requestAnimationFrame(function () { el.classList.add('is-open'); });

  const duration = options.duration || (type === 'error' ? 5000 : 3200);
  const timer = window.setTimeout(function () { animateOut(el); }, duration);
  el.addEventListener('click', function () {
    window.clearTimeout(timer);
    animateOut(el);
  });
  return el;
}

/** Human message for an ApiError (or any error), then toast it. */
function toastError(err, fallback) {
  let msg = fallback || t('core.error.generic', { msg: (err && err.detail) || (err && err.message) || '' });
  if (err && err.status === 0) msg = t('core.error.network');
  console.error(err);
  return toast(msg, { type: 'error' });
}

// ---- panel (bottom sheet on mobile, right side panel on desktop) -----------

// A panel opened from another panel gets a "← <label>" link back to it (one panel shows at
// a time, so without it closing a sub-page lands on the map). The caller wraps the call that
// opens the next panel: ui.openFrom({label, fn: reopenThisPanel}, function () { other.open(); }).
// Only an openPanel() made while that function runs picks the link up; nothing leaks past it.
let pendingBack = null;

// Leading emoji and symbols of a panel title ("💌 Time capsules"): astral emoji, arrows and
// symbols (U+2190 to U+2BFF), variation selector 16, zero-width joiner and spaces. No /u flag:
// scripts/check_js.py parses ES2017 regex syntax.
const LEADING_SYMBOLS = /^(?:[\uD800-\uDBFF][\uDC00-\uDFFF]|[\u2190-\u2BFF\uFE0F\u200D\s])+/;

/** The back link's label: the title it returns to, without its leading emoji. */
function backLabel(label) {
  return String(label || '').replace(LEADING_SYMBOLS, '');
}

/** Run `open` so that the panel it opens gets a back link: back = {label, fn}. */
function openFrom(back, open) {
  pendingBack = back || null;
  try {
    open();
  } finally {
    pendingBack = null;
  }
}

/** ui.openPanel({id, title, content, onClose, wide, back?: {label, fn}}) → {el, body, close, setTitle} */
function openPanel(opts) {
  const options = opts || {};
  const id = options.id || 'panel';
  const back = options.back || pendingBack;
  pendingBack = null; // one panel per openFrom()
  const returnFocus = panelState ? panelState.returnFocus : document.activeElement;
  closePanel(); // one panel at a time

  const titleId = 'panel-title-' + id;
  const titleEl = h('h2', { class: 'panel-title', id: titleId }, options.title || '');
  const closeBtn = h(
    'button',
    { type: 'button', class: 'icon-btn panel-close', 'aria-label': t('core.close'), 'on:click': function () { closePanel(id); } },
    '✕'
  );
  const handle = h('div', { class: 'panel-handle', 'aria-hidden': 'true' }, h('span'));
  const header = h('header', { class: 'panel-header' }, titleEl, closeBtn);
  // Outside .panel-body: features replace the body's content, the link must survive that.
  const backRow = back && typeof back.fn === 'function'
    ? h('div', { class: 'panel-back-row' },
      h('button', { type: 'button', class: 'panel-back', 'on:click': function () { back.fn(); } },
        t('core.back', { label: backLabel(back.label) })))
    : null;
  const body = h('div', { class: 'panel-body' }, options.content);
  const el = h(
    'section',
    {
      class: 'panel' + (options.wide ? ' panel--wide' : ''),
      role: 'dialog',
      'aria-labelledby': titleId,
      dataset: { panel: id },
    },
    handle,
    header,
    backRow,
    body
  );

  host('panel-host').appendChild(el);
  enableSheetDrag(handle, el, id);
  enableSheetDrag(header, el, id);
  window.requestAnimationFrame(function () { el.classList.add('is-open'); });
  document.body.classList.add('has-panel');
  document.body.classList.toggle('has-wide-panel', !!options.wide); // shell.css shifts the FABs further
  panelState ={ id: id, el: el, onClose: options.onClose, returnFocus: returnFocus };
  restoreFocus(closeBtn);

  return {
    el: el,
    body: body,
    close: function () { closePanel(id); },
    setTitle: function (text) { titleEl.textContent = text; },
  };
}

/** Close the open panel (only if it matches `id`, when given). */
function closePanel(id) {
  if (!panelState || (id && id !== panelState.id)) return;
  const state = panelState;
  panelState = null;
  document.body.classList.remove('has-panel', 'has-wide-panel');
  animateOut(state.el);
  callSafely(state.onClose);
  restoreFocus(state.returnFocus);
}

/** Id of the open panel, or null. Handy for toggle buttons. */
function currentPanel() {
  return panelState ? panelState.id : null;
}

/** Drag the sheet down to dismiss it (mobile only). */
function enableSheetDrag(handleEl, sheetEl, id) {
  let startY = null;
  let dy = 0;
  handleEl.addEventListener('pointerdown', function (e) {
    if (!isMobile() || e.target.closest('button')) return;
    startY = e.clientY;
    dy = 0;
    sheetEl.classList.add('is-dragging');
    handleEl.setPointerCapture(e.pointerId);
  });
  handleEl.addEventListener('pointermove', function (e) {
    if (startY === null) return;
    dy = Math.max(0, e.clientY - startY);
    sheetEl.style.transform = 'translateY(' + dy + 'px)';
  });
  function end() {
    if (startY === null) return;
    startY = null;
    sheetEl.classList.remove('is-dragging');
    sheetEl.style.transform = '';
    if (dy > 90) closePanel(id);
  }
  handleEl.addEventListener('pointerup', end);
  handleEl.addEventListener('pointercancel', end);
}

// ---- modal ---------------------------------------------------------------

/** ui.openModal({title, content, onClose, actions?: Node[]}) → {el, body, close} */
function openModal(opts) {
  const options = opts || {};
  const returnFocus = modalState ? modalState.returnFocus : document.activeElement;
  closeModal();

  const titleEl = h('h2', { class: 'modal-title', id: 'modal-title' }, options.title || '');
  const body = h('div', { class: 'modal-body' }, options.content);
  const footer = options.actions ? h('footer', { class: 'modal-actions' }, options.actions) : null;
  const dialog = h(
    'div',
    { class: 'modal', role: 'dialog', 'aria-modal': 'true', 'aria-labelledby': 'modal-title' },
    h(
      'header',
      { class: 'modal-header' },
      titleEl,
      h('button', { type: 'button', class: 'icon-btn', 'aria-label': t('core.close'), 'on:click': function () { closeModal(); } }, '✕')
    ),
    body,
    footer
  );
  const backdrop = h('div', { class: 'modal-backdrop' }, dialog);
  backdrop.addEventListener('click', function (e) {
    if (e.target === backdrop) closeModal();
  });
  host('modal-host').appendChild(backdrop);
  window.requestAnimationFrame(function () { backdrop.classList.add('is-open'); });
  modalState = { el: backdrop, dialog: dialog, onClose: options.onClose, returnFocus: returnFocus };

  // Focus the first meaningful control (falls back to the close button).
  const focusable = body.querySelector('input, textarea, select') || (footer && footer.querySelector('button:last-child')) || dialog.querySelector('button');
  restoreFocus(focusable);
  return { el: dialog, body: body, close: closeModal };
}

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), ' +
  'select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

/** Tab / Shift+Tab cycle inside the open dialog instead of escaping to the page behind it. */
function trapFocus(e, container) {
  if (e.key !== 'Tab') return;
  // Only elements Tab can actually reach: skip tabindex="-1" (e.g. a button taken out of
  // the tab order) and hidden ones.
  const items = Array.prototype.filter.call(container.querySelectorAll(FOCUSABLE), function (el) {
    return el.tabIndex >= 0 && (el.offsetParent !== null || el === document.activeElement);
  });
  const active = document.activeElement;
  if (!items.length) {
    e.preventDefault(); // nothing to cycle through: keep focus from leaving the dialog
    return;
  }
  const first = items[0];
  const last = items[items.length - 1];
  if (!container.contains(active)) {
    e.preventDefault();
    (e.shiftKey ? last : first).focus();
  } else if (e.shiftKey && active === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && active === last) {
    e.preventDefault();
    first.focus();
  }
}

function closeModal() {
  if (!modalState) return;
  const state = modalState;
  modalState = null;
  animateOut(state.el);
  callSafely(state.onClose);
  restoreFocus(state.returnFocus);
}

/** ui.confirm(msg, {title, okLabel, cancelLabel, danger}) → Promise<boolean> */
function confirm(msg, opts) {
  const options = opts || {};
  return new Promise(function (resolve) {
    let answered = false;
    function answer(value) {
      if (answered) return;
      answered = true;
      resolve(value);
      closeModal();
    }
    openModal({
      title: options.title || t('core.confirm.title'),
      content: h('p', { class: 'confirm-text' }, String(msg)),
      actions: [
        h('button', { type: 'button', class: 'btn btn--ghost', 'on:click': function () { answer(false); } }, options.cancelLabel || t('core.cancel')),
        h(
          'button',
          { type: 'button', class: 'btn ' + (options.danger ? 'btn--danger' : 'btn--primary'), 'on:click': function () { answer(true); } },
          options.okLabel || t('core.ok')
        ),
      ],
      onClose: function () { answer(false); },
    });
  });
}

// ---- floating action buttons -----------------------------------------------

function fabVisible(modes) {
  return !modes || modes.indexOf(store.get().mode) >= 0;
}

function updateFabVisibility() {
  fabs.forEach(function (fab) { fab.el.hidden = !fabVisible(fab.modes); });
}

/**
 * ui.addFab({id, icon, label, onClick, modes?, badge?})
 * → {el, setBadge(n), setActive(bool), remove()}. Shown only in `modes` (all if omitted).
 */
function addFab(opts) {
  const options = opts || {};
  const id = options.id || 'fab-' + fabs.size;
  if (fabs.has(id)) fabs.get(id).el.remove();

  const badgeEl = h('span', { class: 'fab-badge', hidden: true });
  const el = h(
    'button',
    {
      type: 'button',
      class: 'fab',
      'aria-label': options.label || id,
      dataset: { fab: id },
      'on:click': function (e) { if (options.onClick) options.onClick(e); },
    },
    h('span', { class: 'fab-icon', 'aria-hidden': 'true' }, options.icon || '•'),
    h('span', { class: 'fab-label', 'aria-hidden': 'true' }, options.label || ''),
    badgeEl
  );
  fabs.set(id, { el: el, modes: options.modes || null });
  el.hidden = !fabVisible(options.modes);
  host('fab-stack').appendChild(el);

  function setBadge(n) {
    const empty = n === null || n === undefined || n === 0 || n === '';
    badgeEl.hidden = empty;
    badgeEl.textContent = empty ? '' : typeof n === 'number' && n > 99 ? '99+' : String(n);
  }
  setBadge(options.badge);

  return {
    el: el,
    setBadge: setBadge,
    setActive: function (active) { el.classList.toggle('is-active', !!active); },
    remove: function () {
      el.remove();
      fabs.delete(id);
    },
  };
}

// ---- account panel entries -------------------------------------------------
// Features put their own pages ("My footprints", "For shop owners", ...) into the
// account panel without importing the session feature: they register entries here,
// and the account panel lists them.

/**
 * ui.addAccountItem({id, group, icon, label, onClick, visible?, order?}) → {remove()}.
 * `group` is a heading shared by entries; `visible(state)` decides per render
 * (default: signed in); lower `order` comes first (default 0, then registration
 * order). Clicking an entry closes the account panel, then calls onClick.
 */
function addAccountItem(opts) {
  const options = opts || {};
  const id = options.id || 'account-' + accountSeq;
  const previous = accountEntries.get(id); // re-registering an id keeps its place
  accountEntries.set(id, {
    id: id,
    group: options.group || '',
    icon: options.icon || '•',
    label: options.label || id,
    onClick: options.onClick || function () {},
    visible: options.visible || function (state) { return !!state.me; },
    order: options.order || 0,
    seq: previous ? previous.seq : accountSeq++,
  });
  return { remove: function () { accountEntries.delete(id); } };
}

/** The account entries visible for store state `state`, by order, then registration. */
function accountItems(state) {
  return Array.from(accountEntries.values())
    .filter(function (item) { return item.visible(state); })
    .sort(function (a, b) { return a.order - b.order || a.seq - b.seq; });
}

// ---- small display helpers -----------------------------------------------

const ROLE_ICONS = { local: '🏠', traveler: '🧳', merchant: '🏪' };

/** Emoji for local / traveler / merchant; '❔' for anything else. */
function roleIcon(role) {
  return Object.prototype.hasOwnProperty.call(ROLE_ICONS, role) ? ROLE_ICONS[role] : '❔';
}

/** Chip for local / traveler / merchant. */
function roleBadge(role) {
  const known = Object.prototype.hasOwnProperty.call(ROLE_ICONS, role);
  return h(
    'span',
    { class: 'role-badge role-badge--' + (known ? role : 'unknown'), dataset: { role: role || '' } },
    h('span', { class: 'role-badge-icon', 'aria-hidden': 'true' }, roleIcon(role)),
    h('span', { class: 'role-badge-label' }, known ? t('core.role.' + role) : String(role || '?'))
  );
}

/** Emoji avatar in a circle with the user's color as ring. */
function avatar(user, size) {
  const px = size || 32;
  const u = user || {};
  const glyph = u.avatar || (u.display_name ? u.display_name.charAt(0) : '?');
  return h(
    'span',
    {
      class: 'avatar',
      role: 'img',
      'aria-label': u.display_name || '?',
      title: u.display_name || '',
      style: {
        width: px + 'px',
        height: px + 'px',
        fontSize: Math.round(px * 0.55) + 'px',
        '--avatar-color': u.color || 'var(--border-strong)',
      },
    },
    glyph
  );
}

const DAY_S = 86400;

/** "just now" / "5 minutes ago" / "3 years ago" (and "in 3 days" for future dates). */
function timeAgo(iso) {
  const d = new Date(iso);
  if (!iso || isNaN(d.getTime())) return '';
  const s = Math.round((Date.now() - d.getTime()) / 1000);
  const future = s < 0;
  const a = Math.abs(s);
  if (a < 45) return future ? t('core.time.soon') : t('core.time.justNow');
  let unit;
  let n;
  if (a < 3600) { unit = 'minutes'; n = Math.max(1, Math.floor(a / 60)); }
  else if (a < DAY_S) { unit = 'hours'; n = Math.floor(a / 3600); }
  else if (a < DAY_S * 30) { unit = 'days'; n = Math.floor(a / DAY_S); }
  else if (a < DAY_S * 365) { unit = 'months'; n = Math.floor(a / (DAY_S * 30)); }
  else { unit = 'years'; n = Math.floor(a / (DAY_S * 365)); }
  return t('core.time.' + unit + (future ? 'Later' : 'Ago'), { n: n });
}

/** Localized date in the UI language, e.g. "Nov 19, 2023". `opts` = Intl options. */
function formatDate(iso, opts) {
  const d = new Date(iso);
  if (!iso || isNaN(d.getTime())) return '';
  try {
    return new Intl.DateTimeFormat(getLang(), opts || { year: 'numeric', month: 'short', day: 'numeric' }).format(d);
  } catch (err) {
    return d.toISOString().slice(0, 10);
  }
}

/** Read-only star rating (supports fractions, e.g. 4.6). */
function stars(rating) {
  const r = Math.max(0, Math.min(5, Number(rating) || 0));
  return h(
    'span',
    { class: 'stars', role: 'img', 'aria-label': t('core.stars.label', { n: r.toFixed(1) }) },
    h('span', { class: 'stars-base', 'aria-hidden': 'true' }, '★★★★★'),
    h('span', { class: 'stars-fill', 'aria-hidden': 'true', style: { width: (r / 5) * 100 + '%' } }, '★★★★★')
  );
}

/** Interactive 1–5 rating. → {el, get(), set(n)} */
function starInput(initial) {
  let value = Math.max(0, Math.min(5, Math.round(Number(initial) || 0)));
  let hover = 0;
  const buttons = [1, 2, 3, 4, 5].map(function (n) {
    return h(
      'button',
      {
        type: 'button',
        class: 'star-input-btn',
        role: 'radio',
        'aria-label': t('core.stars.n', { n: n }),
        'on:click': function () { set(n); },
        'on:mouseenter': function () { hover = n; render(); },
        'on:mouseleave': function () { hover = 0; render(); },
      },
      '★'
    );
  });
  const el = h('div', { class: 'star-input', role: 'radiogroup', 'aria-label': t('core.stars.input') }, buttons);
  el.addEventListener('keydown', function (e) {
    let next = null;
    if (e.key === 'ArrowRight' || e.key === 'ArrowUp') next = Math.min(5, value + 1);
    if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') next = Math.max(1, value - 1);
    if (next === null) return;
    e.preventDefault();
    set(next);
    buttons[next - 1].focus();
  });

  function render() {
    const shown = hover || value;
    buttons.forEach(function (btn, i) {
      const n = i + 1;
      btn.classList.toggle('is-on', n <= shown);
      btn.setAttribute('aria-checked', n === value ? 'true' : 'false');
      btn.tabIndex = n === (value || 1) ? 0 : -1;
    });
  }
  function set(n) {
    value = n;
    render();
    el.dispatchEvent(new CustomEvent('change', { detail: { value: value } }));
  }
  render();
  return { el: el, get: function () { return value; }, set: set };
}

export const ui = {
  initShell,
  toast,
  toastError,
  openPanel,
  openFrom,
  closePanel,
  currentPanel,
  openModal,
  closeModal,
  confirm,
  addFab,
  addAccountItem,
  accountItems,
  roleIcon,
  roleBadge,
  avatar,
  timeAgo,
  formatDate,
  stars,
  starInput,
};
